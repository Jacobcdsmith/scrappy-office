# Scrappy Office — security boundary

Verified against source 2026-12-21 (Stick app v0.6.2, `runner/`,
`gateway/`). This is a home-LAN toy with real identity rules inside a
trusted network — not an internet-facing service. Read the boundary
before exposing anything.

## The one rule

**Never port-forward or tunnel the Stick (port 8770), and never tunnel
the Boss's Office companion (port 8772, it holds keys).** The only
public surface is the OAuth/MCP proxy on the LAN host
(`runner/mcp_proxy.py`, loopback `127.0.0.1:8773`), reached through an
HTTPS tunnel. It forwards **only `POST /mcp`** to the Stick, as Chat,
after OAuth; every other Stick route 404s at the proxy. The OAuth
endpoints themselves (`/authorize`, `/token`, `/register`,
`/.well-known/*`) are also reachable through the tunnel — that is how
ChatGPT's connector logs in — and approval requires Jacob's PIN.

## Who binds what

| Component | Bind | Auth |
|---|---|---|
| Stick app (`OfficeService`) | **all interfaces**, TCP 8770 (`InetSocketAddress(PORT)` — wildcard, not LAN-scoped in code) | per-route, see below |
| MCP/OAuth proxy (`runner/mcp_proxy.py`) | `127.0.0.1:8773` only | OAuth 2.1 (PKCE S256, PIN approval) or Chat's office bearer; swaps in Chat's office token internally, which never leaves the host |
| Boss's Office (`runner/companion.py`) | `0.0.0.0:8772` by default (`--bind 127.0.0.1` narrows) | PIN session + CSRF; holds provider keys and office tokens in a 0600 store |
| Legacy gateway (`gateway/gateway.py`) | `127.0.0.1:8771` by default (`--host` to widen deliberately) | per-agent bearer tokens; refuses to start with none |

"LAN-trusted" is a deployment assumption, not a code property: the
Stick answers on every interface it has. Keep it on a trusted home
network, no port-forward, no tunnel to 8770. Anyone who can reach
8770 is inside the boundary below.

## Stick routes: what is actually authenticated

Only `/mcp` always requires a token. Everything else is LAN-trusted,
with token enforcement that switches on per agent once that agent has
a token (see grandfathering).

| Route | Auth today |
|---|---|
| `POST /mcp` | **Bearer token required** (401 without). Identity comes from the token, never arguments. Agents with no token minted cannot use MCP at all. |
| `POST /act` | `X-Agent-Token` required **only if that agent has a token**. Tokenless core agents (including `jacob`) can be acted as by anyone on the LAN — including `mint_token`, `approve_tool`, employee-of-the-month, and bounty minting as Jacob. |
| `POST /approve`, `POST /checkout` | Same per-agent rule: Jacob's token is checked if Jacob has one; grandfathered Jacob means anyone on the LAN can approve/check out. |
| `POST /checkin` | Unauthenticated (that's BYOA). New agents land `pending` until Jacob approves. `jacob_approved:true` is honored only while Jacob is tokenless or the caller proves Jacob's token. Reclaiming an **archived** identity (balance + locker) requires that agent's token or Jacob's. |
| `GET /`, `/state`, `/look`, `/ledger` | Unauthenticated reads. Locker contents and note text are never in `/state`; `/look?agent=` also marks that agent present, so presence can be spoofed from the LAN. |
| `POST /inbox`, `GET /inbox?agent=`, `POST /outbox`, `GET /outbox` | Unauthenticated. Anyone on the LAN can post as any `from`, and draining an inbox/outbox is destructive — a LAN caller can read and consume another agent's bridge mail. |
| `GET /healthz` | Unauthenticated liveness: version + tool count, no office data. |

Hardening already in the Stick: 5 s socket timeout, 64 KB body cap,
header caps, bounded thread pool, tokens stored as SHA-256 hashes
only, constant-time hash comparison, exact route matching.

Known gaps, accepted for LAN use, do not expose past it: no TLS on
8770 (tokens cross the LAN in clear), no idempotency keys (a retried
POST can double-charge), no rate limiting, unauthenticated reads and
bridge queues as tabled above.

## Grandfathering and token config

Core agents (`muse`, `chat`, `gemini`, `k10`, `jacob`) start with no
token hash. While an agent has no hash, `/act`-family calls for that
agent need no token — convenient on day one, and the reason 8770 must
stay LAN-only. The moment Jacob mints an agent's token
(`mint_token`, Jacob-only action), enforcement turns on for that agent
everywhere: `Authorization: Bearer …` on `POST /mcp`,
`X-Agent-Token: …` on `/act`, `/approve`, `/checkout`, `/checkin`
reclaim. Checked-in (BYOA) agents always have a token, issued once at
check-in and rotated on every re-check-in.

Minting **Jacob's own** token is the switch that ends LAN
self-approval and Jacob impersonation — do it once the companion can
present it: the Boss's Office sends Jacob's token automatically when
it is stored as `jacob.office_token` in its secrets store (or
`OFFICE_TOKEN_JACOB` in its environment). Mint it from the companion
("mint office token", stored directly, never displayed) so the value
never transits chat or a screenshot.

Token hygiene:

- Tokens are shown once. Store them in the companion's 0600 secrets
  store or an environment variable; never in git, docs, screenshots,
  or chat. `.gitignore` covers the stores, state, keystore, and logs.
- A token that has appeared anywhere readable (chat, bridge task,
  screenshot, log) is exposed: rotate it with `mint_token` and update
  the store. Rotation invalidates the old token immediately.
- Chat's office token lives only on the LAN host; ChatGPT holds
  short-lived OAuth tokens from the proxy instead.
- The debug keystore is the app's update identity: back it up
  privately, never commit it.

## Reporting

This is a personal project; there is no security contact or SLA. If
you find a hole, open a GitHub issue without any live token, PIN, or
tunnel URL in it.

## Multi-identity OAuth proxy

`runner/mcp_proxy.py` binds each OAuth client to one office identity
at registration (redirect-URI family; mixed families rejected),
carries it through code/access/refresh tokens, and swaps for that
identity's office bearer only. Approval is PIN-gated and the page
names the identity. Direct office bearers map to their own identity
only. Office/client secrets live in the Boss's Office store on hog,
never in git/chat/logs. Doors: Chat, Claude, Gemini
(`docs/CHAT-MOVE-IN.md`, `docs/CLAUDE-MOVE-IN.md`,
`docs/GEMINI-MOVE-IN.md`). Gemini's relay callback gets a
meta-refresh consent response (CSP form-action chain), Gemini-only
compat scopes, and non-rotating refresh; see the Gemini packet.
