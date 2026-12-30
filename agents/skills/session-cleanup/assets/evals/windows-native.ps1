# Author-only capability fixture. No user paths, client stores or cleanup selections.
# Run in native PowerShell 7 with CIM and TCP inventory access.
# All resources are created and released within this invocation.
#Requires -Version 7.0
$ErrorActionPreference = 'Stop'
if (-not $IsWindows) { throw 'This fixture requires native Windows.' }

function Assert-Fixture([bool] $Condition, [string] $Message) {
    if (-not $Condition) { throw $Message }
    Write-Output "PASS: $Message"
}

$tempRoot = [IO.Path]::GetFullPath([IO.Path]::GetTempPath())
$fixtureRoot = Join-Path $tempRoot ('session-cleanup-fixture-' + [guid]::NewGuid())
$null = New-Item -ItemType Directory -Path $fixtureRoot
$junction = Join-Path $fixtureRoot 'checkout\cache'
try {
    $records = Join-Path $fixtureRoot 'records'
    $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User
    $acl = [Security.AccessControl.DirectorySecurity]::new()
    $acl.SetOwner($sid)
    $acl.SetAccessRuleProtection($true, $false)
    $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
        $sid, 'FullControl', 'ContainerInherit,ObjectInherit', 'None', 'Allow'))
    $null = [IO.FileSystemAclExtensions]::CreateDirectory($acl, $records)
    $record = Join-Path $records 'session space-é.md'
    $stream = [IO.File]::Open($record, 'CreateNew', 'Write', 'None')
    try {
        $bytes = [Text.Encoding]::UTF8.GetBytes("fixture only`n")
        $stream.Write($bytes)
    } finally { $stream.Dispose() }
    Assert-Fixture ([IO.File]::ReadAllText($record) -eq "fixture only`n") 'UTF-8 record survives a path with spaces and non-ASCII text'
    $collision = $false
    try { $probe = [IO.File]::Open($record, 'CreateNew', 'Write', 'None'); $probe.Dispose() }
    catch [IO.IOException] { $collision = $true }
    Assert-Fixture $collision 'exclusive record creation refuses an existing file'
    foreach ($path in @($records, $record)) {
        $item = Get-Item -LiteralPath $path
        $actual = Get-Acl -LiteralPath $path
        Assert-Fixture (-not ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) 'record item is not a reparse point'
        Assert-Fixture ($actual.GetOwner([Security.Principal.SecurityIdentifier]).Value -eq $sid.Value) 'record owner is current SID'
        $rules = $actual.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier])
        Assert-Fixture (@($rules | Where-Object { $_.IdentityReference.Value -ne $sid.Value }).Count -eq 0) 'record ACL is user-only'
    }
    $busy = $false
    $stream = [IO.File]::Open($record, 'Open', 'ReadWrite', 'None')
    try {
        try { $probe = [IO.File]::Open($record, 'Open', 'ReadWrite', 'None'); $probe.Dispose() }
        catch [IO.IOException] { $busy = $true }
    } finally { $stream.Dispose() }
    Assert-Fixture $busy 'exclusive probe detects a locked fixture file'
    $before = (Get-FileHash -LiteralPath $record).Hash
    [IO.File]::AppendAllText($record, "changed after review`n", [Text.Encoding]::UTF8)
    Assert-Fixture ((Get-FileHash -LiteralPath $record).Hash -ne $before) 'digest recheck detects a changed candidate'

    $null = New-Item -ItemType Directory -Path (Join-Path $fixtureRoot 'checkout'), (Join-Path $fixtureRoot 'outside')
    $null = New-Item -ItemType Junction -Path $junction -Target (Join-Path $fixtureRoot 'outside')
    $resolved = [IO.DirectoryInfo]::new($junction).ResolveLinkTarget($true).FullName
    Assert-Fixture ($resolved -eq (Join-Path $fixtureRoot 'outside')) 'junction resolves outside the fixture checkout'
    Assert-Fixture ((Get-Item -LiteralPath $junction).Attributes.HasFlag([IO.FileAttributes]::ReparsePoint)) 'record-directory junction is detectable and must be refused'

    # Exercise inventory on this host process. No worker or shutdown channel is needed.
    $process = Get-CimInstance Win32_Process -Filter "ProcessId = $PID"
    Assert-Fixture ($process.ProcessId -eq $PID -and $null -ne $process.CreationDate) 'host PID and start time are available'
    Assert-Fixture ((Get-Process -Id $PID).WorkingSet64 -gt 0) 'host working set is measurable'
    $listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 0)
    try {
        $listener.Start()
        $port = $listener.LocalEndpoint.Port
        $listeners = @(Get-NetTCPConnection -State Listen -LocalPort $port -LocalAddress '127.0.0.1' -OwningProcess $PID)
        Assert-Fixture ($listeners.Count -eq 1) 'exact loopback listener belongs to this fixture host'
        $again = Get-CimInstance Win32_Process -Filter "ProcessId = $PID"
        Assert-Fixture ($again.CreationDate -eq $process.CreationDate) 'host identity matches across inventory reads'
    } finally {
        $listener.Stop()
    }
} finally {
    # Remove the link itself before recursive teardown; never traverse its target.
    if (Test-Path -LiteralPath $junction) { [IO.Directory]::Delete($junction) }
    $resolvedRoot = (Get-Item -LiteralPath $fixtureRoot).FullName
    if ($resolvedRoot -ne $fixtureRoot -or -not $resolvedRoot.StartsWith($tempRoot, [StringComparison]::OrdinalIgnoreCase) -or
        (Split-Path $resolvedRoot -Leaf) -notlike 'session-cleanup-fixture-*') { throw 'Unsafe fixture teardown path.' }
    Remove-Item -LiteralPath $resolvedRoot -Recurse -Force
}
