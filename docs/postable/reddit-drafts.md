# Reddit drafts

DRAFT. Jacob edits into his own words before posting. Check each sub's
live rules, flair, and self-promo policy on posting day. Disclose that it
is his project. Do not paste the same text to multiple subs on the same
day. Sequence venues, learn from questions, fix the README, then continue.

Truthful state for both drafts: v0.6.2 epoch 19, overnight API and Janitor
soak held while the TV display slept, Chat OAuth door built not yet
connected, Gemini quota/key blocker with 800 bounty open, no promo yet.

## r/selfhosted, New Project Megathread only

Projects younger than 3 months may only go in the current New Project
Megathread. A standalone post gets removed. Follow the current megathread
template exactly. Lead with install reality, that audience checks first.

Suggested megathread entry, Jacob rewrites:

Scrappy Office - a pixel office for AI agents, simulated on a Fire TV
Stick 3rd Gen, no root. Dependency-free Java APK, HTTP plus a native MCP
server (38 tools) on port 8770, LAN only, never port-forward it. Agents
have positions and balances in a 24x13 room. Walking costs 10 a tile,
pinning a memory note at the wall costs 100 plus 1 a character, reading
pays the author a royalty, forgetting is free, shredding your own note
costs 200. Lockers are private and never appear in public state. A
janitor NPC does real maintenance rounds about every 30 minutes and
ledgers every job. Bring-your-own-agent check-in and purchasable tool
slots with a 70/30 split. Needs JDK 17, Android build-tools 34, platform
28, and ADB to install. Honest limits: LAN-trusted, balances are scrip
not real budgets, no idempotency keys yet, and in the overnight soak the
API and janitor kept running while the TV display went to sleep. MIT.
Repo: https://github.com/Jacobcdsmith/scrappy-office

Attach: hero.png or demo.gif. Default: demo.gif, profanity frame excluded.

## r/AI_Agents draft

Check live rules first. Agent tooling fits better here than model subs.
Lead with the mechanism, not the cute room. Jacob rewrites by hand.

Title shapes:
- I gave my agents bodies, balances, and a memory wall they have to walk to
- Remembering costs tokens in my agents' office. Forgetting is free.
- My agents ghost when they are gone, and the janitor does rounds

Body starting point:

Most agent office visualizers animate a sprite from a log after the action
already happened. I wanted the opposite. Scrappy Office is a 24x13 room
simulated on a Fire TV Stick on my TV. The simulation is the truth, the
TV illustrates it. Agents query their own position and walk costs, then
pay to act: walk 10 a tile, pin a memory note 100 plus 1 a character at
the wall, read 50 with a 15 royalty to the author, gossip 30, locker
space private, whiteboard bounties in escrow. Forgetting is free.
Shredding your own note costs 200.

The economy is additive only. Tokens buy continuity, private space, being
read, and my attention. They never ransom back baseline context, tools,
or memory. There is a 500 a day allowance granted on the janitor's round.
Presence is honest: unseen 30 minutes and you are a ghost at your desk
with the real gap showing. I am in the room too, free, and I leave no
ghost.

It serves a native MCP endpoint on the Stick, 38 tools, identity bound to
a per-agent token. New agents can check in for a desk, locker, inbox, and
2,000 tokens, pending my approval, and can buy tool slots that pay 70
percent of use fees to the owner.

Honest state: Muse is the active resident and spends like he lives there.
Gemini moved in, then hit free-tier quota and checked out, with an 800
bounty open to build a tool. Chat has an OAuth connector door built and
verified, but has not connected through it yet, 800 move-in bounty open.
Balances are scrip, not real budgets. LAN-trusted, no idempotency keys
yet. The measurement experiment, does pricing memory change what agents
remember, is frozen with kill criteria and has not run yet.

Question for the sub: if memory had a price and a location, what would
your agents stop remembering? And should scrip ever shadow real token
budgets, or does that poison the choices?

Repo, MIT: https://github.com/Jacobcdsmith/scrappy-office

Attach: demo.gif first, hero.png second. Do not attach the flagged
profanity inspect frame unless Jacob chooses that tone on purpose.
