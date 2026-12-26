#!/usr/bin/env bash
# Windows uses native entry points; reject before any Unix-path mutation.
case "${OS:-}:$(uname -s)" in
  Windows_NT:*|*:MINGW*|*:MSYS*) echo 'This is a macOS workflow. On Windows run bin/dot.cmd help.' >&2; exit 2 ;;
esac
# Phased Brewfile operations. npm globals install into the .node-version prefix, and
# retired app declarations are kept out of the declarative Brewfile.
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
DOTFILES="${DOTFILES:-$(cd -- "$SCRIPT_DIR/.." && pwd -P)}"
BREWFILE="${BREWFILE:-$DOTFILES/Brewfile}"
RETIRED_MAS_IDS="${DOTFILES_RETIRED_MAS_IDS:-$DOTFILES/config/retired-mas-ids.tsv}"
NODE_VERSION_FILE="${DOTFILES_NODE_VERSION_FILE:-$DOTFILES/.node-version}"

die() { printf '\033[31merror:\033[0m %s\n' "$*" >&2; exit 1; }
warn() { printf '\033[33m  ⚠\033[0m %s\n' "$*"; }

usage() {
  cat <<'EOF'
usage: scripts/brewfile.sh {core|apps|base|npm|mas|mas-optional|check|check-selected|dump|inventory|upgrade-formulae|upgrade-casks|upgrade-mas} [destination]

  core   install taps and formulae required by the bootstrap
  apps   install APP_GROUPS (default all); explicit groups also include essentials
  base   run core, then apps (backward-compatible strict aggregate)
  npm    install npm globals under the pinned .node-version runtime, then enable Corepack
  mas    install current App Store declarations only
  mas-optional  confirm App Store readiness interactively; otherwise defer
  check  check installed Brewfile entries with pinned Node active
  check-selected  check baseline packages plus APP_GROUPS; deferred apps are excluded
  dump   generate a backup Brewfile, retaining deferred declarations
  inventory  generate installed declarations only, filtering retired apps
  upgrade-formulae  upgrade formulae after checking for retired installations
  upgrade-casks  upgrade installed casks whose names are outside the retirement list
  upgrade-mas  upgrade installed App Store apps outside the retirement holds
EOF
}

[[ -f "$BREWFILE" ]] || die "Brewfile not found: $BREWFILE"
[[ -f "$RETIRED_MAS_IDS" ]] || die "retired app manifest not found: $RETIRED_MAS_IDS"

filter_retired_apps() {
  local input="$1" mode="${2:-keep}"
  awk -F '\t' -v mode="$mode" '
    function package_token(name) {
      sub(/^.*\//, "", name)
      return name
    }
    FILENAME == ARGV[1] {
      if ($1 ~ /^[0-9]+$/) {
        mas[$1] = 1
        if ($4 == "hold-updates") held_mas[$1] = 1
      }
      if ($1 ~ /^(brew|cask):/) held_brew[$1] = 1
      next
    }
    mode == "upgrade-casks" || mode == "installed-formula-holds" {
      kind = mode == "upgrade-casks" ? "cask" : "brew"
      held = (kind ":" package_token($0)) in held_brew
      if ($0 ~ /^[[:alnum:]][[:alnum:]_.@+-]*(\/[[:alnum:]][[:alnum:]_.@+-]*)*$/ &&
          held == (mode == "installed-formula-holds")) print
      next
    }
    mode == "upgrade-mas" {
      line = $0
      sub(/^[[:space:]]+/, "", line)
      split(line, parts, /[[:space:]]+/)
      if (parts[1] ~ /^[0-9]+$/ && !(parts[1] in held_mas)) print parts[1]
      next
    }
    {
      retired = 0
      name = $0
      if (match(name, /^[[:space:]]*(brew|cask)[[:space:]]+"/)) {
        kind = name ~ /^[[:space:]]*brew[[:space:]]/ ? "brew" : "cask"
        name = substr(name, RLENGTH + 1)
        sub(/".*$/, "", name)
        retired = (kind ":" package_token(name)) in held_brew
      } else if ($0 ~ /^[[:space:]]*mas[[:space:]]/ && match($0, /id:[[:space:]]*[0-9]+/)) {
        id = substr($0, RSTART, RLENGTH)
        sub(/^id:[[:space:]]*/, "", id)
        retired = id in mas
      }
      if (mode == "report") {
        if (retired) print FNR ":" $0
      } else if (!retired) print
    }
  ' "$RETIRED_MAS_IDS" "$input"
}

assert_retired_apps_absent() {
  local violations
  violations="$(filter_retired_apps "$BREWFILE" report)"
  [[ -z "$violations" ]] || die "Brewfile contains retired apps:
$violations"
}

activate_pinned_node() {
  local node_pinned nvm_sh
  [[ -f "$NODE_VERSION_FILE" ]] || die "Node version file not found: $NODE_VERSION_FILE"
  node_pinned="$(tr -d '[:space:]' < "$NODE_VERSION_FILE")"
  [[ -n "$node_pinned" ]] || die "Node version file is empty: $NODE_VERSION_FILE"
  export NVM_DIR="${NVM_DIR:-$HOME/.nvm}"
  nvm_sh="${DOTFILES_NVM_SH:-$(brew --prefix 2>/dev/null)/opt/nvm/nvm.sh}"
  [[ -s "$nvm_sh" ]] || die "nvm.sh not found: $nvm_sh (run: make node)"
  # shellcheck disable=SC1090
  . "$nvm_sh"
  nvm use --silent "$node_pinned" >/dev/null || die "pinned Node $node_pinned is not installed (run: make node)"
}

preserve_curated_mas_on_empty_dump() {
  local input="$1" output="$2" curated_count dumped_count
  curated_count="$(awk '/^[[:space:]]*mas[[:space:]]+/ { count++ } END { print count + 0 }' "$BREWFILE")"
  dumped_count="$(awk '/^[[:space:]]*mas[[:space:]]+/ { count++ } END { print count + 0 }' "$input")"

  if [[ "$curated_count" -eq 0 || "$dumped_count" -gt 0 ]]; then
    cp "$input" "$output"
    return
  fi

  warn "brew bundle dump returned zero MAS entries; preserving $curated_count curated App Store declarations"
  awk '
    NR == FNR {
      if ($0 ~ /^[[:space:]]*mas[[:space:]]+/) mas[++mas_count] = $0
      next
    }
    !inserted && $0 ~ /^[[:space:]]*(vscode|uv|npm)[[:space:]]+/ {
      for (i = 1; i <= mas_count; i++) print mas[i]
      inserted = 1
    }
    { print }
    END {
      if (!inserted) for (i = 1; i <= mas_count; i++) print mas[i]
    }
  ' "$BREWFILE" "$input" > "$output"
}

preserve_curated_on_empty_dump() {
  local kind="$1" input="$2" output="$3" curated_count dumped_count
  curated_count="$(awk -v k="$kind" '$0 ~ "^[[:space:]]*" k "[[:space:]]+" { count++ } END { print count + 0 }' "$BREWFILE")"
  dumped_count="$(awk -v k="$kind" '$0 ~ "^[[:space:]]*" k "[[:space:]]+" { count++ } END { print count + 0 }' "$input")"

  if [[ "$curated_count" -eq 0 || "$dumped_count" -gt 0 ]]; then
    cp "$input" "$output"
    return
  fi

  warn "brew bundle dump returned zero $kind entries; preserving $curated_count curated declarations"
  awk -v k="$kind" '
    NR == FNR {
      if ($0 ~ "^[[:space:]]*" k "[[:space:]]+") keep[++keep_count] = $0
      next
    }
    { print }
    END { for (i = 1; i <= keep_count; i++) print keep[i] }
  ' "$BREWFILE" "$input" > "$output"
}

merge_curated_declarations() {
  local curated="$1" dumped="$2" output="$3" preserve_missing="${4:-1}"
  awk -v preserve_missing="$preserve_missing" -v preserve_tools="${DOTFILES_BREWFILE_PRESERVE_EMPTY_KINDS:-0}" '
    function declaration_key(line, normalized, kind, rest, name, id) {
      normalized = line
      sub(/^[[:space:]]*/, "", normalized)
      if (normalized !~ /^(tap|brew|cask|mas|vscode|uv|npm)[[:space:]]+"/) return ""
      kind = normalized
      sub(/[[:space:]].*$/, "", kind)
      if (kind == "mas") {
        id = normalized
        sub(/^.*id:[[:space:]]*/, "", id)
        sub(/[^0-9].*$/, "", id)
        if (id ~ /^[0-9]+$/) return kind SUBSEP id
      }
      rest = normalized
      sub(/^[^"]*"/, "", rest)
      name = rest
      sub(/".*$/, "", name)
      return kind SUBSEP name
    }
    NR == FNR {
      key = declaration_key($0)
      if (key != "") {
        if (!(key in curated)) ordered[++count] = key
        curated[key] = $0
      }
      next
    }
    {
      key = declaration_key($0)
      if (key != "" && key in curated) print curated[key]
      else print
      if (key != "") seen[key] = 1
    }
    END {
      # A backup discovers installed packages; absence is not retirement.
      for (i = 1; preserve_missing == "1" && i <= count; i++) {
        key = ordered[i]
        split(key, parts, SUBSEP)
        # Keep the existing strict uv/npm inventory mode outside make backup.
        if (!(key in seen) && (preserve_tools == "1" || (parts[1] != "uv" && parts[1] != "npm"))) print curated[key]
      }
    }
  ' "$curated" "$dumped" > "$output"
}

check_installed_entries() {
  DOTFILES_CHECK_FILTERED="$(mktemp "${TMPDIR:-/tmp}/dotfiles-brew-check.XXXXXX")"
  DOTFILES_CHECK_EXPECTED="$(mktemp "${TMPDIR:-/tmp}/dotfiles-brew-expected.XXXXXX")"
  DOTFILES_CHECK_ACTUAL="$(mktemp "${TMPDIR:-/tmp}/dotfiles-brew-actual.XXXXXX")"
  DOTFILES_CHECK_MISSING="$(mktemp "${TMPDIR:-/tmp}/dotfiles-brew-missing.XXXXXX")"
  trap 'rm -f -- "$DOTFILES_CHECK_FILTERED" "$DOTFILES_CHECK_EXPECTED" "$DOTFILES_CHECK_ACTUAL" "$DOTFILES_CHECK_MISSING"' EXIT HUP INT TERM

  # Homebrew Bundle may select a VS Code-family launcher other than `code`, and
  # its MAS check treats pending updates as missing. Keep Bundle responsible for
  # the package types it can identify reliably, then check these two inventories
  # directly. Bootstrap completeness means declared entries are present; day-2
  # upgrades remain topgrade/Homebrew's responsibility.
  awk '!/^[[:space:]]*(vscode|mas)[[:space:]]+/' "$BREWFILE" > "$DOTFILES_CHECK_FILTERED"
  brew bundle check --no-upgrade --verbose --file="$DOTFILES_CHECK_FILTERED"

  awk -F '"' '/^[[:space:]]*vscode[[:space:]]+/ { print tolower($2) }' "$BREWFILE" \
    | LC_ALL=C sort -u > "$DOTFILES_CHECK_EXPECTED"
  if [[ -s "$DOTFILES_CHECK_EXPECTED" ]]; then
    command -v code >/dev/null 2>&1 || die "VS Code CLI missing; run: make brew-apps"
    code --list-extensions \
      | tr '[:upper:]' '[:lower:]' \
      | LC_ALL=C sort -u > "$DOTFILES_CHECK_ACTUAL" || die "could not query installed VS Code extensions"
    comm -23 "$DOTFILES_CHECK_EXPECTED" "$DOTFILES_CHECK_ACTUAL" > "$DOTFILES_CHECK_MISSING"
    [[ ! -s "$DOTFILES_CHECK_MISSING" ]] || die "declared VS Code extensions missing:
$(sed 's/^/  - /' "$DOTFILES_CHECK_MISSING")"
  fi

  sed -nE 's/^[[:space:]]*mas[[:space:]].*id:[[:space:]]*([0-9]+).*$/\1/p' "$BREWFILE" \
    | LC_ALL=C sort -u > "$DOTFILES_CHECK_EXPECTED"
  if [[ -s "$DOTFILES_CHECK_EXPECTED" ]]; then
    command -v mas >/dev/null 2>&1 || die "mas missing; run: make brew-base"
    mas list \
      | awk '$1 ~ /^[0-9]+$/ { print $1 }' \
      | LC_ALL=C sort -u > "$DOTFILES_CHECK_ACTUAL" || die "could not query installed App Store receipts"
    comm -23 "$DOTFILES_CHECK_EXPECTED" "$DOTFILES_CHECK_ACTUAL" > "$DOTFILES_CHECK_MISSING"
    [[ ! -s "$DOTFILES_CHECK_MISSING" ]] || die "declared App Store apps missing (IDs):
$(sed 's/^/  - /' "$DOTFILES_CHECK_MISSING")"
  fi

  echo "The Brewfile's declared entries are installed."
}

run_optional_mas() {
  local readiness="${DOTFILES_MAS_SIGNED_IN:-}" reply=""

  case "$readiness" in
    1|true|yes) DOTFILES="$DOTFILES" BREWFILE="$BREWFILE" "$0" mas; return ;;
    0|false|no)
      warn "App Store phase deferred; sign in, then run: make brew-mas"
      return
      ;;
    '') ;;
    *) die "DOTFILES_MAS_SIGNED_IN must be 1/0, true/false, or yes/no" ;;
  esac

  # mas 7 has no supported account-status command. `mas list` only reads local
  # receipts and succeeds while signed out, so do not pretend it is a sign-in
  # probe. Ask in an interactive shell and fail open to the documented explicit
  # follow-on everywhere else.
  if [[ -t 0 ]]; then
    printf '→ App Store signed in; run the MAS phase now? (y/N) '
    IFS= read -r reply || reply=""
  fi
  if [[ "$reply" =~ ^[Yy]$ ]]; then
    DOTFILES="$DOTFILES" BREWFILE="$BREWFILE" "$0" mas
  else
    warn "App Store phase deferred; sign in, then run: make brew-mas"
  fi
}

assert_retired_apps_absent

case "${1:-}" in
  core)
    awk '/^[[:space:]]*(tap|brew|uv)[[:space:]]+/' "$BREWFILE" | brew bundle --file=-
    ;;
  apps)
    selected="$(mktemp "${TMPDIR:-/tmp}/dotfiles-apps.XXXXXX")"
    trap 'rm -f -- "$selected"' EXIT HUP INT TERM
    # Validate completely before Homebrew can consume any declarations.
    python3 "$SCRIPT_DIR/app_groups.py" project --brewfile "$BREWFILE" > "$selected"
    if [[ -s "$selected" ]]; then
      # Homebrew Bundle can select Cursor as a fallback when code is missing.
      awk '!/^[[:space:]]*vscode[[:space:]]+/' "$selected" | brew bundle --file=-
      extensions=()
      while IFS= read -r extension; do
        extensions+=(--install-extension "$extension")
      done < <(awk -F '"' '/^[[:space:]]*vscode[[:space:]]+/ {print $2}' "$selected")
      if (( ${#extensions[@]} )); then
        command -v code >/dev/null 2>&1 || die "VS Code CLI missing; install Visual Studio Code before restoring its extensions"
        code "${extensions[@]}"
      fi
    else
      echo 'App installation deferred (APP_GROUPS=none).'
    fi
    ;;
  base)
    DOTFILES="$DOTFILES" BREWFILE="$BREWFILE" "$0" core
    DOTFILES="$DOTFILES" BREWFILE="$BREWFILE" "$0" apps
    ;;
  npm)
    activate_pinned_node
    # Keep Brewfile as the inventory. Bundle's install subprocess can pick
    # Homebrew's Node interpreter, so run npm directly with the pinned Node.
    npm_list="$(brew bundle list --npm --file="$BREWFILE")"
    [[ -n "$npm_list" ]] || exit 0
    npm_packages=()
    while IFS= read -r package; do
      if [[ -n "$package" ]]; then
        npm_packages+=("$package")
      fi
    done <<< "$npm_list"
    # Match Bundle's install policy: skip lifecycle scripts and releases
    # younger than one day.
    "$NVM_BIN/node" "$NVM_BIN/npm" install --global --ignore-scripts --min-release-age=1 \
      --prefix "${NVM_BIN%/bin}" -- "${npm_packages[@]}"
    "$NVM_BIN/corepack" enable
    ;;
  mas)
    command -v mas >/dev/null 2>&1 || die "mas missing; run: make brew-base"
    awk '/^[[:space:]]*mas[[:space:]]+/' "$BREWFILE" | brew bundle --file=-
    ;;
  mas-optional)
    run_optional_mas
    ;;
  check)
    activate_pinned_node
    check_installed_entries
    ;;
  check-selected)
    selected="$(mktemp "${TMPDIR:-/tmp}/dotfiles-selected-check.XXXXXX")"
    trap 'rm -f -- "$selected"' EXIT HUP INT TERM
    python3 "$SCRIPT_DIR/app_groups.py" check-project --brewfile "$BREWFILE" > "$selected"
    DOTFILES="$DOTFILES" BREWFILE="$selected" bash "$0" check
    ;;
  dump|inventory)
    [[ -n "${2:-}" ]] || die "$1 requires a destination path"
    activate_pinned_node
    destination_dir="$(dirname "$2")"
    mkdir -p "$destination_dir"
    tmp="$(mktemp "${TMPDIR:-/tmp}/dotfiles-brewfile.XXXXXX")"
    filtered="$(mktemp "$destination_dir/.dotfiles-brewfile-filtered.XXXXXX")"
    merged="$(mktemp "$destination_dir/.dotfiles-brewfile-merged.XXXXXX")"
    cleanup_dump() {
      rm -f -- "$tmp"
      [[ -z "$filtered" ]] || rm -f -- "$filtered"
      [[ -z "$merged" ]] || rm -f -- "$merged"
    }
    trap cleanup_dump EXIT HUP INT TERM
    brew bundle dump --file="$tmp" --force --no-vscode
    filter_retired_apps "$tmp" | awk '!/^[[:space:]]*vscode[[:space:]]+/' > "$filtered"
    if command -v code >/dev/null 2>&1; then
      code --list-extensions | awk '
        /^[[:alnum:]][[:alnum:]-]*\.[[:alnum:]][[:alnum:]_.-]*$/ {
          printf "vscode \"%s\"\n", tolower($0)
        }
      ' >> "$filtered"
    fi
    if [[ "$1" == "inventory" ]]; then
      # Audits must observe absence, even when backup preservation is enabled.
      merge_curated_declarations "$BREWFILE" "$filtered" "$merged" 0
    else
      preserve_curated_mas_on_empty_dump "$filtered" "$tmp"
      if [[ "${DOTFILES_BREWFILE_PRESERVE_EMPTY_KINDS:-0}" == "1" ]]; then
        preserve_curated_on_empty_dump uv "$tmp" "$filtered"
        preserve_curated_on_empty_dump npm "$filtered" "$tmp"
      fi
      merge_curated_declarations "$BREWFILE" "$tmp" "$merged"
    fi
    mv "$merged" "$2"
    merged=""
    ;;
  upgrade-formulae)
    command -v brew >/dev/null 2>&1 || exit 0
    # Brew may also upgrade installed dependents that were not passed by name.
    held="$(brew list --formula --full-name | filter_retired_apps - installed-formula-holds)"
    [[ -z "$held" ]] || die "Homebrew formula upgrades would touch retired installations:
$held"
    brew upgrade --formula
    ;;
  upgrade-casks)
    command -v brew >/dev/null 2>&1 || exit 0
    candidates="$(brew outdated --cask --greedy-auto-updates --quiet | filter_retired_apps - upgrade-casks)"
    packages=()
    while IFS= read -r candidate; do
      [[ -n "$candidate" ]] && packages+=("$candidate")
    done <<< "$candidates"
    if [[ -n "$candidates" ]]; then
      brew upgrade --cask --greedy-auto-updates "${packages[@]}"
    fi
    ;;
  upgrade-mas)
    command -v mas >/dev/null 2>&1 || exit 0
    candidates="$(mas outdated | filter_retired_apps - upgrade-mas)"
    packages=()
    while IFS= read -r candidate; do
      [[ -n "$candidate" ]] && packages+=("$candidate")
    done <<< "$candidates"
    if [[ -n "$candidates" ]]; then
      mas upgrade "${packages[@]}"
    fi
    ;;
  -h|--help|help) usage ;;
  *) usage >&2; exit 1 ;;
esac
