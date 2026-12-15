# Weekly run of the personal catalog-only competition radar.
# This script is intentionally ASCII-only for Windows PowerShell 5.1.

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$projectDir = Split-Path -Parent $PSScriptRoot
Set-Location $projectDir
$env:PYTHONIOENCODING = "utf-8"

# Scheduled tasks can inherit an old environment block. Read the optional key
# directly from the user profile so the personal radar never needs the display
# version's key environment variable.
if (-not $env:PERSONAL_RADAR_SERPAPI_KEY) {
    $apiKey = [Environment]::GetEnvironmentVariable("PERSONAL_RADAR_SERPAPI_KEY", "User")
    if ($apiKey) { $env:PERSONAL_RADAR_SERPAPI_KEY = $apiKey }
}

$outDir = Join-Path $projectDir "personal_outbox"
if (-not (Test-Path -LiteralPath $outDir)) {
    New-Item -ItemType Directory -Path $outDir | Out-Null
}
$logFile = Join-Path $outDir "run.log"
$lastLog = Join-Path $outDir "last-run.log"

function Write-Log([string]$Message) {
    Write-Output $Message
    Add-Content -LiteralPath $logFile -Value $Message -Encoding UTF8
}

function Get-Stamp {
    return (Get-Date -Format "yyyy-MM-dd HH:mm:ss")
}

Write-Log "[$(Get-Stamp)] personal competition radar: weekly run started"
try {
    $previousEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    # Unlike the display radar's rolling checks, personal mode must refresh
    # every catalog entry once a week so old evidence cannot become stale.
    python -m personal_radar run --force --limit 120 *> $lastLog
    $runCode = $LASTEXITCODE
    $ErrorActionPreference = $previousEap
    if (Test-Path -LiteralPath $lastLog) {
        Get-Content -LiteralPath $lastLog -Encoding UTF8 | ForEach-Object {
            Write-Log $_
        }
    }
    if ($runCode -ne 0) {
        throw "personal_radar run exited with code $runCode"
    }
    Write-Log "[$(Get-Stamp)] finished. reports are in personal_outbox"
}
catch {
    Write-Log "[$(Get-Stamp)] FAILED: $($_.Exception.Message)"
    exit 1
}

