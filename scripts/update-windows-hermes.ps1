#Requires -Version 7.4
[CmdletBinding()]
param([switch]$DryRun, [switch]$Apply, [string]$HermesHome, [string]$HermesRoot, [string]$Python)
$ErrorActionPreference = 'Stop'
throw 'Hermes Windows management is retired. No update or dry run was performed.'
