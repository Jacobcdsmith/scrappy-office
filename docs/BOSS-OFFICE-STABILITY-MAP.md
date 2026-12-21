# Boss's Office — stability map + revision plan

Date: 2026-12-20 night ET. Status: **audit only, no build until Jacob approves.**
Scope: companion on hog, phone APK, self-host Desktop Commander gateway,
ADB pairing, PIN/startup, DHCP addressing.
Redacted for public release 2026-12-21: LAN/tailnet addresses, tailnet
hostname, and local user/drive paths replaced with placeholders; the
findings and revision plan are unchanged.

## Plain verdict

Nothing mysterious failed. Three separate doors, three states:

1. **Companion (hog:8772) — built, never launched.** No process, no
   autostart task, no `residents.json`, no PIN hash yet. Manual startup is
   the single point of failure. This is the root cause of the white screen.
2. **Phone APK — installed and launched, but failure looks like blank white.**
   It has an error dialog for connection-refused, but no native loading/error
   surface, no watchdog, and several paths (dialog dismissed, activity
   recreated restoring the failed page, singleTask relaunch) strand it white
   with no visible recovery. Starting the companion alone may not recover an
   already-white instance; force-stop/reopen may be needed until APK v0.2.
3. **Self-host DC gateway (hog:8931 via Tailscale Serve) — crashed 22:32 ET,
   never restarted.** That is the recurring 502. Tailscale and Serve config
   are correct; nothing listens on 8931. Crash chain in
   `<local-drive>\<path>`: DC child `VirtualAlloc failed` →
   exit 0xC0000409 → supergateway `spawn UNKNOWN errno -4094`. A Chrome
   Application Error the same minute fits memory/commit exhaustion
   (not measured). The scheduled task recorded **success (result 0)** because
   PowerShell wrapping node exited 0, so restart-on-failure (5×/1 min) never
   fired. That wrapper exit-code hole is the stability bug.
   Cloud Desktop Commander fallback is alive (hog online) but warned 85% of
   monthly usage consumed — self-host matters.

Alive and fine: office gateway 8771 on hog, Stick office 8770, ADB server,
phone + Fire TV both `device` state, hog disk/boot healthy.

## Current-state map

| Piece | State tonight | Fragility |
|---|---|---|
| Companion `companion.py` | Deployed hog `<user-home>\<path>`, tests pass, **not running** | Manual PIN-env + terminal start; no task/log/watchdog; PIN check runs before socket, so missing PIN = no listener at all |
| APK `dev.jacobcdsmith.bossoffice` v0.1.0 | Installed, launched, white screen verified by screenshot | Hardcoded/stored `http://<lan-ip>:8772/`; white-on-white failure; error latch; restoreState of failed page; no retry on resume |
| Self-host gateway 8931 | **Down since 22:32**, Serve → 502 | Wrapper swallows exit code; log 24.2 MB/2h40m unbounded, full JSON-RPC payloads at info level |
| Cloud DC fallback | Hog online, laptop offline 28h | 85% monthly usage; cap risk returns if self-host stays down |
| ADB phone pairing | Paired + connected `<lan-ip>:33947`, duplicate mDNS transport also listed | Pairing persists; connect port/IP do not. Wireless debugging may turn off on reboot/network change |
| Hog address | Wi-Fi `<lan-ip>`, **DHCP enabled**, gateway <lan-ip> | Address can move; APK default + saved prefs then point at nothing (or wrong host) |
| Bridge/Tunnel tasks | Ready, not Running, restartCount=0, last result 0xFFFD0000 | Same autostart class of problem; detached node on 8787 alive but unsupervised |

## White-screen cause chain (exact)

1. Companion not listening on 8772 (never started; PIN gate precedes bind,
   `runner/companion.py:761-765`, missing/short PIN exits at `:130-143`).
2. APK loads `http://<lan-ip>:8772/`
   (`companion-apk/.../MainActivity.java:24,29-31,74`).
3. WebView/window are white with an 8-raw-pixel progress bar
   (`MainActivity.java:35-41`, light theme in manifest) — failure and blank
   app look identical until an error callback fires.
4. Connection-refused should show the dialog (`MainActivity.java:59-70`)
   fairly fast. **Indefinite white, no dialog** means one of: firewall/IP
   silently dropping (long TCP timeout, no watchdog in app); dialog dismissed
   leaving `errorShown=true` latched (`:27,60-68`); activity recreated and
   `restoreState()` restored the failed page without re-firing error
   (`:74,97-100`); unhandled HTTP/SSL/renderer error; singleTask relaunch
   foregrounding the existing white page (no `onResume`/`onNewIntent` retry).

Not the cause: cleartext (explicitly allowed, manifest), JavaScript or
cookies (companion needs neither; cookie handling is correct).

## Findings by area

### Companion / PIN / startup
- No Task Scheduler job, service, launcher, PID file, log file, or watchdog
  in the tree. `COMPANION.md` documents manual PowerShell only. Terminal
  close, reboot, Windows Update, bind conflict, or dismissed firewall prompt
  = silently down from the phone.
- Windows Firewall/private profile unaddressed in docs. A drop rule gives the
  longest white-screen branch.
- PIN semantics trap: once `.companion-auth.json` exists, env PIN is never
  re-verified (`companion.py:144`); changing env alone does not rotate.
  Docs tell Jacob to store plaintext PIN in persistent User env and never
  say remove it — defeats hash-at-rest. Corrupt auth JSON = treated as first
  start (silent reseed if env set, refuse if not); wrong-shape JSON passes
  startup then can crash login (`:147-151`).
- Security vs "holds keys": 4-char PIN minimum, 1s sleep but parallel
  attempts allowed, no per-IP throttle/lockout — brute-forceable on LAN, and
  success exposes key replacement, token minting, runner control, paid ticks.
  Cleartext HTTP for PIN/cookie/keys. Default bind `0.0.0.0` listens on LAN
  **and Tailscale/virtual adapters** — "LAN only" currently depends on
  firewall, not bind. Sessions never expire, PIN reset doesn't revoke them.
  `0600` claims don't hold on Windows; real protection is inherited ACLs.
- Handler robustness: no top-level exception boundary; malformed form fields
  kill the request thread → phone sees network error. Tick-once can orphan a
  paid tick after UI timeout.

### APK
- Only main-frame `onReceivedError` handled. Missing HTTP/SSL/renderer-gone
  handling, watchdog, blank-page detection, error-code display.
- `errorShown` latch, restoreState-of-failure, singleTask no-retry: three
  independent white-strand paths (above).
- Saved address overrides baked default forever, even after APK updates;
  validation accepts malformed/non-LAN URLs; long-press to change address is
  undiscoverable; no reset-to-default, no mDNS/hostname fallback.
- JavaScript + DOM storage enabled though companion needs neither; global
  cleartext; file/content access not explicitly disabled.
- `versionCode` fixed at 1; debug keystore signing — lose it and in-place
  update fails, uninstall wipes address+cookie. `allowBackup=false` is right.

### Self-host gateway 502
- Serve mapping correct (`<tailnet-host>` → `127.0.0.1:8931`,
  tailnet-only); backend dead. 502 = Serve reached, upstream refused.
  Not DNS, not credential, not tunnel.
- Root stability hole: `start-gateway.ps1` PowerShell wrapper exits 0 when
  node crashes → Task Scheduler success → restart policy never engages.
  Task is logon-trigger only, state Ready.
- Log unbounded + payload-verbose: 24.2 MB in 2h40m. Also a disk/privacy
  hygiene issue.
- Hygiene: `<local-drive>\<path>` open in Notepad since 20:03
  (content not read). Close it.

### ADB pairing persistence
- Pairing itself survives reboot/network/port changes until forgotten or
  authorizations revoked. **Connect port is ephemeral** — changes when
  wireless debugging/adbd restarts. Never hard-code pair or connect port.
- Wireless debugging enablement is separate from pairing and can turn off on
  reboot/untrusted network (pre-Android-17 behavior; version on the moto g
  power 2026 unconfirmed). Treat "paired" ≠ "connectable."
- Discovery: `adb mdns services` from hog; empty = multicast/isolation
  trouble or debugging off, not lost pairing. Duplicate transports tonight
  (direct + mDNS TLS) are harmless but targeting must be explicit.
- Known Motorola/Android 16 stale-mDNS duplicate-port bug exists; if
  discovery shows duplicates, use phone-displayed port or reboot before
  re-pairing. Re-pairing is last resort.

### DHCP / addressing
- Hog's LAN address is DHCP-assigned. Options ranked: **router DHCP reservation for hog's
  MAC** (best, zero-config on hog) > static IP on hog outside pool (works,
  conflict risk if wrong) > mDNS hostname fallback (multicast-dependent,
  never sole route to a key-holding service).
- Firewall shape: TCP 8772, Private profile only, RemoteAddress LocalSubnet;
  audit broader `python.exe` allow rules. Bind companion to hog's LAN IP
  specifically, verify LAN succeeds and tailnet address fails.
- Never Serve/Funnel 8772. Tailscale stays for separate non-key services.

### Windows autostart pattern (research)
- At-logon task is simplest; at-startup + run-whether-logged-on survives
  reboot-before-logon but adds stored-password risk. Jacob's call.
- Must set: ExecutionTimeLimit unlimited (default 72h kills permanent
  services), MultipleInstances=IgnoreNew, StartWhenAvailable, short network
  delay, full python path + WorkingDirectory + absolute log paths, `-u`
  unbuffered, rotating log.
- RestartOnFailure is finite and only fires on nonzero exit; hung-but-
  listening process needs a supervisor/health probe. Wrapper must propagate
  exit codes — tonight's gateway crash is the proof.
- Prove with: reboot test, kill-process test, task XML inspection.
  "Last Run Result 0" alone proves nothing about health.

## Revision plan (proposed order, nothing built)

**Phase 0 — Jacob decisions (no build):**
1. PIN: length/passphrase, and remove plaintext env after seeding.
2. Autostart level: at-logon vs at-startup for companion; same question for
   gateway/bridge tasks.
3. Router access for DHCP reservation of hog (its DHCP address).
4. Session policy: remember-this-phone persistent vs PIN every restart.

**Phase 1 — make failure visible (APK v0.2):**
Native dark loading/error view (teal `#0d2b33`), status + address + error
code, always-visible Retry / Change address / Reset to default. State
machine LOADING→LOADED|FAILED, 8–10s watchdog, bounded auto-retry
(5s/15s/30s), retry on resume/relaunch when FAILED, fresh load instead of
restoring failed state, HTTP/SSL/renderer error handling, address validation
(private-host warning), JS/DOM-storage off, scoped cleartext, version bump.

**Phase 2 — remove root cause (hog):**
DHCP reservation; companion launcher + scheduled task (unlimited runtime,
IgnoreNew, restart, rotating log, exit-code propagation); scoped firewall
rule; bind to LAN IP; `/healthz` probe; first-start seeding flow that
creates residents/PIN hash once. Same wrapper fix for DC gateway
(`exit $LASTEXITCODE` or in-script restart loop), log level warn + rotation.
Close api-key Notepad.

**Phase 3 — companion hardening:**
Auth-shape validation, per-IP login throttle/lockout, session expiry +
revoke-on-reset, login 303 redirect, handler exception boundary with
server-side log (no bodies/keys), tick timeout kill-or-detach with job ID,
Windows ACL verification instead of `0600` claims, docs corrected on PIN
rotation + env removal.

**Phase 4 — build discipline:**
Keystore backup outside repo, versionCode bump every build, SHA-256 recorded
per handoff, ADB tooling via mDNS discovery with explicit device targeting.

## Acceptance tests for the revision

- Companion stopped → phone shows named error + Retry within ~10s, never
  indefinite white.
- Start companion → Retry or reopening app recovers, no force-stop.
- Dismiss error UI → still recoverable. Kill/recreate activity on failed
  page → fresh attempt. Wrong IP → timeout message distinct from refused.
- Hog reboot → companion + gateway return without terminal; kill either
  process → supervisor restarts it; task XML shows no 72h limit.
- LAN phone reaches 8772; hog tailnet address does not. PIN reset → old
  sessions rejected. Gateway crash → task records failure and restarts;
  self-host list-tools green, cloud cap pressure off.

## Sources (research lane)

- Android ADB / wireless debugging: developer.android.com/tools/adb.html;
  ADB Wi-Fi 2.0 post; issuetracker.google.com/issues/516493680
- WebViewClient / network security config: developer.android.com reference
  + privacy-and-security/security-config
- Task Scheduler settings: learn.microsoft.com TaskSettings /
  ExecutionTimeLimit
- Tailscale Serve 502 behavior: brewedbits.dev Serve/Funnel guide
