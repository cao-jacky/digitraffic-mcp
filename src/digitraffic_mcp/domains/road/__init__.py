"""Road domain: tie.digitraffic.fi (road weather, cameras, traffic flow, traffic messages)."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from ...client import DigitrafficClient
from . import cameras, flow, messages, stations, weather

INSTRUCTIONS = (
    "Road tools (road_*) read live Finnish road data from Fintraffic's Digitraffic: "
    "road weather stations, road condition forecasts, weather cameras, traffic "
    "measurement stations (traffic flow and speeds), and traffic messages "
    "(incidents, roadworks, weight restrictions, exempted transports). "
    "Start with road_find_stations to get station ids by place name, road number "
    "or coordinates. Station names look like 'vt1_Espoo_Nupuri' (vt = main road, "
    "kt = trunk road, st/mt = regional roads; number = road number). Traffic "
    "message text is usually Finnish; translate it for the user. All times are UTC; "
    "convert them to Finnish time (Europe/Helsinki) when answering. Cite "
    "'Fintraffic / digitraffic.fi (CC BY 4.0)' when presenting the data."
)


def register(server: MCPServer, client: DigitrafficClient) -> None:
    stations.register(server, client)
    weather.register(server, client)
    cameras.register(server, client)
    flow.register(server, client)
    messages.register(server, client)
