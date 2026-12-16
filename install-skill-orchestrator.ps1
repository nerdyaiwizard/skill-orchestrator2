#Requires -Version 5.1
[CmdletBinding()]
param(
    [string]$Target = "antigravity,grok",
    [switch]$WireGlobalAgentsHook,
    [switch]$SkipTests,
    [switch]$DryRun,
    [switch]$Rollback,
    [switch]$GrokJitProof,
    [switch]$RemoveLegacyOrchestrator,
    [switch]$WriteGrokConfig,
    [switch]$Verify
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Resolve-PythonCommand {
    foreach ($cand in @(,@("python"), ,@("py", "-3"), ,@("python3"))) {
        if (Get-Command $cand[0] -ErrorAction SilentlyContinue) {
            return ,$cand
        }
    }
    throw "Python 3.9+ not found in PATH ('python', 'py -3', or 'python3')."
}

[string[]]$py = Resolve-PythonCommand
$exe = $py[0]
$prefix = @()
if ($py.Length -gt 1) {
    $prefix = $py[1..($py.Length - 1)]
}

$installScript = Join-Path $PSScriptRoot "scripts\install.py"
$argsList = @($prefix) + @($installScript, "--target", $Target)
if ($WireGlobalAgentsHook) { $argsList += "--wire-global-agents" }
if ($SkipTests) { $argsList += "--skip-tests" }
if ($DryRun) { $argsList += "--dry-run" }
if ($Rollback) { $argsList += "--rollback" }
if ($GrokJitProof) { $argsList += "--grok-jit-proof" }
if ($RemoveLegacyOrchestrator) { $argsList += "--remove-legacy-orchestrator" }
if ($WriteGrokConfig) { $argsList += "--write-grok-config" }
if ($Verify) { $argsList += "--verify" }

& $exe @argsList
exit $LASTEXITCODE
