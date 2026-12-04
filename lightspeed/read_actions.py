"""Read product, inventory, sale, customer, and supplier-order records."""

from datetime import UTC, datetime
from functools import wraps
from typing import Any, Awaitable, Callable
from urllib.parse import urlencode
from uuid import UUID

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
from lightspeed_transport import fetch


async def _request(
    context: ExecutionContext, path: str, *, params: dict[str, Any] | None = None, body: dict[str, Any] | None = None
) -> Any:
    url = f"https://{get_domain_prefix(context)}.retail.lightspeed.app/api/{API_VERSION}{path}"
    if params:
        # SDK fetch JSON-encodes array params. Lightspeed requires repeated form keys.
        pairs = [
            (key, str(value).lower() if isinstance(value, bool) else value)
            for key, value in params.items()
            if value is not None
        ]
        url += "?" + urlencode(pairs, doseq=True)
    kwargs: dict[str, Any] = {"method": "GET", "headers": {"Accept": "application/json"}}
    if body is not None:
        kwargs.update(method="POST", json=body)
    response = await fetch(context, url, **kwargs)
    return response.data


def _record_id(value: str) -> str:
    try:
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError):
        raise ValueError("Record IDs must be valid UUIDs.") from None


def _record(payload: Any, label: str) -> dict[str, Any]:
    value = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(value, dict) or not value.get("id"):
        raise ValueError(f"Lightspeed returned an invalid {label} response.")
    return value


def _includes(payload: Any) -> dict[str, Any]:
    value = payload.get("includes", {}) if isinstance(payload, dict) else {}
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError("Lightspeed returned invalid related records.")
    return value


def _validate_bounds(inputs: dict[str, Any]) -> None:
    if "after" in inputs and "before" in inputs and inputs["after"] >= inputs["before"]:
        raise ValueError("after must be less than before.")


def _cursor_params(inputs: dict[str, Any]) -> dict[str, Any]:
    return {"page_size": inputs.get("page_size", 100), "after": inputs.get("after")}


def _version_page(payload: Any, key: str, *, after: int | None = None, raw: bool = False) -> dict[str, Any]:
    items = payload if raw else payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
        raise ValueError("Lightspeed returned an invalid collection response.")
    versions = [item["version"] for item in items if type(item.get("version")) is int]
    version = payload.get("version") if isinstance(payload, dict) else None
    if not isinstance(version, dict):
        version = {"min": min(versions) if versions else None, "max": max(versions) if versions else None}
    next_after = version.get("max") if items else None
    if items and (type(next_after) is not int or next_after < 0 or (after is not None and next_after <= after)):
        raise ValueError("Lightspeed returned an invalid or non-advancing page cursor.")
    return {key: items, "count": len(items), "source_count": len(items), "version": version, "next_after": next_after}


def _product_params(inputs: dict[str, Any], *, families: bool = True) -> dict[str, Any]:
    includes = list(dict.fromkeys(inputs.get("includes", ["families"] if families else [])))
    dependencies = {"brands", "categories", "suppliers", "tags", "variant_attributes", "customizations"}
    if dependencies.intersection(includes) and "families" not in includes:
        includes.insert(0, "families")
    return {"includes[]": includes} if includes else {}


def _search_params(inputs: dict[str, Any], resource: str) -> dict[str, Any]:
    params = {
        "type": resource,
        "include_related": True,
        "page_size": inputs.get("page_size", 100),
        "offset": inputs.get("offset", 0),
    }
    params["order_by"] = inputs.get("order_by")
    params["order_direction"] = inputs.get("order_direction")
    return params


def _search_page(payload: Any, key: str, inputs: dict[str, Any]) -> dict[str, Any]:
    items = payload.get("data") if isinstance(payload, dict) else None
    total = payload.get("total_count") if isinstance(payload, dict) else None
    page_info = payload.get("page_info") if isinstance(payload, dict) else None
    if (
        not isinstance(items, list)
        or any(not isinstance(item, dict) for item in items)
        or type(total) is not int
        or total < 0
        or not isinstance(page_info, dict)
        or not isinstance(page_info.get("has_next_page"), bool)
    ):
        raise ValueError("Lightspeed returned an invalid search response.")
    if page_info["has_next_page"] and not items:
        raise ValueError("Lightspeed returned an empty search page with more results.")
    return {
        key: items,
        "count": len(items),
        "total_count": total,
        "page_info": page_info,
        "version": payload.get("version", {}),
        "next_offset": inputs.get("offset", 0) + len(items) if page_info["has_next_page"] else None,
    }


ReadFunction = Callable[[ActionHandler, dict[str, Any], ExecutionContext], Awaitable[dict[str, Any]]]


def _read_action(function: ReadFunction) -> Callable[..., Awaitable[ActionResult | ActionError]]:
    """Wrap a read handler with consistent result and safe HTTP error handling."""

    @wraps(function)
    async def execute(
        self: ActionHandler, inputs: dict[str, Any], context: ExecutionContext
    ) -> ActionResult | ActionError:
        try:
            return ActionResult(data=await function(self, inputs, context))
        except ValueError as exc:
            return ActionError(message=str(exc))
        except RateLimitError:
            return ActionError(message="Lightspeed rate limit reached. Wait before trying again.")
        except (ClientError, TimeoutError):
            return ActionError(message="The Lightspeed request was interrupted. Try the read again.")
        except HTTPError as exc:
            if exc.status == 401:
                return ActionError(message="Lightspeed rejected the access token. Reconnect the account.")
            if exc.status == 403:
                return ActionError(
                    message="Lightspeed denied access. Reconnect and approve the action's required read scopes."
                )
            return ActionError(message=f"Lightspeed request failed with HTTP {exc.status}.")

    return execute


@lightspeed_integration.action("list_outlets")
class ListOutletsAction(ActionHandler):
    @_read_action
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> dict[str, Any]:
        _validate_bounds(inputs)
        params = {**_cursor_params(inputs), "before": inputs.get("before"), "deleted": inputs.get("deleted")}
        return _version_page(await _request(context, "/outlets", params=params), "outlets", after=inputs.get("after"))


@lightspeed_integration.action("list_products")
class ListProductsAction(ActionHandler):
    @_read_action
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> dict[str, Any]:
        if inputs.get("sku"):
            if "after" in inputs:
                raise ValueError("SKU lookup cannot be combined with an after cursor.")
            payload = await _request(context, "/products", params={"sku": inputs["sku"]})
            # Exact SKU lookup returns a single record in the live 2026-10 API.
            if isinstance(payload, dict) and isinstance(payload.get("data"), dict):
                payload = {**payload, "data": [_record(payload, "product")]}
        else:
            params = {**_cursor_params(inputs), **_product_params(inputs)}
            payload = await _request(context, "/products", params=params)
        page = _version_page(payload, "products", after=inputs.get("after"))
        page["includes"] = _includes(payload)
        if inputs.get("sku"):
            page["next_after"] = None  # SKU lookup ignores all other query parameters.
        return page


@lightspeed_integration.action("get_product")
class GetProductAction(ActionHandler):
    @_read_action
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> dict[str, Any]:
        product_id = _record_id(inputs["product_id"])
        payload = await _request(context, f"/products/{product_id}", params=_product_params(inputs))
        return {"product": _record(payload, "product"), "includes": _includes(payload)}


@lightspeed_integration.action("get_product_family")
class GetProductFamilyAction(ActionHandler):
    @_read_action
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> dict[str, Any]:
        family_id = _record_id(inputs["product_family_id"])
        payload = await _request(
            context, f"/product_families/{family_id}", params=_product_params(inputs, families=False)
        )
        return {"product_family": _record(payload, "product family"), "includes": _includes(payload)}


@lightspeed_integration.action("list_inventory")
class ListInventoryAction(ActionHandler):
    @_read_action
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> dict[str, Any]:
        _validate_bounds(inputs)
        body = {
            "size": inputs.get("page_size", 100),
            "sort_direction": "asc",
            "after": inputs.get("after"),
            "before": inputs.get("before"),
            "include_deleted": inputs.get("include_deleted"),
            "variants": inputs.get("variants"),
        }
        body = {key: value for key, value in body.items() if value is not None}
        if product_id := inputs.get("product_id"):
            body["product_id"] = _record_id(product_id)
        if inputs.get("variants") and "product_id" not in inputs:
            raise ValueError("variants requires product_id.")
        outlet_id = _record_id(value) if (value := inputs.get("outlet_id")) else None
        page = _version_page(
            await _request(context, "/inventory", body=body), "inventory", after=inputs.get("after"), raw=True
        )
        if outlet_id:
            page["inventory"] = [item for item in page["inventory"] if item.get("outlet_id") == outlet_id]
            page["count"] = len(page["inventory"])
        return page


@lightspeed_integration.action("search_sales")
class SearchSalesAction(ActionHandler):
    @_read_action
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> dict[str, Any]:
        params = _search_params(inputs, "sales")
        params.update(
            {
                "invoice_number": inputs.get("invoice_number"),
                "customer_name": inputs.get("customer_name"),
                "sale_total": inputs.get("sale_total"),
                "time_from": inputs.get("time_from"),
                "time_to": inputs.get("time_to"),
                "timezone": inputs.get("timezone"),
                "state": inputs.get("state"),
                "attributes": inputs.get("attributes"),
            }
        )
        ids = {
            "customer_id": inputs.get("customer_id"),
            "user_id": inputs.get("user_id"),
            "outlet_id": inputs.get("outlet_id"),
        }
        params.update({key: _record_id(value) for key, value in ids.items() if value is not None})
        arrays = {
            "register_id": inputs.get("register_id"),
            "payment_type_id": inputs.get("payment_type_id"),
            "product_id": inputs.get("product_id"),
        }
        params.update(
            {key: [_record_id(item) for item in values] for key, values in arrays.items() if values is not None}
        )
        dates = {}
        for key, timestamp in {"date_from": inputs.get("date_from"), "date_to": inputs.get("date_to")}.items():
            if timestamp is not None:
                try:
                    value = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
                except ValueError:
                    raise ValueError(f"{key} must be an ISO 8601 timestamp with a timezone.") from None
                if value.utcoffset() is None:
                    raise ValueError(f"{key} must include a timezone offset or Z.")
                dates[key] = value.astimezone(UTC)
                params[key] = dates[key].isoformat().replace("+00:00", "Z")
        if "date_from" in dates and "date_to" in dates and dates["date_from"] > dates["date_to"]:
            raise ValueError("date_from must be before or equal to date_to.")
        if ("time_from" in inputs or "time_to" in inputs) and not inputs.get("timezone"):
            raise ValueError("Provide an IANA timezone when filtering by local time.")
        return _search_page(await _request(context, "/search", params=params), "sales", inputs)


@lightspeed_integration.action("get_sale")
class GetSaleAction(ActionHandler):
    @_read_action
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> dict[str, Any]:
        sale_id = _record_id(inputs["sale_id"])
        return {"sale": _record(await _request(context, f"/sales/{sale_id}"), "sale")}


@lightspeed_integration.action("search_customers")
class SearchCustomersAction(ActionHandler):
    @_read_action
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> dict[str, Any]:
        params = _search_params(inputs, "customers")
        params.update(
            {
                "customer_code": inputs.get("customer_code"),
                "first_name": inputs.get("first_name"),
                "last_name": inputs.get("last_name"),
                "company_name": inputs.get("company_name"),
                "mobile": inputs.get("mobile"),
                "phone": inputs.get("phone"),
                "email": inputs.get("email"),
            }
        )
        return _search_page(await _request(context, "/search", params=params), "customers", inputs)


@lightspeed_integration.action("get_customer")
class GetCustomerAction(ActionHandler):
    @_read_action
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> dict[str, Any]:
        customer_id = _record_id(inputs["customer_id"])
        return {"customer": _record(await _request(context, f"/customers/{customer_id}"), "customer")}


@lightspeed_integration.action("list_suppliers")
class ListSuppliersAction(ActionHandler):
    @_read_action
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> dict[str, Any]:
        _validate_bounds(inputs)
        params = {**_cursor_params(inputs), "before": inputs.get("before"), "deleted": inputs.get("deleted")}
        return _version_page(
            await _request(context, "/suppliers", params=params), "suppliers", after=inputs.get("after")
        )


@lightspeed_integration.action("list_stock_orders")
class ListStockOrdersAction(ActionHandler):
    @_read_action
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> dict[str, Any]:
        _validate_bounds(inputs)
        params = {
            **_cursor_params(inputs),
            "type": "SUPPLIER",
            "before": inputs.get("before"),
            "status": inputs.get("status"),
        }
        if outlet_id := inputs.get("outlet_id"):
            params["outlet_id"] = _record_id(outlet_id)
        supplier_id = _record_id(value) if (value := inputs.get("supplier_id")) else None
        page = _version_page(
            await _request(context, "/consignments", params=params), "stock_orders", after=inputs.get("after")
        )
        if supplier_id:
            page["stock_orders"] = [item for item in page["stock_orders"] if item.get("supplier_id") == supplier_id]
            page["count"] = len(page["stock_orders"])
        return page


@lightspeed_integration.action("get_stock_order")
class GetStockOrderAction(ActionHandler):
    @_read_action
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> dict[str, Any]:
        order_id = _record_id(inputs["stock_order_id"])
        order = _record(await _request(context, f"/consignments/{order_id}"), "stock order")
        if order.get("type") != "SUPPLIER":
            raise ValueError("This record is not a supplier stock order.")
        params = {"page_size": inputs.get("products_page_size", 100)}
        if "products_after" in inputs:
            params["after"] = inputs["products_after"]
        page = _version_page(
            await _request(context, f"/consignments/{order_id}/products", params=params),
            "products",
            after=inputs.get("products_after"),
        )
        return {
            "stock_order": order,
            "products": page["products"],
            "products_count": page["count"],
            "products_version": page["version"],
            "products_next_after": page["next_after"],
        }
