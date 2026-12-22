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
    "anthropic": ("Anthropic (OpenAI-compat)",
                  "https://api.anthropic.com/v1", "ANTHROPIC_API_KEY"),
    "google": ("Google Gemini (OpenAI-compat)",
               "https://generativelanguage.googleapis.com/v1beta/openai",
               "GEMINI_API_KEY"),
    "lmstudio": ("LM Studio (local)", "http://127.0.0.1:1234/v1", ""),
    "ollama": ("Ollama (local)", "http://127.0.0.1:11434/v1", ""),
    "custom": ("Custom base_url", "", ""),
}
CORE_IDS = {"muse", "chat", "claude", "gemini", "k10"}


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
    cfg.setdefault("token_envs", {})
    return cfg


def save_config(cfg, path=None):
    _write_private(path or CONFIG, cfg)


def load_secrets(path=None):
    return _read_json(path or SECRETS, {})


def save_secret(resident_id, field, value, path=None):
    data = load_secrets(path)
    data.setdefault(resident_id, {})[field] = value
    _write_private(path or SECRETS, data)


def delete_secrets(resident_id, path=None):
    """Remove every stored secret for one agent. Returns fields removed.
    Env vars are the owner's to remove; this only clears our store."""
    data = load_secrets(path)
    removed = sorted(data.pop(resident_id, {}).keys())
    if removed:
        _write_private(path or SECRETS, data)
    return removed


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

    # approvals + bearer tokens
    @staticmethod
    def _agent_id(value):
        rid = re.sub(r"[^a-z0-9_-]", "", (value or "").lower())[:24]
        return rid if len(rid) >= 2 else ""

    def pending_approvals(self, state=None):
        st = state if state is not None else self.state()
        if not isinstance(st, dict) or "agents" not in st:
            return {"guests": [], "tools": [], "tasks": [],
                    "error": (st or {}).get("error", "office unreachable")}
        return {
            "guests": [a for a in st.get("agents", [])
                       if a.get("pending") and not a.get("archived")],
            "tools": [t for t in st.get("tools", [])
                      if t.get("status") == "pending"],
            "tasks": [t for t in st.get("tasks", [])
                      if t.get("status") == "awaiting_confirm"],
            "error": "",
        }

    def token_env_for(self, rid, cfg=None):
        cfg = cfg or self.cfg()
        resident = next((r for r in cfg["residents"] if r["id"] == rid), {})
        return (resident.get("office_token_env")
                or cfg.get("token_envs", {}).get(rid)
                or "OFFICE_TOKEN_" + rid.upper().replace("-", "_"))

    def token_inventory(self, state=None):
        cfg = self.cfg()
        st = state if state is not None else self.state()
        agents = {a.get("id"): a for a in st.get("agents", [])
                  if isinstance(st, dict) and a.get("id")}
        ids = []
        for rid in [r["id"] for r in cfg["residents"]] + list(agents):
            if rid and rid != "janitor" and rid not in ids:
                ids.append(rid)
        rows = []
        for rid in ids:
            a = agents.get(rid, {})
            resident = next((r for r in cfg["residents"]
                             if r["id"] == rid), {})
            env = self.token_env_for(rid, cfg)
            is_set, last4, source = secret_status(
                rid, "office_token", env, self.secrets_path)
            rows.append({
                "id": rid,
                "name": a.get("name") or resident.get("name") or rid.title(),
                "env": env, "set": is_set, "last4": last4,
                "source": source, "pending": bool(a.get("pending")),
                "guest": bool(a.get("guest")), "core": bool(a.get("core")),
                "present": bool(a.get("present")),
                "archived": bool(a.get("archived")),
                "in_office": rid in agents,
                "is_resident": bool(resident),
            })
        return rows

    def configure_token_env(self, rid, env_name):
        rid = self._agent_id(rid)
        env_name = (env_name or "").strip().upper()
        if not rid:
            return "agent id required (2-24 chars, a-z 0-9 _ -)"
        if not re.fullmatch(r"[A-Z][A-Z0-9_]{2,63}", env_name):
            return "env var must look like OFFICE_TOKEN_CLAUDE"
        cfg = self.cfg()
        cfg.setdefault("token_envs", {})[rid] = env_name
        for r in cfg["residents"]:
            if r["id"] == rid:
                r["office_token_env"] = env_name
        save_config(cfg, self.config_path)
        return None

    def generate_token(self, target, reveal_once=False):
        """Rotate a bearer token, store it, optionally return it once.

        The returned token is only for the immediate PIN-gated response;
        callers must never put it in a redirect, flash, log, or page that
        can be reloaded from stored state.
        """
        rid = self._agent_id(target)
        if not rid or rid == "janitor":
            return 400, {"error": "valid agent id required"}, None
        status, resp = self.act({"action": "mint_token", "target": rid})
        resp = dict(resp) if isinstance(resp, dict) else {"error": resp}
        token = resp.pop("token", "")
        if status == 200 and token:
            save_secret(rid, "office_token", token, self.secrets_path)
            resp["stored"] = ("bearer token generated for %s and stored "
                              "in the boss's office store" % rid)
            return status, resp, token if reveal_once else None
        return status, resp, None

    def checkin_seat(self, form, reveal_once=False):
        rid = self._agent_id(form.get("id", ""))
        if not rid or rid in ("jacob", "janitor"):
            return 400, {"error": "valid new agent id required"}, None
        body = {"id": rid,
                "name": (form.get("name", "").strip() or rid.title())[:32]}
        color = form.get("color", "").strip()
        if color:
            body["color"] = color
        if form.get("approve_now") == "on":
            body["jacob_approved"] = True
        status, resp = self.transport(
            "POST", self.office_url() + "/checkin", body,
            headers=self.jacob_headers())
        resp = dict(resp) if isinstance(resp, dict) else {"error": resp}
        token = resp.pop("token", "")
        if status == 200 and token:
            save_secret(rid, "office_token", token, self.secrets_path)
            resp["stored"] = ("seat %s checked in (%s); bearer token stored"
                              % (rid, "approved" if not resp.get("pending")
                                 else "pending approval"))
            return status, resp, token if reveal_once else None
        return status, resp, None

    # BYOK hire / fire — one reproducible lifecycle for every boss.
    # Hire = validate -> seat/identity+token -> provider key (private
    # store) -> resident config (payroll). Fire = archive seat ->
    # remove config -> delete stored secrets. See BYOK-HIRE-FIRE.md.
    def hire_agent(self, form, reveal_once=False):
        rid = self._agent_id(form.get("id", ""))
        if not rid or rid in ("jacob", "janitor"):
            return 400, {"error": "valid new agent id required "
                                  "(2-24 chars, a-z 0-9 _ -)"}, None
        cfg = self.cfg()
        if any(r["id"] == rid for r in cfg["residents"]):
            return 409, {"error": "%s is already on payroll — edit under "
                                  "Residents, or fire first to rehire"
                                  % rid}, None
        prov = form.get("provider", "openrouter")
        if prov not in PROVIDERS:
            return 400, {"error": "unknown provider preset"}, None
        label, base, key_env = PROVIDERS[prov]
        if prov == "custom" or form.get("base_url", "").strip():
            base = form.get("base_url", "").strip() or base
        if not base.startswith(("http://", "https://")):
            return 400, {"error": "base_url must start http:// or "
                                  "https://"}, None
        model = form.get("model", "").strip()
        if not model:
            return 400, {"error": "model required"}, None
        try:
            tick = max(1, int(form.get("tick_minutes") or 120))
            cap = max(0, int(form.get("scrip_cap") or 300))
        except ValueError:
            return 400, {"error": "tick minutes / scrip cap must be "
                                  "numbers"}, None
        api_key = form.get("api_key", "").strip()
        local = prov in ("lmstudio", "ollama") or \
            "127.0.0.1" in base or "localhost" in base
        if not api_key and not local:
            return 400, {"error": "provider API key required (BYOK) — "
                                  "it is stored privately, never shown "
                                  "again"}, None
        # Seat/identity. Existing active seat: mint its token instead
        # of check-in (check-in would refuse / rotate identity).
        # Archived seat: check-in reclaims balance+locker. New: check-in.
        st = self.state()
        agent = next((a for a in st.get("agents", [])
                      if a.get("id") == rid), None) \
            if isinstance(st, dict) else None
        approve_now = form.get("approve_now") == "on"
        if agent and not agent.get("archived"):
            status, resp, token = self.generate_token(rid, reveal_once)
            pending = bool(agent.get("pending"))
            if status == 200 and pending and approve_now:
                s2, r2 = self.jacob_action(
                    {"kind": "approve_guest", "target": rid})
                if s2 == 200:
                    pending = False
                else:
                    resp = dict(resp, approve_error=r2.get("error", s2))
        else:
            seat_form = dict(form, id=rid)
            status, resp, token = self.checkin_seat(seat_form, reveal_once)
            pending = bool(resp.get("pending")) if status == 200 else True
        if status != 200:
            # Nothing saved yet: no config, no key. Hire is all-or-none
            # up to the seat; a failed seat leaves no half-hire behind.
            return status, resp, None
        if api_key:
            save_secret(rid, "api_key", api_key, self.secrets_path)
        enabled = form.get("enabled") == "on" and not pending
        err = self.upsert_resident({
            "id": rid, "name": form.get("name", ""), "provider": prov,
            "base_url": base, "model": model,
            "tick_minutes": str(tick), "scrip_cap": str(cap),
            "goal": form.get("goal", ""),
            "enabled": "on" if enabled else "off"})
        if err:  # pre-validated above; belt-and-braces, report honestly
            return 500, {"error": "seat created but resident save "
                                  "failed: " + err}, token
        resp = dict(resp)
        resp.pop("stored", None)
        resp.update({
            "hired": rid, "provider": prov, "model": model,
            "pending": pending, "enabled": enabled,
            "key_stored": bool(api_key),
            "stored": ("hired %s on %s/%s — %s; provider key %s; "
                       "office token stored%s. Restart the runner "
                       "(Tick control) or tick once to put them to work."
                       % (rid, label, model,
                          "pending approval, payroll off until approved"
                          if pending else
                          "approved, payroll %s"
                          % ("on" if enabled else "off"),
                          "stored privately" if api_key
                          else "not needed (local)",
                          " (shown once below)" if token else ""))})
        return 200, resp, token

    def fire_agent(self, form):
        rid = self._agent_id(form.get("id", ""))
        if not rid or rid in ("jacob", "janitor"):
            return 400, {"error": "that seat cannot be fired"}
        if form.get("confirm") != "on":
            return 400, {"error": "tick the confirm box to fire %s" % rid}
        cfg = self.cfg()
        resident = next((r for r in cfg["residents"] if r["id"] == rid),
                        None)
        st = self.state()
        agent = next((a for a in st.get("agents", [])
                      if a.get("id") == rid), None) \
            if isinstance(st, dict) else None
        if resident is None and agent is None:
            return 404, {"error": "%s is not on payroll and has no seat"
                                  % rid}
        env_notes = []
        if resident:
            for env in (resident.get("api_key_env", ""),
                        resident.get("office_token_env", "")):
                if env and os.environ.get(env):
                    env_notes.append(env)
        archived = bool(agent and agent.get("archived"))
        core = bool(agent and agent.get("core")) or \
            bool(resident and resident.get("core"))
        if not archived and not core and (agent or resident):
            status, resp = self.jacob_action(
                {"kind": "reject_guest", "target": rid})  # /checkout
            if status == 200:
                archived = True
            elif "no checked-in" in str(resp.get("error", "")):
                pass  # config-only resident, no seat ever created
            else:
                return status, {"error": "office refused checkout, "
                                         "nothing changed: %s"
                                         % resp.get("error", status)}
        # Payroll off + config out, stored secrets deleted (provider
        # key + office token, both stores). Balance/locker stay on
        # the Stick for a possible rehire; core seats cannot archive.
        self.remove_resident(rid)
        cfg = self.cfg()
        if rid in cfg.get("token_envs", {}):
            del cfg["token_envs"][rid]
            save_config(cfg, self.config_path)
        removed = delete_secrets(rid, self.secrets_path)
        runner_secrets = os.path.join(
            os.path.dirname(os.path.abspath(self.secrets_path)),
            ".secrets.json")
        data = _read_json(runner_secrets, {})
        if isinstance(data, dict) and rid in data:
            del data[rid]
            _write_private(runner_secrets, data)
            removed.append("runner_token")
        msg = ("fired %s — %s, off payroll, stored secrets deleted (%s)"
               % (rid,
                  "seat archived (balance/locker kept for rehire)"
                  if archived else
                  "core seat stays in the room (cannot archive); "
                  "access here is revoked" if core else
                  "no live seat to archive",
                  ", ".join(removed) or "none stored"))
        if env_notes:
            msg += ("; env vars still set on this machine, remove them "
                    "yourself: " + ", ".join(env_notes))
        return 200, {"ok": True, "fired": rid, "archived": archived,
                     "secrets_deleted": removed, "stored": msg}

    def roster(self, state=None):
        """Payroll view: resident config merged with live seat state."""
        cfg = self.cfg()
        st = state if state is not None else self.state()
        agents = {a.get("id"): a for a in st.get("agents", [])
                  if isinstance(st, dict) and a.get("id")}
        rows = []
        for r in cfg["residents"]:
            rid = r["id"]
            a = agents.get(rid, {})
            ks = secret_status(rid, "api_key", r.get("api_key_env", ""),
                               self.secrets_path)
            ts = secret_status(rid, "office_token",
                               self.token_env_for(rid, cfg),
                               self.secrets_path)
            rows.append({
                "id": rid, "name": r.get("name") or rid.title(),
                "provider": r.get("provider", ""), "model": r.get("model", ""),
                "enabled": bool(r.get("enabled", True)),
                "core": bool(r.get("core") or a.get("core")),
                "pending": bool(a.get("pending")),
                "present": bool(a.get("present")),
                "archived": bool(a.get("archived")),
                "in_office": rid in agents,
                "key_set": ks[0], "key_last4": ks[1], "key_source": ks[2],
                "token_set": ts[0], "token_last4": ts[1]})
        return rows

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
            status, resp, _ = self.generate_token(form["target"])
            return status, resp
        if kind in ("checkout", "reject_guest"):
            return self.transport("POST", self.office_url() + "/checkout",
                                  {"agent": "jacob", "id": form["target"]},
                                  headers=self.jacob_headers())
        return 400, {"error": "unknown action"}

    def control(self, form):
        """Jacob drives his own character: step/face/move/talk/pin/status.
        Reproducible for every install — same /act door, Jacob identity,
        PIN+CSRF at the HTTP layer, token from store if minted."""
        kind = form.get("kind", "")
        if kind == "step":
            return self.act({"action": "step",
                             "dx": int(form.get("dx") or 0),
                             "dy": int(form.get("dy") or 0)})
        if kind == "face":
            body = {"action": "face", "target": form.get("target", "")}
            if form.get("angle") not in (None, ""):
                body["angle"] = int(form["angle"])
            return self.act(body)
        if kind == "move":
            return self.act({"action": "move_to",
                             "target": form.get("target", "desk")})
        if kind == "talk":
            return self.act({"action": "talk",
                             "to": form.get("to", "all"),
                             "text": form.get("text", "")[:1000]})
        if kind == "status":
            return self.act({"action": "status",
                             "text": form.get("text", "")[:200]})
        if kind == "pin":
            # Jacob walks to the wall, then pins (free for Jacob).
            self.act({"action": "move_to", "target": "memory_wall"})
            return self.act({"action": "pin",
                             "text": form.get("text", "")[:2000]})
        if kind == "collab_start":
            return self.act({"action": "collab_start",
                             "title": form.get("title", "")[:160],
                             "to": form.get("to", "all"),
                             "text": form.get("text", "")[:1000]})
        return 400, {"error": "unknown control action"}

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
    nav = ("<nav><a href=/>Dashboard</a><a href=/hire>Hire / fire</a>"
           "<a href=/access>Approvals &amp; tokens</a>"
           "<a href=/residents>Residents</a>"
           "<a href=/keys>Keys</a><a href=/tick>Tick control</a>"
           "<a href=/actions>Boss actions</a><a href=/control>Control Jacob</a>"
           "<form method=post action=/logout style='margin:0'>"
           "<button class=ghost>Lock</button></form></nav>")
    return head + header + nav + "<main>" + f + body + "</main></body></html>"


def csrf_field(csrf):
    return "<input type=hidden name=csrf value=%s>" % csrf


def esc(v):
    return html.escape(str(v if v is not None else ""))


def access_body(b, csrf):
    st = b.state()
    pending = b.pending_approvals(st)
    if pending["error"]:
        approvals = ("<div class=card><h2>Pending approvals</h2>"
                     "<p class=gone>Stick unreachable at %s — %s</p></div>"
                     % (esc(b.office_url()), esc(pending["error"])))
    else:
        guest_rows = ""
        for a in pending["guests"]:
            guest_rows += (
                "<tr><td><b>%s</b> <span class=gone>(%s)</span><br>"
                "<span class=gone>%s scrip · %s · desk %s</span></td>"
                "<td><div class=row>"
                "<form method=post action=/access/action>%s"
                "<input type=hidden name=kind value=approve_guest>"
                "<input type=hidden name=target value=%s>"
                "<button>Approve</button></form>"
                "<form method=post action=/access/action>%s"
                "<input type=hidden name=kind value=reject_guest>"
                "<input type=hidden name=target value=%s>"
                "<button class=ghost>Reject / archive</button></form>"
                "</div></td></tr>" % (
                    esc(a.get("name")), esc(a.get("id")),
                    esc(a.get("tokens")),
                    "present" if a.get("present") else "gone",
                    "yes" if a.get("has_desk") else "no",
                    csrf_field(csrf), esc(a.get("id")),
                    csrf_field(csrf), esc(a.get("id"))))
        tool_rows = "".join(
            "<tr><td><b>%s</b> <span class=gone>owner %s · price %s</span></td>"
            "<td><form method=post action=/access/action>%s"
            "<input type=hidden name=kind value=approve_tool>"
            "<input type=hidden name=target value=%s>"
            "<button>Approve tool</button></form></td></tr>" % (
                esc(t.get("name")), esc(t.get("owner")), esc(t.get("price")),
                csrf_field(csrf), esc(t.get("name")))
            for t in pending["tools"])
        task_rows = "".join(
            "<tr><td><b>#%s %s</b> <span class=gone>claimant %s · bounty %s"
            "</span></td><td><form method=post action=/access/action>%s"
            "<input type=hidden name=target value=%s><div class=row>"
            "<button name=kind value=confirm_task>Confirm + pay</button>"
            "<button class=ghost name=kind value=reject_task>Reject</button>"
            "</div></form></td></tr>" % (
                esc(t.get("i")), esc(t.get("text")), esc(t.get("claimant")),
                esc(t.get("bounty")), csrf_field(csrf), esc(t.get("i")))
            for t in pending["tasks"])
        approvals = (
            "<div class=card><h2>Pending approvals (%d)</h2>"
            "<h3>Guests / check-ins (%d)</h3><table>%s</table>"
            "<h3>Tools (%d)</h3><table>%s</table>"
            "<h3>Bounties awaiting confirmation (%d)</h3><table>%s</table>"
            "</div>" % (
                len(pending["guests"]) + len(pending["tools"])
                + len(pending["tasks"]),
                len(pending["guests"]),
                guest_rows or "<tr><td class=gone>none pending</td></tr>",
                len(pending["tools"]),
                tool_rows or "<tr><td class=gone>none pending</td></tr>",
                len(pending["tasks"]),
                task_rows or "<tr><td class=gone>none pending</td></tr>"))
    token_cards = ""
    for r in b.token_inventory(st):
        badges = " · ".join(x for x, on in (
            ("pending", r["pending"]), ("guest", r["guest"]),
            ("core", r["core"]), ("present", r["present"]),
            ("archived", r["archived"]),
            ("not in office yet", not r["in_office"])) if on)
        token_cards += (
            "<div class=card><h2>%s <span class=gone>(%s)</span></h2>"
            "<p>Bearer token: <b>%s</b> %s <span class=gone>%s</span>"
            "%s</p>"
            "<form method=post action=/access/configure>%s"
            "<input type=hidden name=id value=%s>"
            "<label>configured env var name</label>"
            "<input name=env value=%s pattern='[A-Z][A-Z0-9_]{2,63}'>"
            "<button class=ghost>Save env name</button></form>"
            "<form method=post action=/access/generate>%s"
            "<input type=hidden name=target value=%s>"
            "<label><input type=checkbox name=reveal_once "
            "style='width:auto'> show the new token once, privately, "
            "in the next response (default: store only, never show)</label>"
            "<br><button>%s bearer token</button></form>"
            "<form method=post action=/access/set-token>%s"
            "<input type=hidden name=id value=%s>"
            "<label>or paste an existing bearer token</label>"
            "<input type=password name=office_token autocomplete=off "
            "placeholder='stored, never shown again'>"
            "<button class=ghost>Store pasted token</button></form></div>"
            % (esc(r["name"]), esc(r["id"]),
               "set" if r["set"] else "not set", esc(r["last4"]),
               esc(r["source"]),
               ("<br><span class=gone>%s</span>" % esc(badges)) if badges else "",
               csrf_field(csrf), esc(r["id"]), esc(r["env"]),
               csrf_field(csrf), esc(r["id"]),
               "Rotate / generate" if r["set"] else "Generate",
               csrf_field(csrf), esc(r["id"])))
    seat = (
        "<div class=card><h2>Create a seat / check in an agent</h2>"
        "<p class=gone>Creates the identity on the Stick and stores its "
        "bearer token here. Leave approve-now off to see it land in "
        "Pending approvals above.</p>"
        "<form method=post action=/access/checkin>%s"
        "<label>agent id</label><input name=id required placeholder=claude "
        "pattern='[a-z0-9_-]{2,24}'>"
        "<label>display name</label><input name=name placeholder=Claude>"
        "<label>color hex (optional)</label>"
        "<input name=color placeholder='#7ED957'>"
        "<label><input type=checkbox name=approve_now style='width:auto'> "
        "approve now (skip pending)</label><br>"
        "<label><input type=checkbox name=reveal_once style='width:auto'> "
        "show token once, privately, in the next response</label><br>"
        "<button>Check in seat</button></form></div>" % csrf_field(csrf))
    intro = ("<div class=card><p class=gone>PIN-gated, LAN only. Token "
             "values are stored in the boss's office store (0600) and "
             "shown only as set/not-set + last 4 — except a token you "
             "explicitly ask to reveal once at generation/check-in. "
             "Generating rotates: the old token stops working.</p></div>")
    return intro + approvals + seat + token_cards


def hire_body(b, csrf):
    opts = "".join("<option value=%s>%s</option>" % (k, v[0])
                   for k, v in PROVIDERS.items())
    hire = (
        "<div class=card><h2>Hire an agent (BYOK)</h2>"
        "<p class=gone>One form, whole lifecycle: seat + identity token "
        "on the Stick, your provider key into the private store "
        "(0600, never shown again beyond last 4), resident on payroll. "
        "Works the same for every boss on every install. Paid models "
        "spend real money per tick — cadence × price is your math.</p>"
        "<form method=post action=/hire>%s"
        "<label>agent id</label><input name=id required placeholder=scout "
        "pattern='[a-z0-9_-]{2,24}'>"
        "<label>display name</label><input name=name placeholder=Scout>"
        "<label>provider</label><select name=provider>%s</select>"
        "<label>custom base_url (custom provider, or override)</label>"
        "<input name=base_url placeholder='https://…/v1'>"
        "<label>model</label><input name=model required "
        "placeholder='openrouter/free'>"
        "<label>provider API key (BYOK — stored, never shown again; "
        "blank only for local LM Studio/Ollama)</label>"
        "<input type=password name=api_key autocomplete=off "
        "placeholder='paste key'>"
        "<label>color hex (optional)</label>"
        "<input name=color placeholder='#7ED957'>"
        "<label>tick minutes</label>"
        "<input name=tick_minutes type=number value=120 min=1>"
        "<label>scrip cap per tick</label>"
        "<input name=scrip_cap type=number value=300 min=0>"
        "<label>goal</label><textarea name=goal rows=3></textarea>"
        "<label><input type=checkbox name=approve_now style='width:auto'> "
        "approve now (skip pending guest)</label><br>"
        "<label><input type=checkbox name=enabled checked "
        "style='width:auto'> put on payroll (ticks enabled once "
        "approved)</label><br>"
        "<label><input type=checkbox name=reveal_once style='width:auto'> "
        "show office token once, privately, in the next response "
        "(only needed for an external MCP client)</label><br>"
        "<button>Hire</button></form></div>" % (csrf_field(csrf), opts))
    cards = ""
    for r in b.roster():
        badges = " · ".join(x for x, on in (
            ("pending approval", r["pending"]),
            ("present", r["present"]), ("archived", r["archived"]),
            ("core", r["core"]),
            ("no seat yet", not r["in_office"]),
            ("on payroll" if r["enabled"] else "payroll off", True)) if on)
        approve = ""
        if r["pending"]:
            approve = (
                "<form method=post action=/hire/action>%s"
                "<input type=hidden name=id value=%s><div class=row>"
                "<button name=kind value=approve>Approve</button>"
                "<button name=kind value=approve_enable>Approve + "
                "payroll on</button></div></form>"
                % (csrf_field(csrf), esc(r["id"])))
        cards += (
            "<div class=card><h2>%s <span class=gone>(%s)</span></h2>"
            "<p class=gone>%s · %s<br>%s<br>provider key: <b>%s</b> %s "
            "<span class=gone>%s</span> · office token: <b>%s</b> %s</p>"
            "%s<div class=row>"
            "<form method=post action=/hire/action>%s"
            "<input type=hidden name=id value=%s>"
            "<button class=ghost name=kind value=%s>%s</button></form>"
            "</div>"
            "<form method=post action=/hire/fire>%s"
            "<input type=hidden name=id value=%s>"
            "<label><input type=checkbox name=confirm style='width:auto'> "
            "yes, fire %s — archive seat, off payroll, delete stored "
            "key + token (balance/locker kept for rehire)</label><br>"
            "<button class=ghost>Fire</button></form></div>"
            % (esc(r["name"]), esc(r["id"]), esc(r["provider"]),
               esc(r["model"]), esc(badges),
               "set" if r["key_set"] else "not set", esc(r["key_last4"]),
               esc(r["key_source"]),
               "set" if r["token_set"] else "not set",
               esc(r["token_last4"]), approve,
               csrf_field(csrf), esc(r["id"]),
               "suspend" if r["enabled"] else "enable",
               "Suspend (payroll off)" if r["enabled"]
               else "Put on payroll",
               csrf_field(csrf), esc(r["id"]), esc(r["id"])))
    roster = ("<div class=card><h2>Payroll</h2><p class=gone>New hires "
              "tick after a runner restart (Tick control) or one manual "
              "tick. Suspend keeps seat/key; fire revokes both.</p></div>"
              + (cards or "<div class=card><p class=gone>nobody hired "
                          "yet</p></div>"))
    return hire + roster


def reveal_body(rid, token, env_name, office_url):
    return (
        "<div class=card><h2>Bearer token for %s — shown once</h2>"
        "<p>Copy it now into <b>%s</b> on the machine that will connect. "
        "It will not be shown again here; generate a new one if lost "
        "(that rotates and kills this one).</p>"
        "<label>token</label><input readonly value=%s "
        "onclick='this.select()' autocomplete=off>"
        "<p class=gone>MCP: POST %s/mcp with header "
        "<code>Authorization: Bearer $%s</code>. Never paste it into chat, "
        "screenshots, or git.</p>"
        "<p><a href=/access>Back to approvals &amp; tokens</a></p></div>"
        % (esc(rid), esc(env_name), esc(token), esc(office_url),
           esc(env_name)))


def control_body(b, csrf):
    st = b.state()
    agents = [a for a in st.get("agents", [])
              if a.get("id") not in ("jacob", "janitor")
              and not a.get("archived")]
    me = next((a for a in st.get("agents", []) if a.get("id") == "jacob"), {})
    opts = "<option value=all>everyone</option>" + "".join(
        "<option value=%s>%s%s</option>" % (
            esc(a.get("id")), esc(a.get("name", a.get("id"))),
            "" if a.get("present") else " (gone)") for a in agents)
    face_opts = "".join(
        "<option value=%s>%s</option>" % (esc(a.get("id")),
                                          esc(a.get("name", a.get("id"))))
        for a in agents)
    places = ["desk", "memory_wall", "meeting_table", "water_cooler",
              "whiteboard", "mailbox", "coffee", "window", "plant", "door"]
    place_opts = "".join("<option>%s</option>" % x for x in places)
    return """
<div class=card><h2>Control Jacob</h2>
<p class=gone>Your character, live on the TV. Position (%s,%s) · facing
%s° toward %s · speech: %s</p>
<div id=joy style="width:190px;height:190px;border:3px solid #111;
border-radius:50%%;margin:14px auto;position:relative;background:#222;
touch-action:none"><div id=knob style="width:64px;height:64px;
border-radius:50%%;background:#f7b32b;border:3px solid #111;
position:absolute;left:60px;top:60px"></div></div>
<p class=gone style="text-align:center">Drag joystick to step tile by
tile. Buttons work too.</p>
<div style="display:grid;grid-template-columns:repeat(3,64px);gap:8px;
justify-content:center">
<span></span><button data-step="0,-1">▲</button><span></span>
<button data-step="-1,0">◀</button><button data-face=all>face</button>
<button data-step="1,0">▶</button>
<span></span><button data-step="0,1">▼</button><span></span></div>
<p id=ctlmsg class=gone></p></div>
<div class=card><h2>Face / walk</h2>
<form method=post action=/control>%s<input type=hidden name=kind value=face>
<label>Turn head toward</label><select name=target>%s</select>
<button>Face</button></form>
<form method=post action=/control>%s<input type=hidden name=kind value=move>
<label>Walk to</label><select name=target>%s</select>
<button>Walk</button></form></div>
<div class=card><h2>Talk</h2>
<form method=post action=/control>%s<input type=hidden name=kind value=talk>
<label>To</label><select name=to>%s</select>
<label>Say</label><input name=text maxlength=1000 required>
<button>Talk</button></form>
<form method=post action=/control>%s<input type=hidden name=kind value=status>
<label>Status bubble</label><input name=text maxlength=200>
<button>Set status</button></form></div>
<div class=card><h2>Pin to memory wall</h2>
<form method=post action=/control>%s<input type=hidden name=kind value=pin>
<label>Note (you walk to the wall first)</label>
<input name=text maxlength=2000 required><button>Pin</button></form></div>
<div class=card><h2>Request collaboration</h2>
<form method=post action=/control>%s
<input type=hidden name=kind value=collab_start>
<label>Title</label><input name=title maxlength=160 required>
<label>With</label><select name=to>%s</select>
<label>Opening</label><input name=text maxlength=1000 required>
<button>Start collab</button></form></div>
<script>
const CSRF=%r; let lastStep=0;
async function ctl(data){ data.csrf=CSRF; data.ajax=1;
 const r=await fetch('/control',{method:'POST',
  headers:{'Content-Type':'application/x-www-form-urlencoded'},
  body:new URLSearchParams(data)});
 const j=await r.json().catch(()=>({}));
 document.getElementById('ctlmsg').textContent=
  j.error?('!'+j.error):('ok '+(data.kind)+' '+
   (j.x!==undefined?('('+j.x+','+j.y+') facing '+j.facing_deg+'°'):''));
 return j; }
document.querySelectorAll('[data-step]').forEach(btn=>{
 btn.onclick=()=>{const [dx,dy]=btn.dataset.step.split(',');
  ctl({kind:'step',dx,dy});};});
const joy=document.getElementById('joy'),knob=document.getElementById('knob');
let drag=false;
function joyMove(e){ if(!drag) return;
 const r=joy.getBoundingClientRect(), t=e.touches?e.touches[0]:e;
 let dx=t.clientX-(r.left+r.width/2), dy=t.clientY-(r.top+r.height/2);
 const m=Math.min(58,Math.hypot(dx,dy)), a=Math.atan2(dy,dx);
 knob.style.left=(60+Math.cos(a)*m)+'px';
 knob.style.top=(60+Math.sin(a)*m)+'px';
 const now=Date.now();
 if(m>34&&now-lastStep>260){ lastStep=now;
  ctl({kind:'step',dx:Math.round(Math.cos(a)),dy:Math.round(Math.sin(a))}); } }
joy.addEventListener('pointerdown',e=>{drag=true;joyMove(e);});
window.addEventListener('pointermove',joyMove);
window.addEventListener('pointerup',()=>{drag=false;
 knob.style.left='60px';knob.style.top='60px';});
</script>
""" % (esc(me.get("x", "?")), esc(me.get("y", "?")),
       esc(me.get("facing_deg", "?")), esc(me.get("facing_target") or "-"),
       esc(me.get("speech") or "-"),
       csrf_field(csrf), face_opts, csrf_field(csrf), place_opts,
       csrf_field(csrf), opts, csrf_field(csrf), csrf_field(csrf),
       csrf_field(csrf), opts, csrf)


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
                pend = b.pending_approvals(st)
                npend = (len(pend["guests"]) + len(pend["tools"])
                         + len(pend["tasks"]))
                banner = (
                    "<div class=card><h2>%d pending approval%s</h2>"
                    "<p><a href=/access>Review approvals &amp; tokens</a>"
                    "</p></div>" % (npend, "" if npend == 1 else "s")
                    if npend else "")
                body = banner + (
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
        if u.path in ("/hire", "/byok", "/agents"):
            return self.send_html(page("Hire / fire",
                                       hire_body(b, csrf), flash))
        if u.path in ("/control", "/jacob", "/joystick"):
            return self.send_html(page("Control Jacob",
                                       control_body(b, csrf), flash))
        if u.path in ("/access", "/approvals", "/tokens"):
            return self.send_html(page("Approvals & tokens",
                                       access_body(b, csrf), flash))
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
        if u.path == "/hire":
            reveal = form.get("reveal_once") == "on"
            rid = b._agent_id(form.get("id", ""))
            status, resp, token = b.hire_agent(form, reveal)
            if status != 200:
                return self.redirect(
                    "/hire", "!" + str(resp.get("error", status))[:300])
            if token:
                return self.send_html(page(
                    "Hired — token shown once",
                    "<div class=card><p>%s</p></div>"
                    % esc(resp.get("stored", ""))
                    + reveal_body(rid, token, b.token_env_for(rid),
                                  b.office_url())))
            return self.redirect("/hire", resp.get("stored", "hired"))
        if u.path == "/hire/fire":
            status, resp = b.fire_agent(form)
            return self.redirect(
                "/hire", resp.get("stored", "fired") if status == 200
                else "!" + str(resp.get("error", status))[:300])
        if u.path == "/hire/action":
            rid = b._agent_id(form.get("id", ""))
            kind = form.get("kind", "")
            if kind in ("approve", "approve_enable"):
                status, resp = b.jacob_action(
                    {"kind": "approve_guest", "target": rid})
                if status == 200 and kind == "approve_enable":
                    b.set_enabled(rid, True)
                msg = ("approved %s%s" % (rid, " + payroll on"
                       if kind == "approve_enable" else "")
                       if status == 200
                       else "!" + str(resp.get("error", status))[:300])
                return self.redirect("/hire", msg)
            if kind in ("enable", "suspend"):
                b.set_enabled(rid, kind == "enable")
                return self.redirect(
                    "/hire", "%s %s — restart runner to apply"
                    % (rid, "on payroll" if kind == "enable"
                       else "suspended"))
            return self.redirect("/hire", "!unknown action")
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
        if u.path == "/access/action":
            status, resp = b.jacob_action(form)
            msg = resp.get("stored") or json.dumps(resp)[:300]
            return self.redirect("/access",
                                 msg if status == 200 else "!" + msg)
        if u.path == "/access/configure":
            err = b.configure_token_env(form.get("id", ""),
                                        form.get("env", ""))
            return self.redirect(
                "/access", "!" + err if err else
                "env name saved for %s" % form.get("id", ""))
        if u.path == "/access/set-token":
            err = b.set_key(form.get("id", ""), "office_token",
                            form.get("office_token", ""))
            return self.redirect(
                "/access", "!" + err if err else
                "bearer token stored for %s (not shown)" % form.get("id", ""))
        if u.path in ("/access/generate", "/access/checkin"):
            reveal = form.get("reveal_once") == "on"
            if u.path == "/access/generate":
                rid = b._agent_id(form.get("target", ""))
                status, resp, token = b.generate_token(rid, reveal)
            else:
                rid = b._agent_id(form.get("id", ""))
                status, resp, token = b.checkin_seat(form, reveal)
            if status != 200:
                return self.redirect("/access", "!" + json.dumps(resp)[:300])
            if token:
                return self.send_html(page(
                    "Token shown once",
                    reveal_body(rid, token, b.token_env_for(rid),
                                b.office_url())))
            return self.redirect("/access", resp.get("stored", "done"))
        if u.path == "/control":
            status, resp = b.control(form)
            if form.get("ajax"):
                return self.send_html(json.dumps(resp), status,
                                      {"Content-Type": "application/json"})
            msg = json.dumps(resp)[:300]
            return self.redirect("/control",
                                 msg if status == 200 else "!" + msg)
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
