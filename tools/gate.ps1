param([switch]$Strict)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

function Invoke-Gate {
    param([string]$Name, [string[]]$CommandArgs)
    Write-Host "== $Name ==" -ForegroundColor Cyan
    & python @CommandArgs
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[FAIL] $Name" -ForegroundColor Red
        exit $LASTEXITCODE
    }
    Write-Host "[OK] $Name" -ForegroundColor Green
}

Invoke-Gate "requirements" @("tools/extract_requirements.py")
Invoke-Gate "packs" @("tools/gen_packs.py")

if ($Strict) {
    Invoke-Gate "migrate" @("manage.py", "migrate", "--noinput")
    Invoke-Gate "coverage" @("tools/check_coverage.py")
    Invoke-Gate "schema" @("tools/check_schema.py", "--strict")
} else {
    Invoke-Gate "coverage-bootstrap" @("tools/check_coverage.py", "--allow-empty")
    Invoke-Gate "schema-bootstrap" @("tools/check_schema.py")
}
