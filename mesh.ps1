param(
    [Parameter(Position=0)][string]$Action = 'status',
    [string]$ClusterConfig,
    [string]$Config,
    [string]$ProjectDir,
    [string]$Output,
    [string]$Run,
    [string]$Node,
    [string]$Kind,
    [string]$Artifact,
    [string[]]$Nodes,
    [int]$Job = 0,
    [switch]$NoRepo,
    [switch]$Attach,
    [switch]$Yes,
    [switch]$DryRun,
    [int]$Port = 3000,
    [int]$OfflinePort = 23981,
    [string]$OfflineDir,
    [string]$StateDir
)

$ErrorActionPreference = 'Stop'
$wslArgs = @()
if ($env:NODEMESH_WSL_DISTRO) { $wslArgs += @('-d', $env:NODEMESH_WSL_DISTRO) }
if ($env:NODEMESH_WSL_USER) { $wslArgs += @('-u', $env:NODEMESH_WSL_USER) }
$wslArgs += '--exec'
$python = if ($env:NODEMESH_WSL_PYTHON) { $env:NODEMESH_WSL_PYTHON } else { 'python3' }

function LinuxPath([string]$Path, [switch]$MissingAllowed) {
    $absolute = if ($MissingAllowed) {
        $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Path)
    } else {
        (Resolve-Path -LiteralPath $Path).Path
    }
    $linux = (& wsl.exe @wslArgs wslpath -a $absolute)
    if ($LASTEXITCODE -ne 0 -or !$linux) { throw "Cannot translate path: $Path" }
    return $linux.Trim()
}

$arguments = @((LinuxPath (Join-Path $PSScriptRoot 'mesh.py')))
if ($ClusterConfig) { $arguments += @('--config', (LinuxPath $ClusterConfig)) }
$arguments += $Action
switch ($Action) {
    'submit' {
        if (!$Config) { throw 'Supply -Config with a task file' }
        $arguments += @('--task', (LinuxPath $Config))
        if ($ProjectDir) { $arguments += @('--project-dir', (LinuxPath $ProjectDir)) }
        if ($NoRepo) { $arguments += '--no-repo' }
        if ($Attach) { $arguments += '--attach' }
        if ($Yes) { $arguments += '--yes' }
        if ($DryRun) { $arguments += '--dry-run' }
    }
    'run-logs' {
        if (!$Run) { throw 'Supply -Run' }
        $arguments += @('--run', $Run, '--job', "$Job")
    }
    'check' {
        if (!$Node) { throw 'Supply -Node' }
        $arguments += @('--node', $Node)
    }
    'sync' {
        if (!$Kind -or !$Artifact) { throw 'Supply -Kind and -Artifact' }
        $arguments += @('--kind', $Kind, '--artifact', $Artifact)
        if ($Nodes) { $arguments += '--nodes'; $arguments += $Nodes }
    }
    'sync-verify' {
        if (!$Kind -or !$Artifact) { throw 'Supply -Kind and -Artifact' }
        $arguments += @('--kind', $Kind, '--artifact', $Artifact)
        if ($Nodes) { $arguments += '--nodes'; $arguments += $Nodes }
    }
    { $_ -in @('fleet-config','artifact-config') } {
        if ($Output) { $arguments += @('--output', (LinuxPath $Output -MissingAllowed)) }
    }
    'serve' {
        $arguments += @('--port', "$Port", '--offline-port', "$OfflinePort")
        if ($OfflineDir) { $arguments += @('--offline-dir', (LinuxPath $OfflineDir)) }
        if ($StateDir) { $arguments += @('--state-dir', (LinuxPath $StateDir)) }
    }
}
& wsl.exe @wslArgs $python -B @arguments
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
