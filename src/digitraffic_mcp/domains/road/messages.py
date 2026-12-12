"""Traffic messages: incidents and announcements, roadworks, weight restrictions, exempted transports."""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...client import TTL_LIVE, DigitrafficClient
from ...geo import bbox_around, first_point, min_distance_km
from .common import DOMAIN, READ_ONLY, check_coords, matches_query

MessageType = Literal["traffic_announcements", "roadworks", "weight_restrictions", "exempted_transports"]

PATHS: dict[str, str] = {
    "traffic_announcements": "/api/traffic-message/v2/traffic-announcements",
    "roadworks": "/api/traffic-message/v2/roadworks",
    "weight_restrictions": "/api/traffic-message/v2/weight-restrictions",
    "exempted_transports": "/api/traffic-message/v2/exempted-transports",
}

SITUATION_ID = re.compile(r"^[A-Za-z0-9_.:-]{3,64}$")


def _pick_announcement(props: dict[str, Any]) -> dict[str, Any]:
    anns = props.get("announcements") or []
    for a in anns:
        if a.get("language") == "en":
            return a
    return anns[0] if anns else {}


def _points(ann: dict[str, Any]) -> list[dict[str, Any]]:
    rl = (ann.get("locationDetails") or {}).get("roadAddressLocation") or {}
    return [pt for pt in (rl.get("primaryPoint"), rl.get("secondaryPoint")) if pt]


def _roads(ann: dict[str, Any]) -> set[int]:
    roads: set[int] = set()
    for pt in _points(ann):
        r = (pt.get("roadAddress") or {}).get("road")
        if isinstance(r, int):
            roads.add(r)
        elif isinstance(r, str) and r.isdigit():
            roads.add(int(r))
    for phase in ann.get("roadWorkPhases") or []:
        roads |= _roads(phase)
    return roads


def _municipalities(ann: dict[str, Any]) -> list[str]:
    seen: list[str] = []
    for pt in _points(ann):
        m = pt.get("municipality")
        if m and m not in seen:
            seen.append(m)
    return seen


def _names(items: list[Any] | None, key: str = "name") -> list[str]:
    out = []
    for it in items or []:
        if isinstance(it, dict):
            val = it.get(key) or it.get("description") or (it.get("restriction") or {}).get("name")
            if val:
                out.append(str(val))
        elif it:
            out.append(str(it))
    return out


def _truncate(text: str | None, n: int) -> str | None:
    if not text or len(text) <= n:
        return text
    return text[: n - 1].rstrip() + "…"


def summarise(feature: dict[str, Any], detail: bool = False) -> dict[str, Any]:
    p = feature.get("properties") or {}
    ann = _pick_announcement(p)
    loc = ann.get("location") or {}
    tad = ann.get("timeAndDuration") or {}
    rl = (ann.get("locationDetails") or {}).get("roadAddressLocation") or {}
    point = first_point(feature.get("geometry"))
    row: dict[str, Any] = {
        "situationId": p.get("situationId"),
        "type": p.get("situationType"),
        "subtype": p.get("trafficAnnouncementType"),
        "version": p.get("version"),
        "language": ann.get("language"),
        "title": ann.get("title"),
        "location": loc.get("description"),
        "roadName": rl.get("roadName"),
        "roads": sorted(_roads(ann)) or None,
        "municipalities": _municipalities(ann) or None,
        "direction": rl.get("directionDescription") or rl.get("direction"),
        "features": _names(ann.get("features")) or None,
        "startTime": tad.get("startTime"),
        "endTime": tad.get("endTime"),
        "versionTime": p.get("versionTime"),
        "lat": point[1] if point else None,
        "lon": point[0] if point else None,
        "comment": _truncate(ann.get("comment"), 2000 if detail else 300),
        "additionalInformation": _truncate(ann.get("additionalInformation"), 2000 if detail else 300),
    }
    phases = []
    for ph in ann.get("roadWorkPhases") or []:
        ph_t = ph.get("timeAndDuration") or {}
        phases.append({
            k: v
            for k, v in {
                "location": (ph.get("location") or {}).get("description"),
                "workTypes": _names(ph.get("workTypes"), "description") or None,
                "restrictions": _names(ph.get("restrictions")) or None,
                "severity": ph.get("severity"),
                "startTime": ph_t.get("startTime"),
                "endTime": ph_t.get("endTime"),
                "workingHours": [
                    f"{w.get('weekday')} {w.get('startTime')}-{w.get('endTime')}" for w in ph.get("workingHours") or []
                ] or None,
                "comment": _truncate(ph.get("comment"), 500),
            }.items()
            if v
        })
    if phases:
        row["roadWorkPhases"] = phases if detail else phases[:3]
        if not detail and len(phases) > 3:
            row["moreRoadWorkPhases"] = len(phases) - 3
    if detail:
        row["sender"] = ann.get("sender")
        row["otherLanguages"] = [a.get("language") for a in p.get("announcements") or [] if a is not ann]
    return {k: v for k, v in row.items() if v not in (None, [], "")}


def register(server: MCPServer, client: DigitrafficClient) -> None:
    @server.tool(name="road_traffic_messages", annotations=READ_ONLY)
    async def road_traffic_messages(
        message_type: Annotated[
            MessageType,
            Field(description="traffic_announcements = accidents, incidents, closures, slow traffic; roadworks; weight_restrictions; exempted_transports = oversized loads"),
        ] = "traffic_announcements",
        road: Annotated[int | None, Field(description="Only messages on this road number")] = None,
        municipality: Annotated[str | None, Field(description="Only messages in this municipality, e.g. 'Tampere'")] = None,
        query: Annotated[str | None, Field(description="Words to match in the title, location or text (often Finnish, e.g. 'onnettomuus' = accident)")] = None,
        lat: Annotated[float | None, Field(description="Latitude of a point; returns messages near it, nearest first")] = None,
        lon: Annotated[float | None, Field(description="Longitude for lat")] = None,
        radius_km: Annotated[float, Field(gt=0, le=300)] = 25,
        limit: Annotated[int, Field(ge=1, le=50)] = 15,
    ) -> dict[str, Any]:
        """Current Finnish road traffic messages: incidents, accidents and closures,
        roadworks, weight restrictions or exempted (oversized) transports. Filter by road,
        municipality, words or distance from a point. Text is usually Finnish."""
        check_coords(lat, lon)
        params = bbox_around(lat, lon, radius_km) if lat is not None else {}
        data = await client.get_json(DOMAIN, PATHS[message_type], params, ttl=TTL_LIVE)
        feats = data.get("features") or []
        rows = []
        for f in feats:
            ann = _pick_announcement(f.get("properties") or {})
            if road is not None and road not in _roads(ann):
                continue
            if municipality and not any(matches_query(municipality, m) for m in _municipalities(ann)):
                continue
            if query and not matches_query(
                query, ann.get("title"), (ann.get("location") or {}).get("description"),
                ann.get("comment"), ann.get("additionalInformation"), " ".join(_names(ann.get("features"))),
            ):
                continue
            row = summarise(f)
            if lat is not None:
                d = min_distance_km(f.get("geometry"), lat, lon)
                if d is not None and d > radius_km:
                    continue
                if d is not None:
                    row["distance_km"] = round(d, 1)
            rows.append(row)
        if lat is not None:
            rows.sort(key=lambda r: r.get("distance_km", 1e9))
        else:
            rows.sort(key=lambda r: r.get("versionTime") or "", reverse=True)
        return {
            "messageType": message_type,
            "dataUpdatedTime": data.get("dataUpdatedTime"),
            "totalMatching": len(rows),
            "returned": min(len(rows), limit),
            "messages": rows[:limit],
        }

    @server.tool(name="road_traffic_message", annotations=READ_ONLY)
    async def road_traffic_message(
        situation_id: Annotated[str, Field(description="situationId from road_traffic_messages, e.g. GUID50474716")],
    ) -> dict[str, Any]:
        """Full details of one traffic message (latest version), including all roadwork
        phases, restrictions and working hours."""
        sid = situation_id.strip()
        if not SITUATION_ID.match(sid):
            raise ToolError("That does not look like a situationId (e.g. GUID50474716).")
        data = await client.get_json(
            DOMAIN, f"/api/traffic-message/v2/messages/{sid}", {"includeAreaGeometry": "false"}, ttl=TTL_LIVE
        )
        feats = data.get("features") if isinstance(data, dict) and "features" in data else [data]
        if not feats:
            raise ToolError("No message with that id.")
        return summarise(feats[0], detail=True)
