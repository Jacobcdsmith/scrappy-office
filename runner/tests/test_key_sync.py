#!/usr/bin/env python3
"""Key auto-discovery/sync tests. Fake keys only; no network/money.
Run: python3 runner/tests/test_key_sync.py
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import key_sync  # noqa: E402

FAKE_OR = "sk-or-fake-1111"
FAKE_GO = "sk-go-fake-2222"
FAKE_OAI = "sk-oai-fake-3333"
FAKE_MANUAL = "sk-manual-fake-4444"


def make_tree():
    tmp = tempfile.mkdtemp()
    home = os.path.join(tmp, "home")
    here = os.path.join(tmp, "runner")
    os.makedirs(os.path.join(home, ".local", "share", "opencode"))
    os.makedirs(os.path.join(home, ".codex"))
    os.makedirs(here)
    return tmp, home, here


def paths(here):
    return (os.path.join(here, "residents.json"),
            os.path.join(here, ".companion-secrets.json"),
            os.path.join(here, ".secrets.json"))


def run_sync(home, here, environ=None, **kw):
    cfg, secrets, runner_secrets = paths(here)
    return key_sync.sync(config_path=cfg, secrets_path=secrets,
                         runner_secrets_path=runner_secrets,
                         home=home, here=here, environ=environ or {},
                         registry_env={}, **kw)


def load(path):
    with open(path) as f:
        return json.load(f)


def test_discovers_env_auth_and_codex_ignores_oauth():
    _tmp, home, here = make_tree()
    json.dump({
        "opencode-go": {"type": "api", "key": FAKE_GO},
        "openai": {"type": "oauth", "access": "oauth-must-not-sync"},
        "anthropic": {"type": "api", "key": "sk-ant-unsupported"},
    }, open(os.path.join(home, ".local", "share", "opencode",
                         "auth.json"), "w"))
    json.dump({"OPENAI_API_KEY": FAKE_OAI},
              open(os.path.join(home, ".codex", "auth.json"), "w"))
    report = run_sync(home, here, {"OPENROUTER_API_KEY": FAKE_OR})
    cfg, secrets, _rs = paths(here)
    residents = {r["id"]: r for r in load(cfg)["residents"]}
    store = load(secrets)
    assert residents["gemini"]["enabled"] is True
    assert residents["gemini"]["model"] == "openrouter/free"
    assert residents["opencode"]["enabled"] is False  # quota provider
    assert residents["opencode"]["base_url"] == \
        "https://opencode.ai/zen/go/v1"
    assert residents["openai"]["enabled"] is False  # paid provider
    assert store["gemini"]["api_key"] == FAKE_OR
    assert store["opencode"]["api_key"] == FAKE_GO
    assert store["openai"]["api_key"] == FAKE_OAI
    text = key_sync.format_report(report) + json.dumps(report)
    for fake in (FAKE_OR, FAKE_GO, FAKE_OAI, "oauth-must-not-sync"):
        assert fake not in text
    # Idempotent: second sync changes nothing.
    again = run_sync(home, here, {"OPENROUTER_API_KEY": FAKE_OR})
    assert not again["residents_created"]
    assert not again["secrets_synced"]


def test_companion_store_preserved_and_resident_created():
    _tmp, home, here = make_tree()
    cfg, secrets, _rs = paths(here)
    json.dump({"office_url": "http://mock:8770", "residents": [{
        "id": "gemini", "provider": "openrouter",
        "base_url": "https://openrouter.ai/api/v1",
        "model": "openrouter/free", "api_key_env": "OPENROUTER_API_KEY",
        "enabled": True}]}, open(cfg, "w"))
    json.dump({"gemini": {"api_key": FAKE_MANUAL}}, open(secrets, "w"))
    report = run_sync(home, here, {})
    assert load(secrets)["gemini"]["api_key"] == FAKE_MANUAL
    assert report["discovered"][0]["source"] == "companion-store"
    assert not report["secrets_synced"]


def test_existing_choices_and_office_tokens():
    _tmp, home, here = make_tree()
    cfg, secrets, runner_secrets = paths(here)
    json.dump({"office_url": "http://mock:8770", "residents": [{
        "id": "gemini", "provider": "openrouter",
        "base_url": "https://openrouter.ai/api/v1",
        "model": "custom/model-jacob-picked",
        "api_key_env": "OPENROUTER_API_KEY",
        "office_token_env": "OFFICE_TOKEN_GEMINI",
        "enabled": False, "tick_minutes": 999}]}, open(cfg, "w"))
    json.dump({"gemini": "office-token-fake"}, open(runner_secrets, "w"))
    run_sync(home, here, {"OPENROUTER_API_KEY": FAKE_OR})
    resident = load(cfg)["residents"][0]
    assert resident["model"] == "custom/model-jacob-picked"
    assert resident["enabled"] is False
    assert resident["tick_minutes"] == 999
    assert load(secrets)["gemini"]["office_token"] == "office-token-fake"
    assert load(secrets)["gemini"]["api_key"] == FAKE_OR


def test_provider_key_syncs_to_all_matching_residents():
    _tmp, home, here = make_tree()
    cfg, secrets, _rs = paths(here)
    json.dump({"office_url": "http://mock:8770", "residents": [
        {"id": "muse", "provider": "openrouter", "enabled": False},
        {"id": "gemini", "api_key_env": "OPENROUTER_API_KEY",
         "model": "openrouter/free", "enabled": True}]},
        open(cfg, "w"))
    report = run_sync(home, here, {"OPENROUTER_API_KEY": FAKE_OR})
    store = load(secrets)
    assert store["muse"]["api_key"] == FAKE_OR
    assert store["gemini"]["api_key"] == FAKE_OR
    assert report["secrets_synced"] == ["gemini", "muse"]
    residents = {r["id"]: r for r in load(cfg)["residents"]}
    assert residents["gemini"]["provider"] == "openrouter"
    assert residents["muse"]["enabled"] is False


def test_dotenv_allowlist_and_dry_run_writes_nothing():
    _tmp, home, here = make_tree()
    with open(os.path.join(here, ".env"), "w") as f:
        f.write("GROQ_API_KEY=gsk-fake-5555\n")
        f.write("UNRELATED_SECRET=must-not-be-read\n")
    report = run_sync(home, here, {}, dry_run=True)
    cfg, secrets, _rs = paths(here)
    assert report["residents_created"] == ["groq"]
    assert not os.path.exists(cfg) and not os.path.exists(secrets)
    run_sync(home, here, {})
    assert load(secrets)["groq"]["api_key"] == "gsk-fake-5555"
    assert "must-not-be-read" not in open(secrets).read()


def test_local_probe_creates_disabled_resident():
    _tmp, home, here = make_tree()
    report = run_sync(home, here, {}, probe_local=True,
                      local_probe=lambda port: port == 1234)
    cfg, _secrets, _rs = paths(here)
    residents = load(cfg)["residents"]
    assert report["residents_created"] == ["scout"]
    assert residents[0]["provider"] == "lmstudio"
    assert residents[0]["enabled"] is False


def test_gitignore_required_patterns():
    # Repo layout: root .gitignore. Standalone hog layout:
    # runner/.gitignore fallback. Either must satisfy the patterns.
    result = key_sync.verify_gitignore()
    assert result["ok"], result


if __name__ == "__main__":
    tests = [test_discovers_env_auth_and_codex_ignores_oauth,
             test_companion_store_preserved_and_resident_created,
             test_existing_choices_and_office_tokens,
             test_provider_key_syncs_to_all_matching_residents,
             test_dotenv_allowlist_and_dry_run_writes_nothing,
             test_local_probe_creates_disabled_resident,
             test_gitignore_required_patterns]
    for t in tests:
        t()
        print("ok", t.__name__)
    print("%d/%d key-sync tests pass" % (len(tests), len(tests)))
