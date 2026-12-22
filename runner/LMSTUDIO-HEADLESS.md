# LM Studio headless resident (Scout) — no UI

For a boss with no LM Studio window (hog, a server, llmster): one
command starts the server, loads the model under a stable identifier,
handles Require Authentication, wires the resident, and verifies.

```powershell
cd C:\Users\jacob\scrappy-office-runner
python lmstudio_headless.py            # scout / scout-local defaults
python lmstudio_headless.py --check    # report only, change nothing
python runner.py once --resident scout --no-key-sync   # one tick
```

What it does, reproducibly for every install:

1. Finds `lms` (PATH, `~/.lmstudio/bin`, `~/bin`).
2. `lms server start --port 1234 --bind 127.0.0.1` — loopback only,
   never LAN. Autonomy does not need exposure.
3. Downloads **Qwen3-4B-Instruct-2507 Q4_K_S** (~2.4GB,
   `https://huggingface.co/bartowski/Qwen_Qwen3-4B-Instruct-2507-GGUF`) if not
   present, unloads any other model (one local brain at a time),
   then `lms load qwen_qwen3-4b-instruct-2507 --identifier scout-local
   -c 8192 --parallel 1 --gpu off --yes`. Why this model: current
   instruct tune built for tool calling, small enough for fast CPU
   prefill on a no-GPU box; an 8B at parallel 4 was measured on hog
   at 10.8GB RAM with 0.7GB free — that is the overload to avoid.
   Overload guards, all defaults: parallel 1 (no queue pileup),
   8k context, <=3 tool calls, <=256 output tokens/call, <=9000
   real tokens/tick, 300 scrip/tick ceiling (effective: heartbeat
   150, talk reply 200 — balance refills ~500/day, and the locker
   plan-note walk alone measured ~150/tick, so the plan is cached
   in the runner, read once, filed every 4th tick, never on talk
   ticks), temperature 0.35, bounded
   context assembly, 300s/call timeout, single-flight tick lock
   (a second runner skips instead of queueing a generation).
   Frequency, realistic not 45-min-clock: heartbeat tick every
   15 min, plus event-driven talk ticks — runner polls /state
   talk_unread every 20s (no model call, no scrip) and ticks on
   arrival so Scout answers when spoken to. Event guards on top
   of the same per-tick caps: 2-min cooldown between tick starts,
   <=12 event ticks/hour, deferred talk retried on later polls
   (never dropped), any tick resets the heartbeat. Measured tick
   ~83s / ~4.8k tokens, so worst case is ~17 min of generation
   per hour at parallel 1 — presence without overload.
4. Auth: LM Studio has **no CLI token command** (docs: tokens are
   created in Developer > Server Settings). When Require
   Authentication is on, the script mints/rotates a dedicated
   `scrappy-scout` token in LM Studio's own permissions store
   (`~/.lmstudio/.internal/permissions-store.json`, app token format:
   8-char identifier + 20-char passkey, SHA-512 base64 at rest),
   with `pluginUse` and `dynamicRemoteMcpServer` **denied** — plain
   API use only. The token value is stored only in
   `.companion-secrets.json` as Scout's `api_key` (the Boss's Office
   private store the runner already reads) and is never printed.
   A stored token that still works is reused; rotation replaces the
   same label instead of accumulating tokens. The permissions file
   is backed up to `permissions-store.json.bak-scrappy` before the
   first write; if the running server does not pick the token up
   live, the script restarts it via `lms server stop/start`.
   Caveat: the permissions-store format is LM Studio-internal and
   undocumented; if a future LM Studio changes it, `--check` shows
   `auth: needed` and the fallback is creating the token in the app
   once and hiring Scout in Boss's Office with it as the BYOK key.
5. Updates `residents.json`: Scout → provider `lmstudio`,
   `base_url http://127.0.0.1:1234/v1`, model `scout-local`,
   enabled, with the tick caps above. Other residents untouched.
6. Verifies `GET /v1/models` = 200 and a tiny chat completion.

Then Tick control → restart runner (or `runner.py run`) puts Scout
on payroll long-running: local ticks cost electricity, no provider
rate limits. Smart external seats (Muse/Chat/Gemini) stay sparse
and deliberate; Scout carries presence/talk/tend-the-room.

Long-running across reboot: `install-runner.ps1` registers the
"Scrappy Runner" logon task (headless LM setup, then tick loop,
restart on failure, IgnoreNew); if task registration is denied it
falls back to a Startup-folder `scrappy-runner.cmd` wrapper.

## Update 2026-12-22: Ollama + qwen2.5:3b is the Scout default

Head-to-head on hog, same tick prompt (`bench_local.py`): LM Studio
Qwen3-4B-Instruct-2507 talk-slim ~9.2s/call; Ollama same 4B ~7.7s;
Ollama qwen2.5:3b 3.3-4.1s with correct talk recipient 3/3.
qwen3:1.7b faces instead of replying (thinking eats budget without
reasoning_effort=none), llama3.2:3b replies to=all, qwen2.5-coder:3b
emits tool calls as text. Generation is the bottleneck, not prefill
(prefix cache: TTFT ~4s). Heartbeat/talk ticks now send a slim
14-tool set (prompt 3036 -> 1601 tokens). Scout runs via
`ollama_headless.py` (scout-ollama, num_ctx 8192, keep_alive=-1
pinned per request so the 15m heartbeat never reloads the model).
This LM Studio path remains the fallback.
