from urllib.parse import parse_qs, urlsplit

import pytest
from autohive_integrations_sdk import FetchResponse, HTTPError, RateLimitError
from autohive_integrations_sdk.integration import ResultType

from lightspeed_integration import lightspeed_integration as lightspeed

pytestmark = pytest.mark.unit

RECORD_ID = "11111111-1111-1111-1111-111111111111"
OTHER_ID = "22222222-2222-2222-2222-222222222222"
BASE = "https://test-store.retail.lightspeed.app/api/2026-10"


def response(data):
    return FetchResponse(status=200, headers={}, data=data)


def collection(items=None, **extra):
    return {
        "data": items if items is not None else [{"id": RECORD_ID, "version": 19}],
        "version": {"min": 19, "max": 19},
        **extra,
    }


def search_result(items=None, *, more=False):
    items = [{"id": RECORD_ID}] if items is None else items
    return {
        "data": items,
        "total_count": 11 if more else len(items),
        "page_info": {"has_next_page": more, "start_cursor": None, "end_cursor": None},
        "version": {"min": None, "max": None},
    }


def query(context):
    return parse_qs(urlsplit(context.fetch.call_args.args[0]).query)


@pytest.mark.parametrize(
    "action,path,key",
    [
        ("list_outlets", "/outlets", "outlets"),
        ("list_products", "/products", "products"),
        ("list_suppliers", "/suppliers", "suppliers"),
        ("list_stock_orders", "/consignments", "stock_orders"),
    ],
)
async def test_versioned_lists_preserve_cursor_and_counts(lightspeed_context, action, path, key):
    lightspeed_context.fetch.return_value = response(collection())
    result = await lightspeed.execute_action(action, {"page_size": 1, "after": 10}, lightspeed_context)
    assert result.type == ResultType.ACTION
    assert result.result.data[key][0]["id"] == RECORD_ID
    assert result.result.data["next_after"] == 19
    assert result.result.data["count"] == result.result.data["source_count"] == 1
    assert urlsplit(lightspeed_context.fetch.call_args.args[0]).path.endswith(path)
    assert query(lightspeed_context)["page_size"] == ["1"]
    assert query(lightspeed_context)["after"] == ["10"]
    assert lightspeed_context.fetch.call_args.kwargs["method"] == "GET"


@pytest.mark.parametrize(
    "action,key",
    [
        ("list_outlets", "outlets"),
        ("list_products", "products"),
        ("list_suppliers", "suppliers"),
        ("list_stock_orders", "stock_orders"),
    ],
)
async def test_empty_version_page_ends_pagination(lightspeed_context, action, key):
    lightspeed_context.fetch.return_value = response({"data": [], "version": {"min": None, "max": None}})
    result = await lightspeed.execute_action(action, {"after": 19}, lightspeed_context)
    assert result.type == ResultType.ACTION
    assert result.result.data[key] == []
    assert result.result.data["next_after"] is None


@pytest.mark.parametrize("action", ["list_outlets", "list_products", "list_suppliers", "list_stock_orders"])
async def test_nonadvancing_cursor_is_an_error(lightspeed_context, action):
    lightspeed_context.fetch.return_value = response(collection())
    result = await lightspeed.execute_action(action, {"after": 19}, lightspeed_context)
    assert result.type == ResultType.ACTION_ERROR
    assert "non-advancing" in result.result.message


async def test_boolean_query_encoding(lightspeed_context):
    lightspeed_context.fetch.return_value = response(collection())
    result = await lightspeed.execute_action("list_outlets", {"deleted": False}, lightspeed_context)
    assert result.type == ResultType.ACTION
    assert query(lightspeed_context)["deleted"] == ["false"]


async def test_product_includes_use_repeated_keys_and_dependencies(lightspeed_context):
    lightspeed_context.fetch.return_value = response(collection(includes={"brands": [{"id": OTHER_ID}]}))
    result = await lightspeed.execute_action(
        "list_products", {"includes": ["brands", "tags", "brands"]}, lightspeed_context
    )
    assert result.type == ResultType.ACTION
    assert query(lightspeed_context)["includes[]"] == ["families", "brands", "tags"]
    assert result.result.data["includes"]["brands"][0]["id"] == OTHER_ID


async def test_sku_uses_exact_encoded_value_and_no_paging(lightspeed_context):
    lightspeed_context.fetch.return_value = response(collection())
    result = await lightspeed.execute_action("list_products", {"sku": "SHIRT + / L"}, lightspeed_context)
    assert result.type == ResultType.ACTION
    assert query(lightspeed_context) == {"sku": ["SHIRT + / L"]}
    assert result.result.data["next_after"] is None


async def test_sku_normalizes_live_single_product_envelope(lightspeed_context):
    product = {"id": RECORD_ID, "sku": "SHIRT-L", "version": 19, "family_id": OTHER_ID}
    lightspeed_context.fetch.return_value = response({"data": product})
    result = await lightspeed.execute_action("list_products", {"sku": "SHIRT-L"}, lightspeed_context)
    assert result.type == ResultType.ACTION
    assert result.result.data["products"] == [product]
    assert result.result.data["count"] == 1
    assert result.result.data["next_after"] is None


async def test_sku_rejects_cursor(lightspeed_context):
    result = await lightspeed.execute_action("list_products", {"sku": "x", "after": 5}, lightspeed_context)
    assert result.type == ResultType.ACTION_ERROR
    lightspeed_context.fetch.assert_not_awaited()


@pytest.mark.parametrize(
    "action,input_key,path,output_key",
    [
        ("get_product", "product_id", "products", "product"),
        ("get_product_family", "product_family_id", "product_families", "product_family"),
        ("get_sale", "sale_id", "sales", "sale"),
        ("get_customer", "customer_id", "customers", "customer"),
    ],
)
async def test_single_records(lightspeed_context, action, input_key, path, output_key):
    record = {"id": RECORD_ID, "name": "Test", "tax_total": 0, "physical_postcode": "0110"}
    lightspeed_context.fetch.return_value = response({"data": record})
    result = await lightspeed.execute_action(action, {input_key: RECORD_ID}, lightspeed_context)
    assert result.type == ResultType.ACTION
    assert result.result.data[output_key] == record
    assert urlsplit(lightspeed_context.fetch.call_args.args[0]).path == f"/api/2026-10/{path}/{RECORD_ID}"


@pytest.mark.parametrize(
    "action,input_key",
    [
        ("get_product", "product_id"),
        ("get_product_family", "product_family_id"),
        ("get_sale", "sale_id"),
        ("get_customer", "customer_id"),
        ("get_stock_order", "stock_order_id"),
    ],
)
async def test_invalid_ids_never_form_urls(lightspeed_context, action, input_key):
    result = await lightspeed.execute_action(action, {input_key: "../other?token=private"}, lightspeed_context)
    assert result.type == ResultType.VALIDATION_ERROR
    assert result.result["source"] == "input"
    lightspeed_context.fetch.assert_not_awaited()


@pytest.mark.parametrize("has_match", [False, True])
async def test_inventory_read_only_post_and_page_filter(lightspeed_context, has_match):
    matching = {"product_id": RECORD_ID, "outlet_id": RECORD_ID, "version": 15, "current_inventory_level": 3}
    expected = [matching] if has_match else []
    lightspeed_context.fetch.return_value = response(
        expected
        + [
            {"product_id": RECORD_ID, "outlet_id": OTHER_ID, "version": 20, "current_inventory_level": -2},
        ]
    )
    result = await lightspeed.execute_action(
        "list_inventory",
        {
            "product_id": RECORD_ID,
            "outlet_id": RECORD_ID,
            "after": 10,
            "before": 30,
            "variants": True,
            "include_deleted": False,
            "page_size": 2,
        },
        lightspeed_context,
    )
    assert result.type == ResultType.ACTION
    assert result.result.data["inventory"] == expected
    assert result.result.data["count"] == len(expected)
    assert result.result.data["source_count"] == 1 + len(expected)
    assert result.result.data["next_after"] == 20
    lightspeed_context.fetch.assert_awaited_once_with(
        BASE + "/inventory",
        method="POST",
        headers={"Accept": "application/json"},
        json={
            "size": 2,
            "sort_direction": "asc",
            "after": 10,
            "before": 30,
            "include_deleted": False,
            "variants": True,
            "product_id": RECORD_ID,
        },
    )


async def test_inventory_preserves_negative_quantity(lightspeed_context):
    lightspeed_context.fetch.return_value = response([{"version": 20, "current_inventory_level": -2}])
    result = await lightspeed.execute_action("list_inventory", {}, lightspeed_context)
    assert result.type == ResultType.ACTION
    assert result.result.data["inventory"][0]["current_inventory_level"] == -2


@pytest.mark.parametrize(
    "action,inputs",
    [
        ("list_inventory", {"variants": True}),
        ("list_inventory", {"after": 20, "before": 10}),
        ("list_outlets", {"after": 10, "before": 10}),
        ("list_stock_orders", {"after": 20, "before": 10}),
        ("search_sales", {"date_from": "2026-12-03T00:00:00"}),
        ("search_sales", {"date_to": "not-a-date"}),
        ("search_sales", {"date_from": "2026-12-04T00:00:00Z", "date_to": "2026-12-03T00:00:00Z"}),
        ("search_sales", {"time_from": "09:00"}),
    ],
)
async def test_invalid_filter_combinations(lightspeed_context, action, inputs):
    result = await lightspeed.execute_action(action, inputs, lightspeed_context)
    assert result.type == ResultType.ACTION_ERROR
    lightspeed_context.fetch.assert_not_awaited()


async def test_sales_filters_utc_and_repeated_arrays(lightspeed_context):
    lightspeed_context.fetch.return_value = response(search_result(more=True))
    result = await lightspeed.execute_action(
        "search_sales",
        {
            "date_from": "2026-12-03T09:00:00+13:00",
            "date_to": "2026-12-03T17:00:00+13:00",
            "time_from": "09:00",
            "time_to": "17:00",
            "timezone": "Pacific/Auckland",
            "state": ["closed", "open"],
            "attributes": ["on_account"],
            "product_id": [RECORD_ID, OTHER_ID],
            "customer_id": RECORD_ID,
            "invoice_number": "INV + & 1",
            "sale_total": 0,
            "offset": 3,
            "page_size": 2,
        },
        lightspeed_context,
    )
    assert result.type == ResultType.ACTION
    params = query(lightspeed_context)
    assert params["date_from"] == ["2026-12-02T20:00:00Z"]
    assert params["date_to"] == ["2026-12-03T04:00:00Z"]
    assert params["timezone"] == ["Pacific/Auckland"]
    assert params["time_from"] == ["09:00"]
    assert params["time_to"] == ["17:00"]
    assert params["state"] == ["closed", "open"]
    assert params["product_id"] == [RECORD_ID, OTHER_ID]
    assert params["invoice_number"] == ["INV + & 1"]
    assert params["sale_total"] == ["0"]
    assert result.result.data["next_offset"] == 4
    assert result.result.data["total_count"] == 11


async def test_customer_search_preserves_plus_phone(lightspeed_context):
    lightspeed_context.fetch.return_value = response(search_result())
    result = await lightspeed.execute_action(
        "search_customers", {"mobile": "+64 21 123456", "email": "test+shop@example.com"}, lightspeed_context
    )
    assert result.type == ResultType.ACTION
    assert query(lightspeed_context)["mobile"] == ["+64 21 123456"]
    assert query(lightspeed_context)["email"] == ["test+shop@example.com"]
    assert query(lightspeed_context)["type"] == ["customers"]
    assert result.result.data["next_offset"] is None


@pytest.mark.parametrize("payload", [None, [], {}, {"data": []}, search_result([], more=True)])
async def test_malformed_search_response(lightspeed_context, payload):
    lightspeed_context.fetch.return_value = response(payload)
    result = await lightspeed.execute_action("search_customers", {}, lightspeed_context)
    assert result.type == ResultType.ACTION_ERROR


async def test_empty_search_is_valid(lightspeed_context):
    lightspeed_context.fetch.return_value = response(search_result([]))
    result = await lightspeed.execute_action("search_sales", {}, lightspeed_context)
    assert result.type == ResultType.ACTION
    assert result.result.data["sales"] == []
    assert result.result.data["total_count"] == 0


@pytest.mark.parametrize("has_match", [False, True])
async def test_stock_orders_force_supplier_type_and_retain_filtered_page_cursor(lightspeed_context, has_match):
    matching = {"id": OTHER_ID, "supplier_id": RECORD_ID, "version": 15}
    expected = [matching] if has_match else []
    lightspeed_context.fetch.return_value = response(
        collection(expected + [{"id": RECORD_ID, "supplier_id": OTHER_ID, "version": 19}])
    )
    result = await lightspeed.execute_action(
        "list_stock_orders", {"supplier_id": RECORD_ID, "status": "OPEN"}, lightspeed_context
    )
    assert result.type == ResultType.ACTION
    assert query(lightspeed_context)["type"] == ["SUPPLIER"]
    assert query(lightspeed_context)["status"] == ["OPEN"]
    assert "supplier_id" not in query(lightspeed_context)
    assert result.result.data["stock_orders"] == expected
    assert result.result.data["count"] == len(expected)
    assert result.result.data["next_after"] == 19
    assert result.result.data["source_count"] == 1 + len(expected)


async def test_stock_order_includes_items_and_item_cursor(lightspeed_context):
    order = {"id": RECORD_ID, "type": "SUPPLIER", "status": "OPEN"}
    item = {"product_id": OTHER_ID, "count": "4.00000", "received": "0.00000", "version": 19}
    lightspeed_context.fetch.side_effect = [response({"data": order}), response({"data": [item]})]
    result = await lightspeed.execute_action(
        "get_stock_order",
        {"stock_order_id": RECORD_ID, "products_after": 10, "products_page_size": 1},
        lightspeed_context,
    )
    assert result.type == ResultType.ACTION
    assert result.result.data["stock_order"] == order
    assert result.result.data["products"] == [item]
    assert result.result.data["products_next_after"] == 19
    assert query(lightspeed_context) == {"page_size": ["1"], "after": ["10"]}
    assert lightspeed_context.fetch.await_count == 2


async def test_transfer_is_not_a_stock_order(lightspeed_context):
    lightspeed_context.fetch.return_value = response({"data": {"id": RECORD_ID, "type": "OUTLET"}})
    result = await lightspeed.execute_action("get_stock_order", {"stock_order_id": RECORD_ID}, lightspeed_context)
    assert result.type == ResultType.ACTION_ERROR
    lightspeed_context.fetch.assert_awaited_once()


@pytest.mark.parametrize("status", [401, 403, 404, 500])
async def test_shared_http_errors_are_sanitized(lightspeed_context, status):
    lightspeed_context.fetch.side_effect = HTTPError(status, "private-provider-detail")
    result = await lightspeed.execute_action("list_outlets", {}, lightspeed_context)
    assert result.type == ResultType.ACTION_ERROR
    assert "private" not in result.result.message


async def test_shared_rate_limit_does_not_retry(lightspeed_context):
    lightspeed_context.fetch.side_effect = RateLimitError(30, 429, "private-provider-detail")
    result = await lightspeed.execute_action("list_outlets", {}, lightspeed_context)
    assert result.type == ResultType.ACTION_ERROR
    assert "rate limit" in result.result.message
    lightspeed_context.fetch.assert_awaited_once()


@pytest.mark.parametrize(
    "action,inputs",
    [
        ("list_inventory", {}),
        ("list_outlets", {}),
        ("get_product", {"product_id": RECORD_ID}),
        ("search_customers", {}),
        ("list_stock_orders", {}),
    ],
)
async def test_new_actions_reject_invalid_tenant(lightspeed_context, action, inputs):
    lightspeed_context.metadata = {"domain_prefix": "store.evil.example"}
    result = await lightspeed.execute_action(action, inputs, lightspeed_context)
    assert result.type == ResultType.ACTION_ERROR
    lightspeed_context.fetch.assert_not_awaited()


@pytest.mark.parametrize("payload", [None, {}, {"data": {}}, {"data": [None]}, {"data": [{}]}])
async def test_invalid_list_data_or_missing_cursor(lightspeed_context, payload):
    lightspeed_context.fetch.return_value = response(payload)
    result = await lightspeed.execute_action("list_outlets", {}, lightspeed_context)
    assert result.type == ResultType.ACTION_ERROR


async def test_invalid_related_records(lightspeed_context):
    lightspeed_context.fetch.return_value = response({"data": {"id": RECORD_ID}, "includes": []})
    result = await lightspeed.execute_action("get_product", {"product_id": RECORD_ID}, lightspeed_context)
    assert result.type == ResultType.ACTION_ERROR


async def test_invalid_single_record(lightspeed_context):
    lightspeed_context.fetch.return_value = response({"data": {}})
    result = await lightspeed.execute_action("get_customer", {"customer_id": RECORD_ID}, lightspeed_context)
    assert result.type == ResultType.ACTION_ERROR


async def test_stock_order_item_failure_does_not_return_partial_success(lightspeed_context):
    lightspeed_context.fetch.side_effect = [
        response({"data": {"id": RECORD_ID, "type": "SUPPLIER"}}),
        HTTPError(500, "private-provider-detail"),
    ]
    result = await lightspeed.execute_action("get_stock_order", {"stock_order_id": RECORD_ID}, lightspeed_context)
    assert result.type == ResultType.ACTION_ERROR
    assert "HTTP 500" in result.result.message
    assert "private" not in result.result.message


async def test_search_sorting_and_stock_order_outlet_filter(lightspeed_context):
    lightspeed_context.fetch.return_value = response(search_result())
    result = await lightspeed.execute_action(
        "search_customers", {"order_by": "email", "order_direction": "asc"}, lightspeed_context
    )
    assert result.type == ResultType.ACTION
    assert query(lightspeed_context)["order_by"] == ["email"]
    assert query(lightspeed_context)["order_direction"] == ["asc"]
    lightspeed_context.fetch.return_value = response(collection())
    result = await lightspeed.execute_action(
        "list_stock_orders", {"outlet_id": RECORD_ID, "before": 100}, lightspeed_context
    )
    assert result.type == ResultType.ACTION
    assert query(lightspeed_context)["outlet_id"] == [RECORD_ID]
    assert query(lightspeed_context)["before"] == ["100"]
