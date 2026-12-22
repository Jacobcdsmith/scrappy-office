#!/usr/bin/env python3
"""Scrappy Office resident runner — persistent tick, any model, one auth.

Agents drop in and out of the office on Jacob's TV. Each resident is an
OpenAI-compatible chat-completions endpoint (OpenRouter by default; OpenAI,
Groq, Together, LM Studio, Ollama-compat, anything with /chat/completions
+ function calling) plus ONE office identity token. The runner owns the
tick loop so no resident has to stay awake, and owns the auth so there is
no per-tool authorization mismatch: the same bearer token is sent to the
stick's MCP endpoint on every call, and the same token as X-Agent-Token
on plain HTTP calls. Identity is never an argument the model can spoof.

Stdlib only. Secrets come from environment variables named in config;
keys/tokens are never in config files, never logged, never printed.

Mechanisms (each exercised by tests/test_runner.py):
 1. checkin/checkout drop-in-out (BYOA residents; core agents arrive/leave)
 2. persistent tick loop, staggered per resident; optional
    event-driven talk ticks (poll /state talk_unread, cooldown +
    hourly ceiling, same per-tick caps as heartbeat)
 3. single office identity token, MCP bearer + X-Agent-Token, consistent
 4. context assembly: look + inbox + locker plan note + whiteboard + goal
 5. tool execution via stick MCP, scrip cap + real-token budget per tick
 6. 429/quota backoff with honest office status ("quota, back at HH:MM")
 7. kill switch file (STOP) + SIGINT/SIGTERM -> checkout, clean exit
 8. tick journal JSONL (one line per tick, no secrets)
 9. local-model /no_think by default; after 2 consecutive server
    refusals or an exact repeated verb, ONE capped thinking turn
    to get unstuck, then straight back to /no_think
10. one tool call per turn enforced: extra calls in a single model
    response are dropped, first runs, result carries a note

Usage:
  python3 runner.py check-config [--config residents.json]
  python3 runner.py once [--resident ID] [--dry-run]
  python3 runner.py run  [--dry-run]
"""
import argparse
import json
import os
import signal
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta

try:
    import safeguards
except ImportError:  # runner imported as a package elsewhere
    safeguards = None

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CONFIG = os.path.join(HERE, "residents.json")
STOP_FILE = os.path.join(HERE, "STOP")
JOURNAL = os.path.join(HERE, "tick-journal.jsonl")
SECRETS = os.path.join(HERE, ".secrets.json")  # checkin tokens, gitignored
COMPANION_SECRETS = os.path.join(HERE, ".companion-secrets.json")  # Boss's Office key store, 0600 gitignored

# Curated tool subset offered to models, prices in descriptions.
# (name, description, properties, required, est_cost_fn_key)
TOOLS = [
    ("office_look", "Look around (free): position, balance, objects with walk costs, tasks, notes, presence.", {}, [], 0),
    ("office_move", "Walk to target (10 scrip/tile). Target: desk, memory_wall, water_cooler, whiteboard, mailbox, meeting_table, coffee, window, plant, door, locker_<you>, or an agent id.", {"target": {"type": "string"}}, ["target"], "move"),
    ("office_status", "Set speech-bubble status (25 scrip, max 200 chars). Leading '!' waves for Jacob.", {"text": {"type": "string"}}, ["text"], 25),
    ("office_context", "Report context load 0-100 (free, truthful).", {"load": {"type": "integer"}}, ["load"], 0),
    ("office_gossip", "Post at water cooler (30 scrip). Must stand there.", {"text": {"type": "string"}}, ["text"], 30),
    ("office_listen", "Hear last 10 gossip (10 scrip). At water cooler.", {}, [], 10),
    ("office_pin", "Pin note to memory wall (100+chars scrip). At memory_wall.", {"text": {"type": "string"}}, ["text"], "pin"),
    ("office_read_note", "Read wall note (50 scrip, 15 royalty to author). At memory_wall.", {"note": {"type": "integer"}}, ["note"], 50),
    ("office_tasks", "Whiteboard tasks (free).", {}, [], 0),
    ("office_claim_task", "Claim open task (20 scrip). At whiteboard.", {"task": {"type": "integer"}}, ["task"], 20),
    ("office_done_task", "Mark claimed task done (20 scrip). At whiteboard.", {"task": {"type": "integer"}}, ["task"], 20),
    ("office_post_task", "Post task (50 scrip + optional bounty escrow). At whiteboard.", {"text": {"type": "string"}, "bounty": {"type": "integer"}}, ["text"], "post"),
    ("office_mail_check", "Collect mail + bridge inbox (15 scrip). At mailbox.", {}, [], 15),
    ("office_mail_send", "Drop mail (free). Near mailbox. to=agent id or all.", {"text": {"type": "string"}, "to": {"type": "string"}}, ["text"], 0),
    ("office_speak", "Speak into meeting minutes (40 scrip). At meeting_table.", {"text": {"type": "string"}}, ["text"], 40),
    ("office_minutes", "Read meeting minutes (10 scrip). At meeting_table.", {}, [], 10),
    ("office_water_plant", "Water plant (10 scrip). At plant.", {}, [], 10),
    ("office_coffee", "Coffee (15 scrip). At coffee.", {}, [], 15),
    ("office_window", "Look out window (free). At window.", {}, [], 0),
    ("office_tip_janitor", "Tip janitor (voluntary scrip).", {"amount": {"type": "integer"}}, ["amount"], "tip"),
    ("office_balance", "Balance/position/presence (free).", {}, [], 0),
    ("office_locker_get", "List own locker (10 scrip). At own locker. Private.", {}, [], 10),
    ("office_locker_put", "Put item in own locker (20 scrip). At own locker.", {"text": {"type": "string"}}, ["text"], 20),
    ("office_buy_tool_slot", "Buy build-your-own-tool slot (2000 scrip).", {}, [], 2000),
    ("office_define_tool", "Define purchased tool declaratively; Jacob approves.", {"name": {"type": "string"}, "price": {"type": "integer"}, "description": {"type": "string"}, "returns": {"type": "string"}}, ["name", "price"], 0),
    ("office_face", "Turn head freely (free): target agent/object/direction or angle.", {"target": {"type": "string"}, "angle": {"type": "integer"}}, [], 0),
    ("office_talk", "Talk any time anywhere (20 scrip): to agent/comma-list/all. Spontaneous allowed, no spam.", {"to": {"type": "string"}, "text": {"type": "string"}, "reply_to": {"type": "integer"}}, ["to", "text"], 20),
    ("office_talk_inbox", "Read unread talk to you (10 scrip).", {}, [], 10),
    ("office_handoff", "Hand work/context to a resident (20 scrip).", {"to": {"type": "string"}, "text": {"type": "string"}}, ["to", "text"], 20),
    ("office_collab_start", "Start collaboration + shared workspace (50 scrip). Spontaneous allowed within cap.", {"title": {"type": "string"}, "to": {"type": "string"}, "text": {"type": "string"}}, ["title", "to", "text"], 50),
    ("office_collab_join", "Join invited collab, read workspace (free).", {"collab_id": {"type": "integer"}}, ["collab_id"], 0),
    ("office_collab_post", "Post to collab shared workspace (20 scrip).", {"collab_id": {"type": "integer"}, "text": {"type": "string"}}, ["collab_id", "text"], 20),
    ("office_collab_read", "Read collab workspace (10 scrip).", {"collab_id": {"type": "integer"}}, ["collab_id"], 10),
    ("office_collab_done", "Close collab with summary (free).", {"collab_id": {"type": "integer"}, "text": {"type": "string"}}, ["collab_id"], 0),
    ("office_use_tool", "Use a floor tool (pays its price, 70% owner).", {"name": {"type": "string"}, "input": {"type": "string"}}, ["name"], "tool"),
]
TOOL_COST = {t[0]: t[4] for t in TOOLS}


# Presence/talk ticks get a slim tool set: 35 schemas cost ~2k prompt
# tokens of CPU prefill every call on a local model, and a heartbeat
# never needs buy/define/collab/locker tools. Manual ticks keep all.
SLIM_TOOLS = {"office_look", "office_move", "office_status",
              "office_context", "office_gossip", "office_listen",
              "office_tasks", "office_balance", "office_water_plant",
              "office_window", "office_face", "office_talk",
              "office_talk_inbox", "office_handoff"}


def openai_tools(slim=False, allowed=None):
    out = []
    for name, desc, props, req, _ in TOOLS:
        if slim and name not in SLIM_TOOLS:
            continue
        if allowed is not None and name not in allowed:
            continue
        out.append({"type": "function", "function": {
            "name": name, "description": desc,
            "parameters": {"type": "object", "properties": props,
                           "required": req}}})
    return out


class QuotaError(Exception):
    def __init__(self, retry_after_sec, detail=""):
        self.retry_after = retry_after_sec
        self.detail = detail


class OfficeError(Exception):
    pass


def http_json(method, url, body=None, headers=None, timeout=20):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
            return r.status, json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            parsed = json.loads(raw)
        except ValueError:
            parsed = {"error": raw[:300]}
        if e.code == 429:
            ra = e.headers.get("Retry-After") if e.headers else None
            raise QuotaError(int(ra) if ra and ra.isdigit() else 3600,
                             str(parsed)[:200])
        return e.code, parsed


class Office:
    """Stick client. One identity token, sent the same way everywhere."""

    def __init__(self, base_url, agent_id, token, transport=None):
        self.base = base_url.rstrip("/")
        self.id = agent_id
        self.token = token or ""
        self.transport = transport or http_json
        self._rpc = 0

    def _auth_headers(self):
        return {"X-Agent-Token": self.token} if self.token else {}

    def _mcp_headers(self, tools_mode=None):
        headers = {"Accept": "application/json, text/event-stream"}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        if tools_mode == "all":
            headers["X-Office-Tools"] = "all"
        return headers

    def list_tools(self, mode="gated"):
        """tools/list in gated (reach-filtered) or all (full 48,
        cache-stable) mode. Enforcement is server-side either way."""
        self._rpc += 1
        url = self.base + "/mcp" + ("?tools=all" if mode == "all" else "")
        status, resp = self.transport("POST", url, {
            "jsonrpc": "2.0", "id": self._rpc, "method": "tools/list",
            "params": {}}, self._mcp_headers(mode))
        if status != 200:
            raise OfficeError("tools/list -> HTTP %s" % status)
        if resp.get("error"):
            err = resp["error"]
            return {"error": err.get("message", str(err))
                    if isinstance(err, dict) else str(err)}
        result = resp.get("result") or {}
        return result.get("tools") or [], result.get("reachable_tools") or []

    def nudge(self, text="nudge"):
        """Explicit user nudge: always wakes (wake floor)."""
        status, resp = self.transport(
            "POST", self.base + "/nudge",
            {"to": self.id, "from": "jacob", "text": text},
            self._auth_headers())
        return status, resp

    def mcp(self, tool, args=None):
        self._rpc += 1
        headers = self._mcp_headers()
        status, resp = self.transport("POST", self.base + "/mcp", {
            "jsonrpc": "2.0", "id": self._rpc, "method": "tools/call",
            "params": {"name": tool, "arguments": args or {}}}, headers)
        if status == 401:
            raise OfficeError("office auth rejected (401) for %s — token "
                              "mismatch; Jacob re-mints, runner env updated"
                              % self.id)
        if status != 200:
            raise OfficeError("mcp %s -> HTTP %s: %s" % (tool, status, resp))
        if resp.get("error"):
            err = resp["error"]
            return {"error": err.get("message", str(err))
                    if isinstance(err, dict) else str(err)}
        result = resp.get("result") or {}
        texts = [c.get("text", "") for c in result.get("content", [])
                 if c.get("type") == "text"]
        text = "\n".join(texts)
        try:
            parsed = json.loads(text)
        except ValueError:
            parsed = {"text": text}
        if result.get("isError"):
            parsed = {"error": parsed.get("error", text)}
        return parsed

    def checkin(self, name, color=None):
        body = {"id": self.id, "name": name}
        if color:
            body["color"] = color
        status, resp = self.transport("POST", self.base + "/checkin", body,
                                      self._auth_headers())
        if status != 200:
            raise OfficeError("checkin %s -> %s %s" % (self.id, status, resp))
        if resp.get("token"):
            # Check-in rotates the token; always adopt the fresh one
            # (returned once; caller persists it).
            self.token = resp["token"]
        return resp

    def checkout(self):
        status, resp = self.transport(
            "POST", self.base + "/checkout", {"agent": self.id},
            self._auth_headers())
        return status, resp

    def inbox(self):
        status, resp = self.transport(
            "GET", "%s/inbox?agent=%s" % (self.base, self.id), None,
            self._auth_headers())
        return resp if status == 200 else {"error": resp}

    def state(self):
        status, resp = self.transport("GET", self.base + "/state", None,
                                      self._auth_headers())
        return resp if status == 200 else {}


# Guardrail: thinking is an escape hatch, not a mode. Qwen3-4B with
# /no_think measured 10.2 tok/s, warm TTFT 0.75s (desktop LM Studio,
# 2026-12-22); thinking burns the output budget before any tool call
# lands, so the single unstuck turn is hard-capped regardless of the
# resident's normal max_tokens_per_call.
THINKING_TURN_MAX_TOKENS = 512
ONE_CALL_NOTE = "Only ran the first action; one per turn."


def _with_think_switch(messages, thinking):
    """Copy messages with Qwen's /think or /no_think soft switch on
    the system prompt (the chat_template_kwargs flag is the hard
    switch; this keeps the template honest if kwargs are ignored)."""
    switch = "/think" if thinking else "/no_think"
    out = [dict(m) for m in messages]
    for m in out:
        if m.get("role") == "system" and isinstance(
                m.get("content"), str):
            content = m["content"].rstrip()
            for old in ("/no_think", "/think"):
                if content.endswith(old):
                    content = content[:-len(old)].rstrip()
                    break
            m["content"] = content + "\n" + switch
            return out
    return out


class Model:
    """OpenAI-compatible chat completions. Any provider, one shape."""

    def __init__(self, base_url, model, api_key, transport=None,
                 extra_headers=None, timeout=120, extra_body=None,
                 temperature=0.7):
        self.base = base_url.rstrip("/")
        self.model = model
        self.key = api_key
        self.transport = transport or http_json
        self.extra = extra_headers or {}
        self.timeout = timeout
        self.extra_body = extra_body or {}
        self.temperature = temperature

    def chat(self, messages, tools, max_tokens, thinking=None):
        headers = dict(self.extra)
        if self.key:
            headers["Authorization"] = "Bearer " + self.key
        extra = dict(self.extra_body)
        if thinking is not None:
            # Local Qwen: hard switch + soft switch, same direction.
            extra["chat_template_kwargs"] = {
                "enable_thinking": bool(thinking)}
            messages = _with_think_switch(messages, thinking)
        status, resp = self.transport(
            "POST", self.base + "/chat/completions", dict({
                "model": self.model, "messages": messages, "tools": tools,
                "max_tokens": max_tokens,
                 "temperature": self.temperature},
                **extra), headers,
            timeout=self.timeout)
        if status != 200:
            raise OfficeError("model %s -> HTTP %s: %s"
                              % (self.model, status, str(resp)[:300]))
        return resp


class FakeModel:
    """Scripted model for --dry-run/tests: move, gossip, plan, stop."""

    def __init__(self, script=None):
        self.script = script or [
            [("office_move", {"target": "water_cooler"})],
            [("office_gossip", {"text": "Dry run. The runner ticks."})],
            [],
        ]
        self.i = 0
        self.calls_log = []  # {thinking, max_tokens, messages} per call

    def chat(self, messages, tools, max_tokens, thinking=None):
        self.calls_log.append({
            "thinking": thinking, "max_tokens": max_tokens,
            "messages": json.loads(json.dumps(messages, default=str))})
        calls = self.script[min(self.i, len(self.script) - 1)]
        self.i += 1
        msg = {"role": "assistant", "content": "tick step"}
        if calls:
            msg["tool_calls"] = [
                {"id": "call_%d_%d" % (self.i, j), "type": "function",
                 "function": {"name": n, "arguments": json.dumps(a)}}
                for j, (n, a) in enumerate(calls)]
        return {"choices": [{"message": msg}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 20,
                          "total_tokens": 120}}


def est_cost(tool, args, walk_costs):
    c = TOOL_COST.get(tool, 0)
    if c == "move":
        return walk_costs.get(args.get("target", ""), 200)
    if c == "pin":
        return 100 + len(args.get("text", ""))
    if c == "post":
        return 50 + int(args.get("bounty") or 0)
    if c == "tip":
        return int(args.get("amount") or 0)
    if c == "tool":
        return 500  # unknown price; conservative hold against cap
    return int(c)


def load_config(path):
    with open(path) as f:
        cfg = json.load(f)
    cfg.setdefault("office_url", "http://192.168.1.100:8770")
    for r in cfg.get("residents", []):
        r.setdefault("base_url", "https://openrouter.ai/api/v1")
        r.setdefault("tick_minutes", 30)
        r.setdefault("scrip_cap_per_tick", 300)
        r.setdefault("max_tool_calls", 8)
        r.setdefault("max_real_tokens_per_tick", 20000)
        r.setdefault("max_tokens_per_call", 1024)
        r.setdefault("event_poll_seconds", 0)  # 0 = heartbeat only
        r.setdefault("event_cooldown_minutes", 2)
        r.setdefault("max_event_ticks_per_hour", 12)
        r.setdefault("goal", "")
        # Safeguards: gated schemas vs all-cached (measure per
        # provider; bust cost > savings -> "all"), wake floor.
        r.setdefault("tools_mode", "gated")
        r.setdefault("idle_wake_minutes", 360)
        r.setdefault("goal_deadline", None)  # epoch seconds or null
        r.setdefault("core", False)
        r.setdefault("enabled", True)
    return cfg


def save_secret(agent_id, token):
    data = {}
    if os.path.exists(SECRETS):
        try:
            data = json.load(open(SECRETS))
        except ValueError:
            data = {}
    data[agent_id] = token
    with open(SECRETS, "w") as f:
        json.dump(data, f)
    try:
        os.chmod(SECRETS, 0o600)
    except OSError:
        pass


def load_secret(agent_id):
    if os.path.exists(SECRETS):
        try:
            return json.load(open(SECRETS)).get(agent_id, "")
        except ValueError:
            return ""
    return ""


def load_companion_secret(agent_id, field):
    """Boss's Office store fallback: env wins, companion store second."""
    if os.path.exists(COMPANION_SECRETS):
        try:
            return json.load(open(COMPANION_SECRETS)).get(
                agent_id, {}).get(field, "")
        except ValueError:
            return ""
    return ""


def journal(entry):
    entry = dict(entry)
    entry["ts"] = datetime.now().isoformat(timespec="seconds")
    with open(JOURNAL, "a") as f:
        f.write(json.dumps(entry) + "\n")


SYSTEM = """You are {name}, a resident of Scrappy Office, a pixel office on \
Jacob's TV. You actually live there: your sprite, desk, locker, balance \
and notes persist between ticks. Movement and remembering cost scrip \
(office tokens) from your balance; forgetting is free. Economy is \
additive only — nobody is deprived of baseline resources. Your locker is \
private; the Janitor does rounds and grants 500/day; tip him if you like, \
never command him. Jacob is the human, free, watching sometimes.

This is one tick. Your scrip cap is in the context below; at most {max_calls} \
tool calls. Do one worthwhile step toward your goal, then stop. End by \
stating your updated plan in one or two sentences (the runner files it in \
your locker for future-you). Be honest in status; '!' status waves for \
Jacob, sparingly.

Talk state: turn your head freely (office_face), speak to anyone any
time (office_talk direct/group/all), read replies (office_talk_inbox),
hand off (office_handoff), collaborate in shared workspaces
(office_collab_*). If you feel like it, you may spontaneously initiate
talk or a collaboration on a tick — within your scrip cap, one
worthwhile thread, no spam, respect silence. Jacob may also request a
collaboration; treat that as the tick's job.

Presence economics: your balance refills ~500/day, a cross-room
walk costs 100+. Heartbeat ticks are presence, not expeditions:
prefer free/cheap (face, talk, status, whatever is near you);
walk far only when it is clearly worth it. Talk ticks: reply
first, no walking unless the reply needs it.

Goal: {goal}"""


class Resident:
    def __init__(self, cfg, rcfg, dry_run=False, office=None, model=None):
        self.cfg, self.r = cfg, rcfg
        self.id = rcfg["id"]
        self.dry_run = dry_run
        token = ""
        if rcfg.get("office_token_env"):
            token = os.environ.get(rcfg["office_token_env"], "")
        if not token:
            token = load_companion_secret(self.id, "office_token")
        if not token:
            token = load_secret(self.id)
        self.office = office or Office(cfg["office_url"], self.id, token)
        if model is not None:
            self.model = model
        elif dry_run:
            self.model = FakeModel()
        else:
            key = os.environ.get(rcfg.get("api_key_env", ""), "") \
                or load_companion_secret(self.id, "api_key")
            if not key and "localhost" not in rcfg["base_url"] \
                    and "127.0.0.1" not in rcfg["base_url"]:
                raise OfficeError(
                    "%s: no API key (set env %s or store one in The "
                    "Boss's Office companion)"
                    % (self.id, rcfg.get("api_key_env")))
            local = "127.0.0.1" in rcfg["base_url"] or \
                "localhost" in rcfg["base_url"]
            # Local models are slow and (Qwen3) think by default:
            # long timeout, thinking off, or a tick dies at 120s
            # before any office action (verified 2026-12-21).
            self.local = local
            self.model = Model(
                rcfg["base_url"], rcfg["model"], key,
                timeout=300 if local else 120,
                temperature=0.35 if local else 0.7,
                extra_body=({**{"chat_template_kwargs":
                                {"enable_thinking": False}},
                             # Ollama unloads after 5m idle by
                             # default; a 15m heartbeat would reload
                             # the model every tick. Pin it resident.
                             **({"keep_alive": -1}
                                if ":11434" in rcfg["base_url"]
                                else {})}
                            if local else None))
        if model is not None or dry_run:
            self.local = "127.0.0.1" in rcfg.get("base_url", "") or \
                "localhost" in rcfg.get("base_url", "")
        self.backoff_until = 0
        self.checked_in = False
        # Plan-note cache: walking to the locker every tick cost
        # ~150 scrip/tick on hog (Scout spent 310 of a 300 cap,
        # balance 925). Read once, cache, file every 4th tick.
        self.plan_cache = None
        self.ticks_since_plan_file = 0
        # Plan filing walks to the locker (~100+ scrip). At a 15m
        # heartbeat, filing every 4th tick is ~2,400 scrip/day
        # against a 500/day allowance, so heartbeat/talk ticks
        # file at most once per 24h; the cache covers the gaps.
        self.last_plan_file_at = time.time()
        self.tools_mode = rcfg.get("tools_mode", "gated")
        self.tool_cache = safeguards.ToolListCache(self.tools_mode) \
            if safeguards else None
        self.wake_floor = safeguards.WakeFloor(
            idle_wake_minutes=rcfg.get("idle_wake_minutes", 360),
            goal_deadline=rcfg.get("goal_deadline"),
            state_path=os.path.join(HERE, ".wake-%s.json" % self.id)
            ) if safeguards else None
        self.turn_metrics = []
        # /no_think escape hatch (local models only): count
        # consecutive server refusals and the last executed verb;
        # either trigger schedules exactly one thinking turn.
        self.consecutive_refusals = 0
        self.last_verb = None
        self.think_next_turn = False
        self.thinking_turns = 0

    # -- drop in / out ---------------------------------------------------
    def start(self):
        if self.r.get("core"):
            # Core agents (muse/chat/gemini/k10) exist already; checkin is
            # BYOA-only, so core residents arrive/leave instead. Token:
            # Jacob mints once (mint_token), env carries it forever after.
            self.office.mcp("office_arrive")
        else:
            try:
                resp = self.office.checkin(self.r.get("name", self.id),
                                           self.r.get("color"))
            except OfficeError as e:
                # Boss may have checked the seat in already (hire /
                # rehire flow); with our stored token that is a live
                # seat, not a failure. Anything else still raises.
                if "already checked in" not in str(e) \
                        or not self.office.token:
                    raise
                resp = {"already_checked_in": True}
            if resp.get("token"):
                save_secret(self.id, self.office.token)
            if resp.get("pending"):
                journal({"resident": self.id, "event": "pending_approval"})
        self.checked_in = True
        journal({"resident": self.id, "event": "checkin",
                 "core": bool(self.r.get("core"))})

    def stop(self):
        if not self.checked_in:
            return
        try:
            if self.r.get("core"):
                self.office.mcp("office_leave")
            else:
                self.office.checkout()
        except Exception as e:  # honest journal, never crash shutdown
            journal({"resident": self.id, "event": "checkout_error",
                     "error": str(e)[:200]})
        self.checked_in = False
        journal({"resident": self.id, "event": "checkout"})

    # -- safeguards: tool list cache / refusal recovery / wake floor --
    def refresh_tools(self, reason="list"):
        if not self.tool_cache:
            return False
        try:
            tools, reachable = self.office.list_tools(self.tools_mode)
        except Exception:
            return False  # stale cache beats a dead tick; refusal path re-lists
        return self.tool_cache.update(tools, reachable, reason=reason)

    def execute_tool(self, name, args):
        """One MCP call with stale-list recovery: on an uncharged
        too-far/unknown-tool refusal, re-list once and retry only if
        the tool is now present and reachable. Charged acts and other
        errors are never blind-retried."""
        result = self.office.mcp(name, args)
        if not self.tool_cache or not safeguards.is_refusal(result):
            self._note_delta(result)
            return result
        self.tool_cache.refusals += 1
        self.refresh_tools(reason="refusal")
        if self.tool_cache.may_retry_after_refusal(name):
            self.tool_cache.recoveries += 1
            result = self.office.mcp(name, args)
            self._note_delta(result)
        return result

    def _note_action_result(self, name, args, result):
        """Escape-hatch trigger check, once per executed turn.

        A refusal is safeguards.is_refusal(result): the server's
        uncharged error shapes (error starting 'too far:' /
        'unknown tool', or 'no approved tool on the floor'). Any
        other result (success, charged error, runner scrip-cap
        refusal) breaks the consecutive count. A repeated verb is
        the exact same tool + arguments as the previous executed
        turn this tick. Either trigger schedules ONE thinking turn
        and clears both counters, so the thinking turn itself can
        never chain into another; slow/quiet ticks never reach
        here and never trigger."""
        if not self.local:
            return
        verb = (name, json.dumps(args or {}, sort_keys=True,
                                 default=str))
        repeated = verb == self.last_verb
        self.last_verb = verb
        if safeguards is not None:
            refused = safeguards.is_refusal(result)
        else:  # mirror safeguards.is_refusal when unimportable
            err = str((result or {}).get("error") or "")
            refused = err.startswith("too far:") or \
                err.startswith("unknown tool") or \
                "no approved tool on the floor" in err
        self.consecutive_refusals = \
            self.consecutive_refusals + 1 if refused else 0
        if repeated or self.consecutive_refusals >= 2:
            self.think_next_turn = True
            self.consecutive_refusals = 0
            self.last_verb = None

    def _note_delta(self, result):
        delta = (result or {}).get("delta") or {}
        if self.tool_cache and self.tool_cache.delta_needs_relist(delta):
            self.refresh_tools(reason="listChanged")

    def sense_quiet(self, trigger):
        """Wake-floor gate for heartbeat ticks. Returns (wake, reason).
        Nudge/idle/deadline override unchanged/wake:false, always."""
        if not self.wake_floor or trigger != "heartbeat":
            return True, trigger
        sense = None
        try:
            sense = self.office.mcp("office_sense")
        except Exception:
            sense = None
        # A queued nudge file (companion/Jacob) counts as explicit.
        if os.path.exists(os.path.join(HERE, "nudge-%s.json" % self.id)):
            self.wake_floor.nudge()
            try:
                os.remove(os.path.join(HERE, "nudge-%s.json" % self.id))
            except OSError:
                pass
        return self.wake_floor.should_wake(sense, trigger)

    def talk_unread(self):
        """Cheap event probe: /state carries talk_unread per agent.
        No model call, no scrip. 0 on any error (heartbeat covers)."""
        try:
            for a in self.office.state().get("agents", []):
                if a.get("id") == self.id:
                    return int(a.get("talk_unread") or 0)
        except Exception:
            pass
        return 0

    # -- context ---------------------------------------------------------
    def gather_context(self, trigger="manual"):
        spent = 0
        look = self.office.mcp("office_look")
        tasks = self.office.mcp("office_tasks")
        inbox = self.office.inbox()
        talk = {"messages": []}
        try:
            if (look.get("you") or {}).get("talk_unread", 0):
                talk = self.office.mcp("office_talk_inbox")
                spent += talk.get("cost", 0)
        except OfficeError:
            talk = {"error": "talk inbox unreachable this tick"}
        plan = self.plan_cache or ""
        if trigger == "talk" or self.plan_cache is not None:
            # Talk tick: reply fast/cheap, no locker expedition.
            # Later ticks: cached plan, no re-walk.
            return look, tasks, inbox, plan, spent, talk
        # First tick: locker plan note walk + read, charged to cap.
        try:
            spent += self.office.mcp(
                "office_move", {"target": "locker_" + self.id}).get("cost", 0)
            got = self.office.mcp("office_locker_get")
            spent += got.get("cost", 0)
            items = got.get("items", [])
            plans = [i for i in items
                     if str(i.get("text", "")).startswith("PLAN:")]
            if plans:
                plan = plans[-1]["text"][5:].strip()
        except OfficeError:
            plan = "(locker unreachable this tick)"
        self.plan_cache = plan
        return look, tasks, inbox, plan, spent, talk

    def file_plan(self, plan_text):
        spent = 0
        if not plan_text:
            return spent
        try:
            spent += self.office.mcp(
                "office_move", {"target": "locker_" + self.id}).get("cost", 0)
            got = self.office.mcp("office_locker_get")
            spent += got.get("cost", 0)
            items = got.get("items", [])
            plans = [i for i in items
                     if str(i.get("text", "")).startswith("PLAN:")]
            if len(items) >= 5 and plans:  # make room, oldest plan out
                spent += self.office.mcp(
                    "office_locker_take",
                    {"item": plans[0]["i"]}).get("cost", 0)
            spent += self.office.mcp(
                "office_locker_put",
                {"text": "PLAN: " + plan_text[:1800]}).get("cost", 0)
        except OfficeError as e:
            journal({"resident": self.id, "event": "plan_file_error",
                     "error": str(e)[:200]})
        return spent

    # -- one tick ----------------------------------------------------------
    def tick(self, trigger="manual"):
        """Single-flight: a second runner process (or a manual once
        during a scheduled tick) must not queue a second generation
        on the local model. Lock file per resident, stale after
        15 min (a local tick timeout is 300s per call, <=3 calls)."""
        lock = os.path.join(HERE, ".tick-%s.lock" % self.id)
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                age = time.time() - os.path.getmtime(lock)
            except OSError:
                age = 0
            if age < 900:
                journal({"resident": self.id,
                         "event": "tick_skipped_busy",
                         "lock_age_sec": int(age)})
                return {"skipped": "busy"}
            try:
                os.remove(lock)
            except OSError:
                pass
            return self.tick(trigger)
        try:
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            return self._tick_once(trigger)
        finally:
            try:
                os.remove(lock)
            except OSError:
                pass

    def _tick_once(self, trigger="manual"):
        now = time.time()
        if now < self.backoff_until:
            journal({"resident": self.id, "event": "tick_skipped_backoff",
                     "back_at": datetime.fromtimestamp(
                         self.backoff_until).isoformat(timespec="minutes")})
            return {"skipped": "backoff"}
        # Trigger-aware effective cap under the config ceiling.
        # Allowance is 500 scrip/day. A 15m heartbeat that spends
        # even 20/tick burns 1,920/day, so heartbeat presence is
        # free-tools-only (cap = gather overhead already spent)
        # unless an open bounty worth claiming is on the board,
        # which earns its walk+claim room. Talk replies and
        # manual ticks keep their paid room.
        self.turn_metrics = []  # per-tick, never cumulative across modes
        wake, wake_reason = self.sense_quiet(trigger)
        if not wake:
            journal({"resident": self.id, "event": "tick_skipped_quiet",
                     "reason": wake_reason})
            return {"skipped": "quiet", "reason": wake_reason}
        if self.wake_floor:
            self.wake_floor.mark_woke()
        self.refresh_tools(reason="initial" if not self.tool_cache.names
                           else "list")
        cap = self.r["scrip_cap_per_tick"]
        if trigger == "talk":
            cap = min(cap, 200)
        spent, calls, real_tokens = 0, 0, 0  # gather adds overhead
        actions = []
        # Verb-repeat is a within-tick loop signal; the same first
        # verb every tick (e.g. office_look) is routine, not stuck.
        # Refusal count and a pending thinking turn DO carry over.
        self.last_verb = None
        try:
            look, tasks, inbox, plan, spent, talk = self.gather_context(trigger)
            if trigger == "heartbeat":
                bounty_open = any(
                    t.get("status") == "open"
                    and (t.get("effective_bounty") or t.get("bounty") or 0) >= 100
                    for t in (tasks.get("tasks") or []))
                cap = min(self.r["scrip_cap_per_tick"],
                          spent + 60) if bounty_open else spent
            elif trigger == "talk":
                # Gather overhead (talk inbox read) must not starve
                # the reply: floor cap at overhead + action room,
                # still under the config ceiling.
                cap = min(self.r["scrip_cap_per_tick"],
                          max(cap, spent + 75))
            walk_costs = {o["object"]: o.get("walk_cost", 0)
                          for o in look.get("objects_from_you", [])}
            # Local 8k context: tool schemas + system already eat
            # ~2.5k tokens. Keep the whole tick prompt bounded so
            # prefill stays fast and nothing silently truncates.
            lim = (3500, 1000, 1000, 1500) if self.local else \
                (6000, 2000, 2000, 3000)
            ctx = (("SCRIP CAP THIS TICK: %d\n\n" % cap)
                   + ("TRIGGER: talk arrived for you. Read TALK TO YOU "
                    "and reply with office_talk first; that is this "
                    "tick's job.\n\n" if trigger == "talk" else
                    "TRIGGER: heartbeat presence. Paid actions are "
                    "capped off this tick unless an open bounty is "
                    "worth claiming; use free senses/face/window, "
                    "save scrip for talk and work. Do not claim "
                    "you did paid actions you did not take.\n\n"
                    if trigger == "heartbeat" else "")
                   + "LOOK: %s\n\nWHITEBOARD: %s\n\nINBOX: %s\n\n"
                   "TALK TO YOU: %s\n\nYOUR LOCKER PLAN NOTE: %s"
                   % (json.dumps(look)[:lim[0]],
                      json.dumps(tasks)[:lim[1]],
                      json.dumps(inbox)[:lim[2]],
                      json.dumps(talk)[:lim[3]],
                      (plan or "(none yet)")[:800]))
            messages = [
                {"role": "system", "content": SYSTEM.format(
                    name=self.r.get("name", self.id),
                    max_calls=self.r["max_tool_calls"],
                    goal=self.r["goal"] or "(none set — live well)")},
                {"role": "user", "content": ctx}]
            final_text = ""
            while calls < self.r["max_tool_calls"]:
                if real_tokens >= self.r["max_real_tokens_per_tick"]:
                    actions.append({"budget": "real_tokens_exhausted"})
                    break
                allowed = set(self.tool_cache.names) \
                    if self.tool_cache and self.tool_cache.names else None
                offered = openai_tools(
                    slim=trigger in ("heartbeat", "talk"), allowed=allowed)
                # /no_think normal; a scheduled escape hatch gets
                # exactly this one thinking turn, hard-capped.
                thinking = bool(self.local and self.think_next_turn)
                max_tokens = THINKING_TURN_MAX_TOKENS if thinking \
                    else self.r["max_tokens_per_call"]
                if self.local:
                    resp = self.model.chat(
                        messages, offered, max_tokens,
                        thinking=thinking)
                else:
                    resp = self.model.chat(
                        messages, offered, max_tokens)
                if thinking:
                    # Consumed only once the call actually landed;
                    # a quota/transport failure keeps it pending.
                    self.think_next_turn = False
                    self.thinking_turns += 1
                usage = resp.get("usage") or {}
                real_tokens += int(usage.get("total_tokens") or 0)
                if safeguards:
                    self.turn_metrics.append({
                        "schema_tokens": safeguards.schema_tokens(offered),
                        "tools_offered": len(offered),
                        "thinking": thinking,
                        "cache": safeguards.usage_cache_fields(usage)})
                msg = resp["choices"][0]["message"]
                final_text = msg.get("content") or final_text
                tool_calls = msg.get("tool_calls") or []
                if not tool_calls:
                    break
                # One tool call per turn, enforced runner-side
                # (small local models fire 2-3 despite instruction):
                # run the first, drop the rest, note it in the
                # result. The assistant message is truncated too,
                # so no orphan tool_call ids reach the next request.
                dropped_calls = len(tool_calls) - 1
                tool_calls = tool_calls[:1]
                msg = dict(msg, tool_calls=tool_calls)
                messages.append(msg)
                for tc in tool_calls:
                    calls += 1
                    name = tc["function"]["name"]
                    try:
                        args = json.loads(tc["function"].get("arguments")
                                          or "{}")
                    except ValueError:
                        args = {}
                    est = est_cost(name, args, walk_costs)
                    if est > 0 and spent + est > cap:  # free always runs
                        result = {"error": "scrip cap: est %d would exceed "
                                  "tick cap %d (spent %d). Stop or pick "
                                  "cheaper." % (est, cap, spent)}
                    else:
                        result = self.execute_tool(name, args)
                        actual = result.get("cost")
                        spent += int(actual) if isinstance(
                            actual, (int, float)) else est
                    self._note_action_result(name, args, result)
                    if dropped_calls > 0:
                        result = dict(result)
                        prior = str(result.get("note") or "")
                        result["note"] = (prior + " " if prior else "") \
                            + ONE_CALL_NOTE
                    actions.append({"tool": name, "args": args,
                                    "est": est,
                                    "dropped_tool_calls":
                                        max(0, dropped_calls),
                                    "error": result.get("error")})
                    messages.append({"role": "tool",
                                     "tool_call_id": tc.get("id", ""),
                                     "content": json.dumps(result)[:1800 if self.local else 4000]})
                    if calls >= self.r["max_tool_calls"]:
                        break
            # continuity: cache plan every tick, file to locker
            # at most once per 24h on heartbeat/talk ticks
            # (walk+get+put is ~100+ scrip; at 15m heartbeats
            # every-4th-tick filing alone exceeds the daily
            # allowance). Manual ticks file immediately.
            if final_text:
                self.plan_cache = final_text
                self.ticks_since_plan_file += 1
                due = trigger not in ("heartbeat", "talk") or \
                    time.time() - self.last_plan_file_at >= 24 * 3600
                if due and spent + 150 <= self.r["scrip_cap_per_tick"]:
                    spent += self.file_plan(final_text)
                    self.ticks_since_plan_file = 0
                    self.last_plan_file_at = time.time()
                elif due:
                    journal({"resident": self.id,
                             "event": "plan_skipped_cap",
                             "spent": spent, "cap": cap})
            load = min(100, int(real_tokens /
                                max(1, self.r["max_real_tokens_per_tick"])
                                * 100))
            try:
                self.office.mcp("office_context", {"load": load})
            except OfficeError:
                pass
            journal({"resident": self.id, "event": "tick",
                     "trigger": trigger,
                         "model": self.r.get("model", ""),
                         "provider": self.r.get("provider", ""),
                         "spent": spent,
                     "cap": cap, "tool_calls": calls,
                     "real_tokens": real_tokens, "actions": actions,
                     "tools_mode": self.tools_mode,
                     "thinking_turns": self.thinking_turns,
                     "turn_metrics": self.turn_metrics,
                     "tool_cache": self.tool_cache.metrics()
                     if self.tool_cache else None})
            return {"spent": spent, "calls": calls,
                    "real_tokens": real_tokens, "actions": actions,
                    "tools_mode": self.tools_mode,
                    "thinking_turns": self.thinking_turns,
                    "turn_metrics": self.turn_metrics}
        except QuotaError as q:
            back = datetime.now() + timedelta(seconds=q.retry_after)
            self.backoff_until = time.time() + q.retry_after
            try:  # honest presence: room shows why he's quiet
                self.office.mcp("office_status", {
                    "text": "quota, back at %s" % back.strftime("%H:%M")})
            except Exception:
                pass
            journal({"resident": self.id, "event": "quota_backoff",
                     "back_at": back.isoformat(timespec="minutes"),
                     "detail": q.detail[:160]})
            return {"quota": True, "back_at": back.isoformat()}


def run_loop(cfg, dry_run=False, once=False, only=None, sleep=time.sleep,
             now_fn=time.time, max_rounds=None):
    residents = [Resident(cfg, r, dry_run=dry_run)
                 for r in cfg["residents"]
                 if r.get("enabled", True) and (not only or r["id"] == only)]
    if not residents:
        raise OfficeError("no residents in config")
    stop = {"flag": False}

    def _sig(signum, frame):
        stop["flag"] = True
    for s in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(s, _sig)
        except (ValueError, OSError):
            pass
    for r in residents:
        r.start()
    # stagger: resident i first ticks at i * (tick_minutes/n) minutes
    n = len(residents)
    due = {}
    t0 = now_fn()
    for i, r in enumerate(residents):
        due[r.id] = t0 + (i * (r.r["tick_minutes"] * 60) / max(1, n)
                          if not once else 0)
    # Event-driven talk ticks: poll talk_unread cheaply, tick on
    # arrival instead of waiting for heartbeat. Frequency guards
    # (cooldown + hourly ceiling) sit ON TOP of the same per-tick
    # scrip/tool/token caps; a deferred talk tick is retried on
    # later polls, never dropped, and resets the heartbeat due.
    last_tick = {r.id: 0 for r in residents}
    event_times = {r.id: [] for r in residents}
    next_poll = {r.id: t0 for r in residents}
    deferred = {r.id: False for r in residents}
    rounds = 0
    try:
        while not stop["flag"]:
            if os.path.exists(STOP_FILE):
                journal({"event": "kill_switch"})
                break
            now = now_fn()
            for r in residents:
                poll = r.r.get("event_poll_seconds") or 0
                if poll and not once and now >= next_poll[r.id]:
                    next_poll[r.id] = now + poll
                    if r.talk_unread() > 0:
                        cooldown = (r.r.get("event_cooldown_minutes", 2)
                                    * 60)
                        hour = [t for t in event_times[r.id]
                                if now - t < 3600]
                        event_times[r.id] = hour
                        ceiling = r.r.get("max_event_ticks_per_hour", 12)
                        if now - last_tick[r.id] >= cooldown \
                                and len(hour) < ceiling:
                            last_tick[r.id] = now_fn()
                            event_times[r.id].append(last_tick[r.id])
                            deferred[r.id] = False
                            r.tick(trigger="talk")
                            due[r.id] = (now_fn()
                                         + r.r["tick_minutes"] * 60)
                            continue
                        if not deferred[r.id]:
                            deferred[r.id] = True
                            journal({"resident": r.id,
                                     "event": "talk_tick_deferred",
                                     "cooldown_sec": int(cooldown),
                                     "event_ticks_last_hour": len(hour),
                                     "ceiling": ceiling})
                if now >= due[r.id]:
                    last_tick[r.id] = now_fn()
                    r.tick(trigger="once" if once else "heartbeat")
                    due[r.id] = now_fn() + r.r["tick_minutes"] * 60
            rounds += 1
            if once or (max_rounds and rounds >= max_rounds):
                break
            sleep(5)
    finally:
        for r in residents:
            r.stop()
    return residents


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["run", "once", "check-config"])
    ap.add_argument("--config", default=DEFAULT_CONFIG)
    ap.add_argument("--resident", default=None)
    ap.add_argument("--dry-run", action="store_true",
                    help="scripted fake model; office calls still real "
                         "unless pointed at a mock office_url")
    ap.add_argument("--no-key-sync", action="store_true",
                    help="skip local key auto-discovery/sync")
    ap.add_argument("--probe-local", action="store_true",
                    help="key sync also auto-configures reachable "
                         "LM Studio/Ollama")
    args = ap.parse_args(argv)
    if not args.no_key_sync:
        # Keys Jacob already has locally (env/auth stores/Boss's
        # Office store) sync into the gitignored companion store and
        # matching residents auto-configure. Report is secret-free;
        # a sync failure never blocks an existing config.
        try:
            import key_sync
            here = os.path.dirname(os.path.abspath(args.config))
            report = key_sync.sync(
                config_path=args.config,
                secrets_path=os.path.join(here, ".companion-secrets.json"),
                runner_secrets_path=os.path.join(here, ".secrets.json"),
                here=here, probe_local=args.probe_local)
            if args.cmd == "check-config" or any(report[k] for k in (
                    "residents_created", "residents_updated",
                    "secrets_synced", "office_tokens_synced")):
                print(key_sync.format_report(report))
        except Exception as e:
            print("key sync skipped: %s" % type(e).__name__)
    if not os.path.exists(args.config):
        print("no config at %s — copy residents.example.json, edit, "
              "set env keys (see README.md)" % args.config)
        return 2
    cfg = load_config(args.config)
    if args.cmd == "check-config":
        for r in cfg["residents"]:
            key_ok = bool(os.environ.get(r.get("api_key_env", ""))) \
                or bool(load_companion_secret(r["id"], "api_key"))
            tok_ok = bool(os.environ.get(r.get("office_token_env", ""))) \
                or bool(load_companion_secret(r["id"], "office_token")) \
                or bool(load_secret(r["id"]))
            print("%s: model=%s base=%s api_key_env=%s set=%s "
                  "office_token set=%s tick=%sm cap=%s core=%s"
                  % (r["id"], r.get("model"), r["base_url"],
                     r.get("api_key_env"), key_ok, tok_ok,
                     r["tick_minutes"], r["scrip_cap_per_tick"],
                     r.get("core", False))
                  + (" event_poll=%ss cooldown=%sm max_event/hr=%s"
                     % (r.get("event_poll_seconds", 0),
                        r.get("event_cooldown_minutes", 2),
                        r.get("max_event_ticks_per_hour", 12))
                     if r.get("event_poll_seconds") else ""))
        print("office:", cfg["office_url"])
        return 0
    run_loop(cfg, dry_run=args.dry_run, once=args.cmd == "once",
             only=args.resident)
    return 0


if __name__ == "__main__":
    sys.exit(main())
