"""CarJam-local privacy protection for SDK validation and HTTP requests."""

from typing import Any

import aiohttp
from autohive_integrations_sdk import (
    ExecutionContext,
    FetchResponse,
    HTTPError,
    Integration,
    IntegrationResult,
    RateLimitError,
    ResultType,
)


class CarJamIntegration(Integration):
    """Keep SDK validation rules while excluding rejected values from results."""

    async def execute_action(self, name: str, inputs: dict[str, Any], context: ExecutionContext) -> IntegrationResult:
        result = await super().execute_action(name, inputs, context)
        if result.type == ResultType.VALIDATION_ERROR:
            source = result.result.get("source", "legacy")
            messages = {
                "auth": "CarJam authentication validation failed. Check the configured credentials.",
                "input": "CarJam input validation failed. Check the action inputs.",
                "output": "CarJam returned data that does not match the action output schema.",
            }
            result.result = {
                "message": messages.get(source, "CarJam action validation failed."),
                "property": None,
                "value": None,
                "source": source,
            }
        return result


async def request(
    context: ExecutionContext,
    url: str,
    *,
    method: str = "GET",
    params: dict[str, Any] | None = None,
    data: Any = None,
    content_type: str | None = None,
    headers: dict[str, str] | None = None,
) -> FetchResponse:
    """Make one request without SDK logging, redirects or connection replay.

    CarJam returns application errors in JSON, including HTTP 200 responses.
    Parse those bodies for the handler, but never log them or put them in
    exception messages. Sessions close on every success and failure path.
    """
    request_headers = dict(headers or {})
    if content_type:
        request_headers["Content-Type"] = content_type
    try:
        async with aiohttp.ClientSession() as session:
            if not hasattr(session, "_retry_connection"):
                raise ValueError("CarJam transport cannot disable automatic request replay.")
            session._retry_connection = False
            async with session.request(
                method=method,
                url=url,
                params=params,
                data=data,
                headers=request_headers,
                timeout=aiohttp.ClientTimeout(total=context.config.get("timeout", 30)),
                allow_redirects=False,
                raise_for_status=False,
                ssl=True,
            ) as response:
                if response.status == 429:
                    try:
                        delay = int(response.headers.get("Retry-After", "60"))
                    except (TypeError, ValueError):
                        delay = None
                    raise RateLimitError(delay, 429, "CarJam rate limit reached.")
                if "application/json" in response.headers.get("Content-Type", ""):
                    body = await response.json()
                elif 200 <= response.status < 300:
                    body = await response.text()
                else:
                    body = None
                if not 200 <= response.status < 300:
                    raise HTTPError(response.status, "CarJam HTTP request failed.", body)
                return FetchResponse(response.status, {}, body)
    except HTTPError:
        raise
    except (aiohttp.ClientError, TimeoutError):
        raise aiohttp.ClientError("CarJam connection failed or timed out.") from None
    except (ValueError, UnicodeError):
        raise ValueError("CarJam returned invalid response data or headers.") from None
