# Register the Scrappy Office key-sync watcher as a logon task on hog.
# Keys stay in the gitignored local store; this script holds no secrets.
# Remove with: Unregister-ScheduledTask -TaskName "Scrappy Key Sync" -Confirm:$false
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = (Get-Command python -ErrorAction Stop).Source
$action = New-ScheduledTaskAction -Execute $python `
  -Argument "key_sync.py watch --probe-local" -WorkingDirectory $here
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet -RestartCount 3 `
  -RestartInterval (New-TimeSpan -Minutes 1) `
  -ExecutionTimeLimit (New-TimeSpan -Days 365)
Register-ScheduledTask -TaskName "Scrappy Key Sync" -Action $action `
  -Trigger $trigger -Settings $settings -Force | Out-Null
Start-ScheduledTask -TaskName "Scrappy Key Sync"
Write-Output "Scrappy Key Sync task registered and started."
