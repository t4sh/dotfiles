#!/usr/bin/env bash
set -euo pipefail

case "${1:-}" in
  install|check) action="$1" ;;
  *) echo 'Usage: portless-service.sh install|check' >&2; exit 2 ;;
esac

if [[ "$(uname -s)" != Darwin ]]; then
  echo 'Portless startup setup requires macOS.' >&2
  exit 1
fi
if ! command -v portless >/dev/null 2>&1; then
  echo 'Portless is missing. Run make brew-core, then make portless-service.' >&2
  exit 1
fi
if ! command -v python3 >/dev/null 2>&1; then
  echo 'Python 3 is required to check the Portless LaunchDaemon plist. Run make brew-core.' >&2
  exit 1
fi

read_status() {
  status="$(NO_COLOR=1 portless service status)"
}

service_ready() {
  local setting sync_mode
  local daemon=/Library/LaunchDaemons/sh.portless.proxy.plist
  for setting in 'Installed: yes' 'Manager state: running' 'Proxy on 443: responding' \
    'HTTPS: yes' 'TLDs: .test' 'LAN mode: no' 'Unprivileged: no'; do
    grep -Fxq "  $setting" <<< "$status" || return 1
  done
  if ! sync_mode="$(python3 - "$daemon" 2>/dev/null <<'PY'
import plistlib
import sys

with open(sys.argv[1], "rb") as daemon:
    plist = plistlib.load(daemon)
if not isinstance(plist, dict):
    sys.exit(1)
environment = plist.get("EnvironmentVariables", {})
if not isinstance(environment, dict):
    sys.exit(1)
# Without an override, Portless enables automatic hosts sync.
override = environment.get("PORTLESS_SYNC_HOSTS", True)
if not isinstance(override, (str, int, bool)):
    sys.exit(1)
print("disabled" if override in (0, "0", "false") else "enabled")
PY
  )"; then
    echo "Cannot read a valid Portless LaunchDaemon plist: $daemon" >&2
    return 1
  fi
  [[ "$sync_mode" == enabled ]]
}

read_status
if ! service_ready 2>/dev/null; then
  if [[ "$action" == install ]] && grep -Fxq '  Installed: no' <<< "$status"; then
    echo 'Installing the Portless startup service. Portless may request administrator authorization and restart its current proxy.'
    unset PORTLESS_LAN_IP
    PORTLESS_LAN=0 PORTLESS_UNPRIVILEGED=0 PORTLESS_SYNC_HOSTS=1 \
      portless service install --https --port 443 --tld test

    # launchd can report the job before the HTTPS listener is ready.
    for ((attempt = 0; attempt < 10; attempt++)); do
      read_status
      if service_ready 2>/dev/null; then break; fi
      sleep 1
    done
  fi

  if ! service_ready; then
    printf '%s\n' "$status" >&2
    echo 'Expected a running Portless startup service with .test, HTTPS port 443, and automatic hosts sync.' >&2
    if grep -Fxq '  Installed: no' <<< "$status"; then
      echo 'Run make portless-service to install it.' >&2
    else
      echo 'Review the existing service before restarting or replacing it with portless service install.' >&2
    fi
    exit 1
  fi
fi

echo 'Portless startup service is running with .test, HTTPS port 443, and automatic hosts sync.'
