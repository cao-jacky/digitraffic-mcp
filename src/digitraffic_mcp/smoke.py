"""Live smoke test against the real Digitraffic API.

Run inside the container after deploying:
    docker exec digitraffic-mcp python -m digitraffic_mcp.smoke
Each line prints OK or FAIL with a short summary. Exit code 1 if anything failed.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from typing import Any

from .client import DigitrafficClient
from .server import build_server


def _data(res: Any) -> Any:
    sc = getattr(res, "structured_content", None) or getattr(res, "structuredContent", None)
    if sc is not None:
        return sc
    for c in res.content:
        if getattr(c, "type", "") == "text":
            try:
                return json.loads(c.text)
            except ValueError:
                return c.text
    return None


async def run() -> int:
    client = DigitrafficClient(user_agent=os.environ.get("DIGITRAFFIC_USER", "digitraffic-mcp") + "-smoke")
    server = build_server(client, ["road"])
    failures = 0

    async def check(label: str, tool: str, args: dict[str, Any], summarise) -> Any:
        nonlocal failures
        try:
            res = await server.call_tool(tool, args)
            data = _data(res)
            print(f"OK   {label}: {summarise(data, res)}")
            return data
        except Exception as exc:  # noqa: BLE001 - report everything
            failures += 1
            cause = exc.__cause__ or exc
            print(f"FAIL {label}: {type(cause).__name__}: {cause}")
            return None

    helsinki = {"lat": 60.17, "lon": 24.94}
    ws = await check("weather stations near Helsinki", "road_find_stations", {"kind": "weather", **helsinki, "limit": 3},
                     lambda d, _: ", ".join(f"{s['id']} {s['name']} ({s.get('distance_km')} km)" for s in d["stations"]))
    if ws and ws["stations"]:
        await check("road weather", "road_weather", {"station_id": ws["stations"][0]["id"]},
                    lambda d, _: "; ".join(f"{s.get('label') or s['name']}={s.get('description', s.get('value'))}{s.get('unit', '')}"
                                           for s in d["sensors"][:6]))
    await check("forecast vt1 near Helsinki", "road_conditions_forecast", {"road": 1, **helsinki, "limit": 2},
                lambda d, _: "; ".join(
                    f"{s['description']}: " + ", ".join(f"{f.get('forecastName')} {f.get('overallRoadCondition')}/{f.get('roadCondition')}"
                                                     for f in s["forecasts"][:3])
                    for s in d["sections"]) or "no sections")
    cams = await check("cameras on road 1", "road_find_stations", {"kind": "camera", "road": 1, "limit": 2},
                       lambda d, _: ", ".join(f"{s['id']} {s['name']}" for s in d["stations"]))
    if cams and cams["stations"]:
        cam = await check("camera detail", "road_camera", {"station_id": cams["stations"][0]["id"]},
                          lambda d, _: ", ".join(f"{p['id']} {p.get('direction', '')}" for p in d["presets"]))
        if cam and cam["presets"]:
            await check("camera image", "road_camera_image", {"preset_id": cam["presets"][0]["id"]},
                        lambda _, r: ", ".join(f"{c.type} {len(getattr(c, 'data', '') or '')}b" for c in r.content))
    await check("traffic flow near Espoo vt1", "road_traffic_flow", {"lat": 60.22, "lon": 24.64, "road": 1},
                lambda d, _: json.dumps(d["stations"][0]["directions"], ensure_ascii=False)[:200])
    msgs = await check("traffic announcements", "road_traffic_messages", {"limit": 3},
                       lambda d, _: f"{d['totalMatching']} total; " + " | ".join(m.get("title", "") for m in d["messages"]))
    await check("roadworks near Tampere", "road_traffic_messages",
                {"message_type": "roadworks", "lat": 61.5, "lon": 23.76, "radius_km": 20, "limit": 3},
                lambda d, _: f"{d['totalMatching']} total; " + " | ".join(m.get("title", "") for m in d["messages"]))
    if msgs and msgs["messages"]:
        await check("message detail", "road_traffic_message", {"situation_id": msgs["messages"][0]["situationId"]},
                    lambda d, _: f"{d.get('situationId')} {d.get('title')} ({d.get('sender')})")
    for w in ("weight_restrictions", "exempted_transports"):
        await check(w, "road_traffic_messages", {"message_type": w, "limit": 1}, lambda d, _: f"{d['totalMatching']} total")

    await client.aclose()
    print("\nAll good." if not failures else f"\n{failures} check(s) failed.")
    return 1 if failures else 0


def main() -> None:
    sys.exit(asyncio.run(run()))


if __name__ == "__main__":
    main()
