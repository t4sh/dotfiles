# Discovery must not report an existing but unusable interpreter as ready.
#Requires -Version 7.4
param([string]$Repository = (Split-Path $PSScriptRoot))
$ErrorActionPreference='Stop'
. (Join-Path $Repository 'scripts/lib/windows-common.ps1')
$fixture=Join-Path ([IO.Path]::GetTempPath()) ('python-discovery-'+[guid]::NewGuid().ToString('N'))
[IO.Directory]::CreateDirectory($fixture)|Out-Null
try {
    $fakePython=Join-Path $fixture 'python.exe'
    $fakeUv=Join-Path $fixture 'uv.cmd'
    # A valid PE that fails --version avoids Windows' modal 16-bit application dialog.
    Copy-Item -LiteralPath (Join-Path $env:WINDIR 'System32/where.exe') -Destination $fakePython -Force
    Write-DotfilesText $fakeUv ("@echo off`r`necho "+$fakePython+"`r`nexit /b 0`r`n")
    function Get-Command {param($Name,$ErrorAction); if($Name -eq 'uv.exe'){[pscustomobject]@{Source=$fakeUv}}else{throw 'Unexpected command discovery'}}
    $failure=''
    try {Resolve-DotfilesPython|Out-Null} catch {$failure=$_.Exception.Message}
    if($failure -notlike '*Managed Python cannot run*' -or $failure -notlike "*$fakePython*") {throw 'Discovery accepted unusable Python or lost its diagnostic path'}
    Write-Output 'PASS: unusable Python is rejected during discovery with its actual path.'
} finally {
    Remove-Item Function:\Get-Command -ErrorAction SilentlyContinue
    $resolved=[IO.Path]::GetFullPath($fixture)
    if((Split-Path $resolved -Parent) -ine [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\')){throw 'Unsafe fixture cleanup path'}
    Remove-Item -LiteralPath $resolved -Recurse -Force
}
