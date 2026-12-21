#!/usr/bin/env python3
"""Mock Scrappy Office stick API for gateway smoke tests.

Implements just enough of the v0.4 surface (/state /look /ledger /act
/inbox /outbox) with the real prices and position rules that matter for
plumbing tests, records every call, and deliberately rejects v0.5
actions (checkin/buy_tool_slot/define_tool/use_tool) with
"unknown action" exactly like the current app, so the gateway's clean
not-yet error path is exercised.

Run standalone: python3 mock_office.py --port 18770
Or import MockOffice and serve in a thread (smoke_test.py does this).
"""
import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

OBJECTS = {
    "memory_wall": [12, 1], "ledger_shelf": [21, 1], "coffee": [2, 1],
    "door": [12, 11], "k10_corner": [21, 10], "window": [2, 10],
    "water_cooler": [1, 5], "whiteboard": [19, 5], "mailbox": [10, 11],
    "shredder": [16, 3], "meeting_table": [18, 8], "plant": [5, 11],
    "supply_closet": [23, 12], "lockers": [16, 12],
    "locker_muse": [14, 12], "locker_chat": [15, 12],
    "locker_gemini": [16, 12], "locker_k10": [17, 12],
    "locker_jacob": [18, 12],
}
DESKS = {"muse": (6, 5), "chat": (10, 5), "gemini": (14, 5),
         "k10": (21, 10), "jacob": (12, 11), "janitor": (22, 12)}
PRICES = {"move_per_tile": 10, "pin": 100, "read_note": 50, "status": 25,
          "gossip": 30, "listen": 10, "post_task": 50, "claim_task": 20,
          "done_task": 20, "check_mail": 15, "erase": 200, "speak": 40,
          "minutes": 10, "water": 10, "janitor_round": 50,
          "locker_put": 20, "locker_get": 10, "locker_take": 10,
          "locker_expand": 500, "read_royalty_to_author": 15,
          "daily_allowance": 500}
KNOWN_ACTIONS = {
    "move_to", "pin", "read", "status", "context", "gossip", "listen",
    "post_task", "claim_task", "done_task", "confirm_task", "reject_task",
    "drop_mail", "check_mail", "erase", "speak", "minutes", "water",
    "janitor_round", "tip", "locker_put", "locker_get", "locker_take",
    "locker_expand", "employee_of_month", "leave",
}


class MockOffice:
    def __init__(self):
        self.calls = []          # (method, path, body) for assertions
        self.agents = {aid: {"id": aid, "name": aid.title(),
                             "x": x, "y": y, "tokens": 10000,
                             "present": True, "human": aid == "jacob",
                             "last_seen": 0, "gap_minutes": 0,
                             "inbox_count": 0, "context_load": 0,
                             "status": ""}
                       for aid, (x, y) in DESKS.items()}
        self.agents["jacob"]["tokens"] = 0
        self.agents["janitor"]["tokens"] = 50
        self.notes = [{"author": "muse", "text": "mock note", "time": 1}]
        self.tasks = []
        self.ledger = ["1 office opened epoch=1"]
        self.inbox = []

    def state(self):
        return {
            "office": "scrappy-office", "version": "0.4", "epoch": 1,
            "api_up": True, "persist_degraded": False,
            "grid": {"w": 24, "h": 13}, "objects": OBJECTS,
            "agents": list(self.agents.values()),
            "notes_on_wall": [{"i": i, "author": n["author"],
                               "time": n["time"], "chars": len(n["text"])}
                              for i, n in enumerate(self.notes)],
            "gossip_count": 0, "tasks": self.tasks, "mail_unread": 0,
            "minutes_count": 0, "shredder_bin": 0, "archived_notes": 0,
            "plant": {"waterings": 0, "last_watered": 0, "wilted": False,
                      "growth_stage": 0},
            "janitor": {"x": 22, "y": 12, "working": False,
                        "last_round": 0, "rounds_completed": 0,
                        "tasks_done_total": 0, "tips_received": 50,
                        "status": "Rounds done."},
            "lockers": {a: {"count": 0, "capacity": 5}
                        for a in ("muse", "chat", "gemini", "k10", "jacob")},
            "employee_of_the_month": {"agent": "", "month": ""},
            "inbox_counts": {a: 0 for a in self.agents},
            "outbox_count": 0, "ledger_entries": len(self.ledger),
        }

    def act(self, req):
        agent_id, action = req.get("agent"), req.get("action")
        if agent_id not in self.agents:
            return 400, {"error": "unknown agent %s" % agent_id}
        if agent_id == "janitor":
            return 400, {"error": "the janitor is not yours to drive"}
        if action not in KNOWN_ACTIONS:
            return 400, {"error": "unknown action %s" % action}
        a = self.agents[agent_id]
        r = {"ok": True, "agent": agent_id, "action": action}
        cost = 0
        if action == "move_to":
            target = req.get("target")
            if target == "desk":
                tx, ty = DESKS[agent_id]
            elif target in OBJECTS:
                tx, ty = OBJECTS[target]
            elif target in self.agents:
                tx, ty = self.agents[target]["x"], self.agents[target]["y"]
            else:
                return 400, {"error": "unknown target %s" % target}
            d = abs(a["x"] - tx) + abs(a["y"] - ty)
            cost = 0 if a["human"] else d * 10
            a["x"], a["y"] = tx, ty
            r.update(cost=cost, x=tx, y=ty)
        elif action == "status":
            cost = 0 if a["human"] else 25
            a["status"] = req.get("text", "")
            r["cost"] = cost
        elif action == "pin":
            if abs(a["x"] - 12) + abs(a["y"] - 1) > 1:
                return 400, {"error": "not at memory_wall; walk there first"}
            cost = 100 + len(req.get("text", ""))
            self.notes.append({"author": agent_id,
                               "text": req.get("text", ""), "time": 2})
            r.update(cost=cost, note_index=len(self.notes) - 1)
        elif action == "read":
            i = req.get("note", -1)
            if not (0 <= i < len(self.notes)):
                return 400, {"error": "no note %s" % i}
            cost = 50
            r.update(cost=cost, author=self.notes[i]["author"],
                     text=self.notes[i]["text"], royalty_paid=15)
        elif action == "leave":
            a["present"] = False
            r["cost"] = 0
        elif action == "post_task":
            bounty = req.get("bounty", 0)
            cost = 50 + (0 if a["human"] else bounty)
            self.tasks.append({"i": len(self.tasks), "text": req.get("text"),
                               "author": agent_id, "claimant": "",
                               "status": "open", "time": 3,
                               "bounty": bounty, "effective_bounty": bounty,
                               "payout": 0})
            r.update(cost=cost, task_index=len(self.tasks) - 1,
                     bounty=bounty)
        elif action == "check_mail":
            cost = 15
            r.update(cost=cost, mail=[])
        else:
            cost = {"gossip": 30, "listen": 10, "speak": 40, "minutes": 10,
                    "water": 10, "janitor_round": 50, "erase": 200,
                    "locker_put": 20, "locker_get": 10, "locker_take": 10,
                    "locker_expand": 500, "claim_task": 20,
                    "done_task": 20}.get(action, 0)
            if a["human"]:
                cost = 0
            r["cost"] = cost
            if action == "tip":
                r["cost"] = cost = req.get("amount", 0)
            if action == "locker_get":
                r["items"] = []
            if action == "listen":
                r["gossip"] = []
            if action == "minutes":
                r["minutes"] = []
        if not a["human"]:
            if a["tokens"] < cost:
                return 400, {"error": "insufficient tokens"}
            a["tokens"] -= cost
        self.ledger.append("9 %s %s cost=%d" % (agent_id, action, cost))
        r.update(tokens=a["tokens"], epoch=1)
        return 200, r


def make_handler(office):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, code, obj):
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            u = urlparse(self.path)
            office.calls.append(("GET", self.path, None))
            if u.path in ("/", "/state"):
                self._send(200, office.state())
            elif u.path == "/look":
                agent = parse_qs(u.query).get("agent", ["muse"])[0]
                if agent not in office.agents:
                    self._send(400, {"error": "unknown agent " + agent})
                    return
                st = office.state()
                a = office.agents[agent]
                a["present"] = True
                st["you"] = {"id": agent, "x": a["x"], "y": a["y"],
                             "tokens": a["tokens"],
                             "context_load": a["context_load"],
                             "present": True, "gap_ms": 0}
                st["objects_from_you"] = [
                    {"object": k,
                     "distance": abs(a["x"] - v[0]) + abs(a["y"] - v[1]),
                     "walk_cost": (abs(a["x"] - v[0])
                                   + abs(a["y"] - v[1])) * 10}
                    for k, v in OBJECTS.items()]
                st["prices"] = PRICES
                self._send(200, st)
            elif u.path == "/ledger":
                self._send(200, {"entries": office.ledger})
            elif u.path == "/inbox":
                agent = parse_qs(u.query).get("agent", [""])[0]
                msgs = [m for m in office.inbox if m["to"] == agent]
                office.inbox = [m for m in office.inbox
                                if m["to"] != agent]
                self._send(200, {"ok": True, "agent": agent,
                                 "messages": msgs, "epoch": 1})
            elif u.path == "/outbox":
                self._send(200, {"ok": True, "messages": [], "epoch": 1})
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            try:
                body = json.loads(raw.decode())
            except ValueError:
                body = {}
            office.calls.append(("POST", self.path, body))
            if self.path == "/act":
                code, obj = office.act(body)
                self._send(code, obj)
            elif self.path == "/inbox":
                office.inbox.append({"from": body.get("from"),
                                     "to": body.get("to"),
                                     "text": body.get("text"), "time": 4})
                self._send(200, {"ok": True, "to": body.get("to"),
                                 "inbox_count": 1, "epoch": 1})
            elif self.path == "/outbox":
                self._send(200, {"ok": True, "from": body.get("from"),
                                 "outbox_count": 1, "epoch": 1})
            else:
                self._send(404, {"error": "not found"})

    return Handler


def serve(port=0):
    office = MockOffice()
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(office))
    return office, server


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=18770)
    args = ap.parse_args()
    _, server = serve(args.port)
    print("mock office on http://127.0.0.1:%d" % args.port)
    server.serve_forever()
