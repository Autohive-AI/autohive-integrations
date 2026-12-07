"""Regression tests for decoded-query authentication and null date preservation."""

import base64
import hashlib
import hmac
import importlib
import socket
from urllib.parse import unquote

import pytest
from aiohttp import web
from autohive_integrations_sdk import ExecutionContext, FetchResponse, HTTPError, ResultType

from unleashed.unleashed import unleashed

module = importlib.import_module("unleashed.unleashed")
pytestmark = pytest.mark.unit
GUID = "00000000-0000-4000-8000-00000000000a"
ORDER = {
    "OrderDate": "2024-12-02",
    "OrderStatus": "Parked",
    "ExchangeRate": 1,
    "Tax": {"TaxRate": 0.15},
    "Warehouse": {"WarehouseCode": "MAIN"},
    "RequiredDate": None,
    "Comments": None,
}


def signature(query):
    return base64.b64encode(hmac.new(b"test-unleashed-key", query.encode(), hashlib.sha256).digest()).decode()


@pytest.mark.parametrize(
    "action,inputs,encoded,decoded",
    [
        (
            "list_sales_orders",
            {"custom_order_status": "Awaiting Assem", "page_size": 5},
            "customOrderStatus=Awaiting%20Assem&pageSize=5",
            "customOrderStatus=Awaiting Assem&pageSize=5",
        ),
        (
            "list_stock_on_hand",
            {"warehouse_name": "Example Warehouse", "page_size": 5},
            "warehouseName=Example%20Warehouse&pageSize=5",
            "warehouseName=Example Warehouse&pageSize=5",
        ),
        ("list_products", {"search": "A+B", "page_size": 5}, "product=A%2BB&pageSize=5", "product=A+B&pageSize=5"),
        ("list_products", {"search": "%20", "page_size": 5}, "product=%2520&pageSize=5", "product=%20&pageSize=5"),
    ],
)
async def test_canonical_decoded_signature_is_used_once(mock_context, action, inputs, encoded, decoded):
    mock_context.fetch.return_value = FetchResponse(200, {}, {"Items": []})
    result = await unleashed.execute_action(action, inputs, mock_context)
    assert result.type == ResultType.ACTION
    call = mock_context.fetch.call_args
    assert call.args[0].partition("?")[2] == encoded
    assert call.kwargs["headers"]["api-auth-signature"] == signature(decoded)
    mock_context.fetch.assert_awaited_once()


async def test_returned_403_is_not_retried(mock_context):
    mock_context.fetch.side_effect = [FetchResponse(403, {}, {}), FetchResponse(200, {}, {"Items": []})]
    result = await unleashed.execute_action(
        "list_sales_orders", {"custom_order_status": "Awaiting Assem"}, mock_context
    )
    assert result.type == ResultType.ACTION_ERROR
    mock_context.fetch.assert_awaited_once()


async def test_auth_failure_is_bounded_and_does_not_invent_empty_success(mock_context):
    mock_context.fetch.side_effect = HTTPError(403, "Rejected")
    result = await unleashed.execute_action(
        "list_sales_orders", {"custom_order_status": "Awaiting Assem"}, mock_context
    )
    assert result.type == ResultType.ACTION_ERROR
    assert "403" in result.result.message
    mock_context.fetch.assert_awaited_once()


@pytest.mark.parametrize("status", [400, 429, 500, 503])
async def test_other_http_errors_do_not_trigger_signature_retry(mock_context, status):
    mock_context.fetch.side_effect = HTTPError(status, "Rejected")
    result = await unleashed.execute_action(
        "list_sales_orders", {"custom_order_status": "Awaiting Assem"}, mock_context
    )
    assert result.type == ResultType.ACTION_ERROR
    mock_context.fetch.assert_awaited_once()


async def test_unencoded_403_is_not_retried(mock_context):
    mock_context.fetch.side_effect = HTTPError(403, "Rejected")
    result = await unleashed.execute_action("list_sales_orders", {"order_status": "Parked"}, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    mock_context.fetch.assert_awaited_once()


async def test_successful_encoded_query_is_not_retried(mock_context):
    mock_context.fetch.return_value = FetchResponse(200, {}, {"Items": []})
    result = await unleashed.execute_action(
        "list_sales_orders", {"custom_order_status": "Awaiting Assem"}, mock_context
    )
    assert result.type == ResultType.ACTION
    mock_context.fetch.assert_awaited_once()


async def test_writes_never_get_signature_retry(mock_context):
    mock_context.fetch.side_effect = HTTPError(403, "Rejected")
    result = await module._request(
        mock_context, "/SalesOrders", params={"test": "two words"}, method="POST", body={"Guid": GUID}
    )
    assert result.message.startswith("Unleashed request failed (HTTP 403)")
    mock_context.fetch.assert_awaited_once()
    assert mock_context.fetch.call_args.kwargs["retry_count"] == 3


@pytest.mark.parametrize(
    "action,inputs,path",
    [
        ("list_sales_orders", {"custom_order_status": "Awaiting Assem", "page_size": 5}, "/SalesOrders/1"),
        ("list_stock_on_hand", {"warehouse_name": "Example Warehouse", "page_size": 5}, "/StockOnHand/1"),
    ],
)
async def test_real_sdk_against_decoded_query_auth_server(monkeypatch, mock_context, action, inputs, path):
    """Exercise the real SDK against a decoded-query validator."""
    requests = []

    async def endpoint(request):
        query = request.raw_path.partition("?")[2]
        requests.append(query)
        if request.headers["api-auth-signature"] != signature(unquote(query)):
            return web.json_response({"Message": "Invalid signature"}, status=403)
        return web.json_response({"Items": [{"Verified": True}]})

    app = web.Application()
    app.router.add_get(path, endpoint)
    runner = web.AppRunner(app)
    await runner.setup()
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen(8)
    sock.setblocking(False)
    try:
        await web.SockSite(runner, sock).start()
        monkeypatch.setattr(module, "BASE_URL", f"http://127.0.0.1:{sock.getsockname()[1]}")
        async with ExecutionContext(auth=mock_context.auth) as context:
            result = await unleashed.execute_action(action, inputs, context)
        assert result.type == ResultType.ACTION
        assert result.result.data["items"] == [{"Verified": True}]
        assert len(requests) == 1
    finally:
        await runner.cleanup()
        sock.close()


async def test_comments_only_update_on_null_date_is_blocked(mock_context):
    saved = {**ORDER, "Comments": "New comment"}
    mock_context.fetch.side_effect = [FetchResponse(200, {}, ORDER), FetchResponse(200, {}, saved)]
    result = await unleashed.execute_action(
        "update_sales_order",
        {
            "order_guid": GUID,
            "order": {"Comments": "New comment"},
        },
        mock_context,
    )
    assert result.type == ResultType.ACTION_ERROR
    assert "No write sent" in result.result.message
    mock_context.fetch.assert_awaited_once()
    assert ORDER["RequiredDate"] is None and ORDER["Comments"] is None


async def test_explicit_required_date_clear_is_rejected(mock_context):
    mock_context.fetch.return_value = FetchResponse(200, {}, {**ORDER, "RequiredDate": "/Date(1704067200000)/"})
    result = await unleashed.execute_action(
        "update_sales_order",
        {
            "order_guid": GUID,
            "order": {"RequiredDate": None},
        },
        mock_context,
    )
    assert result.type == ResultType.VALIDATION_ERROR
    mock_context.fetch.assert_not_awaited()


async def test_explicit_date_change_is_not_overwritten_by_old_null(mock_context):
    mock_context.fetch.return_value = FetchResponse(200, {}, ORDER)
    result = await unleashed.execute_action(
        "update_sales_order",
        {
            "order_guid": GUID,
            "order": {"RequiredDate": "2024-12-15"},
        },
        mock_context,
    )
    assert result.type == ResultType.ACTION
    assert write_call(mock_context).kwargs["json"]["RequiredDate"] == "2024-12-15"


def write_call(context):
    return next(call for call in reversed(context.fetch.call_args_list) if call.kwargs.get("method") in {"POST", "PUT"})
