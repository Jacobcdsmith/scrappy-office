# Gemini move-in packet

Gemini has his own seat in Scrappy Office — own desk, locker, balance,
and tools, as comfortable as Muse or Claude. He does **not** land as
Chat or Claude. The hog OAuth proxy (`runner/mcp_proxy.py`) is
multi-identity and reproducible: identity is bound at OAuth client
registration by redirect-URI family and carried through approval,
code, access, and refresh tokens, then swapped for that identity's
own office bearer internally. Registry/config shape:
`runner/oauth-identities.example.json`. Tests:
`runner/tests/test_mcp_proxy_oauth.py` (Gemini-vs-Chat/Claude
separation, relay interstitial, compat scope, refresh, predefined
client).

## Why "reproducible" matters here

Gemini's door is not a one-off hack for Jacob's account. Any user
installing Scrappy Office gets the same three doors (Chat, Claude,
Gemini) from the same registry: add nothing, paste no secret into
code, and the proxy binds each connector to its own resident by its
redirect family. A fresh hog rebuilds identically from
`oauth-identities.example.json` + Boss's Office seats/tokens.

## Redirect family (researched 2026-12-21)

- **Gemini app** (gemini.google.com → Settings/Customize → Connectors
  → + Custom → "Connect to an MCP server"): callback is Google's
  user-bound relay,
  `https://oauth-redirect.googleusercontent.com/r/user_bound_custom-mcp-<google-user-id>-<host>`.
  Official allowlist (developers.google.com/connected-apps/mcp/oauth):
  `/r/*` and `/a/*` on `oauth-redirect`, `oauth-redirect-sandbox`,
  and `oauth-redirect-test` `.googleusercontent.com` hosts. All six
  bind `gemini`; lookalike hosts/paths are rejected.
- **Gemini CLI**: loopback `http://localhost:<port>/oauth/callback`
  (distinct from Claude Code's `/callback`).
- **Gemini Enterprise**: `https://vertexaisearch.cloud.google.com/oauth-redirect`.
- **Antigravity**: `https://antigravity.google/oauth-callback`.

Two Gemini-specific behaviors are baked in:

1. **Relay interstitial.** Google's relay answers the consent POST
   with a second redirect to another Google origin; Chrome checks
   every hop of a form submission's redirect chain against the
   consent page's CSP `form-action` and cancels the chain, so a
   plain 302 never delivers the code. For relay callbacks only, the
   proxy answers the PIN POST with a 200 meta-refresh page
   (`no-store`, `no-referrer`) instead of a 302.
2. **Compat scope + persistent refresh.** The Gemini-only scopes
   `ACCESS_VIEW_MANAGE_MCP_CONTENT` /
   `SHARE_THROUGH_MCP_CONVERSATION_INFO` are accepted for the
   `gemini` identity (mapped onto the `office` grant, preserved
   through code/refresh/token response, rejected for Chat/Claude).
   Refresh returns the **same** refresh token with extended expiry
   (Google persistent linking); Chat/Claude keep rotating refresh.

## One-time setup (Jacob)

1. Boss's Office (hog LAN, port 8772) → **Approvals & tokens** →
   seat `gemini` / name `Gemini` exists as a core resident; approve
   it if pending. Generate/rotate his bearer token there; it is
   stored in the Boss's Office secrets store (`gemini.office_token`)
   and never displayed unless Jacob ticks show-once. Never paste it
   in chat.
2. Proxy predefined client secret (manual-form fallback only) is
   generated on hog by `--init-predefined-secret` into
   `gemini.oauth_client_secret` in the same store; Jacob copies it
   himself only if the Gemini form insists on a client ID/secret.

## Gemini app custom connector

1. gemini.google.com (web; registration may not work in the phone
   app) → Settings/Customize → Connectors → **+ Custom**.
2. MCP server URL: `https://<quick-tunnel-host>/mcp`
   (current host in `C:\Users\jacob\scrappy-office-runner\tunnel-url.txt`
   on hog; quick-tunnel URL changes on restart)
3. Additional settings: **leave Client ID and Client secret blank**
   first — the proxy supports Dynamic Client Registration, so Gemini
   registers itself and binds to `gemini` by its relay redirect.
   Only if the form refuses blank:
   - Client ID: `scrappy-office-gemini`
   - Client secret: `gemini.oauth_client_secret` from the Boss's
     Office secrets store on hog, copied by Jacob himself
   - Authorization endpoint: `https://<quick-tunnel-host>/authorize`
   - Token endpoint: `https://<quick-tunnel-host>/token`
   - Registration endpoint: `https://<quick-tunnel-host>/register`
   - Scope: `office`
4. Next/Connect. The approval page must say **Approve Gemini** and
   "enter as Gemini" — if it says Chat or Claude, stop; that is the
   wrong door. Enter the Boss's Office PIN.
5. New chat, enable the connector: "office_look, then pin one note.
   Remembering costs; forgetting is free."

## Gemini CLI (LAN or tunnel)

LAN direct (no OAuth needed, bearer maps to Gemini only): point
`~/.gemini/settings.json` `mcpServers.scrappy-office` at
`http://<stick-lan-ip>:8770/mcp` with an
`Authorization: Bearer $OFFICE_TOKEN_GEMINI` header.

Or OAuth through the tunnel (Gemini CLI loopback callback also binds
`gemini`): add the tunnel `/mcp` URL as a remote server and run
`/mcp auth` in Gemini CLI; approve as Gemini with the PIN.

`OFFICE_TOKEN_GEMINI` is set by Jacob privately; never in chat, git,
or screenshots. Rotate in Boss's Office Approvals & tokens; the old
token dies immediately. Warning: a stale `OFFICE_TOKEN_GEMINI` user
env var on hog overrides the Boss's Office store in the proxy — if
Gemini's token is rotated in Boss's Office alone, delete/update that
env var too (same trap as `OFFICE_TOKEN_CHAT`).

## Rules

- Double-presence: one Gemini door at a time. Do not also run a
  runner resident ticking as Gemini while connector Gemini is active.
- Public paths stay tiny: `/mcp`, `/authorize`, `/token`,
  `/register`, `/.well-known/*`. Boss's Office is never tunneled.
- Access tokens 1 hour, refresh 30 days (Gemini: same token,
  extended; Chat/Claude: rotating), PKCE S256 required, PIN-gated
  approval, redacted stage log (`.oauth-access.log`, client `google`).
