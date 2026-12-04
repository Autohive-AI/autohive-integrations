"""CarJam vehicle queries and service availability."""

import asyncio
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
VEHICLE_SECTIONS = (
    "idh",
    "hidh",
    "irh",
    "hirh",
    "ppsr",
    "ppsr_details",
    "money_owing",
    "motfuel",
    "warnings",
    "flood",
    "charges",
)


def connection(context: ExecutionContext) -> tuple[str, dict[str, str], str]:
    """Use only the two documented CarJam hosts."""
    environment = context.auth["credentials"].get("environment", "production")
    headers = dict(TEST_HEADERS) if environment == "test" else {}
    return BASE_URLS[environment], headers, environment


def provider_error(body: dict[str, Any], environment: str) -> ActionError | None:
    """Map provider errors without returning provider text or request URLs."""
    if body.get("scode") == "err-invalid-api-key":
        return ActionError(message="CarJam rejected the API key. Check the key and selected environment.")
    if body.get("scode") == "err-too-many-requests":
        return ActionError(message="CarJam rate limit reached. Wait at least 2 seconds before trying again.")
    if body.get("scode") == "err-motochek-plate-or-vin-not-found":
        if environment == "test":
            return ActionError(
                message=(
                    "CarJam did not find the plate or VIN in its test data. Use a plate from CarJam's test plates list."
                )
            )
        return ActionError(message="CarJam did not find the plate or VIN. A vehicle-not-found charge may apply.")
    if "code" in body or "error" in body or body.get("class") in ("apperror", "wterror"):
        return ActionError(message="CarJam rejected the request. Check your API access, account balance and usage cap.")
    return None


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
                response = await context.fetch(
                    f"{base_url}/api/car/",
                    method="POST",
                    params=params,
                    data=body,
                    content_type="application/x-www-form-urlencoded",
                    headers=headers,
                )
            except RateLimitError:
                return ActionError(message="CarJam rate limit reached. Wait before trying again.")
            except HTTPError as exc:
                return ActionError(message=f"CarJam returned HTTP {exc.status}. Check service status and API access.")
            except (ClientError, TimeoutError):
                return ActionError(
                    message="The CarJam request did not complete. Check API usage before retrying; a charge may apply."
                )

            data = response.data
            if not isinstance(data, dict):
                return ActionError(message="CarJam returned an invalid vehicle response. A charge may apply.")
            if data.get("scode") == "err-too-many-requests" and attempt == 0:
                # This specific response is documented as uncharged. Never retry other application errors.
                await asyncio.sleep(2)
                continue
            error = provider_error(data, environment)
            if error is not None:
                return error
            idh = data.get("idh")
            if not isinstance(idh, dict):
                return ActionError(message="CarJam returned no basic vehicle data. A charge may apply.")
            header = idh.get("header")
            if isinstance(header, dict) and header.get("not_found") in (True, 1, "1", "Y"):
                return ActionError(message="CarJam did not find the vehicle. A vehicle-not-found charge may apply.")
            if not isinstance(idh.get("vehicle"), dict) or not idh["vehicle"]:
                return ActionError(message="CarJam returned no vehicle details. A charge may apply.")
            return ActionResult(
                data={
                    "vehicle_data": {name: data[name] for name in VEHICLE_SECTIONS if name in data},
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

        if not isinstance(response.data, str):
            return ActionError(message="CarJam returned an invalid service status response.")
        try:
            root = fromstring(response.data)
        except (ParseError, DefusedXmlException):
            return ActionError(message="CarJam returned an invalid service status response.")
        if root.tag == "error":
            return ActionError(message="CarJam could not provide service status. Try again later.")
        fields = ("carjam", "mvr", "ppsr", "alive")
        values = {name: root.findtext(name) for name in fields}
        if root.tag != "message" or any(value not in ("0", "1") for value in values.values()):
            return ActionError(message="CarJam returned an incomplete service status response.")
        return ActionResult(
            data={
                **{name: value == "1" for name, value in values.items()},
                "environment": environment,
                "attribution": ATTRIBUTION,
            }
        )
