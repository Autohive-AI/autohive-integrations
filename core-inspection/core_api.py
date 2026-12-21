"""Transport and response handling for the Core Inspection site API."""

import base64
import json
import math
from datetime import datetime
from io import BytesIO
from typing import Any
from zipfile import BadZipFile, ZipFile

import aiohttp
from autohive_integrations_sdk import (
    ActionError,
    ActionResult,
    ExecutionContext,
    FetchResponse,
    Integration,
    IntegrationResult,
    ResultType,
)

BASE_URL = "https://api4.coreinspection.com"
MAX_BYTES = 4 * 1024 * 1024  # Allow room for base64 and the result envelope.
PRIVATE_FIELDS = {"autologinurl", "password", "s3objectkey", "azureblobname", "azureerror", "imagestring"}
Result = ActionResult | ActionError
Fields = dict[str, Any]

ERRORS = {
    206: "Core returned only part of the requested data.",
    400: "Check field values, site-specific IDs and required filters.",
    401: "Reconnect with an active Core API or administrator login.",
    403: "This login cannot access the site API. Customer portal logins are unsupported.",
    404: "No matching record or certificate was found.",
    429: "Core is rate limiting requests. Try again later.",
}


class CoreInspectionIntegration(Integration):
    """SDK 2.1 includes rejected values in validation messages, even for credentials."""

    async def execute_action(self, name: str, inputs: Fields, context: ExecutionContext) -> IntegrationResult:
        result = await super().execute_action(name, inputs, context)
        if result.type == ResultType.VALIDATION_ERROR:
            source = result.result["source"]
            result.result["message"] = {
                "auth": "Check the email and password on the Core Inspection connection.",
                "input": "Check the required inputs and field formats for this Core Inspection action.",
                "output": "Core Inspection returned data that did not match the expected format.",
            }.get(source, "Unknown Core Inspection action.")
        return result


async def request(
    context: ExecutionContext,
    path: str,
    *,
    params: Fields | None = None,
) -> FetchResponse | ActionError:
    """Read bounded bytes. SDK 2.1 fetch decodes files as text and logs raw HTTP errors."""
    credentials = context.auth["credentials"]
    pair = f"{credentials['email']}:{credentials['password']}"
    token = base64.b64encode(pair.encode()).decode("ascii")
    # Draft 7 accepts integral floats for integer fields. Core expects integer text.
    query = {
        key: str(int(value)) if isinstance(value, float) and value.is_integer() else str(value)
        for key, value in (params or {}).items()
        if value is not None
    }
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as session:
            async with session.request(
                "GET",
                BASE_URL + path,
                headers={"Authorization": f"Basic {token}"},
                params=query,
                allow_redirects=False,
            ) as response:
                if response.status != 200:
                    reason = ERRORS.get(response.status, "Core rejected the request or is unavailable.")
                    return ActionError(message=f"Core Inspection HTTP {response.status}. {reason}")
                raw = bytearray()
                async for chunk in response.content.iter_chunked(65536):
                    if len(raw) + len(chunk) > MAX_BYTES:
                        return ActionError(message="Core response exceeds 4 MiB. Narrow the request.")
                    raw.extend(chunk)
                return FetchResponse(status=response.status, headers=dict(response.headers), data=bytes(raw))
    except (aiohttp.ClientError, TimeoutError):
        return ActionError(message="Core Inspection could not be reached or the connection ended early.")


def _clean(value: Any) -> Any:
    """Remove private fields and reject numbers that cannot be returned as JSON."""
    if isinstance(value, list):
        return [_clean(item) for item in value]
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items() if k.lower() not in PRIVATE_FIELDS}
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("Non-finite number in Core response")
    return value


async def records(
    context: ExecutionContext,
    path: str,
    *,
    params: Fields | None = None,
    many: bool = False,
    page: int | None = None,
    page_size: int = 200,
) -> Result:
    # The schema checks ISO syntax. Check real calendar dates and times before
    # sending any change, scheduling, completion or approval filter to Core.
    for key, value in (params or {}).items():
        if value is not None and (key == "modifiedDt" or key.startswith("date")):
            try:
                datetime.fromisoformat(value)
            except ValueError:
                return ActionError(message="Use valid ISO 8601 dates and times for Core filters.")
    response = await request(context, path, params=params)
    if isinstance(response, ActionError):
        return response
    try:
        # Core serves JSON with either application/json or text/plain.
        data = json.loads(response.data)
        if isinstance(data, str):
            data = json.loads(data)
        data = _clean(data)
    except (ValueError, RecursionError):
        return ActionError(message="Core returned unreadable JSON.")
    if not many:
        if data is None:
            return ActionError(message="No matching Core record was found.")
        keys = {key.lower() for key in data} if isinstance(data, dict) else set()
        if not keys or keys & {"error", "errors"} or {"title", "status"} <= keys:
            return ActionError(message="Expected a single Core record.")
        return ActionResult(data={"record": data})
    if not isinstance(data, list) or not all(isinstance(row, dict) for row in data):
        return ActionError(message="Expected a list of Core records.")
    output = {"items": data}
    if page is not None:
        headers = {key.lower(): value for key, value in response.headers.items()}
        try:
            pages = int(headers["x-total-pages"])
            more = page < pages
        except (KeyError, ValueError):
            more = len(data) == page_size
        output["next_page"] = page + 1 if more else None
    return ActionResult(data=output)


async def certificate(context: ExecutionContext, path: str, filename: str, params: Fields | None = None) -> Result:
    response = await request(context, path, params=params)
    if isinstance(response, ActionError):
        return response
    raw = response.data
    output: Fields = {}
    if filename.endswith(".zip"):
        try:
            with ZipFile(BytesIO(raw)) as archive:
                if "_errors.txt" in archive.namelist():
                    output["warning"] = "Core could not generate all certificates. See _errors.txt in the ZIP."
        except (BadZipFile, ValueError, NotImplementedError):
            return ActionError(message="Core did not return a certificate ZIP archive.")
        mime = "application/zip"
    else:
        if not raw.startswith(b"%PDF-") or b"%%EOF" not in raw[-1024:]:
            return ActionError(message="Core did not return a PDF certificate.")
        mime = "application/pdf"
    file = {"name": filename, "contentType": mime, "content": base64.b64encode(raw).decode("ascii")}
    output["files"] = [file]
    return ActionResult(data=output)
