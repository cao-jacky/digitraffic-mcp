"""Server entry point: builds the MCP server from the enabled domains and serves it.

Environment:
  DIGITRAFFIC_DOMAINS   comma-separated domains to enable (default "road")
  DIGITRAFFIC_USER      value of the Digitraffic-User header (default "digitraffic-mcp");
                        name the app, never a person
  MCP_TRANSPORT         "http" (default) or "stdio"
  MCP_HTTP_HOST / MCP_HTTP_PORT   bind address (default 0.0.0.0:8000)
  MCP_AUTH_TOKEN        bearer token required on /mcp in http mode (>= 32 chars)
  MCP_ALLOW_NO_AUTH     set to 1 to run http without a token (local testing only)
  MCP_ALLOWED_HOSTS     comma-separated Host headers to accept (DNS-rebinding protection)
"""

from __future__ import annotations

import contextlib
import hmac
import logging
import os
import sys
from collections.abc import AsyncIterator
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from starlette.requests import Request
from starlette.responses import JSONResponse

from . import ATTRIBUTION, __version__
from .client import DigitrafficClient
from .domains import DOMAINS

log = logging.getLogger("digitraffic_mcp")


def enabled_domains() -> list[str]:
    raw = os.environ.get("DIGITRAFFIC_DOMAINS", "road")
    names = [d.strip().lower() for d in raw.split(",") if d.strip()]
    unknown = [d for d in names if d not in DOMAINS]
    if unknown:
        raise SystemExit(f"Unknown DIGITRAFFIC_DOMAINS: {', '.join(unknown)}. Available: {', '.join(DOMAINS)}")
    return names


def build_server(client: DigitrafficClient, domains: list[str]) -> MCPServer:
    instructions = "\n\n".join(
        [f"Finnish traffic open data from Fintraffic's Digitraffic. {ATTRIBUTION}."]
        + [DOMAINS[d].INSTRUCTIONS for d in domains]
    )
    server = MCPServer(
        name="digitraffic",
        title="Digitraffic (Fintraffic)",
        instructions=instructions,
        version=__version__,
        website_url="https://www.digitraffic.fi/en/",
    )
    for d in domains:
        DOMAINS[d].register(server, client)

    @server.custom_route("/health", methods=["GET"], include_in_schema=False)
    async def health(_: Request) -> JSONResponse:
        return JSONResponse({"status": "ok", "domains": domains, "version": __version__})

    return server


class BearerAuth:
    """Pure ASGI middleware: requires 'Authorization: Bearer <token>' on everything except /health."""

    def __init__(self, app: Any, token: str) -> None:
        self.app = app
        self.expected = f"Bearer {token}".encode()

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http" or scope.get("path") == "/health":
            await self.app(scope, receive, send)
            return
        supplied = b""
        for k, v in scope.get("headers") or []:
            if k == b"authorization":
                supplied = v
                break
        if not hmac.compare_digest(supplied, self.expected):
            resp = JSONResponse({"error": "unauthorized"}, status_code=401)
            await resp(scope, receive, send)
            return
        await self.app(scope, receive, send)


def main() -> None:
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s %(message)s")
    domains = enabled_domains()
    user = os.environ.get("DIGITRAFFIC_USER", "digitraffic-mcp")
    client = DigitrafficClient(user_agent=user)
    server = build_server(client, domains)
    transport = os.environ.get("MCP_TRANSPORT", "http").lower()

    if transport == "stdio":
        server.run("stdio")
        return
    if transport != "http":
        raise SystemExit("MCP_TRANSPORT must be 'http' or 'stdio'.")

    token = os.environ.get("MCP_AUTH_TOKEN", "")
    allow_no_auth = os.environ.get("MCP_ALLOW_NO_AUTH") == "1"
    if len(token) < 32 and not allow_no_auth:
        raise SystemExit("MCP_AUTH_TOKEN must be at least 32 characters (or set MCP_ALLOW_NO_AUTH=1 for local testing).")

    host = os.environ.get("MCP_HTTP_HOST", "0.0.0.0")
    port = int(os.environ.get("MCP_HTTP_PORT", "8000"))
    allowed_hosts = [
        h.strip()
        for h in os.environ.get("MCP_ALLOWED_HOSTS", "digitraffic-mcp:*,localhost:*,127.0.0.1:*").split(",")
        if h.strip()
    ]
    security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=allowed_hosts,
        allowed_origins=[],  # no browsers: any Origin header is refused
    )
    app: Any = server.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        transport_security=security,
        host=host,
    )
    if token:
        app = BearerAuth(app, token)

    import uvicorn

    log.info("Digitraffic MCP %s serving domains %s on %s:%s/mcp", __version__, domains, host, port)
    uvicorn.run(app, host=host, port=port, proxy_headers=False, server_header=False, log_level="info")


if __name__ == "__main__":
    sys.exit(main())
