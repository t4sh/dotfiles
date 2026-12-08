#Requires -Version 7.4
[CmdletBinding()]
param([switch]$Apply, [switch]$Check,
    [string]$InstallRoot=(Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'dotfiles/portable/glab'),
    [string]$LocalBin=(Join-Path $HOME '.local/bin'))
$ErrorActionPreference='Stop'
. (Join-Path $PSScriptRoot 'lib/windows-common.ps1')
Assert-DotfilesWindows
if ($Apply -and $Check) { throw 'Choose -Apply or -Check.' }
if ([Runtime.InteropServices.RuntimeInformation]::OSArchitecture -ne 'X64') { throw 'The declared GLab artifact requires Windows x64.' }
$release=Get-Content (Join-Path (Split-Path $PSScriptRoot) 'config/windows-glab.json') -Raw | ConvertFrom-Json
if ($release.version -notmatch '^\d+\.\d+\.\d+$' -or $release.archiveSha256 -notmatch '^[a-f0-9]{64}$' -or $release.binarySha256 -notmatch '^[a-f0-9]{64}$') { throw 'Invalid portable GLab release declaration.' }
foreach ($path in @($InstallRoot,$LocalBin)) { if (-not [IO.Path]::IsPathFullyQualified($path)) { throw 'GLab installation paths must be absolute.' } }
$InstallRoot=[IO.Path]::GetFullPath($InstallRoot).TrimEnd('\','/')
$versionDir=Join-Path $InstallRoot $release.version
$binary=Join-Path $versionDir 'bin/glab.exe'
$launcher=Join-Path $LocalBin 'glab.cmd'
$launcherText="@echo off`r`n`"$binary`" %*`r`n"
function Assert-GlabBinary([string]$Directory) {
    $file=Join-Path $Directory 'bin/glab.exe'
    if (-not (Test-Path -LiteralPath $file -PathType Leaf) -or -not (Test-Path -LiteralPath (Join-Path $Directory 'LICENSE') -PathType Leaf)) { throw 'Portable GLab payload is incomplete; run dot glab -Apply.' }
    Assert-DotfilesPreferenceFile $file
    if ((Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -ine $release.binarySha256) { throw 'Portable GLab binary checksum differs; existing files preserved.' }
    $version=@(Invoke-DotfilesNative $file @('--version'))
    if ($version.Count -ne 1 -or $version[0] -notmatch ('^glab '+[regex]::Escape($release.version)+'(?: |$)')) { throw 'Portable GLab runtime version differs from its declaration.' }
}
if ($Check) {
    Assert-GlabBinary $versionDir
    if (-not (Test-Path -LiteralPath $launcher -PathType Leaf) -or [IO.File]::ReadAllText($launcher) -cne $launcherText) { throw 'Portable GLab launcher differs; run dot glab -Apply.' }
    Write-Output "Portable GLab $($release.version): binary checksum, CLI version and launcher verified (not a WinGet installation)."
    return
}
if (-not $Apply) { Write-Output "Preview: official portable GLab $($release.version) -> $versionDir; launcher $launcher. No account configuration changes."; return }
if (Test-Path -LiteralPath $launcher) {
    $prior=[IO.File]::ReadAllText($launcher)
    $owned='^@echo off\r?\n"'+[regex]::Escape($InstallRoot+'\')+'\d+\.\d+\.\d+\\bin\\glab\.exe" %\*\r?\n$'
    if ($prior -cne $launcherText -and $prior -notmatch $owned) { throw 'Foreign glab.cmd preserved; choose another LocalBin or reconcile it explicitly.' }
}
[IO.Directory]::CreateDirectory($InstallRoot) | Out-Null
if ((Get-Item -LiteralPath $InstallRoot).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Portable GLab install root must not be a directory link.' }
if (-not (Test-Path -LiteralPath $versionDir)) {
    $archive=Join-Path ([IO.Path]::GetTempPath()) ('dotfiles-glab-'+$release.archiveSha256+'.zip')
    if (-not (Test-Path -LiteralPath $archive)) {
        $download=$archive+'.download-'+[guid]::NewGuid().ToString('N')
        try {
            $url="https://gitlab.com/gitlab-org/cli/-/releases/v$($release.version)/downloads/glab_$($release.version)_windows_amd64.zip"
            Invoke-WebRequest -Uri $url -OutFile $download
            if ((Get-FileHash -LiteralPath $download -Algorithm SHA256).Hash -ine $release.archiveSha256) { throw 'Official GLab archive checksum mismatch; no installation published.' }
            [IO.File]::Move($download,$archive,$false)
        } finally { if (Test-Path -LiteralPath $download) { Remove-Item -LiteralPath $download } }
    }
    if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ine $release.archiveSha256) { throw 'Cached GLab archive checksum mismatch; no installation published.' }
    $stage=Join-Path $InstallRoot ('.staging-'+[guid]::NewGuid().ToString('N'))
    Expand-Archive -LiteralPath $archive -DestinationPath $stage
    Assert-GlabBinary $stage
    # Both paths are new, invocation-owned children of the explicit installation root.
    $prefix=$InstallRoot+[IO.Path]::DirectorySeparatorChar
    if (-not [IO.Path]::GetFullPath($stage).StartsWith($prefix,[StringComparison]::OrdinalIgnoreCase) -or -not [IO.Path]::GetFullPath($versionDir).StartsWith($prefix,[StringComparison]::OrdinalIgnoreCase)) { throw 'Unsafe GLab publication path.' }
    [IO.Directory]::Move($stage,$versionDir)
}
Assert-GlabBinary $versionDir
Write-DotfilesText $launcher $launcherText
Write-Output "Portable GLab $($release.version) installed and verified. Previous version directories retained; account configuration untouched."
