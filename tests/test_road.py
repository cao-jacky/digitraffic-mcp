from __future__ import annotations

import json

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from digitraffic_mcp.domains.road.common import fold, road_from_name


async def call(server, name, **args):
    res = await server.call_tool(name, args)
    data = getattr(res, "structured_content", None) or getattr(res, "structuredContent", None)
    if data is None:
        data = json.loads(res.content[0].text)
    return data.get("result", data) if isinstance(data, dict) and set(data) == {"result"} else data


def test_name_helpers():
    assert road_from_name("vt1_Espoo_Nupuri") == 1
    assert road_from_name("kt51_Inkoo") == 51
    assert road_from_name("Lahti_station") is None
    assert fold("Väg 1 Esbo_Nuburböle") == "vag 1 esbo nuburbole"


async def test_tools_listed_and_read_only(server):
    tools = {t.name: t for t in await server.list_tools()}
    assert set(tools) == {
        "road_find_stations", "road_weather", "road_conditions_forecast", "road_camera",
        "road_camera_image", "road_traffic_flow", "road_traffic_messages", "road_traffic_message",
    }
    for t in tools.values():
        assert t.annotations.readOnlyHint is True if hasattr(t.annotations, "readOnlyHint") else t.annotations.read_only_hint


async def test_find_stations_by_query_and_road(server):
    out = await call(server, "road_find_stations", kind="weather", query="espoo")
    assert [s["id"] for s in out["stations"]] == [1001]
    out = await call(server, "road_find_stations", kind="weather", road=51)
    assert [s["id"] for s in out["stations"]] == [1002]


async def test_find_stations_skips_removed_unless_asked(server):
    out = await call(server, "road_find_stations", kind="weather", query="tampere")
    assert out["count"] == 0
    out = await call(server, "road_find_stations", kind="weather", query="tampere", include_inactive=True)
    assert out["count"] == 1


async def test_find_stations_near_point(server):
    out = await call(server, "road_find_stations", kind="weather", lat=60.17, lon=24.94)
    assert out["stations"][0]["id"] == 1002
    assert out["stations"][0]["distance_km"] < 3


async def test_weather_key_sensors(server):
    out = await call(server, "road_weather", station_id=1001)
    names = [s["name"] for s in out["sensors"]]
    assert "ILMA" in names and "TIE_1" in names and "KELI_1" in names
    assert "ILMA_DERIVAATTA" not in names and "MAA_1" not in names
    keli = next(s for s in out["sensors"] if s["name"] == "KELI_1")
    assert keli["description"] == "Snow" and "unit" not in keli
    assert out["station"]["name"] == "Road 1 Espoo, Nupuri"


async def test_weather_nearest(server):
    out = await call(server, "road_weather", lat=60.23, lon=24.59)
    assert out["stations"][0]["station"]["id"] == 1001


async def test_weather_needs_input(server):
    with pytest.raises(ToolError):
        await server.call_tool("road_weather", {})


async def test_forecast_by_road_and_point(server):
    out = await call(server, "road_conditions_forecast", road=1)
    assert out["count"] == 2
    out = await call(server, "road_conditions_forecast", road=1, lat=60.17, lon=24.94, radius_km=5)
    assert [s["id"] for s in out["sections"]] == ["00001_001_00000_2_0"]
    assert out["sections"][0]["forecasts"][0]["roadCondition"] == "SNOW"


async def test_camera_and_image(server):
    out = await call(server, "road_camera", station_id="c01503")
    assert out["presets"][0]["imageUrl"].endswith("C0150301.jpg")
    assert out["presets"][1]["imageUrl"] == "https://weathercam.digitraffic.fi/C0150309.jpg"
    res = await server.call_tool("road_camera_image", {"preset_id": "C0150301"})
    kinds = [c.type for c in res.content]
    assert "image" in kinds


async def test_camera_rejects_bad_ids(server):
    with pytest.raises(ToolError):
        await server.call_tool("road_camera", {"station_id": "../../etc"})
    with pytest.raises(ToolError):
        await server.call_tool("road_camera_image", {"preset_id": "C01503"})


async def test_traffic_flow(server):
    out = await call(server, "road_traffic_flow", station_id=20002)
    d1 = out["directions"]["1"]
    assert d1["towards"] == "Turku"
    assert d1["vehiclesPerHour_60min_fixed"] == 200.0
    assert d1["speedPercentOfFreeFlow_5min_fixed"] == 97.0
    assert out["directions"]["2"]["avgSpeedKmh_60min_fixed"] == 101.0


async def test_traffic_messages_filters(server):
    out = await call(server, "road_traffic_messages")
    assert out["totalMatching"] == 2
    out = await call(server, "road_traffic_messages", road=9)
    assert [m["situationId"] for m in out["messages"]] == ["GUID2"]
    out = await call(server, "road_traffic_messages", municipality="sipoo")
    assert [m["situationId"] for m in out["messages"]] == ["GUID1"]
    out = await call(server, "road_traffic_messages", query="onnettomuus")
    assert [m["situationId"] for m in out["messages"]] == ["GUID2"]
    out = await call(server, "road_traffic_messages", lat=61.45, lon=23.8, radius_km=10)
    assert [m["situationId"] for m in out["messages"]] == ["GUID2"]


async def test_roadworks_and_detail(server):
    out = await call(server, "road_traffic_messages", message_type="roadworks", road=1)
    phase = out["messages"][0]["roadWorkPhases"][0]
    assert phase["severity"] == "high" and phase["restrictions"] == ["narrow lanes"]
    detail = await call(server, "road_traffic_message", situation_id="GUID50474231")
    assert detail["sender"] == "Fintraffic Tieliikennekeskus"
    assert detail["roadWorkPhases"][0]["workingHours"] == ["SUNDAY 19:00:00-05:00:00"]


async def test_digitraffic_headers_sent(server, api):
    await call(server, "road_find_stations", kind="tms")
    req = api.calls.last.request
    assert req.headers["Digitraffic-User"] == "digitraffic-mcp-tests"
    assert "gzip" in req.headers["Accept-Encoding"]


async def test_smoke_script_runs_against_fixtures(api, capsys):
    from digitraffic_mcp import smoke

    await smoke.run()
    out = capsys.readouterr().out
    # Fixtures don't cover every id the live run picks; only those gaps may fail.
    bad = [line for line in out.splitlines() if line.startswith("FAIL") and "not mocked" not in line]
    assert not bad, out
    assert out.count("OK ") >= 6, out
