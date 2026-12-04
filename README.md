# avb-champro-mcp

AVB's hosted, **read-only** Champro Sports connector for Claude ("AVB Champro"). Built the
same way as `avb-cin7-mcp`: Python + FastMCP, ScaleKit login with an @allvolleyball.com
email allowlist, deployed on Render (Starter).

## Tools (read-only)

| Tool | What it does | Champro call |
|---|---|---|
| `champro_product_info(product_master)` | A style's SKUs (config/fabric/color/size), stock + custom MOQ, lead times | `GET /api/Order/ProductInfo` |
| `champro_inventory(skus)` | Stock by warehouse (IL, CA, DR) for up to 100 full SKUs, plus "more expected on" | `POST /api/Order/Inventory` (a read) |
| `champro_order_status(order_number)` | Status, PO, sales ID, carrier/service/tracking per shipment | `GET /api/Order/OrderStatus` |

There is **no** order or sandbox-order tool. The client refuses every Champro call except
the three above before anything leaves the server (`champro_mcp/client.py`, `_ALLOWED_CALLS`).

## Champro gotchas

- **IP allowlist.** Champro only answers allowlisted IPs. Until the Render service's outbound
  IP ranges are on AVB's list (champrosports.com > Account & Contact Info > API Allowed IP
  Addresses), Champro returns error 15 and every tool says:
  *"Champro hasn't allowlisted this server's IP yet."*
- **Wrong key** returns "Customer validation error" → the tools say the key was rejected.
- The key travels as `APICustomerKey` in the query string (GET) or JSON body (POST). The URL is
  never logged, httpx request logging is silenced, and a log filter scrubs the key as a backstop.

## Secrets

`CHAMPRO_API_KEY` lives **only** in Render (service > Environment) and, for local runs, in a
gitignored `.env`. `tests/test_deploy_config.py` fails if a key-shaped GUID shows up in any
tracked file, or if `render.yaml` ever holds a value for it.

## Deploy (Render)

1. Render > New > Blueprint > pick this repo. `render.yaml` creates `avb-champro-mcp`
   (Starter, Oregon, same as avb-cin7-mcp).
2. Environment tab: set `CHAMPRO_API_KEY`, `SCALEKIT_ENVIRONMENT_URL`, `SCALEKIT_RESOURCE_ID`,
   `SERVER_URL=https://avb-champro-mcp.onrender.com` (use the real URL Render gives the service).
3. Service > Connect > **Outbound**: copy the IP ranges and send them to Champro to allowlist.

## ScaleKit

Same tenant/environment as AVB Cin7. Dashboard > MCP Servers > Add MCP Server:
name `avb-champro`, resource identifier = the service URL, dynamic client registration on.
Copy its resource ID into `SCALEKIT_RESOURCE_ID`. The custom access-token claim
`user_email` = `user.email` must exist (the Cin7 server already needed it; it's per environment).
Interceptors stay off; the allowlist is enforced in `champro_mcp/server_http.py`.

## Run tests

```powershell
uv sync
uv run pytest -q
```

## Run locally over stdio (an allowlisted PC only)

```powershell
copy .env.example .env   # then put the key in .env
uv run avb-champro-mcp
```
