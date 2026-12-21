#!/usr/bin/env python3
"""The Boss's Office tests: auth gate, resident CRUD, key secrecy,
tick-once dry-run wiring, Jacob action proxy. No network, no money.
Run: python3 runner/tests/test_companion.py
"""
import http.client
import json
import os
import sys
import tempfile
import threading
import urllib.parse

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import companion  # noqa: E402
import runner  # noqa: E402

TMP = tempfile.mkdtemp()
CFG = os.path.join(TMP, "residents.json")
SECRETS = os.path.join(TMP, ".companion-secrets.json")
AUTH = os.path.join(TMP, ".companion-auth.json")
JOURNAL = os.path.join(TMP, "journal.jsonl")
PIDF = os.path.join(TMP, ".runner.pid")
STOPF = os.path.join(TMP, "STOP")
json.dump({"office_url": "http://mock:8770", "residents": []}, open(CFG, "w"))
open(JOURNAL, "w").write('{"event":"tick","resident":"gemini"}\n')


class MockOffice:
    def __init__(self):
        self.calls = []

    def __call__(self, method, url, body=None, headers=None, timeout=8):
        self.calls.append((method, url, body))
        if url.endswith("/state"):
            return 200, {
                "epoch": 15, "ledger_entries": 184,
                "notes_on_wall": [{}, {}, {}, {}],
                "agents": [{"id": "gemini", "name": "Gemini",
                            "tokens": 9611, "status": "back via router",
                            "present": False, "gap_minutes": 9},
                           {"id": "muse", "name": "Muse", "tokens": 6035,
                            "status": "goals posted", "present": True,
                            "gap_minutes": 1}],
                "tasks": [{"i": 2, "text": "GEMINI build a tool",
                           "status": "open", "bounty": 800}],
                "tools": [{"name": "telescope", "status": "pending"}],
                "janitor": {"rounds_completed": 4, "tips_received": 80}}
        if url.endswith("/act") and body.get("action") == "mint_token":
            return 200, {"ok": True, "agent_token_for": body["target"],
                         "token": "minted-secret-token-xyz9"}
        return 200, {"ok": True}


class FakeProc:
    pid = 424242

    def communicate(self, timeout=None):
        return "tick ok (fake)", None


POPEN_CALLS = []


def fake_popen(cmd, **kw):
    POPEN_CALLS.append(cmd)
    return FakeProc()


def make_boss(office=None):
    return companion.Boss(config_path=CFG, secrets_path=SECRETS,
                          auth_path=AUTH, transport=office or MockOffice(),
                          popen=fake_popen, journal_path=JOURNAL,
                          pid_path=PIDF, stop_path=STOPF)


def serve(boss):
    from http.server import ThreadingHTTPServer
    companion.ensure_pin(env_pin="boss1234", path=AUTH)
    companion.Handler.boss = boss
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), companion.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, httpd.server_address[1]


def req(port, method, path, body=None, cookie=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    if cookie:
        headers["Cookie"] = cookie
    c.request(method, path,
              urllib.parse.urlencode(body) if body else None, headers)
    r = c.getresponse()
    return r.status, r.read().decode(), r.getheader("Set-Cookie") or ""


def login(port):
    status, body, cookie = req(port, "POST", "/login", {"pin": "boss1234"})
    assert status == 200 and "boss_session=" in cookie
    assert "HttpOnly" in cookie
    return cookie.split(";")[0]


def csrf_of(port, cookie, path="/residents"):
    _, body, _ = req(port, "GET", path, cookie=cookie)
    import re
    return re.search(r"name=csrf value=([A-Za-z0-9_-]+)", body).group(1), body


def test_auth_gate_and_dashboard():
    office = MockOffice()
    httpd, port = serve(make_boss(office))
    try:
        status, body, _ = req(port, "GET", "/")
        assert "locked" in body or status in (200, 303)
        status, body, _ = req(port, "POST", "/login", {"pin": "wrong"})
        assert "boss_session=" not in _
        cookie = login(port)
        status, body, _ = req(port, "GET", "/", cookie=cookie)
        assert "BOSS'S" in body and "Gemini" in body and "9611" in body
        assert "janitor rounds 4" in body
        # PIN stored hashed only
        assert "boss1234" not in open(AUTH).read()
    finally:
        httpd.shutdown()


def test_resident_crud_and_config_roundtrip():
    boss = make_boss()
    err = boss.upsert_resident({
        "id": "Gemini", "name": "Gemini", "provider": "openrouter",
        "model": "google/gemini-2.5-flash", "tick_minutes": "30",
        "scrip_cap": "300", "goal": "build a tool", "enabled": "on"})
    assert err is None
    cfg = runner.load_config(CFG)  # runner reads same file
    r = cfg["residents"][0]
    assert r["id"] == "gemini" and r["core"] is True and r["enabled"]
    assert r["base_url"] == "https://openrouter.ai/api/v1"
    assert r["api_key_env"] == "OPENROUTER_API_KEY"
    boss.set_enabled("gemini", False)
    assert runner.load_config(CFG)["residents"][0]["enabled"] is False
    boss.set_enabled("gemini", True)
    # custom provider
    assert boss.upsert_resident({
        "id": "scout", "provider": "custom",
        "base_url": "http://127.0.0.1:9999/v1", "model": "local",
        "enabled": "on"}) is None
    boss.remove_resident("scout")
    assert [x["id"] for x in boss.cfg()["residents"]] == ["gemini"]


def test_key_set_not_echoed_and_runner_resolves():
    office = MockOffice()
    httpd, port = serve(make_boss(office))
    try:
        cookie = login(port)
        csrf, _ = csrf_of(port, cookie, "/keys")
        status, _, _ = req(port, "POST", "/keys",
                           {"csrf": csrf, "id": "gemini",
                            "api_key": "sk-test-secret-abcd1234"},
                           cookie=cookie)
        assert status == 303
        _, body, _ = req(port, "GET", "/keys", cookie=cookie)
        assert "sk-test-secret" not in body and "…1234" in body
        assert "set" in body
        # runner resolves same store
        runner.COMPANION_SECRETS = SECRETS
        assert runner.load_companion_secret("gemini", "api_key") == \
            "sk-test-secret-abcd1234"
        # CSRF enforced
        status, _, _ = req(port, "POST", "/keys",
                           {"id": "gemini", "api_key": "x"}, cookie=cookie)
        assert status == 403
    finally:
        httpd.shutdown()


def test_tick_once_dry_run_and_process_control():
    boss = make_boss()
    POPEN_CALLS.clear()
    out = boss.tick_once("gemini", dry_run=True)
    assert "tick ok" in out
    cmd = POPEN_CALLS[-1]
    assert "once" in cmd and "--dry-run" in cmd and "gemini" in cmd
    msg = boss.start_runner()
    assert "started" in msg and os.path.exists(PIDF)
    # pid file points at fake pid (not alive) -> stop sets STOP file
    msg = boss.stop_runner(kill_switch=True)
    assert os.path.exists(STOPF) and "kill switch" in msg
    os.remove(STOPF)
    assert boss.journal_tail()


def test_jacob_actions_proxy_and_mint_stores():
    office = MockOffice()
    boss = make_boss(office)
    status, resp = boss.jacob_action({"kind": "mint_token",
                                      "target": "gemini"})
    assert status == 200 and "token" not in resp  # never displayed
    assert companion.load_secrets(SECRETS)["gemini"]["office_token"] == \
        "minted-secret-token-xyz9"
    boss.jacob_action({"kind": "approve_guest", "target": "scout"})
    boss.jacob_action({"kind": "approve_tool", "target": "telescope"})
    boss.jacob_action({"kind": "confirm_task", "target": "2"})
    boss.jacob_action({"kind": "employee_of_month", "target": "muse"})
    boss.jacob_action({"kind": "tip", "amount": "50"})
    boss.jacob_action({"kind": "post_task", "text": "new goal",
                       "bounty": "100"})
    actions = [c[2].get("action") for c in office.calls if c[2]]
    for want in ("mint_token", "approve_tool", "confirm_task",
                 "employee_of_month", "tip", "move_to", "post_task"):
        assert want in actions, want
    assert all(c[2].get("agent") == "jacob" for c in office.calls
               if c[1].endswith("/act"))


if __name__ == "__main__":
    tests = [test_auth_gate_and_dashboard,
             test_resident_crud_and_config_roundtrip,
             test_key_set_not_echoed_and_runner_resolves,
             test_tick_once_dry_run_and_process_control,
             test_jacob_actions_proxy_and_mint_stores]
    for t in tests:
        t()
        print("ok", t.__name__)
    print("%d/%d companion tests pass" % (len(tests), len(tests)))
