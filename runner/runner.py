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
 2. persistent tick loop, staggered per resident
 3. single office identity token, MCP bearer + X-Agent-Token, consistent
 4. context assembly: look + inbox + locker plan note + whiteboard + goal
 5. tool execution via stick MCP, scrip cap + real-token budget per tick
 6. 429/quota backoff with honest office status ("quota, back at HH:MM")
 7. kill switch file (STOP) + SIGINT/SIGTERM -> checkout, clean exit
 8. tick journal JSONL (one line per tick, no secrets)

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
    ("office_use_tool", "Use a floor tool (pays its price, 70% owner).", {"name": {"type": "string"}, "input": {"type": "string"}}, ["name"], "tool"),
]
TOOL_COST = {t[0]: t[4] for t in TOOLS}


def openai_tools():
    out = []
    for name, desc, props, req, _ in TOOLS:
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

    def mcp(self, tool, args=None):
        self._rpc += 1
        headers = {"Accept": "application/json, text/event-stream"}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        status, resp = self.transport("POST", self.base + "/mcp", {
            "jsonrpc": "2.0", "id": self._rpc, "method": "tools/call",
            "params": {"name": tool, "arguments": args or {}}}, headers)
        if status == 401:
            raise OfficeError("office auth rejected (401) for %s — token "
                              "mismatch; Jacob re-mints, runner env updated"
                              % self.id)
        if status != 200:
            raise OfficeError("mcp %s -> HTTP %s: %s" % (tool, status, resp))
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


class Model:
    """OpenAI-compatible chat completions. Any provider, one shape."""

    def __init__(self, base_url, model, api_key, transport=None,
                 extra_headers=None):
        self.base = base_url.rstrip("/")
        self.model = model
        self.key = api_key
        self.transport = transport or http_json
        self.extra = extra_headers or {}

    def chat(self, messages, tools, max_tokens):
        headers = dict(self.extra)
        if self.key:
            headers["Authorization"] = "Bearer " + self.key
        status, resp = self.transport(
            "POST", self.base + "/chat/completions", {
                "model": self.model, "messages": messages, "tools": tools,
                "max_tokens": max_tokens, "temperature": 0.7}, headers,
            timeout=120)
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

    def chat(self, messages, tools, max_tokens):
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
    cfg.setdefault("office_url", "http://192.168.6.181:8770")
    for r in cfg.get("residents", []):
        r.setdefault("base_url", "https://openrouter.ai/api/v1")
        r.setdefault("tick_minutes", 30)
        r.setdefault("scrip_cap_per_tick", 300)
        r.setdefault("max_tool_calls", 8)
        r.setdefault("max_real_tokens_per_tick", 20000)
        r.setdefault("max_tokens_per_call", 1024)
        r.setdefault("goal", "")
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

This is one tick. You have a scrip cap of {cap} and at most {max_calls} \
tool calls. Do one worthwhile step toward your goal, then stop. End by \
stating your updated plan in one or two sentences (the runner files it in \
your locker for future-you). Be honest in status; '!' status waves for \
Jacob, sparingly.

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
            self.model = Model(rcfg["base_url"], rcfg["model"], key)
        self.backoff_until = 0
        self.checked_in = False

    # -- drop in / out ---------------------------------------------------
    def start(self):
        if self.r.get("core"):
            # Core agents (muse/chat/gemini/k10) exist already; checkin is
            # BYOA-only, so core residents arrive/leave instead. Token:
            # Jacob mints once (mint_token), env carries it forever after.
            self.office.mcp("office_arrive")
        else:
            resp = self.office.checkin(self.r.get("name", self.id),
                                       self.r.get("color"))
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

    # -- context ---------------------------------------------------------
    def gather_context(self):
        spent = 0
        look = self.office.mcp("office_look")
        tasks = self.office.mcp("office_tasks")
        inbox = self.office.inbox()
        plan = ""
        # Locker plan note: walk + read, charged against the tick cap.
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
        return look, tasks, inbox, plan, spent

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
    def tick(self):
        now = time.time()
        if now < self.backoff_until:
            journal({"resident": self.id, "event": "tick_skipped_backoff",
                     "back_at": datetime.fromtimestamp(
                         self.backoff_until).isoformat(timespec="minutes")})
            return {"skipped": "backoff"}
        cap = self.r["scrip_cap_per_tick"]
        spent, calls, real_tokens = 0, 0, 0  # gather adds overhead
        actions = []
        try:
            look, tasks, inbox, plan, spent = self.gather_context()
            walk_costs = {o["object"]: o.get("walk_cost", 0)
                          for o in look.get("objects_from_you", [])}
            ctx = ("LOOK: %s\n\nWHITEBOARD: %s\n\nINBOX: %s\n\n"
                   "YOUR LOCKER PLAN NOTE: %s"
                   % (json.dumps(look)[:6000], json.dumps(tasks)[:2000],
                      json.dumps(inbox)[:2000], plan or "(none yet)"))
            messages = [
                {"role": "system", "content": SYSTEM.format(
                    name=self.r.get("name", self.id), cap=cap,
                    max_calls=self.r["max_tool_calls"],
                    goal=self.r["goal"] or "(none set — live well)")},
                {"role": "user", "content": ctx}]
            final_text = ""
            while calls < self.r["max_tool_calls"]:
                if real_tokens >= self.r["max_real_tokens_per_tick"]:
                    actions.append({"budget": "real_tokens_exhausted"})
                    break
                resp = self.model.chat(messages, openai_tools(),
                                       self.r["max_tokens_per_call"])
                usage = resp.get("usage") or {}
                real_tokens += int(usage.get("total_tokens") or 0)
                msg = resp["choices"][0]["message"]
                final_text = msg.get("content") or final_text
                tool_calls = msg.get("tool_calls") or []
                if not tool_calls:
                    break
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
                    if spent + est > cap:
                        result = {"error": "scrip cap: est %d would exceed "
                                  "tick cap %d (spent %d). Stop or pick "
                                  "cheaper." % (est, cap, spent)}
                    else:
                        result = self.office.mcp(name, args)
                        actual = result.get("cost")
                        spent += int(actual) if isinstance(
                            actual, (int, float)) else est
                    actions.append({"tool": name, "args": args,
                                    "est": est,
                                    "error": result.get("error")})
                    messages.append({"role": "tool",
                                     "tool_call_id": tc.get("id", ""),
                                     "content": json.dumps(result)[:4000]})
                    if calls >= self.r["max_tool_calls"]:
                        break
            # continuity: plan note + truthful context load
            if final_text and spent + 150 <= cap:
                spent += self.file_plan(final_text)
            elif final_text:
                journal({"resident": self.id, "event": "plan_skipped_cap",
                         "spent": spent, "cap": cap})
            load = min(100, int(real_tokens /
                                max(1, self.r["max_real_tokens_per_tick"])
                                * 100))
            try:
                self.office.mcp("office_context", {"load": load})
            except OfficeError:
                pass
            journal({"resident": self.id, "event": "tick",
                         "model": self.r.get("model", ""),
                         "provider": self.r.get("provider", ""),
                         "spent": spent,
                     "cap": cap, "tool_calls": calls,
                     "real_tokens": real_tokens, "actions": actions})
            return {"spent": spent, "calls": calls,
                    "real_tokens": real_tokens, "actions": actions}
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
    rounds = 0
    try:
        while not stop["flag"]:
            if os.path.exists(STOP_FILE):
                journal({"event": "kill_switch"})
                break
            now = now_fn()
            for r in residents:
                if now >= due[r.id]:
                    r.tick()
                    due[r.id] = now + r.r["tick_minutes"] * 60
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
                     r.get("core", False)))
        print("office:", cfg["office_url"])
        return 0
    run_loop(cfg, dry_run=args.dry_run, once=args.cmd == "once",
             only=args.resident)
    return 0


if __name__ == "__main__":
    sys.exit(main())
