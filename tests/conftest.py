"""Test fixtures shaped like real Digitraffic responses (checked against the live API, December 2026)."""

from __future__ import annotations

import pytest
import respx
from httpx import Response

from digitraffic_mcp.client import DigitrafficClient
from digitraffic_mcp.server import build_server

ROAD = "https://tie.digitraffic.fi"

WEATHER_STATIONS = {
    "type": "FeatureCollection",
    "dataUpdatedTime": "2026-12-10T12:14:51Z",
    "features": [
        {"type": "Feature", "id": 1001, "geometry": {"type": "Point", "coordinates": [24.596399, 60.228227, 0.0]},
         "properties": {"id": 1001, "name": "vt1_Espoo_Nupuri", "collectionStatus": "GATHERING", "state": None}},
        {"type": "Feature", "id": 1002, "geometry": {"type": "Point", "coordinates": [24.898476, 60.166907, 0.0]},
         "properties": {"id": 1002, "name": "kt51_Hki_Lapinlahti", "collectionStatus": "GATHERING", "state": None}},
        {"type": "Feature", "id": 2001, "geometry": {"type": "Point", "coordinates": [23.76, 61.50, 0.0]},
         "properties": {"id": 2001, "name": "vt3_Tampere_Lakalaiva", "collectionStatus": "REMOVED_PERMANENTLY"}},
    ],
}

WEATHER_1001 = {
    "type": "Feature", "id": 1001,
    "geometry": {"type": "Point", "coordinates": [24.596399, 60.228227, 0.0]},
    "properties": {
        "id": 1001, "name": "vt1_Espoo_Nupuri", "collectionStatus": "GATHERING",
        "municipality": "Espoo", "province": "Uusimaa",
        "names": {"fi": "Tie 1 Espoo, Nupuri", "sv": "Väg 1 Esbo, Nuburböle", "en": "Road 1 Espoo, Nupuri"},
        "roadAddress": {"roadNumber": 1, "roadSection": 6, "distanceFromRoadSectionStart": 2950},
    },
}


def _sv(i, name, value, unit, **extra):
    return {"id": i, "stationId": 1001, "name": name, "shortName": name[:5], "measuredTime": "2026-12-12T05:47:28Z",
            "unit": unit, "value": value, **extra}


WEATHER_1001_DATA = {
    "id": 1001, "dataUpdatedTime": "2026-12-12T05:47:56Z",
    "sensorValues": [
        _sv(1, "ILMA", -3.7, "°C"),
        _sv(2, "ILMA_DERIVAATTA", 0.0, "°C/h"),
        _sv(3, "TIE_1", -2.6, "°C"),
        _sv(7, "MAA_1", -1.4, "°C"),
        _sv(27, "KELI_1", 4.0, "***", sensorValueDescriptionEn="Snow", sensorValueDescriptionFi="Lunta"),
    ],
}

CAMERAS = {
    "type": "FeatureCollection", "dataUpdatedTime": "2026-12-12T05:04:07Z",
    "features": [
        {"type": "Feature", "id": "C01503", "geometry": {"type": "Point", "coordinates": [23.99616, 60.05374, 0.0]},
         "properties": {"id": "C01503", "name": "kt51_Inkoo", "collectionStatus": "GATHERING",
                        "presets": [{"id": "C0150301", "inCollection": True}, {"id": "C0150302", "inCollection": True}]}},
    ],
}

CAMERA_C01503 = {
    "type": "Feature", "id": "C01503",
    "geometry": {"type": "Point", "coordinates": [23.99616, 60.05374, 0.0]},
    "properties": {
        "id": "C01503", "name": "kt51_Inkoo", "cameraType": "BOSCH", "nearestWeatherStationId": 1013,
        "collectionInterval": 600, "collectionStatus": "GATHERING", "municipality": "Inkoo", "province": "Uusimaa",
        "names": {"fi": "Tie 51 Inkoo", "en": "Road 51 Inkoo"},
        "roadAddress": {"roadNumber": 51, "roadSection": 14},
        "presets": [
            {"id": "C0150301", "presentationName": "Inkooseen", "inCollection": True,
             "imageUrl": "https://weathercam.digitraffic.fi/C0150301.jpg", "measuredTime": "2026-12-12T03:25:33Z"},
            {"id": "C0150309", "presentationName": "Tienpinta", "inCollection": True},
        ],
    },
}

TMS_STATIONS = {
    "type": "FeatureCollection", "dataUpdatedTime": "2026-12-12T05:00:00Z",
    "features": [
        {"type": "Feature", "id": 20002, "geometry": {"type": "Point", "coordinates": [24.637997, 60.220898, 30.0]},
         "properties": {"id": 20002, "tmsNumber": 20002, "name": "vt1_Espoo_Hirvisuo", "collectionStatus": "GATHERING"}},
    ],
}

TMS_20002 = {
    "type": "Feature", "id": 20002,
    "geometry": {"type": "Point", "coordinates": [24.637997, 60.220898, 30.0]},
    "properties": {
        "id": 20002, "tmsNumber": 20002, "name": "vt1_Espoo_Hirvisuo",
        "direction1Municipality": "Turku", "direction2Municipality": "Helsinki",
        "freeFlowSpeed1": 95.0, "freeFlowSpeed2": 95.0, "municipality": "Espoo",
        "roadAddress": {"roadNumber": 1}, "collectionStatus": "GATHERING",
    },
}

TMS_20002_DATA = {
    "id": 20002, "tmsNumber": 20002, "dataUpdatedTime": "2026-12-12T05:48:00Z",
    "sensorValues": [
        {"id": 5016, "stationId": 20002, "name": "OHITUKSET_5MIN_KIINTEA_SUUNTA1", "unit": "kpl/h", "value": 144.0,
         "measuredTime": "2026-12-12T05:45:00Z"},
        {"id": 5054, "stationId": 20002, "name": "OHITUKSET_60MIN_KIINTEA_SUUNTA1", "unit": "kpl/h", "value": 200.0,
         "timeWindowStart": "2026-12-12T04:45:00Z", "timeWindowEnd": "2026-12-12T05:45:00Z"},
        {"id": 5055, "stationId": 20002, "name": "KESKINOPEUS_60MIN_KIINTEA_SUUNTA2", "unit": "km/h", "value": 101.0},
        {"id": 5056, "stationId": 20002, "name": "KESKINOPEUS_5MIN_KIINTEA_SUUNTA1_VVAPAAS1", "unit": "***", "value": 97.0},
    ],
}


def _announcement(sid, title, road, municipality, coords, phases=None, ann_type="traffic announcement"):
    return {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": coords},
        "properties": {
            "situationId": sid, "situationType": ann_type, "trafficAnnouncementType": "general", "version": 1,
            "releaseTime": "2026-12-12T05:00:00Z", "versionTime": "2026-12-12T05:10:00Z",
            "announcements": [{
                "language": "fi", "title": title,
                "location": {"countryCode": 6, "description": f"Tie {road}, {municipality}."},
                "locationDetails": {"roadAddressLocation": {
                    "primaryPoint": {"municipality": municipality, "province": "Uusimaa", "country": "Suomi",
                                     "roadAddress": {"road": road, "roadSection": 1, "distance": 100}},
                    "direction": "BOTH", "directionDescription": "Molempiin suuntiin"}},
                "features": [{"name": "Raskas ajoneuvo jumissa"}, {"name": "Liikenne on hidasta"}],
                "roadWorkPhases": phases or [],
                "timeAndDuration": {"startTime": "2026-12-12T04:58:00Z"},
                "additionalInformation": "Liikenne- ja kelikamerat: https://liikennetilanne.fintraffic.fi",
                "sender": "Fintraffic Tieliikennekeskus",
            }],
            "contact": {"phone": "x", "email": "x"},
        },
    }


ANNOUNCEMENTS = {
    "type": "FeatureCollection", "dataUpdatedTime": "2026-12-12T05:30:00Z",
    "features": [
        _announcement("GUID1", "Tie 7, Sipoo. Liikennetiedote.", 7, "Sipoo", [25.132523, 60.232663]),
        _announcement("GUID2", "Tie 9, Tampere. Onnettomuus.", 9, "Tampere", [23.80, 61.45]),
    ],
}

ROADWORKS = {
    "type": "FeatureCollection", "dataUpdatedTime": "2026-12-12T05:30:00Z",
    "features": [
        _announcement("GUID50474231", "Tie 1, Espoo. Tietyö.", 1, "Espoo", [24.6, 60.22], ann_type="road work", phases=[{
            "id": "GUID50477076", "location": {"description": "Tie 1 välillä Kehä III - Nupuri"},
            "workingHours": [{"weekday": "SUNDAY", "startTime": "19:00:00", "endTime": "05:00:00"}],
            "timeAndDuration": {"startTime": "2026-11-28T22:00:00.000Z", "endTime": "2026-11-30T21:59:59.999Z"},
            "workTypes": [{"type": "lighting", "description": "Valaistustyö"}],
            "restrictions": [{"type": "x", "restriction": {"name": "narrow lanes"}}],
            "restrictionsLiftable": False, "severity": "high",
        }]),
    ],
}

FORECAST_SECTIONS = {
    "type": "FeatureCollection", "dataUpdatedTime": "2026-10-13T07:07:29Z",
    "features": [
        {"type": "Feature", "id": "00001_001_00000_2_0",
         "geometry": {"type": "MultiLineString", "coordinates": [[[24.94, 60.17, 0.0], [24.93, 60.18, 0.0]]]},
         "properties": {"id": "00001_001_00000_2_0", "description": "Mannerheimintie 1.1", "roadSectionNumber": 1,
                        "roadNumber": 1, "length": 6342}},
        {"type": "Feature", "id": "00001_010_00000_2_0",
         "geometry": {"type": "MultiLineString", "coordinates": [[[22.5, 60.45, 0.0], [22.4, 60.46, 0.0]]]},
         "properties": {"id": "00001_010_00000_2_0", "description": "Turku 1.10", "roadSectionNumber": 10,
                        "roadNumber": 1, "length": 5000}},
    ],
}

FORECASTS = {
    "dataUpdatedTime": "2026-12-12T05:20:00Z",
    "forecastSections": [
        {"id": "00001_001_00000_2_0", "dataUpdatedTime": "2026-12-12T05:20:00Z", "forecasts": [
            {"forecastName": "0h", "time": "2026-12-12T05:00:00Z", "type": "OBSERVATION", "daylight": False,
             "roadTemperature": -2.2, "temperature": -2.4, "windSpeed": 6.0, "windDirection": 34,
             "overallRoadCondition": "EXTREMELY_POOR_CONDITION", "roadCondition": "SNOW", "weatherSymbol": 158},
            {"forecastName": "2h", "time": "2026-12-12T07:00:00Z", "type": "FORECAST", "daylight": False,
             "roadTemperature": -2.5, "temperature": -2.7, "windSpeed": 6.0, "windDirection": 35,
             "overallRoadCondition": "EXTREMELY_POOR_CONDITION", "roadCondition": "SNOW", "weatherSymbol": 157},
        ]},
    ],
}


@pytest.fixture
def api():
    with respx.mock(assert_all_called=False) as mock:
        mock.get(f"{ROAD}/api/weather/v2/stations").mock(return_value=Response(200, json=WEATHER_STATIONS))
        mock.get(f"{ROAD}/api/weather/v2/stations/1001").mock(return_value=Response(200, json=WEATHER_1001))
        mock.get(f"{ROAD}/api/weather/v2/stations/1001/data").mock(return_value=Response(200, json=WEATHER_1001_DATA))
        mock.get(f"{ROAD}/api/weathercam/v1/stations").mock(return_value=Response(200, json=CAMERAS))
        mock.get(f"{ROAD}/api/weathercam/v1/stations/C01503").mock(return_value=Response(200, json=CAMERA_C01503))
        mock.get("https://weathercam.digitraffic.fi/C0150301.jpg").mock(
            return_value=Response(200, content=b"\xff\xd8\xff\xe0fakejpeg", headers={"content-type": "image/jpeg"}))
        mock.get(f"{ROAD}/api/tms/v1/stations").mock(return_value=Response(200, json=TMS_STATIONS))
        mock.get(f"{ROAD}/api/tms/v1/stations/20002").mock(return_value=Response(200, json=TMS_20002))
        mock.get(f"{ROAD}/api/tms/v1/stations/20002/data").mock(return_value=Response(200, json=TMS_20002_DATA))
        mock.get(f"{ROAD}/api/traffic-message/v2/traffic-announcements").mock(return_value=Response(200, json=ANNOUNCEMENTS))
        mock.get(f"{ROAD}/api/traffic-message/v2/roadworks").mock(return_value=Response(200, json=ROADWORKS))
        mock.get(f"{ROAD}/api/traffic-message/v2/messages/GUID50474231").mock(
            return_value=Response(200, json={"type": "FeatureCollection", "features": [ROADWORKS["features"][0]]}))
        mock.get(f"{ROAD}/api/weather/v2/forecast-sections").mock(return_value=Response(200, json=FORECAST_SECTIONS))
        mock.get(f"{ROAD}/api/weather/v2/forecast-sections/forecasts").mock(return_value=Response(200, json=FORECASTS))
        yield mock


@pytest.fixture
async def server(api):
    client = DigitrafficClient(user_agent="digitraffic-mcp-tests")
    yield build_server(client, ["road"])
    await client.aclose()
