# Scrappy Office gateway, stdio transport.
#
# The office itself runs on a Fire TV Stick on your LAN — it is not in
# this image and cannot be. This container is the LAN-side gateway a
# local MCP client launches: it answers MCP introspection on its own
# and forwards tool calls to your Stick at OFFICE_URL. Run it on a host
# that can reach the Stick; never port-forward the Stick (8770).
#
#   docker build -t scrappy-office-gateway .
#   docker run -i --rm \
#     -e OFFICE_URL=http://192.168.1.100:8770 \
#     -e OFFICE_AGENT=chat \
#     scrappy-office-gateway
#
# Optional: -e OFFICE_AGENT_TOKEN=<agent's Stick token> once that agent
# has a token minted on the Stick. See GLAMA.md for Glama's build spec
# (Glama generates its own Dockerfile from its admin form).
FROM python:3.12-slim
WORKDIR /app
COPY gateway/gateway.py /app/gateway.py
# Placeholder defaults so introspection (initialize / tools/list) works
# out of the box; override both for real use. OFFICE_AGENT is whose
# body this process drives — one container per agent.
ENV OFFICE_URL=http://192.168.1.100:8770 \
    OFFICE_AGENT=chat \
    PYTHONUNBUFFERED=1
CMD ["python3", "/app/gateway.py", "--stdio"]
