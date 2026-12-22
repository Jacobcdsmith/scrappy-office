# Glama release build spec

Scrappy Office itself runs on a Fire TV Stick on the operator's LAN. It
cannot run in Glama's container, and this spec does not pretend
otherwise. What Glama builds and introspects is the gateway in stdio
mode (`gateway/gateway.py --stdio`, Python stdlib only): the real
LAN-side component a user runs next to their own Stick. `initialize`
and `tools/list` (38 `office_*` tools) answer with no Stick reachable;
tool calls forward to `OFFICE_URL` and error honestly when the room is
dark. Never port-forward the Stick (8770) — see SECURITY.md.

Listing: https://glama.ai/mcp/servers/Jacobcdsmith/scrappy-office
Admin:   https://glama.ai/mcp/servers/Jacobcdsmith/scrappy-office/admin/dockerfile

Glama generates its own Dockerfile from the admin build-spec form; the
repo `Dockerfile` is for local runs. Enter:

| Field | Value |
| --- | --- |
| Python version | 3.12 |
| Node.js version | form default (unused) |
| Build steps | `["uv venv"]` |
| CMD arguments | `["mcp-proxy", "--", ".venv/bin/python", "gateway/gateway.py", "--stdio"]` |
| Pinned commit SHA | empty (latest synced commit) |

If the form's generated-Dockerfile preview already wraps CMD arguments
in `mcp-proxy --`, drop that prefix from the field so it is not doubled.

Environment variables schema:

```json
{
  "type": "object",
  "properties": {
    "OFFICE_URL": {
      "type": "string",
      "description": "URL of your own Scrappy Office Stick on your LAN, e.g. http://192.168.1.100:8770. Never port-forward the Stick."
    },
    "OFFICE_AGENT": {
      "type": "string",
      "description": "Agent id this process acts as (e.g. chat, muse, gemini). One process per agent; tool arguments never carry an agent id."
    },
    "OFFICE_AGENT_TOKEN": {
      "type": "string",
      "description": "Optional: that agent's Stick token, forwarded as X-Agent-Token. Only needed once the agent has a token minted on the Stick."
    }
  },
  "required": ["OFFICE_URL", "OFFICE_AGENT"]
}
```

Placeholder parameters (used for Glama's build/introspection test; no
real Stick, no real token):

```json
{"OFFICE_URL": "http://192.168.1.100:8770", "OFFICE_AGENT": "chat"}
```

Then: **Deploy** (build test must start and answer introspection),
then **Make Release**, version it with the repo release, publish.

Local equivalent, no Docker needed:

```bash
cd gateway
python3 tests/stdio_test.py
OFFICE_URL=http://127.0.0.1:9 OFFICE_AGENT=chat python3 gateway.py --stdio
# send: {"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18"}}
# then: {"jsonrpc":"2.0","id":2,"method":"tools/list"}
```
