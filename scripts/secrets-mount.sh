#!/usr/bin/env bash
# Verify and open the persistent vault, with a legacy portable fallback.

set -euo pipefail

LOCAL_DIR="${DOTFILES_LOCAL_DIR:-$HOME/.dotfiles-local}"
DEST_CACHE="$LOCAL_DIR/backup.destination"

case "${1:-}" in
  -h|--help)
    echo "usage: secrets-mount.sh [vault-destination]"
    exit 0
    ;;
esac

DEST="${1:-${DOTFILES_BACKUP_DEST:-}}"
if [[ -z "$DEST" && -f "$DEST_CACHE" ]]; then
  DEST="$(<"$DEST_CACHE")"
fi
[[ -n "$DEST" ]] || {
  echo "vault destination is not configured — set DOTFILES_BACKUP_DEST, pass it as an argument, or create $DEST_CACHE" >&2
  exit 1
}
DEST="${DEST/#\~/$HOME}"
[[ "$DEST" == /* && -d "$DEST" ]] || {
  echo "vault destination must be an existing absolute directory: $DEST" >&2
  exit 1
}
DEST="$(cd -- "$DEST" && pwd -P)"

open_readonly_volume() {
  local mount_point
  # attach can return an existing mount. Check its actual device and mode
  # before handing Finder the volume path, which may have a numeric suffix.
  mount_point="$(hdiutil attach -readonly -noautoopen -plist "$1" | python3 -c '
import plistlib, subprocess, sys
entities = plistlib.loads(sys.stdin.buffer.read())["system-entities"]
volumes = [entry for entry in entities if entry.get("mount-point")]
if len(volumes) != 1:
    sys.exit("Expected one mounted vault volume; Finder was not opened.")
volume = volumes[0]
device = volume["dev-entry"]
mount = volume["mount-point"]
info = plistlib.loads(subprocess.check_output(["diskutil", "info", "-plist", device]))
if (info.get("DeviceNode") != device or info.get("MountPoint") != mount
        or info.get("WritableMedia") is not False or info.get("WritableVolume") is not False):
    sys.exit("Could not confirm a read-only vault mount. Eject the vault and retry.")
print(mount)
')" || return 1
  open -a Finder "$mount_point"
}

if [[ -f "$DEST/DotfilesSecrets.dmg" ]]; then
  SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
  python3 "$SCRIPT_DIR/vault-integrity.py" check-image "$DEST/DotfilesSecrets.dmg"
  open_readonly_volume "$DEST/DotfilesSecrets.dmg"
  exit 0
fi
VAULT=""
while IFS= read -r candidate; do
  candidate_base="${candidate%.dmg}"
  if [[ -f "$candidate_base.json" && -f "$candidate_base.sha256" ]]; then
    VAULT="$candidate"
    break
  fi
done < <(
  find "$DEST" -maxdepth 1 -type f \
    -name 'DotfilesSecrets-????????-??????.dmg' -print | LC_ALL=C sort -r
)
[[ -n "$VAULT" && -f "$VAULT" ]] || {
  echo "no completed portable vault set found in $DEST — run 'make secrets-backup'" >&2
  exit 1
}
CHECKSUM="${VAULT%.dmg}.sha256"

read -r expected recorded_filename _ < "$CHECKSUM"
[[ "$expected" =~ ^[[:xdigit:]]{64}$ ]] || {
  echo "invalid portable vault checksum: $CHECKSUM" >&2
  exit 1
}
[[ "$recorded_filename" == "$(basename "$VAULT")" ]] || {
  echo "portable vault checksum names the wrong image: $CHECKSUM" >&2
  exit 1
}
actual="$(shasum -a 256 "$VAULT" | awk '{print $1}')"
[[ "$expected" == "$actual" ]] || {
  echo "portable vault checksum mismatch: $VAULT" >&2
  exit 1
}
open_readonly_volume "$VAULT"
