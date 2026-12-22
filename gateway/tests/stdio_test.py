#!/usr/bin/env python3
"""Stdio transport test: gateway.py --stdio against the mock office.

This is the exact shape Glama introspection uses: spawn the process,
send newline-delimited JSON-RPC on stdin, read replies on stdout.
Covers: initialize, notification silence, tools/list (38, no agent
argument), resources/prompts empty lists, ping, a real tools/call
identity-stamped as OFFICE_AGENT, agent-spoof rejection,
X-Agent-Token forwarding, parse-error handling, dead-Stick tool
errors (introspection still answers), and refusing to start with
no agent id.

Run: python3 tests/stdio_test.py   (exit 0 = pass)
"""
import json
import os
import subprocess
import sys
import threading

sys.path.insert(0, os.path.dirname(__file__))
import mock_office  # noqa: E402

GATEWAY = os.path.join(os.path.dirname(__file__), "..", "gateway.py")
FAILURES = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label
          + ((" :: " + str(detail)[:200]) if detail and not cond else ""))
    if not cond:
        FAILURES.append(label)


def run_stdio(env_extra, lines):
    env = dict(os.environ)
    env.pop("OFFICE_AGENT", None)
    env.pop("OFFICE_AGENT_TOKEN", None)
    env.pop("OFFICE_TOKENS_JSON", None)
    env.update(env_extra)
    proc = subprocess.run(
        [sys.executable, GATEWAY, "--stdio"],
        input="\n".join(lines) + "\n", capture_output=True, text=True,
        env=env, timeout=20)
    replies = []
    for line in proc.stdout.splitlines():
        if line.strip():
            replies.append(json.loads(line))
    return proc, replies


def rpc(mid, method, params=None):
    msg = {"jsonrpc": "2.0", "method": method, "params": params or {}}
    if mid is not None:
        msg["id"] = mid
    return json.dumps(msg)


def main():
    office, mock_server = mock_office.serve(0)
    mock_port = mock_server.server_address[1]
    threading.Thread(target=mock_server.serve_forever, daemon=True).start()
    office_url = "http://127.0.0.1:%d" % mock_port

    # Capture X-Agent-Token forwarding via a header-recording wrapper:
    # mock_office does not record headers, so check the client directly.
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
    import gateway as gw  # noqa: E402
    seen = {}
    real_urlopen = gw.urllib.request.urlopen

    class FakeResp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b'{"ok": true}'

    def fake_urlopen(req, timeout=None):
        seen["x-agent-token"] = req.headers.get("X-agent-token")
        return FakeResp()

    gw.urllib.request.urlopen = fake_urlopen
    try:
        gw.OfficeClient(office_url, agent_token="test-stick-token").state()
    finally:
        gw.urllib.request.urlopen = real_urlopen
    check("X-Agent-Token forwarded to Stick",
          seen.get("x-agent-token") == "test-stick-token", seen)

    # Full introspection + a priced call, as Glama / a local client sees it
    proc, replies = run_stdio(
        {"OFFICE_URL": office_url, "OFFICE_AGENT": "chat",
         "OFFICE_AGENT_TOKEN": "test-stick-token"},
        [rpc(1, "initialize", {"protocolVersion": "2025-06-18",
                               "capabilities": {},
                               "clientInfo": {"name": "stdio-test",
                                              "version": "0"}}),
         rpc(None, "notifications/initialized"),
         rpc(2, "tools/list"),
         rpc(3, "resources/list"),
         rpc(4, "prompts/list"),
         rpc(5, "ping"),
         rpc(6, "tools/call", {"name": "office_look", "arguments": {}}),
         rpc(7, "tools/call", {"name": "office_move",
                               "arguments": {"target": "desk",
                                             "agent": "muse"}}),
         "this is not json",
         rpc(8, "bogus/method")])
    check("stdio exit 0 on EOF", proc.returncode == 0, proc.stderr)
    check("notification got no reply (9 replies for 10 lines)",
          len(replies) == 9, len(replies))
    by_id = {r.get("id"): r for r in replies}
    init = by_id[1]["result"]
    check("initialize protocol + agent in instructions",
          init["protocolVersion"] == "2025-06-18"
          and "'chat'" in init["instructions"], init)
    tools = by_id[2]["result"]["tools"]
    check("tools/list returns 38 tools", len(tools) == 38, len(tools))
    check("no tool accepts an agent argument",
          all("agent" not in (t["inputSchema"].get("properties") or {})
              for t in tools))
    check("resources/list empty",
          by_id[3]["result"] == {"resources": []}, by_id[3])
    check("prompts/list empty",
          by_id[4]["result"] == {"prompts": []}, by_id[4])
    check("ping", by_id[5]["result"] == {}, by_id[5])
    look = by_id[6]["result"]
    check("office_look acts as OFFICE_AGENT",
          not look["isError"]
          and look["structuredContent"]["you"]["id"] == "chat", look)
    spoof = by_id[7]["result"]
    check("agent spoof in args rejected",
          spoof["isError"]
          and "configured agent" in spoof["content"][0]["text"], spoof)
    parse_errors = [r for r in replies
                    if r.get("error", {}).get("code") == -32700]
    check("parse error -> -32700, process kept going",
          len(parse_errors) == 1 and 8 in by_id, replies)
    check("unknown method -> -32601",
          by_id[8]["error"]["code"] == -32601, by_id[8])
    acted = [b for (m, p, b) in office.calls if p == "/act"]
    check("no spoofed /act reached the Stick",
          all(b.get("agent") == "chat" for b in acted), acted)

    # Dead Stick: introspection still answers, tool call errors honestly
    proc, replies = run_stdio(
        {"OFFICE_URL": "http://127.0.0.1:9", "OFFICE_AGENT": "chat"},
        [rpc(1, "initialize", {"protocolVersion": "2025-06-18"}),
         rpc(2, "tools/list"),
         rpc(3, "tools/call", {"name": "office_look", "arguments": {}})])
    by_id = {r.get("id"): r for r in replies}
    check("dead Stick: initialize + tools/list still answer",
          proc.returncode == 0 and len(by_id[2]["result"]["tools"]) == 38,
          proc.stderr)
    dead = by_id[3]["result"]
    check("dead Stick: tool call isError, nothing charged wording",
          dead["isError"]
          and "unreachable" in dead["content"][0]["text"], dead)

    # No agent id: refuse to guess whose body this is
    proc, replies = run_stdio({"OFFICE_URL": office_url},
                              [rpc(1, "tools/list")])
    check("missing OFFICE_AGENT -> exit 2, no stdout",
          proc.returncode == 2 and replies == []
          and "OFFICE_AGENT" in proc.stderr, proc.stderr)

    print("\n%d failures" % len(FAILURES))
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
