"""Read-only async client for the Champro Sports API (https://api.champrosports.com).

AVB rules this client enforces:

- **Three read calls only.** `GET ProductInfo`, `GET OrderStatus` and `POST Inventory`
  (Champro uses POST for its inventory lookup; it changes nothing). Every request goes
  through `_send()`, which refuses any other method/path pair before anything touches
  the network. PlaceOrder and OrderSandBox are unreachable. There is no toggle.
- **The key** comes only from `CHAMPRO_API_KEY`. Champro wants it as the
  `APICustomerKey` query param (GET) or body field (POST). It is never logged, never put
  in an error message and never shown by `repr()`. The URL (which holds the key) is never
  logged; `utils.logging` also silences httpx's request logging and scrubs the key from
  every log line as a backstop.
- **Error 15** (this server's IP is not on Champro's allowlist) becomes
  `ChamproIPNotAllowlistedError` with a plain-English message.
- 5xx and network errors retry with backoff (1s, 2s, 4s; 3 attempts), like the Cin7 client.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from typing import Any

import httpx

from .errors import (
    ChamproAPIError,
    ChamproAuthError,
    ChamproIPNotAllowlistedError,
    ChamproReadOnlyError,
)

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://api.champrosports.com/api/Order/"
MAX_RETRIES = 3
DEFAULT_RETRY_DELAYS = [1.0, 2.0, 4.0]

#: The only calls this server can make. Everything else is refused before the network.
_ALLOWED_CALLS = frozenset({("GET", "ProductInfo"), ("GET", "OrderStatus"), ("POST", "Inventory")})

IP_NOT_ALLOWLISTED_MESSAGE = (
    "Champro hasn't allowlisted this server's IP yet. (Champro error code 15.) "
    "Champro must add the Render outbound IP ranges for this service to AVB's API "
    "Allowed IP Addresses. Nothing is wrong with the request itself."
)
AUTH_REJECTED_MESSAGE = (
    "Champro rejected the API key (\"Customer validation error\"). Check CHAMPRO_API_KEY "
    "in the Render dashboard (Environment tab)."
)

#: Fields Champro uses for errors across its endpoints.
_ERROR_TEXT_FIELDS = ("Error", "ResponseMessage", "Message", "ErrorMessage", "ErrorMessages", "RequestErrors", "Response")
_ERROR_CODE_FIELDS = ("ErrorCode", "Code", "ErrorNumber")
#: "15", "E15", "E15:", "Error 15", "Error code 15", "code: 15" -- but not "E3.15", "1500", "15 days".
_ERROR_15 = re.compile(
    r"^\s*E?\s*15\s*(?:[:.\-]\s|$)|\bE15\b(?!\.\d)|\berror\s*(?:code|no\.?|number)?\s*[:#]?\s*15\b(?!\.\d)|\bcode\s*[:#]?\s*15\b(?!\.\d)",
    re.IGNORECASE,
)
_IP_TEXT = re.compile(r"\bIP\b.*\b(allow|permit|authori[sz]|whitelist)", re.IGNORECASE)


def _error_strings(value: Any) -> list[str]:
    """Flatten an error field (string, list of strings, or list of {"Response": ...})."""
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, (int, float)):
        return [str(value)]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _error_strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in _error_strings(v)]
    return []


def is_ip_not_allowlisted(data: Any) -> bool:
    """True if a Champro response body is error 15 (IP not allowlisted)."""
    if isinstance(data, str):
        texts = [data]
    elif isinstance(data, dict):
        for field in _ERROR_CODE_FIELDS:
            if str(data.get(field, "")).strip() == "15":
                return True
        texts = [s for f in _ERROR_TEXT_FIELDS for s in _error_strings(data.get(f))]
    else:
        return False
    return any(_ERROR_15.search(t) or _IP_TEXT.search(t) for t in texts)


def _is_customer_validation_error(data: Any) -> bool:
    if not isinstance(data, dict):
        return False
    texts = [s for f in _ERROR_TEXT_FIELDS for s in _error_strings(data.get(f))]
    return any("customer validation error" in t.lower() for t in texts)


class ChamproClient:
    """Minimal read-only client. Public calls: `get()` and `inventory_lookup()`."""

    def __init__(self, api_key: str, base_url: str = DEFAULT_BASE_URL):
        if not base_url.endswith("/"):
            base_url += "/"
        self.base_url = base_url
        self._api_key = api_key
        self.max_retries = MAX_RETRIES
        self.retry_delays = list(DEFAULT_RETRY_DELAYS)
        # Injection points for tests.
        self._sleep = asyncio.sleep
        self._transport: httpx.AsyncBaseTransport | None = None

    def __repr__(self) -> str:
        return f"ChamproClient(base_url={self.base_url!r}, api_key=<redacted>)"

    @classmethod
    def from_env(cls) -> "ChamproClient":
        key = (os.getenv("CHAMPRO_API_KEY") or "").strip()
        if not key:
            raise ChamproAuthError(
                "CHAMPRO_API_KEY is not set. Add it in the Render dashboard (Environment tab)."
            )
        return cls(key, os.getenv("CHAMPRO_BASE_URL") or DEFAULT_BASE_URL)

    async def get(self, path: str, params: dict[str, Any]) -> Any:
        """GET ProductInfo or OrderStatus. The key is added as `APICustomerKey`."""
        return await self._send("GET", path, params=params)

    async def inventory_lookup(self, body: dict[str, Any]) -> Any:
        """POST Inventory (a read). The key is added to the body as `APICustomerKey`."""
        return await self._send("POST", "Inventory", body=body)

    async def _send(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
    ) -> Any:
        verb = (method or "").strip().upper()
        path = (path or "").strip()
        if (verb, path) not in _ALLOWED_CALLS:
            raise ChamproReadOnlyError(
                f"{verb} {path} refused: AVB's team Champro connector is read-only (product "
                "info, inventory, order status). It cannot place or test orders. This is "
                "deliberate; do not retry."
            )

        if verb == "GET":
            request_kwargs = {"params": {**(params or {}), "APICustomerKey": self._api_key}}
        else:
            request_kwargs = {"json": {"APICustomerKey": self._api_key, **(body or {})}}

        async with httpx.AsyncClient(
            base_url=self.base_url,
            headers={"Accept": "application/json"},
            timeout=httpx.Timeout(60.0, connect=10.0),
            transport=self._transport,
        ) as http:
            response = await self._request_with_retry(http, verb, path, request_kwargs)

        try:
            data = response.json()
        except ValueError:
            data = None

        if is_ip_not_allowlisted(data if data is not None else (response.text or "")):
            logger.warning("Champro %s %s: error 15 (IP not allowlisted)", verb, path)
            raise ChamproIPNotAllowlistedError(IP_NOT_ALLOWLISTED_MESSAGE)
        if _is_customer_validation_error(data):
            logger.warning("Champro %s %s: customer validation error (key rejected)", verb, path)
            raise ChamproAuthError(AUTH_REJECTED_MESSAGE)

        status = response.status_code
        if status >= 400:
            detail = self._scrub((response.text or "")[:300])
            raise ChamproAPIError(f"Champro returned HTTP {status} for {verb} {path}: {detail}")
        if data is None:
            raise ChamproAPIError(f"Champro returned a non-JSON body for {verb} {path}.")
        return data

    def _scrub(self, text: str) -> str:
        return text.replace(self._api_key, "<redacted>") if self._api_key else text

    async def _request_with_retry(
        self, http: httpx.AsyncClient, verb: str, path: str, kwargs: dict[str, Any]
    ) -> httpx.Response:
        last_error: Exception | None = None
        last = self.max_retries - 1
        for attempt in range(self.max_retries):
            try:
                start = time.perf_counter()
                response = await http.request(verb, path, **kwargs)
                logger.debug(
                    "Champro %s %s status=%s elapsed_ms=%.0f",
                    verb, path, response.status_code, (time.perf_counter() - start) * 1000,
                )
            except (httpx.TimeoutException, httpx.NetworkError) as e:
                last_error = e
                # Only the exception type: its text can contain the URL, which holds the key.
                logger.warning("Champro %s %s network error (attempt %d): %s", verb, path, attempt + 1, type(e).__name__)
                if attempt < last:
                    await self._sleep(self.retry_delays[attempt])
                continue

            if response.status_code >= 500 or response.status_code == 429:
                logger.warning("Champro %s %s status=%s (attempt %d)", verb, path, response.status_code, attempt + 1)
                if attempt < last:
                    await self._sleep(self.retry_delays[attempt])
                    continue
                raise ChamproAPIError(
                    f"Champro server error {response.status_code} after {self.max_retries} attempts. Try again shortly."
                )
            return response

        raise ChamproAPIError(
            f"Could not reach Champro after {self.max_retries} attempts ({type(last_error).__name__})."
        )


_client: ChamproClient | None = None


def get_champro_client() -> ChamproClient:
    """Return the process-wide client, building it on first call."""
    global _client
    if _client is None:
        _client = ChamproClient.from_env()
    return _client
