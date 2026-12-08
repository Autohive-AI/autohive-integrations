"""CarJam vehicle queries and service availability."""

import asyncio
import re
from pathlib import Path
from typing import Any

from aiohttp import ClientError
from autohive_integrations_sdk import (
    ActionError,
    ActionHandler,
    ActionResult,
    ExecutionContext,
    HTTPError,
    Integration,
    RateLimitError,
)
from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import ParseError, fromstring

carjam_api = Integration.load(Path(__file__).with_name("config.json"))

BASE_URLS = {
    "production": "https://www.carjam.co.nz",
    "test": "https://test.carjam.co.nz",
}
ATTRIBUTION = "Data supplied by CarJam – carjam.co.nz"
# Public HTTP Basic credentials documented by CarJam for its test site.
TEST_HEADERS = {"Authorization": "Basic dGVzdDp0ZXN0"}
BASE_SECTIONS = ("idh", "hidh", "charges")
PRODUCT_SECTIONS = {
    "rucs": ("irh", "hirh"),
    "ppsr": ("ppsr", "ppsr_details", "money_owing"),
    "motfuel": ("motfuel",),
    "warnings": ("warnings",),
    "fws": ("flood",),
}


def connection(context: ExecutionContext) -> tuple[str, dict[str, str], str]:
    """Use only the two documented CarJam hosts."""
    environment = context.auth["credentials"].get("environment", "production")
    headers = dict(TEST_HEADERS) if environment == "test" else {}
    return BASE_URLS[environment], headers, environment


def provider_error(body: dict[str, Any], environment: str) -> ActionError | None:
    """Map provider errors without returning provider text or request URLs."""
    has_error = "error" in body
    if isinstance(body.get("error"), dict):
        body = body["error"]
    if body.get("scode") == "err-invalid-api-key":
        return ActionError(message="CarJam rejected the API key. Check the key and selected environment.")
    if body.get("scode") == "err-too-many-requests":
        return ActionError(message="CarJam rate limit reached. Wait at least 2 seconds before trying again.")
    if missing_vehicle(body):
        return vehicle_not_found(environment)
    if body.get("scode") or "code" in body or has_error or body.get("class") in ("apperror", "wterror"):
        return ActionError(message="CarJam rejected the request. Check your API access, account balance and usage cap.")
    return None


def missing_vehicle(body: dict[str, Any]) -> bool:
    """Recognise missing vehicles without exposing provider text or guessing from generic errors."""
    code = body.get("scode")
    if code in ("err-invalid-api-key", "err-too-many-requests"):
        return False
    if code == "err-motochek-plate-or-vin-not-found":
        return True
    message = body.get("message")
    return (
        isinstance(message, str)
        and re.fullmatch(
            r"(?:plate(?: or vin)?|vin|vehicle)(?:\s+['\"]?[a-z0-9-]{1,20}['\"]?)?\s+"
            r"(?:does not exist|(?:was )?not found)[.!]?",
            message.strip(),
            re.IGNORECASE,
        )
        is not None
    )


def vehicle_not_found(environment: str) -> ActionError:
    if environment == "test":
        return ActionError(
            message="No vehicle was found for the supplied plate or VIN in CarJam's test data. "
            "Use a plate from CarJam's test plates list."
        )
    return ActionError(
        message="No vehicle was found for the supplied plate or VIN. A vehicle-not-found charge may apply."
    )


def vehicle_error(message: str, environment: str) -> ActionError:
    """Never imply that test data can incur a production lookup charge."""
    if environment == "production":
        message += " Check API usage before retrying; a charge may apply."
    return ActionError(message=message)


def http_error(error: HTTPError, environment: str) -> ActionError:
    """Use status numbers only; SDK exception text and headers may contain personal data."""
    body = error.response_data
    if isinstance(body, dict):
        body = body.get("error", body)
    if isinstance(body, dict) and missing_vehicle(body):
        return vehicle_not_found(environment)
    if error.status == 401:
        return ActionError(message="CarJam authentication failed. Check the API key and selected environment.")
    if error.status == 403:
        return ActionError(
            message="CarJam denied access. Check Development Connection approval, product access and IP restrictions."
        )
    if error.status == 404:
        return ActionError(message="The CarJam API endpoint was not found. Check the environment and service status.")
    if error.status >= 500:
        return vehicle_error(f"CarJam service error (HTTP {error.status}). Try again later.", environment)
    return vehicle_error(
        f"CarJam rejected the request (HTTP {error.status}). Check the inputs and API access.", environment
    )


@carjam_api.action("get_vehicle")
class GetVehicleAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        if inputs.get("include_past_plate_ppsr", False) and not inputs.get("include_ppsr", False):
            return ActionError(message="Set include_ppsr=true to search past plates for money owing.")
        base_url, headers, environment = connection(context)
        params = {
            "plate": inputs["plate"].replace(" ", "").upper(),
            "f": "json",
            "basic": "1",
            "translate": "1",
            "charges": "1",
            "owner": "0",
            "owners": "0",
            "cache": "-1 day" if inputs.get("use_cache", False) else "0",
            "ppsr": "1" if inputs.get("include_ppsr", False) else "0",
            "ppsrh": "1" if inputs.get("include_past_plate_ppsr", False) else "0",
            "rucs": "1" if inputs.get("include_ruc_history", False) else "0",
            "motfuel": "1" if inputs.get("include_fuel_info", False) else "0",
            "warnings": "1" if inputs.get("include_warnings", False) else "0",
            "fws": "1" if inputs.get("include_damage_warnings", False) else "0",
        }
        # Product flags use query parameters; authentication also accepts a form field.
        # Keep the key out of URLs and URL-based SDK error logs.
        body = {"key": context.auth["credentials"]["api_key"]}
        for attempt in range(2):
            try:
                # A transport retry can repeat a charge after an uncertain response.
                # Keep the caller's configuration unchanged for other actions.
                async with ExecutionContext(
                    auth=context.auth,
                    request_config={**context.config, "max_retries": 0},
                    metadata=context.metadata,
                    logger=context.logger,
                ) as vehicle_context:
                    response = await vehicle_context.fetch(
                        f"{base_url}/api/car/",
                        method="POST",
                        params=params,
                        data=body,
                        content_type="application/x-www-form-urlencoded",
                        headers=headers,
                    )
            except RateLimitError as exc:
                delay = exc.retry_after
                if isinstance(delay, int) and not isinstance(delay, bool) and 0 <= delay <= 86400:
                    return ActionError(message=f"CarJam rate limit reached. Wait at least {max(2, delay)} seconds.")
                return ActionError(message="CarJam rate limit reached. Wait before trying again.")
            except HTTPError as exc:
                return http_error(exc, environment)
            except (ClientError, TimeoutError):
                return vehicle_error("The CarJam request did not complete. Check service status.", environment)
            except ValueError:
                return vehicle_error("CarJam returned invalid response data or headers. Try again later.", environment)

            data = response.data
            if not isinstance(data, dict):
                return vehicle_error("CarJam returned an invalid vehicle response. Try again later.", environment)
            if data.get("scode") == "err-too-many-requests" and attempt == 0:
                # This specific response is documented as uncharged. Never retry other application errors.
                await asyncio.sleep(2)
                continue
            break

        error = provider_error(data, environment)
        if error is not None:
            return error
        idh = data.get("idh")
        if not isinstance(idh, dict):
            return vehicle_error("CarJam returned no basic vehicle data. Check service status.", environment)
        header = idh.get("header")
        if isinstance(header, dict) and header.get("not_found") in (True, 1, "1", "Y"):
            return vehicle_not_found(environment)
        if isinstance(header, dict) and header.get("not_assigned") in (True, 1, "1", "Y"):
            return vehicle_error("CarJam reports that this plate is not assigned to a vehicle.", environment)
        if not isinstance(idh.get("vehicle"), dict) or not idh["vehicle"]:
            return vehicle_error("CarJam returned no vehicle details. Check the plate or VIN.", environment)
        sections = list(BASE_SECTIONS)
        for product, product_sections in PRODUCT_SECTIONS.items():
            if params[product] == "1":
                sections.extend(product_sections)
        return ActionResult(
            data={
                "vehicle_data": {name: data[name] for name in sections if name in data},
                "environment": environment,
                "attribution": ATTRIBUTION,
            }
        )


@carjam_api.action("get_service_status")
class GetServiceStatusAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        base_url, headers, environment = connection(context)
        try:
            response = await context.fetch(f"{base_url}/api/availability/", method="GET", headers=headers)
        except HTTPError as exc:
            return ActionError(message=f"CarJam service status returned HTTP {exc.status}.")
        except (ClientError, TimeoutError):
            return ActionError(message="Could not connect to the CarJam service status endpoint.")
        except ValueError:
            return ActionError(message="CarJam returned invalid service status data or headers. Try again later.")

        if not isinstance(response.data, str):
            return ActionError(message="CarJam returned an invalid service status response.")
        try:
            root = fromstring(response.data, forbid_dtd=True)
        except (ParseError, DefusedXmlException):
            return ActionError(message="CarJam returned an invalid service status response.")
        if root.tag == "error":
            return ActionError(message="CarJam could not provide service status. Try again later.")
        fields = ("carjam", "mvr", "ppsr", "alive")
        values = {name: (root.findtext(name) or "").strip() for name in fields}
        if (
            root.tag != "message"
            or any(len(root.findall(name)) != 1 for name in fields)
            or any(value not in ("0", "1") for value in values.values())
        ):
            return ActionError(message="CarJam returned an incomplete service status response.")
        if (values["alive"] == "1") != all(values[name] == "1" for name in ("carjam", "mvr", "ppsr")):
            return ActionError(message="CarJam returned conflicting service status values. Try again later.")
        return ActionResult(
            data={
                **{name: value == "1" for name, value in values.items()},
                "environment": environment,
                "attribution": ATTRIBUTION,
            }
        )
