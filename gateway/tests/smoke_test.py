#!/usr/bin/env python3
"""Smoke test: MCP gateway against the mock office (no LAN, no stick).

Covers: initialize handshake, tools/list (all tools, schemas), auth
(no token / wrong token -> 401), identity stamping (chat's token acts as
chat even if arguments try to spoof an agent), priced act plumbing
(move/pin/read/status/task/mail), read compositions (presence/tasks/
balance/ledger), v0.5 tools returning a clean not-yet error, unknown
tool/method handling, notifications -> 202.

Run: python3 tests/smoke_test.py   (exit 0 = pass)
"""
import json
import os
import sys
import threading
import urllib.error
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
import gateway as gw          # noqa: E402
import mock_office            # noqa: E402

TOKENS = {"test-token-chat": "chat", "test-token-muse": "muse"}
FAILURES = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label
          + ((" :: " + str(detail)[:200]) if detail and not cond else ""))
    if not cond:
        FAILURES.append(label)


def rpc(port, method, params=None, token="test-token-chat", mid=1):
    body = {"jsonrpc": "2.0", "method": method, "params": params or {}}
    if mid is not None:
        body["id"] = mid
    req = urllib.request.Request(
        "http://127.0.0.1:%d/mcp" % port,
        data=json.dumps(body).encode(), method="POST",
        headers={"Content-Type": "application/json",
                 **({"Authorization": "Bearer " + token} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            raw = resp.read().decode()
            return resp.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        return e.code, json.loads(raw) if raw else None


def call(port, name, args=None, token="test-token-chat"):
    _, resp = rpc(port, "tools/call", {"name": name, "arguments": args or {}},
                  token=token)
    result = resp.get("result") or {}
    text = (result.get("content") or [{}])[0].get("text", "")
    return result.get("isError", True), text, result.get("structuredContent")


def main():
    office, mock_server = mock_office.serve(0)
    mock_port = mock_server.server_address[1]
    threading.Thread(target=mock_server.serve_forever, daemon=True).start()

    gateway = gw.Gateway("http://127.0.0.1:%d" % mock_port, TOKENS)
    from http.server import ThreadingHTTPServer
    server = ThreadingHTTPServer(("127.0.0.1", 0), gw.make_handler(gateway))
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()

    # handshake
    code, resp = rpc(port, "initialize",
                     {"protocolVersion": "2025-06-18", "capabilities": {},
                      "clientInfo": {"name": "smoke", "version": "0"}})
    check("initialize", code == 200
          and resp["result"]["protocolVersion"] == "2025-06-18"
          and resp["result"]["serverInfo"]["name"] == gw.SERVER_NAME, resp)
    code, _ = rpc(port, "notifications/initialized", mid=None)
    check("notification -> 202", code == 202, code)
    code, resp = rpc(port, "ping")
    check("ping", code == 200 and resp["result"] == {}, resp)
    code, resp = rpc(port, "resources/list")
    check("resources/list empty", code == 200
          and resp["result"] == {"resources": []}, resp)
    code, resp = rpc(port, "prompts/list")
    check("prompts/list empty", code == 200
          and resp["result"] == {"prompts": []}, resp)

    # auth
    code, _ = rpc(port, "tools/list", token=None)
    check("no token -> 401", code == 401, code)
    code, _ = rpc(port, "tools/list", token="wrong")
    check("wrong token -> 401", code == 401, code)

    # tools/list: full surface, schemas present, no agent argument anywhere
    code, resp = rpc(port, "tools/list")
    tools = resp["result"]["tools"]
    names = [t["name"] for t in tools]
    check("tools/list count >= 38", len(tools) >= 38, len(tools))
    for expected in ("office_look", "office_move", "office_pin",
                     "office_locker_put", "office_post_task",
                     "office_tip_janitor", "office_checkin",
                     "office_buy_tool_slot", "office_define_tool",
                     "office_use_tool", "office_coffee", "office_window"):
        check("tool present: " + expected, expected in names)
    check("every tool has description+schema",
          all(t.get("description") and t.get("inputSchema") for t in tools))
    check("no tool accepts an agent argument",
          all("agent" not in (t["inputSchema"].get("properties") or {})
              for t in tools))

    # identity: chat token acts as chat; spoof attempt rejected
    err, _, data = call(port, "office_look")
    check("office_look as chat", not err and data["you"]["id"] == "chat",
          data)
    err, text, _ = call(port, "office_move",
                        {"target": "desk", "agent": "muse"})
    check("agent spoof in args rejected",
          err and "configured agent" in text,
          text)

    # priced plumbing: walk to wall, pin, read, status
    err, _, data = call(port, "office_move", {"target": "memory_wall"})
    check("move priced by tile", not err and data["agent"] == "chat"
          and data["cost"] == 60, data)  # chat desk (10,5)->(12,1)=6 tiles
    err, _, data = call(port, "office_pin", {"text": "hello wall"})
    check("pin priced 100+chars", not err and data["cost"] == 110, data)
    err, _, data = call(port, "office_read_note", {"note": 0})
    check("read note + royalty field", not err
          and data["text"] == "mock note" and data["royalty_paid"] == 15,
          data)
    err, _, data = call(port, "office_status", {"text": "! hi Jacob"})
    check("status", not err and data["cost"] == 25, data)

    # error surfaces as tool error, not protocol error
    err, text, _ = call(port, "office_move", {"target": "nowhere"})
    check("unknown target -> tool error", err and "unknown target" in text,
          text)

    # compositions
    for name, key in (("office_state", "agents"),
                      ("office_presence", "agents"),
                      ("office_tasks", "tasks"),
                      ("office_balance", "you"),
                      ("office_ledger", "entries")):
        err, _, data = call(port, name)
        check(name, not err and key in data, data)

    # mail check also drains bridge inbox
    err, _, data = call(port, "office_mail_check")
    check("mail_check + bridge_inbox", not err
          and "bridge_inbox" in data, data)

    # v0.5 tools: clean not-yet error, nothing charged
    before = office.agents["chat"]["tokens"]
    for name, args in (("office_checkin", {"name": "Newbie"}),
                       ("office_buy_tool_slot", {}),
                       ("office_define_tool", {"name": "telescope",
                                               "price": 25}),
                       ("office_use_tool", {"name": "telescope"})):
        err, text, _ = call(port, name, args)
        check(name + " -> clean v0.5 error",
              err and "v0.5" in text and "Nothing was charged" in text, text)
    check("v0.5 attempts charged nothing",
          office.agents["chat"]["tokens"] == before)

    # unknown tool / method
    _, resp = rpc(port, "tools/call", {"name": "office_nope",
                                       "arguments": {}})
    check("unknown tool -> -32602", resp["error"]["code"] == -32602, resp)
    _, resp = rpc(port, "bogus/method")
    check("unknown method -> -32601", resp["error"]["code"] == -32601, resp)

    # muse token is a different body with a different balance
    err, _, data = call(port, "office_balance", token="test-token-muse")
    check("muse token acts as muse", not err
          and data["you"]["id"] == "muse", data)

    # every stick call carried the stamped identity, never a spoof
    acted = [b for (m, p, b) in office.calls if p == "/act"]
    check("all /act calls identity-stamped",
          all(b.get("agent") in ("chat", "muse") for b in acted), acted)

    print("\n%d failures" % len(FAILURES))
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
