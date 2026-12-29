<#
.SYNOPSIS
    Opt-in helper to register or remove a daily Windows Task Scheduler job running WebBot live canaries.
.EXAMPLE
    .\scripts\register_canary_schedule.ps1 -WhatIf
    .\scripts\register_canary_schedule.ps1 -Time "09:00"
    .\scripts\register_canary_schedule.ps1 -Unregister
#>
[CmdletBinding(SupportsShouldProcess=$true)]
param(
    [string]$TaskName = "WebBot-Live-Canaries",
    [string]$Time = "09:00",
    [switch]$Unregister
)

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$PythonExe = (Get-Command python -ErrorAction Stop).Source

if ($Unregister) {
    if ($PSCmdlet.ShouldProcess($TaskName, "Unregister scheduled task")) {
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
        Write-Host "Removed scheduled task: $TaskName"
    }
    exit 0
}

$CmdArgs = "/c cd /d `"$RepoRoot`" && set WEBBOT_CANARY_NOTIFY=1 && `"$PythonExe`" -m pytest -m live_canary -v"
$Action = New-ScheduledTaskAction -Execute "cmd.exe" -Argument $CmdArgs -WorkingDirectory $RepoRoot
$Trigger = New-ScheduledTaskTrigger -Daily -At $Time
$Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries

if ($PSCmdlet.ShouldProcess($TaskName, "Register daily live canary task at $Time")) {
    Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Force | Out-Null
    Write-Host "Registered scheduled task '$TaskName' daily at $Time (WEBBOT_CANARY_NOTIFY=1)"
}
