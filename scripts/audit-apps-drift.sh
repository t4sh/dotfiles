#!/usr/bin/env bash
# Audit repo app/macOS preference snapshots against current system state.
#
# `make backup` is the only thing that refreshes apps/ and macos/ plists, so the
# restore payload silently ages every time a setting changes in an app's UI.
# scripts/audit-app-prefs.sh only checks those snapshots for secrets and machine
# paths; nothing compared them to the live domains. This is the apps.tsv
# equivalent of scripts/audit-brewfile.sh.
#
# `make backup` is capture -> sanitize -> commit, so this mirrors that pipeline:
# live exports are staged into a throwaway DOTFILES tree, run through the real
# scripts/sanitize-app-prefs.sh, and only then compared. That way every key the
# sanitizer strips by design (home paths, bookmarks, license state) is accounted
# for without restating its rules here.
#
# Volatile keys (window geometry, menu-bar placement, launch counters,
# update-check timestamps) are dropped by scripts/lib/plist_drift.py so the
# report only surfaces settings worth re-capturing.
#
# Usage:
#   scripts/audit-apps-drift.sh           check + exit non-zero on drift
#   scripts/audit-apps-drift.sh --check   same; skips cleanly when tooling absent
#   scripts/audit-apps-drift.sh --strict  also fails when managed apps are unconfigured
#   make apps-drift                       same, via Make
#   dot audit-apps-drift                  same, via the dispatcher
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
DOTFILES="${DOTFILES:-$(cd -- "$SCRIPT_DIR/.." && pwd -P)}"
MANIFEST="${APPS_MANIFEST:-$DOTFILES/apps.tsv}"
HELPER="$DOTFILES/scripts/lib/plist_drift.py"
SANITIZER="$DOTFILES/scripts/sanitize-app-prefs.sh"

CHECK=0
STRICT=0
MACHINE_STATUS=0
while (($# > 0)); do
  case "$1" in
    -c|--check) CHECK=1 ;;
    --strict) STRICT=1 ;;
    --machine-status) MACHINE_STATUS=1 ;;
    -h|--help)
      echo "usage: audit-apps-drift.sh [--check] [--strict] [--machine-status]"
      exit 0
      ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done

info() { printf '\033[36m==>\033[0m %s\n' "$*"; }
ok()   { printf '\033[32m  ✓\033[0m %s\n' "$*"; }
warn() { printf '\033[33m  ⚠\033[0m %s\n' "$*"; }
die()  { printf '\033[31merror:\033[0m %s\n' "$*" >&2; exit 1; }

skip_or_die() {
  if [[ $CHECK -eq 1 ]]; then
    warn "$1 — app preference drift audit skipped"
    (( MACHINE_STATUS == 1 )) && exit 3
    exit 0
  fi
  die "$1"
}

command -v python3 >/dev/null 2>&1 || skip_or_die "python3 not on PATH"
[[ -f "$HELPER" ]] || skip_or_die "$HELPER not found"
[[ -f "$MANIFEST" ]] || skip_or_die "$MANIFEST not found"
APPS_MANIFEST="$MANIFEST" bash "$DOTFILES/scripts/validate-manifests.sh" apps

workdir="$(mktemp -d -t apps-drift.XXXXXX)"
stage="$workdir/stage"
report="$workdir/report"
trap 'rm -rf "$workdir"' EXIT
: > "$report"
mkdir -p "$stage"

# The sanitizer reads .node-version to rewrite Sublime paths; give the throwaway
# tree the same value so it behaves exactly as it does during `make backup`.
cp "$DOTFILES/.node-version" "$stage/.node-version" 2>/dev/null || true

compared=0
drifted=0
missing=0
unconfigured=0

# Pass 1 — stage live exports at their manifest-relative paths.
staged_rows=()
while IFS= read -r manifest_line || [[ -n "${manifest_line:-}" ]]; do
  IFS=$'\t' read -r domain label plist _rest <<< "$manifest_line"
  # Skip comments and blank rows, matching the symlinks.tsv/apps.tsv contract.
  case "$domain" in ''|'#'*) continue ;; esac
  [[ -n "$plist" ]] || continue
  label="${label:-$domain}"
  # These manifest-only domains have no reviewed public snapshots yet.
  case "$plist" in
    macos/services.plist|macos/trackpad.plist|macos/bluetooth-trackpad.plist|macos/mouse.plist|macos/bluetooth-mouse.plist) continue ;;
  esac

  if [[ ! -f "$DOTFILES/$plist" ]]; then
    printf '  ✗ %s — repo snapshot missing: %s\n' "$label" "$plist" >> "$report"
    missing=$((missing + 1))
    continue
  fi

  live="$stage/$plist"
  mkdir -p "$(dirname "$live")"
  if ! defaults export "$domain" "$live" 2>/dev/null; then
    printf '  ⚠ %s (%s) — could not read live domain\n' "$label" "$domain" >> "$report"
    unconfigured=$((unconfigured + 1))
    continue
  fi

  # An empty live domain means the app has no prefs yet (never launched, or
  # pre-restore on a fresh Mac). That is not drift.
  plist_view="$(plutil -p "$live" 2>/dev/null || true)"
  if [[ ! -s "$live" ]] || ! rg -q '[^[:space:]{}]' <<< "$plist_view"; then
    printf '  ⚠ %s (%s) — no live preferences yet (app not launched?)\n' "$label" "$domain" >> "$report"
    unconfigured=$((unconfigured + 1))
    rm -f "$live"
    continue
  fi

  staged_rows+=("$domain"$'\t'"$label"$'\t'"$plist")
done < "$MANIFEST"

# Check the account path before the public sanitizer removes it.
if [[ -f "$stage/apps/iina/iina.plist" ]]; then
  iina_capture_dir="$(plutil -extract screenShotFolder raw -o - "$stage/apps/iina/iina.plist" 2>/dev/null || true)"
  saved_capture_dir="$(python3 "$DOTFILES/scripts/macos-preferences.py" capture-dir)"
  saved_capture_dir="${DOTFILES_CAPTURE_DIR:-$saved_capture_dir}"
  [[ -n "$saved_capture_dir" ]] || saved_capture_dir="$(python3 "$DOTFILES/scripts/macos-preferences.py" fallback-dir)"
  if [[ "$saved_capture_dir" != /* || -z "${saved_capture_dir//\//}" || "$iina_capture_dir" != "$saved_capture_dir" ]]; then
    printf '  ✗ IINA Screengrabs folder differs from the macOS screenshot policy\n' >> "$report"
    drifted=$((drifted + 1))
  fi
fi

# Irregular repo-captured surfaces that do not fit apps.tsv.
stage_defaults() {
  local domain="$1" label="$2" plist="$3" live
  if [[ ! -f "$DOTFILES/$plist" ]]; then
    printf '  ✗ %s — repo snapshot missing: %s\n' "$label" "$plist" >> "$report"
    missing=$((missing + 1))
    return
  fi
  live="$stage/$plist"
  mkdir -p "$(dirname "$live")"
  if defaults export "$domain" "$live" 2>/dev/null; then
    staged_rows+=("$domain"$'\t'"$label"$'\t'"$plist")
  else
    printf '  ⚠ %s (%s) — could not read live domain\n' "$label" "$domain" >> "$report"
    unconfigured=$((unconfigured + 1))
  fi
}

# Compare the managed display key, without treating uncaptured primary keys as drift.
dato_primary="$HOME/Library/Containers/com.sindresorhus.Dato/Data/Library/Preferences/com.sindresorhus.Dato.plist"
if [[ ! -f "$DOTFILES/apps/dato/display.plist" ]]; then
  printf '  ✗ Dato display — repo snapshot missing\n' >> "$report"
  missing=$((missing + 1))
elif dato_format="$(plutil -extract dateTimeFormat raw -o - "$dato_primary" 2>/dev/null)"; then
  mkdir -p "$stage/apps/dato"
  plutil -create xml1 "$stage/apps/dato/display.plist"
  plutil -insert dateTimeFormat -string "$dato_format" "$stage/apps/dato/display.plist"
  staged_rows+=("dato-display"$'\t'"Dato custom date/time format"$'\t'"apps/dato/display.plist")
else
  printf '  ⚠ Dato display — live custom date/time format unavailable\n' >> "$report"
  unconfigured=$((unconfigured + 1))
fi
stage_defaults "com.apple.Terminal" "Terminal" "apps/terminal/terminal.plist"
# Editor and Dock snapshots are curated public templates.

# Elyx is a curated editor-only snapshot. Agent preferences remain private.
if [[ ! -f "$DOTFILES/apps/elyx/settings.json" ]]; then
  printf '  ✗ Elyx editor preferences — repo snapshot missing\n' >> "$report"
  missing=$((missing + 1))
else
  elyx_capture_status=0
  python3 "$SCRIPT_DIR/elyx-settings.py" capture --kind editor \
    --snapshot "$stage/apps/elyx/settings.json" || elyx_capture_status=$?
  case "$elyx_capture_status" in
    0)
      compared=$((compared + 1))
      if ! cmp -s "$stage/apps/elyx/settings.json" "$DOTFILES/apps/elyx/settings.json"; then
        printf '  ✗ Elyx editor preferences — differs from saved snapshot\n' >> "$report"
        drifted=$((drifted + 1))
      fi ;;
    3)
      printf '  ⚠ Elyx preferences unavailable\n' >> "$report"
      unconfigured=$((unconfigured + 1)) ;;
    *)
      printf '  ✗ Elyx preferences could not be staged\n' >> "$report"
      missing=$((missing + 1)) ;;
  esac
fi

# Cursor CLI attribution is a portable, selective snapshot rather than a template.
if [[ ! -f "$DOTFILES/apps/cursor/cli-config.json" ]]; then
  printf '  ✗ Cursor CLI attribution — repo snapshot missing\n' >> "$report"
  missing=$((missing + 1))
elif [[ -f "$HOME/.cursor/cli-config.json" ]]; then
  if python3 "$SCRIPT_DIR/cursor-cli-settings.py" check --snapshot "$DOTFILES/apps/cursor/cli-config.json" >"$workdir/cursor-cli.log" 2>&1; then
    compared=$((compared + 1))
  else
    printf '  ✗ Cursor CLI attribution — differs from saved snapshot\n' >> "$report"
    drifted=$((drifted + 1))
  fi
else
  printf '  ⚠ Cursor CLI attribution — live config unavailable\n' >> "$report"
  unconfigured=$((unconfigured + 1))
fi

# Pass 2 — apply the real sanitizer to the staged copies, never to the repo.
if [[ -f "$SANITIZER" ]]; then
  if ! DOTFILES="$stage" bash "$SANITIZER" >"$workdir/sanitize.log" 2>&1; then
    warn "sanitize-app-prefs.sh failed on staged exports; audit is inconclusive"
    sed 's/^/    /' "$workdir/sanitize.log" >&2
    missing=$((missing + 1))
  fi
else
  warn "$SANITIZER not found; audit is inconclusive"
  missing=$((missing + 1))
fi

# Pass 3 — compare sanitized live exports against the committed snapshots.
for row in ${staged_rows+"${staged_rows[@]}"}; do
  IFS=$'\t' read -r domain label plist <<< "$row"
  compared=$((compared + 1))
  keys="$workdir/${domain}.keys"
  set +e
  python3 "$HELPER" "$stage/$plist" "$DOTFILES/$plist" > "$keys" 2>"$workdir/${domain}.err"
  status=$?
  set -e

  # A drift verdict must come with a key-level report. Empty output alongside
  # exit 1 means the helper itself failed, so never silently call that drift.
  if (( status == 1 )) && [[ -s "$keys" ]]; then
    drifted=$((drifted + 1))
    printf '  ✗ %s (%s) → %s\n' "$label" "$domain" "$plist" >> "$report"
    cat "$keys" >> "$report"
  elif (( status != 0 )); then
    missing=$((missing + 1))
    printf '  ✗ %s (%s) — comparison failed: %s\n' \
      "$label" "$domain" "$(tr '\n' ' ' < "$workdir/${domain}.err")" >> "$report"
  fi
done

if (( drifted == 0 && missing == 0 )); then
  ok "app preference snapshots in sync with system state ($compared surface(s) compared)"
  if (( unconfigured > 0 )); then
    info "$unconfigured domain(s) have no live preferences yet"
    rg '^  ⚠' "$report" || true
    (( STRICT == 0 )) || exit 1
  fi
  exit 0
fi

warn "app preference snapshot drift detected vs current system state"
echo
info "$compared surface(s) compared; $drifted drifted, $missing unreadable/missing"
echo
cat "$report"
echo
info "recommended fixes"
echo "  - re-capture live preferences into the repo: make backup"
echo "  - or revert unwanted local changes: make restore-apps"
echo "  - machine-local keys belong in scripts/sanitize-app-prefs.sh"
echo "  - volatile keys belong in scripts/lib/plist_drift.py"
exit 1
