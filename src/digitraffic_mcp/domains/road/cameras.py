"""Weather cameras: station details, preset views and the latest image."""

from __future__ import annotations

import re
from typing import Annotated, Any

from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...client import TTL_LIVE, WEATHERCAM_IMAGE_BASE, DigitrafficClient
from .common import DOMAIN, READ_ONLY

CAMERA_ID = re.compile(r"^C\d{5}$")
PRESET_ID = re.compile(r"^C\d{7}$")


def _check_camera_id(station_id: str) -> str:
    sid = station_id.strip().upper()
    if not CAMERA_ID.match(sid):
        raise ToolError("Camera station ids look like C01503. Use road_find_stations(kind='camera').")
    return sid


def _check_preset_id(preset_id: str) -> str:
    pid = preset_id.strip().upper()
    if not PRESET_ID.match(pid):
        raise ToolError("Preset ids look like C0150301 (station id + two digits). Use road_camera first.")
    return pid


def register(server: MCPServer, client: DigitrafficClient) -> None:
    @server.tool(name="road_camera", annotations=READ_ONLY)
    async def road_camera(
        station_id: Annotated[str, Field(description="Weather camera station id, e.g. C01503")],
    ) -> dict[str, Any]:
        """Details of a weather camera station and its views (presets), with the latest
        image URL and capture time for each. Use road_camera_image to look at one."""
        sid = _check_camera_id(station_id)
        detail = await client.get_json(DOMAIN, f"/api/weathercam/v1/stations/{sid}", ttl=TTL_LIVE)
        p = detail.get("properties") or {}
        coords = (detail.get("geometry") or {}).get("coordinates") or [None, None]
        presets = []
        for pr in p.get("presets") or []:
            pid = pr.get("id")
            presets.append({
                k: v
                for k, v in {
                    "id": pid,
                    "direction": pr.get("presentationName") or pr.get("directionName") or pr.get("direction"),
                    "directionCode": pr.get("directionCode") or pr.get("direction"),
                    "inCollection": pr.get("inCollection"),
                    "imageUrl": pr.get("imageUrl") or (f"{WEATHERCAM_IMAGE_BASE}/{pid}.jpg" if pid else None),
                    "measuredTime": pr.get("measuredTime"),
                }.items()
                if v is not None
            })
        road = p.get("roadAddress") or {}
        return {
            "station": {
                "id": sid,
                "name": (p.get("names") or {}).get("en") or p.get("name"),
                "municipality": p.get("municipality"),
                "province": p.get("province"),
                "road": road.get("roadNumber"),
                "lat": coords[1],
                "lon": coords[0],
                "nearestWeatherStationId": p.get("nearestWeatherStationId"),
                "status": p.get("collectionStatus"),
                "collectionIntervalS": p.get("collectionInterval"),
            },
            "presets": presets,
        }

    @server.tool(name="road_camera_image", annotations=READ_ONLY, structured_output=False)
    async def road_camera_image(
        preset_id: Annotated[str, Field(description="Camera preset id from road_camera, e.g. C0150301")],
    ) -> list[Any]:
        """The latest weather camera image for one preset (view), so you can see the
        road, snow and traffic for yourself. Images update roughly every 10 minutes."""
        pid = _check_preset_id(preset_id)
        data, ctype = await client.get_bytes(f"{WEATHERCAM_IMAGE_BASE}/{pid}.jpg")
        fmt = "png" if "png" in ctype else "jpeg"
        return [
            f"Latest image from weather camera preset {pid}. Source: Fintraffic / digitraffic.fi (CC BY 4.0).",
            Image(data=data, format=fmt),
        ]
