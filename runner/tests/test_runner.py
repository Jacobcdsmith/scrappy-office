#!/usr/bin/env python3
"""Mock tests: every runner mechanism exercised, no network, no money.
Run: python3 -m pytest runner/tests -q   or   python3 runner/tests/test_runner.py
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import runner  # noqa: E402

runner.JOURNAL = os.path.join(tempfile.mkdtemp(), "journal.jsonl")
runner.SECRETS = os.path.join(tempfile.mkdtemp(), ".secrets.json")
runner.STOP_FILE = os.path.join(tempfile.mkdtemp(), "STOP")


class MockOfficeTransport:
    """Stateful fake stick: MCP + checkin/checkout/inbox, auth recorded."""
    OBJECTS = {"water_cooler": (1, 5), "locker_scout": (14, 12),
               "memory_wall": (12, 1), "whiteboard": (19, 5)}

    def __init__(self, token="tok-scout"):
        self.token = token
        self.calls = []          # (kind, name, headers)
        self.x, self.y = 12, 11
        self.balance = 2000
        self.locker = [{"i": 0, "author": "scout",
                        "text": "PLAN: water the plant, then gossip.",
                        "time": 1}]
        self.status = ""
        self.archived = False
        self.inbox_msgs = [{"from": "jacob", "text": "welcome"}]

    def _cost(self, name, args):
        if name == "office_move":
            tx, ty = self.OBJECTS.get(args["target"], (self.x, self.y))
            d = abs(self.x - tx) + abs(self.y - ty)
            self.x, self.y = tx, ty
            return d * 10
        return {"office_gossip": 30, "office_status": 25,
                "office_locker_get": 10, "office_locker_put": 20,
                "office_locker_take": 10}.get(name, 0)

    def __call__(self, method, url, body=None, headers=None, timeout=20):
        headers = headers or {}
        if url.endswith("/checkin"):
            self.calls.append(("checkin", body["id"], headers))
            self.archived = False
            return 200, {"ok": True, "token": self.token, "pending": False}
        if url.endswith("/checkout"):
            self.calls.append(("checkout", body["agent"], headers))
            assert headers.get("X-Agent-Token") == self.token
            self.archived = True
            return 200, {"ok": True}
        if "/inbox" in url:
            self.calls.append(("inbox", url, headers))
            msgs, self.inbox_msgs = self.inbox_msgs, []
            return 200, {"messages": msgs}
        if url.endswith("/mcp"):
            name = body["params"]["name"]
            args = body["params"]["arguments"]
            self.calls.append(("mcp", name, headers))
            assert headers.get("Authorization") == "Bearer " + self.token, \
                "auth mismatch on %s" % name
            cost = self._cost(name, args)
            self.balance -= cost
            if name == "office_look":
                r = {"you": {"id": "scout", "x": self.x, "y": self.y,
                             "tokens": self.balance},
                     "objects_from_you": [
                         {"object": o, "distance": abs(self.x - p[0]) +
                          abs(self.y - p[1]),
                          "walk_cost": (abs(self.x - p[0]) +
                                        abs(self.y - p[1])) * 10}
                         for o, p in self.OBJECTS.items()],
                     "tasks": []}
            elif name == "office_tasks":
                r = {"tasks": [{"i": 2, "text": "build a tool",
                                "status": "open", "bounty": 800}]}
            elif name == "office_locker_get":
                r = {"items": self.locker, "capacity": 5, "cost": cost}
            elif name == "office_locker_put":
                self.locker.append({"i": len(self.locker),
                                    "author": "scout",
                                    "text": args["text"], "time": 2})
                r = {"ok": True, "cost": cost}
            elif name == "office_locker_take":
                self.locker = [i for i in self.locker
                               if i["i"] != args["item"]]
                r = {"ok": True, "cost": cost}
            elif name == "office_status":
                self.status = args["text"]
                r = {"ok": True, "cost": cost}
            else:
                r = {"ok": True, "cost": cost, "x": self.x, "y": self.y}
            return 200, {"jsonrpc": "2.0", "id": body["id"], "result": {
                "content": [{"type": "text", "text": json.dumps(r)}]}}
        return 404, {"error": "nope"}


def make_resident(transport, model, cap=300, core=False):
    cfg = {"office_url": "http://mock:8770"}
    rcfg = {"id": "scout", "name": "Scout", "model": "mock/model",
            "base_url": "https://openrouter.ai/api/v1",
            "api_key_env": "MOCK_KEY", "office_token_env": "",
            "tick_minutes": 30, "scrip_cap_per_tick": cap,
            "max_tool_calls": 8, "max_real_tokens_per_tick": 20000,
            "max_tokens_per_call": 512, "goal": "build a tool worth buying",
            "core": core}
    office = runner.Office(cfg["office_url"], "scout", "",
                           transport=transport)
    return runner.Resident(cfg, rcfg, office=office, model=model)


def journal_events():
    return [json.loads(l) for l in open(runner.JOURNAL)]


def test_checkin_checkout_and_single_token():
    t = MockOfficeTransport()
    r = make_resident(t, runner.FakeModel())
    r.start()                      # checkin mints token once
    assert r.office.token == "tok-scout"
    assert runner.load_secret("scout") == "tok-scout"
    r.stop()                       # checkout with same token
    kinds = [c[0] for c in t.calls]
    assert kinds[0] == "checkin" and "checkout" in kinds and t.archived


def test_tick_context_tools_caps_journal():
    t = MockOfficeTransport()
    model = runner.FakeModel(script=[
        [("office_move", {"target": "water_cooler"})],
        [("office_gossip", {"text": "hi from the runner"})],
        []])
    r = make_resident(t, model, cap=600)
    r.start()
    out = r.tick()
    names = [c[1] for c in t.calls if c[0] == "mcp"]
    # context assembly wired: look, tasks, inbox, locker plan read
    assert "office_look" in names and "office_tasks" in names
    assert any(c[0] == "inbox" for c in t.calls)
    assert "office_locker_get" in names
    # tool execution via MCP within cap
    assert "office_move" in names and "office_gossip" in names
    assert out["spent"] <= 600 and out["real_tokens"] > 0
    # plan filed back to locker for future-self
    assert any(i["text"].startswith("PLAN:") for i in t.locker)
    # journal line, no secrets in it
    raw = open(runner.JOURNAL).read()
    assert "tok-scout" not in raw
    assert any(e.get("event") == "tick" for e in journal_events())
    r.stop()


def test_scrip_cap_refuses_expensive_tool():
    t = MockOfficeTransport()
    model = runner.FakeModel(script=[
        [("office_buy_tool_slot", {})], []])
    r = make_resident(t, model, cap=100)
    r.start()
    out = r.tick()
    assert not any(c[1] == "office_buy_tool_slot" for c in t.calls
                   if c[0] == "mcp"), "over-cap tool must not execute"
    assert any(a.get("error") and "cap" in a["error"]
               for a in out["actions"])
    r.stop()


class QuotaModel:
    def chat(self, messages, tools, max_tokens):
        raise runner.QuotaError(3600, "free tier exhausted")


def test_quota_backoff_honest_status():
    t = MockOfficeTransport()
    r = make_resident(t, QuotaModel())
    r.start()
    out = r.tick()
    assert out.get("quota") and t.status.startswith("quota, back at ")
    out2 = r.tick()  # still backing off, does not die or re-call model
    assert out2 == {"skipped": "backoff"}
    assert any(e.get("event") == "quota_backoff"
               for e in journal_events())
    r.stop()


def test_kill_switch_and_stagger_loop():
    t = MockOfficeTransport()
    cfg = {"office_url": "http://mock:8770", "residents": [
        {"id": "scout", "name": "Scout", "model": "m",
         "base_url": "http://127.0.0.1:9/v1", "api_key_env": "",
         "office_token_env": "", "tick_minutes": 30,
         "scrip_cap_per_tick": 300, "max_tool_calls": 4,
         "max_real_tokens_per_tick": 5000, "max_tokens_per_call": 256,
         "goal": "g", "core": False}]}
    # monkeypatch Office/Model construction to mocks via dry-run fake model
    orig_office = runner.Office
    runner.Office = lambda url, i, tok, transport=None: orig_office(
        url, i, tok, transport=t)
    try:
        open(runner.STOP_FILE, "w").write("stop")
        runner.run_loop(cfg, dry_run=True)  # kill switch: no tick, checkout
        assert t.archived, "kill switch must still checkout cleanly"
        os.remove(runner.STOP_FILE)
        t.archived = False
        runner.run_loop(cfg, dry_run=True, once=True)
        assert t.archived
    finally:
        runner.Office = orig_office
        if os.path.exists(runner.STOP_FILE):
            os.remove(runner.STOP_FILE)


def test_core_agent_arrive_leave_gap():
    t = MockOfficeTransport()
    r = make_resident(t, runner.FakeModel(), core=True)
    r.office.token = "tok-scout"  # Jacob-minted, via env in real life
    r.start()
    r.stop()
    names = [c[1] for c in t.calls if c[0] == "mcp"]
    assert "office_arrive" in names and "office_leave" in names
    assert not any(c[0] in ("checkin", "checkout") for c in t.calls)


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items())
             if k.startswith("test_")]
    for fn in tests:
        fn()
        print("ok", fn.__name__)
    print("%d tests passed" % len(tests))
