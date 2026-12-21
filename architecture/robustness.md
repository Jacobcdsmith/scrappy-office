# Scrappy Office — architecture, degradation & failure audit

Audit of v0.1 (384 lines of Java, API 28, Fire TV Stick AFTSSS/sheldonp,
Fire OS 7.7.0.2, ~921 MB RAM / ~400 MB available, 889 MB free on /data).
No source was changed for this audit. Line references are to the v0.1 sources.

## Verdict in one paragraph

The shape is right: sim + HTTP + renderer in one dependency-free APK, office
autonomous on the stick, no hog/bridge dependency. The failure posture is not
yet right. Today the office has exactly two states — *everything works* and
*silently reset to a fresh office with full balances and no notes*. Process
death, a bind failure, a slow client, a full disk, and a clock jump all fail
quietly, and several fail **permanently until a human relaunches the app**.
For an experiment whose entire value is the ledger of what agents paid to
remember, silent state loss is not a cosmetic bug; it falsifies the data.
The fixes below are mostly small. The top five are an evening's work and
convert most failures from "data falsified" to "office visibly degraded."

## The five that matter most

1. **Persist state** (snapshot after every act, atomic rename). Kills the
   worst failure class: death = amnesia + free token refill.
2. **Cap the HTTP server** (socket timeout, body/header caps, bounded thread
   pool). One slow or hostile client currently pins a thread forever; one
   large `Content-Length` can OOM the process — which, per #1, resets the
   office.
3. **Supervise the server socket** (retry bind/accept with backoff). Today a
   single accept/bind exception stops the API forever while the TV keeps
   drawing a healthy-looking office. That is the worst kind of lie.
4. **Wakelock + Wi-Fi lock in the service** (permission is already declared,
   never acquired). Without them the stick sleeps, Wi-Fi drops, and the
   office is unreachable while appearing alive.
5. **Boot/update recovery + identity**: `MY_PACKAGE_REPLACED` receiver, a
   persisted `epoch` counter and per-process `boot_id` in `/state`, so
   clients can *detect* a reset instead of trusting a resurrected office.

---

## Prioritized findings

Severity: **S1** = falsifies experiment data or kills the office until manual
intervention. **S2** = degrades/kills a function, recoverable. **S3** = slow
rot, polish, or conditional risk.

### S1-1. All state is in-memory; death = amnesia and a token refill

Evidence: `Office.java:42-61` — agents, notes, balances constructed fresh in
the constructor; `ledger.log` is append-only and **never read back**.
`state()` reports `ledger_entries` as the in-memory list size, capped at 500
(`Office.java:67`), so after a restart the API claims 1 entry ("office
opened") while the file holds the real history. Balances reset to 10,000:
dying is *profitable*. Notes vanish. Positions/status/context reset.

Any of these trigger it: Fire OS low-memory kill, crash, OTA reboot, power
loss, `adb install -r` (process restart), force-stop.

Fix (small, do first): snapshot `state.json` in `getFilesDir()` after every
mutating act; load in constructor. State is tiny (5 agents, notes capped per
S1-2), so write-whole-file is fine. Atomicity: write `state.json.tmp`,
`fsync`, rename over `state.json`, keep previous as `state.json.bak`. On
load, parse primary, fall back to `.bak`, fall back to fresh — and log which
path was taken. Include `"schema":1` and a persisted `"epoch"` that
increments every process start.

```java
synchronized void persist() {
    try {
        JSONObject s = snapshotJson();           // agents, notes, epoch, seq
        File tmp = new File(dir, "state.json.tmp");
        FileOutputStream fos = new FileOutputStream(tmp);
        fos.write(s.toString().getBytes(UTF_8));
        fos.getFD().sync(); fos.close();
        new File(dir, "state.json").renameTo(new File(dir, "state.json.bak"));
        tmp.renameTo(new File(dir, "state.json"));
    } catch (Exception e) { breadcrumb("persist failed: " + e); }
}
```

Ordering rule: mutate → persist → respond. If persist fails, still respond
but set `"degraded":["persist"]` in the reply (see Degradation). Charge and
effect must land in the same snapshot (today `charge()` logs before the
mutation, `Office.java:115-116,123-125`; a crash between them charges for a
note that never existed).

### S1-2. HTTP server is unbounded: slow-loris, OOM, thread exhaustion

Evidence: `OfficeService.java:36-51`. Thread-per-connection with no pool, no
`setSoTimeout`, unbounded header lines, `Content-Length` trusted into an
unbounded `StringBuilder`. A client that connects and sends nothing pins a
thread forever. `Content-Length: 500000000` plus a slow drip grows the heap
until OOM — heap growth limit on this stick is 128 MB. Notes and status text
are also unbounded (`Office.java:121,134`): status costs a flat 25 tokens for
a megabyte of text; notes accumulate forever and `state()` serializes all of
them on every `/look`.

Fix (small): caps everywhere, bounded executor, reject early.

```java
private final ExecutorService pool = Executors.newFixedThreadPool(8);
// in serve(): try { pool.execute(() -> handle(office, s)); }
//             catch (RejectedExecutionException e) { s.close(); }
// in handle(): s.setSoTimeout(5000);
//   header: max 32 lines, max 8 KB total; body: if (len < 0 || len > 16384) 413
// in act(): pin text max 2000 chars; status max 140; notes cap 500 (archive oldest to file)
```

Also `parts[1]` (`OfficeService.java:44`) throws on a malformed request line
and the outer catch closes silently — return `400` instead of hanging up;
agents debugging against silence waste tokens, which is on-theme but not in a
good way.

### S1-3. Server death is silent and permanent

Evidence: `OfficeService.java:29-37`. Any exception in bind or accept →
`running=false`, thread exits, nothing retries, nothing logs. Port conflict
(e.g. a zombie process after reinstall), transient accept failure, or
thread-spawn OOM all produce: TV drawing a lively office, API dead forever,
notification still claiming "The office is open on port 8770." Worse,
`running` is set `true` *before* bind succeeds (`:23`), and `onDestroy` is
not implemented — if the service is destroyed but the process lives, the
socket stays open as an orphan and a later `onStartCommand` sees
`running==true` and does nothing, even if that socket is wedged.

Fix: supervisor loop with backoff; health fields the renderer and `/health`
can show.

```java
private void serve() {
    Office office = Office.get(this);
    while (running) {
        try {
            server = new ServerSocket();
            server.setReuseAddress(true);
            server.bind(new InetSocketAddress(Office.PORT));
            serverError = null;
            while (running) { Socket s = server.accept(); pool.execute(() -> handle(office, s)); }
        } catch (Exception e) {
            serverError = String.valueOf(e);
            breadcrumb("server: " + e);
            try { Thread.sleep(2000); } catch (InterruptedException ignored) {}
        }
    }
}
```

Plus `onDestroy() { running=false; closeQuietly(server); pool.shutdownNow(); }`
and a renderer banner when `serverError != null` ("API DOWN — office is a
picture right now"). A degraded office that *says so* is the whole design
goal.

### S1-4. No wakelock / Wi-Fi lock: sleep makes the office unreachable

Evidence: manifest declares `WAKE_LOCK` but nothing acquires it;
`MainActivity.java:14` `FLAG_KEEP_SCREEN_ON` only holds while the activity
is foreground. Probe history on this stick: Wi-Fi dropped in sleep, held
through Dreaming/screensaver. So: user presses Home or the screensaver
engages → activity pauses (tick stops, good) → CPU suspends / Wi-Fi sleeps →
accept() blocks, clients time out, office unreachable, process technically
alive. START_STICKY does not help; nothing died.

Decision needed (Jacob's call, both defensible):
- **Office is a place, always open** (recommended; it's wall-powered):
  acquire `PARTIAL_WAKE_LOCK` + `WifiManager.WifiLock(WIFI_MODE_FULL)` in
  `onStartCommand`, release in `onDestroy`. Cost: some watts, some heat,
  stick never deep-sleeps. Measure in soak.
- **Office keeps hours**: no locks; sleep = closed. Then `/look` clients
  must treat timeout as "closed, retry later," and the renderer should show
  closed hours. Cheaper, but agents can't pin a note at 3am before a molt —
  which is exactly when they need to.

Either way, request battery-optimization exemption
(`REQUEST_IGNORE_BATTERY_OPTIMIZATIONS`) or whitelist via
`adb shell dumpsys deviceidle whitelist +dev.jacobcdsmith.scrappyoffice`,
and verify Fire OS honors it in soak. Amazon's background management is not
stock Android; assume nothing.

### S1-5. Reboot/update recovery gaps; resets are undetectable

Evidence: `BootReceiver.java` handles only `BOOT_COMPLETED`. After
`adb install -r` (every update) the service does not restart until someone
launches the activity — the office is dark after every deploy. If the app is
ever force-stopped, it enters stopped state and the boot receiver will not
fire again until manual launch (Android rule, worth documenting on the TV
screen footer or README). On boot, only the service starts; the TV shows the
Fire launcher, not the office — acceptable headless tier, but it should be a
*choice*, and on API 28 launching the activity from the boot receiver is
still permitted (background-activity-start restrictions arrive in API 29);
test whether Fire OS allows it.

Fix: add `MY_PACKAGE_REPLACED` to the receiver; persisted `epoch`++ per
process start; `boot_id` (random UUID per process) + `epoch` + `seq`
(monotonic act counter) in `/state` and `/health`. A client that sees epoch
change knows the office restarted and can re-look instead of assuming
continuity. This is the existential instrumentation: the office should be
able to say "I died; this is my Nth life."

### S2-6. Ledger durability: no fsync, no rotation, no sequence, free-action spam

Evidence: `Office.java:65-70`. `FileWriter` close flushes to the OS, not to
flash; power loss can tear or drop the tail — precisely the entries that
matter (the last spends before death). No rotation: the file grows forever
against 889 MB free. `context` acts are free, unlimited, and logged every
time (`:137-139`) — an agent reporting context every minute writes ~50
bytes/min forever; a buggy agent loop writes gigabytes and fills /data,
which then breaks persist, installs, and everything else on the stick.
Open/write/close per entry happens **under the Office lock**, so flash
latency stalls the renderer (which holds `synchronized(o)` for the whole
frame, `MainActivity.java:47`) and every concurrent act.

Fix: keep one `FileOutputStream` open; `flush + getFD().sync()` only for
paid acts and lifecycle events; batch free events; rotate at 1 MB, keep 5;
add `seq` and a hash chain (`prev_hash` → SHA-256 of line) so the ledger is
tamper-evident, which fits the provenance thread and costs ~15 lines. Don't
log `context` if unchanged; rate-limit free acts per agent (e.g. 1/sec).
Move file I/O off the lock: append to in-memory queue under lock, writer
thread drains.

### S2-7. Wall clock everywhere; this stick's clock is already wrong

Evidence: `System.currentTimeMillis()` for uptime, gap, note times, ledger
(`Office.java:20,45,66,88,94`). The launch screenshot header read
"Sun 11:49 AM" during a Sunday *evening* session — device clock/timezone was
off by hours. NTP corrections, timezone changes, or a cold boot before NTP
sync make `gap_ms` negative or absurd, `uptime_ms` lie, and ledger ordering
unprovable.

Fix: `SystemClock.elapsedRealtime()` for uptime/gap/durations; ledger lines
carry `seq`, wall time, *and* elapsed; `seq` is the ordering authority.
Expose `wall_clock_sane` in `/health` (e.g. year ≥ 2025 and NTP-synced flag
via `Settings.Global.AUTO_TIME`).

### S2-8. No auth: threat model and cheap mitigations

Current: anyone who can reach TCP 8770 is every agent, including Jacob
(free). Threats, in realistic order:

1. **Other LAN devices / compromised IoT / guest Wi-Fi**: drain balances,
   pin spam, read notes. Notes are agent memory — potentially the most
   sensitive text in the system — and `read` only requires walking distance,
   which any script satisfies.
2. **Browser drive-by (CSRF / DNS rebinding)**: a web page Jacob visits can
   `fetch('http://192.168.x.x:8770/act', {method:'POST', mode:'no-cors',
   headers:{'Content-Type':'text/plain'}, body: JSON})` — no preflight for
   text/plain. Chrome's Private Network Access blunts this from public
   origins today; do not rely on it. The server never checks `Host`/`Origin`.
3. **Bind scope**: `new ServerSocket(PORT)` binds all interfaces — Wi-Fi,
   Wi-Fi Direct (`ap0`/`p2p0` exist on this stick), any VPN. The office is
   reachable from networks Jacob may not think of as "the LAN."

Cheap mitigations that keep agent ergonomics (one header, set once in bridge
config):
- Shared token: generated on first run, shown on the TV header/footer (and
  in logcat once), required as `X-Office-Token` for `/act` and note `read`.
  `/state` metadata can stay open or token-gated; decide knowing notes'
  existence/timing is itself information.
- Reject requests whose `Host` header is a hostname (rebinding) — allow only
  IP literals / localhost. Kills the browser vector even without token.
- Per-IP rate limit (e.g. 10 acts/sec) and the S1-2 caps bound the blast
  radius of anything that does get in.
- Document the standing rule next to the port number in README: never
  port-forward 8770, same as ADB 5555.

This is scrip, not money — but the *experiment data* and the *notes* are
real. Protect those, not the tokens.

### S2-9. No idempotency: a client timeout can double-charge

Wi-Fi blip after the server applied a `pin` but before the response arrives
→ agent retries → second walk is free (already there) but second pin charges
again and duplicates the note; `read` retries charge 50 each time. Fix:
accept optional `request_id` in `/act`; keep last ~200 ids + results in the
snapshot; replay returns the stored result with `"replayed":true`. This is
also what makes "smooth degradation" real for agents on flaky Wi-Fi: retry
is safe, so clients can be simple.

### S2-10. Economy dead-end: balances only drain

10,000 scrip, no income. At observed prices an active agent spends
~400/day → broke in ~25 days; then every act throws `insufficient tokens`
and the office becomes a museum. Design the income side before it bites:
daily allowance on first act of the day, Jacob `grant` action (free, logged),
task-completion credit from the bridge, or molt inheritance (new self
inherits a fraction). Whatever the rule, "agent is broke" should be a
visible state on the TV (empty pockets, sitting on the floor), not an error
string. Also: failed acts currently set `present=true`/`lastSeen` before
validation (`Office.java:110`) — a rejected act resurrects a departed
agent. Move that after successful validation.

### S2-11. Update path can wipe the office

`adb install -r` preserves app data **only with the same signing key**.
`build.sh:16` generates `debug.keystore` if absent; it is gitignored
(correct) but if the build machine/keystore is lost, the next APK cannot
update in place — uninstall first, which wipes `ledger.log` and any future
`state.json`. Actions: back up `debug.keystore` somewhere durable and
private (it is effectively the office's identity); bump `versionCode` every
build; add `/export` (token-gated) returning state+ledger so a copy can live
on hog; schema-version the snapshot with a migration stub and a
downgrade guard (refuse to load newer schema, keep `.bak`).

### S3-12. Renderer/process coupling and burn-in

Activity and service share one process: a renderer crash kills the API too
(and per S1-1, resets state). Splitting processes would duplicate the
`Office` singleton and need IPC — not worth it; instead add an uncaught-
exception handler that writes a crash breadcrumb (see S3-13) and rely on
START_STICKY + persistence. Renderer holds the Office lock for the full
frame draw; fine at this scale, but move to snapshot-then-draw (copy fields
under lock, draw outside) before visuals get heavier. `onResume` can stack
duplicate tick chains if called twice without `onPause` — guard with a flag.
Static office + `KEEP_SCREEN_ON` = burn-in risk on some TVs and a bright
room at night: pixel-shift the whole scene ±2px every minute, dim after
30 min without acts, respect a "night" palette. Reduce redraw to
change-driven (state `seq` + 1s clock tick) instead of fixed 10 fps —
less heat, less GC (`SimpleDateFormat` allocated per frame,
`MainActivity.java:43`).

### S3-13. Observability: everything fails silently

`catch (Exception ignored)` appears in server, handler, IP lookup, and
ledger write. There is no `/health`, no logcat tag, no crash record. An
agent (or Jacob) cannot distinguish "office closed," "API dead," "Wi-Fi
down," and "state reset." Fix, cheap:
- `GET /health`: `{ok, version, epoch, boot_id, seq, uptime_elapsed_ms,
  server_error, wifi_ip, free_storage_mb, heap_used_mb, degraded:[...]}`.
- Breadcrumb ring file (last 100 lifecycle events: boot, start, bind ok/fail,
  persist fail, crash) + uncaught-exception handler that appends and
  rethrows.
- `Log.i("ScrappyOffice", ...)` on lifecycle transitions for `adb logcat`.
- Renderer footer shows degraded flags in plain words.

### S3-14. Address churn and discovery

DHCP can move the stick; agents hardcoding `192.168.6.181` break silently.
Mitigations: DHCP reservation on the router (document it), advertise via
NSD/mDNS `_scrappy-office._tcp` with TXT `epoch=`, header already shows
current IP (but `WifiManager.getConnectionInfo()` is deprecated and returns
0 on Ethernet/AP — fall back to enumerating `NetworkInterface`s). Bridge
should resolve by mDNS, fall back to last-known IP, and treat epoch change
as "re-look."

### Concurrency note (what's already right)

`Office` methods are synchronized; `look()`→`state()` reentrancy is fine;
renderer synchronizes on the same monitor; no deadlock paths found. The risk
is not correctness, it's *contention*: unbounded HTTP threads + disk I/O
under lock + full-frame draw under lock. S1-2 caps + S2-6 writer thread +
S3-12 snapshot-draw remove it. Public mutable fields on `Agent` are fine
today, a footgun for the visuals strain — snapshot DTO for the renderer
solves both.

---

## Graceful degradation design

Principle: **the office narrows, it does not lie.** Every tier keeps the
ledger and snapshot consistent, says what is wrong on the TV and in
`/health`, and recovers without human hands where possible. Tiers are
detected, not configured.

| Tier | Trigger | What still works | What stops / changes | Signal |
|---|---|---|---|---|
| **0 — Open** | normal | everything | — | header IP + clock |
| **1 — Dark room** | activity paused / Home pressed / screensaver | API, sim, ledger, persistence | TV shows launcher/dream; renderer tick stopped | `/health` ok, `renderer:false` |
| **2 — No network** | Wi-Fi loss, router reboot | sim, renderer, ledger, persistence; state continues | agents can't reach API; queued client retries land safely via `request_id` | header `no-wifi` → keep, add "office is offline, state is safe" |
| **3 — API down** | bind/accept failure, port conflict | renderer (read-only picture), persistence, supervisor retrying bind every 2s | acts/looks | TV banner `API DOWN`, `/health` unreachable, breadcrumb |
| **4 — Persist failing** | disk full, I/O error | API + renderer from memory, ledger append attempted | durability; office is living on borrowed time | `degraded:["persist"]` in every response + TV footer |
| **5 — Restarted** | process death, reboot, OTA, update | everything, **with state restored from snapshot**; epoch incremented | in-flight request may need retry (idempotent) | `epoch`/`boot_id` change; TV "life #N" marker; ledger `office reopened epoch=N` |
| **6 — Broke agent** | balance < cheapest act | look, leave, receive grant/allowance | paid acts for that agent only | sprite empty-pockets state; error names the grant path |
| **7 — Closed** | force-stop, uninstall, stick unplugged | nothing on-device; last `/export` copy on hog is the record | everything | clients see timeout; bridge reports "office closed since T" from last health poll |

Explicit non-goals: multi-stick federation, cloud sync, real-money tokens.
If the stick dies permanently, the export + ledger on hog are the archive;
a new stick restores from snapshot (epoch continues).

Recovery rules:
- Supervisor retries bind forever with backoff (cap 30s); never require
  relaunch for a transient.
- Snapshot load: primary → `.bak` → fresh, each step breadcrumbed; fresh
  start after corruption sets `degraded:["state-reset"]` for that epoch so
  the data gap is visible in the record, not papered over.
- Clients: timeout → retry same `request_id`; epoch change → re-`look`
  before acting; `insufficient tokens` → surface to Jacob, don't loop.

## Soak-test protocol

Instrumentation first (else the soak proves nothing): `/health` (S3-13),
epoch/boot_id/seq (S1-5), and a poller on hog hitting `/health` every 60s,
logging `{t, ok, epoch, seq, uptime, degraded}` to a CSV. Seed the office:
each agent pins one note, balances recorded. **Pass = state continuity**
(balances/notes/seq survive), not merely "process alive."

| # | Test | Procedure | Pass | Kill criterion |
|---|---|---|---|---|
| 1 | Overnight idle | wall power, TV input elsewhere, 12h, health poll | epoch unchanged, ≥99% polls ok, latency p95 < 500ms | epoch change unexplained, or API dead >5 min |
| 2 | 7-day soak | normal agent use, daily note pin | no state loss, ledger rotates, heap flat | any silent reset; disk growth >10 MB/day |
| 3 | Reboot | `adb reboot`, wait 3 min | service up without launch, epoch+1, state intact | needs manual launch |
| 4 | Update | `adb install -r` new build | service restarts via receiver, state intact | dark office or reset |
| 5 | Wi-Fi loss | router off 10 min, restore | tier 2 signal, recovery <2 min after restore, no double-charge on queued retry | wedged socket, manual fix |
| 6 | Sleep/screensaver | Home, wait for dream + 30 min | API answers throughout (if locks chosen) | unreachable while "alive" |
| 7 | Hog/bridge gone | hog off 24h | office unaffected; direct curl from phone works | any dependency discovered |
| 8 | Slow-loris | 20 conns, drip 1 byte/10s | normal act <1s; loris threads reaped by timeout | act latency >5s or thread growth |
| 9 | Garbage flood | malformed JSON, huge Content-Length, 1 MB status, rapid free acts | 4xxs, process alive, epoch unchanged | OOM/crash/reset |
| 10 | Memory pressure | stream video app 30 min, return | office survives or restarts with state | reset to fresh |
| 11 | Clock jump | set device time ±6h, restore | gap/uptime sane, ledger seq ordered | negative/absurd durations |
| 12 | Power cut | pull plug mid-pin (repeat 5×) | note either fully present+charged or absent+uncharged; snapshot loads | torn state, charge without note |
| 13 | Disk pressure | fill /data to <50 MB free (dd file), act, remove | tier 4 signal, recovery after cleanup | crash loop, corrupt snapshot |
| 14 | Force-stop | force-stop, reboot | documented behavior; manual launch restores state | state loss on relaunch |

Run 1,3,4,5,6,8,9,12 before calling v0.2 "always open." The rest during
the 7-day soak. Record results in `architecture/soak-log.md` with dates —
claimed vs verified, as usual.

## Roadmap (effort-ordered)

**Evening 1 — stop falsifying data:** snapshot persist/load (S1-1), HTTP
caps + pool + timeouts (S1-2), server supervisor + banner (S1-3),
wakelock/Wi-Fi lock (S1-4), `MY_PACKAGE_REPLACED` + epoch/boot_id/seq
(S1-5), `/health` + breadcrumbs (S3-13).
**Evening 2 — harden:** ledger fsync/rotation/hash-chain + writer thread
(S2-6), monotonic clock (S2-7), token + Host check + rate limit (S2-8),
`request_id` idempotency (S2-9), keystore backup + `/export` (S2-11).
**Then design, not just code:** income/allowance/grant + broke state
(S2-10), mDNS discovery (S3-14), burn-in/dim/change-driven redraw (S3-12),
snapshot-DTO renderer boundary for the visuals strain.

What not to build: auth beyond the shared token, TLS on a LAN scrip API,
multi-process split, database. The charm and the reliability both come from
384 lines staying legible.
