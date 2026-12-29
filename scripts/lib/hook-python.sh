#!/usr/bin/env bash
# Git Bash does not discover PowerShell's python3.cmd shim. Resolve the managed
# interpreter explicitly instead of executing the Windows Store Python alias.
case "${OS:-}:$(uname -s)" in
  Windows_NT:*|*:MINGW*|*:MSYS*)
    # GUI Git clients can inherit a stale/restricted PATH. Read the persisted
    # Windows paths without loading a shell profile or changing machine settings.
    windows_powershell="$(cygpath -u "${SYSTEMROOT:-C:\\Windows}")/System32/WindowsPowerShell/v1.0/powershell.exe"
    windows_path="$("$windows_powershell" -NoLogo -NoProfile -NonInteractive -Command '[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding; [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")')" || exit 1
    windows_path="${windows_path//$'\r'/}"
    windows_path="$(cygpath -u -p "$windows_path")" || exit 1
    export PATH="$PATH:$windows_path"
    command -v uv >/dev/null 2>&1 || {
      echo 'Windows hooks cannot find uv in the process or saved Windows PATH. Verify the uv installation and its PATH entry.' >&2
      exit 1
    }
    PYTHON_BIN="$(uv python find --managed-python </dev/null)" || exit 1
    PYTHON_BIN="$(cygpath -u "$PYTHON_BIN")"
    [[ -x "$PYTHON_BIN" ]] || { echo 'Managed Python is not executable.' >&2; exit 1; }
    export PYTHON_BIN
    ;;
esac
