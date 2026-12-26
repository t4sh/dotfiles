# Retired public compatibility surfaces must fail closed without inspecting a live Hermes installation.
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot
$dot = Join-Path $root 'bin/dot.cmd'
$output = @(& $dot hermes -Apply 2>&1)
if ($LASTEXITCODE -eq 0) { throw 'Retired Hermes shortcut unexpectedly succeeded.' }
if (($output -join "`n") -notmatch 'Unsupported Windows command: hermes') {
    throw "Retired Hermes shortcut failed without the expected unsupported-command diagnostic: $($output -join ' ')"
}
$directEntrypoints = @(
    'update-windows-hermes.ps1',
    'start-windows-hermes.ps1',
    'setup-windows-hermes.ps1',
    'setup-windows-hermes-launcher.ps1',
    'repair-windows-hermes-runtime.ps1'
)
foreach ($name in $directEntrypoints) {
    $path = Join-Path $root "scripts/$name"
    try {
        & $path -DryRun 2>&1 | Out-Null
        throw "Retired direct Hermes entry point unexpectedly succeeded: $name"
    } catch {
        if ($_.Exception.Message -notmatch 'Hermes Windows .* is retired') { throw }
    }
}
Write-Output 'PASS: Hermes command and direct Windows entry points fail closed, including update dry run.'
