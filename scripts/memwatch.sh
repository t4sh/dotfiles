#!/bin/bash
# memwatch — record the top memory users when macOS memory pressure rises or
# swap grows, so the next "Your system has run out of application memory"
# warning names its culprit. Runs as a per-user LaunchAgent; launchd starts it
# with /bin/bash, so keep this file Bash 3.2 compatible.
set -euo pipefail

LABEL=local.dotfiles.memwatch
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG="$HOME/Library/Logs/memwatch.log"
DOMAIN="gui/$(id -u)"
SCRIPT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/$(basename -- "${BASH_SOURCE[0]}")"

CHECK_INTERVAL_S=10   # sysctl reads only; cheap
SNAPSHOT_COOLDOWN_S=60 # while pressure stays high, at most one snapshot per minute
SWAP_STEP_MB=2048      # snapshot each time swap grows by this much
TOP_ROWS=15
NAME_ROWS=8
MAX_LOG_KB=10240       # rotate to memwatch.log.1 past 10 MB

usage() {
  cat <<'EOF'
Usage: dot memwatch [status|install|uninstall|check|snapshot|log]

  status     show whether the logger runs, and its recent events (default)
  install    start the background logger now and at every login
  uninstall  stop the logger and remove its LaunchAgent
  check      fail unless the logger is installed and running
  snapshot   record the top memory users now; run it when the warning appears
  log        show the last 100 lines of the log
  run        the logging loop that launchd starts

Log: ~/Library/Logs/memwatch.log
EOF
}

stamp() { date '+%Y-%m-%d %H:%M:%S'; }

pressure_level() { sysctl -n kern.memorystatus_vm_pressure_level 2>/dev/null || echo 0; }

level_name() {
  case "$1" in
    1) echo normal ;;
    2) echo warn ;;
    4) echo critical ;;
    *) echo "unknown ($1)" ;;
  esac
}

# Prints swap total or used in whole MB.
swap_mb() {
  sysctl -n vm.swapusage 2>/dev/null | awk -v field="$1" '{
    for (i = 1; i <= NF; i++) if ($i == field) {
      v = $(i + 2); u = substr(v, length(v)); n = substr(v, 1, length(v) - 1) + 0
      if (u == "G") n *= 1024; else if (u == "K") n /= 1024
      printf "%d\n", n; exit
    }
  }'
}

disk_free_gb() { df -g "$HOME" | awk 'NR == 2 { print $4 }'; }

snapshot() {
  local reason="$1" top_out
  # macOS top's command field reports the process name without its arguments.
  top_out="$(top -l 1 -o mem -n 400 -stats pid,ppid,mem,cmprs,command 2>/dev/null)"

  printf '=== %s  reason: %s  pressure: %s  swap: %s of %s MB  disk free: %s GB\n' \
    "$(stamp)" "$reason" "$(level_name "$(pressure_level)")" \
    "$(swap_mb used)" "$(swap_mb total)" "$(disk_free_gb)"
  grep -E '^(PhysMem|VM):' <<< "$top_out" | sed 's/^/  /' || true

  echo '  Top processes (MEM includes compressed memory):'
  awk -v rows="$TOP_ROWS" '
    /^ *PID +PPID/ { table = 1; print "    " $0; next }
    table && NF >= 5 && ++n <= rows { print "    " $0 }
  ' <<< "$top_out"

  echo '  Totals by process name:'
  awk -v rows="$NAME_ROWS" '
    function mb(v, u, n) {
      sub(/[+-]$/, "", v); u = substr(v, length(v)); n = substr(v, 1, length(v) - 1) + 0
      if (u == "K") return n / 1024; if (u == "G") return n * 1024
      if (u == "B") return n / 1048576; return n
    }
    /^ *PID +PPID/ { table = 1; next }
    table && NF >= 5 {
      name = $5; for (i = 6; i <= NF; i++) name = name " " $i
      total[name] += mb($3); count[name]++
    }
    END { for (name in total) printf "%.0f\t%d\t%s\n", total[name], count[name], name }
  ' <<< "$top_out" | sort -rn | head -n "$NAME_ROWS" |
    awk -F '\t' '{ printf "    %7d MB  x%-3d %s\n", $1, $2, $3 }'

  echo
}

prepare_logs() {
  local path
  umask 077
  mkdir -p "$(dirname "$LOG")"
  for path in "$LOG" "$LOG.1" "$LOG.err"; do
    if [[ -L "$path" || ( -e "$path" && ! -f "$path" ) ]]; then
      echo "Refusing to use a non-regular memwatch log: $path" >&2
      return 1
    fi
    if [[ -f "$path" ]]; then
      chmod go-rwx "$path"
    fi
  done
}

rotate_log() {
  [ -f "$LOG" ] || return 0
  if [ "$(du -k "$LOG" | cut -f1)" -gt "$MAX_LOG_KB" ]; then mv -f "$LOG" "$LOG.1"; fi
}

run_loop() {
  local level last_level=1 now last_snapshot=0 swap logged_swap reason
  prepare_logs
  logged_swap="$(swap_mb used)"
  printf '=== %s  memwatch started; checking every %ss\n' "$(stamp)" "$CHECK_INTERVAL_S" >> "$LOG"
  while :; do
    level="$(pressure_level)"; swap="$(swap_mb used)"; now="$(date +%s)"; reason=''
    if [ "$level" -gt 1 ] && { [ "$level" -ne "$last_level" ] || [ $((now - last_snapshot)) -ge "$SNAPSHOT_COOLDOWN_S" ]; }; then
      reason="memory pressure $(level_name "$level")"
    elif [ $((swap - logged_swap)) -ge "$SWAP_STEP_MB" ]; then
      reason="swap grew to $swap MB"
    fi

    if [ -n "$reason" ]; then
      rotate_log
      snapshot "$reason" >> "$LOG"
      last_snapshot="$now"; logged_swap="$swap"
    elif [ "$level" -eq 1 ] && [ "$last_level" -gt 1 ]; then
      printf '=== %s  memory pressure back to normal\n' "$(stamp)" >> "$LOG"
    fi
    if [ "$swap" -lt "$logged_swap" ]; then logged_swap="$swap"; fi
    last_level="$level"
    sleep "$CHECK_INTERVAL_S"
  done
}

xml_text() {
  # XML parsers normalize a literal carriage return to a newline.
  printf '%s' "$1" | sed \
    -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g' \
    -e 's/"/\&quot;/g' -e "s/'/\\&apos;/g" -e $'s/\r/\\&#13;/g'
}

plist_content() {
  cat <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
	<key>Label</key>
	<string>$LABEL</string>
	<key>ProgramArguments</key>
	<array>
		<string>/bin/bash</string>
		<string>$(xml_text "$SCRIPT")</string>
		<string>run</string>
	</array>
	<key>RunAtLoad</key>
	<true/>
	<key>KeepAlive</key>
	<true/>
	<key>StandardErrorPath</key>
	<string>$(xml_text "$LOG.err")</string>
</dict>
</plist>
EOF
}

# Retries a command for up to five seconds.
wait_for() {
  local tries=10
  while [ "$tries" -gt 0 ]; do
    "$@" && return 0
    tries=$((tries - 1))
    sleep 0.5
  done
  return 1
}

agent_field() { launchctl print "$DOMAIN/$LABEL" 2>/dev/null | awk -v key="$1" '$1 == key && $2 == "=" { print $3; exit }'; }
agent_loaded() { launchctl print "$DOMAIN/$LABEL" >/dev/null 2>&1; }
agent_unloaded() { ! agent_loaded; }
agent_running() { [ "$(agent_field state)" = running ]; }
plist_current() { [ -f "$PLIST" ] && [ "$(cat "$PLIST")" = "$(plist_content)" ]; }

install_agent() (
  prepare_logs
  if plist_current && agent_running; then
    echo "memwatch is already running (pid $(agent_field pid))."
    return 0
  fi

  local staged_plist
  mkdir -p "$(dirname "$PLIST")"
  staged_plist="$(mktemp "$PLIST.XXXXXX")"
  trap 'rm -f -- "$staged_plist"' EXIT
  plist_content > "$staged_plist"
  plutil -lint "$staged_plist" >/dev/null
  # launchd opens stderr before the script can set its own umask.
  : >> "$LOG.err"

  if agent_loaded; then
    launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
    wait_for agent_unloaded || true
  fi
  mv -f -- "$staged_plist" "$PLIST"
  launchctl bootstrap "$DOMAIN" "$PLIST"
  # launchd can list the job a moment before its process starts.
  if ! wait_for agent_running; then
    echo "memwatch did not start. Inspect it with: launchctl print $DOMAIN/$LABEL" >&2
    exit 1
  fi
  echo "memwatch is running (pid $(agent_field pid)) and starts at every login."
  echo "Log: $LOG"
)

uninstall_agent() {
  launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
  rm -f "$PLIST"
  echo "memwatch stopped and removed. The log stays at $LOG."
}

check_agent() {
  if ! plist_current; then
    echo "The memwatch LaunchAgent is missing or out of date. Run make memwatch." >&2
    exit 1
  fi
  if ! agent_running; then
    echo "memwatch is installed but not running. Run make memwatch." >&2
    exit 1
  fi
  echo "memwatch is running (pid $(agent_field pid))."
}

show_status() {
  if agent_running; then
    echo "memwatch: running (pid $(agent_field pid)), checking every ${CHECK_INTERVAL_S}s"
  elif [ -f "$PLIST" ]; then
    echo "memwatch: installed but not running. Run make memwatch."
  else
    echo "memwatch: not installed. Run make memwatch to start it."
  fi
  echo "Now: pressure $(level_name "$(pressure_level)"), swap $(swap_mb used) MB, disk free $(disk_free_gb) GB"
  echo "Log: $LOG"
  if [ -f "$LOG" ] && grep -q '^=== .*reason:' "$LOG"; then
    echo 'Recent snapshots:'
    grep '^=== .*reason:' "$LOG" | tail -n 5 | sed 's/^=== /  /'
  else
    echo 'No snapshots in the log yet.'
  fi
}

if [ "$(uname -s)" != Darwin ]; then
  echo 'memwatch requires macOS.' >&2
  exit 1
fi

if [ "$#" -gt 1 ]; then
  usage >&2
  exit 2
fi

case "${1-status}" in
  status) show_status ;;
  install) install_agent ;;
  uninstall) uninstall_agent ;;
  check) check_agent ;;
  snapshot)
    prepare_logs
    rotate_log
    snapshot manual | tee -a "$LOG"
    ;;
  log)
    if [ -f "$LOG" ]; then tail -n 100 "$LOG"; else echo "No log yet at $LOG."; fi
    ;;
  run) run_loop ;;
  -h|--help|help) usage ;;
  *) usage >&2; exit 2 ;;
esac
