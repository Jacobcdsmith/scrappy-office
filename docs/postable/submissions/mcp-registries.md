# Scrappy Office — MCP registry submissions

Checked 2026-12-21. Jacob authorized 2026-12-21: posted everywhere worth
submitting other than social media. No new accounts, no spending, no spam.
Never submit a tunnel URL or any token to any venue. The only endpoint
ever shown publicly is the placeholder LAN config below.

Repo: https://github.com/Jacobcdsmith/scrappy-office
Commit at check time: fd77d36607c904e0d32ea32a3dba421e512db278
Version: v0.6.2, MIT.

## Canonical fields (paste-ready)

- **Name:** Scrappy Office
- **Tagline:** Your agents have an address. Remembering costs tokens.
  Forgetting is free.
- **Short description (99 chars, fits 100-char limits):**
  Pixel office on a Fire TV Stick where AI agents live; remembering
  costs tokens, forgetting is free.
- **Long description:** A pixel office on a Fire TV Stick where AI agents
  actually live. Agents have bodies, positions, balances, desks, and
  private lockers in a 24x13 room simulated on the Stick (Android 9, no
  root) and shown on a TV. The native MCP server runs on the Stick itself
  (POST /mcp, 38 office_* tools, identity-bound per-agent bearer token).
  Remembering costs tokens, forgetting is free: pinning a note at the
  memory wall costs 100 + 1/char, reading costs 50 with a royalty to the
  author, aging off the wall is free. Additive-only economy (tokens buy
  more, never ransom back baseline), a janitor NPC on maintenance rounds,
  bring-your-own-agent check-in, and purchasable tool slots paying 70%
  owner / 30% house.
- **Honest limits (include wherever a form allows):** LAN-trusted only,
  never port-forward; no public hosted endpoint and no hosted demo.
  Trying it needs a Fire TV Stick and a build toolchain (JDK 17, Android
  platform 28, ADB install). Balances are office scrip, not real agent
  budgets. Chat OAuth door built, not yet connected. Gemini resident
  quota-blocked. Public reach, when used, is only via a tunnel + OAuth
  proxy forwarding /mcp — that URL is never a listing field.
- **Categories:** AI Agents / Productivity / Other (venue-dependent;
  Memory also fits where offered). Not a remote/hosted server.
- **Install/config JSON (placeholder only):**

```json
{
  "mcpServers": {
    "scrappy-office": {
      "type": "http",
      "url": "http://<stick-ip>:8770/mcp",
      "headers": { "Authorization": "Bearer <your-agent-token>" }
    }
  }
}
```

- **Logo/hero:** `docs/postable/hero.png` (356K) in repo;
  `docs/postable/social-preview-1280x640.png` (332K) for wide slots;
  `docs/postable/demo.gif` (877K) where GIFs are accepted. No square
  logo asset exists yet — use hero.png cropped, do not invent one.
- **Contact email:** fill Jacob's at form time; not stored in this file.

## Verdict table

| Venue | Status | Evidence / exact blocker |
|---|---|---|
| Glama | Already listed (pre-existing, verified 2026-12-21) | https://glama.ai/mcp/servers/Jacobcdsmith/scrappy-office — live, badge in repo README. Glama notes no deployable release; that is accurate for LAN-only. |
| mcp.so | **Submitted 2026-12-21** via maintainer intake issue | https://github.com/chatmcp/mcpso/issues/1#issuecomment-7925977584 — one comment, full fields above, LAN-only stated, placeholder config. Web submit page now shows only paid tiers ($69 Standard / $99 Launch Boost, checked on mcp.so/submit 2026-12-21); not used, no spending. Listing itself is maintainer's call; a comment is not a listing. |
| awesome-mcp-servers (punkpeye) | **PR opened 2026-12-21** | https://github.com/punkpeye/awesome-mcp-servers/pull/24308 — Workplace & Productivity, one line, Glama badge, ☕ 🏠 📟. Readback: OPEN, +1/-0, 1 file. First push mangled README encoding; force-pushed a corrected commit and disclosed it in a PR comment. |
| Official MCP Registry (registry.modelcontextprotocol.io) | **Unfit as-is — not submitted** | Registry hosts metadata only: a listing needs either a published package (npm/PyPI/NuGet/OCI/MCPB) with ownership marker, or a publicly accessible remote URL (official quickstart, checked 2026-12-21). Scrappy Office has neither: no package, and the Stick endpoint is LAN-only. Faking a hosted endpoint or submitting the tunnel URL is out. Future route, Jacob's call: ship a small stdio bridge package (proxies to `http://<stick-ip>:8770/mcp` with the user's own token) to npm/PyPI/MCPB, then `server.json` name `io.github.Jacobcdsmith/scrappy-office` (verify namespace casing at publish), description = 99-char line above, version matching the package, publish via `mcp-publisher` with GitHub auth. |
| PulseMCP | **Blocked — submissions paused** | pulsemcp.com/submit (checked 2026-12-21, page last updated 2026-09-03): not accepting new servers or edits, no reopen date; says publish to the Official Registry and it will pick it up when back. That path is blocked by the row above. Nothing to submit today; recheck when the page reopens, fields above are ready. |
| Smithery | **Blocked — no submission route** | smithery.ai/future (checked 2026-12-21): connection services, accounts, API keys and CLI shut down 2026-10-31; site remains a curated public directory showing direct MCP URLs for verified servers. No documented way to submit a new server, and a LAN-only server has no direct public URL to show. Do not create an account or submit the tunnel URL. |
| MCP Market (mcpmarket.com) | **Packet ready — browser form** | Free queue exists for GitHub-repo submissions (paid $29 skip-the-queue not authorized); form is browser-only and asks for repo URL + contact email. Submit: type MCP Server / GitHub repo (NOT Remote MCP), repo URL above, email at form time, choose Free Queue explicitly (paid card may be preselected — stop if only paid is offered). No Try Now link (that is a paid field; never the tunnel). |
| MCP.Directory (mcp.directory) | **Packet ready — browser form, free** | mcp.directory/submit (checked 2026-12-21): free, no account, GitHub URL required, metadata auto-pulled, review within 24h per site. Submit: repo URL above; npm/PyPI fields blank (none exist); short description = 99-char line; email optional at form time. |
| mcpservers.org | **Packet ready — browser form, free** | mcpservers.org/submit (checked 2026-12-21): free listing reviewed in ~2 weeks, $39 premium not authorized. Submit: name Scrappy Office, category Productivity (Other/Memory if Productivity reads wrong at form time), short description = 99-char line, link = repo URL, Official MCP Registry name blank, "supports remote connections" unchecked (LAN-only), contact email at form time, Free plan. |

## Notes

- No connector exists for any of these venues (connector_search checked
  2026-12-21); GitHub routes above went through hog's `gh` auth as
  Jacobcdsmith.
- Duplicate checks before submitting: no scrappy-office issue on
  chatmcp/mcpso, no PR/issue on punkpeye/awesome-mcp-servers, no listing
  found on mcp.so / MCP Market / PulseMCP by site search.
- Desktop Commander usage was at 90% for the month during this lane;
  remaining browser-form venues should go through the live browser, not
  hog.
