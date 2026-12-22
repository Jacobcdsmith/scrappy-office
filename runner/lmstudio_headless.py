#!/usr/bin/env python3
"""Headless LM Studio -> Scrappy resident wiring (no UI, no secret output).

Reproducible for every install:
  1. find `lms` (PATH, ~/.lmstudio/bin, ~/bin)
  2. `lms server start --port 1234 --bind 127.0.0.1` (loopback only)
  3. `lms get https://huggingface.co/bartowski/Qwen_Qwen3-4B-Instruct-2507-GGUF`
     if the model is not downloaded, then unload any other model
     (one local brain at a time) and
     `lms load <model-key> --identifier scout-local -c 8192
     --parallel 1 --gpu off --yes`. Qwen3-4B-Instruct-2507 Q4_K_S:
     tool-calling instruct tune, ~2.4GB, fast CPU prefill on a
     no-GPU box; parallel 1 + 8k context is the overload guard
     (parallel 4 on an 8B was measured at 10.8GB RAM, 0.7GB free).
  4. auth: LM Studio has no CLI token command. When Require
     Authentication is on (tokenMode=required / API 401), mint or
     rotate a dedicated `scrappy-<resident>` token directly in
     ~/.lmstudio/.internal/permissions-store.json (identifier 8 +
     passkey 20 alnum, SHA-512 base64 of passkey — the app's own
     format), plugin/dynamic-MCP permissions denied, and store the
     token ONLY in the Boss's Office private secrets store as the
     resident's api_key. A stored token that still works is reused.
     The permissions file is backed up before any write, writes are
     atomic, and the server is restarted via CLI if it does not pick
     the new token up live. Token value is never printed.
  5. point the resident at provider=lmstudio, model=scout-local,
     base_url=http://127.0.0.1:1234/v1, enabled (unless --no-enable)
  6. verify GET /v1/models and a tiny chat completion

Usage:
  python lmstudio_headless.py [--resident scout]
      [--model-key qwen_qwen3-4b-instruct-2507] [--identifier scout-local]
      [--port 1234] [--context 8192] [--config residents.json]
      [--no-enable] [--check]   # --check: report only, change nothing
"""
import argparse
import base64
import hashlib
import json
import os
import secrets
import shutil
import string
import subprocess
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ALNUM = string.ascii_letters + string.digits


def find_lms():
    for cand in (shutil.which("lms"),
                 os.path.expanduser("~/.lmstudio/bin/lms.exe"),
                 os.path.expanduser("~/.lmstudio/bin/lms"),
                 os.path.expanduser("~/bin/lms.exe"),
                 os.path.expanduser("~/bin/lms")):
        if cand and os.path.exists(cand):
            return cand
    return None


def run(cmd, timeout=180):
    p = subprocess.run(cmd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace",
                       timeout=timeout)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def api(port, path, token="", body=None, timeout=30):
    req = urllib.request.Request(
        "http://127.0.0.1:%d%s" % (port, path),
        data=json.dumps(body).encode() if body is not None else None,
        headers=dict({"Content-Type": "application/json"},
                     **({"Authorization": "Bearer " + token}
                        if token else {})),
        method="POST" if body is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}
    except OSError:
        return 0, {}


def permissions_path():
    return os.path.expanduser(
        "~/.lmstudio/.internal/permissions-store.json")


def read_json(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_private(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2)
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)


def mint_token_entry(label, existing_ids=()):
    """One LM Studio token entry + the token string (never printed)."""
    while True:
        ident = "".join(secrets.choice(ALNUM) for _ in range(8))
        if ident not in existing_ids:
            break
    passkey = "".join(secrets.choice(ALNUM) for _ in range(20))
    entry = {
        "clientIdentifier": ident,
        "clientPasskeySHA512Base64": base64.b64encode(
            hashlib.sha512(passkey.encode()).digest()).decode(),
        "label": label,
        "createdAt": int(time.time() * 1000),
        "lastUsedAt": None,
        # Least privilege: plain API use only. No mcp.json plugin
        # calls, no per-request remote MCP servers.
        "permissions": {"dynamicRemoteMcpServer": "deny",
                        "pluginUse": "deny"},
    }
    return entry, "sk-lm-%s:%s" % (ident, passkey)


def ensure_token(resident, secrets_path, port, check=False):
    """Return (token, action). action: none|reused|minted|rotated|
    needed (check mode, would mint/rotate)."""
    store = read_json(secrets_path, {})
    stored = (store.get(resident) or {}).get("api_key", "")
    status, _ = api(port, "/v1/models", stored)
    if status == 200:
        return stored, "reused" if stored else "none"
    if check:
        return "", "needed"
    path = permissions_path()
    data = read_json(path, {})
    inner = data.get("json") if isinstance(data, dict) else None
    if not isinstance(inner, dict) or "tokens" not in inner:
        raise SystemExit(
            "permissions store not found at %s — open LM Studio once "
            "or install llmster, then rerun" % path)
    label = "scrappy-" + resident
    ids = {t.get("clientIdentifier") for t in inner["tokens"]}
    entry, token = mint_token_entry(label, ids)
    old = [t for t in inner["tokens"] if t.get("label") == label]
    inner["tokens"] = [t for t in inner["tokens"]
                       if t.get("label") != label] + [entry]
    inner["tokenMode"] = "required"
    backup = path + ".bak-scrappy"
    if not os.path.exists(backup):
        shutil.copy2(path, backup)
    write_private(path, data)
    store.setdefault(resident, {})["api_key"] = token
    write_private(secrets_path, store)
    return token, "rotated" if old else "minted"


def update_resident(config_path, resident, identifier, port, enable):
    cfg = read_json(config_path, {"residents": []})
    cfg.setdefault("residents", [])
    r = next((x for x in cfg["residents"] if x.get("id") == resident),
             None)
    if r is None:
        r = {"id": resident, "name": resident.capitalize(),
             "tick_minutes": 15,
             "goal": "Tend the room: water the plant, listen at the "
                     "cooler, report anything odd to Jacob by mail."}
        cfg["residents"].append(r)
    r.update({"provider": "lmstudio",
              "base_url": "http://127.0.0.1:%d/v1" % port,
              "model": identifier,
              # Small local model: bounded calls per tick.
              "max_tokens_per_call": 256, "max_tool_calls": 3,
              "max_real_tokens_per_tick": 9000,
              "scrip_cap_per_tick": 300, "tick_minutes": 15,
              # Realistic frequency: 15m heartbeat + talk-event
              # ticks (20s poll, 2m cooldown, <=12/hr). Per-tick
              # caps unchanged; frequency is the guard, not a
              # 45m clock. Measured tick ~83s / ~4.8k tokens, so
              # worst case ~17min generation/hr, parallel 1.
              "event_poll_seconds": 20,
              "event_cooldown_minutes": 2,
              "max_event_ticks_per_hour": 12})
    if enable:
        r["enabled"] = True
    write_private(config_path, cfg)
    return r


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--resident", default="scout")
    ap.add_argument("--model-key", default="qwen_qwen3-4b-instruct-2507")
    ap.add_argument("--identifier", default="scout-local")
    ap.add_argument("--port", type=int, default=1234)
    ap.add_argument("--context", type=int, default=8192)
    ap.add_argument("--parallel", type=int, default=1,
                    help="concurrent predictions; 1 = no queue pileup")
    ap.add_argument("--download",
                    default="lmstudio-community/"
                            "Qwen3-4B-Instruct-2507-GGUF@q4_k_m",
                    help="lms get target if model-key not downloaded")
    ap.add_argument("--config",
                    default=os.path.join(HERE, "residents.json"))
    ap.add_argument("--secrets",
                    default=os.path.join(HERE,
                                         ".companion-secrets.json"))
    ap.add_argument("--no-enable", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)

    lms = find_lms()
    if not lms:
        print("lms CLI not found (PATH, ~/.lmstudio/bin, ~/bin) — "
              "install LM Studio or llmster first")
        return 2
    report = {"lms": lms, "resident": args.resident,
              "identifier": args.identifier, "port": args.port}

    _, status_out = run([lms, "server", "status"], 30)
    report["server_before"] = any(
        s in status_out for s in ("ON", "running", "Running"))
    if not report["server_before"] and not args.check:
        run([lms, "server", "start", "--port", str(args.port),
             "--bind", "127.0.0.1"], 60)
    _, ps_out = run([lms, "ps"], 30)
    report["model_loaded_before"] = args.identifier in ps_out
    if not report["model_loaded_before"] and not args.check:
        _, ls_out = run([lms, "ls"], 30)
        if args.model_key not in ls_out and args.download:
            code, out = run([lms, "get", args.download, "--gguf",
                             "--yes"], 1800)
            report["downloaded"] = code == 0
            if code != 0:
                print("model download failed:\n" + out[-2000:])
                return 1
        # One local brain: unload whatever else is resident so two
        # models never split RAM/CPU (the overload Jacob hit).
        run([lms, "unload", "--all"], 120)
        code, out = run([lms, "load", args.model_key,
                         "--identifier", args.identifier,
                         "-c", str(args.context),
                         "--parallel", str(args.parallel),
                         "--gpu", "off", "--yes"], 600)
        if code != 0:
            print("model load failed:\n" + out[-2000:])
            return 1
        report["model_loaded"] = True

    token, action = ensure_token(args.resident, args.secrets,
                                 args.port, check=args.check)
    report["auth"] = action
    if action in ("minted", "rotated"):
        status, _ = api(args.port, "/v1/models", token)
        if status != 200:
            # App may cache the permissions store; CLI restart reloads.
            run([lms, "server", "stop"], 60)
            run([lms, "server", "start", "--port", str(args.port),
                 "--bind", "127.0.0.1"], 60)
            report["server_restarted_for_auth"] = True
            for _ in range(15):
                status, _ = api(args.port, "/v1/models", token)
                if status == 200:
                    break
                time.sleep(2)
    status, models = api(args.port, "/v1/models", token)
    report["models_status"] = status
    report["models"] = [m.get("id") for m in models.get("data", [])]
    if status != 200:
        print(json.dumps(report, indent=2))
        print("API still not answering 200 — auth/server problem, "
              "resident config left untouched")
        return 1
    if not args.check:
        r = update_resident(args.config, args.resident,
                            args.identifier, args.port,
                            enable=not args.no_enable)
        report["resident_enabled"] = bool(r.get("enabled"))
        status, chat = api(args.port, "/v1/chat/completions", token, {
            "model": args.identifier,
            "messages": [{"role": "user",
                          "content": "Reply with exactly: scout ready"}],
            "max_tokens": 256, "temperature": 0}, timeout=180)
        report["chat_status"] = status
        try:
            report["chat_reply"] = chat["choices"][0]["message"][
                "content"].strip()[:80]
        except (KeyError, IndexError, TypeError):
            report["chat_reply"] = ""
    print(json.dumps(report, indent=2))
    return 0 if status == 200 else 1


if __name__ == "__main__":
    sys.exit(main())
