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
        self.talk_unread = 0
        self.arm_talk_after_tick = False
        self.tasks_list = [{"i": 2, "text": "build a tool",
                            "status": "open", "bounty": 800}]

    def _cost(self, name, args):
        if name == "office_move":
            tx, ty = self.OBJECTS.get(args["target"], (self.x, self.y))
            d = abs(self.x - tx) + abs(self.y - ty)
            self.x, self.y = tx, ty
            return d * 10
        return {"office_gossip": 30, "office_status": 25,
                "office_locker_get": 10, "office_locker_put": 20,
                "office_locker_take": 10, "office_talk": 20,
                "office_talk_inbox": 10}.get(name, 0)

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
        if url.endswith("/state"):
            self.calls.append(("state", url, headers))
            return 200, {"agents": [{"id": "scout",
                                     "talk_unread": self.talk_unread}]}
        if "/inbox" in url:
            self.calls.append(("inbox", url, headers))
            msgs, self.inbox_msgs = self.inbox_msgs, []
            return 200, {"messages": msgs}
        if url.endswith("/mcp") and body.get("method") == "tools/list":
            self.calls.append(("tools/list", url, headers))
            return 200, {"jsonrpc": "2.0", "id": body["id"], "result": {
                "tools": [], "reachable_tools": []}}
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
                             "tokens": self.balance,
                             "talk_unread": self.talk_unread},
                     "objects_from_you": [
                         {"object": o, "distance": abs(self.x - p[0]) +
                          abs(self.y - p[1]),
                          "walk_cost": (abs(self.x - p[0]) +
                                        abs(self.y - p[1])) * 10}
                         for o, p in self.OBJECTS.items()],
                     "tasks": []}
            elif name == "office_tasks":
                r = {"tasks": self.tasks_list}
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
            elif name == "office_talk_inbox":
                self.talk_unread = 0
                r = {"messages": [{"from": "jacob", "text": "hey scout"}],
                     "cost": cost}
            elif name == "office_context":
                if self.arm_talk_after_tick:
                    self.arm_talk_after_tick = False
                    self.talk_unread = 1  # talk lands after heartbeat
                r = {"ok": True, "cost": cost}
            elif name == "office_pin" and getattr(
                    self, "refuse_pin", False):
                # uncharged server refusal shape (safeguards.is_refusal)
                r = {"error": "too far: memory_wall (6E4N) - "
                              "walk there first"}
            elif name == "office_status":
                self.status = args["text"]
                r = {"ok": True, "cost": cost}
            else:
                r = {"ok": True, "cost": cost, "x": self.x, "y": self.y}
            return 200, {"jsonrpc": "2.0", "id": body["id"], "result": {
                "content": [{"type": "text", "text": json.dumps(r)}]}}
        return 404, {"error": "nope"}


def make_resident(transport, model, cap=300, core=False,
                  base_url="https://openrouter.ai/api/v1",
                  max_tokens_per_call=512, max_tool_calls=8):
    cfg = {"office_url": "http://mock:8770"}
    rcfg = {"id": "scout", "name": "Scout", "model": "mock/model",
            "base_url": base_url,
            "api_key_env": "MOCK_KEY", "office_token_env": "",
            "tick_minutes": 30, "scrip_cap_per_tick": cap,
            "max_tool_calls": max_tool_calls,
            "max_real_tokens_per_tick": 20000,
            "max_tokens_per_call": max_tokens_per_call,
            "goal": "build a tool worth buying",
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


def test_talk_state_tools_and_spontaneous_prompt():
    names = [t[0] for t in runner.TOOLS]
    for n in ("office_face", "office_talk", "office_talk_inbox",
              "office_handoff", "office_collab_start", "office_collab_join",
              "office_collab_post", "office_collab_read",
              "office_collab_done"):
        assert n in names, n
    assert "spontaneously initiate" in runner.SYSTEM
    assert runner.TOOL_COST["office_talk"] == 20
    assert runner.TOOL_COST["office_face"] == 0

def test_tick_single_flight_lock():
    t = MockOfficeTransport()
    r = make_resident(t, runner.FakeModel())
    lock = os.path.join(runner.HERE, ".tick-scout.lock")
    open(lock, "w").write("99999")
    try:
        assert r.tick() == {"skipped": "busy"}
    finally:
        os.remove(lock)


def test_heartbeat_free_presence_no_bounty():
    # 500/day allowance vs 96 heartbeats/day: heartbeat must not
    # spend on paid actions when no bounty is worth claiming,
    # and must not file the plan note to the locker hourly.
    t = MockOfficeTransport()
    t.tasks_list = []
    model = runner.FakeModel(script=[
        [("office_status", {"text": "tending"})], []])
    r = make_resident(t, model, cap=300)
    r.plan_cache = "cached plan"  # skip first-tick locker read
    r.start()
    out = r.tick(trigger="heartbeat")
    assert not any(c[1] == "office_status" for c in t.calls
                   if c[0] == "mcp"), "paid heartbeat action must not run"
    assert out["spent"] == 0, out
    assert not any(c[1] == "office_locker_put" for c in t.calls
                   if c[0] == "mcp"), "plan filing is daily, not hourly"
    r.stop()


def test_event_talk_tick_cooldown_and_ceiling():
    def run(max_event):
        t = MockOfficeTransport()
        t.arm_talk_after_tick = True
        cfg = {"office_url": "http://mock:8770", "residents": [
            {"id": "scout", "name": "Scout", "model": "scout-local",
             "base_url": "http://127.0.0.1:1234/v1", "api_key_env": "",
             "office_token_env": "", "tick_minutes": 15,
             "scrip_cap_per_tick": 300, "max_tool_calls": 3,
             "max_real_tokens_per_tick": 9000,
             "max_tokens_per_call": 256, "goal": "tend", "core": False,
             "event_poll_seconds": 20, "event_cooldown_minutes": 2,
             "max_event_ticks_per_hour": max_event}]}
        orig = runner.Office
        runner.Office = lambda url, i, tok, transport=None: orig(
            url, i, tok, transport=t)
        clock = [1700000000.0]
        before = len(journal_events())
        try:
            runner.run_loop(
                cfg, dry_run=True, max_rounds=40,
                sleep=lambda s: clock.__setitem__(0, clock[0] + s),
                now_fn=lambda: clock[0])
        finally:
            runner.Office = orig
        return journal_events()[before:]
    ev = run(12)
    triggers = [e.get("trigger") for e in ev if e.get("event") == "tick"]
    # heartbeat first, talk deferred by 2m cooldown, then talk tick
    # well before the 15m heartbeat would have fired again
    assert triggers == ["heartbeat", "talk"], triggers
    caps = [e.get("cap") for e in ev if e.get("event") == "tick"]
    # heartbeat: gather overhead (40) + 60 bounty-claim room,
    # since the mock board has an open 800 bounty; talk: 200
    assert caps == [100, 200], caps
    assert any(e.get("event") == "talk_tick_deferred" for e in ev)
    ev0 = run(0)  # hourly ceiling 0: talk never event-ticks
    assert [e.get("trigger") for e in ev0
            if e.get("event") == "tick"] == ["heartbeat"]


def make_local_resident(transport, model, **kw):
    kw.setdefault("cap", 2000)
    kw.setdefault("max_tokens_per_call", 256)
    r = make_resident(transport, model,
                      base_url="http://127.0.0.1:1234/v1", **kw)
    assert r.local
    r.plan_cache = "cached plan"  # skip first-tick locker walk
    r.start()
    return r


def thinking_flags(model):
    return [c["thinking"] for c in model.calls_log]


def test_local_normal_tick_stays_no_think():
    t = MockOfficeTransport()
    model = runner.FakeModel(script=[
        [("office_move", {"target": "water_cooler"})],
        [("office_gossip", {"text": "hi"})], []])
    r = make_local_resident(t, model)
    r.tick()
    assert thinking_flags(model) == [False, False, False]
    assert [c["max_tokens"] for c in model.calls_log] == [256] * 3
    assert r.thinking_turns == 0 and not r.think_next_turn
    r.stop()


def test_two_consecutive_refusals_one_capped_thinking_turn():
    t = MockOfficeTransport()
    t.refuse_pin = True
    # different args each time: refusal trigger isolated from
    # the repeated-verb trigger. Normal budget 4096 proves the
    # thinking turn is hard-capped below it.
    model = runner.FakeModel(script=[
        [("office_pin", {"text": "a"})],
        [("office_pin", {"text": "bb"})],
        [("office_move", {"target": "water_cooler"})], []])
    r = make_local_resident(t, model, max_tokens_per_call=4096)
    r.tick()
    assert thinking_flags(model) == [False, False, True, False]
    assert model.calls_log[2]["max_tokens"] == \
        runner.THINKING_TURN_MAX_TOKENS < 4096
    assert model.calls_log[3]["max_tokens"] == 4096  # back to normal
    assert r.thinking_turns == 1 and not r.think_next_turn
    assert r.consecutive_refusals == 0
    r.stop()


def test_single_refusal_and_broken_streak_never_think():
    t = MockOfficeTransport()
    t.refuse_pin = True
    model = runner.FakeModel(script=[
        [("office_pin", {"text": "a"})],          # refusal 1
        [("office_move", {"target": "water_cooler"})],  # breaks streak
        [("office_pin", {"text": "bb"})],         # refusal 1 again
        []])
    r = make_local_resident(t, model)
    r.tick()
    assert thinking_flags(model) == [False] * 4
    assert r.thinking_turns == 0
    r.stop()


def test_repeated_verb_one_thinking_turn_then_reset():
    t = MockOfficeTransport()
    model = runner.FakeModel(script=[
        [("office_move", {"target": "water_cooler"})],
        [("office_move", {"target": "water_cooler"})],  # exact repeat
        [("office_gossip", {"text": "unstuck"})], []])
    r = make_local_resident(t, model)
    r.tick()
    assert thinking_flags(model) == [False, False, True, False]
    assert model.calls_log[2]["max_tokens"] == \
        runner.THINKING_TURN_MAX_TOKENS
    assert r.thinking_turns == 1 and not r.think_next_turn
    r.stop()


def test_thinking_turn_pending_across_tick_boundary():
    t = MockOfficeTransport()
    t.refuse_pin = True
    model = runner.FakeModel(script=[
        [("office_pin", {"text": "a"})],
        [("office_pin", {"text": "bb"})],   # tick ends here (2 calls)
        [("office_move", {"target": "water_cooler"})], []])
    r = make_local_resident(t, model, max_tool_calls=2)
    r.tick()
    assert thinking_flags(model) == [False, False]
    assert r.think_next_turn  # scheduled, not lost at tick end
    r.tick()
    assert thinking_flags(model) == [False, False, True, False]
    assert r.thinking_turns == 1
    r.stop()


def test_one_tool_call_per_turn_enforced_with_note():
    t = MockOfficeTransport()
    model = runner.FakeModel(script=[
        [("office_move", {"target": "water_cooler"}),
         ("office_gossip", {"text": "second"}),
         ("office_status", {"text": "third"})],
        []])
    r = make_local_resident(t, model)
    out = r.tick()
    names = [c[1] for c in t.calls if c[0] == "mcp"]
    assert "office_move" in names
    assert "office_gossip" not in names
    assert "office_status" not in names
    assert out["actions"][0]["dropped_tool_calls"] == 2
    # next request: assistant msg truncated to 1 call (no orphan
    # ids), tool result carries the exact note
    msgs = model.calls_log[1]["messages"]
    assistant = [m for m in msgs if m.get("role") == "assistant"][-1]
    assert len(assistant["tool_calls"]) == 1
    tool_msgs = [m for m in msgs if m.get("role") == "tool"]
    assert len(tool_msgs) == 1
    assert runner.ONE_CALL_NOTE in tool_msgs[0]["content"]
    assert runner.ONE_CALL_NOTE == \
        "Only ran the first action; one per turn."
    r.stop()


def test_model_chat_think_switches():
    bodies = []

    def transport(method, url, body=None, headers=None, timeout=20):
        bodies.append(body)
        return 200, {"choices": [{"message": {"role": "assistant",
                                              "content": "ok"}}]}

    m = runner.Model("http://127.0.0.1:1234/v1", "scout-local", "",
                     transport=transport)
    msgs = [{"role": "system", "content": "You are Scout."},
            {"role": "user", "content": "tick"}]
    m.chat(msgs, [], 256, thinking=False)
    assert bodies[-1]["chat_template_kwargs"] == \
        {"enable_thinking": False}
    assert bodies[-1]["messages"][0]["content"].endswith("/no_think")
    m.chat(msgs, [], runner.THINKING_TURN_MAX_TOKENS, thinking=True)
    assert bodies[-1]["chat_template_kwargs"] == \
        {"enable_thinking": True}
    assert bodies[-1]["messages"][0]["content"].endswith("/think")
    assert not bodies[-1]["messages"][0]["content"].endswith("/no_think")
    assert bodies[-1]["max_tokens"] == runner.THINKING_TURN_MAX_TOKENS
    # caller's messages untouched; no switch when thinking=None
    assert msgs[0]["content"] == "You are Scout."
    m.chat(msgs, [], 256)
    assert "chat_template_kwargs" not in bodies[-1]
    assert bodies[-1]["messages"][0]["content"] == "You are Scout."


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items())
             if k.startswith("test_")]
    for fn in tests:
        fn()
        print("ok", fn.__name__)
    print("%d tests passed" % len(tests))
