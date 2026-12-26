#Requires -Version 7.4
[CmdletBinding()]
param([switch]$Apply, [switch]$Check, [switch]$DryRun, [string]$HermesHome, [string]$HermesRoot, [string]$Python,
    [string]$ProgramsDirectory = [Environment]::GetFolderPath('Programs'),
    [string]$TaskbarDirectory = (Join-Path $env:APPDATA 'Microsoft/Internet Explorer/Quick Launch/User Pinned/TaskBar'))
$ErrorActionPreference = 'Stop'
throw 'Hermes Windows shortcut management is retired. No shortcuts were changed.'
