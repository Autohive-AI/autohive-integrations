from unittest.mock import AsyncMock, MagicMock, call

import pytest
from aiohttp import ClientConnectionError
from autohive_integrations_sdk import FetchResponse, HTTPError, RateLimitError
from autohive_integrations_sdk.integration import ResultType

from lightspeed_integration import lightspeed_integration as lightspeed
from write_actions import _write_request

pytestmark = pytest.mark.unit
ID = "11111111-1111-1111-1111-111111111111"
PRODUCT_ID = "22222222-2222-2222-2222-222222222222"
OTHER_ID = "33333333-3333-3333-3333-333333333333"
ORDER_ID = "44444444-4444-4444-4444-444444444444"
BASE = "https://test-store.retail.lightspeed.app/api/2026-10"


def response(data):
    return FetchResponse(status=200, headers={}, data=data)


def customer(**fields):
    return {"id": ID, "first_name": "Test", "last_name": "Customer", **fields}


def order_inputs(**fields):
    return {"name": "Test order", "outlet_id": ID, "products": [{"product_id": PRODUCT_ID, "count": 2}], **fields}


@pytest.fixture
def write_transport(monkeypatch, lightspeed_context):
    lightspeed_context.config = {"max_retries": 3, "timeout": 30}
    context = MagicMock()
    context.fetch = AsyncMock()
    manager = MagicMock()
    manager.__aenter__.return_value = context
    factory = MagicMock(return_value=manager)
    monkeypatch.setattr("write_actions.ExecutionContext", factory)
    return context, factory


async def test_create_customer_uses_no_retry_sdk_context(lightspeed_context, write_transport):
    transport, factory = write_transport
    values = {
        "first_name": "Test",
        "last_name": "Customer",
        "email": None,
        "mobile": "+64 21 123456",
        "physical_postcode": "0110",
        "do_not_email": False,
    }
    transport.fetch.return_value = response({"data": customer(**values)})
    result = await lightspeed.execute_action("create_customer", {"customer": values}, lightspeed_context)
    assert result.type == ResultType.ACTION
    assert result.result.data["customer"]["id"] == ID
    transport.fetch.assert_awaited_once_with(
        BASE + "/customers", method="POST", headers={"Accept": "application/json"}, json=values
    )
    assert factory.call_args.kwargs["request_config"] == {"max_retries": 0, "timeout": 30}
    assert factory.call_args.kwargs["auth"] == lightspeed_context.auth
    assert lightspeed_context.config["max_retries"] == 3
    lightspeed_context.fetch.assert_not_awaited()


async def test_update_preserves_omitted_fields_and_explicit_values(lightspeed_context, write_transport):
    transport, _ = write_transport
    old = customer(
        email="old@example.com",
        mobile="+64 21 123456",
        do_not_email=True,
        enable_promotional_sms=False,
        on_account_limit=0,
        date_of_birth=None,
        physical_postcode="0110",
        balance=99,
        version=20,
    )
    lightspeed_context.fetch.return_value = response({"data": old})
    transport.fetch.return_value = response({"data": customer(email=None)})
    result = await lightspeed.execute_action(
        "update_customer",
        {
            "customer_id": ID,
            "changes": {"email": None, "do_not_email": False},
        },
        lightspeed_context,
    )
    assert result.type == ResultType.ACTION
    body = transport.fetch.call_args.kwargs["json"]
    assert body["email"] is None
    assert body["do_not_email"] is False
    assert body["enable_promotional_sms"] is False
    assert body["on_account_limit"] == 0
    assert body["mobile"] == old["mobile"]
    assert body["physical_postcode"] == "0110"
    assert body["first_name"] == "Test"
    assert not {"id", "version", "balance", "date_of_birth"}.intersection(body)
    assert transport.fetch.call_args.kwargs["method"] == "PUT"
    assert lightspeed_context.fetch.await_count == 1


@pytest.mark.parametrize("old", [{"id": OTHER_ID}, {"id": ID, "first_name": "Test"}])
async def test_update_bad_pre_read_never_writes(lightspeed_context, write_transport, old):
    transport, _ = write_transport
    lightspeed_context.fetch.return_value = response({"data": old})
    result = await lightspeed.execute_action(
        "update_customer", {"customer_id": ID, "changes": {"note": "test"}}, lightspeed_context
    )
    assert result.type == ResultType.ACTION_ERROR
    transport.fetch.assert_not_awaited()


@pytest.mark.parametrize("payload", [None, {}, {"data": {}}, {"data": {"id": OTHER_ID}}])
async def test_uncertain_update_response_is_not_success(lightspeed_context, write_transport, payload):
    transport, _ = write_transport
    lightspeed_context.fetch.return_value = response({"data": customer()})
    transport.fetch.return_value = response(payload)
    result = await lightspeed.execute_action(
        "update_customer", {"customer_id": ID, "changes": {"note": "test"}}, lightspeed_context
    )
    assert result.type == ResultType.ACTION_ERROR
    assert "retrying" in result.result.message


@pytest.mark.parametrize("cost,serialized_cost", [(0, "0"), (12.34, "12.34")])
async def test_create_order_is_open_and_never_sends_received(
    lightspeed_context, write_transport, cost, serialized_cost
):
    transport, _ = write_transport
    transport.fetch.side_effect = [
        response({"data": {"id": ORDER_ID, "type": "SUPPLIER", "status": "OPEN"}}),
        response({"data": {"product_id": PRODUCT_ID, "count": "2.5"}}),
    ]
    inputs = order_inputs(
        supplier_id=OTHER_ID, reference="TEST-1", products=[{"product_id": PRODUCT_ID, "count": 2.5, "cost": cost}]
    )
    result = await lightspeed.execute_action("create_stock_order", inputs, lightspeed_context)
    assert result.type == ResultType.ACTION
    assert result.result.data["stock_order"]["id"] == ORDER_ID
    assert result.result.data["products_count"] == 1
    assert [request.args[0] for request in transport.fetch.await_args_list] == [
        BASE + "/consignments",
        BASE + f"/consignments/{ORDER_ID}/products",
    ]
    header = transport.fetch.call_args_list[0].kwargs["json"]
    assert header == {
        "data": {
            "name": "Test order",
            "outlet_id": ID,
            "type": "SUPPLIER",
            "status": "OPEN",
            "supplier_id": OTHER_ID,
            "reference": "TEST-1",
        }
    }
    item = transport.fetch.call_args_list[1].kwargs["json"]
    assert item == {"data": {"product_id": PRODUCT_ID, "count": "2.5", "cost": serialized_cost}}
    assert "received" not in item["data"]
    assert all(call.kwargs["method"] == "POST" for call in transport.fetch.call_args_list)


async def test_create_order_with_50_products(lightspeed_context, write_transport):
    transport, _ = write_transport
    products = [{"product_id": f"00000000-0000-0000-0000-{index:012d}", "count": index} for index in range(1, 51)]
    created = {"id": ORDER_ID, "type": "SUPPLIER", "status": "OPEN"}
    acknowledgements = [{"product_id": product["product_id"], "count": str(product["count"])} for product in products]
    transport.fetch.side_effect = [response({"data": created})] + [
        response({"data": item}) for item in acknowledgements
    ]

    result = await lightspeed.execute_action("create_stock_order", order_inputs(products=products), lightspeed_context)

    assert result.type == ResultType.ACTION
    assert result.result.data == {"stock_order": created, "products": acknowledgements, "products_count": 50}
    assert transport.fetch.await_count == 51
    assert transport.fetch.await_args_list[0] == call(
        BASE + "/consignments",
        method="POST",
        headers={"Accept": "application/json"},
        json={"data": {"name": "Test order", "outlet_id": ID, "type": "SUPPLIER", "status": "OPEN"}},
    )
    assert transport.fetch.await_args_list[1:] == [
        call(
            BASE + f"/consignments/{ORDER_ID}/products",
            method="POST",
            headers={"Accept": "application/json"},
            json={"data": item},
        )
        for item in acknowledgements
    ]


@pytest.mark.parametrize(
    "failure", [HTTPError(500, "private"), ClientConnectionError("private"), TimeoutError(), ValueError("private")]
)
async def test_partial_order_failure_reports_id_and_stops(lightspeed_context, write_transport, failure):
    transport, _ = write_transport
    transport.fetch.side_effect = [response({"data": {"id": ID, "type": "SUPPLIER", "status": "OPEN"}}), failure]
    result = await lightspeed.execute_action("create_stock_order", order_inputs(), lightspeed_context)
    assert result.type == ResultType.ACTION_ERROR
    assert ID in result.result.message
    assert "Only 0 of 1" in result.result.message
    assert "may have completed" in result.result.message
    assert "private" not in result.result.message
    assert transport.fetch.await_count == 2


@pytest.mark.parametrize("item_payload", [{}, {"data": {"product_id": OTHER_ID}}])
async def test_bad_order_item_acknowledgement(lightspeed_context, write_transport, item_payload):
    transport, _ = write_transport
    transport.fetch.side_effect = [
        response({"data": {"id": ID, "type": "SUPPLIER", "status": "OPEN"}}),
        response(item_payload),
    ]
    result = await lightspeed.execute_action("create_stock_order", order_inputs(), lightspeed_context)
    assert result.type == ResultType.ACTION_ERROR
    assert ID in result.result.message


async def test_partial_order_keeps_confirmed_count_and_stops_before_next_item(lightspeed_context, write_transport):
    transport, _ = write_transport
    transport.fetch.side_effect = [
        response({"data": {"id": ID, "type": "SUPPLIER", "status": "OPEN"}}),
        response({"data": {"product_id": PRODUCT_ID}}),
        HTTPError(500, "private"),
    ]
    result = await lightspeed.execute_action(
        "create_stock_order",
        order_inputs(
            products=[
                {"product_id": PRODUCT_ID, "count": 1},
                {"product_id": OTHER_ID, "count": 1},
                {"product_id": ID, "count": 1},
            ]
        ),
        lightspeed_context,
    )
    assert result.type == ResultType.ACTION_ERROR
    assert "Only 1 of 3" in result.result.message
    assert ID in result.result.message
    assert transport.fetch.await_count == 3


@pytest.mark.parametrize(
    "header",
    [
        {"id": ID, "type": "SUPPLIER", "status": "RECEIVED"},
        {"id": "not-a-uuid", "type": "SUPPLIER", "status": "OPEN"},
    ],
)
async def test_unexpected_created_order_never_adds_items(lightspeed_context, write_transport, header):
    transport, _ = write_transport
    transport.fetch.return_value = response({"data": header})
    result = await lightspeed.execute_action("create_stock_order", order_inputs(), lightspeed_context)
    assert result.type == ResultType.ACTION_ERROR
    assert "retrying" in result.result.message
    transport.fetch.assert_awaited_once()


async def test_duplicate_order_product_rejected_before_creation(lightspeed_context, write_transport):
    transport, _ = write_transport
    result = await lightspeed.execute_action(
        "create_stock_order",
        order_inputs(
            products=[
                {"product_id": PRODUCT_ID, "count": 1},
                {"product_id": PRODUCT_ID, "count": 2},
            ]
        ),
        lightspeed_context,
    )
    assert result.type == ResultType.ACTION_ERROR
    transport.fetch.assert_not_awaited()


@pytest.mark.parametrize(
    "action,inputs",
    [
        ("create_customer", {"customer": {"first_name": " ", "last_name": "X"}}),
        ("create_customer", {"customer": {"first_name": "X", "last_name": "Y", "balance": 9}}),
        ("update_customer", {"customer_id": ID, "changes": {}}),
        ("update_customer", {"customer_id": ID, "changes": {"id": OTHER_ID}}),
        ("create_stock_order", order_inputs(products=[])),
        ("create_stock_order", order_inputs(status="RECEIVED")),
        ("create_stock_order", order_inputs(products=[{"product_id": PRODUCT_ID, "count": 0}])),
        ("create_stock_order", order_inputs(products=[{"product_id": PRODUCT_ID, "count": 1, "received": 1}])),
    ],
)
async def test_write_schema_validation(lightspeed_context, write_transport, action, inputs):
    transport, _ = write_transport
    result = await lightspeed.execute_action(action, inputs, lightspeed_context)
    assert result.type == ResultType.VALIDATION_ERROR
    transport.fetch.assert_not_awaited()
    lightspeed_context.fetch.assert_not_awaited()


@pytest.mark.parametrize(
    "failure,phrase",
    [
        (HTTPError(401, "private"), "write scopes"),
        (HTTPError(403, "private"), "write scopes"),
        (HTTPError(409, "private"), "HTTP 409"),
        (HTTPError(500, "private"), "may have completed"),
        (RateLimitError(30, 429, "private"), "rate limit"),
        (ClientConnectionError("private"), "may have completed"),
        (TimeoutError(), "may have completed"),
    ],
)
async def test_write_errors_never_retry_or_leak_body(lightspeed_context, write_transport, failure, phrase):
    transport, _ = write_transport
    transport.fetch.side_effect = failure
    result = await lightspeed.execute_action(
        "create_customer", {"customer": {"first_name": "X", "last_name": "Y"}}, lightspeed_context
    )
    assert result.type == ResultType.ACTION_ERROR
    assert phrase in result.result.message
    assert "private" not in result.result.message
    transport.fetch.assert_awaited_once()


async def test_invalid_store_never_constructs_write_transport(lightspeed_context, write_transport):
    _, factory = write_transport
    lightspeed_context.metadata = {"domain_prefix": "shop.evil.example"}
    result = await lightspeed.execute_action(
        "create_customer", {"customer": {"first_name": "X", "last_name": "Y"}}, lightspeed_context
    )
    assert result.type == ResultType.ACTION_ERROR
    factory.assert_not_called()


async def test_transport_uses_real_sdk_with_zero_network_retries(monkeypatch):
    from autohive_integrations_sdk import ExecutionContext

    session = MagicMock()
    session.request.side_effect = ClientConnectionError("test connection failure")
    session.close = AsyncMock()
    monkeypatch.setattr("autohive_integrations_sdk.integration.aiohttp.ClientSession", MagicMock(return_value=session))
    async with ExecutionContext(
        auth={"auth_type": "PlatformOauth2", "credentials": {"access_token": "test"}},  # nosec B105
        metadata={"domain_prefix": "test-store"},
    ) as source:
        with pytest.raises(ClientConnectionError):
            await _write_request(source, "/customers", "POST", {"first_name": "X", "last_name": "Y"})
    session.request.assert_called_once()
