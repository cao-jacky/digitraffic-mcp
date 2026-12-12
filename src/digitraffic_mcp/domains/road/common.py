"""Helpers shared by the road tools."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

DOMAIN = "road"

READ_ONLY = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=True,
)

_ROAD_PREFIX = re.compile(r"^(?:vt|kt|st|mt|yt|tie)?\s*(\d{1,5})(?:[_\s]|$)", re.IGNORECASE)


def fold(text: str | None) -> str:
    """Lower-case, strip accents and turn separators into spaces, for forgiving matching."""
    if not text:
        return ""
    t = unicodedata.normalize("NFKD", text)
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[_\-,./]+", " ", t).lower().strip()


def road_from_name(name: str | None) -> int | None:
    """'vt1_Espoo_Nupuri' -> 1, 'kt51_Inkoo' -> 51."""
    if not name:
        return None
    m = _ROAD_PREFIX.match(name)
    return int(m.group(1)) if m else None


def matches_query(query: str | None, *fields: Any) -> bool:
    """True when every word of the query appears somewhere in the fields."""
    if not query:
        return True
    hay = " ".join(fold(str(f)) for f in fields if f)
    return all(word in hay for word in fold(query).split())


def lonlat(feature: dict[str, Any]) -> tuple[float | None, float | None]:
    coords = (feature.get("geometry") or {}).get("coordinates") or []
    if len(coords) >= 2:
        return float(coords[0]), float(coords[1])
    return None, None


def round_or_none(value: Any, digits: int = 1) -> Any:
    if isinstance(value, float):
        return round(value, digits)
    return value


def check_coords(lat: float | None, lon: float | None) -> None:
    if (lat is None) != (lon is None):
        raise ToolError("Give both lat and lon, or neither.")
    if lat is not None and not (55 <= lat <= 72 and 15 <= lon <= 35):
        raise ToolError("Coordinates should be in or near Finland (lat 55-72, lon 15-35).")
