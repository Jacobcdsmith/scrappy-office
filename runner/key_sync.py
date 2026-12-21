#!/usr/bin/env python3
"""Local key auto-discovery and sync for Scrappy Office.

Jacob's rule: keys live locally, never in the repository. This module
finds provider keys Jacob already has on the machine (environment,
Windows user environment, bounded .env files, OpenCode/Codex auth
stores, and the Boss's Office store), syncs them into the gitignored
``.companion-secrets.json`` store the runner already reads, and makes
sure a matching resident exists in the gitignored ``residents.json``.

Safety shape:
- Discovery is an allowlist. It never scans the whole disk, never
  reads browser cookies/passwords, and ignores OAuth access tokens.
- Reports contain provider/source/resident names and counts only.
  Secret values and fragments are never printed or logged.
- Existing resident choices are preserved. Paid/quota providers are
  auto-created disabled; only the $0 OpenRouter free router resident
  is auto-created enabled.
- Writes are atomic and private (0600 where the OS supports it).
  A short-lived lock plus a fresh-read merge protects a key being
  stored concurrently (for example by the Boss's Office UI).

Usage:
  python key_sync.py sync [--dry-run] [--probe-local]
  python key_sync.py watch [--interval 30] [--probe-local]
  python key_sync.py verify-gitignore
"""
import argparse
import json
import os
import re
import socket
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CONFIG = os.path.join(HERE, "residents.json")
SECRETS = os.path.join(HERE, ".companion-secrets.json")
RUNNER_SECRETS = os.path.join(HERE, ".secrets.json")
LOCK = os.path.join(HERE, ".key-sync.lock")
GITIGNORE = os.path.join(ROOT, ".gitignore")
DEFAULT_OFFICE = "http://192.168.6.181:8770"

# provider -> discovery + resident defaults. ``auth_ids`` are provider
# ids used by OpenCode's auth.json. ``enabled`` is only for a resident
# this sync creates; existing residents keep Jacob's setting.
PROVIDERS = {
    "openrouter": {
        "label": "OpenRouter",
        "base_url": "https://openrouter.ai/api/v1",
        "env": ("OPENROUTER_API_KEY",),
        "auth_ids": ("openrouter",),
        "model": "openrouter/free",
        "resident_id": "gemini",
        "name": "Gemini",
        "core": True,
        "enabled": True,
        "tick_minutes": 120,
        "goal": "Build a tool worth buying: buy a slot, define it, "
                "get Jacob approval, first sale. "
                "(800 bounty on the whiteboard)",
    },
    "opencode-go": {
        "label": "OpenCode Go",
        "base_url": "https://opencode.ai/zen/go/v1",
        "env": ("OPENCODE_GO_API_KEY", "OPENCODE_API_KEY"),
        "auth_ids": ("opencode-go",),
        "model": "glm-5.1",
        "resident_id": "opencode",
        "name": "OpenCode",
        "core": False,
        "enabled": False,  # subscription quota: Jacob enables it
        "tick_minutes": 120,
        "goal": "Tend the room and report anything odd to Jacob by mail.",
    },
    "openai": {
        "label": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "env": ("OPENAI_API_KEY",),
        "auth_ids": ("openai",),
        "model": "gpt-4o-mini",
        "resident_id": "openai",
        "name": "OpenAI",
        "core": False,
        "enabled": False,
        "tick_minutes": 120,
        "goal": "Tend the room and report anything odd to Jacob by mail.",
    },
    "groq": {
        "label": "Groq",
        "base_url": "https://api.groq.com/openai/v1",
        "env": ("GROQ_API_KEY",),
        "auth_ids": ("groq",),
        "model": "llama-3.3-70b-versatile",
        "resident_id": "groq",
        "name": "Groq",
        "core": False,
        "enabled": False,
        "tick_minutes": 120,
        "goal": "Tend the room and report anything odd to Jacob by mail.",
    },
    "together": {
        "label": "Together",
        "base_url": "https://api.together.xyz/v1",
        "env": ("TOGETHER_API_KEY",),
        "auth_ids": ("together", "togetherai"),
        "model": "meta-llama/Llama-3.3-70B-Instruct-Turbo",
        "resident_id": "together",
        "name": "Together",
        "core": False,
        "enabled": False,
        "tick_minutes": 120,
        "goal": "Tend the room and report anything odd to Jacob by mail.",
    },
    "google": {
        "label": "Google Gemini",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "env": ("GEMINI_API_KEY", "GOOGLE_API_KEY",
                "GOOGLE_GENERATIVE_AI_API_KEY"),
        "auth_ids": ("google",),
        "model": "gemini-2.5-flash",
        "resident_id": "google",
        "name": "Google",
        "core": False,
        "enabled": False,
        "tick_minutes": 120,
        "goal": "Tend the room and report anything odd to Jacob by mail.",
    },
    "deepseek": {
        "label": "DeepSeek",
        "base_url": "https://api.deepseek.com",
        "env": ("DEEPSEEK_API_KEY",),
        "auth_ids": ("deepseek",),
        "model": "deepseek-chat",
        "resident_id": "deepseek",
        "name": "DeepSeek",
        "core": False,
        "enabled": False,
        "tick_minutes": 120,
        "goal": "Tend the room and report anything odd to Jacob by mail.",
    },
    "xai": {
        "label": "xAI",
        "base_url": "https://api.x.ai/v1",
        "env": ("XAI_API_KEY",),
        "auth_ids": ("xai",),
        "model": "grok-3-mini",
        "resident_id": "xai",
        "name": "xAI",
        "core": False,
        "enabled": False,
        "tick_minutes": 120,
        "goal": "Tend the room and report anything odd to Jacob by mail.",
    },
}

LOCAL_PROVIDERS = {
    "lmstudio": {
        "label": "LM Studio (local)",
        "base_url": "http://127.0.0.1:1234/v1",
        "port": 1234,
        "model": "local-model",
        "resident_id": "scout",
        "name": "Scout",
    },
    "ollama": {
        "label": "Ollama (local)",
        "base_url": "http://127.0.0.1:11434/v1",
        "port": 11434,
        "model": "llama3.1",
        "resident_id": "ollama",
        "name": "Ollama",
    },
}

ENV_TO_PROVIDER = {}
for _pid, _spec in PROVIDERS.items():
    for _name in _spec["env"]:
        ENV_TO_PROVIDER[_name] = _pid
AUTH_ID_TO_PROVIDER = {}
for _pid, _spec in PROVIDERS.items():
    for _auth_id in _spec["auth_ids"]:
        AUTH_ID_TO_PROVIDER[_auth_id] = _pid

REQUIRED_GITIGNORE = (
    "runner/residents.json",
    "runner/.secrets.json",
    "runner/.companion-secrets.json",
    "runner/.companion-auth.json",
    "runner/.env",
    "runner/.env.*",
    "runner/*.local.json",
    "runner/.key-sync.lock",
    "runner/residents.json.bak",
)


def _read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _write_private(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, sort_keys=True)
        f.write("\n")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _clean(value):
    if not isinstance(value, str):
        return ""
    value = value.strip().strip('"').strip("'").strip()
    # Placeholders in examples/docs are not keys.
    if not value or value.startswith("<") or value in {
            "changeme", "your-key-here", "sk-..."}:
        return ""
    return value


def parse_dotenv(path):
    """Allowlisted KEY=value pairs from one explicit .env file."""
    found = {}
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
    except OSError:
        return found
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$", line)
        if not m:
            continue
        name, value = m.groups()
        if name in ENV_TO_PROVIDER or name.startswith("OFFICE_TOKEN_"):
            value = _clean(value.split(" #", 1)[0])
            if value:
                found[name] = value
    return found


def windows_user_env():
    """HKCU\\Environment values (names allowlisted by caller)."""
    if os.name != "nt":
        return {}
    try:
        import winreg
        out = {}
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            i = 0
            while True:
                try:
                    name, value, _kind = winreg.EnumValue(key, i)
                except OSError:
                    break
                i += 1
                if isinstance(value, str):
                    out[name] = os.path.expandvars(value)
        return out
    except Exception:
        return {}


def _dotenv_paths(home, here):
    return [
        os.path.join(here, ".env.local"),
        os.path.join(here, ".env"),
        os.path.join(home, ".gemini", ".env"),
        os.path.join(home, ".config", "opencode", ".env"),
    ]


def _opencode_auth_paths(home, environ):
    paths = []
    xdg = environ.get("XDG_DATA_HOME", "")
    if xdg:
        paths.append(os.path.join(xdg, "opencode", "auth.json"))
    paths.extend([
        os.path.join(home, ".local", "share", "opencode", "auth.json"),
        os.path.join(home, ".opencode", "auth.json"),
    ])
    seen, out = set(), []
    for path in paths:
        if path not in seen:
            seen.add(path)
            out.append(path)
    return out


def discover(home=None, here=None, environ=None, registry_env=None):
    """Return ({provider: (value, source)}, {env_name: (value, source)}).

    Source precedence: process env, Windows user env, bounded .env
    files, then auth stores. Companion-store values are handled by
    sync() itself so a manually stored key is never clobbered by a
    lower-precedence rediscovery of the same resident.
    """
    home = home or os.path.expanduser("~")
    here = here or HERE
    environ = os.environ if environ is None else environ
    providers, office_env = {}, {}

    def offer_env(mapping, source):
        for name, raw in mapping.items():
            value = _clean(raw)
            if not value:
                continue
            pid = ENV_TO_PROVIDER.get(name)
            if pid and pid not in providers:
                providers[pid] = (value, source + ":" + name)
            elif name.startswith("OFFICE_TOKEN_") and name not in office_env:
                office_env[name] = (value, source + ":" + name)

    offer_env(environ, "env")
    offer_env(windows_user_env() if registry_env is None else registry_env,
              "windows-user-env")
    for path in _dotenv_paths(home, here):
        offer_env(parse_dotenv(path), "dotenv:" + os.path.basename(
            os.path.dirname(path)) + "/" + os.path.basename(path))

    # OpenCode auth store: API-key entries only, OAuth ignored.
    for path in _opencode_auth_paths(home, environ):
        data = _read_json(path, {})
        if not isinstance(data, dict):
            continue
        for auth_id, rec in data.items():
            pid = AUTH_ID_TO_PROVIDER.get(auth_id)
            if not pid or pid in providers or not isinstance(rec, dict):
                continue
            if rec.get("type") not in (None, "api"):
                continue
            value = _clean(rec.get("key", ""))
            if value:
                providers[pid] = (value, "opencode-auth:" + auth_id)

    # Codex auth store: only its documented API-key field.
    codex = _read_json(os.path.join(home, ".codex", "auth.json"), {})
    if isinstance(codex, dict) and "openai" not in providers:
        value = _clean(codex.get("OPENAI_API_KEY", ""))
        if value:
            providers["openai"] = (value, "codex-auth")

    return providers, office_env


def _provider_for_resident(resident):
    pid = resident.get("provider", "")
    if pid in PROVIDERS or pid in LOCAL_PROVIDERS:
        return pid
    pid = ENV_TO_PROVIDER.get(resident.get("api_key_env", ""))
    if pid:
        return pid
    base = (resident.get("base_url") or "").rstrip("/")
    for pid, spec in list(PROVIDERS.items()) + list(LOCAL_PROVIDERS.items()):
        if base == spec["base_url"].rstrip("/"):
            return pid
    return ""


def _new_resident(pid, spec):
    return {
        "id": spec["resident_id"],
        "name": spec["name"],
        "provider": pid,
        "base_url": spec["base_url"],
        "model": spec["model"],
        "api_key_env": spec["env"][0] if spec.get("env") else "",
        "office_token_env": "OFFICE_TOKEN_" + spec["resident_id"].upper()
                            .replace("-", "_"),
        "tick_minutes": spec.get("tick_minutes", 120),
        "scrip_cap_per_tick": 300,
        "max_tool_calls": 4,
        "max_real_tokens_per_tick": 20000,
        "max_tokens_per_call": 1024,
        "goal": spec.get("goal",
                         "Tend the room and report anything odd to Jacob "
                         "by mail."),
        "core": bool(spec.get("core", False)),
        "enabled": bool(spec.get("enabled", False)),
    }


class _Lock:
    def __init__(self, path, timeout=10):
        self.path, self.timeout, self.fd = path, timeout, None

    def __enter__(self):
        deadline = time.time() + self.timeout
        while True:
            try:
                self.fd = os.open(self.path,
                                  os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(self.fd, str(os.getpid()).encode())
                return self
            except FileExistsError:
                try:
                    if time.time() - os.path.getmtime(self.path) > 60:
                        os.remove(self.path)  # stale lock from a dead sync
                        continue
                except OSError:
                    pass
                if time.time() >= deadline:
                    raise TimeoutError("key sync lock held: " + self.path)
                time.sleep(0.1)

    def __exit__(self, *exc):
        if self.fd is not None:
            os.close(self.fd)
        try:
            os.remove(self.path)
        except OSError:
            pass


def _probe_local(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.25):
            return True
    except OSError:
        return False


def sync(config_path=None, secrets_path=None, runner_secrets_path=None,
         home=None, here=None, environ=None, registry_env=None,
         dry_run=False, probe_local=False, local_probe=None):
    """Discover + sync once. Returns a secret-free report dict."""
    config_path = config_path or CONFIG
    secrets_path = secrets_path or SECRETS
    runner_secrets_path = runner_secrets_path or RUNNER_SECRETS
    here = here or os.path.dirname(os.path.abspath(config_path))
    discovered, office_env = discover(home=home, here=here,
                                      environ=environ,
                                      registry_env=registry_env)
    report = {
        "discovered": [{"provider": pid, "source": discovered[pid][1]}
                       for pid in sorted(discovered)],
        "residents_created": [],
        "residents_updated": [],
        "secrets_synced": [],
        "office_tokens_synced": [],
        "conflicts_preserved": [],
        "dry_run": bool(dry_run),
    }

    def work():
        cfg = _read_json(config_path, None)
        if not isinstance(cfg, dict):
            cfg = {"office_url": DEFAULT_OFFICE, "residents": []}
        cfg.setdefault("office_url", DEFAULT_OFFICE)
        cfg.setdefault("residents", [])
        secrets = _read_json(secrets_path, {})
        if not isinstance(secrets, dict):
            secrets = {}
        before_cfg = json.dumps(cfg, sort_keys=True)
        before_secrets = json.dumps(secrets, sort_keys=True)

        # Keys already in the Boss's Office store count as discovered
        # for their resident's provider, at lowest precedence.
        effective = dict(discovered)
        for resident in cfg["residents"]:
            pid = _provider_for_resident(resident)
            value = _clean(secrets.get(resident.get("id", ""), {})
                           .get("api_key", ""))
            if pid in PROVIDERS and value and pid not in effective:
                effective[pid] = (value, "companion-store")
        report["discovered"] = [
            {"provider": pid, "source": effective[pid][1]}
            for pid in sorted(effective)]

        def ensure_residents(pid, spec):
            """All residents for a provider (muse + gemini can share
            OpenRouter), default resident first; create one if none."""
            matching = [r for r in cfg["residents"]
                        if _provider_for_resident(r) == pid]
            matching.sort(key=lambda r: r.get("id") != spec["resident_id"])
            for resident in matching:
                changed = False
                for field, want in (
                        ("provider", pid),
                        ("base_url", spec["base_url"]),
                        ("model", spec["model"]),
                        ("api_key_env",
                         spec["env"][0] if spec.get("env") else "")):
                    if not resident.get(field) and want:
                        resident[field] = want
                        changed = True
                if changed:
                    report["residents_updated"].append(resident["id"])
            if matching:
                return matching
            resident = _new_resident(pid, spec)
            taken = {r.get("id") for r in cfg["residents"]}
            if resident["id"] in taken:  # never hijack another resident
                resident["id"] = pid
                resident["office_token_env"] = (
                    "OFFICE_TOKEN_" + pid.upper().replace("-", "_"))
            cfg["residents"].append(resident)
            report["residents_created"].append(resident["id"])
            return [resident]

        for pid in sorted(effective):
            value, _src = effective[pid]
            for resident in ensure_residents(pid, PROVIDERS[pid]):
                slot = secrets.setdefault(resident["id"], {})
                if slot.get("api_key") != value:
                    # A companion-store value is the source itself;
                    # only a higher-precedence discovery may replace
                    # a stored key.
                    if pid in discovered:
                        slot["api_key"] = value
                        report["secrets_synced"].append(resident["id"])

        if probe_local:
            probe = local_probe or _probe_local
            for pid, spec in LOCAL_PROVIDERS.items():
                if probe(spec["port"]):
                    ensure_residents(pid, spec)

        # Office identity tokens: env first, then runner checkin store,
        # into the same companion store. Existing companion token wins
        # over the runner store (it may be a fresh mint).
        runner_secrets = _read_json(runner_secrets_path, {})
        if not isinstance(runner_secrets, dict):
            runner_secrets = {}
        for resident in cfg["residents"]:
            rid = resident.get("id", "")
            env_name = resident.get("office_token_env") or (
                "OFFICE_TOKEN_" + rid.upper().replace("-", "_"))
            value = ""
            if env_name in office_env:
                value = office_env[env_name][0]
            elif not secrets.get(rid, {}).get("office_token"):
                value = _clean(runner_secrets.get(rid, ""))
            if value and secrets.get(rid, {}).get("office_token") != value:
                secrets.setdefault(rid, {})["office_token"] = value
                report["office_tokens_synced"].append(rid)

        if dry_run:
            return
        # Fresh-read merge: if another process stored a different
        # secret while we worked, theirs wins and we say so (by id).
        fresh = _read_json(secrets_path, {})
        if isinstance(fresh, dict):
            for rid, fields in fresh.items():
                if not isinstance(fields, dict):
                    continue
                for field, value in fields.items():
                    if secrets.get(rid, {}).get(field) != value and \
                            json.loads(before_secrets).get(rid, {}) \
                            .get(field) != value:
                        secrets.setdefault(rid, {})[field] = value
                        report["conflicts_preserved"].append(
                            rid + ":" + field)
        if json.dumps(cfg, sort_keys=True) != before_cfg or \
                not os.path.exists(config_path):
            if os.path.exists(config_path):
                try:
                    with open(config_path, encoding="utf-8") as f:
                        old = f.read()
                    with open(config_path + ".bak", "w",
                              encoding="utf-8") as f:
                        f.write(old)
                    os.chmod(config_path + ".bak", 0o600)
                except OSError:
                    pass
            _write_private(config_path, cfg)
        if json.dumps(secrets, sort_keys=True) != before_secrets:
            _write_private(secrets_path, secrets)

    if dry_run:
        work()
    else:
        with _Lock(os.path.join(here, ".key-sync.lock")):
            work()
    for key in ("residents_created", "residents_updated",
                "secrets_synced", "office_tokens_synced",
                "conflicts_preserved"):
        report[key] = sorted(set(report[key]))
    return report


def verify_gitignore(path=None):
    candidates = [path] if path else [
        GITIGNORE, os.path.join(HERE, ".gitignore")]
    patterns = set()
    for candidate in candidates:
        try:
            with open(candidate, encoding="utf-8") as f:
                patterns |= {line.strip() for line in f
                             if line.strip()
                             and not line.startswith("#")}
        except OSError:
            continue
    # Standalone hog deployment carries runner/.gitignore with the
    # same patterns minus the runner/ prefix.
    normalized = patterns | {p[len("runner/"):] for p in patterns
                             if p.startswith("runner/")}
    missing = [p for p in REQUIRED_GITIGNORE
               if p not in patterns
               and p[len("runner/"):] not in normalized]
    return {"ok": not missing, "missing": missing,
            "required": list(REQUIRED_GITIGNORE)}


def format_report(report):
    found = ", ".join("%s (%s)" % (d["provider"], d["source"])
                      for d in report["discovered"]) or "none"
    lines = [
        "key sync%s: discovered %s" % (
            " (dry run)" if report["dry_run"] else "", found),
        "residents created: %s" % (
            ", ".join(report["residents_created"]) or "none"),
        "residents updated: %s" % (
            ", ".join(report["residents_updated"]) or "none"),
        "provider keys synced: %s" % (
            ", ".join(report["secrets_synced"]) or "none"),
        "office tokens synced: %s" % (
            ", ".join(report["office_tokens_synced"]) or "none"),
    ]
    if report["conflicts_preserved"]:
        lines.append("concurrent store values preserved: %s" %
                     ", ".join(report["conflicts_preserved"]))
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["sync", "watch", "verify-gitignore"])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--probe-local", action="store_true",
                    help="also auto-configure reachable LM Studio/Ollama")
    ap.add_argument("--interval", type=int, default=30,
                    help="watch poll seconds (default 30)")
    args = ap.parse_args(argv)
    if args.cmd == "verify-gitignore":
        result = verify_gitignore()
        print("gitignore ok" if result["ok"] else
              "gitignore MISSING: " + ", ".join(result["missing"]))
        return 0 if result["ok"] else 1
    if args.cmd == "sync":
        print(format_report(sync(dry_run=args.dry_run,
                                 probe_local=args.probe_local)))
        return 0
    # watch: idempotent poll; prints only when something changed.
    print("key sync watching every %ds (Ctrl-C to stop)" % args.interval)
    try:
        while True:
            report = sync(probe_local=args.probe_local)
            if any(report[k] for k in (
                    "residents_created", "residents_updated",
                    "secrets_synced", "office_tokens_synced")):
                print(format_report(report), flush=True)
            time.sleep(max(5, args.interval))
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
