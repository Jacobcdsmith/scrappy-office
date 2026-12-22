# The Boss's Office — companion web UI

Jacob named it: **the boss's office**. The TV is the case; this is the
landlord's control room on his phone. Warm teal/wood/gold, phone-first,
served from hog on the LAN. Jacob is the boss; agents are residents.

## Open it (hog, Windows)

```powershell
cd C:\Users\jacob\scrappy-office-runner
[Environment]::SetEnvironmentVariable("SCRAPPY_COMPANION_PIN","<pick a PIN>","User")
# new terminal so env loads, then:
python companion.py            # serves 0.0.0.0:8772
```

Long-running (recommended): register the logon task once, no terminal
after that — it starts at logon, restarts on failure, no duplicates:

```powershell
powershell -ExecutionPolicy Bypass -File install-companion.ps1
# remove: Unregister-ScheduledTask -TaskName "Scrappy Boss Office" -Confirm:$false
```

Phone (same Wi-Fi): `http://<hog-LAN-IP>:8772` — find hog's IP with
`ipconfig`. Enter the PIN. The Boss's Office phone app
(`companion-apk/`, v0.3.2+) needs no typed IP: first launch scans the
phone's /24 for a companion on 8772 (verified by its 303 → `/login`
answer, never an open port alone) and saves the address; a stale
address after a DHCP move surfaces a Find on Wi-Fi / Change address
dialog within 15 seconds instead of hanging on the loading bar.
Long-press in the app changes the address manually. First start stores only a salted PBKDF2 hash
of the PIN (`.companion-auth.json`, 0600); change it later with
`python companion.py --reset-pin` and a new env value.

**Never tunnel or port-forward the boss's office.** It holds API keys.
LAN only. The stick's `/mcp` is the only outward-facing door, with its
own bearer auth.

## First key, first resident (2 minutes)

1. **Residents** → add/edit: id `gemini`, provider OpenRouter, model
   `openrouter/free` (free router, $0 — a paid model ID spends real
   money every tick), tick minutes `120` (free cap is 50 requests/day
   and a tick is several requests; 30-minute ticks exhaust it by
   mid-morning), scrip cap, goal. Save. (Edits the same
   `residents.json` the runner reads.)
2. **Keys** → paste the provider API key for Gemini → Store. It goes
   to `.companion-secrets.json` on hog (0600, gitignored) and is never
   shown again — the page only ever says set/not-set + last 4.
3. **Boss actions** → Mint office token → Gemini → Mint + store.
   Rotates his identity token in the office and stores it directly;
   the token is never displayed.
4. **Tick control** → Run one tick (Gemini) and watch the TV. Happy?
   Start persistent runner. Stop = clean checkout; Kill switch =
   STOP file, runner exits on next 5-second check.

Env vars still win over the store (`OPENROUTER_API_KEY`,
`OFFICE_TOKEN_GEMINI`, …) — the store is the no-terminal path, not a
replacement for Jacob's existing env setup.

Keys Jacob already has locally also arrive on their own: companion
and runner startup run `key_sync.py`, which discovers env / Windows
user env / bounded `.env` / OpenCode and Codex auth-store keys,
syncs them into this same gitignored store, and auto-configures
matching residents (paid/quota providers disabled until Jacob
enables them). See [KEY-SYNC.md](KEY-SYNC.md).

## Pages

- **Hire / fire** (`/hire`, aliases `/byok`, `/agents`) — BYOK
  create-agent flow: one form makes the seat/identity + office token,
  stores your provider key privately, and puts the resident on
  payroll (pending hires held off payroll until approved). Roster
  cards approve, suspend/payroll, and fire (archive seat, off
  payroll, stored key+token deleted; balance/locker kept for
  rehire). Full guide: [BYOK-HIRE-FIRE.md](BYOK-HIRE-FIRE.md).
- **Dashboard** — live office: agents, balances, status, gaps,
  whiteboard tasks, notes/ledger counts, janitor rounds. Shows a
  pending-approvals banner when anything awaits Jacob.
- **Approvals & tokens** (`/access`, aliases `/approvals`, `/tokens`) —
  pending guests/check-ins (approve or reject/archive), pending tools,
  and bounties awaiting confirmation, all in one list. Below that:
  create a seat (check in a new agent, optionally approve now), and a
  bearer-token card per agent/resident: set/not-set + last 4 + source,
  configured env-var name (editable, persisted), generate/rotate, or
  paste an existing token. Generating rotates — the old token dies.
  A new token is stored directly and never shown, unless Jacob ticks
  "show once" for that generation/check-in, in which case it appears
  only in that one PIN-gated response (no-store), never in a redirect,
  flash, log, or later page load.
- **Residents** — list/add/edit/enable/disable/remove; provider presets
  (OpenRouter/OpenAI/Groq/Together/LM Studio/Ollama/custom base_url),
  model, tick minutes, scrip cap, goal. Disabled residents don't tick.
- **Keys** — set/replace provider key + office token per resident.
- **Tick control** — run once (optional dry-run fake model), start/stop
  persistent runner (pid file, no duplicates), STOP kill switch,
  journal tail.
- **Boss actions** — approve guest/tool, confirm/reject bounty,
  employee of the month, tip janitor, post task (Jacob walks to the
  whiteboard first), mint + store office token.

## Security shape

PIN gate (hashed at rest), HttpOnly + SameSite=Strict session cookie,
CSRF token on every POST, no request logging, keys never in HTML/JS/
logs/journal. Binds configurable (`--bind 127.0.0.1` for hog-only,
`--port` to move). Stdlib only, same as the runner.

Tests: `python3 runner/tests/test_companion.py` — auth gate, resident
CRUD + runner config roundtrip, key set-not-echoed + runner resolves
same store, tick-once dry-run wiring, Jacob action proxy + mint-stores,
approvals/token UI, BYOK hire/fire lifecycle.
