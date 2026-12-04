# CLAUDE.md

AVB's hosted, read-only Champro connector. Sibling of `krissallvolleyball-dot/avb-cin7-mcp`;
same stack, auth, deploy pattern and working rules. Read README.md for what's here.

## Working with Andrew
- Not a software engineer: explain in plain language. PowerShell, not bash, for anything he runs.
- Blunt, numbers-backed answers; say when unsure.
- Work on a branch. Ask before merging to `main` or deploying (Render auto-deploys `main`).
- Update `STATUS.md` at the end of every session.

## Hard rules
- **Read-only.** Only `GET ProductInfo`, `GET OrderStatus`, `POST Inventory`. Never add
  PlaceOrder or OrderSandBox, not even behind a flag. The sandbox tool lives only in Andrew's
  local `mcp-champro` server.
- **`CHAMPRO_API_KEY` only in Render env vars / local `.env`.** Never in code, logs, tests,
  chat or git. Champro puts it in the URL, so never log URLs.
- Strict TDD, like avb-cin7-mcp: failing test first, then code, then `uv run pytest -q`.
- Match the stack (Python, FastMCP, Starlette, ScaleKit). Don't relitigate.

## Layout
- `champro_mcp/client.py`: the only code that talks to Champro; allowlist of calls, retries, error 15 mapping.
- `champro_mcp/tools.py`: the three tools; never raise, return `{"errors": [{"message": ...}]}`.
- `champro_mcp/server.py` / `server_http.py` / `server_stdio.py`: registration, ScaleKit + allowlist, local.
- `tests/`: `test_server.py` pins the tool set to exactly three.

## Champro API facts (from https://api.champrosports.com docs, checked 2026-12-04)
- Base `https://api.champrosports.com/api/Order/`; every endpoint returns HTTP 200 with an
  `Error` / `ResponseMessage` field on failure.
- Bad key → `"Customer validation error.Please contact CHAMPRO API Support."`
- Non-allowlisted IP → error code 15 (exact wording not documented; matched by code, see
  `is_ip_not_allowlisted`). Confirmed working live on 2026-12-04.
- Success responses can carry `"OK"` in `ErrorMessages` / `ResponseMessage`; treat as no error.
- Champro's allowlist takes single IPs only (no CIDR). See STATUS.md for the Render IP list.
- OrderStatus takes Champro's numeric Sub Order ID, not AVB's PO.
