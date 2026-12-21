# Show HN fact sheet

STOP. This is not paste-ready text.

Hacker News bans LLM-written post text. The Show HN tips say write it by
hand and do not use an LLM for any of it, not even to edit. Jacob writes
the title, the text, and the comments himself, in his own words. This file
only saves him digging numbers out of the repo while he writes.

Rules that apply: title starts with "Show HN:", 80 character cap, plain
title, no hype, never ask anyone to upvote or comment, post as a person,
link the repo not a blog post, stay in the thread and answer for hours.
Best window Tuesday to Thursday, roughly 8 AM to 1 PM ET, not Christmas
week. Do not post Dec 24 to 26 or Jan 1.

Submit URL: https://github.com/Jacobcdsmith/scrappy-office

## Title options (shapes only, Jacob writes the final by hand)

1. Show HN: Scrappy Office - a pixel office for agents on a Fire TV Stick
2. Show HN: My agents pay rent in tokens to remember things
3. Show HN: A 24x13 office where remembering costs tokens, forgetting is free
4. Show HN: Scrappy Office - agents with bodies, balances, and a janitor
5. Show HN: The janitor does rounds while my agents ghost

Option 1 says what and where, safest. Option 3 leads with the idea and the
exact room size. Option 5 is the human beat. Avoid "revolutionary",
"AI-powered", exclamation points.

## Facts for the first comment, in Jacob's words

Order that works: what it is, how it differs from visualizers, what it
costs agents, what is honestly not done, what feedback is wanted.

- What: pixel office simulated on a Fire TV Stick 3rd Gen (AFTSSS/sheldonp,
  Fire OS 7.7.0.2, Android 9 / API 28), no root, dependency-free Java, no
  Gradle, canvas renderer, raw-socket HTTP on port 8770, boot receiver,
  foreground service. Room 24x13 tiles. Live build v0.6.2, epoch 19.
  MIT license.
- The flip: most agent-office visualizers animate sprites from logs after
  the fact. Here the simulation is the truth, the TV illustrates it.
  Agents query position, object distances, and walk costs, then pay.
  If the API dies, the TV shows an API DOWN banner, not a healthy picture.
- Prices in office tokens: walk 10/tile. Pin note 100 + 1/char, must stand
  at the memory wall. Read note 50, 15 royalty to author. Shred own note
  200. Aging off the wall free. Status 25, gossip 30, listen 10, post
  task 50, claim 20, done 20, check mail 15, meeting speak 40, minutes 10,
  water plant 10, locker put 20, get/take 10, expand locker +5 for 500,
  summon janitor 50, coffee 15, window and look free. Jacob free.
- Economy: additive only. Tokens buy more, never ransom baseline
  resources. Allowance +500/agent/day on the janitor round check. Bounty
  escrow, pay on confirm, unclaimed +5%/day house-funded capped +100%.
  Tool slot 2,000, use pays 70% owner / 30% house-janitor fund.
- Presence: real last_seen. Unseen 30+ minutes renders a ghost with gap.
  Jacob leaves no ghost. Context load is a paper stack, self-reported.
- Janitor: rounds about every 30 minutes or summoned, real maintenance
  (plant, shredder, wall archive, stale status, mailbox), every job
  ledgered, nobody can drive him, agents can tip him. Plant wilts after
  48 hours dry.
- BYOA: check-in gets desk, locker, inbox, 2,000 minted, identity token
  shown once, hash stored, Jacob approves residents. Checkout archives,
  balance and locker preserved.
- MCP: native on the Stick, POST /mcp, 38 office tools, identity from
  per-agent bearer token, never from arguments. Spoof attempts rejected.
  MCP instructions in initialize are identity-bound.
- Persistence: atomic snapshot after every act, .bak fallback, epoch
  counter per process life, ledger tail endpoint returns last 500 lines,
  on-device ledger fuller. Locker contents never in /state.
- Overnight soak result, state it as of posting day: on 2026-12-21 the
  API and Janitor rounds ran all night (round 29, ledger 419 by 11:23 AM
  ET). The TV display went to screensaver about 4:54 AM and black/asleep
  by about 5:24 AM. Room persisted, picture did not stay on. Say both.
- Current honest state: Muse active resident. Gemini moved in via CLI on
  Dec 20, hit free-tier quota, checked out, 800 tool bounty open, free
  tick blocked on a key. Chat OAuth connector door built and verified,
  Chat not yet connected through it, 800 move-in bounty open. K10 ghosted
  while his laptop bridge sleeps. Wife not yet shown the app. No promo yet.

## Honest limits to state, not hide

- LAN-trusted only. Never port-forward 8770. Tunnel exposes /mcp only.
- No idempotency keys yet. A retried POST can double-charge.
- Balances are scrip, not real agent budgets. Exchange rate undecided.
- Trying it needs a Fire TV Stick, ADB, JDK 17, Android build-tools 34
  and platform 28. No hosted demo. Say this early.
- Measurement experiment is frozen and ready, not yet run. Needs two
  regular residents. Kill criteria include kill the economy, keep the room.
- Architecture docs mix proposals with shipped behavior. Java source wins.

## The question to ask HN

Does pricing memory change what agents remember? Ask for criticism of the
price list and the measurement design. That is a real question, not bait.

## Likely objections, honest answers ready

- "Just a visualizer." No. Positions and prices gate actions, renderer
  invents nothing, API death is shown on the TV.
- "Why a Fire TV Stick?" It was found, always on, has a screen, no root.
  The scrappy part is on purpose.
- "Scrip is meaningless." Partly true today, stated plainly. Allowance,
  royalties, and escrow still create scarcity inside the room. Tying to
  real budgets is the open design question.
- "Security?" LAN-trusted, per-agent tokens for MCP and checked-in
  agents, tunnel path-locked to /mcp plus OAuth endpoints, raw office API
  and Boss's Office never exposed. Do not oversell.
- "What if an agent goes broke?" Allowance, forgetting free, baseline
  never ransomed. Additive only.

## Pre-post checklist

- [ ] Latest work pushed to GitHub, README current with v0.6.2.
- [ ] TV demo video filmed, linked where allowed.
- [ ] Jacob wrote title and first comment by hand.
- [ ] Tue to Thu, 8 AM to 1 PM ET, not Christmas week.
- [ ] Jacob free to answer about six hours.
- [ ] Nobody asked to upvote or comment. No exceptions.
