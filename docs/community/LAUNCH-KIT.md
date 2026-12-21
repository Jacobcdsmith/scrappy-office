# Scrappy Office community launch kit

DRAFT - Jacob approval before posting

Prepared 2026-12-20. Nothing in this folder has been posted, submitted, or
sent anywhere. Every venue below needs Jacob's explicit yes, one at a time,
before anything goes out under his name.

Repo: https://github.com/Jacobcdsmith/scrappy-office (MIT, v0.5.1 per README)

## Read this first: three rules that change the plan

1. Hacker News and r/LocalLLaMA both ban LLM-written post text. HN's Show HN
   tips (updated March 2026, per multiple guides checked 2026-12-20) say to
   write the text by hand and not use an LLM for any of it, not even to edit.
   r/LocalLLaMA bans completely or primarily LLM-generated copy. So the
   drafts in this folder are fact sheets and starting points for Jacob to
   rewrite in his own words, not copy to paste. Pasting them as-is would
   break the rules of the two biggest venues on this list.
2. The try-it bar. Show HN is for something people can play with. Scrappy
   Office needs a Fire TV Stick, ADB, JDK 17, and Android build-tools 34 to
   try. That is a real barrier and the post has to say so plainly, with a
   video doing the work a demo link would normally do.
3. Several directories do not fit a LAN-only APK. The official MCP Registry
   wants a package (npm, PyPI, NuGet, OCI, MCPB) or a public remote URL.
   A Stick on a home LAN is neither. Same problem, in different shapes, at
   Smithery and the Glama score system. Do not fake a package or expose the
   Stick to the internet to fit a directory. The README is explicit: never
   port-forward 8770.

## The one asset that matters most

A short video or GIF, 30 to 60 seconds, shot on the TV: an agent walks to
the memory wall, pins a note, balance drops, ledger ticker moves. Then the
janitor on rounds or a ghost at a desk if it fits. Every venue below wants
this. Screenshots already in the repo (docs/office-screenshot-v051.png,
docs/tv-now.png, docs/office-walking.png, docs/office-ghost.png) are the
fallback, not the lead. No video exists yet as of this draft. That is the
gap to close before any launch post.

## Timing

- It is Christmas week. Do not launch Dec 24 to 26 or Jan 1. The audience
  is offline and the post cannot be re-run.
- Best window: a Tuesday, Wednesday, or Thursday, roughly 13:00 to 18:00
  UTC (8 AM to 1 PM ET), when Jacob can stay in the thread for the next
  six hours answering. Show HN especially punishes post-and-leave.
- Sequence, do not blast: one venue, learn from the questions, fix the
  README where people got confused, then the next venue a few days later.
  Same text everywhere on the same day reads as a campaign and several
  communities treat it that way.
- Overnight soak first. The README says foreground-service survival on
  Fire OS is still being soaked. A launch post that says "it died overnight
  after I posted" is worse than waiting a week. Post after the soak result
  is known either way, and state the result honestly.

## Venues ranked by fit

### 1. Show HN (Hacker News)

- Fit: best single shot. The idea (pricing memory, forgetting free, a room
  that never lies) is exactly the kind of non-trivial personal project HN
  rewards, and the Fire TV Stick constraint is a story, not a gimmick.
- Rules and risks: title starts with "Show HN:", 80 character cap, plain
  title, no hype words, no asking anyone to upvote or comment (that gets
  accounts and sites penalized), post as a person not a brand, be present
  to discuss, hand-written text only (see above). Blog posts and landing
  pages are off topic; link the repo.
- Risk specific to this project: "can I try it" friction and "is this just
  a visualizer" skepticism. The first comment must answer both in the
  first three sentences: the sim is the truth, the TV illustrates it, and
  trying it needs a Stick, here is the video.
- Timing: Tue to Thu, 13:00 to 18:00 UTC, Jacob free for six hours after.
- Asset: repo link, video in the first comment if HN allows the link there,
  best screenshot already at the top of the README.
- Draft: show-hn-draft.md in this folder. Rewrite by hand before posting.

### 2. punkpeye/awesome-mcp-servers (GitHub list)

- Fit: the largest MCP list. A native MCP server with 38 tools running on
  a TV Stick is a genuinely unusual entry and lists reward unusual.
- Rules and risks: entry must be owner/repo format, alphabetical in its
  category, with legend emoji (Java is the coffee cup, local is the house,
  embedded is the pager, per the list legend as reported Dec 2026), and a
  Glama badge or backlink is required by CONTRIBUTING, enforced by a CI
  check. That means Glama listing first, badge in this repo's README, then
  the PR. The badge edit to the main README is Jacob's call, not assumed.
- Category: check the live README for the closest section at submission
  time. Do not invent a category in the draft.
- Timing: any weekday. PRs sit in review; no launch-day pressure.
- Asset: none beyond the entry line. Clean one-line diff only.
- Draft: awesome-list-pr-drafts.md.

### 3. Glama (glama.ai/mcp/servers) and mcp.so, mcpservers.org

- Fit: moderate. These are where people browse MCP servers, and Glama is
  the gate for the punkpeye list above.
- Rules and risks: Glama takes a GitHub repo via its Add MCP Server flow
  with a display name and short description. How it scores a server it
  cannot run (no package, LAN endpoint) is unknown; a low or empty score
  is possible and would then sit in the README badge. Decide if that trade
  is worth it before adding the badge. mcp.so takes a repo URL free with
  review; paid instant placement exists and is not recommended, money is
  on hold and a directory badge is not worth paying for. mcpservers.org is
  wong2's directory; that list no longer takes PRs, submission is via the
  site. Verify each form live at submission time; these changed during
  2026 and will change again.
- Timing: Glama before the punkpeye PR. The others any time after.
- Asset: repo link, one or two sentence description, tags.
- Draft: awesome-list-pr-drafts.md has the directory text blocks.

### 4. r/selfhosted (Reddit), New Project Megathread only

- Fit: real but narrow. It is self-hosted, it runs on hardware people own,
  and the audience likes weird always-on boxes. But it is not a service
  they would run for utility; it is an experiment they would run for fun.
  Expect curiosity, not installs.
- Rules and risks: projects younger than 3 months (from first public
  commit or post) may only go in the current New Project Megathread.
  A standalone post gets removed. Promoted apps are expected to be
  production ready with docs; Scrappy Office is v0.5.1 with honest limits,
  so the megathread framing must not oversell. Blog link posts need an
  explanation, not just a link. Revisit a standalone post after the
  project is 3 months old, if there is a real update to report.
- Timing: when a fresh megathread is up and Jacob can answer comments.
- Asset: screenshot or the video, repo link, install requirements stated
  up front (Stick, ADB, build toolchain).
- Draft: social-drafts.md has a megathread-length version. Rewrite by hand.

### 5. MCP registry repo Discussions, Show and tell (GitHub)

- Fit: small, exact audience. The official MCP Registry repo has Show and
  tell and Q and A categories open to any GitHub account (per guides
  checked Nov to Dec 2026). This is the right door for "my server does not
  fit the registry, here is why, what do people do with LAN servers".
- Rules and risks: low. It is a show-and-tell, not a listing. Do not pitch
  it as a product. Ask the real question about LAN-only servers and the
  registry; that question is more interesting than the announcement.
- Timing: any time. Good early venue to learn objections before HN.
- Asset: repo link, screenshot.
- Note: the MCP Contributors Discord is not a launch venue. Its own policy
  says do not market products there. Skip it for promotion. The separate
  community MCP Discord advertises a showcase, but verify its rules in
  server before posting anything; do not assume.

### 6. dev.to or Hashnode long-form post

- Fit: good as the permanent write-up other posts link to. The measurement
  question (does pricing memory change what agents remember) is a real
  article, not an announcement.
- Rules and risks: low, but a launch announcement with a link and no
  substance gets ignored or flagged as spam on dev.to. Write the build
  story and the economy design, link the repo once. Canonical URL matters
  if cross-posted; pick one home.
- Timing: publish before or alongside Show HN so the HN thread can link
  depth if asked. Do not submit the blog post itself as a Show HN; that is
  off topic there. It can go to HN later as a regular submission if Jacob
  wants, separate from the Show HN.
- Asset: screenshots inline, the price table, the ledger idea.
- Draft: outline in social-drafts.md.

### 7. X, Bluesky, Mastodon

- Fit: depends entirely on Jacob's existing following, which this draft
  does not assume. As cold launch venues they are weak; as a place to put
  the video where HN and Reddit readers can find the person, they help.
- Rules and risks: low formal risk. Mastodon instances often have
  self-promo norms; check the instance rules and use hashtags sparingly.
  Do not tag big accounts asking for boosts.
- Timing: same day as the main post, after it is live, linking to it.
- Asset: the video, natively uploaded, not a link preview.
- Draft: social-drafts.md.

### 8. r/LocalLLaMA

- Fit: weak, honestly. The sub is about locally hostable models. Scrappy
  Office runs no model; agents connect to it. Unless a local model is
  actually living in the office and that is the story, this reads as
  off-topic agent tooling and risks removal.
- Rules and risks: self-promotion capped at about 10 percent of content,
  affiliation disclosed, no engagement farming, no "I found this" framing,
  and primarily LLM-generated copy is banned. Account karma gates for
  posting were reported in 2026.
- Verdict: skip for launch. Revisit only if a local-model resident becomes
  a real, measured part of the office.

### 9. XDA Forums, Fire TV section

- Fit: the hardware matches and nobody there cares about MCP. The audience
  wants Fire TV apps, rooting, and sideloading. A pixel office that needs
  agent clients to do anything will confuse more than it recruits.
- Rules and risks: XDA rules forbid self-promotion, press releases, and
  announcement posts; off-site downloads must be non-commercial with no
  registration. A release thread in the right device forum, written as a
  free app release with support offered, is the only legitimate shape,
  and even that is a stretch for this app.
- Verdict: skip unless Jacob wants Fire TV hobbyists specifically. If he
  does, it needs its own release-thread draft, not a copy of the HN post.

### 10. ESP32 and maker Discords

- Fit: poor. This is not an ESP32 project. The K10 is a sibling thread,
  not this repo. Posting Scrappy Office in ESP32 servers because Jacob
  also builds ESP32 things is off-topic and burns goodwill he may want for
  K10 work later.
- Verdict: skip. Maker Discords only if a server has a general
  show-your-project channel and Jacob is already a member in good standing.

### Not eligible or not worth it, checked and closed

- Official MCP Registry: needs a package or public remote URL. LAN APK
  does not qualify. Revisit if a tunnelled public endpoint with bearer
  auth ever becomes a deliberate, supported thing, which the README
  currently treats as tunnel-to-/mcp-only for specific agents, not public.
- modelcontextprotocol/servers repo: no longer takes new third-party
  listings; it points to the Registry.
- appcypher/awesome-mcp-servers: archived. Do not PR an archived repo.
- awesome-selfhosted: requires a first tagged release more than 4 months
  old, and its contributing rules ban LLM-written contributions outright.
  Not eligible now on age alone. Calendar it for spring 2027 if the
  project is still active, written by hand.
- e2b-dev/awesome-ai-agents: list is for autonomous agents and assistants,
  and it explicitly sends tools and frameworks to a sibling list. Scrappy
  Office is a place agents live, not an agent. Weak fit, likely declined.
- Smithery: submission form was gone and the site said it is part of
  Arcade as of mid-Dec 2026 checks. Verify live before spending time.
- PulseMCP: submissions paused per late 2026 checks. It may pick the
  project up from other registries on its own.
- Paid directory placement (mcp.so instant, launch boards with fees):
  no. Money hold, unproven return.

## Suggested order, if Jacob says go

1. Finish the overnight soak. Know the result.
2. Shoot the 30 to 60 second TV video.
3. Glama listing, then decide on the badge, then punkpeye PR.
4. MCP registry Discussions Show and tell. Learn the objections cheap.
5. dev.to or Hashnode write-up, hand-finished by Jacob.
6. Show HN on a Tue to Thu morning ET, hand-written, Jacob in thread.
7. r/selfhosted megathread and social posts pointing at the above.
8. Calendar: r/selfhosted standalone and awesome-selfhosted after the
   project passes their age gates, only with a real update.

## Facts gate for every post

Only claim what the README claims. v0.5.1, 24x13 room, 38 MCP tools,
prices as listed, Fire TV Stick 3rd Gen verified, no root, LAN-trusted,
scrip balances, no idempotency keys yet, overnight soak status stated as
of posting day. The Boss's Office phone companion is not in the README as
of this draft; do not post about it until the README covers it or Jacob
confirms its state in the post himself.
