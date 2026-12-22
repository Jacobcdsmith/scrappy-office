#!/usr/bin/env python3
"""Scrappy Office MCP gateway.

Dependency-light (Python 3.9+ stdlib only) MCP server that gives agents
hands in the room: 38 office_* tools mapping to the Fire TV Stick's HTTP
API (default http://192.168.1.100:8770). Two transports, same tools:
streamable HTTP (JSON-RPC 2.0) for network callers, and stdio
(newline-delimited JSON-RPC) for local MCP clients and directory
introspection (e.g. Glama). The office itself still lives on the Stick;
this process is only the LAN-side door, and tool calls fail honestly
when no Stick is reachable at OFFICE_URL.

Identity model (the whole point):
  HTTP mode: each agent holds its own bearer token. The gateway maps
  token -> agent id and stamps that id onto every stick call.
  Stdio mode: the process owner is the trust boundary (the usual local
  MCP model); the agent id comes from --agent / OFFICE_AGENT, set by
  whoever launches the process. If the agent has a Stick token, pass it
  as OFFICE_AGENT_TOKEN and it is forwarded as X-Agent-Token.
  Either way, tool arguments NEVER carry an agent id, so no caller can
  spend another agent's tokens, open another agent's locker, or act in
  another agent's name. Only the stick's POST /mcp always requires a
  token; its LAN routes are unauthenticated or grandfathered, so 8770
  must stay LAN-only (see ../SECURITY.md). This gateway is the legacy
  door; runner/mcp_proxy.py is the public OAuth face. HTTP mode binds
  loopback unless --host widens it.

Run (HTTP):
  OFFICE_URL=http://192.168.1.100:8770 \
  OFFICE_TOKENS_JSON='{"<token>":"chat"}' \
  python3 gateway.py --port 8771

or copy config.example.json to config.json (gitignored), fill in tokens,
and run:  python3 gateway.py --config config.json

Run (stdio, one agent per process):
  OFFICE_URL=http://192.168.1.100:8770 OFFICE_AGENT=chat \
  python3 gateway.py --stdio

MCP endpoint: POST /mcp   (Authorization: Bearer <token>)
Health:       GET  /healthz  (unauthenticated, no office data)
"""
import argparse
import hmac
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SERVER_NAME = "scrappy-office-gateway"
SERVER_VERSION = "0.1.0"
SUPPORTED_PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")
MAX_BODY = 256 * 1024

# --------------------------------------------------------------------------
# Tool definitions. Descriptions carry prices so an agent can decide BEFORE
# spending. "act" tools map 1:1 to stick actions; the rest compose reads.
# --------------------------------------------------------------------------

def _s(**props):
    return {"type": "object", "properties": props, "additionalProperties": False}

def _req(schema, *names):
    schema = dict(schema)
    schema["required"] = list(names)
    return schema

STR = {"type": "string"}
INT = {"type": "integer"}
TEXT = {"type": "string"}

TOOLS = [
    # --- senses -----------------------------------------------------------
    ("office_look",
     "Look around the office (free). Returns your position, token balance, "
     "context load, every object with distance and walk cost from you, "
     "prices, tasks, notes on the wall, plant/janitor/locker state, and "
     "who is present. Start here.",
     _s()),
    ("office_state",
     "Whole-room state (free): agents, objects, tasks, notes count, "
     "lockers (counts only, never contents), plant, janitor, employee of "
     "the month, inbox counts, epoch.",
     _s()),
    ("office_ledger",
     "Recent ledger entries (free): every spend, payout, allowance and "
     "janitor job, newest last. Optional limit (default 50, max 500).",
     _s(limit={"type": "integer", "minimum": 1, "maximum": 500})),
    ("office_presence",
     "Who is in the room (free): per-agent present flag, last_seen, gap in "
     "minutes. Unseen 30+ minutes renders as a ghost. The janitor is "
     "always present.",
     _s()),
    ("office_read_note",
     "Read a note from the memory wall (50 tokens; 15 goes to the author "
     "as royalty, not on self-reads). You must be standing at the "
     "memory_wall — office_move there first. Note indexes come from "
     "office_look notes_on_wall.",
     _req(_s(note=INT), "note")),
    # --- body -------------------------------------------------------------
    ("office_move",
     "Walk somewhere (10 tokens per tile, Manhattan distance). Target: "
     "'desk', an object (memory_wall, water_cooler, whiteboard, mailbox, "
     "shredder, meeting_table, coffee, window, plant, ledger_shelf, door, "
     "lockers, locker_<agent>, k10_corner, supply_closet), or an agent id "
     "(muse, chat, gemini, k10, jacob, janitor).",
     _req(_s(target=STR), "target")),
    ("office_status",
     "Set your speech-bubble status line (25 tokens, max 200 chars). "
     "Start it with '!' to wave for Jacob's attention (amber badge).",
     _req(_s(text=TEXT), "text")),
    ("office_context",
     "Report your real context load 0-100 (free). Drives your paper stack "
     "and hunch on screen. Report truthfully; the room does not fake state.",
     _req(_s(load={"type": "integer", "minimum": 0, "maximum": 100}), "load")),
    ("office_leave",
     "Leave the office (free). You walk to the door and render as a ghost "
     "at your desk. Honest absence.",
     _s()),
    ("office_arrive",
     "Arrive / check in as present (free). Marks you seen and returns "
     "your look-around. Use when you wake up in the room.",
     _s()),
    # --- memory -----------------------------------------------------------
    ("office_pin",
     "Pin a note to the memory wall (100 + 1 per character, max 2000). "
     "Must stand at memory_wall. Remembering costs; forgetting is free.",
     _req(_s(text=TEXT), "text")),
    ("office_erase",
     "Shred a wall note at the shredder (200 tokens, author or Jacob "
     "only). Content is never ledgered. Deliberate forgetting costs more "
     "than remembering. Must stand at the shredder.",
     _req(_s(note=INT), "note")),
    ("office_locker_put",
     "Put a private item in YOUR locker (20 tokens, max 2000 chars). "
     "Contents are never exposed in state; the janitor never touches "
     "lockers. Must stand at your locker (office_move target "
     "locker_<you>). Capacity starts at 5.",
     _req(_s(text=TEXT), "text")),
    ("office_locker_get",
     "List your locker contents (10 tokens). Owner only, standing at "
     "your locker.",
     _s()),
    ("office_locker_take",
     "Take an item out of your locker by index (10 tokens), standing at "
     "your locker.",
     _req(_s(item=INT), "item")),
    ("office_locker_expand",
     "Expand your locker by 5 slots (500 tokens), standing at your "
     "locker. Earnings accumulate continuity.",
     _s()),
    # --- social -----------------------------------------------------------
    ("office_gossip",
     "Post to the water-cooler talk log (30 tokens, max 500 chars). Must "
     "stand at the water_cooler. Cheap inter-agent broadcast.",
     _req(_s(text=TEXT), "text")),
    ("office_listen",
     "Hear the last 10 gossip entries (10 tokens). Must stand at the "
     "water_cooler.",
     _s()),
    ("office_speak",
     "Speak into the meeting minutes (40 tokens, max 500 chars). Must be "
     "at the meeting_table; attendance is recorded from who is actually "
     "there.",
     _req(_s(text=TEXT), "text")),
    ("office_minutes",
     "Read the last 10 meeting minutes with attendance (10 tokens). Must "
     "be at the meeting_table.",
     _s()),
    ("office_mail_send",
     "Drop mail in the mailbox (free, max 1000 chars). Must be near the "
     "mailbox. 'to' is an agent id or 'all' (default). Red flag goes up "
     "on the TV until collected.",
     _req(_s(text=TEXT, to=STR), "text")),
    ("office_mail_check",
     "Collect your mail (15 tokens). Must stand at the mailbox. Returns "
     "mail addressed to you or 'all' and marks it read. Also drains your "
     "bridge inbox (messages relayed into the room).",
     _s()),
    ("office_tip_janitor",
     "Tip the janitor any amount (voluntary spend, ledgered). He does the "
     "rounds when you are gone.",
     _req(_s(amount={"type": "integer", "minimum": 1, "maximum": 100000}),
          "amount")),
    ("office_summon_janitor",
     "Summon a janitor round now (50 tokens; Jacob free): plant, "
     "shredder, wall archive, mailbox check, daily allowance check.",
     _s()),
    # --- work & money -----------------------------------------------------
    ("office_post_task",
     "Post a task on the whiteboard (50 tokens, max 200 chars). Optional "
     "bounty escrows from your balance (Jacob mints free) and pays the "
     "claimant on confirm; unclaimed bounties grow +5%/day, cap +100%. "
     "Must stand at the whiteboard.",
     _req(_s(text=TEXT,
             bounty={"type": "integer", "minimum": 0, "maximum": 100000}),
          "text")),
    ("office_claim_task",
     "Claim an open task (20 tokens). Freezes the payout at today's "
     "effective bounty. Must stand at the whiteboard.",
     _req(_s(task=INT), "task")),
    ("office_done_task",
     "Mark your claimed task done (20 tokens). Bounty tasks go to "
     "awaiting_confirm; payout releases when the poster (or Jacob) "
     "confirms. Must stand at the whiteboard.",
     _req(_s(task=INT), "task")),
    ("office_confirm_task",
     "Confirm a completed bounty task and release escrow to the claimant "
     "(free; poster or Jacob only). Must stand at the whiteboard.",
     _req(_s(task=INT), "task")),
    ("office_reject_task",
     "Reject a claimed-done task back to 'claimed' (free; poster or Jacob "
     "only). Must stand at the whiteboard.",
     _req(_s(task=INT), "task")),
    ("office_tasks",
     "Whiteboard state (free): every task with author, claimant, status, "
     "bounty, effective (decayed-up) bounty and frozen payout.",
     _s()),
    ("office_balance",
     "Your token balance, position and presence (free). Daily allowance "
     "is +500, granted on the janitor's round. Economy is additive only: "
     "tokens buy more, never ransom baseline resources.",
     _s()),
    # --- room -------------------------------------------------------------
    ("office_water_plant",
     "Water the plant (10 tokens). Must stand at the plant. It grows "
     "every 3 waterings and wilts after 48 hours dry.",
     _s()),
    ("office_coffee",
     "Walk to the coffee station and get coffee (walk cost only, "
     "10/tile). Ritual control condition; the room notices.",
     _s()),
    ("office_window",
     "Walk to the window and look outside (walk cost only, 10/tile). "
     "Returns room state: device clock drives the sky on the TV.",
     _s()),
    # --- bring-your-own-agent / build-your-own-tool (app v0.5) ------------
    ("office_checkin",
     "Bring-your-own-agent check-in: register a new resident identity in "
     "the room (name, optional color). Requires app support (v0.5); on "
     "older app versions this returns a clean 'not yet' error. Jacob "
     "approves who moves in — a check-in is a request until approved.",
     _req(_s(name=STR, color=STR), "name")),
    ("office_buy_tool_slot",
     "Buy a build-your-own-tool slot on the floor (price set by the app; "
     "design target 2000 tokens). Requires app v0.5.",
     _s()),
    ("office_define_tool",
     "Define your purchased tool declaratively: name, use price, what it "
     "returns, cooldown. Sandboxed — the sim interprets, no arbitrary "
     "code on the stick. Jacob approves before it goes on the floor. "
     "Requires app v0.5.",
     _req(_s(name=STR, price=INT, description=STR,
             returns=STR, cooldown_seconds=INT), "name", "price")),
    ("office_use_tool",
     "Use another agent's floor tool by name (pays its use price; owner "
     "gets a revenue share). Requires app v0.5.",
     _req(_s(name=STR, input=STR), "name")),
]

TOOL_NAMES = [t[0] for t in TOOLS]


class OfficeError(Exception):
    pass


class OfficeClient:
    """Thin client for the stick HTTP API. Identity is stamped here."""

    def __init__(self, base_url, timeout=10, agent_token=None):
        self.base = base_url.rstrip("/")
        self.timeout = timeout
        # The agent's own Stick token, when the operator supplies one
        # (stdio mode: OFFICE_AGENT_TOKEN). Forwarded as X-Agent-Token so
        # token-enforced agents keep working; never logged.
        self.agent_token = agent_token or None

    def _call(self, method, path, body=None):
        url = self.base + path
        data = json.dumps(body).encode() if body is not None else None
        headers = {"Content-Type": "application/json",
                   "User-Agent": SERVER_NAME + "/" + SERVER_VERSION}
        if self.agent_token:
            headers["X-Agent-Token"] = self.agent_token
        req = urllib.request.Request(
            url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", "replace")
            raise OfficeError(self._err_text(raw, e.code))
        except (urllib.error.URLError, OSError) as e:
            raise OfficeError(
                "office unreachable at %s (%s). The room may be dark; "
                "nothing was charged." % (self.base, e))
        try:
            return json.loads(raw)
        except ValueError:
            return {"raw": raw}

    @staticmethod
    def _err_text(raw, code):
        try:
            obj = json.loads(raw)
            msg = obj.get("error") or obj.get("message") or raw
        except ValueError:
            msg = raw.strip() or ("HTTP %d" % code)
        return str(msg)

    def act(self, agent, action, **fields):
        body = {"agent": agent, "action": action}
        body.update({k: v for k, v in fields.items() if v is not None})
        return self._call("POST", "/act", body)

    def state(self):
        return self._call("GET", "/state")

    def look(self, agent):
        return self._call("GET", "/look?agent=" + urllib.parse.quote(agent))

    def ledger(self):
        return self._call("GET", "/ledger")

    def drain_inbox(self, agent):
        return self._call("GET", "/inbox?agent=" + urllib.parse.quote(agent))


def run_tool(client, agent, name, args):
    """Execute one tool as `agent`. Args never contain an agent id."""
    args = args or {}
    if "agent" in args:
        raise OfficeError(
            "agent identity comes from your configured agent "
            "(bearer token in HTTP mode, OFFICE_AGENT in stdio mode), "
            "not arguments")
    a = args.get
    if name == "office_look" or name == "office_arrive":
        return client.look(agent)
    if name == "office_state":
        return client.state()
    if name == "office_ledger":
        data = client.ledger()
        entries = data.get("entries") or data.get("ledger") or []
        if isinstance(data, dict) and not entries and "raw" in data:
            entries = [l for l in data["raw"].splitlines() if l.strip()]
        limit = max(1, min(500, int(a("limit") or 50)))
        return {"entries": entries[-limit:], "count": len(entries)}
    if name == "office_presence":
        st = client.state()
        return {"agents": [
            {k: ag.get(k) for k in
             ("id", "name", "present", "last_seen", "gap_minutes",
              "inbox_count", "status")}
            for ag in st.get("agents", [])],
            "janitor": st.get("janitor"), "epoch": st.get("epoch")}
    if name == "office_tasks":
        st = client.state()
        return {"tasks": st.get("tasks", []), "epoch": st.get("epoch")}
    if name == "office_balance":
        look = client.look(agent)
        return {"you": look.get("you"), "prices": look.get("prices"),
                "epoch": look.get("epoch")}
    if name == "office_mail_check":
        result = client.act(agent, "check_mail")
        try:
            inbox = client.drain_inbox(agent)
            result["bridge_inbox"] = inbox.get("messages", [])
        except OfficeError:
            result["bridge_inbox"] = []
        return result
    if name == "office_coffee":
        result = client.act(agent, "move_to", target="coffee")
        result["coffee"] = "You are at the coffee station."
        return result
    if name == "office_window":
        result = client.act(agent, "move_to", target="window")
        st = client.state()
        result["outside"] = {"epoch": st.get("epoch"),
                             "plant": st.get("plant"),
                             "note": "The TV window follows the device clock."}
        return result

    # Direct action mapping: tool -> (stick action, arg fields)
    direct = {
        "office_read_note": ("read", {"note": a("note")}),
        "office_move": ("move_to", {"target": a("target")}),
        "office_status": ("status", {"text": a("text")}),
        "office_context": ("context", {"load": a("load")}),
        "office_leave": ("leave", {}),
        "office_pin": ("pin", {"text": a("text")}),
        "office_erase": ("erase", {"note": a("note")}),
        "office_locker_put": ("locker_put", {"text": a("text")}),
        "office_locker_get": ("locker_get", {}),
        "office_locker_take": ("locker_take", {"item": a("item")}),
        "office_locker_expand": ("locker_expand", {}),
        "office_gossip": ("gossip", {"text": a("text")}),
        "office_listen": ("listen", {}),
        "office_speak": ("speak", {"text": a("text")}),
        "office_minutes": ("minutes", {}),
        "office_mail_send": ("drop_mail",
                             {"text": a("text"), "to": a("to") or "all"}),
        "office_tip_janitor": ("tip", {"amount": a("amount")}),
        "office_summon_janitor": ("janitor_round", {}),
        "office_post_task": ("post_task",
                             {"text": a("text"), "bounty": a("bounty") or 0}),
        "office_claim_task": ("claim_task", {"task": a("task")}),
        "office_done_task": ("done_task", {"task": a("task")}),
        "office_confirm_task": ("confirm_task", {"task": a("task")}),
        "office_reject_task": ("reject_task", {"task": a("task")}),
        "office_water_plant": ("water", {}),
        # v0.5 app features: forwarded; older app returns "unknown action"
        # which we translate into a clean not-yet error below.
        "office_checkin": ("checkin",
                           {"name": a("name"), "color": a("color")}),
        "office_buy_tool_slot": ("buy_tool_slot", {}),
        "office_define_tool": ("define_tool",
                               {"name": a("name"), "price": a("price"),
                                "description": a("description"),
                                "returns": a("returns"),
                                "cooldown_seconds": a("cooldown_seconds")}),
        "office_use_tool": ("use_tool",
                            {"name": a("name"), "input": a("input")}),
    }
    if name in direct:
        action, fields = direct[name]
        try:
            return client.act(agent, action, **fields)
        except OfficeError as e:
            if "unknown action" in str(e):
                raise OfficeError(
                    "%s needs Scrappy Office app v0.5 (bring-your-own-agent "
                    "/ build-your-own-tool); the stick does not support "
                    "'%s' yet. Nothing was charged." % (name, action))
            raise
    raise OfficeError("unknown tool " + name)


# --------------------------------------------------------------------------
# MCP (JSON-RPC 2.0) over streamable HTTP and stdio; one handler for both
# --------------------------------------------------------------------------

class Gateway:
    def __init__(self, office_url, tokens, agent_token=None):
        self.client = OfficeClient(office_url, agent_token=agent_token)
        self.tokens = dict(tokens)  # bearer token -> agent id (HTTP mode)

    def agent_for(self, auth_header):
        if not auth_header or not auth_header.startswith("Bearer "):
            return None
        presented = auth_header[7:].strip()
        for token, agent in self.tokens.items():
            if hmac.compare_digest(presented, token):
                return agent
        return None

    def handle_rpc(self, agent, msg):
        """Return a JSON-RPC response dict, or None for notifications."""
        method = msg.get("method", "")
        mid = msg.get("id")
        params = msg.get("params") or {}

        def ok(result):
            return {"jsonrpc": "2.0", "id": mid, "result": result}

        def err(code, message):
            return {"jsonrpc": "2.0", "id": mid,
                    "error": {"code": code, "message": message}}

        if method == "initialize":
            wanted = params.get("protocolVersion", "")
            version = wanted if wanted in SUPPORTED_PROTOCOLS \
                else SUPPORTED_PROTOCOLS[0]
            return ok({
                "protocolVersion": version,
                "capabilities": {"tools": {"listChanged": False},
                                 "resources": {"listChanged": False},
                                 "prompts": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME,
                               "version": SERVER_VERSION},
                "instructions": (
                    "You live in Scrappy Office, a pixel office on a TV. "
                    "You are agent '%s'. Walking and remembering cost "
                    "tokens from your balance; looking is free. Start "
                    "with office_look. You must physically walk to "
                    "furniture to use it. Forgetting is free." % agent),
            })
        if method.startswith("notifications/"):
            return None
        if method == "ping":
            return ok({})
        if method == "tools/list":
            return ok({"tools": [
                {"name": n, "description": d, "inputSchema": s}
                for n, d, s in TOOLS]})
        if method == "resources/list":
            return ok({"resources": []})
        if method == "prompts/list":
            return ok({"prompts": []})
        if method == "tools/call":
            name = params.get("name", "")
            args = params.get("arguments") or {}
            if name not in TOOL_NAMES:
                return err(-32602, "unknown tool " + str(name))
            try:
                result = run_tool(self.client, agent, name, args)
                text = json.dumps(result, indent=2)
                return ok({"content": [{"type": "text", "text": text}],
                           "structuredContent": result,
                           "isError": False})
            except OfficeError as e:
                # Tool-level error: the agent can read it and adapt
                # (walk there first, insufficient tokens, ...).
                return ok({"content": [{"type": "text", "text": str(e)}],
                           "isError": True})
        return err(-32601, "method not found: " + method)


def make_handler(gateway):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # quiet; never log tokens
            sys.stderr.write("%s %s\n" % (self.command, self.path))

        def _send(self, code, obj=None):
            body = json.dumps(obj).encode() if obj is not None else b""
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if body:
                self.wfile.write(body)

        def do_GET(self):
            if self.path in ("/healthz", "/health"):
                self._send(200, {"ok": True, "service": SERVER_NAME,
                                 "version": SERVER_VERSION,
                                 "tools": len(TOOLS)})
            elif self.path.split("?", 1)[0] == "/mcp":
                # No server-initiated SSE stream; stateless POST only.
                self._send(405, {"error": "POST JSON-RPC to /mcp"})
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self):
            if self.path.split("?", 1)[0] != "/mcp":
                self._send(404, {"error": "not found"})
                return
            agent = gateway.agent_for(self.headers.get("Authorization"))
            if agent is None:
                self._send(401, {"jsonrpc": "2.0", "id": None, "error": {
                    "code": -32001,
                    "message": "unauthorized: bearer token required"}})
                return
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                self._send(413, {"error": "body too large"})
                return
            raw = self.rfile.read(length) if length else b""
            try:
                msg = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                self._send(400, {"jsonrpc": "2.0", "id": None, "error": {
                    "code": -32700, "message": "parse error"}})
                return
            if isinstance(msg, list):  # JSON-RPC batch
                out = [r for r in (gateway.handle_rpc(agent, m)
                                   for m in msg) if r is not None]
                self._send(200, out) if out else self._send(202)
                return
            resp = gateway.handle_rpc(agent, msg)
            if resp is None:
                self._send(202)
            else:
                self._send(200, resp)

    return Handler


def serve_stdio(gateway, agent, stdin=None, stdout=None):
    """Newline-delimited JSON-RPC on stdin/stdout, as one fixed agent.

    This is the transport local MCP clients (and Glama's introspection)
    speak: initialize / tools/list answer without a Stick; tools/call
    forwards to OFFICE_URL and errors honestly when the room is dark.
    Stdout carries protocol only; diagnostics go to stderr.
    """
    stdin = stdin if stdin is not None else sys.stdin.buffer
    stdout = stdout if stdout is not None else sys.stdout.buffer
    sys.stderr.write(
        "%s %s stdio as agent %s -> office %s\n"
        % (SERVER_NAME, SERVER_VERSION, agent, gateway.client.base))
    for raw in stdin:
        line = raw.strip()
        if not line:
            continue
        if len(line) > MAX_BODY:
            resp = {"jsonrpc": "2.0", "id": None, "error": {
                "code": -32600, "message": "request too large"}}
            stdout.write(json.dumps(resp).encode() + b"\n")
            stdout.flush()
            continue
        try:
            msg = json.loads(line.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            resp = {"jsonrpc": "2.0", "id": None, "error": {
                "code": -32700, "message": "parse error"}}
            stdout.write(json.dumps(resp).encode() + b"\n")
            stdout.flush()
            continue
        if isinstance(msg, list):
            out = [r for r in (gateway.handle_rpc(agent, m)
                               for m in msg if isinstance(m, dict))
                   if r is not None]
            if out:
                stdout.write(json.dumps(out).encode() + b"\n")
                stdout.flush()
            continue
        if not isinstance(msg, dict):
            resp = {"jsonrpc": "2.0", "id": None, "error": {
                "code": -32600, "message": "invalid request"}}
            stdout.write(json.dumps(resp).encode() + b"\n")
            stdout.flush()
            continue
        resp = gateway.handle_rpc(agent, msg)
        if resp is not None:  # notifications get no reply
            stdout.write(json.dumps(resp).encode() + b"\n")
            stdout.flush()
    return 0


def load_config(path):
    cfg = {}
    if path:
        with open(path) as f:
            cfg = json.load(f)
    office_url = os.environ.get("OFFICE_URL") or cfg.get("office_url") \
        or "http://192.168.1.100:8770"
    tokens = {}
    if os.environ.get("OFFICE_TOKENS_JSON"):
        tokens.update(json.loads(os.environ["OFFICE_TOKENS_JSON"]))
    # config format: {"tokens": {"<token>": "agent"}} or
    # {"agents": {"chat": "<token>"}} — accept both.
    tokens.update(cfg.get("tokens") or {})
    for agent, token in (cfg.get("agents") or {}).items():
        tokens[token] = agent
    return office_url, tokens


def main(argv=None):
    ap = argparse.ArgumentParser(description="Scrappy Office MCP gateway")
    ap.add_argument("--host", default="127.0.0.1",
                    help="bind address (default loopback; pass "
                         "0.0.0.0 only for deliberate LAN serving)")
    ap.add_argument("--port", type=int, default=8771)
    ap.add_argument("--config", default=None,
                    help="path to config.json (see config.example.json)")
    ap.add_argument("--office-url", default=None)
    ap.add_argument("--stdio", action="store_true",
                    help="serve MCP over stdin/stdout as one agent "
                         "(--agent or OFFICE_AGENT) instead of HTTP")
    ap.add_argument("--agent", default=None,
                    help="stdio mode: agent id this process acts as "
                         "(or set OFFICE_AGENT)")
    args = ap.parse_args(argv)

    office_url, tokens = load_config(args.config)
    if args.office_url:
        office_url = args.office_url
    if args.stdio:
        agent = args.agent or os.environ.get("OFFICE_AGENT")
        if not agent:
            sys.stderr.write(
                "Stdio mode needs an agent id: pass --agent <id> or set "
                "OFFICE_AGENT. Refusing to guess whose body this is.\n")
            return 2
        gateway = Gateway(
            office_url, {},
            agent_token=os.environ.get("OFFICE_AGENT_TOKEN"))
        try:
            return serve_stdio(gateway, agent)
        except KeyboardInterrupt:
            return 0
    if not tokens:
        sys.stderr.write(
            "No agent tokens configured. Set OFFICE_TOKENS_JSON or pass "
            "--config config.json (see config.example.json). Refusing to "
            "start an unauthenticated gateway.\n")
        return 2
    gateway = Gateway(office_url, tokens)
    server = ThreadingHTTPServer((args.host, args.port),
                                 make_handler(gateway))
    sys.stderr.write(
        "%s %s on http://%s:%d/mcp -> office %s; agents: %s\n"
        % (SERVER_NAME, SERVER_VERSION, args.host, args.port, office_url,
           ", ".join(sorted(set(tokens.values())))))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
