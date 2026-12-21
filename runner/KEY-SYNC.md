# Local key auto-sync — discovery without committing secrets

Jacob's rule: keys are stored locally and never pushed to the
repository. `key_sync.py` is the auto-discovery layer for that rule.

## What it does

On every runner invocation, every Boss's Office companion start, and
continuously under `watch`, it:

1. Discovers provider keys Jacob already has on the machine.
2. Syncs them into `runner/.companion-secrets.json` — the same
   gitignored, private store the Boss's Office Keys page writes and
   the runner reads after env vars.
3. Auto-configures a matching resident in gitignored
   `runner/residents.json` when none exists, preserving every
   existing resident choice (model, enabled, cadence, caps, goal).
4. Syncs office identity tokens from env / runner checkin store into
   the same companion store.
5. Reports provider, source, resident ids, and counts only. Secret
   values and fragments are never printed or logged.

Paid and subscription-quota providers (OpenAI, Groq, Together,
Google, DeepSeek, xAI, OpenCode Go) auto-create **disabled** — Jacob
enables them in the Boss's Office. Only OpenRouter's $0
`openrouter/free` resident auto-creates enabled, at 120-minute ticks.

## Discovery sources (allowlist, in precedence order)

1. Process environment: `OPENROUTER_API_KEY`, `OPENCODE_GO_API_KEY` /
   `OPENCODE_API_KEY`, `OPENAI_API_KEY`, `GROQ_API_KEY`,
   `TOGETHER_API_KEY`, `GEMINI_API_KEY` / `GOOGLE_API_KEY`,
   `DEEPSEEK_API_KEY`, `XAI_API_KEY`, `OFFICE_TOKEN_<RESIDENT>`.
2. Windows user environment (`HKCU\Environment`) — so a key set with
   `[Environment]::SetEnvironmentVariable(..., "User")` is found
   without reopening terminals.
3. Bounded `.env` files only: `runner/.env.local`, `runner/.env`,
   `~/.gemini/.env`, `~/.config/opencode/.env`. Only allowlisted
   variable names are read.
4. OpenCode auth store (`~/.local/share/opencode/auth.json`, or
   `$XDG_DATA_HOME/opencode/auth.json`): API-key entries for known
   providers, including `opencode-go`. OAuth entries are ignored —
   access tokens are never copied.
5. Codex auth store (`~/.codex/auth.json`): `OPENAI_API_KEY` field
   only.
6. The Boss's Office store itself, lowest precedence: a key Jacob
   pasted into Keys (or one retrieved into the store) is preserved
   and counts as discovered; only a higher-precedence source replaces
   it.

It never scans the disk, never reads browser cookies or saved
passwords, and never creates accounts. Retrieving a new key from a
provider website stays a separate, Jacob-approved step; once that
key lands in any source above, sync picks it up on its own.

With `--probe-local`, reachable LM Studio (`127.0.0.1:1234`) and
Ollama (`127.0.0.1:11434`) also auto-configure disabled residents.

## Run it

```powershell
cd C:\Users\jacob\scrappy-office-runner
python key_sync.py sync --probe-local     # one pass
python key_sync.py sync --dry-run         # report only, writes nothing
python key_sync.py watch --probe-local    # poll every 30s, sync changes
python key_sync.py verify-gitignore       # prove local files stay local
```

Runner and companion run one pass automatically at startup
(`runner.py --no-key-sync` opts out). For always-on sync on hog,
`install-key-sync.ps1` registers a logon scheduled task running the
watcher; remove it with
`Unregister-ScheduledTask -TaskName "Scrappy Key Sync"`.

## Local-only guarantee

`.gitignore` covers `residents.json` (+ `.bak`), `.secrets.json`,
`.companion-secrets.json`, `.companion-auth.json`, `.env*` (except a
future `.env.example`), `*.local.json`, the sync lock, and temp
files. `verify-gitignore` fails loudly if a required pattern goes
missing. Writes are atomic; a lock plus fresh-read merge preserves a
key stored concurrently by another process.

Tests: `python3 runner/tests/test_key_sync.py` — discovery sources,
OAuth ignored, manual store preserved, existing choices preserved,
dry-run writes nothing, local probe, gitignore patterns, and no fake
secret appears in any report.
