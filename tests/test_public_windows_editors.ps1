#Requires -Version 7.4
# Public-owned fixture: all preferences and package resources are disposable.
$ErrorActionPreference='Stop'
$root=Split-Path $PSScriptRoot
$fixture=Join-Path ([IO.Path]::GetTempPath()) ('public-editors-'+[guid]::NewGuid().ToString('N'))
$roaming=Join-Path $fixture Roaming
$user=Join-Path $roaming 'Sublime Text/Packages/User'
$bundled=Join-Path $fixture Bundled
$recovery=Join-Path $fixture Recovery
function Assert($Condition,[string]$Message){if(-not $Condition){throw $Message}}
New-Item -ItemType Directory $user,$bundled -Force|Out-Null
# Unpacked dummy resources are enough to exercise the shared resource checker.
foreach($name in @('Package Control','Markdown')){
    New-Item -ItemType Directory (Join-Path $roaming "Sublime Text/Packages/$name") -Force|Out-Null
}
$syntax=Join-Path $roaming 'Sublime Text/Packages/Markdown/MultiMarkdown.sublime-syntax'
[IO.File]::WriteAllText($syntax,'dummy syntax resource')
$prefs=Join-Path $user Preferences.sublime-settings
[IO.File]::WriteAllText($prefs,'{"dummy.unrelated":true}')
$options=@{Only='sublime';RoamingRoot=$roaming;BackupRoot=$recovery;SublimeBundledDir=$bundled}
# Simulate closed/running editors; never terminate a real app.
$env:DOTFILES_PUBLIC_TEST_EDITOR_RUNNING=''
function Get-Process {param($Name) if($env:DOTFILES_PUBLIC_TEST_EDITOR_RUNNING){[pscustomobject]@{Name=$Name}}}
& (Join-Path $root scripts/restore-apps-windows.ps1) @options -Apply
Assert ((Get-Content $prefs -Raw|ConvertFrom-Json).'dummy.unrelated') 'Unrelated setting lost'
$before=(Get-FileHash $prefs).Hash
$env:DOTFILES_PUBLIC_TEST_EDITOR_RUNNING='1'
& (Join-Path $root scripts/restore-apps-windows.ps1) @options -Apply
& (Join-Path $root scripts/restore-apps-windows.ps1) @options -Check
# Bundled Markdown must also satisfy readiness (no third-party package required).
$markdown=Join-Path $roaming 'Sublime Text/Packages/Markdown'
Add-Type -AssemblyName System.IO.Compression.FileSystem
[IO.Compression.ZipFile]::CreateFromDirectory($markdown,(Join-Path $bundled Markdown.sublime-package))
Move-Item -LiteralPath $markdown -Destination (Join-Path $fixture saved-markdown)
& (Join-Path $root scripts/restore-apps-windows.ps1) @options -Check
Assert ((Get-FileHash $prefs).Hash -eq $before) 'Running no-op restore wrote preferences'
# Missing syntax must fail even though public preference Check intentionally skips drift.
Move-Item -LiteralPath (Join-Path $bundled Markdown.sublime-package) -Destination (Join-Path $fixture Markdown.saved)
$failed=$false
try{& (Join-Path $root scripts/restore-apps-windows.ps1) @options -Check}catch{$failed=$_.Exception.Message -like '*Sublime resources*'}
Assert $failed 'Missing syntax was not rejected'
Move-Item -LiteralPath (Join-Path $fixture Markdown.saved) -Destination (Join-Path $bundled Markdown.sublime-package)
# A required helper replacement must defer while running, but other stages run.
$helper=Join-Path $user default_syntax.py
Move-Item -LiteralPath $helper -Destination ($helper+'.saved')
[IO.File]::WriteAllText($helper,'dummy stale helper')
$failed=$false
$output=@(try{& (Join-Path $root scripts/restore-apps-windows.ps1) @options -Check 3>&1}catch{$failed=$_.Exception.Message -like '*Sublime helper*' -and $_.Exception.Message -like '*Sublime resources*'})
Assert $failed 'Restore did not aggregate helper and resource failures'
Assert (($output -join "`n") -like '*Public templates retained*') 'Other preference stages did not run after helper failure'
$failed=$false
try{& (Join-Path $root scripts/restore-apps-windows.ps1) @options -Apply}catch{$failed=$_.Exception.Message -like '*Close Sublime*'}
Assert $failed 'Running helper replacement was not deferred'
Assert ([IO.File]::ReadAllText($helper) -eq 'dummy stale helper') 'Running helper was overwritten'
$env:DOTFILES_PUBLIC_TEST_EDITOR_RUNNING=''
& (Join-Path $root scripts/restore-apps-windows.ps1) @options -Apply
& (Join-Path $root scripts/restore-apps-windows.ps1) @options -Check
# A targeted restore must preserve the other editor's dummy settings.
$code=Join-Path $roaming Code/User/settings.json
# Grok Build preserves Cursor's existing profile path for preference compatibility.
$cursor=Join-Path $roaming Cursor/User/settings.json
foreach($path in @($code,$cursor)){New-Item -ItemType Directory (Split-Path $path) -Force|Out-Null;[IO.File]::WriteAllText($path,'{"editor.fontSize":99}')}
$cursorBefore=(Get-FileHash $cursor).Hash
& (Join-Path $root scripts/sync-windows-apps.ps1) -Mode Restore -Only vscode -Apply -RoamingRoot $roaming -BackupRoot $recovery
Assert ((Get-FileHash $cursor).Hash -eq $cursorBefore) 'Targeted VS Code restore changed Cursor'
# Both supported Grok Build names must select the Cursor-owned preferences.
$codeBefore=(Get-FileHash $code).Hash
$expectedCursor=Get-Content -LiteralPath (Join-Path $root apps/windows/cursor/settings.json) -Raw | ConvertFrom-Json -AsHashtable
function Assert-GrokPreferenceRestore {
    $actual=Get-Content -LiteralPath $cursor -Raw | ConvertFrom-Json -AsHashtable
    foreach($key in $expectedCursor.Keys) {
        Assert ($actual.Contains($key) -and (ConvertTo-Json -InputObject $actual[$key] -Depth 50 -Compress) -ceq (ConvertTo-Json -InputObject $expectedCursor[$key] -Depth 50 -Compress)) "Grok Build preference not restored: $key"
    }
    Assert ($actual['dummy.unrelated'] -eq $true) 'Grok Build restore removed an unmanaged preference'
    Assert ((Get-FileHash -LiteralPath $code).Hash -eq $codeBefore) 'Targeted Grok Build restore changed VS Code'
}
foreach($editorName in @('grok-build','cursor')) {
    [IO.File]::WriteAllText($cursor,'{"editor.fontSize":99,"dummy.unrelated":true}')
    & (Join-Path $root scripts/sync-windows-apps.ps1) -Mode Restore -Only $editorName -Apply -RoamingRoot $roaming -BackupRoot $recovery
    Assert-GrokPreferenceRestore
}
# Reject partial isolation before an editor CLI can be invoked.
$failed=$false
try{& (Join-Path $root scripts/install-windows-extensions.ps1) -UserDataDir $roaming -Apply}catch{$failed=$_.Exception.Message -like '*requires both*'}
Assert $failed 'Partial extension isolation was accepted'
# The doctor uses normal package discovery, without the fixture-only bundled path.
# Restore the unpacked dummy package before exercising that independent entry point.
Move-Item -LiteralPath (Join-Path $fixture saved-markdown) -Destination $markdown
# Execute the doctor's actual Sublime check block against this disposable profile.
# This proves dispatch, not the unrelated whole-machine doctor requirements.
$tokens=$null;$parseErrors=$null
$doctor=[Management.Automation.Language.Parser]::ParseFile((Join-Path $root scripts/doctor-windows.ps1),[ref]$tokens,[ref]$parseErrors)
$checks=@($doctor.FindAll({param($node)
    $node -is [Management.Automation.Language.CommandAst] -and
    $node.GetCommandName() -eq 'Check-Dotfiles' -and
    $node.CommandElements[1].Value -eq 'Sublime readiness'
},$true))
Assert ($checks.Count -eq 1) 'Doctor must have exactly one Sublime readiness check'
$check=$checks[0].CommandElements[-1].ScriptBlock.GetScriptBlock()
$savedAppData=$env:APPDATA
$savedPythonDir=$env:UV_PYTHON_INSTALL_DIR
$python=@(& uv.exe python find --managed-python)
Assert ($LASTEXITCODE -eq 0 -and $python.Count -eq 1) 'Managed test interpreter missing'
# Pin the exact executable. A version-only pin can resolve to another copy when APPDATA changes.
$managedPython=$python[0]
$pythonPin=Join-Path $fixture '.python-version'
[IO.File]::WriteAllText($pythonPin,"$managedPython`n")
$control=Join-Path $roaming 'Sublime Text/Packages/Package Control'
$locationPushed=$false
try {
    # Redirect preferences while retaining the existing read-only runtime cache.
    $env:UV_PYTHON_INSTALL_DIR=Split-Path (Split-Path $managedPython)
    $env:APPDATA=$roaming
    Push-Location -LiteralPath $fixture
    $locationPushed=$true
    $isolatedPython=@(& uv.exe python find --managed-python)
    Assert ($LASTEXITCODE -eq 0 -and $isolatedPython.Count -eq 1 -and $isolatedPython[0] -ieq $managedPython) 'Disposable pin changed the selected managed interpreter'
    & $check
    Move-Item -LiteralPath $control -Destination (Join-Path $fixture saved-control)
    $failed=$false
    try{& $check}catch{$failed=$_.Exception.Message -like '*Sublime resources*'}
    Assert $failed 'Doctor bypassed missing Sublime dependencies'
} finally {
    if($locationPushed){Pop-Location}
    $env:APPDATA=$savedAppData
    $env:UV_PYTHON_INSTALL_DIR=$savedPythonDir
    if(Test-Path (Join-Path $fixture saved-control)){Move-Item -LiteralPath (Join-Path $fixture saved-control) -Destination $control}
}
Write-Output 'PASS: public editor restore, running no-op, dependency rejection, failure aggregation, targeted restore.'
Write-Output "Disposable evidence retained: $fixture"

# Two discovered launcher siblings must resolve to one command. Read-only fake inventory.
$extensionState=@{Inventory=@(Get-Content (Join-Path $root Brewfile) | ForEach-Object { if ($_ -match '^vscode "([^"]+)"') { $matches[1] } });Calls=[Collections.Generic.List[object]]::new()}
function Invoke-PublicExtensionLauncher {
    $extensionState.Calls.Add(@($args)); $global:LASTEXITCODE=0
    if ('--list-extensions' -notin $args) { throw 'Read-only fixture attempted installation' }
    $extensionState.Inventory
}
function Get-Command {
    param([string]$Name,[string]$CommandType,[string]$ErrorAction)
    if ($Name -in @('code','grok-build','cursor')) {
        [pscustomobject]@{Source='Invoke-PublicExtensionLauncher'}
        [pscustomobject]@{Source='Unexpected-ExtensionlessLauncher'}
    }
}
try {
    $isolatedUser=Join-Path $fixture 'ExtensionUser'
    $isolatedExtensions=Join-Path $fixture 'Extensions'
    $declaredInventory=@($extensionState.Inventory)
    $codeExceptions=@(Import-Csv (Join-Path $root config/windows-extensions.tsv) -Delimiter "`t" | Where-Object Editor -EQ code)
    $extensionState.Inventory=@($declaredInventory | Where-Object { $_ -notin $codeExceptions.Id })+@($codeExceptions | Where-Object Replacement | Select-Object -ExpandProperty Replacement)
    & (Join-Path $root scripts/install-windows-extensions.ps1) -Editor code -Check -UserDataDir $isolatedUser -ExtensionsDir $isolatedExtensions | Out-Null
    $exceptions=@(Import-Csv (Join-Path $root config/windows-extensions.tsv) -Delimiter "`t" | Where-Object Editor -EQ cursor)
    $extensionState.Inventory=@($declaredInventory | Where-Object { $_ -notin $exceptions.Id })+@($exceptions | Where-Object Replacement | Select-Object -ExpandProperty Replacement)
    & (Join-Path $root scripts/install-windows-extensions.ps1) -Editor grok-build -Check -UserDataDir $isolatedUser -ExtensionsDir $isolatedExtensions -Profile 'Fixture Profile' | Out-Null
    Assert ($extensionState.Calls.Count -eq 2) 'Duplicate siblings caused multiple or missing inventory calls'
    foreach ($call in $extensionState.Calls) { Assert ($isolatedUser -in $call -and $isolatedExtensions -in $call) 'Duplicate launcher resolution escaped isolation' }
    Assert ('Fixture Profile' -in $extensionState.Calls[1]) 'Launcher selection lost the editor profile'
    Write-Output 'PASS: duplicate Code/Grok launcher siblings, isolated inventory and profile forwarding.'
    # Exercise the public wrapper, which passes the canonical Cursor name to the sync helper.
    [IO.File]::WriteAllText($cursor,'{"editor.fontSize":99,"dummy.unrelated":true}')
    $grokOptions=@{Only='grok-build';RoamingRoot=$roaming;BackupRoot=$recovery;ExtensionsDir=$isolatedExtensions}
    & (Join-Path $root scripts/restore-apps-windows.ps1) @grokOptions -Apply
    Assert-GrokPreferenceRestore
    $restoredHash=(Get-FileHash -LiteralPath $cursor).Hash
    & (Join-Path $root scripts/restore-apps-windows.ps1) @grokOptions -Check
    Assert ((Get-FileHash -LiteralPath $cursor).Hash -eq $restoredHash) 'Public Grok Build check rewrote preferences'
    Write-Output 'PASS: Grok Build and Cursor preference aliases, isolated wrapper restore and check.'
} finally {
    Remove-Item Function:Get-Command,Function:Invoke-PublicExtensionLauncher
}
