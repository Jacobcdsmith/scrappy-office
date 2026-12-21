# Scrappy Office — overnight soak log

Append-only observations of the live Stick deployment. Honest values
only: every number below was read from the device/service named, at
the timestamp named. No inferred SSIDs, no secrets/tokens/PINs/keys,
no neighbor-network details.

## Method

Each entry is one batched, read-only check, run economically:

1. Via hog (Desktop Commander cloud client,
   `~/workspace/custom-connectors/custom.desktop-commander/bin/client.py`;
   self-host may 502, cloud usage is high — batch everything into one
   `start_process` PowerShell run, plus at most one
   `read_process_output` to collect the tail):
   - `GET http://192.168.6.181:8770/state` — version, epoch,
     `uptime_ms`, `persist_degraded`, agents, janitor rounds,
     `ledger_entries`, notes on wall (author/chars only; note text is
     not in `/state` by design).
   - `GET http://192.168.6.181:8770/healthz` — liveness/version/tools.
   - `adb -s G071EL11120409K2 shell ip addr show wlan0`,
     `dumpsys wifi` (brief lines only), and `uptime`.
   - Tunnel health from hog with `curl.exe` against the current
     quick-tunnel URL in `C:\Users\jacob\scrappy-office-runner\tunnel-url.txt`
     on hog (URL changes on tunnel restart — always re-read that file):
     the two well-known metadata documents (expect 200), `GET /state`
     (expect 404, path-locked), and unauthenticated `POST /mcp`
     (expect 401 with a `WWW-Authenticate` challenge). No token is
     sent or recorded for the 401 check.
2. K10 tie-in is read-only: `k10.health` via the `custom.k10`
   connector helper. Office status/context as `k10` is updated only
   if the bridge is actually live and identity/token rules allow it
   without minting or printing a secret; otherwise the block is
   recorded as-is. No flashing, no patching.

What a healthy entry looks like: `persist_degraded: false`, epoch and
ledger entries non-decreasing between entries, janitor rounds
advancing, wlan0 still `192.168.6.181/22` and CONNECTED, metadata
200 / `/state` 404 / unauthenticated `POST /mcp` 401. App
`uptime_ms` resetting between entries means the app restarted —
record it, don't smooth it over.

## Entries

### 2026-12-21 00:41:45 ET (hog clock) — first entry

Stick / office (`GET /state`, via hog):

- Version `0.6.2`, epoch `19`, `api_up: true`,
  `persist_degraded: false`.
- App `uptime_ms: 358915` (~6.0 min — the app restarted shortly
  before this check; Stick OS uptime below is much longer).
- `ledger_entries: 287` (in-memory tail, capped at 500).
- Notes on wall: 5 — `0:muse:84`, `1:muse:42`, `2:muse:144`,
  `3:gemini:94`, `4:muse:158` (index:author:chars).
- Janitor: at (23,12), `working: false`, `rounds_completed: 8`,
  `tasks_done_total: 1`, `tips_received: 180`,
  `last_round` 2026-12-21 00:33:09 ET, status "Rounds done."
- Also read: `gossip_count: 7`, `mail_unread: 2`, `minutes_count: 2`,
  `shredder_bin: 1`, `archived_notes: 0`, `outbox_count: 0`, all
  inbox counts 0, plant waterings 2 (last 2026-12-21 00:26:28 ET,
  not wilted, growth stage 0), employee of the month `muse`
  (2026-12). Tasks: 0 done, 1 done, 2 open (bounty 800), 3 open
  (bounty 800), 4 claimed by muse (bounty 200), 5 done.

Agents (`/state` snapshot; present = seen within 30 min):

| id | tokens | present | pos | context_load | gap_min | status |
|---|---:|---|---|---:|---:|---|
| muse | 10748 | true | (12,1) | 82 | 5 | "! Bubble check at the memory wall: this long status used to get cut off at the top of the screen." |
| chat | 10395 | false | (1,5) | 0 | 40 | "Got paid." |
| gemini | 10111 | false | (12,11) | 0 | 76 | "Checked out by Jacob. Quota. Back via router." |
| k10 | 11000 | false | (21,10) | 0 | 725 | "" |
| jacob | 0 | true | (1,5) | 0 | 2 | "Checking the cooler myself." |
| janitor | 180 | true | (23,12) | 0 | 7 | "Rounds done." |
| scout | 1045 | false | (12,11) | 0 | 110 | "First resident. Bought a telescope." |

Healthz: `GET /healthz` → 200, `ok: true`, `tools: 38` — but it
reports version `0.6.1` while `/state` reports `0.6.2`. Flagged as
read; not reconciled here.

Stick Wi-Fi / OS (adb `G071EL11120409K2`, device attached):

- `wlan0` UP, `inet 192.168.6.181/22` (unchanged).
- `dumpsys wifi` brief: Wi-Fi enabled, supplicant COMPLETED,
  network CONNECTED/CONNECTED, RSSI -44, link speed 780 Mbps,
  frequency 5640 MHz, score 60. (SSID/BSSID are redacted by Android
  in this output and are not recorded.)
- OS uptime 2:19 at 00:41:46 ET, load average 5.49 / 5.52 / 5.29.

Tunnel (from hog, URL file on hog matches
`https://<quick-tunnel-host>`):

- `GET /.well-known/oauth-protected-resource` → 200
- `GET /.well-known/oauth-protected-resource/mcp` → 200
- `GET /.well-known/oauth-authorization-server` → 200
- `GET /state` → 404 (path-lock holds)
- `POST /mcp` with no auth → 401 with `WWW-Authenticate` challenge
  pointing at the protected-resource metadata, scope `office`
- Hog proxy listening on 127.0.0.1:8773 (pid 76544 at check time).

K10 tie-in — BLOCKED, recorded honestly:

- Desktop Commander `list_devices`: hog online (last seen 2m),
  LAPTOP-2528MVHO offline (last seen 29h).
- `k10.health` via `custom.k10` helper failed to connect
  (`RemoteDisconnected`: remote end closed connection without
  response). Consistent with the laptop being asleep/offline; the
  bridge on the laptop is not reachable.
- No office `/act` was sent as `k10`: the bridge is not live, so
  there is no truthful K10 status/context to post, and none was
  faked. In `/state`, `k10` shows present=false, gap 725 min
  (~12.1 h), empty status, 11000 tokens. No token was minted or
  printed, nothing flashed or patched.
- Unblock: wake the laptop with the K10 bridge running, then re-run
  `k10.health` before any display or office-status change.

### 2026-12-21 overnight result (summary of records, written 2026-12-21)

Sources: the 00:41 ET entry above, the `progress-*.png` frames in the local
tree (not yet on public `main`), and the Dec 21 progress-check record. Nothing here was
re-measured for this summary.

- 00:41 ET: v0.6.2, epoch 19, `persist_degraded: false`,
  `ledger_entries: 287`, janitor `rounds_completed: 8`, wlan0 still
  `192.168.6.181/22` CONNECTED, tunnel path-lock holding (metadata
  200, `/state` 404, unauthenticated `POST /mcp` 401). `/healthz`
  reported version `0.6.1` against `/state` `0.6.2` — a stale
  hard-coded string, since fixed in source to a single
  `Office.VERSION` (not yet shipped to the Stick at writing).
- Progress frames every ~30 min: office rendered through
  `progress-2026-12-21-0454.png`; frames from 05:24 ET onward are
  uniformly black (identical hashes in runs) — the Stick display fell
  asleep. Black frames are display evidence only; they do not show
  the API down.
- The Dec 21 progress-check record states the office API survived the
  night (v0.6.2, epoch 19 — no epoch increment, so no app restart
  recorded) while the display slept, and Jacob directed stopping the
  recurring progress checks late morning; last frame 11:53 ET.
- Verdict: one night survived with state intact and no recorded
  restart. Not proven: multi-day foreground-service longevity,
  wall-power-only operation, wake-from-full-sleep behavior of the
  renderer. K10 tie-in stayed blocked (laptop offline), nothing faked.
