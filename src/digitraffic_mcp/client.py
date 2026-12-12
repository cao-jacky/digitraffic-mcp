"""Shared HTTP client for all Digitraffic domains (road now; rail and marine later).

Digitraffic rules (https://www.digitraffic.fi/en/support/instructions):
- send a Digitraffic-User header naming the application (no personal details),
- send Accept-Encoding: gzip (mandatory, otherwise 406),
- most responses are cached upstream for about a minute, so polling faster is pointless.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Any

import httpx
from mcp.server.mcpserver.exceptions import ToolError

from . import __version__

log = logging.getLogger(__name__)

# One base URL per Digitraffic domain. Add a domain package under domains/ to use the others.
BASE_URLS: dict[str, str] = {
    "road": "https://tie.digitraffic.fi",
    "rail": "https://rata.digitraffic.fi",
    "marine": "https://meri.digitraffic.fi",
}

# Weather camera images live on their own host.
WEATHERCAM_IMAGE_BASE = "https://weathercam.digitraffic.fi"

# Cache lifetimes, in seconds.
TTL_LIVE = 60  # live measurements and messages (upstream caches ~60 s anyway)
TTL_FORECAST = 300
TTL_METADATA = 6 * 3600  # station lists, forecast-section geometry


class DigitrafficError(ToolError):
    """Digitraffic returned an error or could not be reached. Shown to the model as a tool error."""


@dataclass
class _CacheEntry:
    expires: float
    value: Any


class DigitrafficClient:
    def __init__(
        self,
        user_agent: str,
        timeout: float = 20.0,
        transport: httpx.AsyncBaseTransport | None = None,
        base_urls: dict[str, str] | None = None,
    ) -> None:
        self.base_urls = dict(base_urls or BASE_URLS)
        self._http = httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=True,
            transport=transport,
            headers={
                "Digitraffic-User": user_agent,
                "User-Agent": f"{user_agent} digitraffic-mcp/{__version__}",
                "Accept-Encoding": "gzip",
                "Accept": "application/json",
            },
        )
        self._cache: dict[str, _CacheEntry] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    async def aclose(self) -> None:
        await self._http.aclose()

    def _url(self, domain: str, path: str) -> str:
        try:
            base = self.base_urls[domain]
        except KeyError as exc:  # programming error
            raise ValueError(f"Unknown Digitraffic domain {domain!r}") from exc
        return base + path

    async def get_json(
        self,
        domain: str,
        path: str,
        params: dict[str, Any] | None = None,
        ttl: float = TTL_LIVE,
    ) -> Any:
        """GET a JSON document, with a small in-memory TTL cache shared by all sessions."""
        clean = {k: v for k, v in (params or {}).items() if v is not None}
        url = self._url(domain, path)
        key = url + "?" + "&".join(f"{k}={clean[k]}" for k in sorted(clean))

        entry = self._cache.get(key)
        if entry and entry.expires > time.monotonic():
            return entry.value

        lock = self._locks.setdefault(key, asyncio.Lock())
        async with lock:
            entry = self._cache.get(key)
            if entry and entry.expires > time.monotonic():
                return entry.value
            value = await self._fetch_json(url, clean)
            self._cache[key] = _CacheEntry(time.monotonic() + ttl, value)
            self._prune()
            return value

    async def _fetch_json(self, url: str, params: dict[str, Any]) -> Any:
        try:
            resp = await self._http.get(url, params=params)
        except httpx.HTTPError as exc:
            raise DigitrafficError(f"Could not reach Digitraffic ({type(exc).__name__}).") from exc
        if resp.status_code == 404:
            raise DigitrafficError("Not found. Check the id.")
        if resp.status_code == 429:
            raise DigitrafficError("Digitraffic rate limit reached. Try again in a minute.")
        if resp.status_code >= 400:
            raise DigitrafficError(f"Digitraffic returned HTTP {resp.status_code}.")
        try:
            return resp.json()
        except ValueError as exc:
            raise DigitrafficError("Digitraffic returned something that is not JSON.") from exc

    async def get_bytes(self, url: str, max_bytes: int = 5_000_000) -> tuple[bytes, str]:
        """Fetch a binary resource (weather camera image). Not cached."""
        try:
            resp = await self._http.get(url, headers={"Accept": "image/*"})
        except httpx.HTTPError as exc:
            raise DigitrafficError(f"Could not fetch the image ({type(exc).__name__}).") from exc
        if resp.status_code == 404:
            raise DigitrafficError("No image for that camera preset.")
        if resp.status_code >= 400:
            raise DigitrafficError(f"Image request returned HTTP {resp.status_code}.")
        if len(resp.content) > max_bytes:
            raise DigitrafficError("Image is unexpectedly large; refusing it.")
        return resp.content, resp.headers.get("content-type", "image/jpeg")

    def _prune(self) -> None:
        if len(self._cache) < 512:
            return
        now = time.monotonic()
        for k in [k for k, e in self._cache.items() if e.expires <= now]:
            self._cache.pop(k, None)
            self._locks.pop(k, None)
