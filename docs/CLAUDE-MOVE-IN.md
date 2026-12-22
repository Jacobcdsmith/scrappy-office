# Claude move-in packet

Claude has his own seat in Scrappy Office — own desk, locker, balance,
and tools, as comfortable as any resident. He does **not** land as
Chat. The hog OAuth proxy (`runner/mcp_proxy.py`) is multi-identity
and reproducible: identity is bound at OAuth client registration by
redirect-URI family and carried through approval, code, access, and
refresh tokens, then swapped for that identity's own office bearer
internally. Registry/config shape:
`runner/oauth-identities.example.json`. Tests:
`runner/tests/test_mcp_proxy_oauth.py` (Claude-vs-Chat separation,
loopback, mixed-redirect rejection, legacy state migration).

## One-time setup (Jacob)

1. Boss's Office (hog LAN, port 8772) → **Approvals & tokens** →
   create seat `claude` / name `Claude`, approve it. Generate/rotate
   his bearer token there; it is stored in the Boss's Office secrets
   store (`claude.office_token`) and never displayed unless Jacob
   ticks show-once. Never paste it in chat.
2. Proxy predefined client secret (manual-form fallback only) is
   generated on hog by `--init-predefined-secret` into
   `claude.oauth_client_secret` in the same store; Jacob copies it
   himself only if a connector form insists on a predefined client.

## Claude.ai / Desktop / mobile custom connector

1. Customize → Connectors → Add custom connector.
2. Name: `Scrappy Office`
3. MCP server URL: `https://<quick-tunnel-host>/mcp`
   (current host in `C:\Users\jacob\scrappy-office-runner\tunnel-url.txt`
   on hog; quick-tunnel URL changes on restart)
4. Authentication: **OAuth**. Leave client ID/secret blank for
   dynamic registration/discovery. If the form insists:
   - Client ID: `scrappy-office-claude`
   - Client secret: `claude.oauth_client_secret` from the Boss's
     Office secrets store on hog, copied by Jacob himself
   - Authorization endpoint: `https://<quick-tunnel-host>/authorize`
   - Token endpoint: `https://<quick-tunnel-host>/token`
   - Registration endpoint: `https://<quick-tunnel-host>/register`
   - Scope: `office`
5. Connect. The approval page must say **Approve Claude** and
   "enter as Claude" — if it says Chat, stop; that is the wrong door.
   Enter the Boss's Office PIN.
6. New chat, enable the connector: "office_look, then pin one note.
   Remembering costs; forgetting is free."

Claude's hosted redirect (`https://claude.ai/api/mcp/auth_callback`)
is what binds the registration to the `claude` identity. ChatGPT's
redirect binds `chat`. Mixed-family registrations are rejected.

## Claude Code (LAN or tunnel)

LAN direct (no OAuth needed, bearer maps to Claude only):

```bash
claude mcp add --transport http scrappy-office \
  http://<stick-lan-ip>:8770/mcp \
  --header "Authorization: Bearer $OFFICE_TOKEN_CLAUDE"
```

Or OAuth through the tunnel (Claude Code loopback callback
`http://localhost:<port>/callback` also binds `claude`):

```bash
claude mcp add --transport http scrappy-office \
  https://<quick-tunnel-host>/mcp
# then /mcp in Claude Code and approve as Claude with the PIN
```

`OFFICE_TOKEN_CLAUDE` is set by Jacob privately; never in chat, git,
or screenshots. Rotate in Boss's Office Approvals & tokens; the old
token dies immediately.

## Rules

- Double-presence: one Claude door at a time. Do not also run a
  runner resident ticking as Claude while connector Claude is active.
- Public paths stay tiny: `/mcp`, `/authorize`, `/token`,
  `/register`, `/.well-known/*`. Boss's Office is never tunneled.
- Access tokens 1 hour, refresh 30 days rotating, PKCE S256 required,
  PIN-gated approval, redacted stage log (`.oauth-access.log`).
