"""Read account details from Lightspeed Retail X-Series."""

import re
from importlib import import_module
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

from lightspeed_transport import fetch

lightspeed_integration = Integration.load(Path(__file__).with_name("config.json"))
API_VERSION = "2026-10"
DOMAIN_PREFIX_PATTERN = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", re.ASCII)


def get_domain_prefix(context: ExecutionContext) -> str:
    """Accept only one DNS label from the connection's store metadata."""
    prefix = (context.metadata or {}).get("domain_prefix")
    if not isinstance(prefix, str) or not DOMAIN_PREFIX_PATTERN.fullmatch(prefix):
        raise ValueError("Lightspeed store details are missing or invalid. Reconnect the account.")
    return prefix


@lightspeed_integration.action("get_retailer")
class GetRetailerAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        try:
            domain_prefix = get_domain_prefix(context)
        except ValueError as exc:
            return ActionError(message=str(exc))

        try:
            response = await fetch(
                context,
                f"https://{domain_prefix}.retail.lightspeed.app/api/{API_VERSION}/retailer",
                method="GET",
                headers={"Accept": "application/json"},
            )
        except RateLimitError:
            return ActionError(message="Lightspeed rate limit reached. Wait before trying again.")
        except (ClientError, TimeoutError):
            return ActionError(message="The Lightspeed request was interrupted. Try the read again.")
        except ValueError as exc:
            return ActionError(message=str(exc))
        except HTTPError as exc:
            if exc.status == 401:
                return ActionError(message="Lightspeed rejected the access token. Reconnect the account.")
            if exc.status == 403:
                return ActionError(
                    message="Lightspeed denied access. Reconnect with retailer:read and payment_types:read scopes."
                )
            return ActionError(message=f"Lightspeed request failed with HTTP {exc.status}.")

        payload = response.data
        retailer = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(retailer, dict) or not retailer.get("id"):
            return ActionError(message="Lightspeed returned an invalid retailer response.")
        return ActionResult(data={"retailer": retailer})


# Import action modules for their registration decorators after the instance exists.
import_module("read_actions")
import_module("write_actions")
