#Requires -Version 7.4
[CmdletBinding()]
param([switch]$Apply, [switch]$Check, [switch]$DryRun, [switch]$SkipMissing,
    [string]$HermesHome, [string]$HermesRoot, [string]$Python)
$ErrorActionPreference = 'Stop'
throw 'Hermes Windows preference setup is retired. No runtime or settings were changed.'
