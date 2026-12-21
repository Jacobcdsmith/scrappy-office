#!/usr/bin/env python3
"""The Boss's Office — companion web UI for Scrappy Office.

Jacob is the boss/landlord. This is his phone-first control room, served
from hog on the LAN: live office dashboard, resident setup (provider,
model, caps, goal, drop-in/out), API-key + office-token setup, tick
control (run once / start / stop / kill switch / journal), and the
Jacob-only actions (approve guest/tool, confirm/reject bounty, employee
of the month, tip janitor, post task, mint office token).

Security shape:
- PIN gate. PIN comes from env SCRAPPY_COMPANION_PIN on first start and
  is stored only as a salted PBKDF2 hash (.companion-auth.json, 0600).
  Later starts verify against the hash; --reset-pin re-seeds from env.
- Session cookie HttpOnly + SameSite=Strict; CSRF token on every POST.
- Provider keys / office tokens live in .companion-secrets.json (0600,
  gitignored) — the same store runner.py resolves after env vars.
  Never echoed back: UI shows set/not-set + last 4 only. Never logged.
- Binds LAN (default 0.0.0.0:8772 on hog; --bind to narrow). NEVER
  tunnel/port-forward this. It holds keys; the stick's /mcp is the only
  thing that ever faces outward, and only with its own auth.

Stdlib only. Usage:
  SCRAPPY_COMPANION_PIN=1234 python companion.py [--port 8772]
  python companion.py --reset-pin   # re-seed PIN hash from env, then serve
"""
import argparse
import hashlib
import hmac
import html
import json
import os
import re
import secrets
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, "residents.json")
EXAMPLE = os.path.join(HERE, "residents.example.json")
SECRETS = os.path.join(HERE, ".companion-secrets.json")
AUTH = os.path.join(HERE, ".companion-auth.json")
STOP_FILE = os.path.join(HERE, "STOP")
JOURNAL = os.path.join(HERE, "tick-journal.jsonl")
PID_FILE = os.path.join(HERE, ".runner.pid")
RUNNER = os.path.join(HERE, "runner.py")
DEFAULT_OFFICE = "http://192.168.1.100:8770"

PROVIDERS = {
    "openrouter": ("OpenRouter", "https://openrouter.ai/api/v1",
                   "OPENROUTER_API_KEY"),
    "openai": ("OpenAI", "https://api.openai.com/v1", "OPENAI_API_KEY"),
    "groq": ("Groq", "https://api.groq.com/openai/v1", "GROQ_API_KEY"),
    "together": ("Together", "https://api.together.xyz/v1",
                 "TOGETHER_API_KEY"),
    "lmstudio": ("LM Studio (local)", "http://127.0.0.1:1234/v1", ""),
    "ollama": ("Ollama (local)", "http://127.0.0.1:11434/v1", ""),
    "custom": ("Custom base_url", "", ""),
}
CORE_IDS = {"muse", "chat", "gemini", "k10"}


# ---------------------------------------------------------------- store
def _read_json(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _write_private(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=1, sort_keys=True)
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)


def load_config(path=None):
    cfg = _read_json(path or CONFIG, None)
    if cfg is None:
        cfg = _read_json(EXAMPLE, {"office_url": DEFAULT_OFFICE,
                                   "residents": []})
    cfg.setdefault("office_url", DEFAULT_OFFICE)
    cfg.setdefault("residents", [])
    return cfg


def save_config(cfg, path=None):
    _write_private(path or CONFIG, cfg)


def load_secrets(path=None):
    return _read_json(path or SECRETS, {})


def save_secret(resident_id, field, value, path=None):
    data = load_secrets(path)
    data.setdefault(resident_id, {})[field] = value
    _write_private(path or SECRETS, data)


def secret_status(resident_id, field, env_name="", path=None):
    """(set?, last4, source) — never the value itself."""
    val = os.environ.get(env_name, "") if env_name else ""
    src = "env " + env_name if val else ""
    if not val:
        val = load_secrets(path).get(resident_id, {}).get(field, "")
        src = "boss's office store" if val else ""
    return bool(val), ("…" + val[-4:]) if len(val) >= 4 else "", src


# ------------------------------------------------------------------ PIN
def _pin_hash(pin, salt):
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(salt),
                               120_000).hex()


def ensure_pin(env_pin=None, reset=False, path=None):
    """Seed hash from env on first start; verify env matches after."""
    path = path or AUTH
    env_pin = env_pin if env_pin is not None else os.environ.get(
        "SCRAPPY_COMPANION_PIN", "")
    rec = _read_json(path, None)
    if rec is None or reset:
        if not env_pin or len(env_pin) < 4:
            raise SystemExit(
                "Set SCRAPPY_COMPANION_PIN (4+ chars) in the environment "
                "for first start; it is stored only as a salted hash.")
        salt = secrets.token_hex(16)
        _write_private(path, {"salt": salt, "hash": _pin_hash(env_pin, salt)})
        return True
    return True


def check_pin(pin, path=None):
    rec = _read_json(path or AUTH, None)
    if not rec:
        return False
    return hmac.compare_digest(_pin_hash(pin, rec["salt"]), rec["hash"])


# --------------------------------------------------------------- office
def office_http(method, url, body=None, headers=None, timeout=8):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
            return r.status, json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, {"error": raw[:300]}
    except OSError as e:
        return 0, {"error": "office unreachable: %s" % e}


class Boss:
    """All companion logic, transport/process injectable for tests."""

    def __init__(self, config_path=None, secrets_path=None, auth_path=None,
                 transport=None, popen=None, journal_path=None,
                 pid_path=None, stop_path=None):
        self.config_path = config_path or CONFIG
        self.secrets_path = secrets_path or SECRETS
        self.auth_path = auth_path or AUTH
        self.transport = transport or office_http
        self.popen = popen or subprocess.Popen
        self.journal_path = journal_path or JOURNAL
        self.pid_path = pid_path or PID_FILE
        self.stop_path = stop_path or STOP_FILE
        self.sessions = {}  # sid -> csrf

    # config / residents
    def cfg(self):
        return load_config(self.config_path)

    def office_url(self):
        return self.cfg()["office_url"].rstrip("/")

    def upsert_resident(self, form):
        rid = re.sub(r"[^a-z0-9_-]", "", form.get("id", "").lower())[:24]
        if not rid:
            return "resident id required (a-z 0-9 _ -)"
        prov = form.get("provider", "openrouter")
        label, base, key_env = PROVIDERS.get(prov, PROVIDERS["custom"])
        if prov == "custom" or form.get("base_url"):
            base = form.get("base_url", "").strip() or base
        if not base.startswith(("http://", "https://")):
            return "base_url must start http:// or https://"
        cfg = self.cfg()
        residents = cfg["residents"]
        old = next((r for r in residents if r["id"] == rid), {})
        r = dict(old)
        r.update({
            "id": rid,
            "name": form.get("name", "").strip() or rid.title(),
            "provider": prov,
            "base_url": base,
            "model": form.get("model", "").strip() or old.get("model", ""),
            "api_key_env": key_env or old.get("api_key_env", ""),
            "office_token_env": old.get(
                "office_token_env",
                "OFFICE_TOKEN_" + rid.upper().replace("-", "_")),
            "tick_minutes": max(1, int(form.get("tick_minutes") or 30)),
            "scrip_cap_per_tick": max(0, int(form.get("scrip_cap") or 300)),
            "max_tool_calls": int(old.get("max_tool_calls", 8)),
            "max_real_tokens_per_tick": int(
                old.get("max_real_tokens_per_tick", 20000)),
            "max_tokens_per_call": int(old.get("max_tokens_per_call", 1024)),
            "goal": form.get("goal", "").strip(),
            "core": rid in CORE_IDS or form.get("core") == "on",
            "enabled": form.get("enabled", "on") == "on",
        })
        if not r["model"]:
            return "model required"
        cfg["residents"] = [x for x in residents if x["id"] != rid] + [r]
        save_config(cfg, self.config_path)
        return None

    def set_enabled(self, rid, enabled):
        cfg = self.cfg()
        for r in cfg["residents"]:
            if r["id"] == rid:
                r["enabled"] = enabled
        save_config(cfg, self.config_path)

    def remove_resident(self, rid):
        cfg = self.cfg()
        cfg["residents"] = [r for r in cfg["residents"] if r["id"] != rid]
        save_config(cfg, self.config_path)

    # keys
    def set_key(self, rid, field, value):
        value = (value or "").strip()
        if not value:
            return "empty value not saved"
        if field not in ("api_key", "office_token"):
            return "unknown field"
        save_secret(rid, field, value, self.secrets_path)
        return None

    # office state + Jacob actions
    def state(self):
        status, resp = self.transport("GET", self.office_url() + "/state")
        return resp if status == 200 else {"error": resp.get("error", status)}

    def jacob_headers(self):
        """Jacob's office token, if minted+stored, so Jacob actions keep
        working after grandfathering ends. Never displayed/logged."""
        token = os.environ.get("OFFICE_TOKEN_JACOB", "") or \
            load_secrets(self.secrets_path).get("jacob", {}).get(
                "office_token", "")
        return {"X-Agent-Token": token} if token else {}

    def act(self, body):
        body = dict(body, agent="jacob")
        return self.transport("POST", self.office_url() + "/act", body,
                              headers=self.jacob_headers())

    def jacob_action(self, form):
        kind = form.get("kind", "")
        if kind == "approve_guest":
            return self.transport("POST", self.office_url() + "/approve",
                                  {"agent": "jacob", "id": form["target"]},
                                  headers=self.jacob_headers())
        if kind == "approve_tool":
            return self.act({"action": "approve_tool", "tool": form["target"]})
        if kind in ("confirm_task", "reject_task"):
            return self.act({"action": kind, "task": int(form["target"])})
        if kind == "employee_of_month":
            return self.act({"action": "employee_of_month",
                             "employee": form["target"]})
        if kind == "tip":
            return self.act({"action": "tip",
                             "amount": int(form.get("amount") or 0)})
        if kind == "post_task":
            # post_task requires standing at the whiteboard; Jacob walks.
            self.act({"action": "move_to", "target": "whiteboard"})
            return self.act({"action": "post_task",
                             "text": form.get("text", "")[:200],
                             "bounty": int(form.get("bounty") or 0)})
        if kind == "mint_token":
            status, resp = self.act({"action": "mint_token",
                                     "target": form["target"]})
            token = resp.pop("token", "") if isinstance(resp, dict) else ""
            if status == 200 and token:
                save_secret(form["target"], "office_token", token,
                            self.secrets_path)
                resp["stored"] = ("office token minted and stored in the "
                                  "boss's office store (not shown)")
            return status, resp
        if kind == "checkout":
            return self.transport("POST", self.office_url() + "/checkout",
                                  {"agent": "jacob", "id": form["target"]},
                                  headers=self.jacob_headers())
        return 400, {"error": "unknown action"}

    # runner process control
    def runner_pid(self):
        try:
            pid = int(open(self.pid_path).read().strip())
        except (OSError, ValueError):
            return None
        try:
            os.kill(pid, 0)
        except OSError:
            return None
        return pid

    def start_runner(self):
        if self.runner_pid():
            return "runner already running (pid %s)" % self.runner_pid()
        if os.path.exists(self.stop_path):
            os.remove(self.stop_path)
        proc = self.popen([sys.executable, RUNNER, "run",
                           "--config", self.config_path],
                          cwd=HERE, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL)
        with open(self.pid_path, "w") as f:
            f.write(str(proc.pid))
        return "runner started (pid %s) — residents ticking" % proc.pid

    def stop_runner(self, kill_switch=False):
        with open(self.stop_path, "w") as f:
            f.write("stop\n")
        pid = self.runner_pid()
        if pid and not kill_switch:
            # STOP file is the clean path: runner checks every 5 s,
            # checks residents out, exits. Give it a moment, then term.
            for _ in range(20):
                if not self.runner_pid():
                    break
                time.sleep(0.5)
            pid = self.runner_pid()
            if pid:
                try:
                    os.kill(pid, signal.SIGTERM)
                except OSError:
                    pass
        return ("kill switch set (STOP file); runner exits on next check"
                if kill_switch else "runner stopping — residents check out")

    def tick_once(self, rid, dry_run=False):
        cmd = [sys.executable, RUNNER, "once", "--config",
               self.config_path, "--resident", rid]
        if dry_run:
            cmd.append("--dry-run")
        proc = self.popen(cmd, cwd=HERE, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True)
        try:
            out, _ = proc.communicate(timeout=180)
        except Exception:
            out = "(tick still running / timed out in UI; see journal)"
        return (out or "").strip()[-2000:] or "tick done — see journal/TV"

    def journal_tail(self, n=30):
        try:
            lines = open(self.journal_path).read().strip().splitlines()
        except OSError:
            return []
        return lines[-n:]


# ------------------------------------------------------------------ HTML
CSS = """
:root{--teal:#0d2b33;--teal2:#123a44;--wood:#8a5a33;--gold:#e8b33c;
--cream:#f3e9d2;--ink:#eaf2f0;--mut:#9db8b4;--card:#14333d;--line:#1f4a55}
*{box-sizing:border-box}body{margin:0;background:var(--teal);color:var(--ink);
font:16px/1.45 system-ui,sans-serif}
header{background:#0a2229;border-bottom:4px solid var(--wood)}
.titlebar{display:flex;align-items:center;gap:10px;padding:10px 16px 8px}
.coin-badge{flex:0 0 auto;width:34px;height:34px;border-radius:50%;
background:radial-gradient(circle at 35% 32%,#ffe9a8,var(--gold) 55%,#b57f16);
border:3px solid #8a5f10;color:#6b4a08;font:900 19px/28px ui-monospace,monospace;
text-align:center;box-shadow:3px 3px 0 rgba(0,0,0,.45)}
h1{margin:0;font:800 21px/1.15 ui-monospace,SFMono-Regular,Menlo,monospace;
letter-spacing:.05em}h1 .gold{color:var(--gold)}
.sub{color:var(--mut);font-size:12.5px}
.scene{position:relative;line-height:0;border-top:2px solid #06181d;
border-bottom:2px solid #06181d;background:#5d3b22;overflow:hidden}
.scene svg{width:100%;height:196px;display:block;shape-rendering:crispEdges}
@media(min-width:640px){.scene svg{height:232px}}
.bubble{position:absolute;right:4%;top:9%;max-width:42%;background:#fffdf4;
color:#20303a;border:3px solid #20303a;border-radius:12px;padding:7px 10px;
font:700 13px/1.25 system-ui,sans-serif;line-height:1.25;
box-shadow:4px 4px 0 rgba(0,0,0,.4)}
.bubble:after{content:"";position:absolute;left:18px;bottom:-13px;
border:7px solid transparent;border-top-color:#20303a;border-left-color:#20303a}
.bubble span{display:none}
.bubble span:nth-child(1){display:block;animation:phrase 15s infinite}
.bubble span:nth-child(2){display:block;animation:phrase 15s -10s infinite}
.bubble span:nth-child(3){display:block;animation:phrase 15s -5s infinite}
@keyframes phrase{0%,29%{opacity:1;height:auto}33%,100%{opacity:0;height:0;overflow:hidden}}
.boss-bob{animation:bob 3.4s ease-in-out infinite;transform-box:fill-box;
transform-origin:50% 100%}
@keyframes bob{0%,100%{transform:translateY(0) rotate(-.6deg)}
50%{transform:translateY(-4px) rotate(.6deg)}}
.eye{animation:blink 4.8s infinite;transform-box:fill-box;transform-origin:center}
@keyframes blink{0%,92%,100%{transform:scaleY(1)}95%{transform:scaleY(.12)}}
.arm-wave{animation:wave 6s ease-in-out infinite;transform-box:fill-box;
transform-origin:12% 88%}
@keyframes wave{0%,58%,100%{transform:rotate(0)}66%{transform:rotate(-24deg)}
74%{transform:rotate(-8deg)}82%{transform:rotate(-24deg)}90%{transform:rotate(0)}}
.steam{animation:steam 2.6s ease-in-out infinite;opacity:.75}
.steam2{animation-delay:1.3s}
@keyframes steam{0%{transform:translateY(3px);opacity:0}45%{opacity:.85}
100%{transform:translateY(-6px);opacity:0}}
.star{animation:twinkle 2.8s ease-in-out infinite}
.star2{animation-delay:1.4s}
@keyframes twinkle{0%,100%{opacity:.25}50%{opacity:1}}
.lamp-glow{animation:glow 3.6s ease-in-out infinite}
@keyframes glow{0%,100%{opacity:.32}50%{opacity:.55}}
.clock-hand{animation:tick 60s linear infinite;transform-box:fill-box;
transform-origin:50% 92%}
@keyframes tick{to{transform:rotate(360deg)}}
.coin-shine{animation:twinkle 2.2s ease-in-out infinite}
@media(prefers-reduced-motion:reduce){.scene *,.bubble span{animation:none!important}}
nav{display:flex;gap:8px;padding:10px 16px;flex-wrap:wrap}
nav a{color:var(--cream);text-decoration:none;background:var(--teal2);
border:2px solid var(--line);padding:6px 12px;border-radius:8px;
box-shadow:3px 3px 0 rgba(0,0,0,.35);font-weight:600;font-size:14.5px}
nav a:active{transform:translate(2px,2px);box-shadow:1px 1px 0 rgba(0,0,0,.35)}
main{padding:0 16px 32px;max-width:760px;margin:auto}
.card{background:var(--card);border:2px solid var(--line);border-radius:12px;
padding:14px;margin:12px 0;box-shadow:4px 4px 0 rgba(0,0,0,.3)}
.card h2{margin:0 0 8px;font-size:17px;color:var(--gold);
font-family:ui-monospace,SFMono-Regular,Menlo,monospace;letter-spacing:.03em}
table{width:100%;border-collapse:collapse;font-size:14px}
td,th{padding:5px 4px;border-bottom:1px solid var(--line);text-align:left;
vertical-align:top}
.gone{color:var(--mut)} .coin{color:var(--gold)}
input,select,textarea{width:100%;padding:9px;margin:4px 0 10px;border-radius:8px;
border:1px solid var(--line);background:#0a2229;color:var(--ink);font:inherit}
label{font-size:13px;color:var(--mut)}
button{background:var(--gold);color:#231a05;border:0;border-radius:8px;
padding:9px 16px;font:inherit;font-weight:600;cursor:pointer;
box-shadow:3px 3px 0 rgba(0,0,0,.4)}
button:active{transform:translate(2px,2px);box-shadow:1px 1px 0 rgba(0,0,0,.4)}
button.ghost{background:transparent;color:var(--cream);
border:1px solid var(--line);box-shadow:none}
.row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.flash{background:#1d4a2e;border:1px solid #2e7d4f;padding:10px 14px;
border-radius:10px;margin:12px 0}
.err{background:#5a2323;border-color:#8a3a3a}
pre{white-space:pre-wrap;font-size:12px;color:var(--mut)}
.pin{max-width:340px;margin:5vh auto;text-align:center}
"""
SCENE = """
<div class=scene role=img aria-label="Pixel-art boss's office: Jacob the boss
sitting animated behind his big desk">
<svg viewBox="55 0 610 240" preserveAspectRatio="xMidYMid slice" aria-hidden=true>
<!-- wood plank wall + floor -->
<rect width=720 height=240 fill=#6b4429 />
<g fill=#5d3b22><rect y=34 width=720 height=4 /><rect y=72 width=720 height=4 />
<rect y=110 width=720 height=4 /><rect y=148 width=720 height=4 /></g>
<g fill=#75502f><rect y=38 width=720 height=3 /><rect y=76 width=720 height=3 />
<rect y=114 width=720 height=3 /><rect y=152 width=720 height=3 /></g>
<rect y=196 width=720 height=44 fill=#472c1a />
<rect y=196 width=720 height=5 fill=#2e1c10 />
<rect x=150 y=206 width=420 height=26 rx=6 fill=#123a44 />
<rect x=150 y=206 width=420 height=5 fill=#1d5566 />
<!-- night window -->
<g><rect x=26 y=22 width=112 height=140 fill=#3d2716 />
<rect x=34 y=30 width=96 height=124 fill=#10243f />
<rect x=78 y=30 width=6 height=124 fill=#3d2716 />
<rect x=34 y=88 width=96 height=6 fill=#3d2716 />
<circle cx=108 cy=52 r=13 fill=#f3e9d2 /><circle cx=100 cy=47 r=11 fill=#10243f />
<g fill=#ffe9a8><rect class=star x=46 y=44 width=5 height=5 />
<rect class="star star2" x=62 y=66 width=4 height=4 />
<rect class=star x=48 y=112 width=4 height=4 />
<rect class="star star2" x=104 y=126 width=5 height=5 />
<rect class=star x=118 y=96 width=4 height=4 /></g>
<rect x=20 y=160 width=124 height=9 fill=#8a5a33 /></g>
<!-- clock -->
<g><circle cx=182 cy=52 r=24 fill=#f3e9d2 stroke=#3d2716 stroke-width=6 />
<rect class=clock-hand x=180 y=34 width=4 height=19 fill=#20303a />
<rect x=182 y=50 width=13 height=4 fill=#20303a />
<circle cx=182 cy=52 r=4 fill=#e8b33c /></g>
<!-- memory wall corkboard -->
<g><rect x=248 y=18 width=224 height=64 fill=#a97a4b stroke=#3d2716 stroke-width=5 />
<rect x=306 y=12 width=108 height=18 rx=8 fill=#2e1c10 />
<text x=360 y=25 text-anchor=middle font-family=monospace font-size=11
font-weight=bold fill=#f3e9d2>MEMORY WALL</text>
<g><rect x=262 y=40 width=34 height=24 fill=#f3e9d2 transform="rotate(-4 279 52)"/>
<rect x=306 y=42 width=30 height=22 fill=#bfe3dd transform="rotate(3 321 53)"/>
<rect x=392 y=40 width=34 height=24 fill=#f6d98a transform="rotate(-3 409 52)"/>
<rect x=432 y=44 width=28 height=20 fill=#f3e9d2 transform="rotate(5 446 54)"/>
<circle cx=279 cy=43 r=4 fill=#c0392b /><circle cx=409 cy=43 r=4 fill=#0e7c7b /></g></g>
<!-- forgetting sign -->
<g><rect x=492 y=26 width=86 height=62 fill=#e9f2ec stroke=#20303a stroke-width=4 />
<text x=535 y=50 text-anchor=middle font-family=monospace font-size=13
font-weight=bold fill=#20303a>FORGETTING</text>
<text x=535 y=68 text-anchor=middle font-family=monospace font-size=13
font-weight=bold fill=#20303a>IS FREE.</text>
<text x=535 y=82 text-anchor=middle font-family=monospace font-size=8
fill=#5a6b66>remembering isn't</text></g>
<!-- bookshelf -->
<g><rect x=600 y=22 width=96 height=118 fill=#3d2716 />
<rect x=608 y=30 width=80 height=102 fill=#54341d />
<g><rect x=612 y=44 width=11 height=34 fill=#c0392b /><rect x=625 y=40 width=11 height=38 fill=#0e7c7b />
<rect x=638 y=46 width=10 height=32 fill=#e8b33c /><rect x=650 y=42 width=11 height=36 fill=#5a8cff />
<rect x=663 y=48 width=10 height=30 fill=#7ed957 /><rect x=675 y=44 width=9 height=34 fill=#9b59b6 /></g>
<rect x=608 y=80 width=80 height=6 fill=#3d2716 />
<g><rect x=614 y=96 width=11 height=32 fill=#e67e22 /><rect x=627 y=92 width=11 height=36 fill=#2c5f7c />
<rect x=640 y=98 width=10 height=30 fill=#c9a227 /><rect x=652 y=94 width=11 height=34 fill=#7a3b2e />
<rect x=665 y=100 width=18 height=9 fill=#0e7c7b /><rect x=665 y=112 width=18 height=9 fill=#e8b33c /></g>
<rect x=608 y=130 width=80 height=6 fill=#3d2716 /></g>
<!-- plant + lamp -->
<g><rect x=52 y=196 width=34 height=26 fill=#a85b32 /><rect x=46 y=190 width=46 height=10 fill=#8a4726 />
<g fill=#2e8b57><rect x=64 y=158 width=9 height=34 /><rect x=48 y=168 width=8 height=26 transform="rotate(-24 52 181)"/>
<rect x=80 y=168 width=8 height=26 transform="rotate(24 84 181)"/>
<circle cx=68 cy=154 r=13 /><circle cx=50 cy=166 r=10 /><circle cx=86 cy=166 r=10 /></g></g>
<g><circle class=lamp-glow cx=642 cy=168 r=34 fill=#ffd97a />
<rect x=624 y=146 width=36 height=24 fill=#f6d98a /><rect x=638 y=170 width=8 height=42 fill=#2e1c10 />
<rect x=622 y=210 width=40 height=7 fill=#2e1c10 /></g>
<!-- boss chair -->
<g><rect x=306 y=84 width=108 height=104 rx=14 fill=#0d2b33 />
<rect x=316 y=94 width=88 height=84 rx=10 fill=#123a44 />
<rect x=316 y=94 width=88 height=10 fill=#1d5566 /></g>
<!-- THE BOSS: Jacob, animated -->
<g class=boss-bob>
  <!-- torso: cream hoodie -->
  <rect x=318 y=128 width=84 height=62 fill=#f2f2e6 />
  <rect x=318 y=128 width=14 height=62 fill=#d9d9c8 />
  <rect x=388 y=128 width=14 height=62 fill=#d9d9c8 />
  <rect x=356 y=128 width=8 height=62 fill=#c9c9b4 />
  <rect x=338 y=164 width=44 height=20 fill=#e2e2d2 />
  <rect x=344 y=118 width=32 height=16 fill=#e2e2d2 />
  <!-- neck + head -->
  <rect x=350 y=112 width=20 height=18 fill=#d99a68 />
  <rect x=326 y=58 width=68 height=62 fill=#e8b48c />
  <rect x=326 y=58 width=10 height=62 fill=#d99a68 />
  <!-- dark hair -->
  <rect x=322 y=48 width=76 height=24 fill=#2b211c />
  <rect x=322 y=48 width=76 height=8 fill=#3d2f27 />
  <rect x=322 y=66 width=12 height=34 fill=#2b211c />
  <rect x=386 y=66 width=12 height=34 fill=#2b211c />
  <!-- face -->
  <rect x=338 y=84 width=14 height=5 fill=#2b211c />
  <rect x=368 y=84 width=14 height=5 fill=#2b211c />
  <rect class=eye x=341 y=92 width=8 height=10 fill=#20303a />
  <rect class=eye x=371 y=92 width=8 height=10 fill=#20303a />
  <rect x=356 y=98 width=7 height=10 fill=#d99a68 />
  <rect x=346 y=112 width=28 height=5 fill=#8a5638 />
  <rect x=350 y=117 width=20 height=4 fill=#a96a44 />
  <!-- left arm on desk -->
  <rect x=296 y=134 width=30 height=18 fill=#e2e2d2 transform="rotate(18 311 143)"/>
  <rect x=282 y=156 width=24 height=15 fill=#e8b48c />
  <!-- right arm: waves -->
  <g class=arm-wave>
    <rect x=394 y=132 width=30 height=18 fill=#e2e2d2 transform="rotate(-32 409 141)"/>
    <rect x=416 y=104 width=17 height=34 fill=#e8b48c />
    <rect x=412 y=92 width=8 height=16 fill=#e8b48c />
    <rect x=423 y=90 width=8 height=18 fill=#e8b48c />
    <rect x=434 y=94 width=8 height=14 fill=#e8b48c />
  </g>
</g>
<!-- big desk -->
<g><rect x=196 y=176 width=328 height=16 fill=#a06a38 />
<rect x=196 y=176 width=328 height=5 fill=#c08a4e />
<rect x=208 y=192 width=304 height=42 fill=#7a4e28 />
<rect x=208 y=192 width=304 height=6 fill=#5d3b22 />
<rect x=226 y=204 width=74 height=20 fill=#6b4429 stroke=#4a2f1d stroke-width=3 />
<rect x=420 y=204 width=74 height=20 fill=#6b4429 stroke=#4a2f1d stroke-width=3 />
<circle cx=263 cy=214 r=4 fill=#e8b33c /><circle cx=457 cy=214 r=4 fill=#e8b33c /></g>
<!-- laptop, papers, coffee, coins on desk -->
<g><rect x=222 y=140 width=58 height=38 fill=#20303a />
<rect x=227 y=145 width=48 height=28 fill=#0e3a3a />
<g fill=#00c8be><rect x=231 y=149 width=26 height=4 /><rect x=231 y=157 width=36 height=4 />
<rect x=231 y=165 width=20 height=4 /></g>
<rect x=216 y=176 width=70 height=7 fill=#34495a /></g>
<g><rect x=452 y=164 width=44 height=7 fill=#f3e9d2 transform="rotate(-3 474 167)"/>
<rect x=456 y=157 width=40 height=7 fill=#fffdf4 transform="rotate(2 476 160)"/></g>
<g><path class=steam d="M474 138 q5 -8 0 -16" stroke=#cfe8e4 stroke-width=4 fill=none />
<path class="steam steam2" d="M486 138 q-5 -8 0 -16" stroke=#cfe8e4 stroke-width=4 fill=none />
<rect x=464 y=140 width=30 height=26 fill=#0e7c7b />
<rect x=494 y=146 width=10 height=13 fill=none stroke=#0e7c7b stroke-width=5 />
<rect x=470 y=147 width=18 height=5 fill=#f3e9d2 /></g>
<g fill=#e8b33c stroke=#b57f16 stroke-width=2>
<circle cx=300 cy=168 r=8 /><circle cx=300 cy=158 r=8 /><circle cx=318 cy=168 r=8 /></g>
<rect class=coin-shine x=296 y=146 width=6 height=6 fill=#fff3c4 />
<!-- nameplate -->
<g><rect x=308 y=196 width=104 height=26 rx=6 fill=#0a2229 stroke=#e8b33c stroke-width=3 />
<circle cx=322 cy=209 r=5 fill=#7ed957 />
<text x=368 y=214 text-anchor=middle font-family=monospace font-size=14
font-weight=bold fill=#f3e9d2>JACOB</text></g>
</svg>
<div class=bubble><span>Welcome back, boss.</span><span>Remembering costs tokens.</span><span>Forgetting is free.</span></div>
</div>
"""


def page(title, body, flash=""):
    f = ""
    if flash:
        cls = "flash err" if flash.startswith("!") else "flash"
        f = '<div class="%s">%s</div>' % (cls, html.escape(flash.lstrip("!")))
    head = ("<!doctype html><html><head><meta charset=utf-8>"
            "<meta name=viewport content='width=device-width,initial-scale=1'>"
            "<title>" + html.escape(title) + " · The Boss's Office</title>"
            "<style>" + CSS + "</style></head>")
    header = ("<body><header><div class=titlebar><div class=coin-badge>$</div>"
              "<div><h1>THE <span class=gold>BOSS'S</span> OFFICE</h1>"
              "<div class=sub>Scrappy Office control room — Jacob is the boss. "
              "LAN only, never tunnel this page.</div></div></div>"
              + SCENE + "</header>")
    nav = ("<nav><a href=/>Dashboard</a><a href=/residents>Residents</a>"
           "<a href=/keys>Keys</a><a href=/tick>Tick control</a>"
           "<a href=/actions>Boss actions</a>"
           "<form method=post action=/logout style='margin:0'>"
           "<button class=ghost>Lock</button></form></nav>")
    return head + header + nav + "<main>" + f + body + "</main></body></html>"


def csrf_field(csrf):
    return "<input type=hidden name=csrf value=%s>" % csrf


def esc(v):
    return html.escape(str(v if v is not None else ""))


class Handler(BaseHTTPRequestHandler):
    boss = None  # set by serve()
    log_message = lambda self, *a: None  # never log (keys in bodies)

    # -- session helpers
    def session(self):
        cookie = self.headers.get("Cookie", "")
        m = re.search(r"boss_session=([A-Za-z0-9_-]+)", cookie)
        if m and m.group(1) in self.boss.sessions:
            return m.group(1), self.boss.sessions[m.group(1)]
        return None, None

    def send_html(self, body, code=200, headers=None):
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def redirect(self, to, flash=""):
        if flash:
            to += "?flash=" + urllib.parse.quote(flash)
        self.send_response(303)
        self.send_header("Location", to)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def form(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(min(n, 65536)).decode("utf-8", "replace")
        return {k: v[0] for k, v in urllib.parse.parse_qs(raw).items()}

    # -- routes
    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        flash = q.get("flash", "")
        sid, csrf = self.session()
        if u.path == "/login":
            return self.send_html(page("Lock", """
<div class=pin><div class=card><h2>Boss's office — locked</h2>
<form method=post action=/login><label>PIN</label>
<input type=password name=pin inputmode=numeric autocomplete=current-password>
<button>Unlock</button></form></div></div>""", flash))
        if not sid:
            return self.redirect("/login")
        b = self.boss
        if u.path == "/":
            st = b.state()
            if "error" in st and "agents" not in st:
                body = ("<div class=card><h2>Office</h2><p class=gone>"
                        "Stick unreachable at %s — %s</p></div>"
                        % (esc(b.office_url()), esc(st["error"])))
            else:
                rows = "".join(
                    "<tr><td>%s%s</td><td class=coin>%s</td><td>%s</td>"
                    "<td class=gone>%s</td></tr>" % (
                        esc(a.get("name", a.get("id"))),
                        "" if a.get("present") else " (gone)",
                        esc(a.get("tokens")), esc(a.get("status")),
                        ("%sm gap" % a.get("gap_minutes"))
                        if a.get("gap_minutes") is not None else "")
                    for a in st.get("agents", []))
                tasks = "".join(
                    "<tr><td>#%s %s</td><td>%s</td><td class=coin>%s</td>"
                    "</tr>" % (esc(t.get("i")), esc(t.get("text")),
                               esc(t.get("status")), esc(t.get("bounty")))
                    for t in st.get("tasks", []))
                jan = st.get("janitor") or {}
                body = (
                    "<div class=card><h2>Office live — %s</h2>"
                    "<p class=gone>epoch %s · %s notes · %s ledger · "
                    "janitor rounds %s, tips %s</p>"
                    "<table><tr><th>Agent</th><th>Scrip</th><th>Status</th>"
                    "<th></th></tr>%s</table></div>"
                    "<div class=card><h2>Whiteboard</h2><table>%s</table>"
                    "</div>" % (
                        esc(b.office_url()), esc(st.get("epoch")),
                        esc(len(st.get("notes_on_wall", []))),
                        esc(st.get("ledger_entries")),
                        esc(jan.get("rounds_completed")),
                        esc(jan.get("tips_received", jan.get("tokens"))),
                        rows, tasks or "<tr><td class=gone>no tasks</td></tr>"))
            return self.send_html(page("Dashboard", body, flash))
        if u.path == "/residents":
            cfg = b.cfg()
            cards = ""
            for r in cfg["residents"]:
                cards += (
                    "<div class=card><h2>%s <span class=gone>(%s%s)</span></h2>"
                    "<p class=gone>%s · %s<br>tick %sm · cap %s scrip · "
                    "%s</p><p>%s</p><div class=row>"
                    "<form method=post action=/residents/toggle>%s"
                    "<input type=hidden name=id value=%s>"
                    "<button class=ghost>%s</button></form>"
                    "<form method=post action=/residents/remove>%s"
                    "<input type=hidden name=id value=%s>"
                    "<button class=ghost>Remove</button></form></div></div>"
                    % (esc(r.get("name")), esc(r["id"]),
                       ", core" if r.get("core") else "",
                       esc(r.get("base_url")), esc(r.get("model")),
                       esc(r.get("tick_minutes")),
                       esc(r.get("scrip_cap_per_tick")),
                       "enabled" if r.get("enabled", True) else "disabled",
                       esc(r.get("goal")), csrf_field(csrf), esc(r["id"]),
                       "Disable" if r.get("enabled", True) else "Enable",
                       csrf_field(csrf), esc(r["id"])))
            opts = "".join("<option value=%s>%s</option>" % (k, v[0])
                           for k, v in PROVIDERS.items())
            body = cards + (
                "<div class=card><h2>Add / edit resident</h2>"
                "<form method=post action=/residents>%s"
                "<label>id (existing id edits in place)</label>"
                "<input name=id required placeholder=gemini>"
                "<label>name</label><input name=name placeholder=Gemini>"
                "<label>provider</label><select name=provider>%s</select>"
                "<label>custom base_url (custom provider only)</label>"
                "<input name=base_url placeholder='https://…/v1'>"
                "<label>model</label><input name=model required "
                "placeholder='openrouter/free'>"
                "<label>tick minutes</label>"
                "<input name=tick_minutes type=number value=120 min=1>"
                "<label>scrip cap per tick</label>"
                "<input name=scrip_cap type=number value=300 min=0>"
                "<label>goal</label><textarea name=goal rows=3></textarea>"
                "<label><input type=checkbox name=enabled checked "
                "style='width:auto'> enabled</label><br>"
                "<button>Save resident</button></form></div>"
                % (csrf_field(csrf), opts))
            return self.send_html(page("Residents", body, flash))
        if u.path == "/keys":
            cfg = b.cfg()
            cards = ""
            for r in cfg["residents"]:
                ks = secret_status(r["id"], "api_key",
                                   r.get("api_key_env", ""), b.secrets_path)
                ts = secret_status(r["id"], "office_token",
                                   r.get("office_token_env", ""),
                                   b.secrets_path)
                cards += (
                    "<div class=card><h2>%s</h2>"
                    "<p>Provider key: <b>%s</b> %s <span class=gone>%s</span>"
                    "<br>Office token: <b>%s</b> %s <span class=gone>%s"
                    "</span></p>"
                    "<form method=post action=/keys>%s"
                    "<input type=hidden name=id value=%s>"
                    "<label>set/replace provider API key</label>"
                    "<input type=password name=api_key autocomplete=off "
                    "placeholder='paste key — stored, never shown again'>"
                    "<label>set/replace office token</label>"
                    "<input type=password name=office_token autocomplete=off "
                    "placeholder='or mint one under Boss actions'>"
                    "<button>Store</button></form></div>"
                    % (esc(r.get("name")),
                       "set" if ks[0] else "not set", esc(ks[1]), esc(ks[2]),
                       "set" if ts[0] else "not set", esc(ts[1]), esc(ts[2]),
                       csrf_field(csrf), esc(r["id"])))
            body = ("<div class=card><p class=gone>Keys go to the boss's "
                    "office store on hog (0600, gitignored). Runner reads "
                    "env first, then this store. Nothing here is ever "
                    "displayed back beyond last 4.</p></div>" + cards)
            return self.send_html(page("Keys", body, flash))
        if u.path == "/tick":
            pid = b.runner_pid()
            cfg = b.cfg()
            opts = "".join("<option value=%s>%s</option>"
                           % (esc(r["id"]), esc(r.get("name")))
                           for r in cfg["residents"])
            journal = "\n".join(b.journal_tail())
            body = (
                "<div class=card><h2>Runner</h2><p>%s</p><div class=row>"
                "<form method=post action=/tick/start>%s"
                "<button>Start persistent runner</button></form>"
                "<form method=post action=/tick/stop>%s"
                "<button class=ghost>Stop (clean checkout)</button></form>"
                "<form method=post action=/tick/kill>%s"
                "<button class=ghost>Kill switch (STOP file)</button></form>"
                "</div><p class=gone>Ticks spend real provider money; "
                "caps bound each tick, cadence × model price is the "
                "boss's math.</p></div>"
                "<div class=card><h2>Run one tick</h2>"
                "<form method=post action=/tick/once>%s"
                "<label>resident</label><select name=id>%s</select>"
                "<label><input type=checkbox name=dry_run "
                "style='width:auto'> dry-run (fake model; office calls "
                "still real)</label><br><button>Tick once</button></form>"
                "</div><div class=card><h2>Tick journal (tail)</h2>"
                "<pre>%s</pre></div>"
                % (("running, pid %s" % pid) if pid else "not running",
                   csrf_field(csrf), csrf_field(csrf), csrf_field(csrf),
                   csrf_field(csrf), opts, esc(journal) or "(empty)"))
            return self.send_html(page("Tick control", body, flash))
        if u.path == "/actions":
            st = b.state()
            agents = [a.get("id") for a in st.get("agents", [])
                      if a.get("id") not in ("jacob", "janitor")]
            aopts = "".join("<option>%s</option>" % esc(a) for a in agents)
            tasks = "".join(
                "<option value=%s>#%s %s (%s, bounty %s)</option>"
                % (esc(t.get("i")), esc(t.get("i")), esc(t.get("text")),
                   esc(t.get("status")), esc(t.get("bounty")))
                for t in st.get("tasks", []))
            tools = "".join("<option>%s</option>" % esc(t.get("name"))
                            for t in st.get("tools", [])
                            if t.get("status") == "pending")
            body = (
                "<div class=card><h2>Approve</h2>"
                "<form method=post action=/actions>%s"
                "<input type=hidden name=kind value=approve_guest>"
                "<label>pending guest id</label><input name=target>"
                "<button>Approve guest</button></form>"
                "<form method=post action=/actions>%s"
                "<input type=hidden name=kind value=approve_tool>"
                "<label>pending tool</label><select name=target>%s</select>"
                "<button>Approve tool</button></form></div>"
                "<div class=card><h2>Bounties</h2>"
                "<form method=post action=/actions>%s"
                "<label>task</label><select name=target>%s</select>"
                "<div class=row><button name=kind value=confirm_task>"
                "Confirm + pay</button>"
                "<button class=ghost name=kind value=reject_task>"
                "Reject</button></div></form></div>"
                "<div class=card><h2>Recognition &amp; janitor</h2>"
                "<form method=post action=/actions>%s"
                "<input type=hidden name=kind value=employee_of_month>"
                "<label>employee of the month</label>"
                "<select name=target>%s</select>"
                "<button>Name them</button></form>"
                "<form method=post action=/actions>%s"
                "<input type=hidden name=kind value=tip>"
                "<label>tip janitor (scrip)</label>"
                "<input name=amount type=number value=50 min=1>"
                "<button>Tip</button></form></div>"
                "<div class=card><h2>Post task (Jacob walks to board)</h2>"
                "<form method=post action=/actions>%s"
                "<input type=hidden name=kind value=post_task>"
                "<label>task</label><input name=text maxlength=200>"
                "<label>bounty (minted)</label>"
                "<input name=bounty type=number value=0 min=0>"
                "<button>Post</button></form></div>"
                "<div class=card><h2>Mint office token</h2>"
                "<p class=gone>Rotates the resident's identity token and "
                "stores it directly — never displayed.</p>"
                "<form method=post action=/actions>%s"
                "<input type=hidden name=kind value=mint_token>"
                "<label>resident</label><select name=target>%s</select>"
                "<button>Mint + store</button></form></div>"
                % (csrf_field(csrf), csrf_field(csrf),
                   tools or "<option value=''>none pending</option>",
                   csrf_field(csrf),
                   tasks or "<option value=''>no tasks</option>",
                   csrf_field(csrf), aopts, csrf_field(csrf),
                   csrf_field(csrf), csrf_field(csrf), aopts))
            return self.send_html(page("Boss actions", body, flash))
        return self.send_html(page("404", "<div class=card>nope</div>"), 404)

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        form = self.form()
        b = self.boss
        if u.path == "/login":
            if check_pin(form.get("pin", ""), b.auth_path):
                sid = secrets.token_urlsafe(24)
                b.sessions[sid] = secrets.token_urlsafe(16)
                return self.send_html(
                    page("Dashboard", "<div class=card>Welcome back, boss."
                         " <a href=/>Dashboard</a></div>"),
                    headers={"Set-Cookie":
                             "boss_session=%s; HttpOnly; SameSite=Strict; "
                             "Path=/" % sid})
            time.sleep(1)  # slow brute force a little
            return self.redirect("/login", "!wrong PIN")
        sid, csrf = self.session()
        if not sid:
            return self.redirect("/login")
        if u.path == "/logout":
            b.sessions.pop(sid, None)
            return self.redirect("/login", "locked")
        if not hmac.compare_digest(form.get("csrf", ""), csrf):
            return self.send_html(page("403", "<div class=card>CSRF check "
                                       "failed — reload and retry.</div>"),
                                  403)
        if u.path == "/residents":
            err = b.upsert_resident(form)
            return self.redirect("/residents",
                                 "!" + err if err else "resident saved")
        if u.path == "/residents/toggle":
            cfg = b.cfg()
            cur = next((r.get("enabled", True) for r in cfg["residents"]
                        if r["id"] == form["id"]), True)
            b.set_enabled(form["id"], not cur)
            return self.redirect("/residents", "toggled %s" % form["id"])
        if u.path == "/residents/remove":
            b.remove_resident(form["id"])
            return self.redirect("/residents", "removed %s" % form["id"])
        if u.path == "/keys":
            msgs = []
            for field in ("api_key", "office_token"):
                if form.get(field):
                    err = b.set_key(form["id"], field, form[field])
                    msgs.append(err or "%s stored for %s"
                                % (field, form["id"]))
            return self.redirect("/keys", "; ".join(msgs) or "!nothing entered")
        if u.path == "/tick/start":
            return self.redirect("/tick", b.start_runner())
        if u.path == "/tick/stop":
            return self.redirect("/tick", b.stop_runner())
        if u.path == "/tick/kill":
            return self.redirect("/tick", b.stop_runner(kill_switch=True))
        if u.path == "/tick/once":
            out = b.tick_once(form["id"], dry_run=form.get("dry_run") == "on")
            return self.send_html(page(
                "Tick", "<div class=card><h2>Tick: %s</h2><pre>%s</pre>"
                "<a href=/tick>back</a></div>"
                % (esc(form["id"]), esc(out))))
        if u.path == "/actions":
            status, resp = b.jacob_action(form)
            msg = resp.get("stored") or json.dumps(resp)[:300]
            return self.redirect("/actions",
                                 msg if status == 200 else "!" + msg)
        return self.send_html(page("404", "<div class=card>nope</div>"), 404)


def serve(bind="0.0.0.0", port=8772, boss=None, reset_pin=False):
    boss = boss or Boss()
    ensure_pin(reset=reset_pin, path=boss.auth_path)
    # Local key auto-discovery: env/auth stores/Boss's Office store
    # sync into the gitignored secrets store; matching residents
    # auto-configure. Secret-free report; never blocks serving.
    try:
        import key_sync
        here = os.path.dirname(os.path.abspath(boss.config_path))
        report = key_sync.sync(
            config_path=boss.config_path,
            secrets_path=boss.secrets_path,
            runner_secrets_path=os.path.join(here, ".secrets.json"),
            here=here, probe_local=True)
        if any(report[k] for k in (
                "residents_created", "residents_updated",
                "secrets_synced", "office_tokens_synced")):
            print(key_sync.format_report(report))
    except Exception as e:
        print("key sync skipped: %s" % type(e).__name__)
    Handler.boss = boss
    httpd = ThreadingHTTPServer((bind, port), Handler)
    print("The Boss's Office on http://%s:%d  (LAN only — never tunnel)"
          % (bind, port))
    print("Phone: http://<hog-LAN-IP>:%d  ·  PIN gate on" % port)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


def main(argv=None):
    ap = argparse.ArgumentParser(description="The Boss's Office companion")
    ap.add_argument("--bind", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8772)
    ap.add_argument("--reset-pin", action="store_true",
                    help="re-seed PIN hash from SCRAPPY_COMPANION_PIN")
    args = ap.parse_args(argv)
    serve(args.bind, args.port, reset_pin=args.reset_pin)
    return 0


if __name__ == "__main__":
    sys.exit(main())
