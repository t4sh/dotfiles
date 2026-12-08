#Requires -Version 7.4
# No network, real installation or account files. Only this invocation's fixtures.
$ErrorActionPreference='Stop'
$root=Split-Path $PSScriptRoot
$fixture=Join-Path ([IO.Path]::GetTempPath()) ('dotfiles-glab-fixture-'+[guid]::NewGuid().ToString('N'))
$scripts=Join-Path $fixture scripts
$config=Join-Path $fixture config
foreach($path in @((Join-Path $scripts lib),$config)){[IO.Directory]::CreateDirectory($path)|Out-Null}
Copy-Item (Join-Path $root scripts/install-windows-glab.ps1) (Join-Path $scripts install-windows-glab.ps1)
$helper=Join-Path $scripts install-windows-glab.ps1
$install=Join-Path $fixture installed
$localBin=Join-Path $fixture launchers
$options=@{InstallRoot=$install;LocalBin=$localBin}
$common=@'
function Assert-DotfilesWindows {}
function Assert-DotfilesPreferenceFile($Path) {}
function Write-DotfilesText($Path,$Text) { [IO.Directory]::CreateDirectory((Split-Path $Path))|Out-Null;[IO.File]::WriteAllText($Path,$Text) }
function Invoke-DotfilesNative($File,$Arguments) { 'glab '+$env:DOTFILES_GLAB_FIXTURE_VERSION; $global:LASTEXITCODE=0 }
function Invoke-WebRequest { throw 'Unexpected fixture network request' }
'@
[IO.File]::WriteAllText((Join-Path $scripts lib/windows-common.ps1),$common)
$oldVersion=$env:DOTFILES_GLAB_FIXTURE_VERSION
function Require($Condition,$Message){if(-not $Condition){throw $Message}}
function Reject([scriptblock]$Action,[string]$Expected){$failure='';try{& $Action | Out-Null}catch{$failure=$_.Exception.Message};Require ($failure -like "*$Expected*") "Expected rejection: $Expected; actual: $failure"}
try {
    $env:DOTFILES_GLAB_FIXTURE_VERSION='1.2.3'
    $versionDir=Join-Path $install '1.2.3'
    $binary=Join-Path $versionDir bin/glab.exe
    $manifest=Join-Path $config windows-glab.json
    $bytes=[Text.Encoding]::UTF8.GetBytes('fixture bytes; never executed')
    $hash=[Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes)).ToLowerInvariant()
    [IO.File]::WriteAllText($manifest,(@{version='1.2.3';archiveSha256=('a'*64);binarySha256=$hash}|ConvertTo-Json))
    & $helper @options | Out-Null
    Require (-not (Test-Path $install)) 'Preview created installation storage'
    Reject { & $helper @options -Check } 'payload is incomplete'
    [IO.Directory]::CreateDirectory((Split-Path $binary))|Out-Null
    [IO.File]::WriteAllBytes($binary,$bytes)
    [IO.File]::WriteAllText((Join-Path $versionDir LICENSE),'fixture license')
    & $helper @options -Apply | Out-Null
    & $helper @options -Check | Out-Null
    $launcher=Join-Path $localBin glab.cmd
    $before=[IO.File]::ReadAllText($launcher)
    & $helper @options -Apply | Out-Null
    Require ([IO.File]::ReadAllText($launcher) -ceq $before) 'Repeat install changed launcher'
    [IO.File]::WriteAllText($binary,'tampered fixture')
    Reject { & $helper @options -Check } 'checksum differs'
    [IO.File]::WriteAllBytes($binary,$bytes)
    $env:DOTFILES_GLAB_FIXTURE_VERSION='9.9.9'
    Reject { & $helper @options -Check } 'runtime version differs'
    $env:DOTFILES_GLAB_FIXTURE_VERSION='1.2.3'
    [IO.File]::WriteAllText($launcher,'foreign launcher')
    Reject { & $helper @options -Apply } 'Foreign glab.cmd preserved'
    Require ([IO.File]::ReadAllText($launcher) -ceq 'foreign launcher') 'Foreign launcher was overwritten'
    [IO.File]::WriteAllText($launcher,$before)
    Move-Item (Join-Path $versionDir LICENSE) (Join-Path $versionDir LICENSE.held)
    Reject { & $helper @options -Check } 'payload is incomplete'
    Write-Output 'PASS: portable GLab preview, missing payload, readiness, no-op apply, tamper/version rejection, foreign launcher and license preservation.'
} finally {
    $env:DOTFILES_GLAB_FIXTURE_VERSION=$oldVersion
    $resolved=[IO.Path]::GetFullPath($fixture)
    $prefix=[IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\')+'\dotfiles-glab-fixture-'
    if($resolved.StartsWith($prefix,[StringComparison]::OrdinalIgnoreCase)){Remove-Item -LiteralPath $resolved -Recurse -Force}
}
