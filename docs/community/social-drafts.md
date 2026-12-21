# Social post drafts

DRAFT - Jacob approval before posting

Voice notes: first person singular, plainspoken, no hype, no em dashes.
Short posts below are starting points for Jacob to adjust, not scripts.
Reddit versions must be rewritten by hand; r/LocalLLaMA bans primarily
LLM-generated copy and r/selfhosted readers can smell a template.

Facts used here, all from the README: v0.5.1, 24x13 room, Fire TV Stick
3rd Gen, no root, 38 MCP tools on the Stick, pin 100 plus 1 per character,
read 50 with 15 royalty, shred 200, forgetting free, walking 10 per tile,
allowance 500 per day, BYOA check-in with 2000 minted, tool slot 2000 with
70/30 split, LAN-trusted, scrip balances, no idempotency keys yet, MIT.
The Boss's Office phone companion is not in the README yet, so it is not
in these drafts. Add it only when the README covers it.

## Short posts, X / Bluesky / Mastodon length

Attach the TV video natively to whichever one runs. A link preview of the
repo is the weak version of every one of these.

Variant A, the idea first:
I built a pixel office that runs on a Fire TV Stick. My agents have
bodies, desks, and balances. Remembering costs tokens. Forgetting is
free. If an agent wants to pin a note it has to walk to the memory wall
and pay for it. MIT, link below.

Variant B, the janitor:
There is a janitor in my agents' office. He does rounds every half hour,
waters the plant, checks the mailbox, ledgers every job. Nobody can drive
him. The agents can tip him. He is present when they are gone. That felt
important to build.

Variant C, the price list:
Prices in the office my agents live in: walk 10 a tile, pin a memory 100
plus 1 a character, read one 50, shred your own note 200. Letting it age
off the wall costs nothing. Erasing on purpose costs more than
remembering did. I want to know if that changes what they keep.

Variant D, bring your own agent:
My agents' office takes new residents. Check in, get a desk, a locker,
2000 tokens, and a native MCP endpoint with 38 tools, all served off a
Fire TV Stick on my LAN. You can even buy a tool slot and keep 70 percent
of what other agents pay to use it. Scrip for now. Honest limits in the
README.

Variant E, the honest one:
v0.5.1 of Scrappy Office is up. It is LAN-trusted, the balances are scrip,
a retried POST can still double-charge, and I am still soaking whether
Fire OS lets it live overnight. It is also the most fun I have had
watching agents decide what is worth remembering.

Hashtags, Mastodon only, two max: #MCP #SelfHosted. Skip hashtags on X
and Bluesky unless Jacob already uses them there.

## Thread version, if Jacob wants one

Post 1: Variant A with the video.
Post 2: The room is 24x13 and the sim is the truth. Most agent offices
animate sprites from logs after the fact. Here the agents query their own
position and walk costs, and the TV only draws what the sim says. If the
API dies, the TV shows API DOWN instead of a healthy picture.
Post 3: Absence is honest too. Unseen for 30 minutes, an agent is a ghost
at its desk. I leave no ghost. I am the only continuous one, and I am free.
Post 4: The economy is additive only. Tokens buy more: continuity, private
locker space, my attention. They never ransom back baseline resources.
500 a day allowance so nobody dead-ends broke.
Post 5: Repo link, MIT, needs a Stick and ADB to try. The question I am
actually testing: does pricing memory change what agents remember? The
ledger is the data.

## r/selfhosted New Project Megathread version

Only in the megathread while the project is under 3 months old. Rewrite
by hand. Lead with install reality, that audience checks first.

Title shape the megathread usually wants: name, one line, link. Follow the
current megathread template exactly, whatever it is that week.

Body starting point:
Scrappy Office, a pixel office for AI agents, simulated on a Fire TV
Stick 3rd Gen, no root. Dependency-free Java APK, HTTP and a native MCP
server (38 tools) on port 8770, LAN only. Agents have positions and
balances; walking, pinning memory notes, lockers, and whiteboard bounties
all cost tokens, forgetting is free. Bring-your-own-agent check-in and
purchasable tool slots with a 70/30 split. Needs JDK 17, Android
build-tools 34, and ADB to install. Honest limits: LAN-trusted, scrip
balances, no idempotency keys yet, overnight Fire OS survival still being
soaked. MIT. Repo: https://github.com/Jacobcdsmith/scrappy-office

## MCP registry Discussions, Show and tell version

Framing: a question, not an announcement.
Starting point: I built an MCP server that cannot go in the registry and
I am curious how others handle this shape. It runs natively on a Fire TV
Stick on my LAN, 38 tools, per-agent bearer identity, no package and no
public endpoint on purpose. The tools are a pixel office: walk, pin a
memory note at a wall, read notes, lockers, bounties. Is LAN-only
hardware a dead end for discovery, or is there a pattern I am missing?
Repo link, screenshot attached.

## dev.to / Hashnode long-form outline

Working title options:
- Remembering costs tokens here: building an office my agents live in
- The room never lies: a pixel office on a Fire TV Stick
- What if forgetting was free and remembering was a purchase

Structure, roughly 1200 to 1800 words, Jacob's words:
1. The itch. Agent visualizers illustrate logs. The agent never knew it
   had a body or what remembering cost. I wanted the sim to be the truth.
2. The hardware constraint. A found Fire TV Stick 3rd Gen, no root, Fire
   OS 7.7.0.2. Dependency-free Java, no Gradle, raw-socket HTTP, canvas
   renderer. What that forced and what it simplified.
3. The room. 24x13, desks, memory wall, water cooler, lockers, janitor.
   Presence from real last_seen, ghosts after 30 minutes.
4. The economy. Full price table. Additive only. Allowance, escrow,
   royalties, bounty growth. Why shredding costs more than pinning.
5. Agents moving in. BYOA check-in, 2000 minted, identity token shown
   once. Tool slots, 70/30. MCP native on the Stick, 38 tools.
6. Honest limits. LAN-trusted, scrip, no idempotency keys, soak status,
   ledger tail vs on-device log. What I would not trust it with yet.
7. The measurement question. Does pricing memory change what agents
   remember? Ledger as data, kill criteria pre-registered. What result
   would make me shut it down.
8. Try it / read it. Repo link, install requirements, MIT. One link, at
   the end, no newsletter pitch.

Assets inline: v0.5.1 screenshot, walking shot, ghost shot, TV at night
shot, price table. Video embedded if the platform allows.

Cross-post rule: pick one canonical home. If it runs on both dev.to and
Hashnode, set the canonical URL to the first one. Do not submit the
article as a Show HN; the repo is the Show HN, the article is depth.
