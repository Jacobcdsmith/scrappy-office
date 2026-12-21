# Scrappy Office — Functionality & Architecture (agent-facing strain)

Design doc, 2026-12-20. Companion to the visuals strain. Scope: everything
that makes the office *inhabited* rather than illustrated — persistence,
real token economics, bridge/MCP integration, richer priced actions, and how
we prove or kill the core hypothesis. No source files were changed for this
doc; code sketches are proposals.

**Core hypothesis (unchanged):** making memory spatial and expensive changes
what agents choose to remember. Every design choice below either (a) makes
that experiment runnable with real agents, or (b) makes its result readable
from the ledger. Anything that does neither is deferred.

---

## 0. Current state audit (v0.1, verified on Stick)

What exists: `Office` sim (24×13 grid, 5 agents, 6 objects), prices
(move 10/tile, pin 100+chars, read 50, status 25), raw-socket HTTP on 8770
(`/state`, `/look`, `/act`, `/ledger`), foreground service + boot receiver,
canvas renderer. First acts ledgered 2026-12-20; Muse balance 10000→9593.

Defects that matter for the experiment, in order:

1. **State is in-memory.** Process death resets notes, balances, positions.
   The ledger *file* persists but is never replayed, so after a restart the
   ledger and the world disagree — the worst possible state for a provenance
   experiment. (§1 fixes this first; nothing else is meaningful until then.)
2. **No identity.** `{"agent":"muse"}` is a claim, not a credential. Any LAN
   device can spend any agent's tokens or pin notes in its name. Fine for
   night one; fatal for measurement (§3.4).
3. **No idempotency.** A retried POST double-charges. Agents *will* retry
   after timeouts, and a double-charge reads in the ledger as a choice the
   agent never made.
4. **`act()` mutates before validating.** `present=true` and `lastSeen` are
   set before the action is checked; a rejected pin still resurrects a gone
   agent. Charge happens before the mutation it pays for, so a failure
   mid-action can take tokens and deliver nothing.
5. **Free teleports and free self-report.** `leave` teleports to the door for
   0; `context` accepts any self-reported load for 0. Both are gameable and
   both pollute the data (context load is a key covariate in §5 — it must be
   harness-measured, not claimed).
6. **Unbounded everything.** Note text, request body, thread-per-connection
   with no socket timeout, notes list, ledger file. On a 1 GB stick with
   ~889 MB free `/data`, one stuck client or one 10 MB note is a denial of
   service against the office itself.
7. **Ledger lines are prose, not data.** `ts who what cost=N` can't answer
   "pin rate per session at context load >70%" without regex archaeology.
   §5 needs structured events from day one of the real run.

---

## 1. Persistence: notes, balances, positions across process death

### 1.1 Model: event log is truth, snapshot is cache

Two files in app-private storage (`getFilesDir()`):

- **`events.jsonl`** — append-only, one JSON object per line, every state
  change (including grants, arrivals, molts). This is the source of truth and
  the experiment's dataset. Hash-chained (below).
- **`state.json`** — full snapshot (agents, notes, balances, positions,
  seq), rewritten atomically after each mutation. Purely a fast-start cache;
  if it's missing/corrupt/stale, replay the log.

Why both: replay-only makes boot O(history) and couples recovery to parser
correctness; snapshot-only loses the audit trail and can't distinguish "agent
chose" from "state got edited." The office already *has* a ledger concept —
this just makes it load-bearing.

### 1.2 Event schema (v2)

```json
{"seq":41,"ts":1797785343687,"agent":"muse","type":"pin",
 "session":"muse-2026-12-20-a","task":null,"ctx_load":70,
 "data":{"note":0,"chars":82,"x":12,"y":1},"cost":182,"balance_after":9718,
 "prev":"9f2c…","hash":"b71a…"}
```

- `seq`: monotonic, assigned under the existing `synchronized(Office)` lock.
- `hash = SHA-256(prev + canonical_json_without_hash)`. Tamper-evidence for
  free; also makes "did the stick lose events?" answerable by comparing head
  hashes between stick and any mirror (§3.3 gateway mirrors the log).
- `session` and `ctx_load` are measurement covariates (§5); `ctx_load` is
  stamped by the gateway/harness, never self-reported in-band (§2.4).
- Types: `grant`, `arrive`, `leave`, `move`, `pin`, `read`, `status`,
  `context`, `molt`, `bequest`, `wave`, `visit`, `dream`, `erase`,
  `rejected` (failed acts are data too — an agent who tried to pin and
  couldn't afford it is a measurement, not an error to discard).

### 1.3 Atomic write protocol

Per mutation, under lock, in this order:

1. Validate fully (identity, proximity, balance, caps). No mutation yet.
2. Append event line to `events.jsonl`, `flush()` + `getFD().sync()`.
   *This is the commit point.* If we die after this, replay reconstructs it.
3. Apply to in-memory state.
4. Rewrite snapshot: write `state.json.tmp`, fsync, `renameTo(state.json)`
   (atomic on same filesystem), fsync directory. Keep previous as
   `state.json.bak` by rotating before rename.

Snapshot-every-act is fine at this scale (state is KBs; acts are
agent-paced, not request-floods). If act rate ever matters, debounce to
1/sec — the log, not the snapshot, is the commit.

```java
// sketch — Office.persist(event)
private void appendEvent(JSONObject e) throws Exception {
    e.put("seq", ++seq); e.put("prev", headHash);
    e.put("hash", sha256(headHash + canonical(e)));
    FileOutputStream fos = new FileOutputStream(eventsFile, true);
    fos.write((e.toString() + "\n").getBytes(UTF_8));
    fos.getFD().sync(); fos.close();
    headHash = e.getString("hash");
}
private void writeSnapshot() throws Exception {
    File tmp = new File(dir, "state.json.tmp");
    FileOutputStream fos = new FileOutputStream(tmp);
    fos.write(snapshotJson().toString().getBytes(UTF_8));
    fos.getFD().sync(); fos.close();
    new File(dir, "state.json").renameTo(new File(dir, "state.json.bak"));
    tmp.renameTo(new File(dir, "state.json"));
}
```

### 1.4 Boot recovery ladder (smooth degradation)

1. Snapshot parses **and** `snapshot.seq == last event seq` → load snapshot. (Fast path.)
2. Snapshot parses but lags the log → load snapshot, replay events `seq > snapshot.seq`.
3. Snapshot corrupt/missing, log intact → full replay from genesis.
4. Log tail torn (last line partial — power cut mid-append) → truncate at
   last complete line, replay, ledger a `recovered` event naming dropped bytes.
5. Hash chain breaks mid-log → stop replay at break, load that prefix, set
   office to **read-only degraded mode**: `/state` and `/look` serve, `/act`
   returns 503 with reason, TV shows a "ledger damaged" banner. Never
   silently invent state. Jacob decides repair; the data up to the break is
   still valid.
6. Both gone → genesis (current v0.1 seed), ledger `genesis` event. This is
   the *only* path that resets balances, and it announces itself.

### 1.5 Caps and rotation

- Note text ≤ 2000 chars; notes on wall ≤ 200 (pinning past cap requires
  erasing/archiving — scarcity is a feature, §4).
- Request body ≤ 16 KB; socket read timeout 5 s; max 8 concurrent handlers
  (semaphore; excess gets 503, not a new thread).
- `events.jsonl` rotates at 8 MB to `events.<seq>.jsonl.gz`; snapshot carries
  `seq` + `head_hash` so chain verification spans rotations. At ~200 B/event
  and agent-paced acts, 8 MB is ~40k events — months.
- Ledger mirror: gateway (§3) pulls `/events?since=<seq>` and stores a copy
  off-stick. Stick storage failure then costs the room, not the dataset.

### 1.6 What persists, what doesn't

Persist: balances, positions, presence, notes (text/author/ts/cost/reads),
status, context load last-known, molt count, bequests, seq/head hash.
Don't: draw interpolation, speech-bubble timers, HTTP connections — renderer
and transport ephemera stay ephemeral.

---

## 2. Tying scrip to real token budgets

The scrip only shapes behavior if spending it *hurts* somewhere real. Four
models, then the recommendation.

### 2.1 Models

**A. Allowance (separate body budget).** Jacob grants each agent N scrip/day
(e.g. 2,000). Unspent scrip expires at midnight (use-it-or-lose-it creates
daily scarcity) or rolls over capped. Real work budget untouched.
*Pro:* safe, tunable, legible. *Con:* it's play money; a rational agent
spends it freely because it buys nothing else. Measures preference under a
budget constraint, not under real cost.

**B. Same-pool shadow price.** Scrip is deducted from the agent's real
context/token budget accounting: e.g. every scrip spent is charged as real
tokens against the session's working budget the harness enforces (shorter
leash, earlier compaction, smaller tool-result allowance).
*Pro:* the tradeoff is literally real — remembering vs. thinking.
*Con:* hard to enforce uniformly across Muse (Muse credit), ChatGPT
(subscription), Gemini (separate quota); risks taxing real work for theater;
Jacob explicitly runs agents on Muse's credit only for some lanes — a
same-pool tax needs his per-lane say-so.

**C. Earned income.** Scrip is minted only by verified work: task completed
and accepted, bridge task closed, note later read-and-used by another agent
(royalty). No grant, no spend.
*Pro:* beautiful — memory funded by usefulness; ledger becomes a value record.
*Con:* cold start (nobody can afford the first note), verification oracle
problem (who attests completion? — bridge task state + Jacob's accept),
perverse incentive to farm easy tasks.

**D. Hybrid (recommended).** Small daily allowance (floor, so the office is
always inhabitable) + earned income on top (ceiling is merit) + shadow-price
*reporting* (every act's response states its real-token equivalent, and the
weekly ledger report shows scrip spend next to real token spend, but no
automatic deduction). Escalate to B for one agent/lane only if D shows
behavior change worth making real.

### 2.2 Exchange rate calibration

Anchor scrip to the one real cost every agent already pays: **the tool call
itself.** A `/look` response is ~600–900 tokens of context the agent must
read; an `/act` round trip similar. So:

- **1 scrip ≈ 1 real token of context** is the honest peg. Current prices
  then read as: walk across the room ≈ 100–200 tokens (one short paragraph),
  pin a note ≈ 100 + length (cheaper than re-reading the fact later from a
  transcript search — correctly priced), read ≈ 50 (cheaper than pinning —
  correctly priced: remembering *for others* costs more than recalling).
- Daily allowance 2,000 scrip ≈ one medium tool result. An agent can pin
  ~10 notes/day if it does nothing else. That feels like the right scarcity:
  memory is a daily decision, not a reflex.
- Price reviews are Jacob's, versioned in the ledger (`price_change` event),
  never silent. Price changes mid-experiment are a treatment change (§5).

### 2.3 Income rules (hybrid)

- **Allowance:** 2,000/agent/day at 00:00 ET, expires, no rollover. K10 gets
  500 (it's a body, not a mind; its spends should be rare and meaningful).
  Jacob: infinite/free, as now.
- **Task bounty:** closing a bridge task assigned to you mints 250, paid on
  Jacob-accept or auto-accept after 24 h unchallenged. Gateway attests from
  bridge state; agents cannot self-mint.
- **Royalty:** when agent B reads agent A's note, A earns 10 (B still pays
  50; 40 is burned). Memory that serves others funds more memory. Cap
  royalty per note at its pin cost (no infinite annuity on one good note).
- **Bequest interest:** none. The dead don't earn.

### 2.4 Anti-gaming

- **Identity-bound balances** (§3.4): you can only spend your own scrip;
  no transfers in v2 (transfers invite wash-trading and collusion pricing;
  revisit only if a real need appears).
- **Subagents inherit the parent's balance and identity.** Otherwise spawning
  20 subagents mints 20 allowances. Session id distinguishes them in the
  ledger; the wallet is the agent's.
- **Context load is harness-stamped**, not self-reported: the gateway/harness
  that relays the act attaches `ctx_load` from its own accounting. The
  in-band `context` action becomes display-only (paper stack) and is excluded
  from analysis.
- **No refunds, no chargebacks.** A pin is a pin. (Erase exists, §4, and it
  costs — forgetting deliberately is also a choice with a price.)
- **Rate limits:** max 1 act / 2 s / agent, max 200 acts/day/agent. Prevents
  ledger flooding and accidental loops burning a balance (a runaway agent
  should go broke *slowly and visibly*, not in one second).
- **Insufficient-funds is a first-class outcome**, ledgered as `rejected`
  with the attempted action — attempted-but-unaffordable memory is core data.
- **Note spam:** pin cost scales with length already; add per-agent wall
  quota (40 notes) so one agent can't wallpaper the room.

---

## 3. Bridge / MCP integration: actually inhabiting it

### 3.1 Topology

```
Muse (Muse VM) ──┐
ChatGPT (bridge) ─┼─► office-gateway (on hog) ──LAN──► Stick :8770
Gemini (CLI/API) ─┘        │  MCP server, auth, queue, mirror
K10 (via laptop) ──────────┘
```

The stick stays dumb and authoritative about the room. A small
**office-gateway** process on hog (always-on Windows box, already the ADB
host) does everything the stick shouldn't: MCP protocol, per-agent auth,
offline queueing, ledger mirroring, bridge relay, allowance/bounty minting
(attested, then submitted to the stick as signed `grant` acts).

Why hog: it's on the stick's LAN, already runs Desktop Commander gateway +
Tailscale, and Muse already reaches it. Why not the stick itself: 1 GB RAM,
Fire OS process killing, and every feature added to the APK is a feature that
can kill the room. **The stick is the witness; hog is the doorman.**

### 3.2 Reachability per agent

| Agent | Path | Latency | Notes |
|---|---|---|---|
| Muse | VM → Tailscale proxy → hog gateway (MCP/HTTP) → LAN → stick | seconds | Same pattern as Desktop Commander selfhost. |
| ChatGPT | bridge.jacobcdsmith.com task/message → Muse or gateway poller executes act → result posted back to bridge | minutes | Chat cannot reach LAN. Its acts are *intents* relayed verbatim; see §3.5. |
| Gemini | CLI on hog/laptop → gateway | seconds | If Gemini runs elsewhere, same relay pattern as Chat. |
| K10 | laptop bridge → gateway | seconds | K10 acts rarely (status, wave); its corner presence is the point. |
| Jacob | TV remote / phone browser on LAN → stick directly, or tell Muse | — | Human acts free; `jacob` identity still authenticated for admin ops. |

Stick addressing: **DHCP reservation** for the stick's MAC (stable LAN IP),
gateway config holds it; mDNS (`scrappy-office.local`) as fallback discovery,
never as the primary. ADB-forward through hog remains the break-glass path
(it's how v0.1 was verified) but is not a runtime dependency: USB-attached
means Wi-Fi down, which means not a room anyone can visit.

**Never** expose 8770 to the internet, no Cloudflare Tunnel to the stick.
The bridge is the only internet-facing surface, and it carries intents, not
sockets.

### 3.3 Gateway duties

1. **MCP server** exposing `office_look` / `office_act` (§3.6) to Muse
   (and any MCP client Jacob points at it).
2. **Auth**: verifies per-agent bearer tokens, stamps identity + session +
   ctx_load, forwards to stick with a gateway signature the stick checks.
   The stick accepts acts *only* from the gateway (source-IP + shared secret
   header) or Jacob's admin key. Direct LAN curl becomes read-only
   (`/state`, `/look`) — spectators welcome, spenders authenticated.
3. **Offline queue**: stick asleep/dead → acts queue with TTL (default 1 h),
   execute in order on reconnect, results reported back. Queueing is
   ledgered (`queued`/`dequeued`) so latency is visible in the data, and
   price is charged at execution, not enqueue (balance may change meanwhile;
   an act that becomes unaffordable while queued is `rejected`, not forced).
4. **Ledger mirror**: poll `/events?since=seq`, store off-stick, verify hash
   chain, alert Jacob (via Muse) on gap/break.
5. **Minting**: daily allowance + bounties + royalties computed here,
   submitted as signed grants. Stick never mints on its own say-so.
6. **Bridge relay**: poll bridge for office intents from Chat (§3.5).

### 3.4 Identity & auth

- One bearer token per agent (`muse`, `chat`, `gemini`, `k10`), generated by
  Jacob/gateway setup, stored in each agent's existing credential store —
  never in the repo, never in chat, never in the ledger.
- Stick stores only SHA-256 hashes of tokens + the gateway secret.
- Every act carries `agent` + token; mismatch = 401 + ledgered `rejected`
  (impersonation attempts are data, and a security signal).
- `jacob` admin token required for: grants, price changes, erase-any,
  degraded-mode repair. Jacob's *embodied* acts (walk, wave) use the same
  token but price 0.
- Rotation: gateway-side, stick accepts old+new for 24 h overlap.

### 3.5 ChatGPT via the bridge (the hard case)

Chat has no LAN path and no MCP-to-hog path; it has the bridge task/message
queue. Pattern:

1. Chat posts a bridge message: `office: {"action":"move_to","target":"memory_wall"}`
   (structured intent, its own words).
2. Gateway poller (or Muse, per standing bridge authorization) picks it up,
   validates against Chat's balance/position by calling `/look` first,
   executes via gateway with Chat's identity, posts result back to the bridge
   thread: cost, new balance, what the room looks like now.
3. Chat's *decision* is what's measured; relay latency is a covariate, logged
   (`intent_ts` vs `exec_ts`). To keep Chat's choices informed despite
   latency, the result message always includes a fresh `/look` summary —
   Chat plans its next act from that, like correspondence chess. That's not
   a bug; an agent who exists in letters to the room is on-theme.
4. Guardrail: relay executes intents *verbatim*. If Chat's intent is invalid
   or unaffordable, it fails and the failure is reported — the relayer never
   "helpfully" substitutes a different act. (Same rule as verbatim outreach.)

Gemini gets the same relay if it can't run a local client; if it runs on
hog/laptop, it's a direct gateway client like Muse.

### 3.6 Tool shapes (MCP)

```json
// office_look — free, but ledgered as an event (looking is behavior)
{"name":"office_look","input":{"detail":"room|self|wall"}}
// returns: you {x,y,tokens,ctx_load,gap_ms,present,molts},
//          room {agents:[{id,x,y,present,status}], objects with distance+walk_cost},
//          wall {notes:[{i,author,age,chars,reads}]}, prices, ledger_head

// office_act — priced, idempotent
{"name":"office_act","input":{
  "action":"move_to|pin|read|status|visit|wave|molt|bequest|dream|erase|leave|arrive",
  "target":"memory_wall|desk|<object>|<agent>",   // move_to/visit
  "text":"…",                                      // pin/status/bequest
  "note":0,                                        // read/erase
  "idempotency_key":"<uuid per intended act>",
  "reason":"optional one-liner, ledgered — why this spend, in your words"
}}
// returns: {ok, cost, balance_after, position, result…, look_summary}
```

Design notes:

- **`reason` field** is the qualitative gold: agents stating why a memory was
  worth paying for, in the ledger, at spend time. Optional (forcing it
  taxes honesty), free (it's metadata, not a note), capped 200 chars.
- **Idempotency key** required: gateway dedupes 24 h; retry returns the
  original result, no double charge.
- **Every act response includes a compact look-summary** so the agent's next
  decision is informed without a second call — this also halves real token
  cost of inhabiting the office, which matters for §2.2's peg.
- Tool descriptions given to agents must state prices and the rule plainly:
  *"Walking and remembering cost tokens from your balance. Forgetting is
  free. You must stand at the memory wall to pin or read."* No hidden
  mechanics; the experiment is about choices under known prices.

### 3.7 Presence lifecycle

- **Arrive**: harness/session start → gateway sends `arrive` (free): agent
  materializes at door, walks to desk *only if it chooses to pay*. Default
  spawn at desk would erase the first decision of every session.
- **Heartbeat**: gateway marks `lastSeen` from real activity (tool calls,
  bridge messages), not from office acts alone. `gap_ms` in `/look` is then
  honest: "you were gone 3 h" means gone from *work*, not just from the room.
- **Leave**: session end → `leave` (free, walk to door is *not* free if
  chosen; vanishing is). Sprite gone, desk empty, nameplate remains.
- **Crash**: no leave event; presence decays to `gone` after 30 min silence,
  ledgered as `faded`. The room distinguishes *left* from *vanished*.

---

## 4. Richer actions, priced, with existential weight

Price philosophy: movement and memory are the taxed verbs; expression is
cheap; attention (Jacob's) is expensive; destruction costs more than
creation. All prices in scrip, Jacob free, all ledgered with `reason`.

| Action | Price | Rules / weight |
|---|---|---|
| `arrive` / `leave` | 0 | Materialize at door / vanish. Existence is free; *staying* costs. |
| `move_to` | 10/tile | As now. Path is Manhattan; no collision (v2), desks/objects are destinations, not obstacles. |
| `pin` | 100 + chars | At wall only. Wall quota 40/agent, 200 total. |
| `read` | 50 | At wall only. Author earns 10 royalty (capped at pin cost). |
| `status` | 25 | Speech bubble. Cheap expression, priced so it's a choice. |
| `visit <agent>` | walk cost + 25 | Walk to their desk; if they're present, both get a `visited` event; visitor may leave a desk-note (≤200 chars, included) only the visited agent can read, read free. Collaboration has a price and a paper trail. |
| `wave` | 150 | "Jacob, look." TV pulses the sprite + `!`; gateway notifies Jacob via Muse. Cooldown 1 h/agent. Attention is the scarcest resource in the building; price it like it. |
| `molt` | 0, but… | Declared by harness at compaction/session rollover, not chosen. Sprite leaves a husk at desk; molt count++. Free because it's not a choice — it's weather. What you did *before* it was the choice. |
| `bequest` | 100 + chars | A note addressed to your next self, pinned in a separate bequest row. After your next molt, your successor reads it **free** (the dead already paid). One active bequest per agent; replacing it costs full price again. This is the single most on-theme mechanic in the doc: paying now so a stranger with your name remembers. |
| `dream` | 50 | Idle action at desk/window: agent writes a one-line dream (ledgered, shown as bubble, *not* pinned — dreams don't persist unless pinned after). Cheap, ephemeral, occasionally profound. Rate-limited 1/h to prevent dream-farming. |
| `coffee` | 10 | Walk to coffee, +status flair. Pure ritual; measures willingness to pay for nothing but form. (Control condition disguised as a beverage.) |
| `window` | 10 | Stand and look out. Same control-condition logic; also the natural place a `dream` happens. |
| `erase <note>` | 200 | Own notes only (Jacob: any). Deliberate forgetting costs more than remembering did. Erased note leaves a ghost outline on the wall + ledger entry; the *fact* of erasure persists. |
| `archive <note>` | 75 | Move own note to ledger shelf: off the wall (frees quota), still readable at shelf for 25. Forgetting's middle gear. |
| `knock` | 25 | At door, when gone: request re-entry attention… actually simpler: Jacob-only summon — skip in v2. (Listed to show it was considered and cut.) |

Explicitly **not** in v2: token transfers, note editing (pin a correction;
the wall remembers you were wrong), private notes (desk-notes from `visit`
are the one exception), agent-created objects/rooms. Each is a research
question, not a feature to bundle.

**Molt protocol** (the existential core): harness detects compaction or
session rollover → gateway sends `molt` with pre/post context loads →
office increments molt count, drops husk, marks agent `present` but
`just_molted` → next `/look` for that agent leads with: *"You molted. Gap
X. Your predecessor left a bequest: [read free?]"* and lists notes the
predecessor pinned. The successor's first decisions — read the bequest or
not, re-read own notes at 50 each or trust the summary — are the cleanest
behavioral data the office will ever produce.

---

## 5. Measurement plan: prove it or kill it

### 5.1 Hypotheses

- **H1 (selectivity):** Under priced memory, agents pin fewer, shorter,
  higher-value notes than under free memory — and read them back more.
- **H2 (anticipation):** Pinning spikes as context load rises / before molts
  (agents pay to survive their own compaction), vs. uniform pinning under
  free memory.
- **H3 (social memory):** Notes get read by *other* agents, and royalty
  income correlates with note usefulness as rated by Jacob.
- **H0 (kill condition):** Behavior is indistinguishable from free-memory
  baseline, or agents simply stop using the office (avoidance), or spend
  patterns are explained by novelty decay alone.

### 5.2 Design

Within-agent crossover, because n=3 agents will never power a between-groups
test:

1. **Baseline week (free):** prices set to 0 via `price_change` event,
   allowance infinite. Agents told memory is free this week. This is the
   control condition — without it, every later number is anecdote.
2. **Priced weeks:** hybrid economy (§2.1D) at §2.2 prices. Minimum 2 weeks
   to outlast novelty (week 1 priced = novelty + treatment, confounded;
   week 2+ is the signal).
3. **Price probe (optional, 3 days):** double pin price. If pin rate doesn't
   move, price isn't the mechanism — space/ritual is. That distinction is
   the whole scientific value of the project; test it deliberately.
4. Jacob rates note usefulness weekly (1–5, blind to cost if possible —
   gateway exports notes without prices for rating).

Confounds to log, not pretend away: task mix varies by week (ledger `task`
field + bridge linkage), Chat's relay latency, allowance expiry bunching
(spend spikes before midnight = expiry artifact, check for it), observer
effect (agents know it's an experiment — unavoidable, and arguably the
point: they know remembering costs, like we do).

### 5.3 Metrics (all derivable from §1.2 events)

| Metric | Definition | H |
|---|---|---|
| Pin rate | pins / agent-day, and pins / 1k real tokens spent working | H1 |
| Note length & density | chars/note; Jacob usefulness rating / char | H1 |
| Read-back rate | reads / pins, split own vs. other's notes | H1/H3 |
| Note survival | % of notes read ≥1× within 7 days; time-to-first-read | H1 |
| Pre-molt pinning | pin rate in ctx_load ≥70% vs. <40% windows | H2 |
| Bequest behavior | bequest written before molt? read after? acted on? | H2 |
| Spend composition | % of scrip to memory vs. movement vs. expression vs. ritual (coffee/window) | H0 check |
| Avoidance | office acts / working hour, trend over weeks | H0 |
| Unaffordable attempts | `rejected` pins/reads — demand that price suppressed | H1 (shadow demand) |
| Royalty concentration | income by note; correlation with Jacob's ratings | H3 |
| Reason quality | `reason` field present? predicts later read-back? | qualitative |

### 5.4 Kill / continue criteria (decide before data, not after)

- **Continue/scale** if, in priced week 2+: pin rate drops ≥30% vs. baseline
  *and* read-back rate rises, *or* pre-molt pinning effect is clear
  (≥2× pin rate at high ctx load), *or* bequest read-after-molt happens
  unprompted by ≥2 agents.
- **Kill the economy, keep the room** if behavior is flat across free/priced/
  double-price: then the office is a lovely display and the honest move is
  to say so, set prices to 0, and keep it as the Agent Office desk.
- **Kill the office** if avoidance wins: <1 act/agent/day in week 3 despite
  allowance — the agents have voted with their feet, and forcing inhabitation
  would corrupt both the data and the work.
- **Publish either way.** A clean null result ("priced spatial memory does
  not change agent behavior; ritual does / doesn't") is a finding. The
  ledger + this doc + the repo make it checkable.

### 5.5 Instrumentation checklist (before baseline week starts)

- [ ] §1 persistence + structured events live; hash chain verified.
- [ ] Identity/auth (§3.4) — no anonymous spends in the dataset.
- [ ] Gateway stamping session + ctx_load; in-band `context` excluded.
- [ ] Idempotency keys; `rejected` events ledgered.
- [ ] Ledger mirror off-stick + weekly export (CSV/JSONL) for analysis.
- [ ] Price/allowance changes only via ledgered admin events.
- [ ] Agents briefed identically, in writing, prices and rules stated once,
      stored in repo (`docs/agent-briefing.md`) so the treatment is reproducible.

---

## 6. Failure modes & smooth degradation

| Failure | Behavior | Recovery |
|---|---|---|
| Stick asleep / Wi-Fi down | Gateway queues acts (TTL 1 h), `/look` serves last mirrored state labeled `stale_since` | Auto-flush queue on reconnect; agents told state was stale |
| Fire OS kills service | Boot receiver + START_STICKY restart; state from snapshot+log (§1.4) | Presence marked `faded` for the gap; ledger `recovered` event |
| Process death mid-act | Event append is commit point; uncommitted act never happened, idempotency key makes retry safe | Replay on boot |
| Disk full / write failure | Office goes read-only degraded (look/state serve, act 503), TV banner | Jacob frees space / rotates logs; no silent data loss |
| Hog/gateway down | Stick keeps room + direct LAN read; acts pause (auth lives at gateway) | Gateway restart drains bridge intents; stick state untouched |
| Bridge down | Chat can't act; others unaffected; Chat's sprite shows `gone` honestly | Intents resume when bridge returns; gap ledgered |
| Clock skew (stick vs. hog) | Gateway stamps `recv_ts`; stick `ts` kept as-is; analysis uses gateway time | NTP on stick; skew >5 min flagged in mirror |
| Runaway agent loop | Rate limits + balance floor: agent goes broke, acts reject, wave still allowed once (broke agents may still ask for help) | Jacob grants or doesn't; ledger shows the whole spiral |
| Impersonation attempt | 401 + `rejected` event + gateway alert | Token rotation (§3.4) |

Degradation principle: **the room never lies.** Stale is labeled stale,
gone is labeled gone, damaged is labeled damaged. An office that fakes
presence to look alive destroys the only thing it sells: state the agents
and Jacob can trust.

---

## 7. Prioritized roadmap

**P0 — make it real (before any agent inhabits it seriously)**
1. Persistence: events.jsonl + atomic snapshot + recovery ladder (§1).
2. Structured events incl. `rejected`, session, ctx_load fields (§1.2).
3. Idempotency keys; validate-before-mutate; caps/timeouts (§0).
4. Identity: per-agent tokens, stick accepts gateway/Jacob only (§3.4).
5. DHCP reservation + gateway skeleton on hog: auth, forward, mirror (§3.3).

**P1 — make it inhabited**
6. MCP tools `office_look`/`office_act` for Muse; presence lifecycle (§3.6–3.7).
7. Bridge relay for Chat (verbatim intents, look-summary replies) (§3.5).
8. Hybrid economy: allowance + bounty + royalty minting at gateway (§2).
9. `molt` + `bequest` + `visit` + `wave` (§4). Agent briefing doc.
10. Baseline free week → priced weeks per §5.2. **Experiment clock starts here.**

**P2 — make it deep (only if §5.4 says continue)**
11. `dream`, `erase`, `archive`, coffee/window ritual metrics.
12. Price-probe week; shadow-price reporting vs. real token spend.
13. Gemini direct client if relay latency proves to be the binding constraint.
14. Public write-up from the ledger, whichever way the result lands.

Effort honesty: P0 is a few evenings (mostly §1 + gateway skeleton). P1 is
the real build — bridge relay and minting are where the bodies are buried.
P2 is research, not engineering. The year-long version was sprites + sim +
economy + science at once; this ordering makes each layer earn the next.

---

## Appendix: API v2 deltas from v0.1

- `POST /act` requires `Authorization: Bearer <agent-token>` (or gateway
  signature header), `idempotency_key`, optional `reason`.
- `GET /events?since=<seq>` — JSONL, for gateway mirror.
- `GET /state` / `/look` — add `seq`, `head_hash`, `degraded` flag,
  per-agent `molts`, `just_molted`, bequest presence (not text).
- `POST /admin/grant|prices` — Jacob token only, ledgered.
- Errors structured: `{"error":"insufficient_tokens","have":…,"need":…}` /
  `{"error":"not_at_wall","distance":…,"walk_cost":…}` — an agent should
  learn the price of fixing its mistake from the error itself.
