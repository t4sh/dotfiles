# Exercise the public link inventory with disposable roots and stubbed physical identity.
$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot
$fixture = Join-Path ([IO.Path]::GetTempPath()) ('public-agent-links-' + [guid]::NewGuid().ToString('N'))
function Assert-CheckFailure([scriptblock]$Check, [string]$Expected) {
    try { & $Check | Out-Null } catch {
        if ($_.Exception.Message.Contains($Expected)) { return }
        throw
    }
    throw "Expected the check to fail with '$Expected'"
}
try {
    $lib = Join-Path $fixture 'scripts/lib'
    [void][IO.Directory]::CreateDirectory($lib)
    $setup = Join-Path $fixture 'scripts/setup-windows-tool-config.ps1'
    Copy-Item (Join-Path $repo 'scripts/setup-windows-tool-config.ps1') $setup
    Set-Content (Join-Path $lib 'windows-common.ps1') 'function Assert-DotfilesWindows {}'
    Set-Content (Join-Path $lib 'windows-links.ps1') @'
function Get-DotfilesLinkMode($Source, $Target) {
    if ($Target -in $brokenTargets) { return 'Missing' }
    return 'HardLink'
}
'@
    $manifest = Join-Path $fixture 'links.tsv'
    $argsForCheck = @{ Check=$true; Manifest=$manifest; UserRoot=$fixture; RoamingRoot=$fixture; LocalRoot=$fixture; DocumentsRoot=$fixture }
    Set-Content (Join-Path $fixture 'source.txt') 'fixture source'
    $rows = Import-Csv (Join-Path $repo 'config/windows-links.tsv') -Delimiter "`t"
    foreach ($row in $rows) { $row.Source = '${DOTFILES}/source.txt' }
    $rows | Export-Csv $manifest -Delimiter "`t"
    $brokenTargets = @(Join-Path $fixture '.gitconfig')
    & $setup @argsForCheck -AgentsOnly | Out-Null
    Assert-CheckFailure { & $setup @argsForCheck } 'failed mapping(s)'
    Write-Output 'PASS: unrelated Git link failure remains outside scoped agent check.'

    $rows = Import-Csv $manifest -Delimiter "`t"
    $rows | Where-Object Target -EQ '${HOME}/.config/opencode/AGENTS.md' | ForEach-Object { $_.Target='${HOME}\.config\opencode\AGENTS.md' }
    $rows | Export-Csv $manifest -Delimiter "`t"
    $brokenTargets += [IO.Path]::GetFullPath((Join-Path $fixture '.config/opencode/AGENTS.md'))
    Assert-CheckFailure { & $setup @argsForCheck -AgentsOnly } 'failed mapping(s)'
    Write-Output 'PASS: scoped check normalizes backslash OpenCode path and catches broken link.'

    $rows = Import-Csv $manifest -Delimiter "`t" | Where-Object { ($_.Target -replace '\\','/') -ne '${HOME}/.config/opencode/AGENTS.md' }
    $rows | Export-Csv $manifest -Delimiter "`t"
    Assert-CheckFailure { & $setup @argsForCheck -AgentsOnly } 'missing: ${HOME}/.config/opencode/AGENTS.md'
    Write-Output 'PASS: required public OpenCode bridge cannot be removed from manifest.'
} finally {
    if (Test-Path -LiteralPath $fixture) { Remove-Item -LiteralPath $fixture -Recurse -Force }
}
