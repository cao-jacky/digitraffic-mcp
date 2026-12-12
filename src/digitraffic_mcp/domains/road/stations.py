"""Finding road weather stations, weather cameras and traffic measurement (TMS) stations."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from ...client import TTL_METADATA, DigitrafficClient
from ...geo import haversine_km
from .common import DOMAIN, READ_ONLY, check_coords, lonlat, matches_query, road_from_name

StationKind = Literal["weather", "camera", "tms"]

STATION_LIST_PATHS: dict[str, str] = {
    "weather": "/api/weather/v2/stations",
    "camera": "/api/weathercam/v1/stations",
    "tms": "/api/tms/v1/stations",
}

INACTIVE_STATUSES = {"REMOVED_TEMPORARILY", "REMOVED_PERMANENTLY"}


async def load_stations(client: DigitrafficClient, kind: str) -> list[dict[str, Any]]:
    """Station list for one kind, flattened. Cached for hours (it rarely changes)."""
    data = await client.get_json(DOMAIN, STATION_LIST_PATHS[kind], ttl=TTL_METADATA)
    out = []
    for f in data.get("features") or []:
        p = f.get("properties") or {}
        lon, lat = lonlat(f)
        item: dict[str, Any] = {
            "id": p.get("id", f.get("id")),
            "name": p.get("name"),
            "road": road_from_name(p.get("name")),
            "lat": lat,
            "lon": lon,
            "status": p.get("collectionStatus"),
        }
        if kind == "camera":
            item["presets"] = [pr.get("id") for pr in p.get("presets") or [] if pr.get("inCollection", True)]
        if kind == "tms" and p.get("tmsNumber") is not None:
            item["tmsNumber"] = p.get("tmsNumber")
        out.append(item)
    return out


async def search_stations(
    client: DigitrafficClient,
    kind: str,
    query: str | None = None,
    road: int | None = None,
    lat: float | None = None,
    lon: float | None = None,
    radius_km: float | None = None,
    include_inactive: bool = False,
    limit: int = 10,
) -> list[dict[str, Any]]:
    check_coords(lat, lon)
    rows = []
    for s in await load_stations(client, kind):
        if not include_inactive and s.get("status") in INACTIVE_STATUSES:
            continue
        if road is not None and s.get("road") != road:
            continue
        if not matches_query(query, s.get("name"), s.get("id")):
            continue
        if lat is not None and s.get("lat") is not None:
            d = haversine_km(lat, lon, s["lat"], s["lon"])
            if radius_km is not None and d > radius_km:
                continue
            s = {**s, "distance_km": round(d, 1)}
        elif lat is not None:
            continue
        rows.append(s)
    if lat is not None:
        rows.sort(key=lambda r: r["distance_km"])
    else:
        rows.sort(key=lambda r: (r.get("road") or 99999, str(r.get("name"))))
    return rows[: max(1, min(limit, 100))]


def register(server: MCPServer, client: DigitrafficClient) -> None:
    @server.tool(name="road_find_stations", annotations=READ_ONLY)
    async def road_find_stations(
        kind: Annotated[
            StationKind,
            Field(description="weather = road weather stations, camera = weather cameras, tms = traffic measurement (flow/speed) stations"),
        ],
        query: Annotated[
            str | None,
            Field(description="Words to match in the station name, usually a municipality or place, e.g. 'Espoo', 'Tampere Lakalaiva'"),
        ] = None,
        road: Annotated[int | None, Field(description="Road number, e.g. 1 for vt1 (E18 Helsinki-Turku), 3 for vt3, 4 for vt4")] = None,
        lat: Annotated[float | None, Field(description="Latitude to sort by distance from (WGS84)")] = None,
        lon: Annotated[float | None, Field(description="Longitude to sort by distance from (WGS84)")] = None,
        radius_km: Annotated[float | None, Field(description="Only stations within this distance of lat/lon", gt=0, le=500)] = None,
        include_inactive: Annotated[bool, Field(description="Include stations that are removed or not collecting")] = False,
        limit: Annotated[int, Field(ge=1, le=100)] = 10,
    ) -> dict[str, Any]:
        """Find road weather stations, weather cameras or traffic measurement (TMS) stations
        by name, road number or distance from a point. Returns ids for the other road_* tools."""
        rows = await search_stations(client, kind, query, road, lat, lon, radius_km, include_inactive, limit)
        return {"kind": kind, "count": len(rows), "stations": rows}
