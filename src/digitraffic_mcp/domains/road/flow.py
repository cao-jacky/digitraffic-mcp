"""Traffic measurement system (TMS, Finnish LAM): traffic volumes and speeds."""

from __future__ import annotations

import asyncio
import re
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...client import TTL_LIVE, TTL_METADATA, DigitrafficClient
from .common import DOMAIN, READ_ONLY, check_coords, round_or_none
from .stations import search_stations

# e.g. OHITUKSET_5MIN_LIUKUVA_SUUNTA1, KESKINOPEUS_60MIN_KIINTEA_SUUNTA2,
#      KESKINOPEUS_5MIN_KIINTEA_SUUNTA1_VVAPAAS1
SENSOR_RE = re.compile(
    r"^(?P<kind>OHITUKSET|KESKINOPEUS)_(?P<win>\d+)MIN_(?P<mode>LIUKUVA|KIINTEA)_SUUNTA(?P<dir>\d)(?P<pct>_VVAPAAS\d)?$"
)
KIND = {"OHITUKSET": "vehiclesPerHour", "KESKINOPEUS": "avgSpeedKmh"}
MODE = {"LIUKUVA": "rolling", "KIINTEA": "fixed"}


def summarise_tms(meta: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    p = meta.get("properties") or {}
    directions: dict[str, dict[str, Any]] = {}
    for d in ("1", "2"):
        directions[d] = {
            "towards": p.get(f"direction{d}Municipality"),
            "freeFlowSpeedKmh": p.get(f"freeFlowSpeed{d}"),
        }
    other = []
    for v in data.get("sensorValues") or []:
        name = v.get("name") or ""
        m = SENSOR_RE.match(name)
        if not m:
            other.append({"name": name, "value": round_or_none(v.get("value")), "unit": v.get("unit")})
            continue
        key = KIND[m["kind"]]
        if m["pct"]:
            key = "speedPercentOfFreeFlow"
        label = f"{key}_{m['win']}min_{MODE[m['mode']]}"
        bucket = directions.setdefault(m["dir"], {})
        bucket[label] = round_or_none(v.get("value"))
        if m["win"] == "60" and m["mode"] == "KIINTEA" and v.get("timeWindowStart"):
            bucket["last60minWindow"] = f"{v.get('timeWindowStart')} to {v.get('timeWindowEnd')}"
    coords = (meta.get("geometry") or {}).get("coordinates") or [None, None]
    road = p.get("roadAddress") or {}
    out = {
        "station": {
            "id": p.get("id", meta.get("id")),
            "tmsNumber": p.get("tmsNumber"),
            "name": p.get("name"),
            "municipality": p.get("municipality"),
            "road": road.get("roadNumber"),
            "lat": coords[1],
            "lon": coords[0],
            "status": p.get("collectionStatus"),
        },
        "dataUpdatedTime": data.get("dataUpdatedTime"),
        "directions": {
            k: {kk: vv for kk, vv in v.items() if vv is not None} for k, v in directions.items()
        },
        "note": "Direction 1 is increasing road address, direction 2 decreasing. 'rolling' = sliding window, 'fixed' = last full window.",
    }
    if other:
        out["otherSensors"] = other
    return out


async def tms_reading(client: DigitrafficClient, station_id: int) -> dict[str, Any]:
    meta, data = await asyncio.gather(
        client.get_json(DOMAIN, f"/api/tms/v1/stations/{station_id}", ttl=TTL_METADATA),
        client.get_json(DOMAIN, f"/api/tms/v1/stations/{station_id}/data", ttl=TTL_LIVE),
    )
    return summarise_tms(meta, data)


def register(server: MCPServer, client: DigitrafficClient) -> None:
    @server.tool(name="road_traffic_flow", annotations=READ_ONLY)
    async def road_traffic_flow(
        station_id: Annotated[int | None, Field(description="TMS station id from road_find_stations(kind='tms')")] = None,
        lat: Annotated[float | None, Field(description="Or give a point to use the nearest station(s)")] = None,
        lon: Annotated[float | None, Field(description="Longitude for lat")] = None,
        road: Annotated[int | None, Field(description="With lat/lon: only stations on this road")] = None,
        nearest: Annotated[int, Field(ge=1, le=5)] = 1,
    ) -> dict[str, Any]:
        """Live traffic volume (vehicles per hour) and average speed in each direction at a
        traffic measurement station, compared with free-flow speed. Good for 'is there a
        jam on vt1 near Espoo?'."""
        check_coords(lat, lon)
        if station_id is None and lat is None:
            raise ToolError("Give station_id, or lat and lon.")
        if station_id is not None:
            return await tms_reading(client, station_id)
        near = await search_stations(client, "tms", road=road, lat=lat, lon=lon, limit=nearest)
        readings = await asyncio.gather(*(tms_reading(client, s["id"]) for s in near))
        for r, s in zip(readings, near):
            r["station"]["distance_km"] = s.get("distance_km")
        return {"stations": list(readings)}
