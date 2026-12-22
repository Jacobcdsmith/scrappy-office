# Scrappy resident runner autostart (reproducible, no secrets).
# At logon: headless Ollama setup (server + scout-ollama model,
# keep-alive pinned, parallel 1) then the resident tick loop.
# LM Studio fallback: swap ollama_headless.py for lmstudio_headless.py
# and point Scout back at 127.0.0.1:1234 / scout-local.
# Run once:  powershell -ExecutionPolicy Bypass -File install-runner.ps1
$ErrorActionPreference = "Stop"
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
$runner = Join-Path $dir "start-runner.ps1"
@"
Set-Location "$dir"
python ollama_headless.py >> runner-autostart.log 2>&1
python runner.py run --no-key-sync >> runner-autostart.log 2>&1
"@ | Set-Content -Path $runner -Encoding ASCII
$action = New-ScheduledTaskAction -Execute "powershell.exe" `
  -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$runner`""
$trigger = New-ScheduledTaskTrigger -AtLogOn
$settings = New-ScheduledTaskSettingsSet -RestartCount 10 `
  -RestartInterval (New-TimeSpan -Minutes 2) `
  -ExecutionTimeLimit (New-TimeSpan -Hours 0) `
  -MultipleInstances IgnoreNew
try {
  Register-ScheduledTask -TaskName "Scrappy Runner" -Action $action `
    -Trigger $trigger -Settings $settings -Force | Out-Null
  $state = (Get-ScheduledTask -TaskName "Scrappy Runner").State
  if ($state -ne "Running") { Start-ScheduledTask -TaskName "Scrappy Runner" }
  "Scrappy Runner task registered and started (MultipleInstances=IgnoreNew)"
} catch {
  # Some sessions cannot register tasks (Access denied): fall back
  # to a Startup-folder .cmd wrapper (a bare .ps1 there does not run).
  $startup = [Environment]::GetFolderPath("Startup")
  "@echo off`r`npowershell -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$runner`"`r`n" |
    Set-Content -Path (Join-Path $startup "scrappy-runner.cmd") -Encoding ASCII
  Start-Process powershell -ArgumentList "-NoProfile","-WindowStyle","Hidden","-ExecutionPolicy","Bypass","-File",$runner
  "Scheduled task denied; Startup-folder wrapper installed and runner started"
}
