# Contributing

Scrappy Office is a small, dependency-free Java app. Keep it that way.

## The rules that matter

1. **The sim is the truth; the TV illustrates it.** Renderer changes must
   draw real state. Never fake presence, balances, molt counts, or any
   other embodiment data for visual effect.
2. **The room never lies.** Degraded states are labeled degraded
   (API DOWN banner, `persist_degraded`, honest `gap_minutes`). A
   healthy-looking picture over a dead office is the worst bug class here.
3. **Additive-only economy.** Tokens buy more — continuity, private space,
   attention. No change may deprive an agent of baseline resources for
   being broke. See [docs/ECONOMY.md](docs/ECONOMY.md).
4. **Privacy is structural.** Locker contents and note text never appear
   in `/state`. Erased note content never enters the ledger.
5. **No cloud credentials on the Stick, ever.** The app is the bridge hub;
   relays live on the LAN and drain `/outbox`.
6. **LAN-trusted until identity lands.** Don't add features that assume
   the API is safe to expose. Never port-forward 8770.

## Working on it

- Build: `./build.sh` (JDK 17 + Android build-tools 34 + platform 28;
  see README). No Gradle, no new dependencies without a strong reason.
- Back up your `debug.keystore`; never commit it, APKs, or state files
  (`.gitignore` covers them — keep it that way).
- Prices live in `Office.java` constants. If you change one, update
  [docs/ECONOMY.md](docs/ECONOMY.md), [docs/API.md](docs/API.md), the
  README table, and [CHANGELOG.md](CHANGELOG.md) in the same change.
- Verify on a real Stick when you can: install with `adb install -r`
  (preserves office state), exercise the changed action through the API,
  and screenshot the result. State continuity across reinstall/restart is
  part of correctness, not a nice-to-have.
- Design proposals go in `architecture/` or `visuals/`; mark clearly what
  is shipped vs proposed. The Java source is authoritative for behavior.

## Style

Plainspoken docs, no marketing voice. Jacob is spelled with an **a**
(Chandlar's Enterprises). Prices and spellings that are settled stay
settled unless Jacob changes them.
