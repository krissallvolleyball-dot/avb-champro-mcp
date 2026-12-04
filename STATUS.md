# STATUS

## Session 2026-12-04: built (not yet deployed)
Done
- Ported the local `mcp-champro/server.mjs` tool set to the avb-cin7-mcp stack, read-only:
  `champro_product_info`, `champro_inventory`, `champro_order_status`. Sandbox order tool left out.
  (Ported from Champro's API docs; the original server.mjs is on Andrew's PC and wasn't readable
  from the cloud session. Compare tool behaviour against it when testing locally.)
- Error 15 → "Champro hasn't allowlisted this server's IP yet." Bad key → "Champro rejected the API key".
- ScaleKit + @allvolleyball.com allowlist copied from avb-cin7-mcp (same tests).
- render.yaml: `avb-champro-mcp`, Starter, Oregon, locked uv install, `CHAMPRO_API_KEY` sync:false.
- Tests: **97 passed**. Server boots; `/mcp` returns 401 without a token; health path 200.
- Checked against the live Champro API with a dummy key: all three tools return the clean
  "key rejected" message.

Not done / next
1. Create the private GitHub repo and push `main`.
2. ScaleKit: add MCP server `avb-champro` (resource ID → Render env).
3. Render: create from Blueprint, set env vars incl. `CHAMPRO_API_KEY` (dashboard only).
4. Copy Connect > Outbound IP ranges → send to Champro to allowlist.
5. Live tests (JSJ4 product info, FJ56ABM inventory, fake order number) after allowlisting.
   Skipped in the cloud session: Champro only answers allowlisted IPs.
