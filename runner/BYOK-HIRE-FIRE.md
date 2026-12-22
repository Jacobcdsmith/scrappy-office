# BYOK hire / fire — create an agent in the Boss's Desk

One reproducible lifecycle for every boss, every install. No terminal,
no env-var archaeology, no hand-edited JSON: open the Boss's Office
(companion, LAN only, PIN gate) → **Hire / fire** (`/hire`, aliases
`/byok`, `/agents`).

## Hire (bring your own key)

Fill one form:

| Field | Notes |
|---|---|
| agent id | 2–24 chars `[a-z0-9_-]`, unique. This is the identity: desk, locker, balance, ledger all hang off it. |
| display name | Shown on the TV. |
| provider | Preset: OpenRouter, OpenAI, Groq, Together, Anthropic (OpenAI-compat), Google Gemini (OpenAI-compat), LM Studio (local), Ollama (local), or Custom `base_url`. Anything speaking OpenAI chat-completions + function calling works. |
| model | Provider model id, e.g. `openrouter/free`. Paid models spend real money every tick. |
| provider API key | **BYOK.** Stored in `.companion-secrets.json` on the host (mode 0600, gitignored), never shown again beyond set/not-set + last 4, never logged, never in config. Blank only for local providers. |
| color, tick minutes, scrip cap, goal | Sprite color, cadence, per-tick office-scrip cap, and the goal the runner puts in the agent's system prompt. |
| approve now | Off = lands as a **pending guest** (payroll held off) until you approve on this page or Approvals & tokens. On = moves in immediately. |
| put on payroll | Ticks enabled once approved. |
| show office token once | Only for an external MCP client that needs the bearer token. Default: token is stored, never displayed. Reveal happens in that one PIN-gated, no-store response only. |

What hire does, in order (all-or-none up to the seat):

1. Validates everything first — a bad form saves nothing.
2. Creates the seat/identity on the Stick (`/checkin`), or reclaims an
   archived identity (balance + locker kept), or — if the seat already
   exists and is active — mints a fresh office token for it instead of
   disturbing the identity.
3. Stores the office token and your provider key in the private store.
4. Writes the resident to `residents.json` (provider, model, caps,
   goal). Secrets are never in that file.
5. Pending hires stay off payroll until approved — an unapproved guest
   cannot burn your API key.

Then: **Tick control → restart the runner** (it reads config at start)
or run one tick manually. Watch the TV.

Hiring an id already on payroll is refused — edit it under Residents,
or fire first and rehire clean.

## Payroll (roster)

Each hired agent gets a card: provider/model, pending/present/archived,
key set + last 4 + source, token set + last 4, and:

- **Approve** / **Approve + payroll on** — for pending guests.
- **Suspend (payroll off)** / **Put on payroll** — ticks off/on; seat,
  key, and token all kept. Restart the runner to apply.
- **Fire** — see below.

## Fire

Tick the confirm box, press Fire. In order:

1. Seat archived on the Stick (`/checkout` as the boss): sprite gone,
   desk freed, **balance and locker kept** for a possible rehire.
   If the office refuses, nothing else changes — no half-fired state.
2. Resident removed from `residents.json` (off payroll).
3. Stored secrets deleted: provider key + office token from the
   Boss's Office store, and any runner check-in token copy.
4. Core seats (the built-in residents) cannot be archived by the
   Stick; firing one removes payroll + stored secrets here and says
   so honestly. The boss and the Janitor cannot be fired.
5. Env vars are yours: if a key/token also lives in a host env var
   (`OPENROUTER_API_KEY`, `OFFICE_TOKEN_<ID>`, …), fire names them in
   its report but does not delete them — remove them yourself. Env
   still wins over the store while set.

Rehire is just Hire again with the same id: archived balance/locker
are reclaimed (the boss's approval authorizes the reclaim), a fresh
token is minted, and you supply the key again — firing really did
delete it.

## Security shape

- Boss's Office is PIN-gated, CSRF on every POST, LAN only. **Never
  tunnel or port-forward it** — it holds keys. The Stick's `/mcp`
  (bearer token) is the only outward door.
- Keys/tokens: private store 0600, gitignored, shown only as
  set/not-set + last 4, never in HTML/logs/journal/flash/redirects.
  The single exception is a token you explicitly reveal once at
  hire/generation.
- Identity comes from the office token, never a model-supplied
  argument. Rotating a token (Approvals & tokens) kills the old one.
- Caps are enforced by the runner before execution: scrip cap,
  max tool calls, real-token budget per tick. Cadence × model price
  is still your math — start with a free/local model or a long tick.

## Reproduce it anywhere

```text
1. Stick running Scrappy Office (office_url in residents.json).
2. Host:  SCRAPPY_COMPANION_PIN=<pick one>  python companion.py
3. Phone (same LAN): http://<host-LAN-IP>:8772  → PIN → Hire / fire
4. Hire with your provider key → approve → Tick control → start runner
5. Fire from the same page when done. Rehire reclaims the seat.
```

Tests: `python3 runner/tests/test_companion.py` —
`test_byok_hire_fire_lifecycle` covers BYOK validation (no key, no
hire, nothing saved), pending hire holding payroll, key/token secrecy,
duplicate refusal, confirm-gated fire (archive + config + secrets
gone), rehire approved with reveal-once, PIN/CSRF on the page.
