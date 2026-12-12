"""The HTTP layer: bearer auth, health, DNS-rebinding protection."""

from __future__ import annotations

import httpx
from mcp.server.transport_security import TransportSecuritySettings

from digitraffic_mcp.client import DigitrafficClient
from digitraffic_mcp.server import BearerAuth, build_server

TOKEN = "t" * 40
INIT = {
    "jsonrpc": "2.0", "id": 1, "method": "initialize",
    "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "0"}},
}
HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


def make_app():
    server = build_server(DigitrafficClient(user_agent="t"), ["road"])
    app = server.streamable_http_app(
        stateless_http=True, json_response=True, host="0.0.0.0",
        transport_security=TransportSecuritySettings(allowed_hosts=["digitraffic-mcp:*"], allowed_origins=[]),
    )
    return server, BearerAuth(app, TOKEN)


async def _run(fn):
    server, app = make_app()
    async with server.session_manager.run():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://digitraffic-mcp:8000") as c:
            return await fn(c)


async def test_health_needs_no_token():
    r = await _run(lambda c: c.get("/health"))
    assert r.status_code == 200 and r.json()["domains"] == ["road"]


async def test_mcp_requires_token():
    r = await _run(lambda c: c.post("/mcp", json=INIT, headers=HEADERS))
    assert r.status_code == 401
    r = await _run(lambda c: c.post("/mcp", json=INIT, headers={**HEADERS, "Authorization": "Bearer wrong"}))
    assert r.status_code == 401


async def test_mcp_initialize_with_token():
    r = await _run(lambda c: c.post("/mcp", json=INIT, headers={**HEADERS, "Authorization": f"Bearer {TOKEN}"}))
    assert r.status_code == 200, r.text
    assert r.json()["result"]["serverInfo"]["name"] == "digitraffic"


async def test_browser_origin_refused():
    hdrs = {**HEADERS, "Authorization": f"Bearer {TOKEN}", "Origin": "https://evil.example"}
    r = await _run(lambda c: c.post("/mcp", json=INIT, headers=hdrs))
    assert r.status_code in (400, 403)
