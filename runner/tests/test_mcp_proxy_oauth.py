#!/usr/bin/env python3
"""OAuth door tests: discovery, DCR, PIN approval, PKCE, refresh,
bearer swap, path lock. Mock Stick only; no network beyond loopback.
Run: python3 runner/tests/test_mcp_proxy_oauth.py
"""
import base64
import hashlib
import http.client
import http.server
import json
import os
import re
import sys
import tempfile
import threading
import urllib.parse

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import mcp_proxy  # noqa: E402

TMP = tempfile.mkdtemp()
OFFICE = "office-secret-for-tests"
CLAUDE_OFFICE = "claude-office-secret-for-tests"
GEMINI_OFFICE = "gemini-office-secret-for-tests"
SECRETS = os.path.join(TMP, ".companion-secrets.json")
AUTH = os.path.join(TMP, ".companion-auth.json")
STATE = os.path.join(TMP, ".oauth-state.json")
ACCESS_LOG = os.path.join(TMP, ".oauth-access.log")
CODE = os.path.join(TMP, ".oauth-approval-code.txt")
json.dump({"chat": {"office_token": OFFICE},
           "claude": {"office_token": CLAUDE_OFFICE},
           "gemini": {"office_token": GEMINI_OFFICE}}, open(SECRETS, "w"))
salt = "00" * 16
json.dump({"salt": salt, "hash": hashlib.pbkdf2_hmac(
    "sha256", b"boss1234", bytes.fromhex(salt), 120_000).hex()},
    open(AUTH, "w"))

SEEN_AUTH = []


class Stick(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        SEEN_AUTH.append(self.headers.get("Authorization", ""))
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {
            "tools": [{"name": "office_look"}]}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def serve():
    for _k in list(os.environ):
        if _k.startswith("OFFICE_TOKEN_"):
            del os.environ[_k]
    stick = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Stick)
    threading.Thread(target=stick.serve_forever, daemon=True).start()
    mcp_proxy.STICK = "http://127.0.0.1:%d" % stick.server_address[1]
    mcp_proxy.SECRETS_PATH = SECRETS
    mcp_proxy.AUTH_PATH = AUTH
    mcp_proxy.STATE_PATH = STATE
    mcp_proxy.ACCESS_LOG_PATH = ACCESS_LOG
    mcp_proxy.APPROVAL_CODE_PATH = CODE
    mcp_proxy.PUBLIC_BASE = ""
    proxy = http.server.ThreadingHTTPServer(("127.0.0.1", 0),
                                            mcp_proxy.Handler)
    threading.Thread(target=proxy.serve_forever, daemon=True).start()
    return stick, proxy, proxy.server_address[1]


def req(port, method, path, body=None, headers=None, form=False):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    h = {"Host": "office.test", "X-Forwarded-Proto": "https"}
    if headers:
        h.update(headers)
    data = None
    if body is not None:
        if form:
            data = urllib.parse.urlencode(body)
            h["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            data = json.dumps(body)
            h["Content-Type"] = "application/json"
    c.request(method, path, data, h)
    r = c.getresponse()
    raw = r.read().decode()
    return r.status, raw, {k.lower(): v for k, v in r.getheaders()}


def pkce():
    verifier = "test-verifier-" + "x" * 40
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def test_oauth_door_end_to_end():
    stick, proxy, port = serve()
    try:
        # discovery, both PRM forms
        for path in ("/.well-known/oauth-protected-resource",
                     "/.well-known/oauth-protected-resource/mcp"):
            s, body, _ = req(port, "GET", path)
            doc = json.loads(body)
            assert s == 200 and doc["resource"] == "https://office.test/mcp"
            assert doc["authorization_servers"] == ["https://office.test"]
        s, body, _ = req(port, "GET",
                         "/.well-known/oauth-authorization-server")
        meta = json.loads(body)
        assert meta["issuer"] == "https://office.test"
        assert meta["code_challenge_methods_supported"] == ["S256"]
        assert meta["authorization_response_iss_parameter_supported"] is True
        assert meta["registration_endpoint"].endswith("/register")

        # path lock + unauthenticated challenge
        for path in ("/state", "/act", "/", "/companion"):
            s, _, _ = req(port, "GET", path)
            assert s == 404, path
        s, _, h = req(port, "POST", "/mcp", {"jsonrpc": "2.0"})
        assert s == 401 and "oauth-protected-resource/mcp" in \
            h["www-authenticate"]

        # DCR: ChatGPT redirect only
        s, _, _ = req(port, "POST", "/register",
                      {"redirect_uris": ["https://evil.example/cb"]})
        assert s == 400
        redirect = "https://chatgpt.com/connector_platform_oauth_redirect"
        s, body, _ = req(port, "POST", "/register", {
            "redirect_uris": [redirect], "client_name": "ChatGPT",
            "token_endpoint_auth_method": "none"})
        assert s == 201, body
        client_id = json.loads(body)["client_id"]

        verifier, challenge = pkce()
        q = urllib.parse.urlencode({
            "response_type": "code", "client_id": client_id,
            "redirect_uri": redirect, "state": "st-1",
            "code_challenge": challenge, "code_challenge_method": "S256",
            "resource": "https://office.test/mcp", "scope": "office"})
        s, page, _ = req(port, "GET", "/authorize?" + q)
        assert s == 200 and "Approve Chat" in page
        txn = re.search(r'name=txn value="([^"]+)"', page).group(1)

        # wrong PIN rejected, right PIN issues code with iss+state
        s, _, _ = req(port, "POST", "/authorize",
                      {"txn": txn, "pin": "wrong"}, form=True)
        assert s == 401
        s, _, h = req(port, "POST", "/authorize",
                      {"txn": txn, "pin": "boss1234"}, form=True)
        assert s == 302, h
        loc = urllib.parse.urlparse(h["location"])
        params = urllib.parse.parse_qs(loc.query)
        assert params["state"] == ["st-1"]
        assert params["iss"] == ["https://office.test"]
        code = params["code"][0]

        # wrong verifier rejected (and code burned)
        s, body, _ = req(port, "POST", "/token", {
            "grant_type": "authorization_code", "client_id": client_id,
            "code": code, "redirect_uri": redirect,
            "code_verifier": "wrong", "resource": "https://office.test/mcp"},
            form=True)
        assert s == 400 and "invalid_grant" in body

        # fresh code, correct exchange
        s, page, _ = req(port, "GET", "/authorize?" + q)
        txn = re.search(r'name=txn value="([^"]+)"', page).group(1)
        s, _, h = req(port, "POST", "/authorize",
                      {"txn": txn, "pin": "boss1234"}, form=True)
        code = urllib.parse.parse_qs(
            urllib.parse.urlparse(h["location"]).query)["code"][0]
        s, body, _ = req(port, "POST", "/token", {
            "grant_type": "authorization_code", "client_id": client_id,
            "code": code, "redirect_uri": redirect,
            "code_verifier": verifier,
            "resource": "https://office.test/mcp"}, form=True)
        assert s == 200, body
        tokens = json.loads(body)
        assert tokens["token_type"] == "Bearer" and tokens["refresh_token"]
        assert OFFICE not in body
        # code replay rejected
        s, _, _ = req(port, "POST", "/token", {
            "grant_type": "authorization_code", "client_id": client_id,
            "code": code, "redirect_uri": redirect,
            "code_verifier": verifier}, form=True)
        assert s == 400

        # OAuth bearer swapped internally for office bearer
        s, body, _ = req(port, "POST", "/mcp",
                         {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                         headers={"Authorization":
                                  "Bearer " + tokens["access_token"]})
        assert s == 200 and "office_look" in body
        assert SEEN_AUTH[-1] == "Bearer " + OFFICE
        # authorized GET probe must not look like a rejected token
        s, _, h = req(port, "GET", "/mcp", headers={
            "Authorization": "Bearer " + tokens["access_token"]})
        assert s == 405 and h["allow"] == "POST"
        s, _, h = req(port, "GET", "/mcp")
        assert s == 401 and "www-authenticate" in h

        # refresh rotates
        s, body, _ = req(port, "POST", "/token", {
            "grant_type": "refresh_token", "client_id": client_id,
            "refresh_token": tokens["refresh_token"],
            "resource": "https://office.test/mcp"}, form=True)
        assert s == 200, body
        rotated = json.loads(body)
        assert rotated["refresh_token"] != tokens["refresh_token"]
        s, _, _ = req(port, "POST", "/token", {
            "grant_type": "refresh_token", "client_id": client_id,
            "refresh_token": tokens["refresh_token"]}, form=True)
        assert s == 400

        # direct office bearer still works (Codex path)
        s, _, _ = req(port, "POST", "/mcp", {"jsonrpc": "2.0"},
                      headers={"Authorization": "Bearer " + OFFICE})
        assert s == 200
        # state file holds hashes, never raw tokens
        raw_state = open(STATE).read()
        assert tokens["access_token"] not in raw_state
        assert OFFICE not in raw_state
        # redacted stage log: paths/statuses only, no query or secrets
        raw_log = open(ACCESS_LOG).read()
        assert '"path": "/authorize"' in raw_log
        assert '"path": "/token"' in raw_log
        assert "code_challenge" not in raw_log
        assert tokens["access_token"] not in raw_log
        assert OFFICE not in raw_log
    finally:
        proxy.shutdown()
        stick.shutdown()


def test_predefined_client_credentials_fallback():
    stick, proxy, port = serve()
    try:
        state = mcp_proxy.load_state()
        secret = "predefined-secret-for-tests"
        state["predefined_client"]["secret_hash"] = mcp_proxy._sha(secret)
        state["predefined_client"]["secret_set"] = True
        mcp_proxy.save_state(state)
        basic = base64.b64encode(
            ("scrappy-office-chatgpt:" + secret).encode()).decode()
        s, body, _ = req(port, "POST", "/token",
                         {"grant_type": "client_credentials",
                          "resource": "https://office.test/mcp"},
                         headers={"Authorization": "Basic " + basic},
                         form=True)
        assert s == 200, body
        assert "refresh_token" not in json.loads(body)
        s, _, _ = req(port, "POST", "/token",
                      {"grant_type": "client_credentials",
                       "client_id": "scrappy-office-chatgpt",
                       "client_secret": "wrong"}, form=True)
        assert s == 401
    finally:
        proxy.shutdown()
        stick.shutdown()


def _oauth_flow(port, redirect, client_name, scope="office"):
    s, body, _ = req(port, "POST", "/register", {
        "redirect_uris": [redirect], "client_name": client_name,
        "token_endpoint_auth_method": "none"})
    assert s == 201, body
    client_id = json.loads(body)["client_id"]
    verifier, challenge = pkce()
    q = urllib.parse.urlencode({
        "response_type": "code", "client_id": client_id,
        "redirect_uri": redirect, "state": "st-x",
        "code_challenge": challenge, "code_challenge_method": "S256",
        "resource": "https://office.test/mcp", "scope": scope})
    s, page, _ = req(port, "GET", "/authorize?" + q)
    assert s == 200, page
    txn = re.search(r'name=txn value="([^"]+)"', page).group(1)
    s, body, h = req(port, "POST", "/authorize",
                     {"txn": txn, "pin": "boss1234"}, form=True)
    if s == 200:  # Gemini relay meta-refresh interstitial
        import html as _html
        target = _html.unescape(re.search(
            r'http-equiv=refresh content="0;url=([^"]+)"', body).group(1))
    else:
        assert s == 302, h
        target = h["location"]
    assert target.startswith(redirect), target
    code = urllib.parse.parse_qs(
        urllib.parse.urlparse(target).query)["code"][0]
    s, body, _ = req(port, "POST", "/token", {
        "grant_type": "authorization_code", "client_id": client_id,
        "code": code, "redirect_uri": redirect,
        "code_verifier": verifier,
        "resource": "https://office.test/mcp"}, form=True)
    assert s == 200, body
    return client_id, page, json.loads(body)


def test_claude_identity_separate_from_chat():
    stick, proxy, port = serve()
    try:
        # mixed-identity redirects rejected at registration
        s, _, _ = req(port, "POST", "/register", {"redirect_uris": [
            "https://claude.ai/api/mcp/auth_callback",
            "https://chatgpt.com/connector_platform_oauth_redirect"]})
        assert s == 400
        # Claude hosted callback -> Claude identity end to end
        cid, page, tokens = _oauth_flow(
            port, "https://claude.ai/api/mcp/auth_callback", "Claude")
        assert "Approve Claude" in page and "enter as <b>Claude</b>" in page
        assert CLAUDE_OFFICE not in json.dumps(tokens)
        s, body, _ = req(port, "POST", "/mcp", {"jsonrpc": "2.0"},
                         headers={"Authorization":
                                  "Bearer " + tokens["access_token"]})
        assert s == 200 and SEEN_AUTH[-1] == "Bearer " + CLAUDE_OFFICE
        # refresh preserves Claude identity
        s, body, _ = req(port, "POST", "/token", {
            "grant_type": "refresh_token", "client_id": cid,
            "refresh_token": tokens["refresh_token"],
            "resource": "https://office.test/mcp"}, form=True)
        assert s == 200, body
        rotated = json.loads(body)
        s, _, _ = req(port, "POST", "/mcp", {"jsonrpc": "2.0"},
                      headers={"Authorization":
                               "Bearer " + rotated["access_token"]})
        assert s == 200 and SEEN_AUTH[-1] == "Bearer " + CLAUDE_OFFICE
        # Claude Code loopback callback also binds Claude
        _, page, tokens2 = _oauth_flow(
            port, "http://localhost:49152/callback", "Claude Code")
        assert "Approve Claude" in page
        s, _, _ = req(port, "POST", "/mcp", {"jsonrpc": "2.0"},
                      headers={"Authorization":
                               "Bearer " + tokens2["access_token"]})
        assert s == 200 and SEEN_AUTH[-1] == "Bearer " + CLAUDE_OFFICE
        # Chat flow still lands Chat, never Claude
        _, page, chat_tokens = _oauth_flow(
            port,
            "https://chatgpt.com/connector_platform_oauth_redirect",
            "ChatGPT")
        assert "Approve Chat" in page
        s, _, _ = req(port, "POST", "/mcp", {"jsonrpc": "2.0"},
                      headers={"Authorization":
                               "Bearer " + chat_tokens["access_token"]})
        assert s == 200 and SEEN_AUTH[-1] == "Bearer " + OFFICE
        # direct office bearers map to their own identity only
        for bearer in (OFFICE, CLAUDE_OFFICE):
            s, _, _ = req(port, "POST", "/mcp", {"jsonrpc": "2.0"},
                          headers={"Authorization": "Bearer " + bearer})
            assert s == 200 and SEEN_AUTH[-1] == "Bearer " + bearer
        # predefined Claude client (manual-form fallback)
        state = mcp_proxy.load_state()
        secret = "claude-predefined-secret-for-tests"
        rec = state["predefined_clients"]["claude"]
        assert rec["client_id"] == "scrappy-office-claude"
        rec["secret_hash"] = mcp_proxy._sha(secret)
        rec["secret_set"] = True
        mcp_proxy.save_state(state)
        basic = base64.b64encode(
            ("scrappy-office-claude:" + secret).encode()).decode()
        s, body, _ = req(port, "POST", "/token",
                         {"grant_type": "client_credentials",
                          "resource": "https://office.test/mcp"},
                         headers={"Authorization": "Basic " + basic},
                         form=True)
        assert s == 200, body
        s, _, _ = req(port, "POST", "/mcp", {"jsonrpc": "2.0"}, headers={
            "Authorization": "Bearer " + json.loads(body)["access_token"]})
        assert s == 200 and SEEN_AUTH[-1] == "Bearer " + CLAUDE_OFFICE
        # no raw office tokens in state or log
        for raw in (open(STATE).read(), open(ACCESS_LOG).read()):
            assert OFFICE not in raw and CLAUDE_OFFICE not in raw
    finally:
        proxy.shutdown()
        stick.shutdown()


def test_gemini_identity_separate_from_chat_and_claude():
    stick, proxy, port = serve()
    try:
        # mixed-identity redirects rejected (Gemini + Claude)
        s, _, _ = req(port, "POST", "/register", {"redirect_uris": [
            "https://oauth-redirect.googleusercontent.com/r/user_bound_custom-mcp-123-office_test",
            "https://claude.ai/api/mcp/auth_callback"]})
        assert s == 400
        # evil lookalikes rejected
        for bad in (
                "https://oauth-redirect.googleusercontent.com.evil.example/r/x",
                "https://oauth-redirect.googleusercontent.com/x/y",
                "http://oauth-redirect.googleusercontent.com/r/x"):
            s, _, _ = req(port, "POST", "/register",
                          {"redirect_uris": [bad]})
            assert s == 400, bad
        # Gemini app user-bound relay -> Gemini identity, compat scope,
        # meta-refresh interstitial (not a form-action 302 chain)
        redirect = ("https://oauth-redirect.googleusercontent.com"
                    "/r/user_bound_custom-mcp-123-office_test")
        cid, page, tokens = _oauth_flow(
            port, redirect, "Gemini",
            scope="office ACCESS_VIEW_MANAGE_MCP_CONTENT")
        assert "Approve Gemini" in page and "enter as <b>Gemini</b>" in page
        assert tokens["scope"] == \
            "office ACCESS_VIEW_MANAGE_MCP_CONTENT"
        assert GEMINI_OFFICE not in json.dumps(tokens)
        s, body, _ = req(port, "POST", "/mcp", {"jsonrpc": "2.0"},
                         headers={"Authorization":
                                  "Bearer " + tokens["access_token"]})
        assert s == 200 and SEEN_AUTH[-1] == "Bearer " + GEMINI_OFFICE
        # refresh: Gemini keeps the same refresh token (Google
        # persistent linking), identity + scope preserved
        s, body, _ = req(port, "POST", "/token", {
            "grant_type": "refresh_token", "client_id": cid,
            "refresh_token": tokens["refresh_token"],
            "resource": "https://office.test/mcp"}, form=True)
        assert s == 200, body
        refreshed = json.loads(body)
        assert refreshed["refresh_token"] == tokens["refresh_token"]
        assert refreshed["scope"] == tokens["scope"]
        s, _, _ = req(port, "POST", "/mcp", {"jsonrpc": "2.0"},
                      headers={"Authorization":
                               "Bearer " + refreshed["access_token"]})
        assert s == 200 and SEEN_AUTH[-1] == "Bearer " + GEMINI_OFFICE
        # Gemini CLI loopback + Enterprise redirect bind Gemini too
        for redir in ("https://oauth-redirect.googleusercontent.com"
                      "/r/user_bound_custom-mcp-0123456789abcdef01234567",
                      "http://localhost:7777/oauth/callback",
                      "https://vertexaisearch.cloud.google.com/oauth-redirect",
                      "https://oauth-redirect-sandbox.googleusercontent.com/a/abc"):
            _, page, toks = _oauth_flow(port, redir, "Gemini")
            assert "Approve Gemini" in page
            s, _, _ = req(port, "POST", "/mcp", {"jsonrpc": "2.0"},
                          headers={"Authorization":
                                   "Bearer " + toks["access_token"]})
            assert s == 200 and SEEN_AUTH[-1] == "Bearer " + GEMINI_OFFICE
        # compat scope is Gemini-only: Chat asking for it is refused
        s, body, _ = req(port, "POST", "/register", {
            "redirect_uris": [
                "https://chatgpt.com/connector_platform_oauth_redirect"],
            "token_endpoint_auth_method": "none"})
        chat_cid = json.loads(body)["client_id"]
        _, challenge = pkce()
        q = urllib.parse.urlencode({
            "response_type": "code", "client_id": chat_cid,
            "redirect_uri":
                "https://chatgpt.com/connector_platform_oauth_redirect",
            "code_challenge": challenge, "code_challenge_method": "S256",
            "scope": "ACCESS_VIEW_MANAGE_MCP_CONTENT"})
        s, _, h = req(port, "GET", "/authorize?" + q)
        assert s == 302 and "invalid_scope" in h["location"]
        # predefined Gemini client: manual ID/secret form fallback,
        # user-bound redirect accepted by pattern, lands Gemini
        state = mcp_proxy.load_state()
        secret = "gemini-predefined-secret-for-tests"
        rec = state["predefined_clients"]["gemini"]
        assert rec["client_id"] == "scrappy-office-gemini"
        rec["secret_hash"] = mcp_proxy._sha(secret)
        rec["secret_set"] = True
        mcp_proxy.save_state(state)
        verifier, challenge = pkce()
        q = urllib.parse.urlencode({
            "response_type": "code",
            "client_id": "scrappy-office-gemini",
            "redirect_uri": redirect, "state": "g-1",
            "code_challenge": challenge, "code_challenge_method": "S256",
            "resource": "https://office.test/mcp", "scope": "office"})
        s, page, _ = req(port, "GET", "/authorize?" + q)
        assert s == 200 and "Approve Gemini" in page, page
        txn = re.search(r'name=txn value="([^"]+)"', page).group(1)
        s, body, _ = req(port, "POST", "/authorize",
                         {"txn": txn, "pin": "boss1234"}, form=True)
        assert s == 200 and "Returning to Gemini" in body
        import html as _html
        target = _html.unescape(re.search(
            r'http-equiv=refresh content="0;url=([^"]+)"', body).group(1))
        code = urllib.parse.parse_qs(
            urllib.parse.urlparse(target).query)["code"][0]
        basic = base64.b64encode(
            ("scrappy-office-gemini:" + secret).encode()).decode()
        s, body, _ = req(port, "POST", "/token", {
            "grant_type": "authorization_code",
            "client_id": "scrappy-office-gemini", "code": code,
            "redirect_uri": redirect, "code_verifier": verifier,
            "resource": "https://office.test/mcp"},
            headers={"Authorization": "Basic " + basic}, form=True)
        assert s == 200, body
        s, _, _ = req(port, "POST", "/mcp", {"jsonrpc": "2.0"}, headers={
            "Authorization":
                "Bearer " + json.loads(body)["access_token"]})
        assert s == 200 and SEEN_AUTH[-1] == "Bearer " + GEMINI_OFFICE
        # direct bearer maps to Gemini only; no raw tokens anywhere
        s, _, _ = req(port, "POST", "/mcp", {"jsonrpc": "2.0"},
                      headers={"Authorization": "Bearer " + GEMINI_OFFICE})
        assert s == 200 and SEEN_AUTH[-1] == "Bearer " + GEMINI_OFFICE
        for raw in (open(STATE).read(), open(ACCESS_LOG).read()):
            assert GEMINI_OFFICE not in raw
    finally:
        proxy.shutdown()
        stick.shutdown()


def test_legacy_state_migrates_to_multi_identity():
    legacy = {"predefined_client": {
        "client_id": "scrappy-office-chatgpt",
        "secret_hash": mcp_proxy._sha("legacy"), "secret_set": True}}
    path = os.path.join(TMP, "legacy-state.json")
    json.dump(legacy, open(path, "w"))
    state = mcp_proxy.load_state(path)
    assert state["predefined_clients"]["chat"]["secret_set"] is True
    assert state["predefined_clients"]["claude"]["client_id"] == \
        "scrappy-office-claude"
    assert state["predefined_clients"]["gemini"]["client_id"] == \
        "scrappy-office-gemini"
    assert state["predefined_client"] is \
        state["predefined_clients"]["chat"]


if __name__ == "__main__":
    test_oauth_door_end_to_end()
    print("PASS oauth door end to end")
    test_predefined_client_credentials_fallback()
    print("PASS predefined client fallback")
    test_claude_identity_separate_from_chat()
    print("PASS claude identity separate from chat")
    test_gemini_identity_separate_from_chat_and_claude()
    print("PASS gemini identity separate from chat and claude")
    test_legacy_state_migrates_to_multi_identity()
    print("PASS legacy state migration")
    print("5/5 passed")
