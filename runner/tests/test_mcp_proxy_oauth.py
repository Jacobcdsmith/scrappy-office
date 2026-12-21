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
SECRETS = os.path.join(TMP, ".companion-secrets.json")
AUTH = os.path.join(TMP, ".companion-auth.json")
STATE = os.path.join(TMP, ".oauth-state.json")
ACCESS_LOG = os.path.join(TMP, ".oauth-access.log")
CODE = os.path.join(TMP, ".oauth-approval-code.txt")
json.dump({"chat": {"office_token": OFFICE}}, open(SECRETS, "w"))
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


if __name__ == "__main__":
    test_oauth_door_end_to_end()
    print("PASS oauth door end to end")
    test_predefined_client_credentials_fallback()
    print("PASS predefined client fallback")
    print("2/2 passed")
