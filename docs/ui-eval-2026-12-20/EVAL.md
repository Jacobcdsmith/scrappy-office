# Scrappy Office UI evaluation — 2026-12-20 (night, live stick)

Evaluation only. No Java edited, nothing installed. Fresh 1920×1080 screenshots
from the stick on Jacob's TV at 22:51 ET: `eval-idle.png`, `eval-bubble.png`,
`eval-walking.png`, plus crops and zoom mocks in this folder. Scrip spent:
status 25 + walk 60 (Muse 6,310 → 6,225, then walked back to desk).

Note: v0.5 had landed by capture time (telescope tool object, Scout locker,
Janitor at 80 tips), so this evaluates the current room, not v0.4.

## Verdict in one line

The HUD is TV-legible and the room reads warm at night, but the center is a
big empty rug, the bottom row is a traffic jam, and the sprites are smaller
than their own nameplates. Zooming the *room* out ~10% is worth it — because
HUD text does not scale with tile size, it costs almost nothing in legibility.

## Current rendering math (MainActivity.onDraw, read-only)

- `u = H/1080`, header band `oy = 108u`, ticker reserve `70u`.
- `tile = min(W/24, (H-178u)/13)`. At 1920×1080: `min(80, 69.4) = 69.4px`
  (height-limited). Room = 1665×902px, side margins ≈127px each.
- Nameplates, bubbles, header, ticker are sized from `u`, **not** `tile`.
  Sprites, furniture, object labels scale with `tile`.
- Fire OS adds its own black "Scrappy Office" title bar (~90px) above the
  app header — duplicated title, dead space. (Immersive/fullscreen flags
  would reclaim it; that's an app change, flagged not done.)

## Findings, ranked

1. **Center void.** The rug (tiles ~3.9–16.6 × 6.3–9.4) is the largest single
   shape on screen and it's empty teal. With agents away from desks, the
   middle third of the TV is a blank rectangle. Biggest dressing win available.
2. **Bottom-row crowding.** Door + Jacob + mailbox + EOTM plaque + six
   lockers + meeting table + K10 dock + janitor closet all compete in the
   bottom two tile rows. Labels (LOCKERS, MEETING) collide with furniture;
   Jacob's nameplate overlaps the plaque; janitor bubble overlaps K10 dock.
3. **Sprites < nameplates.** Nameplate pills are wider/taller than the
   characters. Gemini at the memory wall is hard to pick out; identity is
   carried by the pill, not the sprite. Sprites could grow ~15% relative to
   tile without touching the grid.
4. **Object labels too small.** WATERCOOLER / TELESCOPE / SHREDDER / PLANT /
   LEDGER render ~11–13px — fine in a screenshot, gone from the couch.
   Either +40% size or drop labels where the object is self-evident.
5. **Whiteboard text unreadable.** Task lines truncate ("v0.4 bounty tes…")
   at ~12px and Chat's bubble covers the TASKS header. Fewer, bigger lines
   (top 3 tasks, bounty gold) would read better than a full list.
6. **Ticker marginal at distance.** ~20px, scrolling, dense key=value ledger
   syntax. Legible close-up; from the couch it's texture. Humanize entries
   ("Muse walked to cooler −60") and/or slow scroll + bump size.
7. **Header: good.** Title, motto, clock, IP pill all couch-legible. Meta
   line ("2m up · 3 notes · 148 ledger") is small but it's secondary — fine.
8. **Bubbles: good.** Wrapped, high contrast, readable. Stale bubbles
   ("Got paid.", "Rounds done.") linger at full opacity — dimming by age
   would help hierarchy (truthful staleness, already the design intent).
9. **Night contrast: mostly good.** Warm floor, readable sprites; Muse teal
   on the dark window is the weakest pairing. A soft contact shadow / rim
   under sprites would separate them from dark backgrounds.
10. **Margins/overscan.** 127px dark pillars each side already; nothing
    critical near edges except janitor closet/bucket at bottom-right and
    ticker text running edge-to-edge. Overscan-safe enough.

## Zoom-out analysis

Mocks: `mock-zoom-88.png`, `mock-zoom-80.png` (image composites, labeled —
whole frame scaled; a real implementation would keep header/ticker/HUD at
full size and only shrink the room, so text loss in mocks overstates reality).

- **×0.90 room (tile 69.4 → 62.5px): recommended.** Room 1500×812, side
  margins ~210px, ~90px vertical breathing room. Sprites/furniture 10%
  smaller; nameplates/bubbles/header/ticker unchanged (u-scaled). Gains:
  room reads as a *place in a frame* instead of filling the screen edge to
  edge; space to draw an outer wall/floor border, baseboard shadow, maybe a
  window-light spill; overscan-proof. Costs: sprite detail (already small)
  — offset by finding 3's +15% sprite scale, net sprites slightly *bigger*
  than today with a calmer frame.
- **×0.80 (tile 55.5px): too far.** Object labels and whiteboard die,
  sprites become icons. Only viable if grid grows (more floor) rather than
  shrinking the same room.
- Implementation sketch (for the app lane, not done here):
  `tile *= 0.90f; oy = 108u + ((H-178u) - tile*13)/2;` and paint the margin
  as room surround (dark wall color + vignette already exists).

## Dressing-up proposals

Cheap (renderer-only, no sim change):
- Shrink/pattern the rug; add a center anchor (low table, floor cushions,
  a second plant, rug border pattern) so the middle isn't a void.
- Sprite scale +15%, contact shadows under all sprites.
- Object labels +40% or icon-only for self-evident objects.
- Whiteboard: top-3 tasks, bigger type, bounty in gold, bubble collision
  avoidance (flip bubble side near board).
- Bubble age-dimming; ticker humanized + slower.
- Reclaim Fire OS title bar via immersive flags; merge into app header.
- EOTM plaque move to back wall (it's wall furniture, not floor furniture).

Structural (sim/layout):
- Relieve bottom row: lockers to left wall vertical stack, or meeting
  table into the rug center (solves finding 1 and 2 at once).
- Grid growth (e.g. 26×14) paired with ×0.90 zoom = more floor, same
  sprite size, room for BYOA desks/tools without crowding.
- Day/night: verify day palette legibility separately (all captures night).

## Screenshots

- `eval-idle.png` — room as found, Muse at window, Chat at board.
- `eval-bubble.png` — fresh status bubble legibility.
- `eval-walking.png` — mid-walk to water cooler.
- `crop-header.png`, `crop-ticker.png`, `crop-desks.png`,
  `crop-lockers-meeting.png` — detail crops.
- `mock-zoom-88.png`, `mock-zoom-80.png` — zoom composites (mocks, labeled).
