"""Road weather station readings and road condition forecasts."""

from __future__ import annotations

import asyncio
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...client import TTL_FORECAST, TTL_LIVE, TTL_METADATA, DigitrafficClient
from ...geo import bbox_around, min_distance_km
from .common import DOMAIN, READ_ONLY, check_coords, matches_query, round_or_none
from .stations import search_stations

# English labels for common Finnish sensor names. Unknown sensors keep their own name.
SENSOR_LABELS: dict[str, str] = {
    "ILMA": "air temperature",
    "ILMA_DERIVAATTA": "air temperature trend",
    "TIE_1": "road surface temperature (sensor 1)",
    "TIE_2": "road surface temperature (sensor 2)",
    "TIE_1_DERIVAATTA": "road temperature trend (sensor 1)",
    "TIE_2_DERIVAATTA": "road temperature trend (sensor 2)",
    "MAA_1": "ground temperature (sensor 1)",
    "MAA_2": "ground temperature (sensor 2)",
    "KASTEPISTE": "dew point",
    "JÄÄTYMISPISTE_1": "freezing point (sensor 1)",
    "JÄÄTYMISPISTE_2": "freezing point (sensor 2)",
    "ILMAN_KOSTEUS": "relative humidity",
    "KESKITUULI": "average wind speed",
    "MAKSIMITUULI": "wind gust",
    "TUULENSUUNTA": "wind direction",
    "SADE": "precipitation",
    "SADE_INTENSITEETTI": "precipitation intensity",
    "SADESUMMA": "precipitation total",
    "SATEEN_OLOMUOTO_PWDXX": "precipitation type",
    "NÄKYVYYS": "visibility",
    "NÄKYVYYS_M": "visibility",
    "NÄKYVYYS_KM": "visibility",
    "KELI_1": "road surface condition (sensor 1)",
    "KELI_2": "road surface condition (sensor 2)",
    "VAROITUS_1": "warning (sensor 1)",
    "VAROITUS_2": "warning (sensor 2)",
    "KITKA1_LUKU": "friction",
    "KITKA_1": "friction",
    "LUMEN_SYVYYS": "snow depth",
    "VEDEN_MÄÄRÄ1": "water on road (sensor 1)",
    "LUMEN_MÄÄRÄ1": "snow on road (sensor 1)",
    "JÄÄN_MÄÄRÄ1": "ice on road (sensor 1)",
}

# The "key" view keeps sensors whose name starts with one of these.
KEY_PREFIXES = (
    "ILMA", "TIE_", "KASTEPISTE", "ILMAN_KOSTEUS", "KESKITUULI", "MAKSIMITUULI",
    "TUULENSUUNTA", "SADE", "SATEEN_OLOMUOTO", "NÄKYVYYS", "KELI_", "VAROITUS_",
    "KITKA", "LUMEN_SYVYYS",
)


def _sensor_row(v: dict[str, Any]) -> dict[str, Any]:
    name = v.get("name") or ""
    row: dict[str, Any] = {
        "name": name,
        "label": SENSOR_LABELS.get(name),
        "value": round_or_none(v.get("value"), 2),
        "unit": v.get("unit") if v.get("unit") not in (None, "***") else None,
        "measuredTime": v.get("measuredTime"),
    }
    desc = v.get("sensorValueDescriptionEn") or v.get("sensorValueDescriptionFi")
    if desc:
        row["description"] = desc
    return {k: val for k, val in row.items() if val is not None}


async def weather_station_reading(client: DigitrafficClient, station_id: int, all_sensors: bool) -> dict[str, Any]:
    meta, data = await asyncio.gather(
        client.get_json(DOMAIN, f"/api/weather/v2/stations/{station_id}", ttl=TTL_METADATA),
        client.get_json(DOMAIN, f"/api/weather/v2/stations/{station_id}/data", ttl=TTL_LIVE),
    )
    p = meta.get("properties") or {}
    values = data.get("sensorValues") or []
    rows = [_sensor_row(v) for v in values]
    if not all_sensors:
        key = [r for r in rows if r["name"].startswith(KEY_PREFIXES) and "DERIVAATTA" not in r["name"]]
        rows = key or rows
    coords = (meta.get("geometry") or {}).get("coordinates") or [None, None]
    road = p.get("roadAddress") or {}
    return {
        "station": {
            "id": station_id,
            "name": (p.get("names") or {}).get("en") or p.get("name"),
            "municipality": p.get("municipality"),
            "province": p.get("province"),
            "road": road.get("roadNumber"),
            "lat": coords[1],
            "lon": coords[0],
            "status": p.get("collectionStatus"),
        },
        "dataUpdatedTime": data.get("dataUpdatedTime"),
        "sensors": rows,
    }


async def forecast_sections(
    client: DigitrafficClient,
    road: int | None,
    lat: float | None,
    lon: float | None,
    radius_km: float,
    query: str | None,
    limit: int,
) -> list[dict[str, Any]]:
    params: dict[str, Any] = {"roadNumber": road}
    if lat is not None:
        params.update(bbox_around(lat, lon, radius_km))
    meta, fc = await asyncio.gather(
        client.get_json(DOMAIN, "/api/weather/v2/forecast-sections", params, ttl=TTL_METADATA),
        client.get_json(DOMAIN, "/api/weather/v2/forecast-sections/forecasts", params, ttl=TTL_FORECAST),
    )
    forecasts = {s.get("id"): s for s in fc.get("forecastSections") or []}

    rows = []
    for f in meta.get("features") or []:
        p = f.get("properties") or {}
        sid = p.get("id", f.get("id"))
        if not matches_query(query, p.get("description"), sid):
            continue
        dist = min_distance_km(f.get("geometry"), lat, lon) if lat is not None else None
        if lat is not None and (dist is None or dist > radius_km):
            continue
        fs = forecasts.get(sid) or {}
        rows.append({
            "id": sid,
            "description": p.get("description"),
            "road": p.get("roadNumber"),
            "roadSection": p.get("roadSectionNumber"),
            "lengthM": p.get("length"),
            **({"distance_km": round(dist, 1)} if dist is not None else {}),
            "forecasts": [
                {
                    k: round_or_none(v.get(k))
                    for k in (
                        "forecastName", "time", "type", "overallRoadCondition", "roadCondition",
                        "roadTemperature", "temperature", "windSpeed", "windDirection", "daylight",
                        "reliability", "forecastConditionReason",
                    )
                    if v.get(k) is not None
                }
                for v in fs.get("forecasts") or []
            ],
        })
    if lat is not None:
        rows.sort(key=lambda r: r.get("distance_km", 0))
    else:
        rows.sort(key=lambda r: (r.get("road") or 0, r.get("roadSection") or 0, str(r["id"])))
    return rows[:limit]


def register(server: MCPServer, client: DigitrafficClient) -> None:
    @server.tool(name="road_weather", annotations=READ_ONLY)
    async def road_weather(
        station_id: Annotated[int | None, Field(description="Road weather station id from road_find_stations(kind='weather')")] = None,
        lat: Annotated[float | None, Field(description="Or give a point to use the nearest station(s)")] = None,
        lon: Annotated[float | None, Field(description="Longitude for lat")] = None,
        nearest: Annotated[int, Field(ge=1, le=5, description="With lat/lon: how many nearby stations")] = 1,
        all_sensors: Annotated[bool, Field(description="Return every sensor instead of the key ones")] = False,
    ) -> dict[str, Any]:
        """Latest road weather station readings: air and road surface temperature, road
        surface condition, wind, precipitation, visibility, humidity and dew point."""
        check_coords(lat, lon)
        if station_id is None and lat is None:
            raise ToolError("Give station_id, or lat and lon.")
        if station_id is not None:
            return await weather_station_reading(client, station_id, all_sensors)
        near = await search_stations(client, "weather", lat=lat, lon=lon, limit=nearest)
        readings = await asyncio.gather(*(weather_station_reading(client, s["id"], all_sensors) for s in near))
        for r, s in zip(readings, near):
            r["station"]["distance_km"] = s.get("distance_km")
        return {"stations": list(readings)}

    @server.tool(name="road_conditions_forecast", annotations=READ_ONLY)
    async def road_conditions_forecast(
        road: Annotated[int | None, Field(description="Road number, e.g. 1, 3, 4, 9")] = None,
        lat: Annotated[float | None, Field(description="Latitude of a point to forecast around")] = None,
        lon: Annotated[float | None, Field(description="Longitude for lat")] = None,
        radius_km: Annotated[float, Field(gt=0, le=100, description="Search radius around lat/lon")] = 15,
        query: Annotated[str | None, Field(description="Words to match in the road section description, e.g. 'Mannerheimintie'")] = None,
        limit: Annotated[int, Field(ge=1, le=30)] = 5,
    ) -> dict[str, Any]:
        """Road condition forecast (now, +2h, +4h, +6h, +12h) per road section: overall
        driving condition, road surface (dry, wet, snow, ice...), road and air temperature,
        wind. Give a road number and/or a point."""
        check_coords(lat, lon)
        if road is None and lat is None:
            raise ToolError("Give a road number, or lat and lon, or both.")
        rows = await forecast_sections(client, road, lat, lon, radius_km, query, limit)
        return {"count": len(rows), "sections": rows}
