"""Offline SDK contracts, request signing, write preservation and connection tests."""

import asyncio
import base64
import copy
import hashlib
import hmac
import importlib
import json
from pathlib import Path
from urllib.parse import urlsplit, parse_qs, unquote
from unittest.mock import AsyncMock

import pytest
from aiohttp import web
from autohive_integrations_sdk import ExecutionContext, FetchResponse, HTTPError, ResultType

from unleashed.unleashed import unleashed

module = importlib.import_module("unleashed.unleashed")
pytestmark = pytest.mark.unit
GUID = "00000000-0000-4000-8000-000000000004"
CUSTOMER = {"Guid": GUID, "CustomerCode": "ACME", "CustomerName": "Acme Ltd", "Email": "orders@example.com"}
ORDER = {
    "OrderDate": "2024-12-02",
    "Guid": GUID,
    "Customer": {"CustomerCode": "ACME"},
    "Currency": {"CurrencyCode": "NZD"},
    "Warehouse": {"WarehouseCode": "MAIN"},
    "Tax": {"TaxRate": 0.15},
    "TaxRate": 0.15,
    "ExchangeRate": 1,
    "OrderStatus": "Parked",
    "RequiredDate": "2024-12-15",
    "SubTotal": 20,
    "TaxTotal": 3,
    "Total": 23,
    "SalesOrderLines": [
        {
            "LineNumber": 1,
            "Product": {"ProductCode": "WIDGET"},
            "OrderQuantity": 2,
            "UnitPrice": 10,
            "LineTotal": 20,
            "TaxRate": 0.15,
            "LineTax": 3,
        }
    ],
}
PAGED = {
    "Items": [{"Guid": GUID}],
    "Pagination": {"PageNumber": 1, "PageSize": 200, "NumberOfPages": 2, "NumberOfItems": 201},
}
CASES = [
    ("get_company", {}, "/Companies", "GET", {"Items": [{"CompanyName": "Acme NZ", "BaseCurrencyCode": "NZD"}]}),
    ("list_products", {}, "/Products/1", "GET", PAGED),
    ("get_product", {"product_guid": GUID}, f"/Products/{GUID}", "GET", {"Guid": GUID, "ProductCode": "WIDGET"}),
    ("list_stock_on_hand", {}, "/StockOnHand/1", "GET", PAGED),
    (
        "get_product_stock",
        {"product_guid": GUID},
        f"/StockOnHand/{GUID}/AllWarehouses",
        "GET",
        {"Items": [{"QtyOnHand": 2}]},
    ),
    ("list_product_prices", {}, "/ProductPrices/1", "GET", PAGED),
    ("list_customers", {}, "/Customers/1", "GET", PAGED),
    ("get_customer", {"customer_guid": GUID}, f"/Customers/{GUID}", "GET", CUSTOMER),
    ("create_customer", {"customer": CUSTOMER}, "/Customers", "POST", CUSTOMER),
    (
        "update_customer",
        {"customer_guid": GUID, "customer": {"CustomerName": "New Name"}},
        f"/Customers/{GUID}",
        "POST",
        CUSTOMER,
    ),
    ("list_sales_orders", {}, "/SalesOrders/1", "GET", PAGED),
    ("get_sales_order", {"order_guid": GUID}, f"/SalesOrders/{GUID}", "GET", ORDER),
    ("create_sales_order", {"order": ORDER}, "/SalesOrders", "POST", ORDER),
    (
        "update_sales_order",
        {"order_guid": GUID, "order": {"Comments": "Pack carefully"}},
        f"/SalesOrders/{GUID}",
        "PUT",
        ORDER,
    ),
    ("list_warehouses", {}, "/Warehouses/1", "GET", PAGED),
    ("list_currencies", {}, "/Currencies", "GET", {"Items": [{"CurrencyCode": "NZD"}]}),
    ("list_taxes", {}, "/Taxes/1", "GET", PAGED),
    ("list_payment_terms", {}, "/PaymentTerms/1", "GET", PAGED),
    ("list_sales_order_statuses", {}, "/SalesOrderStatuses", "GET", {"Items": [{"Name": "Parked"}]}),
]


def response(data, status=200):
    return FetchResponse(status=status, headers={}, data=copy.deepcopy(data))


def test_action_coverage_and_schemas():
    from jsonschema import Draft7Validator

    config = json.loads(Path(__file__).parents[1].joinpath("config.json").read_text(encoding="utf-8"))
    assert len(config["actions"]) == 39
    assert set(config["actions"]) >= {case[0] for case in CASES}
    assert config["supports_connected_account"] is True
    for action in config["actions"].values():
        Draft7Validator.check_schema(action["input_schema"])
        Draft7Validator.check_schema(action["output_schema"])


@pytest.mark.parametrize("name,inputs,path,method,data", CASES, ids=[c[0] for c in CASES])
async def test_every_action_through_sdk(mock_context, name, inputs, path, method, data):
    mock_context.fetch.return_value = response(data)
    result = await unleashed.execute_action(name, copy.deepcopy(inputs), mock_context)
    assert result.type == ResultType.ACTION, result.result
    call = write_call(mock_context) if method != "GET" else mock_context.fetch.call_args
    assert urlsplit(call.args[0]).path == path
    assert call.kwargs["method"] == method
    assert call.kwargs["headers"]["client-type"] == "autohive/unleashed"
    if name.startswith("list_"):
        assert result.result.data["items"] == data["Items"]
        assert result.result.data["has_more"] == ("Pagination" in data)
    if method != "GET":
        assert call.kwargs["retry_count"] == 3
    assert mock_context.fetch.await_count == (
        3 if name.startswith("update_") else 2 if name.startswith("create_") else 1
    )


@pytest.mark.parametrize("name,inputs,path,method,data", CASES, ids=[c[0] for c in CASES])
async def test_every_action_handles_auth_failure(mock_context, name, inputs, path, method, data):
    mock_context.fetch.side_effect = HTTPError(403, "private provider response")
    result = await unleashed.execute_action(name, copy.deepcopy(inputs), mock_context)
    assert result.type == ResultType.ACTION_ERROR
    assert "403" in result.result.message
    assert "private provider response" not in result.result.message
    mock_context.fetch.assert_awaited_once()


@pytest.mark.parametrize("name,inputs,path,method,data", CASES, ids=[c[0] for c in CASES])
async def test_every_action_rejects_missing_credentials(mock_context, name, inputs, path, method, data):
    mock_context.auth["credentials"] = {"api_id": "test-unleashed-id"}
    result = await unleashed.execute_action(name, copy.deepcopy(inputs), mock_context)
    assert result.type == ResultType.VALIDATION_ERROR
    mock_context.fetch.assert_not_awaited()


async def test_pagination_and_false_filter(mock_context):
    mock_context.fetch.return_value = response({**PAGED, "Pagination": {"PageNumber": 2, "NumberOfPages": 3}})
    result = await unleashed.execute_action(
        "list_products", {"page": 2, "page_size": 50, "include_obsolete": False}, mock_context
    )
    assert result.type == ResultType.ACTION
    parsed = urlsplit(mock_context.fetch.call_args.args[0])
    assert parsed.path == "/Products/2"
    assert parse_qs(parsed.query) == {"pageSize": ["50"], "includeObsolete": ["false"]}
    assert "params" not in mock_context.fetch.call_args.kwargs


@pytest.mark.parametrize("inputs", [{"page": 0}, {"page_size": 1001}, {"page_size": 0}, {"unexpected": True}])
async def test_invalid_pagination_and_unknown_fields(mock_context, inputs):
    result = await unleashed.execute_action("list_products", inputs, mock_context)
    assert result.type == ResultType.VALIDATION_ERROR
    mock_context.fetch.assert_not_awaited()


async def test_reject_invalid_guid_before_network(mock_context):
    result = await unleashed.execute_action("get_product", {"product_guid": "../../Customers"}, mock_context)
    assert result.type == ResultType.VALIDATION_ERROR
    mock_context.fetch.assert_not_awaited()


async def test_update_customer_preserves_contacts_addresses_and_references(mock_context):
    current = {
        **CUSTOMER,
        "ContactFirstName": "Jane",
        "ContactLastName": "Smith",
        "PhoneNumber": "123",
        "Currency": {"Guid": GUID, "CurrencyCode": "NZD"},
        "Addresses": [{"AddressType": "Postal", "City": "Auckland"}],
        "LastModifiedOn": "/Date(123456789)/",
        "Notes": "Keep me",
    }
    mock_context.fetch.side_effect = [
        response(current),
        response({"Items": []}),
        response({**current, "Email": "new@example.com"}),
        response({**current, "Email": "new@example.com"}),
        response({"Items": []}),
    ]
    result = await unleashed.execute_action(
        "update_customer", {"customer_guid": GUID, "customer": {"Email": "new@example.com"}}, mock_context
    )
    assert result.type == ResultType.ACTION
    body = write_call(mock_context).kwargs["json"]
    for field in (
        "ContactFirstName",
        "ContactLastName",
        "PhoneNumber",
        "Addresses",
        "Currency",
        "Notes",
        "CustomerCode",
    ):
        assert body[field] == current[field]
    assert body["Email"] == "new@example.com"
    assert "LastModifiedOn" not in body
    assert current["Email"] == "orders@example.com"


async def test_update_reference_does_not_retain_old_guid(mock_context):
    current = {**CUSTOMER, "Currency": {"Guid": GUID, "CurrencyCode": "NZD"}}
    mock_context.fetch.return_value = response(current)
    result = await unleashed.execute_action(
        "update_customer", {"customer_guid": GUID, "customer": {"Currency": {"CurrencyCode": "AUD"}}}, mock_context
    )
    assert result.type == ResultType.ACTION
    assert write_call(mock_context).kwargs["json"]["Currency"] == {"CurrencyCode": "AUD"}


@pytest.mark.parametrize(
    "changes,absent",
    [
        ({"CustomerType": "Wholesale"}, "CustomerTypeGuid"),
        ({"CustomerTypeGuid": GUID}, "CustomerType"),
        ({"TaxCode": "GST"}, "TaxRate"),
        ({"TaxRate": 0.15}, "TaxCode"),
    ],
)
async def test_customer_reference_pairs_are_not_conflicted(mock_context, changes, absent):
    current = {**CUSTOMER, "CustomerType": "Retail", "CustomerTypeGuid": GUID, "TaxCode": "OLD", "TaxRate": 0}
    mock_context.fetch.return_value = response(current)
    result = await unleashed.execute_action(
        "update_customer", {"customer_guid": GUID, "customer": changes}, mock_context
    )
    assert result.type == ResultType.ACTION
    assert absent not in write_call(mock_context).kwargs["json"]


async def test_customer_price_tier_reference_is_preserved(mock_context):
    current = {**CUSTOMER, "SellPriceTierReference": {"Guid": GUID}}
    mock_context.fetch.return_value = response(current)
    result = await unleashed.execute_action(
        "update_customer", {"customer_guid": GUID, "customer": {"Notes": "New note"}}, mock_context
    )
    assert result.type == ResultType.ACTION
    assert write_call(mock_context).kwargs["json"]["SellPriceTierReference"] == current["SellPriceTierReference"]


@pytest.mark.parametrize(
    "action,inputs,data",
    [
        ("update_customer", {"customer_guid": GUID, "customer": {"Notes": "New"}}, CUSTOMER),
        ("update_sales_order", {"order_guid": GUID, "order": {"Comments": "New"}}, ORDER),
    ],
)
async def test_update_write_failure_is_returned(mock_context, action, inputs, data):
    mock_context.fetch.side_effect = [response(data), HTTPError(400, "Invalid provider payload")]
    result = await unleashed.execute_action(action, inputs, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    assert "400" in result.result.message
    assert mock_context.fetch.await_count == 2


async def test_order_uses_decimal_rounding_with_discount(mock_context):
    order = copy.deepcopy(ORDER)
    order["SalesOrderLines"][0].update({"UnitPrice": 0.05, "DiscountRate": 0.1, "LineTotal": 0.09, "LineTax": 0.01})
    order.update({"SubTotal": 0.09, "TaxTotal": 0.01, "Total": 0.10})
    mock_context.fetch.return_value = response(order)
    result = await unleashed.execute_action("create_sales_order", {"order": order}, mock_context)
    assert result.type == ResultType.ACTION


@pytest.mark.parametrize("change", ["line_total", "line_tax", "duplicate_number"])
async def test_invalid_lines_are_rejected_before_write(mock_context, change):
    order = copy.deepcopy(ORDER)
    if change == "line_total":
        order["SalesOrderLines"][0]["LineTotal"] = 21
    elif change == "line_tax":
        order["SalesOrderLines"][0]["LineTax"] = 4
    else:
        order["SalesOrderLines"].append(copy.deepcopy(order["SalesOrderLines"][0]))
    result = await unleashed.execute_action("create_sales_order", {"order": order}, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    mock_context.fetch.assert_not_awaited()


async def test_update_order_preserves_full_record(mock_context):
    current = {**ORDER, "Comments": "Old", "CustomerRef": "PO-1", "DeliveryCity": "Auckland", "DiscountRate": 0}
    mock_context.fetch.return_value = response(current)
    result = await unleashed.execute_action(
        "update_sales_order", {"order_guid": GUID, "order": {"Comments": "New"}}, mock_context
    )
    assert result.type == ResultType.ACTION
    body = write_call(mock_context).kwargs["json"]
    assert body == {
        "Comments": "New",
        "CustomerRef": "PO-1",
        "DeliveryCity": "Auckland",
        "DiscountRate": 0,
        "OrderDate": "2024-12-02",
        "OrderStatus": "Parked",
        "RequiredDate": "2024-12-15",
        "ExchangeRate": 1,
        "Tax": {"TaxRate": 0.15},
        "Warehouse": {"WarehouseCode": "MAIN"},
    }
    assert "SalesOrderLines" not in body and "Currency" not in body and "Total" not in body
    assert current["Comments"] == "Old"


@pytest.mark.parametrize("status", ["Completed", "Deleted"])
async def test_order_update_rejects_closed_orders(mock_context, status):
    mock_context.fetch.return_value = response({**ORDER, "OrderStatus": status})
    result = await unleashed.execute_action(
        "update_sales_order", {"order_guid": GUID, "order": {"Comments": "New"}}, mock_context
    )
    assert result.type == ResultType.ACTION_ERROR
    mock_context.fetch.assert_awaited_once()


@pytest.mark.parametrize(
    "name,inputs",
    [
        ("update_customer", {"customer_guid": GUID, "customer": {"CustomerCode": "NEW"}}),
        ("update_sales_order", {"order_guid": GUID, "order": {"OrderStatus": "Completed"}}),
        ("update_sales_order", {"order_guid": GUID, "order": {"SalesOrderLines": []}}),
        ("create_sales_order", {"order": {**ORDER, "OrderStatus": "Completed"}}),
    ],
)
async def test_unsupported_changes_rejected(mock_context, name, inputs):
    result = await unleashed.execute_action(name, inputs, mock_context)
    assert result.type == ResultType.VALIDATION_ERROR
    mock_context.fetch.assert_not_awaited()


@pytest.mark.parametrize("field,value", [("SubTotal", 21), ("TaxTotal", 4), ("Total", 24)])
async def test_invalid_order_totals_no_write(mock_context, field, value):
    result = await unleashed.execute_action("create_sales_order", {"order": {**ORDER, field: value}}, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    mock_context.fetch.assert_not_awaited()


async def test_order_creation_defaults_and_input_immutability(mock_context):
    order = copy.deepcopy(ORDER)
    del order["Guid"]
    del order["OrderStatus"]
    mock_context.fetch.return_value = response(ORDER)
    result = await unleashed.execute_action("create_sales_order", {"order": order}, mock_context)
    assert result.type == ResultType.ACTION
    body = write_call(mock_context).kwargs["json"]
    assert body["OrderStatus"] == "Parked"
    assert len(body["Guid"]) == 36
    assert "Guid" not in order and "OrderStatus" not in order


@pytest.mark.parametrize("status", [400, 401, 404, 429, 500])
async def test_http_status_and_retry_after(mock_context, status):
    mock_context.fetch.side_effect = HTTPError(status, "sensitive", headers={"retry-after": "12"})
    result = await unleashed.execute_action("list_products", {}, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    assert str(status) in result.result.message
    if status == 429:
        assert "12 seconds" in result.result.message


async def test_uncertain_create_is_not_replayed(mock_context):
    mock_context.fetch.side_effect = asyncio.TimeoutError()
    result = await unleashed.execute_action("create_customer", {"customer": CUSTOMER}, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    assert "may have succeeded" in result.result.message
    assert GUID in result.result.message
    mock_context.fetch.assert_awaited_once()
    assert mock_context.fetch.call_args.kwargs["retry_count"] == 3


@pytest.mark.parametrize("data", [None, "<html>Error</html>", {"ErrorDescription": "Bad response"}])
async def test_malformed_list_not_reported_as_empty_success(mock_context, data):
    mock_context.fetch.return_value = response(data)
    result = await unleashed.execute_action("list_customers", {}, mock_context)
    assert result.type == ResultType.ACTION_ERROR


async def test_empty_stock_list_is_preserved(mock_context):
    mock_context.fetch.return_value = response({"Items": []})
    result = await unleashed.execute_action("list_stock_on_hand", {}, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data["items"] == []


async def test_connected_account_uses_company_not_credentials(mock_context):
    mock_context.fetch.return_value = response({"Items": [{"Guid": GUID, "CompanyName": "Acme NZ"}]})
    result = await unleashed.get_connected_account(mock_context)
    assert result.type == ResultType.CONNECTED_ACCOUNT
    assert result.result.organization == "Acme NZ"
    assert result.result.username == "Acme NZ"
    assert result.result.user_id == GUID
    assert result.result.email is None
    call = mock_context.fetch.call_args
    assert call.args[0].endswith("/Companies")
    expected = base64.b64encode(hmac.new(b"test-unleashed-key", b"", hashlib.sha256).digest()).decode()
    assert call.kwargs["headers"]["api-auth-signature"] == expected


async def test_connected_account_failure_is_not_a_fake_success(mock_context):
    mock_context.fetch.side_effect = HTTPError(403, "Invalid key")
    with pytest.raises(ValueError, match="403"):
        await unleashed.get_connected_account(mock_context)


async def test_empty_company_fails_clearly(mock_context):
    mock_context.fetch.return_value = response({"Items": []})
    with pytest.raises(ValueError, match="no company information"):
        await unleashed.get_connected_account(mock_context)


@pytest.mark.parametrize(
    "action,inputs,path",
    [
        ("list_products", {"search": "a/b ? cafÃƒÂ© + & = # Ã©â€ºÂª", "include_obsolete": False}, "/Products/1"),
        ("list_sales_orders", {"custom_order_status": "Awaiting Assem", "page_size": 5}, "/SalesOrders/1"),
        ("list_stock_on_hand", {"warehouse_name": "Example Warehouse", "page_size": 5}, "/StockOnHand/1"),
    ],
)
async def test_signature_matches_actual_aiohttp_wire_query(monkeypatch, mock_context, action, inputs, path):
    """Use the real SDK against localhost to catch URL canonicalization/signature drift."""
    observed = []

    async def endpoint(request):
        raw_query = request.raw_path.partition("?")[2]
        expected = base64.b64encode(
            hmac.new(b"test-unleashed-key", unquote(raw_query).encode(), hashlib.sha256).digest()
        ).decode()
        assert request.headers["api-auth-signature"] == expected
        observed.append(raw_query)
        return web.json_response({"Items": []})

    app = web.Application()
    app.router.add_get(path, endpoint)
    runner = web.AppRunner(app)
    await runner.setup()
    import socket

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen(8)
    sock.setblocking(False)
    port = sock.getsockname()[1]
    try:
        await web.SockSite(runner, sock).start()
        monkeypatch.setattr(module, "BASE_URL", f"http://127.0.0.1:{port}")
        async with ExecutionContext(auth=mock_context.auth) as context:
            result = await unleashed.execute_action(action, inputs, context)
            assert result.type == ResultType.ACTION
        assert len(observed) == 1
        query = parse_qs(observed[0])
        if action == "list_products":
            assert query["product"] == [inputs["search"]]
        elif action == "list_sales_orders":
            assert query["customOrderStatus"] == ["Awaiting Assem"]
            assert "Awaiting%20Assem" in observed[0]
        else:
            assert query["warehouseName"] == ["Example Warehouse"]
            assert "Example%20Warehouse" in observed[0]
    finally:
        await runner.cleanup()
        sock.close()


async def test_write_timeout_real_sdk_has_no_retry(monkeypatch, mock_context):
    """Check the SDK retry boundary rather than relying only on a mocked fetch signature."""
    session = AsyncMock()
    session.request = lambda **kwargs: (_ for _ in ()).throw(asyncio.TimeoutError())
    context = ExecutionContext(auth=mock_context.auth)
    context._session = session
    sleep = AsyncMock()
    monkeypatch.setattr(asyncio, "sleep", sleep)
    result = await unleashed.execute_action("create_customer", {"customer": CUSTOMER}, context)
    assert result.type == ResultType.ACTION_ERROR
    sleep.assert_not_awaited()


def write_call(context):
    return next(call for call in reversed(context.fetch.call_args_list) if call.kwargs.get("method") in {"POST", "PUT"})
