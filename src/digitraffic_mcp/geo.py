"""Small geometry helpers shared by all domains. Coordinates are WGS84 [lon, lat]."""

from __future__ import annotations

import math
from collections.abc import Iterator
from typing import Any

EARTH_RADIUS_KM = 6371.0088


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def iter_points(geometry: dict[str, Any] | None) -> Iterator[tuple[float, float]]:
    """Yield (lon, lat) for every vertex of a GeoJSON geometry, whatever its type."""
    if not geometry:
        return
    if geometry.get("type") == "GeometryCollection":
        for g in geometry.get("geometries") or []:
            yield from iter_points(g)
        return

    def walk(c: Any) -> Iterator[tuple[float, float]]:
        if isinstance(c, (list, tuple)) and c and isinstance(c[0], (int, float)):
            if len(c) >= 2:
                yield float(c[0]), float(c[1])
        elif isinstance(c, (list, tuple)):
            for item in c:
                yield from walk(item)

    yield from walk(geometry.get("coordinates"))


def min_distance_km(geometry: dict[str, Any] | None, lat: float, lon: float) -> float | None:
    """Distance from a point to the nearest vertex of a geometry (good enough at road scale)."""
    best: float | None = None
    for plon, plat in iter_points(geometry):
        d = haversine_km(lat, lon, plat, plon)
        if best is None or d < best:
            best = d
    return best


def first_point(geometry: dict[str, Any] | None) -> tuple[float, float] | None:
    for p in iter_points(geometry):
        return p
    return None


def bbox_around(lat: float, lon: float, radius_km: float) -> dict[str, float]:
    """Bounding box (xMin/yMin/xMax/yMax, as Digitraffic names them) around a point."""
    dlat = radius_km / 111.0
    dlon = radius_km / (111.0 * max(math.cos(math.radians(lat)), 0.01))
    return {
        "xMin": round(lon - dlon, 5),
        "yMin": round(lat - dlat, 5),
        "xMax": round(lon + dlon, 5),
        "yMax": round(lat + dlat, 5),
    }
