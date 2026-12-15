# Register a separate weekly task for the personal radar.
# This does not modify the existing CompRadar-Weekly task.

$ErrorActionPreference = "Stop"
$projectDir = Split-Path -Parent $PSScriptRoot
$scriptPath = Join-Path $projectDir "scripts\run_personal_weekly.ps1"
$taskName = "CompRadar-Personal-Weekly"

if (-not (Test-Path -LiteralPath $scriptPath)) {
    throw "script not found: $scriptPath"
}

$action = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$scriptPath`""
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday -At 10:15am
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable `
    -DontStopOnIdleEnd -ExecutionTimeLimit (New-TimeSpan -Minutes 45)

Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger `
    -Settings $settings `
    -Description "Weekly catalog-only CS competition radar for personal use" -Force | Out-Null

Write-Output "Scheduled task registered: $taskName (every Monday 10:15)"

