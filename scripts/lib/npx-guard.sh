# shellcheck shell=bash
# Shell function survives project Node version changes (nvm reorders PATH).
npx() {
  local real
  if [ -n "${ZSH_VERSION:-}" ]; then
    real="$(whence -p npx)" || return
  else
    real="$(type -P npx)" || return
  fi
  "$HOME/.dotfiles/bin/npx-guard" "$real" "$@"
}
