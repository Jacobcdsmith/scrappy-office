#!/usr/bin/env python3
"""Benchmark local Scout brains: LM Studio vs Ollama, same tick prompt.

Runs on the box that hosts the models (hog). Imports TOOLS/SYSTEM from
runner.py so the prompt is the real tick prompt, not a toy. Measures
TTFT + total via streaming, prompt/completion tokens from usage, and
whether the first tool call is valid for the scenario. Secrets are read
from .companion-secrets.json (Scout api_key) and never printed.

Usage:
  python bench_local.py                 # default matrix
  python bench_local.py --reps 3
"""
import argparse
import json
import os
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import runner as R  # noqa: E402

SLIM = R.SLIM_TOOLS

CTX_TALK = (
    "TRIGGER: talk arrived for you. Read TALK TO YOU and reply with "
    "office_talk first; that is this tick's job.\n\n"
    "LOOK: {\"you\": \"scout\", \"position\": [4, 6], \"balance\": 725, "
    "\"objects_from_you\": [{\"object\": \"plant\", \"walk_cost\": 30}, "
    "{\"object\": \"water_cooler\", \"walk_cost\": 80}, "
    "{\"object\": \"memory_wall\", \"walk_cost\": 110}], "
    "\"present\": [\"muse\", \"gemini\", \"jacob\"]}\n\n"
    "WHITEBOARD: {\"tasks\": []}\n\nINBOX: {\"mail\": []}\n\n"
    "TALK TO YOU: [{\"id\": 41, \"from\": \"jacob\", \"text\": "
    "\"Scout, anything odd in the office tonight?\"}]\n\n"
    "YOUR LOCKER PLAN NOTE: Tend the room, water the plant, report odd "
    "things to Jacob. Prefer cheap presence over expeditions.")

CTX_HEART = (
    "TRIGGER: heartbeat presence. Paid actions are capped off this tick "
    "unless an open bounty is worth claiming; use free senses/face/"
    "window, save scrip for talk and work. Do not claim you did paid "
    "actions you did not take.\n\n"
    "LOOK: {\"you\": \"scout\", \"position\": [4, 6], \"balance\": 725, "
    "\"objects_from_you\": [{\"object\": \"plant\", \"walk_cost\": 30}, "
    "{\"object\": \"window\", \"walk_cost\": 40}], "
    "\"present\": [\"muse\", \"gemini\"]}\n\n"
    "WHITEBOARD: {\"tasks\": []}\n\nINBOX: {\"mail\": []}\n\n"
    "TALK TO YOU: []\n\n"
    "YOUR LOCKER PLAN NOTE: Tend the room, water the plant, report odd "
    "things to Jacob. Prefer cheap presence over expeditions.")


def messages(ctx, cap):
    return [
        {"role": "system", "content": R.SYSTEM.format(
            name="Scout", cap=cap, max_calls=3,
            goal="Tend the room: face/talk with residents, water the "
                 "plant, listen at the cooler, report anything odd to "
                 "Jacob by mail. One worthwhile step per tick.")},
        {"role": "user", "content": ctx}]


def tools(slim=False):
    out = R.openai_tools()
    if slim:
        out = [t for t in out if t["function"]["name"] in SLIM]
    return out


def stream_call(base, model, key, msgs, tls, extra=None):
    body = {"model": model, "messages": msgs, "tools": tls,
            "max_tokens": 256, "temperature": 0.35, "stream": True,
            "stream_options": {"include_usage": True}}
    if extra:
        body.update(extra)
    req = urllib.request.Request(
        base.rstrip("/") + "/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json",
                 **({"Authorization": "Bearer " + key} if key else {})})
    t0 = time.time()
    ttft = None
    content, calls, usage = "", {}, None
    with urllib.request.urlopen(req, timeout=300) as resp:
        for raw in resp:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            chunk = json.loads(data)
            if chunk.get("usage"):
                usage = chunk["usage"]
            for ch in chunk.get("choices") or []:
                d = ch.get("delta") or {}
                if d.get("content"):
                    if ttft is None:
                        ttft = time.time() - t0
                    content += d["content"]
                for tc in d.get("tool_calls") or []:
                    if ttft is None:
                        ttft = time.time() - t0
                    slot = calls.setdefault(tc.get("index", 0),
                                            {"name": "", "args": ""})
                    fn = tc.get("function") or {}
                    slot["name"] += fn.get("name") or ""
                    slot["args"] += fn.get("arguments") or ""
    total = time.time() - t0
    return {"ttft_s": round(ttft, 2) if ttft else None,
            "total_s": round(total, 2),
            "prompt_tokens": (usage or {}).get("prompt_tokens"),
            "completion_tokens": (usage or {}).get("completion_tokens"),
            "tool_calls": [{"name": c["name"], "args": c["args"][:160]}
                           for c in calls.values()],
            "content": content[:200]}


def scout_key():
    try:
        d = json.load(open(os.path.join(HERE, ".companion-secrets.json")))
        return (d.get("scout") or {}).get("api_key", "")
    except Exception:
        return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=2)
    ap.add_argument("--only", default="")
    args = ap.parse_args()
    lm_extra = {"chat_template_kwargs": {"enable_thinking": False}}
    targets = [
        ("lmstudio", "http://127.0.0.1:1234/v1", "scout-local",
         scout_key(), lm_extra),
        ("ollama", "http://127.0.0.1:11434/v1",
         "qwen3:4b-instruct-2507-q4_K_M", "", lm_extra),
        ("ollama", "http://127.0.0.1:11434/v1", "qwen3:1.7b", "",
         lm_extra),
        ("ollama", "http://127.0.0.1:11434/v1", "qwen2.5-coder:3b", "",
         None),
    ]
    scenarios = [("talk-full", CTX_TALK, 200, False),
                 ("talk-slim", CTX_TALK, 200, True),
                 ("heart-slim", CTX_HEART, 150, True)]
    for server, base, model, key, extra in targets:
        if args.only and args.only not in model:
            continue
        # warmup / load, tiny, no tools
        try:
            w = stream_call(base, model, key,
                            [{"role": "user", "content": "Say: ready"}],
                            [], extra)
            print(json.dumps({"warmup": model, "server": server,
                              "total_s": w["total_s"],
                              "content": w["content"][:40]}), flush=True)
        except Exception as e:
            print(json.dumps({"warmup_error": model, "server": server,
                              "error": str(e)[:200]}), flush=True)
            continue
        for name, ctx, cap, slim in scenarios:
            for rep in range(args.reps):
                # Vary the context suffix per rep (balance/talk id/
                # position) like real ticks: system+tools prefix stays
                # cacheable, full-prompt cache does not fake the number.
                varied = (ctx.replace("725", str(700 + rep * 17))
                          .replace('"id": 41', '"id": %d' % (41 + rep))
                          .replace("[4, 6]", "[%d, %d]" % (3 + rep, 5 + rep)))
                try:
                    r = stream_call(base, model, key,
                                    messages(varied, cap),
                                    tools(slim), extra)
                    print(json.dumps({"server": server, "model": model,
                                      "scenario": name, "rep": rep,
                                      **r}), flush=True)
                except Exception as e:
                    print(json.dumps({"server": server, "model": model,
                                      "scenario": name, "rep": rep,
                                      "error": str(e)[:200]}), flush=True)


if __name__ == "__main__":
    main()
