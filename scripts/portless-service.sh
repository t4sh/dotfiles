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

read_status() {
  status="$(NO_COLOR=1 portless service status)"
}

service_ready() {
  local setting sync_mode
  for setting in 'Installed: yes' 'Manager state: running' 'Proxy on 443: responding' \
    'HTTPS: yes' 'TLDs: .test' 'LAN mode: no' 'Unprivileged: no'; do
    grep -Fxq "  $setting" <<< "$status" || return 1
  done
  # An absent override leaves Portless's automatic hosts sync enabled.
  sync_mode="$(plutil -extract EnvironmentVariables.PORTLESS_SYNC_HOSTS raw \
    /Library/LaunchDaemons/sh.portless.proxy.plist 2>/dev/null)" || sync_mode=''
  [[ "$sync_mode" != 0 && "$sync_mode" != false ]]
}

read_status
if ! service_ready; then
  if [[ "$action" == install ]] && grep -Fxq '  Installed: no' <<< "$status"; then
    echo 'Installing the Portless startup service. Portless may request administrator authorization and restart its current proxy.'
    unset PORTLESS_LAN_IP
    PORTLESS_LAN=0 PORTLESS_UNPRIVILEGED=0 PORTLESS_SYNC_HOSTS=1 \
      portless service install --https --port 443 --tld test

    # launchd can report the job before the HTTPS listener is ready.
    for ((attempt = 0; attempt < 10; attempt++)); do
      read_status
      if service_ready; then break; fi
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
