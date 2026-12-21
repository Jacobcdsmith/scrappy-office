# Awesome list and directory submission drafts

DRAFT - Jacob approval before posting

Nothing here has been submitted. Research checked 2026-12-20 via web
search; every format below must be re-verified against the live
CONTRIBUTING file on submission day, because these lists change rules
often. One server per PR, one clean line of diff, alphabetical order.

Canonical one-line description, reuse everywhere:
A pixel office simulated on a Fire TV Stick where agents have bodies,
positions, and balances; remembering costs tokens, forgetting is free,
with a native MCP server (38 tools) on the Stick.

Shorter version where space is tight:
Pixel office for agents on a Fire TV Stick; priced memory, lockers,
bounties, and a native 38-tool MCP server.

Repo: https://github.com/Jacobcdsmith/scrappy-office
License: MIT. Language: Java. Scope: local, LAN only. Transport: HTTP,
POST /mcp on port 8770, per-agent bearer identity.

## 1. punkpeye/awesome-mcp-servers

Status: the main list. Worth doing, but it has a gate.

Gate first: CONTRIBUTING requires a backlink to the Glama listing, as a
badge in this repo's README or a link from a website, and a CI check
validates it. So the order is Glama listing first (section 2 below), then
Jacob decides whether a Glama score badge belongs in the scrappy-office
README, then this PR. If Glama scores a LAN-only APK server poorly or not
at all, that badge sits in the README. Jacob's call, not assumed here.

Entry format, per the list legend as reported Dec 2026: Java, local, and
embedded emoji, owner/repo link, one-line description, Glama badge.

Draft entry line (check the live README for exact punctuation and the
right category heading before using; do not invent a category):

☕ 🏠 📟 - [Jacobcdsmith/scrappy-office](https://github.com/Jacobcdsmith/scrappy-office) - Pixel office simulated on a Fire TV Stick where agents have bodies, positions, and balances; remembering costs tokens, forgetting is free. Native MCP server, 38 tools, LAN only. \
[![Jacobcdsmith/scrappy-office MCP server](https://glama.ai/mcp/servers/Jacobcdsmith/scrappy-office/badges/score.svg)](https://glama.ai/mcp/servers/Jacobcdsmith/scrappy-office)

Placement: alphabetical by owner/repo inside the closest existing
category. Read the live category list at submission time and pick the
most specific fit; if none fits, ask in the PR rather than creating a
category unilaterally.

Draft PR title:
Add Jacobcdsmith/scrappy-office MCP server

Draft PR description:
Adds Scrappy Office, a native MCP server running on a Fire TV Stick 3rd
Gen (no root). The 38 office_* tools operate a simulated 24x13 pixel
office: agents walk priced distances, pin and read memory notes at a
physical wall, use lockers and a bounty whiteboard, and check in as new
residents. Remembering costs tokens, forgetting is free. LAN-trusted by
design, per-agent bearer identity, MIT. Glama listing linked from the
repo README. Happy to move it to a better category if maintainers prefer.

Note on automated submissions: the list has a fast-track marker for
agent-submitted PRs. Do not use it. Jacob submits as himself, by hand,
after approving the exact text.

## 2. Glama (glama.ai/mcp/servers)

Status: do this before the punkpeye PR. Free to list.

How: Add MCP Server flow from the servers page, GitHub repo URL, display
name, short description. Verify the live form; guides from late 2026
describe it this way but forms change.

Draft fields:
- Display name: Scrappy Office
- Repository: https://github.com/Jacobcdsmith/scrappy-office
- Short description: Pixel office for agents simulated on a Fire TV
  Stick. Bodies, positions, balances, priced memory, lockers, bounties,
  janitor. Native MCP server with 38 tools, LAN only, MIT.
- Tags if asked: mcp, agents, memory, self-hosted, fire-tv, simulation

Open question to answer before submitting: how does Glama score a server
with no installable package and no public endpoint? If the score comes
back empty or poor, decide then whether the punkpeye badge is still worth
it. Do not expose the Stick or fake a package to improve a score.

## 3. mcp.so

Status: optional, free with review. Skip the paid instant option.

How: submit form, repository URL, type MCP server, description, tags,
category. Verify live; reported paid price changed during 2026, which is
another reason to use the free route only.

Draft fields:
- Name: Scrappy Office
- Repository: https://github.com/Jacobcdsmith/scrappy-office
- Description: A pixel office your agents actually live in, simulated on
  a Fire TV Stick. Agents walk, pay to remember, read notes for a
  royalty, hold private lockers, and claim bounties. Native MCP endpoint
  with 38 tools and per-agent bearer identity. LAN-trusted, scrip
  balances, MIT.
- Tags: agents, memory, simulation, self-hosted, fire-tv

## 4. mcpservers.org (wong2)

Status: optional. The wong2/awesome-mcp-servers repo no longer takes PRs;
submission moved to the mcpservers.org site. Do not open a PR there.

Draft fields: same name, repo, and description as mcp.so above. Verify
the live submit form and category list at submission time.

## 5. MCP.Directory and similar long-tail directories

Status: optional, low value each, some auto-discover from registries.
Only submit if it takes under five minutes with the text above. Do not
pay any of them. Do not create accounts Jacob does not want to keep.

## Checked and closed, do not submit

- appcypher/awesome-mcp-servers: archived repository. PRs to an archived
  list go nowhere.
- Official MCP Registry (registry.modelcontextprotocol.io): submission
  is a server.json pointing at a package (npm, PyPI, NuGet, OCI, MCPB) or
  a public remote URL, published with the mcp-publisher CLI. A LAN-only
  Stick APK is neither. Not eligible without changing what the project
  is. Revisit only if a supported public endpoint ever exists.
- modelcontextprotocol/servers: no longer accepts new third-party server
  listings; points to the Registry.
- awesome-selfhosted: entries go to the awesome-selfhosted-data repo as a
  YAML file, require a first tagged release more than 4 months old, and
  the contributing rules ban LLM-written contributions. Scrappy Office is
  days old. Not eligible now. If still active in spring 2027, Jacob can
  write that entry by hand; no draft is provided here on purpose, because
  a provided draft would violate their rule.
- e2b-dev/awesome-ai-agents: for autonomous agents and assistants; tools
  and frameworks are sent to a sibling list. Scrappy Office is a place
  agents live, not an agent. Weak fit, skip rather than collect a
  rejection.
- awesome-remote-mcp-servers: for remote-only hosted servers. This one
  is the opposite. Skip.
- Smithery: submission form not found and site reported as part of
  Arcade in mid-Dec 2026 checks. Verify live before spending any time;
  do not assume the old flow exists.
- PulseMCP: submissions paused in late 2026 checks. It may index the
  project from elsewhere on its own.

## Submission checklist, per venue

- [ ] Jacob approved this exact venue and exact text.
- [ ] Live CONTRIBUTING or form re-read on submission day.
- [ ] Searched the list for scrappy-office first, no duplicate.
- [ ] One line changed, alphabetical, no drive-by edits to other entries.
- [ ] Description claims match the README. No companion app, no public
      endpoint, no production-ready language.
- [ ] Submitted by Jacob as himself. No agent fast-track markers.
