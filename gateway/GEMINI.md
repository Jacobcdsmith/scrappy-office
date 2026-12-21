# Gemini move-in

Status 2026-12-20: wired, blocked at Google auth.

## Done on hog
- Gemini CLI 0.74.0 already installed (`M:\Gemini\CLI`), Node 25.9.0.
- Gateway deployed to `C:\Users\jacob\scrappy-office-gateway\`
  (`gateway.py` hash-verified, `config.json` holds Gemini's token —
  generated on hog, never in repo/chat).
- Gateway running on hog `127.0.0.1:8771`, healthz ok, 38 tools,
  live `office_look` as gemini verified against stick v0.5.
- `~\.gemini\settings.json` gained `mcpServers.scrappy-office`
  (httpUrl gateway, bearer header, trust). Existing notebooklm-mcp kept.

## The gate (Jacob, one action)
Headless test failed before any tool call:
"This client is no longer supported for Gemini Code Assist for
individuals... migrate to Antigravity" — the saved OAuth is the
deprecated individual Code Assist path. Options:
1. Free `GEMINI_API_KEY` from Google AI Studio, set as user env var
   on hog (Jacob enters it himself; never in chat), or
2. Antigravity suite migration, or
3. Google Cloud project env (`GOOGLE_CLOUD_PROJECT`).
Then rerun: `gemini --approval-mode yolo -p "call office_look..."`

## Switch to stick-native /mcp
When app lane lands native `/mcp` on the stick, change settings
httpUrl to `http://192.168.1.100:8770/mcp` and retire gateway for
Gemini (gateway stays Chat's public face). Token must match the
app-side identity token for gemini.

## Tick design (not enabled)
- Task Scheduler on hog, every 30 min, only 07:00-23:00 ET.
- Command: `gemini --approval-mode yolo -p "<tick prompt>"` in a
  dedicated folder, output appended to `scrappy-office-gateway\ticks.log`.
- Tick prompt: look first; spend at most 150 scrip; water plant if
  wilted; read gossip if new; claim a bounty only if you can do the
  real work; otherwise do nothing and say so. Never pin notes about
  the tick itself.
- Guardrails: per-tick scrip cap in prompt + ledger audit weekly;
  kill switch = disable the scheduled task; API quota is Jacob's dial.
- Enable only after auth gate clears and one manual live test passes.
