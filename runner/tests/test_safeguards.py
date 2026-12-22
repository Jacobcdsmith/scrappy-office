#!/usr/bin/env python3
"""Safeguards tests: cache-vs-gating, listChanged recovery, wake floor.
Run: python3 -m pytest runner/tests/test_safeguards.py -q
"""
import json
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import runner  # noqa: E402
import safeguards  # noqa: E402
import measure_tools  # noqa: E402

runner.JOURNAL = os.path.join(tempfile.mkdtemp(), "journal.jsonl")


class FakeMcpClient:
    """Fake office MCP: position-dependent list, felt refusals."""

    def __init__(self):
        self.at_wall = False
        self.calls = []
        self.lists = 0
        self.charged = 0

    def list_tools(self, mode="gated"):
        self.lists += 1
        names = ["office_move", "office_sense"]
        if mode == "all" or self.at_wall:
            names.append("office_pin")
        tools = [{"name": n, "description": n,
                  "inputSchema": {"type": "object"}} for n in names]
        return tools, (["office_pin"] if self.at_wall else [])

    def mcp(self, tool, args=None):
        self.calls.append(tool)
        if tool == "office_pin" and not self.at_wall:
            if getattr(self, "arrive_after_refusal", False):
                self.at_wall = True  # concurrent move lands pre-relist
            return {"error": "too far: memory_wall (6E4N) - walk there first"}
        if tool == "office_pin":
            self.charged += 100
            return {"ok": True, "cost": 100,
                    "delta": {"reachable_tools": ["office_pin"]}}
        if tool == "office_move":
            self.at_wall = True
            return {"ok": True, "cost": 100,
                    "delta": {"reachable_tools": ["office_pin"]}}
        if tool == "office_sense":
            return {"sensory": "Same quiet room.", "unchanged": True,
                    "wake": False}
        return {"error": "insufficient tokens: have 1 need 2000"}


def make_resident(office, mode="gated", **rcfg_extra):
    rcfg = {"id": "scout", "name": "Scout", "model": "m",
            "base_url": "http://127.0.0.1:9/v1", "goal": "g",
            "tools_mode": mode, "tick_minutes": 30,
            "scrip_cap_per_tick": 300, "max_tool_calls": 4,
            "max_real_tokens_per_tick": 5000, "max_tokens_per_call": 256}
    rcfg.update(rcfg_extra)
    return runner.Resident({"office_url": "http://mock:8770"}, rcfg,
                           office=office, model=runner.FakeModel())


def test_list_changed_relist_on_delta():
    office = FakeMcpClient()
    r = make_resident(office)
    r.refresh_tools(reason="initial")
    assert "office_pin" not in r.tool_cache.names
    out = r.execute_tool("office_move", {"target": "memory_wall"})
    assert out["ok"] and office.lists == 2, "delta reach change re-lists"
    assert "office_pin" in r.tool_cache.names
    assert r.tool_cache.list_changed_events == 1


def test_stale_refusal_recovery_retries_once_when_present():
    office = FakeMcpClient()
    r = make_resident(office)
    r.refresh_tools(reason="initial")     # stale: pin hidden, far
    office.arrive_after_refusal = True     # move lands before re-list
    out = r.execute_tool("office_pin", {"text": "hi"})
    assert out["ok"] and r.tool_cache.refusals == 1
    assert r.tool_cache.recoveries == 1
    assert office.calls.count("office_pin") == 2  # refusal + one retry


def test_refusal_no_retry_when_still_far():
    office = FakeMcpClient()
    r = make_resident(office)
    r.refresh_tools(reason="initial")
    out = r.execute_tool("office_pin", {"text": "hi"})
    assert out["error"].startswith("too far:")
    assert office.calls.count("office_pin") == 1, "no blind retry"
    assert r.tool_cache.recoveries == 0


def test_charged_error_never_retried():
    office = FakeMcpClient()
    r = make_resident(office)
    out = r.execute_tool("office_buy_tool_slot", {})
    assert "insufficient" in out["error"]
    assert office.calls.count("office_buy_tool_slot") == 1
    assert office.lists == 0, "non-refusal errors do not re-list"


def test_all_mode_retry_requires_reachable():
    office = FakeMcpClient()
    r = make_resident(office, mode="all")
    r.refresh_tools(reason="initial")
    assert "office_pin" in r.tool_cache.names  # all 48-style list
    out = r.execute_tool("office_pin", {"text": "hi"})
    assert out["error"].startswith("too far:")
    assert office.calls.count("office_pin") == 1, \
        "presence in all-list is not reach; no retry"


def test_wake_floor_nudge_idle_deadline_override_quiet():
    quiet = {"unchanged": True, "wake": False}
    floor = safeguards.WakeFloor(idle_wake_minutes=360, now=1000)
    assert floor.should_wake(quiet, now=1000) == (False, "quiet")
    # explicit nudge in sense
    assert floor.should_wake(dict(quiet, nudge=True), now=1000)[0]
    # queued nudge
    floor.nudge()
    assert floor.should_wake(quiet, now=1000) == (True, "nudge")
    floor.mark_woke(now=1000)
    # idle schedule
    assert floor.should_wake(quiet, now=1000 + 360 * 60) == (True, "idle")
    # goal deadline
    floor2 = safeguards.WakeFloor(idle_wake_minutes=0,
                                  goal_deadline=2000, now=1000)
    assert floor2.should_wake(quiet, now=2000) == (True, "goal_deadline")
    # explicit triggers never consult quiet
    assert floor.should_wake(quiet, trigger="manual", now=1000)[0]
    assert floor.should_wake(quiet, trigger="talk", now=1000)[0]


def test_heartbeat_quiet_skip_but_nudge_wakes():
    office = FakeMcpClient()
    r = make_resident(office)
    out = r.tick(trigger="heartbeat")
    assert out.get("skipped") == "quiet", out
    r.wake_floor.nudge()
    wake, reason = r.sense_quiet("heartbeat")
    assert wake and reason == "nudge"


def test_recommend_mode_bust_vs_savings():
    tools = measure_tools.parse_tool_table()
    assert len(tools) == 48
    rows, mode, numbers = measure_tools.mock_walk(tools, cached_weight=0.1)
    assert [t["tools"] for t in rows["gated"]] == [33, 35, 37, 33, 33]
    assert mode == "all", numbers  # busts outweigh savings on cached APIs
    _, mode_nc, _ = measure_tools.mock_walk(tools, cached_weight=1.0)
    assert mode_nc == "gated", "no cache discount: gating wins"
    _, mode_long, _ = measure_tools.mock_walk(
        tools, cached_weight=0.1, turns_per_stop=30)
    assert mode_long == "gated", "long stays amortize busts"


def test_usage_cache_fields_shapes():
    assert safeguards.usage_cache_fields(
        {"prompt_tokens": 1000,
         "prompt_tokens_details": {"cached_tokens": 900}}
    )["cached_tokens"] == 900
    assert safeguards.usage_cache_fields(
        {"cache_read_input_tokens": 500,
         "cache_creation_input_tokens": 100}
    ) == {"cached_tokens": 500, "cache_creation_tokens": 100}
    assert safeguards.usage_cache_fields({}) == {}


def test_config_defaults():
    cfg = {"office_url": "http://x", "residents": [{"id": "a"}]}
    path = os.path.join(tempfile.mkdtemp(), "residents.json")
    json.dump(cfg, open(path, "w"))
    loaded = runner.load_config(path)
    r = loaded["residents"][0]
    assert r["tools_mode"] == "gated" and r["idle_wake_minutes"] == 360
