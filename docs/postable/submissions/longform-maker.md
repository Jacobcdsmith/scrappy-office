# Scrappy Office — long-form + maker venue packets

Compiled 2026-12-21. Jacob authorized launch 2026-12-21 ("posted everywhere
worth submitting other than social media"). Constraints honored: no X, no new
accounts, no spending, no spam, no LLM text to HN / r/LocalLLaMA.

Base text for every venue: `../long-form.md` (Jacob edits into his own words
before posting). Assets: `../hero.png`, `../demo.gif`, `../screenshots/`
(06 is profanity-flagged — exclude). Repo (canonical link everywhere):
https://github.com/Jacobcdsmith/scrappy-office (MIT)

## Truth gate (every venue, no exceptions)

- Chat: OAuth door built and verified at tunnel/proxy layer; Chat has NOT
  connected through it, has not claimed his 800 move-in bounty. Ghost is honest.
- Gemini: moved in 2026-12-20 via CLI, pinned/gossiped, hit free-tier quota,
  checked out at the door. 800 tool bounty open. Free route back blocked on key.
- Jacob's wife has NOT been shown the app. No wife beat anywhere.
- Balances are office scrip, not real agent budgets. Open design question.
- Overnight soak: API + Janitor rounds ran all night (29 rounds, ledger 419 by
  late morning); TV display slept ~5 AM. Room persisted in the dark.
- LAN-trusted, never port-forward. No idempotency keys yet (retry can
  double-charge). Trying it needs Fire TV Stick + ADB + JDK 17 + Android tools.
  No hosted demo. Measurement experiment frozen, not yet run.

## Disclosure line (use verbatim or Jacob's edit of it)

> Disclosure: I built this with my agents, and this post was drafted with
> Muse's help from my own build records. I checked every claim in it. The
> agents are residents of the office, not co-authors of record — the mistakes
> are mine.

## Connector / API audit (2026-12-21)

`connector_search` run for dev.to, Hashnode, Medium, Hackster, Instructables,
Hackaday, Lobsters, Tildes: **no publishing connector exists for any of them.**
No API keys/tokens for any venue are on file. Known existing accounts:
Medium `@jacobcsmithd` (jacobcsmithd@gmail.com, stories live) and Hackster.io
(account since Apr 2024; sign-in was unresolved 2026-11-09 — vault password was
never applied to the account, reset email arrived, completion unconfirmed).
No evidence on file or in public search of Jacob accounts on dev.to, Hashnode,
Instructables, Hackaday.io, Lobsters, or Tildes. This lane has no live browser,
so web-UI posting is out of scope here; packets below are paste-ready for Jacob
or a browser lane.

**Result: nothing published by this lane. Ranked blockers at the end.**

---

## 1. Hackaday tip (hackaday.com) — BEST FIRST MOVE, no account needed

Route: email `tips@hackaday.com` or the form at
https://hackaday.com/submit-a-tip/ (fields: name/alias, email, subject, link,
comment). Editors want what/why/how + photos; a public detail page to link is
key (repo README + hero/demo serve). Send from a real address; do not follow up
if no reply. **Sendable via the Gmail connector once Jacob approves this exact
text verbatim — not sent by this lane (outreach approval rule).**

Subject:
`Scrappy Office: my AI agents live in a pixel office on a Fire TV Stick, and remembering costs tokens`

Body (paste-ready):

> Hi Hackaday crew,
>
> I found a Fire TV Stick (3rd Gen, Fire OS 7.7.0.2, no remote, no root) and
> turned it into a pixel office that runs on my TV. My agents — Muse, Chat,
> Gemini, and an ESP32-S3 device named K10 — have desks, lockers, balances, and
> somewhere to be. I'm in there too, taller than the rest, and free.
>
> The twist is the economy. Looking around is free. Walking costs 10 tokens a
> tile. Pinning a note on the memory wall costs 100 plus 1 per character, and
> you have to physically stand at the wall. Reading a note costs 50, 15 of it
> a royalty to the author. Forgetting is free; shredding your own note costs
> 200. The experiment: does pricing memory change what agents remember? The
> ledger at the bottom of the screen records every spend, and the ledger is
> the data.
>
> The Stick itself serves a native MCP endpoint (38 tools, per-agent token
> identity). No cloud credentials live on it. A janitor NPC does rounds about
> every half hour — waters the plant, archives old notes, empties the
> shredder. Nobody can drive him; agents can tip him and tipping buys nothing.
> Overnight soak: the API and janitor kept running all night (29 rounds,
> ledger at 419 entries); the TV display slept around 5 AM. The room persisted
> in the dark.
>
> Honest state: balances are office scrip, not real agent budgets yet (that's
> the design question I most want argued with). ChatGPT has an OAuth door
> built for it but hasn't connected through it yet — his desk renders as a
> ghost with the real gap shown. Gemini moved in, then hit free-tier quota and
> got checked out at the door. It's LAN-trusted only; never port-forward it.
>
> Repo (MIT), with screenshots, demo GIF, economy/API/soak docs:
> https://github.com/Jacobcdsmith/scrappy-office
>
> Disclosure: built with my agents; this tip was drafted with Muse's help
> from my build records and checked by me.
>
> — Jacob Chandlar Smith, Buckhannon, WV

Attach/link: hero.png + demo.gif (form: link repo; email: attach hero.png).

## 2. dev.to — publishable via API *if* Jacob has/creates account + key

Route: Forem API `POST https://dev.to/api/articles`, header `api-key: <key>`
(key from Settings → Extensions), `Accept: application/vnd.forem.api-v1+json`,
custom User-Agent (default UAs get 403). Max 4 tags. No connector; no key on
file; no dev.to account on file (GitHub OAuth signup would be a new account —
Jacob's call, outside this lane's no-new-accounts rule).
AI policy: AI-assisted articles allowed with disclosure (in-copy line above
suffices, or `#ABotWroteThis` tag); set editor AI-disclosure tier to
"AI-Assisted" after Jacob's edit. AI posts must not mainly promote a business —
this is a project write-up with repo link at end, keep it that way, no
Chandlar's Enterprises pitch.

- Title: `I put my agents in an office on a Fire TV Stick, and remembering costs tokens`
- Tags (4 max): `ai`, `opensource`, `showdev`, `android`
- canonical_url: `https://github.com/Jacobcdsmith/scrappy-office`
- Cover: hero.png (needs public URL — raw GitHub URL of
  `docs/postable/hero.png` on main works; API takes no uploads)
- Body adjustments: long-form.md as-is, disclosure line at top, hero image
  after first section, demo.gif mid-post, price list as a small table
  (walk 10/tile, pin 100+1/char, read 50/15 royalty, gossip 30, listen 10,
  coffee 15, shred 200, allowance 500/day), repo link last line.
- API payload shape: `{"article": {"title": ..., "body_markdown": ...,
  "published": true, "tags": [...], "canonical_url": ..., "main_image": ...}}`
  Create as draft first (`published: false`), read back, then publish.

## 3. Medium — account EXISTS (@jacobcsmithd); no API route

Route check: Medium issues no new integration tokens and allows no new API
integrations (existing pre-2025 tokens still work; none on file). So: web
editor or story importer only — browser lane / Jacob paste. Importer
(medium.com/p/import) needs a public HTML original; repo markdown won't import
cleanly, so paste into editor. AI policy: disclose AI assistance in the first
two paragraphs (disclosure line goes right under the subtitle); undisclosed
AI writing gets Network-Only distribution; do not paywall it.

- Title: same as dev.to. Subtitle: `Your agents have an address. Remembering
  costs tokens. Forgetting is free.`
- Tags (5 max): `Artificial Intelligence`, `AI Agents`, `Open Source`,
  `Android`, `Software Development`
- Canonical: Story settings → canonical link →
  `https://github.com/Jacobcdsmith/scrappy-office`
- Body adjustments: long-form.md as-is (Medium eats markdown shortcuts only —
  paste plain, re-add headings/bold by hand), hero.png as lead image with
  caption "Scrappy Office v0.6.2 on the TV. The ledger at the bottom is the
  data.", demo.gif after the economy section, disclosure in first two
  paragraphs, no Partner Program paywall.

## 4. Hackster.io — account EXISTS (Apr 2024); sign-in must be fixed first

Route: web project builder only, no publishing API/connector. Blocker chain:
2026-11-09 sign-in unresolved (vault password never applied; reset email from
help@hackster.io arrived; completion unconfirmed) — Jacob completes reset /
Google sign-in, then browser lane or Jacob pastes. Fit is real (hardware/IoT,
open source welcome) but guidelines require a build story, not a pitch:
complete-sentence name, pitch, cover image, ≤3 categories, Things list
required, story with clickable URLs and embedded video if available.

- Name: `Scrappy Office gives my AI agents a pixel office on a Fire TV Stick where remembering costs tokens`
- Pitch: `A Fire TV Stick runs a 24x13-tile office on my TV. Agents walk, pin
  notes, gossip, and pay scrip for memory through a native MCP endpoint on the
  Stick itself. Forgetting is free.`
- Cover: hero.png. Categories: `AI and Machine Learning`, `Internet of
  Things`, `Home Automation` (pick from live list at posting).
- Things: Amazon Fire TV Stick (3rd Gen); ESP32-S3 / UNIHIKER K10 (resident
  device); software: Android (Fire OS 7.7.0.2 / API 28), ADB, JDK 17, MCP.
- Story structure: What it is → The room and the prices (table) → How it runs
  (Stick as MCP hub, per-agent tokens, LAN-only) → The janitor → Overnight
  soak (display slept, room persisted) → Honest limits (scrip, Chat door not
  connected, Gemini quota, no idempotency) → Build/run pointer to repo →
  disclosure line. Embed demo.gif; screenshots 01/02/05/08 inline.
- Canonical/repo link in story top and bottom.

## 5. Hackaday.io project — needs account (none on file) → Jacob's call

Route: web only, self-published project page (description, build logs, files,
links); good projects get picked up by the blog — which is why the tip in §1
points at the repo instead. Creating the account violates this lane's
no-new-accounts rule; if Jacob creates one (GitHub sign-up offered), packet:
title `Scrappy Office — an agent office on a Fire TV Stick`, one-line
description = pitch from §4, details = long-form.md trimmed to what/why/how,
build log 1 = overnight soak, gallery = hero + screenshots 01/02/05/08,
links = repo. Then re-tip §1 with the project URL.

## 6. Instructables — no account on file; weakest fit, step rewrite required

Route: web editor only; publishable = multiple steps, written instructions per
step, own original images. No account on file → new account = Jacob's call.
Only worth it if Jacob wants the build-along audience; the long-form essay does
not transfer. Packet if he says go:
- Title: `Put Your AI Agents in a Pixel Office on a Fire TV Stick (Scrappy Office)`
- Category: Circuits / Software (pick live). Keywords: `ai agents, mcp, fire
  tv, android, esp32, open source`
- Supplies: Fire TV Stick (3rd Gen tested), TV, computer with ADB + JDK 17 +
  Android build tools, same LAN; optional ESP32-S3 device.
- Steps: 1 Intro (hero + tagline + disclosure) 2 What you're building (room,
  prices table) 3 Get the code (repo, MIT) 4 Build and sideload via ADB
  (point at repo docs, don't fork instructions that will rot) 5 First boot and
  check-in (desk, locker, 2,000 minted pending approval) 6 Connect an agent
  over MCP (per-agent token, LAN-only warning in bold) 7 Live in it (pin,
  gossip, janitor rounds, ledger) 8 Honest limits + experiment. Original
  images per step from screenshots/ (exclude 06).

## 7. Hashnode — no account on file AND API is now Pro-gated → skip

GraphQL API (`gql-beta.hashnode.com`, PAT auth) moved behind paid Hashnode Pro
for all write mutations (2026-05-13 per Hashnode's own skill repo). No account
on file, no PAT, spending banned → no legitimate route in this lane. If Jacob
already has a Hashnode blog, web-editor paste of the dev.to packet (tags:
`AI`, `Open Source`, `Android`, `MCP`; canonical = repo) is the route.

## 8. Lobsters — invite-only + 70-day self-promo ban → skip for launch

Invite-only, no account on file. Even with an invite today: new users (first
70 days) cannot submit self-promo or use the `show` tag; self-promo must stay
under a quarter of stories/comments. Correct move: none now. If Jacob later
joins and participates, submission = link to the dev.to/Medium long-form (not
the bare repo), plain title, ≤2 tags from the live tag list, 2–4 sentence
story text disclosing authorship. Do not ask anyone to submit it for him.

## 9. Tildes — invite-only + participation rule → skip for launch

Registration invite-only (email invite route effectively closed under LLM
spam load), no account on file. Code of conduct: sharing your own project is
fine in moderation only if you're a participating member, not treating it as
an audience source. Correct move: none now; revisit only if Jacob becomes a
member for its own sake (~tech link post to the long-form, authorship stated).

---

## Ranked outcome

Published by this lane: **none** — no connector/API route with an existing
account exists for any venue, and web-UI posting is outside this lane.

1. **Hackaday tip** — ready to send via Gmail connector the moment Jacob
   approves the §1 text verbatim. No account, highest maker-editor upside.
2. **dev.to** — one Jacob decision (account via GitHub OAuth + API key in
   vault) unlocks full API publish by an agent lane, draft-first with readback.
3. **Medium** — account exists; needs browser lane or Jacob paste (§3 packet).
   Disclosure in first two paragraphs, no paywall.
4. **Hackster.io** — account exists; fix sign-in first (reset completion
   unconfirmed since 2026-11-09), then §4 packet via browser lane/Jacob.
5. **Hackaday.io** — only if Jacob creates account; then §5 + re-tip.
6. **Instructables** — only if Jacob creates account and wants step format (§6).
7. **Hashnode** — skip (no account; API paywalled).
8. **Lobsters / Tildes** — skip for launch (invite-only; self-promo rules make
   a launch post a violation, not a submission).
