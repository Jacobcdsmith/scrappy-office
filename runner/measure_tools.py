#!/usr/bin/env python3
"""Cache-vs-gating measurement: gated tools/list vs all-cached.

Scripted walk desk -> memory_wall -> locker -> water_cooler, one model
turn per stop. Mock mode (default) parses the real tool table out of
Mcp.java and simulates reach from Office.java object positions, so
schema token numbers are the server's own, no Stick needed. Live mode
(--office-url + --token-env) lists against a real office at the
resident's current position only; --live-walk also walks (spends scrip,
explicit opt-in).

Cost model: schemas sit in the cache prefix ahead of the system
prompt. A turn whose tool list flipped busts the prefix (full
reprocess); a stable list hits cache at --cached-weight (default 0.1,
typical cached-input pricing). Recommendation: bust cost > schema
savings -> runner defaults all-cached for that provider.

Usage:
  python3 runner/measure_tools.py [--json] [--cached-weight 0.1]
  python3 runner/measure_tools.py --office-url http://HOST:8770 \
      --token-env OFFICE_TOKEN_CLAUDE [--live-walk]
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safeguards  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
MCP_JAVA = os.path.join(HERE, "..", "src", "dev", "jacobcdsmith",
                        "scrappyoffice", "Mcp.java")
# Object positions mirrored from Office.java OBJECTS / desk spots.
OBJECTS = {"memory_wall": (12, 1), "whiteboard": (19, 5),
           "shredder": (16, 3), "meeting_table": (10, 8),
           "water_cooler": (1, 5), "locker_muse": (14, 12)}
GATED_AT = {"office_pin": ("memory_wall", 1),
            "office_read_note": ("memory_wall", 1),
            "office_erase": ("shredder", 1),
            "office_speak": ("meeting_table", 2),
            "office_minutes": ("meeting_table", 2),
            "office_post_task": ("whiteboard", 1),
            "office_claim_task": ("whiteboard", 1),
            "office_done_task": ("whiteboard", 1),
            "office_confirm_task": ("whiteboard", 1),
            "office_reject_task": ("whiteboard", 1)}
WALK = [("desk", (6, 5)), ("memory_wall", (12, 2)),
        ("locker_muse", (14, 11)), ("water_cooler", (2, 5)),
        ("desk", (6, 5))]
SYSTEM_TOKENS_EST = 420  # runner SYSTEM prompt, static prefix tail


def parse_tool_table(path=MCP_JAVA):
    """Real {name, description, inputSchema} rows from Mcp.java."""
    src = open(path).read()
    rows = []
    pat = re.compile(r'\{"(office_[a-z_]+)","((?:[^"\\]|\\.)*)",'
                     r'"((?:[^"\\]|\\.)*)"\}')
    for name, desc, schema in pat.findall(src):
        desc = desc.replace('\\"', '"').replace("\\u2014", "-")
        schema = schema.replace('\\"', '"')
        try:
            schema_obj = json.loads(schema)
        except ValueError:
            schema_obj = {"type": "object", "properties": {}}
        rows.append({"name": name, "description": desc,
                     "inputSchema": schema_obj})
    return rows


def reachable(name, pos, agent="muse"):
    if name.startswith("office_locker_"):
        o = OBJECTS["locker_" + agent]
        return abs(pos[0] - o[0]) + abs(pos[1] - o[1]) <= 1
    if name == "office_use_tool":
        return False  # no approved kiosk in the mock room
    if name in GATED_AT:
        obj, maxd = GATED_AT[name]
        o = OBJECTS[obj]
        return abs(pos[0] - o[0]) + abs(pos[1] - o[1]) <= maxd
    return True


def mock_walk(tools, cached_weight=0.1, turns_per_stop=1):
    """Returns (rows, recommendation, numbers). Each stop = turns_per_stop
    model turns standing there; list flips bust the prefix."""
    out = {}
    for mode in ("gated", "all"):
        turns, prev_names = [], None
        for stop, pos in WALK:
            listed = [t for t in tools
                      if mode == "all" or reachable(t["name"], pos)]
            names = [t["name"] for t in listed]
            schema = safeguards.schema_tokens(listed)
            for i in range(turns_per_stop):
                bust = prev_names is None or names != prev_names  # cold first turn both modes
                turns.append({"stop": stop, "tools": len(listed),
                              "schema_tokens": schema,
                              "prefix_tokens": schema + SYSTEM_TOKENS_EST,
                              "cache_bust": bust and i == 0})
                prev_names = names
        out[mode] = turns
    mode, numbers = safeguards.recommend_mode(
        out["gated"], out["all"], cached_weight=cached_weight)
    return out, mode, numbers


def live_list(office_url, token, mode):
    import urllib.request
    url = office_url.rstrip("/") + "/mcp" + ("?tools=all" if mode == "all" else "")
    req = urllib.request.Request(url, method="POST", data=json.dumps(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).encode())
    req.add_header("Content-Type", "application/json")
    req.add_header("Authorization", "Bearer " + token)
    if mode == "all":
        req.add_header("X-Office-Tools", "all")
    with urllib.request.urlopen(req, timeout=20) as r:
        resp = json.loads(r.read().decode())
    return resp["result"]["tools"], resp["result"].get("reachable_tools", [])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--cached-weight", type=float, default=0.1)
    ap.add_argument("--turns-per-stop", type=int, default=1)
    ap.add_argument("--office-url", default="")
    ap.add_argument("--token-env", default="")
    ap.add_argument("--live-walk", action="store_true",
                    help="also walk the scripted route live (spends scrip)")
    args = ap.parse_args(argv)
    tools = parse_tool_table()
    rows, mode, numbers = mock_walk(tools, args.cached_weight,
                                    args.turns_per_stop)
    report = {"tools_total": len(tools), "walk": [s for s, _ in WALK],
              "turns_per_stop": args.turns_per_stop,
              "gated": rows["gated"], "all": rows["all"],
              "recommendation": mode, "numbers": numbers}
    if args.office_url:
        token = os.environ.get(args.token_env, "")
        if not token:
            print("live mode needs --token-env naming a set env var",
                  file=sys.stderr)
            return 2
        live = {}
        for m in ("gated", "all"):
            listed, reach = live_list(args.office_url, token, m)
            live[m] = {"tools": len(listed),
                       "schema_tokens": safeguards.schema_tokens(listed),
                       "reachable_tools": reach}
        report["live_current_position"] = live
        if args.live_walk:
            # Real walk, spends scrip: wall -> locker -> cooler, list
            # both modes per stop. Provider cache fields only exist
            # when a model actually calls; this measures list sizes
            # live and labels cache cost modeled, never measured.
            import urllib.request
            def call(name, arguments):
                req = urllib.request.Request(
                    args.office_url.rstrip("/") + "/mcp", method="POST",
                    data=json.dumps({"jsonrpc": "2.0", "id": 1,
                                     "method": "tools/call",
                                     "params": {"name": name,
                                                "arguments": arguments}}
                                    ).encode())
                req.add_header("Content-Type", "application/json")
                req.add_header("Authorization", "Bearer " + token)
                with urllib.request.urlopen(req, timeout=20) as r:
                    return json.loads(r.read().decode())
            walk = []
            for target in ("memory_wall", None, "water_cooler"):
                if target:
                    resp = call("office_move", {"target": target})
                    walk.append({"move": target, "result": str(resp)[:200]})
                stop = {}
                for m in ("gated", "all"):
                    listed, reach = live_list(args.office_url, token, m)
                    stop[m] = {"tools": len(listed),
                               "schema_tokens":
                                   safeguards.schema_tokens(listed),
                               "reachable_tools": reach}
                walk.append({"stop": target or "start", **stop})
            report["live_walk"] = walk
            report["live_walk_cache"] = "modeled, no model call"
    if args.json:
        print(json.dumps(report, indent=2))
        return 0
    print("tools total: %d  walk: %s  turns/stop: %d  cached_weight: %s"
          % (len(tools), " -> ".join(s for s, _ in WALK),
             args.turns_per_stop, args.cached_weight))
    print("%-14s %6s %8s %6s | %6s %8s" % ("stop", "gated#", "schema",
                                            "bust", "all#", "schema"))
    for g, a in zip(rows["gated"], rows["all"]):
        print("%-14s %6d %8d %6s | %6d %8d"
              % (g["stop"], g["tools"], g["schema_tokens"],
                 "BUST" if g["cache_bust"] else "-", a["tools"],
                 a["schema_tokens"]))
    print("effective prefix cost: gated %.0f vs all %.0f "
          "(schema saved raw %d, busts %d)"
          % (numbers["gated_effective"], numbers["all_effective"],
             numbers["schema_saved_raw"], numbers["gated_busts"]))
    print("recommendation: %s" % mode)
    if "live_current_position" in report:
        for m, v in report["live_current_position"].items():
            print("live %s: %d tools, %d schema tokens, reachable %s"
                  % (m, v["tools"], v["schema_tokens"], v["reachable_tools"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
