# digitraffic-mcp

A read-only [MCP](https://modelcontextprotocol.io) server for Fintraffic's [Digitraffic](https://www.digitraffic.fi/en/) open data. It covers Finnish **road** data today and is built so that rail and marine can be added later as separate modules.

Digitraffic is free, needs no API key, and is licensed under CC BY 4.0. Data: © Fintraffic / digitraffic.fi.

## Tools (road)

| Tool | What it answers |
|---|---|
| `road_find_stations` | Find road weather stations, weather cameras or traffic measurement (TMS) stations by place name, road number or distance from a point |
| `road_weather` | Latest readings at a road weather station (or the nearest to a point): air and road temperature, surface condition, wind, rain, visibility |
| `road_conditions_forecast` | Road condition forecast (now, +2h … +12h) per road section, by road number and/or point |
| `road_camera` | A weather camera station's views (presets) and image URLs |
| `road_camera_image` | The latest image from one camera view, returned as an image so the model can look at it |
| `road_traffic_flow` | Live vehicles per hour and average speeds in each direction, versus free-flow speed |
| `road_traffic_messages` | Current incidents and announcements, roadworks, weight restrictions or oversized transports, filtered by road, municipality, words or distance |
| `road_traffic_message` | Full details of one traffic message |

Every tool is marked read-only. The server never writes anything anywhere.

APIs used (all on `tie.digitraffic.fi`): `weather/v2` stations, data and forecast sections; `weathercam/v1`; `tms/v1`; `traffic-message/v2`. Camera images come from `weathercam.digitraffic.fi`. The v1 weather forecast and v1 traffic-message APIs were deprecated in October 2026 and are deliberately not used.

## Layout and adding rail or marine

```
src/digitraffic_mcp/
  client.py        shared HTTP client: Digitraffic-User header, gzip, TTL cache, errors; base URLs for road/rail/marine
  geo.py           distance and bounding-box helpers
  server.py        builds the server from the enabled domains; HTTP auth and health
  smoke.py         live smoke test
  domains/
    __init__.py    DOMAINS registry
    road/          road tools (road_*)
```

To add rail later: create `domains/rail/` with `INSTRUCTIONS` and `register(server, client)`, prefix its tools `rail_`, add it to `DOMAINS`, and set `DIGITRAFFIC_DOMAINS=road,rail`. Use `client.get_json("rail", "/api/v1/...")`. The rail API also has GraphQL and MQTT; start with REST.

## Configuration

| Variable | Default | Notes |
|---|---|---|
| `DIGITRAFFIC_DOMAINS` | `road` | Comma-separated |
| `DIGITRAFFIC_USER` | `digitraffic-mcp` | Sent as `Digitraffic-User`. Name the app, never a person |
| `MCP_TRANSPORT` | `http` | Or `stdio` for local use |
| `MCP_HTTP_HOST` / `MCP_HTTP_PORT` | `0.0.0.0` / `8000` | |
| `MCP_AUTH_TOKEN` | (required in http) | Bearer token, at least 32 characters, checked in constant time |
| `MCP_ALLOWED_HOSTS` | `digitraffic-mcp:*,localhost:*,127.0.0.1:*` | Host headers accepted (DNS-rebinding protection). Requests with a browser `Origin` header are refused |
| `MCP_ALLOW_NO_AUTH` | unset | `1` allows http without a token, for local testing only |

The MCP endpoint is `/mcp` (streamable HTTP, stateless, JSON responses). `/health` needs no token.

## Running

```bash
# Docker
export MCP_AUTH_TOKEN=$(openssl rand -hex 32)
docker compose up -d --build
docker exec digitraffic-mcp python -m digitraffic_mcp.smoke    # live check of every tool

# Local, stdio (e.g. Claude Desktop / Claude Code)
pip install .
MCP_TRANSPORT=stdio digitraffic-mcp
```

Deployment behind an OAuth gateway on a VPS: see [docs/cloud-lab.md](docs/cloud-lab.md).

## Tests

```bash
pip install -e ".[dev]"
pytest
```

Unit tests use recorded response shapes and need no network. `python -m digitraffic_mcp.smoke` checks the real API.

## Being a good API citizen

Digitraffic caches most responses for about a minute, so the server caches live data for 60 s, forecasts for 5 minutes and station lists for 6 hours, and shares that cache between sessions. Station lists for all of Finland are fetched once and searched locally.
