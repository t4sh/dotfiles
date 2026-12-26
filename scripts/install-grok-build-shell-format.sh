#!/usr/bin/env bash
# Install a saved formatter from the same verified VSIX used on Windows.
set -euo pipefail

repo="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
id="${1:-foxundermoon.shell-format}"
case "$id" in
    foxundermoon.shell-format)
        url_prefix=https://github.com/foxundermoon/vs-shell-format/releases/download/
        ;;
    ahmadalli.vscode-nginx-conf)
        url_prefix=https://marketplace.visualstudio.com/_apis/public/gallery/publishers/ahmadalli/vsextensions/vscode-nginx-conf/
        ;;
    *) echo "Unsupported Grok Build formatter: $id" >&2; exit 2 ;;
esac
pin="$(awk -F '\t' -v id="$id" '$1 == "cursor" && $2 == id {
    print $3 "\t" $4 "\t" $5
}' "$repo/config/windows-extensions.tsv")"
IFS=$'\t' read -r extension url checksum <<< "$pin"
if [[ "$pin" == *$'\n'* || "${extension%@*}" != "$id" || "$url" != "$url_prefix"* ||
      ! "$checksum" =~ ^[[:xdigit:]]{64}$ ]]; then
    echo "Invalid Grok Build release declaration for $id." >&2
    exit 1
fi

if [[ "$id" == "foxundermoon.shell-format" && ! "${extension#*@}" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    echo 'Shell Format requires an explicit version pin.' >&2
    exit 1
fi

list_extensions() {
    if [[ "$extension" == *@* ]]; then
        grok-build --list-extensions --show-versions
    else
        grok-build --list-extensions
    fi
}

installed="$(list_extensions)"
if grep -Fxiq "$extension" <<< "$installed"; then
    echo "$extension is already installed in Grok Build."
    exit 0
fi

scratch="$(mktemp -d "${TMPDIR:-/tmp}/grok-build-formatter.XXXXXXXX")"
vsix="$scratch/$id.vsix"
trap 'rm -f -- "$vsix"; rmdir -- "$scratch"' EXIT
curl --fail --silent --show-error --location --compressed --retry 2 --output "$vsix" "$url"
printf '%s  %s\n' "$checksum" "$vsix" | shasum -a 256 --check
install_args=(--install-extension "$vsix")
if [[ "$extension" == *@* ]]; then install_args+=(--force); fi
grok-build "${install_args[@]}"
installed="$(list_extensions)"
grep -Fxiq "$extension" <<< "$installed" || {
    echo "Grok Build did not report the requested $extension." >&2
    exit 1
}
