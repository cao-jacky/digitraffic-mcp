# Digitraffic MCP server at digitraffic-mcp.jacky.sh

Deploys this repo on cloud-lab behind its **own** GitHub-login gateway, the same way as the Bring MCP. The hostname is deliberately `digitraffic-mcp` rather than `road-mcp`, so rail and marine can be switched on later without a new host, OAuth app or connector.

```
Claude ──► Caddy + CrowdSec ──► mcp-auth-digitraffic ──(adds bearer token)──► digitraffic-mcp ──► tie.digitraffic.fi
       digitraffic-mcp.jacky.sh  GitHub login, cao-jacky only                no ports, network "mcp-digitraffic"   weathercam.digitraffic.fi
```

**Risk profile:** this is the lowest-risk MCP so far. It is read-only, holds no credentials apart from the gateway's bearer token, and only reads public open data. It still needs internet egress (to `tie.digitraffic.fi` and `weathercam.digitraffic.fi`), so like Bring it gets its own small network rather than `mcp-internal`.

---

## Step 0: Preparation

1. **DNS:** add a grey-cloud `A` record for `digitraffic-mcp` pointing at cloud-lab.
2. **Third GitHub OAuth App** (one callback URL per app):
   - Name `cloud-lab Digitraffic MCP`, homepage `https://digitraffic-mcp.jacky.sh`
   - Callback `https://digitraffic-mcp.jacky.sh/.auth/github/callback`
   - Generate a client secret.
3. **Token:** `openssl rand -hex 32`

## Step 1: Code and secrets

```bash
sudo mkdir -p /opt/mcp-digitraffic/auth-data && sudo chown -R jacky: /opt/mcp-digitraffic && cd /opt/mcp-digitraffic
git clone https://github.com/cao-jacky/digitraffic-mcp.git
git -C digitraffic-mcp log -1 --format='%h %cs %s'

cat > .env.digitraffic <<'EOF'
MCP_AUTH_TOKEN=paste-the-openssl-token
EOF

cat > .env.auth <<'EOF'
GITHUB_CLIENT_ID=third-app-client-id
GITHUB_CLIENT_SECRET=third-app-secret
PROXY_BEARER_TOKEN=paste-the-same-openssl-token
EOF
chmod 600 .env.*
```

## Step 2: `/opt/mcp-digitraffic/compose.yaml`

Use the same `TRUSTED_PROXIES` subnet as the other MCP stacks.

```yaml
services:
  digitraffic-mcp:
    build: ./digitraffic-mcp
    image: digitraffic-mcp:local
    container_name: digitraffic-mcp
    restart: unless-stopped
    env_file: .env.digitraffic
    environment:
      DIGITRAFFIC_DOMAINS: road           # later: road,rail,marine
      DIGITRAFFIC_USER: cloud-lab-digitraffic-mcp
      MCP_ALLOWED_HOSTS: "digitraffic-mcp:*,digitraffic-mcp.jacky.sh,digitraffic-mcp.jacky.sh:*"
    read_only: true
    tmpfs: [/tmp]
    cap_drop: [ALL]
    security_opt: ["no-new-privileges:true"]
    mem_limit: 256m
    memswap_limit: 256m
    pids_limit: 100
    networks: [mcp-digitraffic]

  mcp-auth-digitraffic:
    image: ghcr.io/sigbit/mcp-auth-proxy:latest   # same tag as the other gateways
    container_name: mcp-auth-digitraffic
    restart: unless-stopped
    env_file: .env.auth
    environment:
      EXTERNAL_URL: https://digitraffic-mcp.jacky.sh
      NO_AUTO_TLS: "true"
      LISTEN: ":80"
      DATA_PATH: /data
      GITHUB_ALLOWED_USERS: cao-jacky
      TRUSTED_PROXIES: 172.18.0.0/16      # your edge subnet
      CONSENT_TITLE: "Connect Claude to Digitraffic"
      CONSENT_DESCRIPTION: "Claude will be able to read live Finnish road weather, cameras, traffic flow and traffic messages. Read-only."
    command: ["http://digitraffic-mcp:8000"]
    volumes:
      - ./auth-data:/data
    security_opt: ["no-new-privileges:true"]
    networks: [edge, mcp-digitraffic]
    depends_on: [digitraffic-mcp]

networks:
  edge:
    external: true
  mcp-digitraffic:
    name: mcp-digitraffic
```

```bash
cd /opt/mcp-digitraffic && docker compose up -d --build
docker compose ps          # digitraffic-mcp should become (healthy) within ~15 s
```

**Check the backend before going public:**
```bash
# Live check of every tool against the real API (also proves egress works)
docker exec digitraffic-mcp python -m digitraffic_mcp.smoke

# The backend's own auth: health is open, /mcp needs the token
docker exec digitraffic-mcp python -c "import urllib.request as u; print(u.urlopen('http://127.0.0.1:8000/health').read())"
docker exec digitraffic-mcp python -c "
import urllib.request as u, urllib.error as e
try: u.urlopen(u.Request('http://127.0.0.1:8000/mcp', data=b'{}', method='POST'))
except e.HTTPError as x: print(x.code)"    # expect 401
```

If the smoke test shows `ConnectError` everywhere, cloud-lab's firewall is blocking egress from this network; allow HTTPS out to `tie.digitraffic.fi` and `weathercam.digitraffic.fi`.

## Step 3: Caddy

Copy [digitraffic.css](brand/digitraffic.css) to `/opt/edge/brand/`, then add the block from [Caddyfile-digitraffic-site.caddy](brand/Caddyfile-digitraffic-site.caddy) to `/opt/edge/Caddyfile`. It mirrors the Bring block with its own rate-limit zone (`digitraffic_auth`) and upstream.

```bash
cd /opt/edge
docker run --rm --env-file .env -v ./Caddyfile:/etc/caddy/Caddyfile:ro edge-caddy:local caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
docker compose restart caddy
```

## Step 4: Test and connect

```bash
curl -si https://digitraffic-mcp.jacky.sh/mcp | grep -iE '^HTTP|www-authenticate'   # 401 + resource_metadata
curl -s https://digitraffic-mcp.jacky.sh/.well-known/oauth-authorization-server | jq .registration_endpoint
```

If Claude connects but every tool call fails with `421` or "Invalid Host header", the gateway is passing a Host header that isn't listed. Run `docker compose logs digitraffic-mcp | grep -i host` and add that value to `MCP_ALLOWED_HOSTS`.

In Claude, go to **Settings → Connectors → Add custom connector**, call it `cloud-lab Digitraffic`, use `https://digitraffic-mcp.jacky.sh/mcp`, and leave the client fields empty.

**Tool permissions:** every tool is read-only, so "Always allow" for all of them is reasonable. The one thing to know is that traffic message text comes from Fintraffic operators and is passed to Claude as-is; it is a trusted public source, but it is still outside text.

Try: *"What's the road weather on vt1 near Espoo right now?"*, *"Any accidents on Kehä III?"*, *"Show me the camera at Inkoo"*, *"How are the roads between Helsinki and Tampere over the next six hours?"*

## Step 5: Upkeep

- Add `/opt/mcp-digitraffic` to restic (exclude `digitraffic-mcp/`, which is just the clone). The only state is `auth-data/` and the `.env` files.
- Uptime Kuma: monitor `https://digitraffic-mcp.jacky.sh/.well-known/oauth-protected-resource`.
- Update: `git -C digitraffic-mcp pull && docker compose up -d --build`, then rerun the smoke test.
- Digitraffic announces API changes at https://www.digitraffic.fi/en/news. The smoke test is the quickest way to spot a break.
- **Adding rail or marine later:** add the domain module to the repo, set `DIGITRAFFIC_DOMAINS: road,rail`, rebuild. Same host, same connector; Claude picks up the new tools on reconnect. Egress then also needs `rata.digitraffic.fi` or `meri.digitraffic.fi`.
