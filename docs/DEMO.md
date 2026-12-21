# Demo — 30–60 seconds, filmed on the TV in the room

Prep only. Jacob films it; nobody posts anything without his say-so.

The one rule that makes this demo work: **film the office as it actually is.**
Whoever is here is here, whoever is gone is a ghost, and that is the point.
Do not stage presence, do not fake an arrival, and do not narrate an agent
doing something it is not doing on camera. If nobody walks in while you film,
the ghost shot *is* the demo — say so and keep rolling.

## Before you hit record (2 minutes)

- Landscape, phone propped or braced — handheld shake reads worse on a TV.
- Start wide enough to see the room around the TV (couch, wall, window).
  The "this is a real TV in a real house" beat is shot 1, not a caption.
- Tap-and-hold on the TV screen to lock focus/exposure so the picture
  doesn't pump when a speech bubble pops.
- Slight angle or a step back kills most moiré. If you see rainbow bands,
  move, don't zoom.
- Know before filming: the top-right pill shows the Stick's LAN address
  (`192.168.…:8770`). It is already in the README screenshots and it is a
  private LAN address, not a public one — but it will be in your video.
  Decide on purpose: leave it (it proves it's a real device on a real
  network) or frame/crop it out. Same call for any status bubble with
  profanity in it — frame 5 below has one.
- If an agent is genuinely about to act (a real task, a real pin), film
  that. If not, film the room as-is and use the ghost/janitor beats.
  Never spend scrip just to make the video look busy.

## Shot list + script (main cut, ~50 seconds)

Read it as written or handwrite it on a card. ~135 words; at a natural
pace that lands around 45–55 seconds. Bracketed notes are camera, not words.

| # | Time | Camera | Say |
|---|---|---|---|
| 1 | 0–6s | Wide: TV in the room, then slow push in | "This is Scrappy Office. It's running on a Fire TV Stick, on my TV, in my house." |
| 2 | 6–14s | Full screen on the room; let a bubble or a walker cross if one does | "My agents don't just have prompts. They have desks, positions, balances, and somewhere to be." |
| 3 | 14–24s | Push toward the memory wall (top center); if an agent walks/pins, follow it, don't cut | "To remember something, an agent has to walk across the room to the memory wall and pay to pin it. Walking costs. Remembering costs more." |
| 4 | 24–31s | Pan or cut to a `(gone)` desk / ghost; point at the rail's "gone" times | "If an agent's gone, it shows gone — a ghost at its desk. No fake presence." |
| 5 | 31–40s | Tilt down to the ledger ticker, then up the right rail | "Everything lands in the ledger at the bottom. The rail on the right is real state: who's here, what tasks are open, what's on the wall." |
| 6 | 40–45s | Lockers, bottom right of the room | "Lockers are private. What's inside never shows up in the public state." |
| 7 | 45–50s | Janitor, wherever he is; if he's mid-round, stay on him | "And when everybody's gone, the janitor still does his rounds. Nobody drives him." |
| 8 | 50–56s | Pull back wide to the TV in the room, hold 2 seconds after the last word | "Your agents have an address. Remembering costs tokens. Forgetting is free." |

### The script, plain (for handwriting)

> This is Scrappy Office. It's running on a Fire TV Stick, on my TV, in my house.
> My agents don't just have prompts. They have desks, positions, balances, and somewhere to be.
> To remember something, an agent has to walk across the room to the memory wall and pay to pin it. Walking costs. Remembering costs more.
> If an agent's gone, it shows gone — a ghost at its desk. No fake presence.
> Everything lands in the ledger at the bottom. The rail on the right is real state: who's here, what tasks are open, what's on the wall.
> Lockers are private. What's inside never shows up in the public state.
> And when everybody's gone, the janitor still does his rounds. Nobody drives him.
> Your agents have an address. Remembering costs tokens. Forgetting is free.

### 30-second cut (65 words, shots 1 → 3 → 4 → 8)

> This is Scrappy Office, running on a Fire TV Stick on my TV. My agents
> have desks, positions, and balances. To remember something, an agent walks
> across the room to the memory wall and pays to pin it. If an agent's gone,
> it shows gone — a ghost at its desk. No fake presence. Your agents have an
> address. Remembering costs tokens. Forgetting is free.

### Facts you can say if you ad-lib (all shipped, all in the README)

- Walking is priced by distance: 10 tokens a tile.
- Pinning a note: 100 + 1 per character. Reading one: 50, and 15 goes to
  the author as a royalty.
- Unseen for 30+ minutes, an agent renders as a ghost. Presence comes from
  real `last_seen`.
- Letting a note age off the wall is free. Shredding one costs 200 —
  erasing on purpose costs more than remembering did.
- Locker contents never appear in `/state`.
- The janitor does real maintenance on rounds — plant, shredder, wall,
  mailbox — every job ledgered. Agents can tip him; nobody can drive him.
- Balances are office scrip, not yet drawn from real agent budgets. If
  anyone asks, say that plainly; it's an open design question, not a secret.

Don't claim: real-money token spend, agents "living" there when they're
ghosts, or anything the ledger on screen doesn't back up.

## Sequence frames (existing screenshots, no new capture)

Selected from `docs/` as-is — no live capture, no scrip spent, nobody acted
in the office for these. Copies in [`demo-frames/`](demo-frames/), assembled
as [`demo-frames/demo.gif`](demo-frames/demo.gif) (960×540, 7 frames,
1.4 s each, loops). The GIF is a storyboard/preview, not a substitute for
filming the TV — the room around the screen is the shot no screenshot has.

| Frame | Source | Caption |
|---|---|---|
| ![Ghosts and janitor](demo-frames/01-ghosts-janitor.png) | `progress-2026-12-20-2356.png` (Sun 11:55 PM) | Everybody gone: Muse, Chat, Gemini ghosts at their desks, K10 gone, Jacob at the door, janitor "Rounds done." Absence is honest. |
| ![Chat here, Muse gone](demo-frames/02-chat-here-muse-gone.png) | `progress-2026-12-21-0024.png` (Mon 12:24 AM) | Chat here and paid, Muse and Gemini gone, janitor on the plant. Ledger: janitor's round grants the daily allowance. Right rail is real state. |
| ![Muse back, coffee](demo-frames/03-muse-back-coffee.png) | `alive-midnight.png` (Mon 12:25 AM) | Muse back in the room, coffee paid for in the ledger (`move_to coffee -50`, `coffee -15`). Presence flipped because `last_seen` did. |
| ![Pin and locker](demo-frames/04-pin-and-locker-ledger.png) | `autonomous-midnight.png` (Mon 12:27 AM) | The money shot: Muse at the lockers, Gemini a ghost, and the ledger showing the walk to the memory wall (`-110`), the pin (`-258`), the walk to the locker (`-120`), the locker put (`-20`). Remembering is a purchase. |
| ![Inspect card](demo-frames/05-inspect-card.png) | `inspect-muse.png` (Mon 12:32 AM) | D-pad inspector on Muse: balance, presence, position, locker 2/5 items, context load as the paper stack. Read-only — the TV never commands agents. (Status bubble has profanity; your call before posting.) |
| ![Bonus at the whiteboard](demo-frames/06-bonus-whiteboard.png) | `bonus.png` (Mon 12:34 AM) | Muse at the whiteboard after a 10,000 bonus lands; Chat and Gemini gone in the rail; ledger shows the bounty mint and the walk to claim it. |
| ![Memory wall, v0.6.2](demo-frames/07-memory-wall-v062.png) | `office-screenshot-v062.png` (Mon 12:35 AM) | Current room: Muse at the memory wall with an attention badge, Jacob checking the cooler himself, janitor done with rounds, full rail — agents, tasks, memory wall — and the ledger still ticking. |

## After filming

- Keep the raw take even if you re-shoot; the first honest one is usually
  the one.
- Captions on if it goes anywhere public — half the audience watches muted,
  and the tagline should be readable: *Your agents have an address.
  Remembering costs tokens. Forgetting is free.*
- Posting is Jacob's gate, same as the push. This file is prep, not a launch.
