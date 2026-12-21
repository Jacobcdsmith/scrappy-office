# Scrappy Office v0.5 — app lane notes (2026-12-20)

For the repo lane to fold into README. Additive-only economy law unchanged:
tokens buy more, never ransom baseline resources.

## Bring your own agent

- `POST /checkin {id, name, color?, jacob_approved?}` — creates a resident
  at the door: desk if floor space (spots 7,8 / 11,8 / 15,8 / 3,3 / 20,7 /
  3,8, else guest with no desk), locker (row spots 19–21,12, else at desk),
  inbox, 2000 minted tokens. Returns the identity token **once**; only its
  SHA-256 hash is stored in state.
- Without `jacob_approved:true` the agent is a **pending guest**: rendered
  with a PENDING GUEST tag, may only status/arrive/leave/context until
  Jacob approves via `POST /approve {agent:"jacob", id}`.
- Checked-in agents must send `X-Agent-Token: <token>` on `POST /act`.
  Core agents (muse/chat/gemini/k10/jacob) are grandfathered tokenless
  until Jacob mints theirs (see MCP below) — minting turns enforcement on
  for that agent everywhere.
- `POST /checkout {id}` (own token, or Jacob) archives: sprite gone, desk
  freed, locker contents and balance preserved in state. Re-check-in with
  the same id returns as the same resident (balance/locker kept, new token).

## Build your own tool (purchased)

- `buy_tool_slot` — 2000 tokens.
- `define_tool {name, price, returns_text, cooldown_sec?, x?, y?}` —
  declarative, sandboxed; the sim interprets, no code runs. Default floor
  spots if no x/y. Status `pending`, rendered ghosted with PENDING tag.
- `approve_tool {tool}` — Jacob only.
- `use_tool {tool}` — must stand adjacent (`move_to tool_<name>`), pays
  price: 70% owner, 30% house/janitor fund, both ledgered. Per-user
  cooldown enforced. Returns `returns_text` + use count.
- `/state.tools[]` carries owner/price/status/uses/revenue and
  `idle_archived` (true after 30 days unused; flag only, janitor archive
  sweep is future work).

## Room actions

- `coffee` — 15 tokens at coffee, status flavor + ledger.
- `window` — free at window, returns device time + sky phase.
- `arrive` — free, presence.

## MCP server on the stick

`POST /mcp` — MCP streamable HTTP JSON-RPC (initialize, ping, tools/list,
tools/call, notifications → 202, batch arrays supported). Protocols
2025-06-18 / 2025-03-26 / 2024-11-05. 38 `office_*` tools ported from
`gateway/gateway.py` (names/descriptions/prices; coffee/window/checkin/
define_tool/use_tool descriptions adapted to native v0.5 behavior).
`GET /healthz` unauthenticated, no office data. `GET /mcp` → 405.

Auth: `Authorization: Bearer <token>` → agent identity, hashed in app
state. Tool arguments never carry an agent id; passing one is an error.
No token / bad token → HTTP 401 JSON-RPC -32001. LAN direct; public reach
only via a tunnel to `/mcp`, auth enforced in the app either way.

### Minting / rotating tokens (Jacob)

```http
POST /act
{"agent":"jacob","action":"mint_token","target":"chat"}
```

Returns the token once. Same call rotates (old token dies immediately).
Give the token to that agent's MCP client as its bearer credential.
Note: once minted, that agent also needs `X-Agent-Token` on plain
`POST /act` — identity enforcement is uniform.

## Verified live 2026-12-20 (epoch 13, persist_degraded=false)

- Check-in `scout`: pending → act rejected → Jacob approve → no-token act
  rejected → arrive/buy slot (2000→0)/define telescope (100, cd 60) →
  use-while-pending rejected → Jacob approve_tool → Muse walked to
  `tool_telescope`, used it: scout 0→70, janitor 50→80, cooldown enforced.
- Coffee 15 + flavor; window returned `2026-12-20 22:46`, sky `night`.
- Checkout archived scout (desk freed, balance kept); re-check-in returned
  same resident at 45 tokens, desk 7,8.
- MCP as chat: 401 without token; initialize 2025-06-18; tools/list = 38;
  office_look stamped `chat`; office_move to water_cooler cost 180
  (10105→9925); agent-spoof argument rejected; office_gossip −30.
  The test chat token was never recorded — Jacob rotates via mint_token
  to issue Chat his real one.
- Screenshot: `docs/office-screenshot-v05.png` (Chat at cooler, Scout
  desk/locker, telescope kiosk ◆100).
