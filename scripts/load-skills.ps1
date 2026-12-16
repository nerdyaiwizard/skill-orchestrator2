#Requires -Version 5.1
param(
    [Parameter(Mandatory = $true)][string]$Task,
    [string]$Project = ".",
    [string]$Python = "python"
)
$ErrorActionPreference = "Stop"
$discover = Join-Path $PSScriptRoot "discover_skills.py"
$raw = (& $Python $discover --project $Project --task $Task --load-list-json | Out-String)
if ($LASTEXITCODE -ne 0) {
    throw "discover_skills.py failed (exit $LASTEXITCODE)"
}
$data = $raw | ConvertFrom-Json
if ($data.gap -or -not $data.paths) {
    Write-Output "gap: true (no skills to Read)"
    exit 0
}
Write-Output "Read only these SKILL.md files:"
foreach ($item in $data.paths) {
    Write-Output $item.skill_md
}
