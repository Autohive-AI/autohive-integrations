"""HTTP transport that keeps provider data out of diagnostics and sends once."""

from typing import Any

import aiohttp
from autohive_integrations_sdk import ExecutionContext, FetchResponse, HTTPError, RateLimitError


async def _single_attempt(request: aiohttp.ClientRequest, handler: aiohttp.ClientHandlerType) -> aiohttp.ClientResponse:
    try:
        return await handler(request)
    except (aiohttp.ClientOSError, aiohttp.ServerDisconnectedError):
        # aiohttp retries these subclasses for PUT, even without an SDK retry.
        # The base exception bypasses that retry without changing session internals.
        raise aiohttp.ClientConnectionError("Lightspeed connection interrupted.") from None


async def fetch(
    context: ExecutionContext,
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    json: Any = None,
) -> FetchResponse:
    """Use SDK result/error types, but never its raw-body or URL error logging."""
    token = context.auth["credentials"]["access_token"]
    request_headers = {**(headers or {}), "Authorization": f"Bearer {token}"}
    timeout = aiohttp.ClientTimeout(total=context.config.get("timeout", 30))
    try:
        async with aiohttp.ClientSession(timeout=timeout, middlewares=(_single_attempt,)) as session:
            async with session.request(
                method, url, headers=request_headers, json=json, allow_redirects=False
            ) as response:
                # Do not read failed response bodies or keep sensitive response headers.
                if response.status == 429:
                    try:
                        retry_after = max(0, int(response.headers.get("Retry-After", "60")))
                    except ValueError:
                        retry_after = 60
                    raise RateLimitError(retry_after, 429, "Lightspeed rate limit reached.")
                if not 200 <= response.status < 300:
                    raise HTTPError(response.status, f"Lightspeed request failed with HTTP {response.status}.")
                try:
                    data = await response.json() if response.status != 204 else None
                except (ValueError, aiohttp.ContentTypeError):
                    raise ValueError(
                        "Lightspeed returned an invalid JSON response. Check the store before retrying a write."
                    ) from None
                return FetchResponse(status=response.status, headers={}, data=data)
    except (aiohttp.ClientError, TimeoutError):
        # Client exceptions can include the full URL, headers, or response text.
        raise aiohttp.ClientConnectionError(
            "Lightspeed request interrupted. Check the store before retrying."
        ) from None
