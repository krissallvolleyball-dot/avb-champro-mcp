# STATUS

## Live (verified 2026-12-04)
- Render service `avb-champro-mcp` (Starter, Oregon, Blueprint `avb-champro-mcp` → this repo, `main`).
  URL: `https://avb-champro-mcp.onrender.com/mcp`. Claude connector name: "AVB Champro MCP".
- ScaleKit: MCP server `avb-champro` in environment `zx5hqfild7xni` (same as AVB Cin7),
  resource `res_154933846863773698`, server URL = base URL (no `/mcp`), DCR + CIMD on.
- Verified through the hosted connector: JSJ4 product info (92 SKUs, 1 lead time),
  FJ56ABM inventory (IL 1179 / CA 1 / DR 0, more expected 06/01/2027),
  fake order 999999999 → "Champro: Order Status not available."

## Champro IP allowlist (don't remove)
- Render sends from shared Oregon ranges `74.220.48.0/24` and `74.220.56.0/24`.
- Champro's "Allowed IP Addresses" box only accepts single IPs (CIDR was ignored → error 15),
  so it holds all 512 addresses individually, plus `20.218.174.1` and `99.88.251.189` (pre-existing).
- If the connector starts saying "Champro hasn't allowlisted this server's IP yet": check
  Render → service → Connect → Outbound for new ranges and regenerate the list.
  Long-term clean option: a Render dedicated outbound IP (paid) → one address to allowlist.

## Gotchas hit during setup
- Office web filter (TMG) blocked `*.scalekit.dev` sign-in; TMG has since allowed it.
- First Blueprint attempt pointed at the avb-cin7-mcp repo (Render only had access to that repo);
  deleted. Render's GitHub app now has access to both repos.
- Render workspace: the old `avb-cin7` Blueprint shows a "Failed sync" from ~2026-11-19. The live
  Cin7 service is fine; not yet investigated.

## Session 2026-12-04 (2): cleanup
- Inventory: Champro returns `ErrorMessages: ["OK"]` on success; now filtered out of `sku_errors`.
- Tests: **100 passed**.

## Next
- Roll out: send the team note (Settings → Connectors → Add custom connector → URL → sign in).
