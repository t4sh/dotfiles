#Requires -Version 7.0
[CmdletBinding()]
param([switch]$CoverageOnly, [switch]$Strict, [switch]$PortableOnly)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'lib\windows-common.ps1')
Assert-DotfilesWindows
. (Join-Path $PSScriptRoot 'lib\windows-packages.ps1')
$rows = @(Get-DotfilesWindowsPackages)
if ($PortableOnly) { $rows = @($rows | Where-Object Mode -EQ 'portable') }
if ($CoverageOnly) { Write-Output "Windows mapping coverage complete: $($rows.Count) explicit rows; fonts and VS Code extensions derived directly from Brewfile."; return }
$inventory = if ($PortableOnly) { @{} } else { Get-DotfilesWindowsInventory -ReadOnly }
$missing = 0
foreach ($row in $rows) {
    $status = $row.Mode
    if ($row.Mode -eq 'native') {
        $status = if ($inventory.ContainsKey($row.Source+':'+$row.Id)) {'Installed'} else {'Missing'; $missing++}
    } elseif ($row.Mode -eq 'portable') {
        try { & (Join-Path $PSScriptRoot 'install-windows-glab.ps1') -Check | Out-Null; $status='Portable verified' }
        catch { Write-Warning $_.Exception.Message; $status='Missing'; $missing++ }
    }
    [pscustomobject]@{Key=$row.Key;Status=$status;Package=$row.Id;Source=$row.Source;Note=$row.Note}
}
if ($Strict -and $missing) { throw "$missing required native/portable mapping(s) not found. Runtime packages, fonts and editor extensions require their separate checks." }
