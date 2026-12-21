#!/usr/bin/env python3
"""OAuth door + path-restricted MCP proxy for Scrappy Office.

Public surface (through the Cloudflare tunnel) is deliberately tiny:

  POST /mcp                                      -> Stick, Chat identity
  GET  /.well-known/oauth-protected-resource[/mcp]
  GET  /.well-known/oauth-authorization-server
  GET|POST /authorize                            -> Jacob PIN approval
  POST /token                                    -> code/refresh exchange
  POST /register                                 -> dynamic client registration

Everything else 404s. ChatGPT receives short-lived OAuth access tokens
issued here; the proxy swaps a valid OAuth token for Chat's office
bearer internally. The office bearer is read from the Boss's Office
secrets store (or OFFICE_TOKEN_CHAT) and never leaves hog. A direct
office bearer is still accepted for Codex/local use.

Approval uses the Boss's Office PIN hash (.companion-auth.json). If no
PIN hash exists yet, a one-time approval code is generated into
.oauth-approval-code.txt (private, hog-only) and rotated after use.
"""
import argparse
import base64
import hashlib
import hmac
import html
import http.client
import http.server
import json
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
STICK = "http://192.168.6.181:8770"
SECRETS_PATH = os.path.join(HERE, ".companion-secrets.json")
AUTH_PATH = os.path.join(HERE, ".companion-auth.json")
STATE_PATH = os.path.join(HERE, ".oauth-state.json")
ACCESS_LOG_PATH = os.path.join(HERE, ".oauth-access.log")
APPROVAL_CODE_PATH = os.path.join(HERE, ".oauth-approval-code.txt")
PUBLIC_BASE = ""  # optional fixed https://host; default: derive from Host
SCOPE = "office"
ACCESS_TTL = 3600
REFRESH_TTL = 30 * 24 * 3600
CODE_TTL = 300
TXN_TTL = 600
FORWARD_HEADERS = ("content-type", "accept", "mcp-session-id",
                   "mcp-protocol-version")
CHATGPT_REDIRECTS = {
    "https://chatgpt.com/connector_platform_oauth_redirect",
}
CHATGPT_REDIRECT_RE = re.compile(
    r"^https://chatgpt\.com/connector/oauth/[A-Za-z0-9_-]{1,128}$")
CIMD_RE = re.compile(
    r"^https://chatgpt\.com/oauth/(?:[A-Za-z0-9_-]{1,128}/)?client\.json$")

_lock = threading.Lock()
_pin_failures = {}  # ip -> [timestamps]
_cimd_cache = {}    # client_id -> (expires, doc)


# ------------------------------------------------------------------ utils
def _now():
    return int(time.time())


def _sha(value):
    return hashlib.sha256(value.encode()).hexdigest()


def _b64url(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _read_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _write_private(path, data):
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, sort_keys=True)
            f.write("\n")
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def load_state(path=None):
    state = _read_json(path or STATE_PATH, {})
    if not isinstance(state, dict):
        state = {}
    state.setdefault("clients", {})
    state.setdefault("codes", {})
    state.setdefault("access_tokens", {})
    state.setdefault("refresh_tokens", {})
    if not state.get("server_secret"):
        state["server_secret"] = secrets.token_urlsafe(48)
    if not state.get("predefined_client"):
        state["predefined_client"] = {
            "client_id": "scrappy-office-chatgpt",
            "secret_hash": _sha(secrets.token_urlsafe(32)),
            "secret_set": False,
        }
    return state


def save_state(state, path=None):
    # prune expired material before persisting
    now = _now()
    for bucket in ("codes", "access_tokens", "refresh_tokens"):
        state[bucket] = {k: v for k, v in state.get(bucket, {}).items()
                         if isinstance(v, dict) and v.get("expires_at", 0) > now}
    _write_private(path or STATE_PATH, state)


def office_token():
    token = os.environ.get("OFFICE_TOKEN_CHAT", "")
    if token:
        return token
    data = _read_json(SECRETS_PATH, {})
    if isinstance(data, dict):
        return str(data.get("chat", {}).get("office_token", "") or "")
    return ""


def check_pin(pin):
    rec = _read_json(AUTH_PATH, None)
    if isinstance(rec, dict) and rec.get("salt") and rec.get("hash"):
        digest = hashlib.pbkdf2_hmac(
            "sha256", pin.encode(), bytes.fromhex(rec["salt"]), 120_000).hex()
        return hmac.compare_digest(digest, rec["hash"])
    # No Boss's Office PIN yet: one-time code that only exists on hog.
    try:
        with open(APPROVAL_CODE_PATH, "r", encoding="utf-8") as f:
            code = f.read().strip()
    except OSError:
        code = ""
        fd = os.open(APPROVAL_CODE_PATH,
                     os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        code = "-".join(secrets.token_hex(2).upper() for _ in range(3))
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(code + "\n")
    return bool(code) and hmac.compare_digest(pin.strip().upper(), code)


def rotate_approval_code():
    if os.path.exists(AUTH_PATH):
        return
    fd = os.open(APPROVAL_CODE_PATH,
                 os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    code = "-".join(secrets.token_hex(2).upper() for _ in range(3))
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(code + "\n")


def valid_redirect(uri):
    return uri in CHATGPT_REDIRECTS or bool(CHATGPT_REDIRECT_RE.match(uri or ""))


def fetch_cimd(client_id):
    """Fetch ChatGPT's client metadata document (allowlisted host/path)."""
    if not CIMD_RE.match(client_id or ""):
        return None
    cached = _cimd_cache.get(client_id)
    if cached and cached[0] > _now():
        return cached[1]
    req = urllib.request.Request(
        client_id, headers={"Accept": "application/json",
                            "User-Agent": "scrappy-office-oauth"})
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            if resp.status != 200:
                return None
            raw = resp.read(65536)
        doc = json.loads(raw.decode("utf-8"))
    except (OSError, ValueError, urllib.error.URLError):
        return None
    if not isinstance(doc, dict) or doc.get("client_id") != client_id:
        return None
    redirects = doc.get("redirect_uris") or []
    if not isinstance(redirects, list) or not redirects:
        return None
    if not all(isinstance(u, str) and valid_redirect(u) for u in redirects):
        return None
    _cimd_cache[client_id] = (_now() + 3600, doc)
    return doc


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "ScrappyOfficeOAuth/1.0"

    def log_message(self, fmt, *args):  # never log headers/tokens/codes
        pass

    def _access_log(self, status):
        """Redacted stage log: method/path/status only, never query,
        headers, bodies, codes, or tokens. Lets Jacob see whether
        ChatGPT reached discovery, registration, authorize, token,
        or MCP without exposing credentials."""
        try:
            ua = (self.headers.get("User-Agent") or "").lower()
            if "openai" in ua or "chatgpt" in ua:
                client = "openai"
            elif "curl" in ua:
                client = "curl"
            elif "mozilla" in ua:
                client = "browser"
            elif ua:
                client = "other"
            else:
                client = "unknown"
            rec = {
                "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "method": self.command,
                "path": urllib.parse.urlparse(self.path).path,
                "status": status,
                "client": client,
                "auth_present": bool(self.headers.get("Authorization")),
            }
            fd = os.open(ACCESS_LOG_PATH,
                         os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, sort_keys=True) + "\n")
        except OSError:
            pass

    # ------------------------------------------------------------- plumbing
    def _base(self):
        if PUBLIC_BASE:
            return PUBLIC_BASE.rstrip("/")
        host = (self.headers.get("X-Forwarded-Host")
                or self.headers.get("Host") or "127.0.0.1").split(",")[0].strip()
        if not re.fullmatch(r"[A-Za-z0-9.\-:]+", host):
            host = "127.0.0.1"
        proto = (self.headers.get("X-Forwarded-Proto") or "").split(",")[0].strip()
        if proto not in ("http", "https"):
            proto = "https" if host not in ("127.0.0.1", "localhost") \
                and not host.startswith(("127.0.0.1:", "localhost:")) else "http"
        return "%s://%s" % (proto, host)

    def _reply(self, code, body=b"", ctype="application/json", headers=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if body and self.command != "HEAD":
            self.wfile.write(body)
        self._access_log(code)

    def _error(self, code, error, description=""):
        body = {"error": error}
        if description:
            body["error_description"] = description
        self._reply(code, body)

    def _read_body(self, limit=262144):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return None
        if length < 0 or length > limit:
            return None
        return self.rfile.read(length) if length else b""

    def _form(self):
        raw = self._read_body(65536)
        if raw is None:
            return None
        parsed = urllib.parse.parse_qs(raw.decode("utf-8", "replace"),
                                       keep_blank_values=True)
        return {k: v[0] for k, v in parsed.items()}

    def _challenge(self):
        base = self._base()
        return ('Bearer resource_metadata="%s/.well-known/'
                'oauth-protected-resource/mcp", scope="%s"' % (base, SCOPE))

    # ------------------------------------------------------------- metadata
    def _protected_resource(self):
        base = self._base()
        self._reply(200, {
            "resource": base + "/mcp",
            "authorization_servers": [base],
            "scopes_supported": [SCOPE],
            "bearer_methods_supported": ["header"],
            "resource_name": "Scrappy Office",
        }, headers={"Access-Control-Allow-Origin": "*"})

    def _as_metadata(self):
        base = self._base()
        self._reply(200, {
            "issuer": base,
            "authorization_endpoint": base + "/authorize",
            "token_endpoint": base + "/token",
            "registration_endpoint": base + "/register",
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "refresh_token",
                                      "client_credentials"],
            "code_challenge_methods_supported": ["S256"],
            "token_endpoint_auth_methods_supported": [
                "none", "client_secret_basic", "client_secret_post"],
            "scopes_supported": [SCOPE],
            "client_id_metadata_document_supported": True,
            "authorization_response_iss_parameter_supported": True,
        }, headers={"Access-Control-Allow-Origin": "*"})

    # ------------------------------------------------------------- clients
    def _client(self, state, client_id):
        """Return normalized client record or None."""
        if not client_id:
            return None
        pre = state.get("predefined_client", {})
        if client_id == pre.get("client_id"):
            return {"client_id": client_id, "kind": "predefined",
                    "redirect_uris": sorted(CHATGPT_REDIRECTS),
                    "auth_method": "client_secret_basic",
                    "secret_hash": pre.get("secret_hash", "")}
        rec = state.get("clients", {}).get(client_id)
        if isinstance(rec, dict):
            return {"client_id": client_id, "kind": "dynamic",
                    "redirect_uris": rec.get("redirect_uris", []),
                    "auth_method": rec.get("auth_method", "none"),
                    "secret_hash": rec.get("secret_hash", "")}
        doc = fetch_cimd(client_id)
        if doc:
            return {"client_id": client_id, "kind": "cimd",
                    "redirect_uris": doc.get("redirect_uris", []),
                    "auth_method": "none", "secret_hash": ""}
        return None

    def _register(self):
        raw = self._read_body(65536)
        if raw is None:
            return self._error(413, "invalid_request", "body too large")
        try:
            req = json.loads(raw.decode("utf-8")) if raw else {}
        except ValueError:
            return self._error(400, "invalid_client_metadata", "JSON required")
        redirects = req.get("redirect_uris") or []
        if (not isinstance(redirects, list) or not redirects
                or not all(isinstance(u, str) and valid_redirect(u)
                           for u in redirects)):
            return self._error(
                400, "invalid_redirect_uri",
                "only ChatGPT connector redirect URIs are accepted")
        auth_method = req.get("token_endpoint_auth_method") or "none"
        if auth_method not in ("none", "client_secret_basic",
                               "client_secret_post"):
            return self._error(400, "invalid_client_metadata",
                               "unsupported token_endpoint_auth_method")
        client_id = "scrappy-" + secrets.token_urlsafe(18)
        secret = ""
        with _lock:
            state = load_state()
            rec = {"redirect_uris": redirects, "auth_method": auth_method,
                   "created_at": _now(),
                   "client_name": str(req.get("client_name", ""))[:120]}
            if auth_method != "none":
                secret = secrets.token_urlsafe(32)
                rec["secret_hash"] = _sha(secret)
            state["clients"][client_id] = rec
            save_state(state)
        body = {"client_id": client_id, "client_id_issued_at": _now(),
                "redirect_uris": redirects,
                "grant_types": ["authorization_code", "refresh_token"],
                "response_types": ["code"],
                "token_endpoint_auth_method": auth_method,
                "scope": SCOPE}
        if secret:
            body["client_secret"] = secret
            body["client_secret_expires_at"] = 0
        self._reply(201, body)

    # ------------------------------------------------------------- authorize
    def _txn_sign(self, state, payload):
        raw = _b64url(json.dumps(payload, sort_keys=True,
                                 separators=(",", ":")).encode())
        sig = hmac.new(state["server_secret"].encode(), raw.encode(),
                       hashlib.sha256).hexdigest()
        return raw + "." + sig

    def _txn_verify(self, state, token):
        try:
            raw, sig = token.rsplit(".", 1)
            expect = hmac.new(state["server_secret"].encode(), raw.encode(),
                              hashlib.sha256).hexdigest()
            if not hmac.compare_digest(sig, expect):
                return None
            payload = json.loads(base64.urlsafe_b64decode(
                raw + "=" * (-len(raw) % 4)).decode())
        except (ValueError, UnicodeDecodeError):
            return None
        if not isinstance(payload, dict) or payload.get("exp", 0) < _now():
            return None
        return payload

    def _redirect_error(self, redirect_uri, error, state_param, description=""):
        q = {"error": error, "iss": self._base()}
        if description:
            q["error_description"] = description
        if state_param:
            q["state"] = state_param
        sep = "&" if "?" in redirect_uri else "?"
        self._reply(302, b"", headers={
            "Location": redirect_uri + sep + urllib.parse.urlencode(q)})

    def _authorize_params(self, params):
        """Validate; return (client, error_tuple_or_None)."""
        with _lock:
            state = load_state()
            client = self._client(state, params.get("client_id", ""))
        if not client:
            return None, (400, "invalid_client", "unknown client_id")
        redirect_uri = params.get("redirect_uri", "")
        if redirect_uri not in client["redirect_uris"]:
            return None, (400, "invalid_request", "redirect_uri mismatch")
        return client, None

    def _authorize_get(self, params):
        client, err = self._authorize_params(params)
        if err:
            return self._error(*err)
        redirect_uri = params["redirect_uri"]
        state_param = params.get("state", "")
        resource = params.get("resource", "")
        if params.get("response_type") != "code":
            return self._redirect_error(redirect_uri, "unsupported_response_type",
                                        state_param)
        if (params.get("code_challenge_method") != "S256"
                or not params.get("code_challenge")):
            return self._redirect_error(redirect_uri, "invalid_request",
                                        state_param, "PKCE S256 required")
        if resource and resource not in (self._base() + "/mcp", self._base()):
            return self._redirect_error(redirect_uri, "invalid_target",
                                        state_param, "unknown resource")
        scope = params.get("scope", SCOPE)
        if scope and set(scope.split()) - {SCOPE}:
            return self._redirect_error(redirect_uri, "invalid_scope",
                                        state_param)
        payload = {
            "client_id": client["client_id"], "redirect_uri": redirect_uri,
            "code_challenge": params["code_challenge"],
            "resource": self._base() + "/mcp", "scope": SCOPE,
            "state": state_param, "exp": _now() + TXN_TTL,
            "nonce": secrets.token_urlsafe(12),
        }
        with _lock:
            state = load_state()
            txn = self._txn_sign(state, payload)
            save_state(state)
        pin_label = ("Boss's Office PIN" if os.path.exists(AUTH_PATH)
                     else "one-time approval code from hog "
                          "(.oauth-approval-code.txt)")
        page = """<!doctype html><meta name=viewport
content="width=device-width,initial-scale=1"><title>Scrappy Office</title>
<style>body{font-family:system-ui;background:#0d2b2e;color:#f3ead8;
display:grid;place-items:center;min-height:100vh;margin:0}
.card{background:#14383c;border:1px solid #d9a441;border-radius:16px;
padding:28px;max-width:380px;width:90%%}input{width:100%%;padding:12px;
font-size:18px;border-radius:8px;border:1px solid #888;box-sizing:border-box}
button{width:100%%;padding:12px;margin-top:14px;font-size:17px;border:0;
border-radius:8px;background:#d9a441;color:#17202a;font-weight:700}
small{opacity:.8}</style><div class=card>
<h2>Scrappy Office</h2><p>ChatGPT is asking to enter as <b>Chat</b> —
his desk, locker, balance, and tools. Approve only if you just started
this connector setup.</p>
<form method=post action=/authorize>
<input type=hidden name=txn value="%s">
<label>%s</label>
<input type=password name=pin autocomplete=current-password autofocus>
<button type=submit>Approve Chat</button></form>
<small>Access expires in 1 hour; refresh lasts 30 days. The office
token never leaves hog.</small></div>""" % (
            html.escape(txn, quote=True), html.escape(pin_label))
        self._reply(200, page, "text/html; charset=utf-8",
                    {"Content-Security-Policy":
                     "default-src 'none'; style-src 'unsafe-inline'; "
                     "form-action 'self'"})

    def _authorize_post(self):
        form = self._form()
        if form is None:
            return self._error(413, "invalid_request", "body too large")
        ip = self.client_address[0] if self.client_address else "?"
        now = _now()
        with _lock:
            fails = [t for t in _pin_failures.get(ip, []) if now - t < 900]
            _pin_failures[ip] = fails
            if len(fails) >= 8:
                return self._error(429, "temporarily_unavailable",
                                   "too many approval attempts; wait 15 minutes")
            state = load_state()
            payload = self._txn_verify(state, form.get("txn", ""))
            if not payload:
                return self._error(400, "invalid_request",
                                   "approval expired; restart connector setup")
            if not check_pin(form.get("pin", "")):
                fails.append(now)
                return self._reply(
                    401, "<!doctype html><title>Scrappy Office</title>"
                         "<p>Wrong PIN/code. Go back and try again.</p>",
                    "text/html; charset=utf-8")
            _pin_failures.pop(ip, None)
            rotate_approval_code()
            code = secrets.token_urlsafe(32)
            state["codes"][_sha(code)] = {
                "client_id": payload["client_id"],
                "redirect_uri": payload["redirect_uri"],
                "code_challenge": payload["code_challenge"],
                "resource": payload["resource"], "scope": payload["scope"],
                "expires_at": now + CODE_TTL,
            }
            save_state(state)
        q = {"code": code, "iss": self._base()}
        if payload.get("state"):
            q["state"] = payload["state"]
        sep = "&" if "?" in payload["redirect_uri"] else "?"
        self._reply(302, b"", headers={
            "Location": payload["redirect_uri"] + sep
                        + urllib.parse.urlencode(q)})

    # ------------------------------------------------------------- token
    def _client_auth(self, state, form):
        """Return (client, error) honoring none/basic/post."""
        client_id = form.get("client_id", "")
        secret = form.get("client_secret", "")
        auth = self.headers.get("Authorization", "")
        if auth.lower().startswith("basic "):
            try:
                decoded = base64.b64decode(auth[6:]).decode()
                basic_id, _, basic_secret = decoded.partition(":")
                client_id = urllib.parse.unquote(basic_id)
                secret = urllib.parse.unquote(basic_secret)
            except (ValueError, UnicodeDecodeError):
                return None, (401, "invalid_client", "bad client auth")
        client = self._client(state, client_id)
        if not client:
            return None, (401, "invalid_client", "unknown client")
        if client["auth_method"] == "none":
            return client, None
        if not secret or not hmac.compare_digest(_sha(secret),
                                                 client["secret_hash"]):
            return None, (401, "invalid_client", "bad client secret")
        return client, None

    def _issue_tokens(self, state, client_id, resource, scope,
                      with_refresh=True):
        access = secrets.token_urlsafe(32)
        state["access_tokens"][_sha(access)] = {
            "client_id": client_id, "resource": resource, "scope": scope,
            "identity": "chat", "expires_at": _now() + ACCESS_TTL}
        body = {"access_token": access, "token_type": "Bearer",
                "expires_in": ACCESS_TTL, "scope": scope}
        if with_refresh:
            refresh = secrets.token_urlsafe(40)
            state["refresh_tokens"][_sha(refresh)] = {
                "client_id": client_id, "resource": resource, "scope": scope,
                "identity": "chat", "expires_at": _now() + REFRESH_TTL}
            body["refresh_token"] = refresh
        return body

    def _token(self):
        form = self._form()
        if form is None:
            return self._error(413, "invalid_request", "body too large")
        grant = form.get("grant_type", "")
        resource = form.get("resource", "")
        with _lock:
            state = load_state()
            client, err = self._client_auth(state, form)
            if err:
                return self._error(*err)
            if resource and resource not in (self._base() + "/mcp",
                                             self._base()):
                return self._error(400, "invalid_target", "unknown resource")
            resource = self._base() + "/mcp"
            if grant == "authorization_code":
                code_hash = _sha(form.get("code", ""))
                rec = state["codes"].pop(code_hash, None)
                if not rec or rec.get("expires_at", 0) < _now():
                    save_state(state)
                    return self._error(400, "invalid_grant",
                                       "code expired or already used")
                if (rec["client_id"] != client["client_id"]
                        or rec["redirect_uri"] != form.get("redirect_uri", "")):
                    save_state(state)
                    return self._error(400, "invalid_grant",
                                       "code was issued to another client")
                verifier = form.get("code_verifier", "")
                challenge = _b64url(hashlib.sha256(
                    verifier.encode()).digest())
                if not verifier or not hmac.compare_digest(
                        challenge, rec["code_challenge"]):
                    save_state(state)
                    return self._error(400, "invalid_grant",
                                       "PKCE verification failed")
                body = self._issue_tokens(state, client["client_id"],
                                          resource, rec.get("scope", SCOPE))
            elif grant == "refresh_token":
                old_hash = _sha(form.get("refresh_token", ""))
                rec = state["refresh_tokens"].pop(old_hash, None)
                if (not rec or rec.get("expires_at", 0) < _now()
                        or rec["client_id"] != client["client_id"]):
                    save_state(state)
                    return self._error(400, "invalid_grant",
                                       "refresh token expired or revoked")
                body = self._issue_tokens(state, client["client_id"],
                                          resource, rec.get("scope", SCOPE))
            elif grant == "client_credentials":
                # Manual-form fallback only: confidential predefined client.
                if client["kind"] != "predefined":
                    return self._error(
                        400, "unsupported_grant_type",
                        "client_credentials is only for the predefined client")
                body = self._issue_tokens(state, client["client_id"],
                                          resource, SCOPE, with_refresh=False)
            else:
                return self._error(400, "unsupported_grant_type", grant)
            save_state(state)
        self._reply(200, body)

    # ------------------------------------------------------------- MCP
    def _mcp_authorized(self):
        auth = self.headers.get("Authorization", "")
        bearer = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
        office = office_token()
        if not office:
            return False, ""
        authorized = bool(bearer) and hmac.compare_digest(bearer, office)
        if bearer and not authorized:
            with _lock:
                state = load_state()
                rec = state["access_tokens"].get(_sha(bearer))
                authorized = bool(
                    rec and rec.get("expires_at", 0) > _now()
                    and rec.get("identity") == "chat"
                    and rec.get("resource") in (self._base() + "/mcp",
                                                self._base()))
                save_state(state)
        return authorized, office

    def _mcp(self):
        raw = self._read_body()
        if raw is None:
            return self._error(413, "invalid_request", "body too large")
        authorized, office = self._mcp_authorized()
        if not office:
            return self._error(503, "temporarily_unavailable",
                               "office identity is not configured on hog")
        if not authorized:
            return self._reply(
                401, {"error": "invalid_token",
                      "error_description": "OAuth access token required"},
                headers={"WWW-Authenticate": self._challenge()})
        u = urllib.parse.urlparse(STICK)
        headers = {h: self.headers[h] for h in FORWARD_HEADERS
                   if self.headers.get(h)}
        headers["Authorization"] = "Bearer " + office
        try:
            conn = http.client.HTTPConnection(u.hostname, u.port or 80,
                                              timeout=30)
            conn.request("POST", "/mcp", body=raw, headers=headers)
            resp = conn.getresponse()
            data = resp.read()
            ctype = resp.getheader("Content-Type") or "application/json"
            extra = {}
            for name in ("Mcp-Session-Id", "MCP-Protocol-Version"):
                if resp.getheader(name):
                    extra[name] = resp.getheader(name)
            status = resp.status
            conn.close()
        except OSError:
            return self._error(502, "temporarily_unavailable",
                               "office unreachable")
        self._reply(status, data, ctype, extra)

    # ------------------------------------------------------------- routing
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if path in ("/.well-known/oauth-protected-resource",
                    "/.well-known/oauth-protected-resource/mcp"):
            return self._protected_resource()
        if path in ("/.well-known/oauth-authorization-server",
                    "/.well-known/openid-configuration"):
            return self._as_metadata()
        if path == "/authorize":
            params = {k: v[0] for k, v in urllib.parse.parse_qs(
                parsed.query, keep_blank_values=True).items()}
            return self._authorize_get(params)
        if path == "/mcp":
            authorized, _office = self._mcp_authorized()
            if authorized:
                # No server-initiated SSE stream; POST is the transport.
                # Returning 401 here would make a valid OAuth token look
                # rejected to clients probing GET /mcp.
                return self._reply(
                    405, {"error": "method_not_allowed",
                          "error_description": "POST /mcp only"},
                    headers={"Allow": "POST"})
            return self._reply(
                401, {"error": "invalid_token"},
                headers={"WWW-Authenticate": self._challenge()})
        self._error(404, "not_found")

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/mcp":
            return self._mcp()
        if path == "/authorize":
            return self._authorize_post()
        if path == "/token":
            return self._token()
        if path == "/register":
            return self._register()
        self._error(404, "not_found")

    def do_OPTIONS(self):
        path = urllib.parse.urlparse(self.path).path
        if path.startswith("/.well-known/"):
            return self._reply(204, b"", headers={
                "Access-Control-Allow-Origin": "*",
                "Access-Control-Allow-Methods": "GET, OPTIONS",
                "Access-Control-Allow-Headers": "Authorization, Content-Type"})
        self._error(404, "not_found")

    do_PUT = do_DELETE = do_PATCH = do_HEAD = lambda self: self._error(
        404, "not_found")


def main():
    global STICK, SECRETS_PATH, AUTH_PATH, STATE_PATH, APPROVAL_CODE_PATH
    global PUBLIC_BASE, ACCESS_LOG_PATH
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8773)
    ap.add_argument("--stick", default=STICK)
    ap.add_argument("--secrets", default=SECRETS_PATH)
    ap.add_argument("--auth", default=AUTH_PATH)
    ap.add_argument("--state", default=STATE_PATH)
    ap.add_argument("--access-log", default=ACCESS_LOG_PATH)
    ap.add_argument("--approval-code", default=APPROVAL_CODE_PATH)
    ap.add_argument("--public-base", default=os.environ.get(
        "SCRAPPY_PUBLIC_BASE", ""))
    ap.add_argument("--init-predefined-secret", action="store_true",
                    help="generate predefined client secret into the Boss's "
                         "Office secrets store (chat.oauth_client_secret) "
                         "if unset; never prints it")
    a = ap.parse_args()
    STICK, SECRETS_PATH, AUTH_PATH = a.stick, a.secrets, a.auth
    STATE_PATH, APPROVAL_CODE_PATH = a.state, a.approval_code
    ACCESS_LOG_PATH = a.access_log
    PUBLIC_BASE = a.public_base
    with _lock:
        state = load_state()
        if a.init_predefined_secret and not state["predefined_client"].get(
                "secret_set"):
            secret = secrets.token_urlsafe(32)
            state["predefined_client"]["secret_hash"] = _sha(secret)
            state["predefined_client"]["secret_set"] = True
            store = _read_json(SECRETS_PATH, {})
            if not isinstance(store, dict):
                store = {}
            store.setdefault("chat", {})["oauth_client_secret"] = secret
            _write_private(SECRETS_PATH, store)
        save_state(state)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    print("oauth+mcp proxy 127.0.0.1:%d -> %s/mcp" % (a.port, STICK),
          flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
