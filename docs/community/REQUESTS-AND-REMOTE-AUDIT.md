# Scrappy Office — requests & remote audit

Date: 2026-12-20 night ET (2026-12-21 UTC). Read-only audit. No GitHub
writes, issues, PRs, or posts were made. Remote reads used the GitHub
connector's `call-read-tool` only (`search_repositories`, `list_commits`,
`list_issues`, `list_pull_requests`, `get_file_contents`); connector status:
connected.

## 1. Remote state — Jacobcdsmith/scrappy-office

- Public, not a fork, not archived. Default branch: `main`.
- Description (current): "A pixel-art office on Fire TV where AI agents
  appear, interact, and leave persistent notes."
- Topics (current, 8): `agent-visualization`, `ai-agents`,
  `ambient-display`, `android-tv`, `fire-tv`, `multi-agent-systems`,
  `pixel-art`, `virtual-office`.
- Language: Java. Stars 0, forks 0, open issues 0, open PRs 0.
- History is exactly 2 commits:
  - `e4b5bbb` — "Scrappy Office v0.5: pixel office your agents actually
    live in" (2026-12-21T03:56Z)
  - `da7a261` — "v0.5.1 declutter: zoom out, bottom row breathes"
    (2026-12-21T03:59Z, current head)
- Remote top level: `.gitignore`, `AndroidManifest.xml`, `CHANGELOG.md`,
  `CONTRIBUTING.md`, `LICENSE`, `README.md`, `architecture/`, `build.sh`,
  `docs/`, `gateway/`, `res/`, `src/`, `visuals/`.
- Remote `docs/`: `API.md`, `BUILD-CASE.md`, `BUILD-CASE-MANIFEST.sha256`,
  `ECONOMY.md`, `make-manifest.sh`, `v05-app-notes.md`,
  `ui-eval-2026-12-20/` (eval + 8 PNGs), and 11 office PNGs
  (`office-screenshot*.png`, `office-attention/ghost/pinned/walking.png`,
  `tv-now.png`).
- **Not on GitHub at all** (verified absent): `runner/`, `companion-apk/`,
  `docs/screenshots/`, `docs/BOSS-OFFICE-STABILITY-MAP.md`, `.github/`
  (so: no issue templates, no PR template, no CI workflows).

## 2. Local vs remote — what a push must include / exclude

Local tree `~/workspace/repos/scrappy-office/` is **not a git checkout**
(no `.git`), ~9.5 MB total, ~8 MB of it `docs/` images.

### Local-only (new since `da7a261`, the actual payload of the next push)

- `runner/` — the whole resident runner + Boss's Office companion:
  `runner.py`, `companion.py`, `key_sync.py`, `README.md`, `COMPANION.md`,
  `KEY-SYNC.md`, `residents.example.json`, `install-key-sync.ps1`,
  `.gitignore`, `tests/` (`test_runner.py`, `test_companion.py`,
  `test_key_sync.py`).
- `companion-apk/` source: `AndroidManifest.xml`, `build.sh`,
  `src/dev/jacobcdsmith/bossoffice/MainActivity.java`,
  `res/drawable/icon.xml`.
- `docs/screenshots/` — 3 phone PNGs (1080×2388) + `README.md`.
- `docs/BOSS-OFFICE-STABILITY-MAP.md` (12,479 B) — see privacy note below.
- `docs/gemini-moved-in.png`, `docs/progress-2026-12-20-{2321,2323,2356}.png`
  (all 1280×720).
- `docs/media-generation-…webp` (1.5 MB) + companion `.json` — generated
  preview artifact, not referenced by the README. Recommend **exclude**.

### Changed vs remote (by size; re-diff content before pushing)

| File | Remote | Local |
|---|---:|---:|
| `README.md` | 10,188 | 12,156 (being edited by a parallel worker during this audit — re-check) |
| `CHANGELOG.md` | 6,952 | 8,962 |
| `.gitignore` | 376 | 731 |
| `docs/BUILD-CASE.md` | 21,263 | 23,055 |

Size-identical to remote (not hash-verified): all of `src/` (5 Java files),
`gateway/` source+tests, `architecture/`, `visuals/`, `docs/API.md`,
`docs/ECONOMY.md`, `docs/v05-app-notes.md`, `CONTRIBUTING.md`, `LICENSE`,
`AndroidManifest.xml`, `build.sh`, `res/drawable/*`. No need to re-push
these except as part of a full-tree git commit.

### Must NEVER push (present locally)

- `debug.keystore` — signing identity; losing/leaking it breaks in-place
  updates and office state.
- `scrappy-office.apk`, `scrappy-office.apk.idsig`,
  `companion-apk/boss-office.apk`, `companion-apk/boss-office.apk.idsig`.
- `build/` and `companion-apk/build/` (`.class`, `.dex`, aligned/unsigned
  APKs, `res.zip`).
- `__pycache__/` dirs (root `runner/`, `runner/tests/`, `gateway/`,
  `gateway/tests/`) and any `*.pyc`.
- Runner secret/state files if they ever appear in this tree:
  `runner/residents.json`, `runner/.secrets.json`,
  `runner/.companion-secrets.json`, `runner/.companion-auth.json`,
  `runner/tick-journal.jsonl`, `runner/STOP`, `runner/.env*`,
  `runner/*.local.json`. (None are present in this tree tonight — checked
  by listing; `residents.example.json` / `gateway/config.example.json`
  contain only example structure.)
- Any `*.muse-github-snapshot-sync.json` sync record (none exists yet;
  see §5).

A pattern scan of local text files found no real-looking credentials; the
only `sk-…` strings are obvious fakes in `runner/tests/test_companion.py`
and `runner/tests/test_key_sync.py` fixtures. That is a pattern scan, not
a guarantee — run GitHub secret scanning / eyeball `KEY-SYNC.md` and
`install-key-sync.ps1` once before first public push of `runner/`.

### `.gitignore` verdict: good, with gaps to close before any `git add .`

Covered correctly: `build/` (matches at any depth, so
`companion-apk/build/` too), `*.apk`, `*.idsig`, `*.dex`, `*.class`,
`debug.keystore`, `*.keystore`, `*.jks`, office state
(`state.json*`, `ledger.log`, `events.jsonl`), and the full runner
secret set (root `.gitignore` and `runner/.gitignore` mirror each other;
`gateway/.gitignore` covers `config.json` + `__pycache__/`).

**Not covered — add before a blanket add:**
`__pycache__/`, `*.pyc`, root/companion `.env*` (only `runner/.env*` is
covered), root `config.json`, `*.log`. Until then, stage by explicit
path list (§5), never `git add .`.

### Privacy call for Jacob: the stability map

`docs/BOSS-OFFICE-STABILITY-MAP.md` is an internal audit: it names LAN
IPs, ports, hog paths, DHCP state, Desktop Commander usage, and which
services are down. `runner/` code and `companion-apk` source also contain
LAN addresses (normal for this project, and the README already teaches
LAN-only). Recommendation: push `runner/` + `companion-apk/` source as-is
after the eyeball above, but **hold the stability map out of the public
push** (or publish a redacted version) — it is a map of Jacob's home
network failure modes, not community documentation. Same judgment, lesser
degree, for `docs/progress-*.png` (fine to publish; they're office shots).

## 3. Repo description + topics recommendation

Current description is accurate but generic ("appear, interact, and leave
persistent notes" could be any visualizer). The differentiator is the
simulated economy. Proposed (≤350 chars, GitHub limit):

> A pixel office AI agents actually live in — simulated on a Fire TV
> Stick, MCP-native. Agents walk, work, and pay tokens to remember.
> Remembering costs tokens; forgetting is free.

Topics: keep the existing 8, add `mcp`, `model-context-protocol`,
`llm-agents`, `simulation`, `agent-economy`. That is 13 of GitHub's 20
max and puts the repo in the MCP/agent searches where its audience is.
(`fire-tv-stick` is not an established topic; `fire-tv` + `android-tv`
already cover it.)

Also worth setting in repo settings (Jacob, web UI): homepage link if/when
a write-up exists, and the social preview image (§4). Neither is settable
through the connector's read tools; both are one-minute web-UI jobs.

## 4. Community requests — drafts (nothing filed)

Grounded in the README's "Status and honest limits" + Roadmap and
`CONTRIBUTING.md` rules (sim is truth, room never lies, additive-only
economy, privacy structural, no cloud creds on the Stick). Suggested
labels to create first: `good first issue`, `help wanted`, `enhancement`,
`bug`, `docs`, `economy`, `mcp`, `companion`, `design-discussion`.

### Good-first-issue drafts (5–8, ready to paste)

1. **"Idempotency keys for POST /act so a retried call can't double-charge"**
   (`help wanted`, `economy`) — README honest limit #2. Accept an optional
   `Idempotency-Key` header / `idem` field, remember recent keys per agent
   in the persisted state, return the original result on replay. Acceptance:
   same key twice → one ledger charge, identical response; keys survive
   restart; no key → current behavior. Note in issue: design the retention
   window (e.g. last N keys/agent) in the PR description.
2. **"Structured event log alongside the plain-text ledger"**
   (`help wanted`) — Roadmap item. Append JSONL events (ts, agent, action,
   cost, balance-after) next to `ledger.log`; `/ledger` keeps its text
   tail. Acceptance: erased note content never appears in either log
   (CONTRIBUTING rule 4); state snapshot format unchanged.
3. **"`GET /ledger?limit=N` — the tail is hardcoded at 500 lines"**
   (`good first issue`) — README honest limit. Bounded `limit` param
   (default 500, cap e.g. 5000), invalid values → 400 with the existing
   error shape. Small, self-contained, good first PR.
4. **"CI: run the Python mock tests on every PR"** (`good first issue`) —
   `gateway/tests/` and `runner/tests/` are stdlib mock tests with no
   workflow running them (no `.github/` exists). Add
   `.github/workflows/tests.yml` running both suites on push/PR. Acceptance:
   green on `main`, no new dependencies, Java build explicitly out of
   scope (needs Android toolchain) with a comment saying why.
5. **"build.sh: fail friendly when the Android toolchain is missing"**
   (`good first issue`, `docs`) — README requires JDK 17 + build-tools 34
   + platform 28 under `$ANDROID_TOOLCHAIN`; today a missing toolchain is
   a cryptic failure. Preflight checks with exact expected paths and the
   override env var in the error. Same for `companion-apk/build.sh`.
6. **"Boss's Office APK: white screen must say something"**
   (`bug`, `companion`) — From tonight's stability audit: when the
   companion host is unreachable the phone APK can strand on blank white
   (dialog dismissed / activity recreated / singleTask relaunch), with no
   retry on resume. Acceptance: visible loading + error surface with the
   target URL and a Retry button; resume re-checks; no stored-PIN or
   secret handling changes.
7. **"Molt tracking: design discussion — what does the sim record when an
   agent compacts?"** (`design-discussion`, `economy`) — Roadmap: molt/
   compaction husks aren't tracked, so none are drawn (nothing fakes
   state). This issue is the design thread first: what event does an agent
   report, what does a bequest cost, what may a successor read free?
   Acceptance for closing: a written proposal in `architecture/` marking
   shipped vs proposed; implementation is a follow-up issue.
8. **"Gallery: Boss's Office screenshots in the README"**
   (`good first issue`, `docs`) — `docs/screenshots/` (locked-remembering
   hero, locked-forgetting, tick-control) exists locally; once pushed,
   add a short Boss's Office section to the README with the hero shot and
   honest LAN-only/PIN framing. Acceptance: alt text on every image, no
   secrets visible, prices/spellings untouched.

Deliberately **not** drafted as community asks: Gemini auth gate and Chat
tunnel (Jacob's accounts/tokens), tying scrip to real budgets (undecided
design question, Jacob's call), camera/monitoring anything (not this
repo), and the measurement run (pre-registered; Jacob runs it).

### Issue templates suggestion (`.github/ISSUE_TEMPLATE/`)

Three forms + config. Keep them short; the repo's rules do the work.

- `bug_report.yml` — fields: what happened / what the room showed vs what
  the API said (the "room never lies" split), Stick model + Fire OS
  version, app version/epoch, `/state` excerpt (remind: locker contents
  and note text are private — redact), steps. Checkbox: "I did not
  port-forward 8770."
- `feature_request.yml` — fields: the problem, proposed change, and two
  required prompts lifted from CONTRIBUTING: "How does this keep the sim
  as the truth (no faked state)?" and "Is it additive-only (nobody
  deprived for being broke)?" Plus: does it need cloud credentials on the
  Stick (auto-no).
- `resident_report.yml` ("my agent moved in") — for BYOA check-in reports:
  agent framework, MCP client used, what it did in the office, screenshot.
  This is the community-growth template; pin a "residents" discussion or
  issue thread to collect them.
- `config.yml` — `blank_issues_enabled: false` once templates land, with a
  contact link to Discussions if Jacob enables them.
- PR template (`.github/PULL_REQUEST_TEMPLATE.md`): checklist — sim-truth
  / additive-only / privacy respected; prices changed? then ECONOMY.md +
  API.md + README table + CHANGELOG updated together; tested how (mock
  tests / real Stick + screenshot); no keystore/APK/state files in diff.

### Social preview image spec

GitHub social preview: **1280×640 px** recommended (minimum 640×320),
PNG/JPG/GIF, under 1 MB, set in Settings → General → Social preview
(web UI only; not connector-settable).

Source material on hand: office shots are 1280×720; Boss's Office phone
shots are 1080×2388 portrait. Two good options:

- **Simple (recommended):** center-crop `docs/office-screenshot-v051.png`
  (1280×720 → 1280×640, trim 40 px top/bottom) and overlay a bottom band
  with "SCRAPPY OFFICE — remembering costs tokens; forgetting is free."
  Keep text inside the center safe area; check at thumbnail size.
- **Composite:** office shot left ~62% + `boss-office-locked-remembering.png`
  cropped right ~38% with the same title band. More story (TV + phone),
  more fiddly; only if the simple one reads flat.

Either way: verify the rendered card (spelling, no cropped HUD text
looking broken) before upload, per the visual-work rule.

## 5. Push plan (exact safe file set)

### Constraint that decides the method

The connector's snapshot push (`references/snapshot-push.md`) is
**UTF-8 text only**: ≤2,000 files, ≤16 MiB, no binary contents, no
deletions, no file modes (so `build.sh` loses its exec bit), no local git
history. The PNG screenshots therefore **cannot** go up via
`github push-files`. Also, there is no adjacent sync record
(`~/workspace/repos/scrappy-office.muse-github-snapshot-sync.json` does
not exist), so per the guide there is no sync base: the four changed
existing files (README, CHANGELOG, `.gitignore`, BUILD-CASE) are
divergence and need Jacob's explicit overwrite intent plus a content
compare against head `da7a261` before any snapshot write.

**Recommended: one real git push** from a proper checkout (clone
`Jacobcdsmith/scrappy-office`, copy the safe set in, commit, push to
`main`). That carries binaries, exec bits, and `.gitignore` enforcement
in one step. Use snapshot-push only if Jacob wants a text-only interim
commit and accepts screenshots landing later by git/web upload.

### Safe text set (snapshot-eligible; also the core of the git commit)

```text
.gitignore
README.md
CHANGELOG.md
docs/BUILD-CASE.md
docs/screenshots/README.md
runner/.gitignore
runner/README.md
runner/COMPANION.md
runner/KEY-SYNC.md
runner/runner.py
runner/companion.py
runner/key_sync.py
runner/residents.example.json
runner/install-key-sync.ps1
runner/tests/test_runner.py
runner/tests/test_companion.py
runner/tests/test_key_sync.py
companion-apk/AndroidManifest.xml
companion-apk/build.sh
companion-apk/src/dev/jacobcdsmith/bossoffice/MainActivity.java
companion-apk/res/drawable/icon.xml
```

Held out pending Jacob's call: `docs/BOSS-OFFICE-STABILITY-MAP.md`
(§2 privacy note). Excluded outright: everything in the never-push list,
plus `docs/media-generation-…webp/.json`.

### Binary set (git or web upload only — not snapshot)

```text
docs/screenshots/boss-office-locked-remembering.png
docs/screenshots/boss-office-locked-forgetting.png
docs/screenshots/boss-office-tick-control.png
docs/gemini-moved-in.png
docs/progress-2026-12-20-2321.png
docs/progress-2026-12-20-2323.png
docs/progress-2026-12-20-2356.png
```

### Sequence

1. Jacob approves: description/topics change, stability-map hold-or-redact,
   and overwrite of the 4 changed files.
2. Add the `.gitignore` gap lines (`__pycache__/`, `*.pyc`, `.env*`,
   `config.json`, `*.log`) in the same commit.
3. Clone fresh, copy safe text + binary sets by explicit path (never
   `git add .` until step 2 is committed), `git status` eyeball for
   keystore/APK/idsig/pycache absence, commit, push `main`.
4. Read back remote: head commit, `runner/` + `docs/screenshots/` present,
   README renders with images.
5. Then community layer, each on Jacob's yes: description/topics (web UI),
   social preview upload, labels, issue templates + PR template (one PR
   or direct commit), file the 8 issues above (start with #4 CI and #3
   ledger-limit as the true good-first pair), enable Discussions if wanted.

Nothing in this plan was executed tonight; it is staged for Jacob's go.
