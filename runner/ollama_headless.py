#!/usr/bin/env python3
"""Headless Ollama -> Scrappy resident wiring (no UI, no secrets).

Benchmarked on hog 2026-12-22, same tick prompt as runner.py:
  LM Studio Qwen3-4B-Instruct-2507  talk-slim ~9.2s, to=all (full)
  Ollama    Qwen3-4B-Instruct-2507  talk-slim ~7.7s warm
  Ollama    qwen2.5:3b              talk-slim 3.3-4.1s warm, to=jacob 3/3
  Ollama    qwen3:1.7b              fast but faces instead of replying;
                                     thinking eats the token budget
                                     unless reasoning_effort=none
  Ollama    llama3.2:3b             ~4.0s but to=all, meta text
  Ollama    qwen2.5-coder:3b        tool calls as text, not tool_calls
Winner: qwen2.5:3b — non-thinking instruct, proper tool_calls,
~2.3x faster per call than the 4B. Generation, not prefill, is the
bottleneck (prefix cache makes TTFT ~4s on LM Studio).

Reproducible for every install:
  1. find `ollama` (PATH, ~/AppData/Local/Programs/Ollama)
  2. start `ollama serve` detached if the API is down (loopback)
  3. `ollama pull qwen2.5:3b` if missing; create `scout-ollama`
     from it with PARAMETER num_ctx 8192 (Ollama defaults can be
     32k+ KV — RAM the resident does not need) + temperature 0.35
  4. overload guards via user env (apply on next ollama start):
     OLLAMA_KEEP_ALIVE=-1 (15m heartbeat must not reload the model
     every tick), OLLAMA_NUM_PARALLEL=1, OLLAMA_MAX_LOADED_MODELS=1
  5. point the resident at provider=ollama,
     base_url=http://127.0.0.1:11434/v1, model=scout-ollama, enabled
  6. verify /v1/models + a tiny chat completion (with the same
     chat_template_kwargs extra body the runner sends local models)

Usage:
  python ollama_headless.py [--resident scout] [--check]
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ENV_GUARDS = {"OLLAMA_KEEP_ALIVE": "-1", "OLLAMA_NUM_PARALLEL": "1",
              "OLLAMA_MAX_LOADED_MODELS": "1"}


def find_ollama():
    for cand in (shutil.which("ollama"),
                 os.path.expanduser(
                     "~/AppData/Local/Programs/Ollama/ollama.exe"),
                 "/usr/local/bin/ollama", "/usr/bin/ollama"):
        if cand and os.path.exists(cand):
            return cand
    return None


def run(cmd, timeout=300, env=None):
    p = subprocess.run(cmd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace",
                       timeout=timeout, env=env)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def api(port, path, body=None, timeout=30):
    req = urllib.request.Request(
        "http://127.0.0.1:%d%s" % (port, path),
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json"},
        method="POST" if body is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, {}
    except OSError:
        return 0, {}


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


def set_user_env(guards):
    """Persist guards for the next ollama start (Windows user env /
    POSIX: report only, the service manager owns it there)."""
    if os.name != "nt":
        return "posix: set %s in the ollama service env" % guards
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0,
                        winreg.KEY_SET_VALUE) as k:
        for name, value in guards.items():
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)
    return "user env set (applies on next ollama start)"


def update_resident(config_path, resident, model, port, enable):
    cfg = read_json(config_path, {"residents": []})
    cfg.setdefault("residents", [])
    r = next((x for x in cfg["residents"] if x.get("id") == resident),
             None)
    if r is None:
        r = {"id": resident, "name": resident.capitalize(),
             "goal": "Tend the room: face/talk with residents, water "
                     "the plant, listen at the cooler, report "
                     "anything odd to Jacob by mail. One worthwhile "
                     "step per tick."}
        cfg["residents"].append(r)
    r.update({"provider": "ollama",
              "base_url": "http://127.0.0.1:%d/v1" % port,
              "model": model,
              "max_tokens_per_call": 256, "max_tool_calls": 3,
              "max_real_tokens_per_tick": 9000,
              "scrip_cap_per_tick": 300, "tick_minutes": 15,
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
    ap.add_argument("--base-model", default="qwen2.5:3b")
    ap.add_argument("--model", default="scout-ollama")
    ap.add_argument("--port", type=int, default=11434)
    ap.add_argument("--context", type=int, default=8192)
    ap.add_argument("--config",
                    default=os.path.join(HERE, "residents.json"))
    ap.add_argument("--no-enable", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)

    ollama = find_ollama()
    if not ollama:
        print("ollama not found — install from ollama.com first")
        return 2
    report = {"ollama": ollama, "resident": args.resident,
              "model": args.model, "port": args.port}
    env = dict(os.environ, **ENV_GUARDS)
    status, _ = api(args.port, "/v1/models")
    report["server_before"] = status == 200
    if status != 200 and not args.check:
        subprocess.Popen([ollama, "serve"], env=env,
                         stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL,
                         creationflags=getattr(
                             subprocess, "CREATE_NO_WINDOW", 0))
        for _ in range(30):
            status, _ = api(args.port, "/v1/models")
            if status == 200:
                break
            time.sleep(2)
    _, lst = run([ollama, "list"], 60, env)
    report["base_present"] = args.base_model.split(":")[0] in lst
    report["model_present"] = args.model in lst
    if not args.check:
        if not report["base_present"]:
            code, out = run([ollama, "pull", args.base_model], 1800,
                            env)
            report["pulled"] = code == 0
            if code != 0:
                print("pull failed:\n" + out[-1500:])
                return 1
        modelfile = os.path.join(HERE, "Modelfile.scout")
        with open(modelfile, "w") as f:
            f.write("FROM %s\nPARAMETER num_ctx %d\n"
                    "PARAMETER temperature 0.35\n"
                    % (args.base_model, args.context))
        code, out = run([ollama, "create", args.model,
                         "-f", modelfile], 300, env)
        report["created"] = code == 0
        if code != 0:
            print("create failed:\n" + out[-1500:])
            return 1
        report["env_guards"] = set_user_env(ENV_GUARDS)
    status, models = api(args.port, "/v1/models")
    report["models_status"] = status
    report["models"] = [m.get("id") for m in models.get("data", [])]
    if status != 200:
        print(json.dumps(report, indent=2))
        return 1
    if not args.check:
        r = update_resident(args.config, args.resident, args.model,
                            args.port, enable=not args.no_enable)
        report["resident_enabled"] = bool(r.get("enabled"))
        t0 = time.time()
        status, chat = api(args.port, "/v1/chat/completions", {
            "model": args.model,
            "messages": [{"role": "user",
                          "content": "Reply with exactly: scout ready"}],
            "max_tokens": 64, "temperature": 0,
            # Same extra body the runner sends local models; must
            # not error on Ollama's OpenAI-compat endpoint.
            "chat_template_kwargs": {"enable_thinking": False},
            "keep_alive": -1},
            timeout=300)
        report["chat_status"] = status
        report["chat_seconds"] = round(time.time() - t0, 2)
        try:
            report["chat_reply"] = chat["choices"][0]["message"][
                "content"].strip()[:80]
        except (KeyError, IndexError, TypeError):
            report["chat_reply"] = ""
    print(json.dumps(report, indent=2))
    return 0 if status == 200 else 1


if __name__ == "__main__":
    sys.exit(main())
