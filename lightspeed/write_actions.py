"""Create and update customers and create OPEN supplier stock orders."""

from decimal import Decimal
from functools import wraps
from typing import Any, Awaitable, Callable

from aiohttp import ClientError
from autohive_integrations_sdk import (
    ActionError,
    ActionHandler,
    ActionResult,
    ExecutionContext,
    HTTPError,
    RateLimitError,
)

from lightspeed_integration import API_VERSION, get_domain_prefix, lightspeed_integration
from read_actions import _record, _record_id, _request

# Writable CustomerBase fields. Do not echo balances, IDs, timestamps, or version.
CUSTOMER_FIELDS = frozenset(
    "company_name custom_field_1 custom_field_2 custom_field_3 custom_field_4 customer_code "
    "customer_group_id date_of_birth do_not_email email enable_loyalty enable_promotional_sms fax "
    "first_name gender last_name mobile note on_account_limit phone physical_address_1 physical_address_2 "
    "physical_city physical_country_id physical_postcode physical_state physical_suburb postal_address_1 "
    "postal_address_2 postal_city postal_country_id postal_postcode postal_state postal_suburb "
    "tax_id twitter website".split()
)
NON_NULL_CUSTOMER_FIELDS = frozenset(
    {"customer_code", "customer_group_id", "date_of_birth", "do_not_email", "enable_loyalty", "enable_promotional_sms"}
)
WriteFunction = Callable[[ActionHandler, dict[str, Any], ExecutionContext], Awaitable[ActionResult | ActionError]]


async def _write_request(context: ExecutionContext, path: str, method: str, body: dict[str, Any] | None = None) -> Any:
    """Use the real SDK transport with no automatic retry of uncertain mutations."""
    url = f"https://{get_domain_prefix(context)}.retail.lightspeed.app/api/{API_VERSION}{path}"
    async with ExecutionContext(
        auth=context.auth,
        metadata=context.metadata,
        logger=context.logger,
        request_config={**context.config, "max_retries": 0},
    ) as write_context:
        response = await write_context.fetch(url, method=method, headers={"Accept": "application/json"}, json=body)
    return response.data


def _write_action(function: WriteFunction) -> WriteFunction:
    @wraps(function)
    async def execute(
        self: ActionHandler, inputs: dict[str, Any], context: ExecutionContext
    ) -> ActionResult | ActionError:
        try:
            return await function(self, inputs, context)
        except RateLimitError:
            return ActionError(message="Lightspeed rate limit reached. No automatic retry was made.")
        except HTTPError as exc:
            if exc.status in {401, 403}:
                return ActionError(message="Lightspeed denied access. Reconnect with the required write scopes.")
            if exc.status >= 500:
                return ActionError(
                    message=f"Lightspeed returned HTTP {exc.status}. The change may have completed. "
                    "Check the store before retrying."
                )
            return ActionError(
                message=f"Lightspeed rejected the request with HTTP {exc.status}. No automatic retry was made."
            )
        except (ClientError, TimeoutError):
            return ActionError(
                message="The Lightspeed request was interrupted. The change may have completed. "
                "Check the store before retrying."
            )
        except ValueError as exc:
            return ActionError(message=str(exc))

    return execute


def _write_record(payload: Any, label: str) -> dict[str, Any]:
    try:
        return _record(payload, label)
    except ValueError:
        raise ValueError(
            f"Lightspeed returned an invalid {label} response after the write. "
            "The change may have completed. Check the store before retrying."
        ) from None


@lightspeed_integration.action("create_customer")
class CreateCustomerAction(ActionHandler):
    @_write_action
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult:
        customer = inputs["customer"]
        payload = await _write_request(context, "/customers", "POST", customer)
        return ActionResult(data={"customer": _write_record(payload, "customer")})


@lightspeed_integration.action("update_customer")
class UpdateCustomerAction(ActionHandler):
    @_write_action
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult:
        customer_id = _record_id(inputs["customer_id"])
        changes = inputs["changes"]
        current = _record(await _request(context, f"/customers/{customer_id}"), "customer")
        if current["id"] != customer_id:
            raise ValueError("Lightspeed returned a different customer. No update was sent.")
        body = {
            key: value
            for key, value in current.items()
            if key in CUSTOMER_FIELDS and (value is not None or key not in NON_NULL_CUSTOMER_FIELDS)
        }
        body.update(changes)
        if not {"first_name", "last_name"}.issubset(body):
            raise ValueError("The existing customer is missing required name fields. No update was sent.")
        customer = _write_record(await _write_request(context, f"/customers/{customer_id}", "PUT", body), "customer")
        if customer["id"] != customer_id:
            raise ValueError(
                "Lightspeed returned a different customer after the update. Check the store before retrying."
            )
        return ActionResult(data={"customer": customer})


def _order_items(products: list[dict[str, Any]]) -> list[dict[str, Any]]:
    items = []
    seen = set()
    for product in products:
        product_id = _record_id(product["product_id"])
        if product_id in seen:
            raise ValueError("Each product may appear only once in a stock order.")
        seen.add(product_id)
        count = Decimal(str(product["count"]))
        if not count.is_finite() or count <= 0:
            raise ValueError("Stock-order quantities must be finite and greater than zero.")
        item = {"product_id": product_id, "count": format(count, "f")}
        if "cost" in product:
            cost = Decimal(str(product["cost"]))
            if not cost.is_finite() or cost < 0:
                raise ValueError("Stock-order costs must be finite and non-negative.")
            item["cost"] = format(cost, "f")
        items.append(item)
    return items


@lightspeed_integration.action("create_stock_order")
class CreateStockOrderAction(ActionHandler):
    @_write_action
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        items = _order_items(inputs["products"])
        order = {
            "name": inputs["name"],
            "outlet_id": _record_id(inputs["outlet_id"]),
            "type": "SUPPLIER",
            "status": "OPEN",
        }
        if supplier_id := inputs.get("supplier_id"):
            order["supplier_id"] = _record_id(supplier_id)
        if reference := inputs.get("reference"):
            order["reference"] = reference
        created = _write_record(await _write_request(context, "/consignments", "POST", {"data": order}), "stock order")
        try:
            order_id = _record_id(created["id"])
        except ValueError:
            raise ValueError(
                "Lightspeed returned an invalid order ID after creation. Check the store before retrying."
            ) from None
        if created.get("type") != "SUPPLIER" or created.get("status") != "OPEN":
            return ActionError(
                message=f"Stock order {order_id} was created with an unexpected type or status. "
                "No items were added. Inspect this order before retrying."
            )
        confirmed = []
        try:
            for item in items:
                payload = await _write_request(context, f"/consignments/{order_id}/products", "POST", {"data": item})
                value = payload.get("data") if isinstance(payload, dict) else None
                if not isinstance(value, dict) or value.get("product_id") != item["product_id"]:
                    raise ValueError("Invalid order-item acknowledgement.")
                confirmed.append(value)
        except (HTTPError, ClientError, TimeoutError, ValueError):
            return ActionError(
                message=f"Stock order {order_id} was created. Only {len(confirmed)} of {len(items)} "
                "item requests were confirmed; the last request may have completed. "
                "Do not create another order. Inspect this order before retrying any items."
            )
        return ActionResult(data={"stock_order": created, "products": confirmed, "products_count": len(confirmed)})
