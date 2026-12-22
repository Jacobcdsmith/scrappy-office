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
                            "gap_minutes": 1},
                           {"id": "claude", "name": "Claude", "tokens": 2000,
                            "status": "", "present": True, "pending": True,
                            "guest": True, "has_desk": False,
                            "gap_minutes": 0}],
                "tasks": [{"i": 2, "text": "GEMINI build a tool",
                           "status": "awaiting_confirm", "bounty": 800,
                           "claimant": "gemini"}],
                "tools": [{"name": "telescope", "status": "pending",
                           "owner": "gemini", "price": 25}],
                "janitor": {"rounds_completed": 4, "tips_received": 80}}
        if url.endswith("/act") and body.get("action") == "mint_token":
            return 200, {"ok": True, "agent_token_for": body["target"],
                         "token": "minted-secret-token-xyz9"}
        if url.endswith("/checkin"):
            return 200, {"ok": True, "agent": body["id"],
                         "pending": not body.get("jacob_approved"),
                         "token": "checkin-secret-token-ab12"}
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


def test_approvals_and_token_ui():
    office = MockOffice()
    boss = make_boss(office)
    pend = boss.pending_approvals()
    assert [a["id"] for a in pend["guests"]] == ["claude"]
    assert [t["name"] for t in pend["tools"]] == ["telescope"]
    assert [t["i"] for t in pend["tasks"]] == [2]
    assert boss.configure_token_env("claude", "office_token_claude") is None
    assert boss.token_env_for("claude") == "OFFICE_TOKEN_CLAUDE"
    assert boss.configure_token_env("claude", "bad env!") is not None
    httpd, port = serve(boss)
    try:
        # PIN gate: no session, no approvals/token page content
        _, body, _ = req(port, "GET", "/access")
        assert "Pending approvals" not in body
        cookie = login(port)
        csrf, body = csrf_of(port, cookie, "/access")
        assert "Pending approvals (3)" in body and "Claude" in body
        assert "telescope" in body and "awaiting confirmation" in body
        assert "OFFICE_TOKEN_CLAUDE" in body
        assert "minted-secret-token" not in body
        # generate without reveal: stored, never shown, redirect has no token
        status, body, _ = req(port, "POST", "/access/generate",
                              {"csrf": csrf, "target": "claude"},
                              cookie=cookie)
        assert status == 303 and "minted-secret-token" not in body
        assert companion.load_secrets(SECRETS)["claude"]["office_token"] == \
            "minted-secret-token-xyz9"
        _, body, _ = req(port, "GET", "/access", cookie=cookie)
        assert "minted-secret-token" not in body and "…xyz9" in body
        # explicit reveal-once: token in that response only
        csrf, _ = csrf_of(port, cookie, "/access")
        status, body, _ = req(port, "POST", "/access/generate",
                              {"csrf": csrf, "target": "claude",
                               "reveal_once": "on"}, cookie=cookie)
        assert status == 200 and "shown once" in body
        assert "minted-secret-token-xyz9" in body
        _, body, _ = req(port, "GET", "/access", cookie=cookie)
        assert "minted-secret-token-xyz9" not in body
        # new seat check-in lands pending, token stored, reveal optional
        csrf, _ = csrf_of(port, cookie, "/access")
        status, body, _ = req(port, "POST", "/access/checkin",
                              {"csrf": csrf, "id": "scout",
                               "name": "Scout"}, cookie=cookie)
        assert status == 303 and "checkin-secret-token" not in body
        assert companion.load_secrets(SECRETS)["scout"]["office_token"] == \
            "checkin-secret-token-ab12"
        checkin = [c for c in office.calls if c[1].endswith("/checkin")][-1]
        assert checkin[2]["id"] == "scout"
        assert not checkin[2].get("jacob_approved")
        # approve from the list
        csrf, _ = csrf_of(port, cookie, "/access")
        status, _, _ = req(port, "POST", "/access/action",
                           {"csrf": csrf, "kind": "approve_guest",
                            "target": "claude"}, cookie=cookie)
        assert status == 303
        assert any(c[1].endswith("/approve") and c[2]["id"] == "claude"
                   for c in office.calls)
        # CSRF enforced on token generation
        status, _, _ = req(port, "POST", "/access/generate",
                           {"target": "claude"}, cookie=cookie)
        assert status == 403
    finally:
        httpd.shutdown()


def test_byok_hire_fire_lifecycle():
    office = MockOffice()
    boss = make_boss(office)
    # BYOK validation: no key, no hire, nothing saved
    status, resp, _ = boss.hire_agent({
        "id": "hireling", "provider": "openrouter",
        "model": "openrouter/free", "enabled": "on"})
    assert status == 400 and "API key" in resp["error"]
    assert not any(r["id"] == "hireling"
                   for r in boss.cfg()["residents"])
    # hire pending: seat+token+key+config, payroll held until approved
    status, resp, token = boss.hire_agent({
        "id": "hireling", "name": "Hireling", "provider": "groq",
        "model": "llama-test", "api_key": "gsk-byok-secret-wxyz",
        "goal": "tend the room", "enabled": "on"})
    assert status == 200 and resp["pending"] and not resp["enabled"]
    assert token is None  # not revealed unless asked
    assert "gsk-byok-secret" not in json.dumps(resp)
    secrets = companion.load_secrets(SECRETS)["hireling"]
    assert secrets["api_key"] == "gsk-byok-secret-wxyz"
    assert secrets["office_token"] == "checkin-secret-token-ab12"
    r = next(r for r in runner.load_config(CFG)["residents"]
             if r["id"] == "hireling")
    assert r["provider"] == "groq" and r["enabled"] is False
    assert r["api_key_env"] == "GROQ_API_KEY"
    row = next(x for x in boss.roster() if x["id"] == "hireling")
    assert row["key_set"] and row["key_last4"] == "…wxyz"
    assert "gsk-byok-secret" not in json.dumps(row)
    # duplicate hire refused
    status, resp, _ = boss.hire_agent({
        "id": "hireling", "provider": "groq", "model": "x",
        "api_key": "k"})
    assert status == 409
    # fire needs confirm; then archives, off payroll, secrets deleted
    status, resp = boss.fire_agent({"id": "hireling"})
    assert status == 400
    status, resp = boss.fire_agent({"id": "hireling", "confirm": "on"})
    assert status == 200 and resp["archived"]
    assert any(c[1].endswith("/checkout") and c[2]["id"] == "hireling"
               for c in office.calls)
    assert not any(r["id"] == "hireling"
                   for r in boss.cfg()["residents"])
    assert "hireling" not in companion.load_secrets(SECRETS)
    # rehire approved + payroll on, token reveal-once only
    status, resp, token = boss.hire_agent({
        "id": "hireling", "provider": "lmstudio", "model": "local",
        "approve_now": "on", "enabled": "on"}, reveal_once=True)
    assert status == 200 and not resp["pending"] and resp["enabled"]
    assert token == "checkin-secret-token-ab12"
    assert resp["key_stored"] is False  # local: no key needed
    # HTTP: hire page PIN-gated, key never echoed, CSRF enforced
    httpd, port = serve(boss)
    try:
        _, body, _ = req(port, "GET", "/hire")
        assert "Hire an agent" not in body
        cookie = login(port)
        csrf, body = csrf_of(port, cookie, "/hire")
        assert "Hire an agent (BYOK)" in body and "Payroll" in body
        assert "gsk-byok-secret" not in body
        status, body, _ = req(port, "POST", "/hire/fire",
                              {"id": "hireling", "confirm": "on"},
                              cookie=cookie)
        assert status == 403
        status, _, _ = req(port, "POST", "/hire/fire",
                           {"csrf": csrf, "id": "hireling",
                            "confirm": "on"}, cookie=cookie)
        assert status == 303
        assert not any(r["id"] == "hireling"
                       for r in boss.cfg()["residents"])
    finally:
        httpd.shutdown()


def test_control_jacob_joystick_talk_pin_status():
    office = MockOffice()
    boss = make_boss(office)
    httpd, port = serve(boss)
    try:
        status, _, _ = req(port, "GET", "/control")
        assert status == 303  # PIN gate
        cookie = login(port)
        csrf, body = csrf_of(port, cookie, "/control")
        assert "Control Jacob" in body and "joy" in body
        assert "Talk" in body and "Pin to memory wall" in body
        for form, action in [
                ({"kind": "step", "dx": "1", "dy": "0"}, "step"),
                ({"kind": "face", "target": "muse"}, "face"),
                ({"kind": "talk", "to": "claude", "text": "hi"}, "talk"),
                ({"kind": "status", "text": "bossing"}, "status"),
                ({"kind": "pin", "text": "remember this"}, "pin"),
                ({"kind": "collab_start", "title": "T", "to": "all",
                  "text": "go"}, "collab_start")]:
            status, body, _ = req(port, "POST", "/control",
                                  dict(form, csrf=csrf, ajax="1"),
                                  cookie=cookie)
            assert status == 200, (form, body)
        acts = [c[2].get("action") for c in office.calls
                if c[1].endswith("/act")]
        for a in ("step", "face", "talk", "status", "move_to", "pin",
                  "collab_start"):
            assert a in acts, acts
        assert all(c[2].get("agent") == "jacob" for c in office.calls
                   if c[1].endswith("/act"))
        status, _, _ = req(port, "POST", "/control",
                           {"kind": "step", "dx": "1"}, cookie=cookie)
        assert status == 403  # CSRF
    finally:
        httpd.shutdown()

if __name__ == "__main__":
    tests = [test_auth_gate_and_dashboard,
             test_resident_crud_and_config_roundtrip,
             test_key_set_not_echoed_and_runner_resolves,
             test_tick_once_dry_run_and_process_control,
             test_jacob_actions_proxy_and_mint_stores,
             test_approvals_and_token_ui,
             test_byok_hire_fire_lifecycle,
             test_control_jacob_joystick_talk_pin_status]
    for t in tests:
        t()
        print("ok", t.__name__)
    print("%d/%d companion tests pass" % (len(tests), len(tests)))
