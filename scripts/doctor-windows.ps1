#Requires -Version 7.0
[CmdletBinding()]
param([switch]$Strict, [switch]$Offline, [switch]$Agents)
$ErrorActionPreference='Stop'
. (Join-Path $PSScriptRoot 'lib\windows-common.ps1')
Assert-DotfilesWindows
$failed=[Collections.Generic.List[string]]::new()
function Check-Dotfiles([string]$Name,[scriptblock]$Action,[string]$Fix=''){
    try{& $Action | Out-Host; Write-Output "OK: $Name"}
    catch{$failed.Add($Name);Write-Warning "$Name : $($_.Exception.Message)";if($Fix){Write-Warning "Fix: $Fix"}}
}
if($Agents){
    Check-Dotfiles 'Agent and client links' { & (Join-Path $PSScriptRoot 'setup-windows-tool-config.ps1') -Check -AgentsOnly } 'dot link'
    Check-Dotfiles 'Shared agent skills and rules' { & (Join-Path $PSScriptRoot 'check-windows-skills.ps1') } 'if generated inventory drift is reported, run dot skills -UpdateManifest then dot skills; otherwise repair the named rule, license or source and rerun dot skills'
    if($failed.Count){Write-Warning "Agent setup checks found $($failed.Count) incomplete check(s): $($failed -join ', ')";throw 'Agent setup checks are not clean.'}
    Write-Output 'Agent setup checks passed. Windows uses instruction-based RTK guidance; Claude startup hooks are Mac-only.'
    return
}
Check-Dotfiles 'Independent PowerShell 7.4+' { $null=Resolve-DotfilesPwsh }
Check-Dotfiles 'Persistent script policy' { Assert-DotfilesPersistentScriptPolicy }
Check-Dotfiles 'Git for Windows Bash' { $null=Resolve-DotfilesBash }
Check-Dotfiles 'Managed Python' { $null=Resolve-DotfilesPython }
Check-Dotfiles 'Stable Node shims' { foreach($name in @('node-stable','npx-stable')){ $null=Get-Command $name -ErrorAction Stop } }
Check-Dotfiles 'Guarded skills launchers' {
    foreach ($name in @('npx.cmd','npx-stable.cmd')) {
        $launcher = Join-Path $HOME ".local\bin\$name"
        if (-not (Test-Path -LiteralPath $launcher -PathType Leaf) -or
            -not (Select-String -LiteralPath $launcher -SimpleMatch 'guard-skills.py' -Quiet)) {
            throw "$name lacks the skill hold guard."
        }
    }
} 'dot path'
Check-Dotfiles 'Package coverage' { & (Join-Path $PSScriptRoot 'check-windows-packages.ps1') -CoverageOnly }
if(-not $Offline){Check-Dotfiles 'Native and portable package inventory' { & (Join-Path $PSScriptRoot 'check-windows-packages.ps1') -Strict | Where-Object Status -EQ 'Missing' | Format-Table Key,Package }}
else { Check-Dotfiles 'Portable package readiness (WinGet skipped)' { & (Join-Path $PSScriptRoot 'check-windows-packages.ps1') -PortableOnly -Strict } }
Check-Dotfiles 'Configuration links' { & (Join-Path $PSScriptRoot 'setup-windows-tool-config.ps1') -Check }
Check-Dotfiles 'Claude Code attribution settings' { & (Join-Path $PSScriptRoot 'setup-windows-claude-settings.ps1') -Check }
Check-Dotfiles 'Windows Git overlay' {
    $helper = & git.exe config --global --includes --get credential.helper
    if ($LASTEXITCODE -ne 0 -or $helper -ne 'manager') { throw 'Windows GCM overlay is not selected.' }
    $ssh = & git.exe config --global --includes --get core.sshCommand
    if ($LASTEXITCODE -ne 0 -or $ssh -ne 'dotfiles-ssh.cmd') { throw 'Windows native OpenSSH launcher is not selected.' }
    if (-not (Get-Command dotfiles-ssh.cmd -ErrorAction SilentlyContinue)) {
        throw 'dotfiles-ssh.cmd is not resolvable. It lives in %USERPROFILE%\.local\bin, which must be on PATH; a process started with a Machine-only PATH cannot spawn it, and every git fetch then fails with "cannot spawn dotfiles-ssh.cmd". Relaunch from a shell that has the full user PATH, or run: dot path'
    }
}
Check-Dotfiles 'Tracked hooks' { & (Join-Path $PSScriptRoot 'setup-windows-hooks.ps1') -Check }
Check-Dotfiles 'Skills and rules' { & (Join-Path $PSScriptRoot 'check-windows-skills.ps1') }
Check-Dotfiles 'Impeccable engine' { & (Join-Path $PSScriptRoot 'setup-windows-skill-engine.ps1') }
Check-Dotfiles 'Editor preferences' { & (Join-Path $PSScriptRoot 'sync-windows-apps.ps1') -Mode Check }
Check-Dotfiles 'Sublime readiness' { & (Join-Path $PSScriptRoot 'restore-apps-windows.ps1') -Only sublime -Check }
Check-Dotfiles 'Extended app preferences' { & (Join-Path $PSScriptRoot 'sync-windows-extra-apps.ps1') -Mode Check }
Check-Dotfiles 'VLC file associations' { & (Join-Path $PSScriptRoot 'check-windows-vlc-associations.ps1') -Check }
foreach($editor in @('code','grok-build')){Check-Dotfiles "$editor extensions" { & (Join-Path $PSScriptRoot 'install-windows-extensions.ps1') -Editor $editor -Check }}
Write-Output 'Encrypted secrets backup is an explicit separate action; recovery-key readiness and live restore are not doctor requirements. Manual vendor apps, runtime packages, font registration, account sign-in and GUI activation require their separate checks.'
if($failed.Count){Write-Warning "Doctor found $($failed.Count) incomplete check(s): $($failed -join ', ')";if($Strict){throw 'Windows doctor is not clean.'}}
