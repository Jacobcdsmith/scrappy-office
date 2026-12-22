# Register the Boss's Office companion (port 8772, LAN only) as a logon
# task so it survives reboot/logoff without a terminal. Reproducible for
# every install: run once from the runner folder.
#   powershell -ExecutionPolicy Bypass -File install-companion.ps1
# Remove with: Unregister-ScheduledTask -TaskName "Scrappy Boss Office" -Confirm:$false
# First start still needs SCRAPPY_COMPANION_PIN in the user environment
# (see COMPANION.md); after that only the salted hash is read. This
# script holds no secrets and never tunnels/forwards 8772.
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = (Get-Command python -ErrorAction Stop).Source
# Prefer pythonw so no console window sits on the desktop; fall back to python.
$pythonw = Join-Path (Split-Path -Parent $python) "pythonw.exe"
if (Test-Path $pythonw) { $exe = $pythonw } else { $exe = $python }
$action = New-ScheduledTaskAction -Execute $exe `
  -Argument "companion.py" -WorkingDirectory $here
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet -RestartCount 10 `
  -RestartInterval (New-TimeSpan -Minutes 1) `
  -ExecutionTimeLimit (New-TimeSpan -Days 365) `
  -MultipleInstances IgnoreNew -AllowStartIfOnBatteries `
  -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName "Scrappy Boss Office" -Action $action `
  -Trigger $trigger -Settings $settings -Force | Out-Null
# Start now unless something already listens on 8772 (no duplicates).
$listening = Get-NetTCPConnection -LocalPort 8772 -State Listen `
  -ErrorAction SilentlyContinue
if (-not $listening) {
  Start-ScheduledTask -TaskName "Scrappy Boss Office"
}
Write-Output "Scrappy Boss Office task registered (at logon, restart on failure) and started if it was down."
