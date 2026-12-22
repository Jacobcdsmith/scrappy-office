import base64
import hashlib
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import lmstudio_headless as lh


def test_mint_token_entry_format_and_least_privilege():
    entry, token = lh.mint_token_entry("scrappy-scout", {"aaaaaaaa"})
    m = re.fullmatch(r"sk-lm-([A-Za-z0-9]{8}):([A-Za-z0-9]{20})", token)
    assert m and m.group(1) == entry["clientIdentifier"] != "aaaaaaaa"
    assert entry["clientPasskeySHA512Base64"] == base64.b64encode(
        hashlib.sha512(m.group(2).encode()).digest()).decode()
    assert entry["label"] == "scrappy-scout"
    assert entry["permissions"] == {"dynamicRemoteMcpServer": "deny",
                                    "pluginUse": "deny"}


def test_ensure_token_reuses_working_stored_token(tmp_path, monkeypatch):
    secrets_path = str(tmp_path / "secrets.json")
    json.dump({"scout": {"api_key": "stored"}}, open(secrets_path, "w"))
    monkeypatch.setattr(lh, "api", lambda *a, **k: (200, {}))
    token, action = lh.ensure_token("scout", secrets_path, 1234)
    assert (token, action) == ("stored", "reused")


def test_ensure_token_mints_into_permissions_and_private_store(
        tmp_path, monkeypatch):
    perms = tmp_path / "permissions-store.json"
    json.dump({"json": {"tokenMode": "required", "tokens": [],
                        "serverPermissions": {}}}, open(perms, "w"))
    secrets_path = str(tmp_path / "secrets.json")
    monkeypatch.setattr(lh, "api", lambda *a, **k: (401, {}))
    monkeypatch.setattr(lh, "permissions_path", lambda: str(perms))
    token, action = lh.ensure_token("scout", secrets_path, 1234)
    assert action == "minted" and token.startswith("sk-lm-")
    inner = json.load(open(perms))["json"]
    assert [t["label"] for t in inner["tokens"]] == ["scrappy-scout"]
    assert json.load(open(secrets_path))["scout"]["api_key"] == token
    assert os.path.exists(str(perms) + ".bak-scrappy")
    # rotate: same label replaced, never accumulated
    token2, action2 = lh.ensure_token("scout", secrets_path, 1234)
    assert action2 == "rotated" and token2 != token
    assert len(json.load(open(perms))["json"]["tokens"]) == 1


def test_update_resident_points_scout_at_local_model(tmp_path):
    cfg = tmp_path / "residents.json"
    json.dump({"office_url": "http://x", "residents": [
        {"id": "scout", "model": "local-model", "enabled": False}]},
        open(cfg, "w"))
    r = lh.update_resident(str(cfg), "scout", "scout-local", 1234, True)
    assert r["provider"] == "lmstudio" and r["model"] == "scout-local"
    assert r["base_url"] == "http://127.0.0.1:1234/v1"
    assert r["enabled"] is True
    # overload guards: bounded tick, no queue pileup fuel
    assert r["max_tool_calls"] == 3 and r["max_tokens_per_call"] == 256
    assert r["max_real_tokens_per_tick"] == 9000
    assert r["tick_minutes"] == 15
    assert r["event_poll_seconds"] == 20
    assert r["event_cooldown_minutes"] == 2
    assert r["max_event_ticks_per_hour"] == 12
    assert r["scrip_cap_per_tick"] == 300
