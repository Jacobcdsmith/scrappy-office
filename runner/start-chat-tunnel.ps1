# Start the Chat MCP tunnel: OAuth door + path-restricted proxy + cloudflared quick tunnel.
# Quick-tunnel URL changes on every restart; current URL lands in
# tunnel-url.txt next to this script. Named-tunnel upgrade: create a
# tunnel in Cloudflare Zero Trust, route a hostname (e.g.
# office.jacobcdsmith.com) to http://127.0.0.1:8773, run
# `cloudflared tunnel run <name>` instead of the quick tunnel below.
$ErrorActionPreference = "SilentlyContinue"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$proxyPort = 8773

$listening = Get-NetTCPConnection -LocalPort $proxyPort -State Listen -ErrorAction SilentlyContinue
if (-not $listening) {
    Start-Process python -ArgumentList "$here\mcp_proxy.py", "--port", $proxyPort, "--init-predefined-secret" `
        -WorkingDirectory $here -WindowStyle Hidden
    Start-Sleep 2
}

$cf = "C:\Program Files (x86)\cloudflared\cloudflared.exe"
if (-not (Test-Path $cf)) { $cf = (Get-Command cloudflared).Source }
$log = "$here\cloudflared.log"
if (Test-Path $log) { Remove-Item $log -Force }
$p = Start-Process $cf -ArgumentList "tunnel", "--url", "http://127.0.0.1:$proxyPort", `
    "--no-autoupdate" -WorkingDirectory $here -WindowStyle Hidden `
    -RedirectStandardError $log -PassThru
$p.Id | Set-Content "$here\cloudflared.pid"

for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep 1
    $m = Select-String -Path $log -Pattern "https://[a-z0-9-]+\.trycloudflare\.com" |
        Select-Object -First 1
    if ($m) {
        $url = $m.Matches[0].Value
        $url | Set-Content "$here\tunnel-url.txt"
        Write-Host "MCP tunnel: $url/mcp"
        exit 0
    }
}
Write-Host "tunnel URL not found in log yet; check cloudflared.log"
exit 1
