import asyncio
import logging
from unittest.mock import AsyncMock, MagicMock
from urllib.parse import quote

import aiohttp
import pytest
from autohive_integrations_sdk import ExecutionContext, HTTPError, RateLimitError, ResultType

from lightspeed_integration import lightspeed_integration as lightspeed
from lightspeed_transport import fetch

pytestmark = pytest.mark.unit
ID = "11111111-1111-1111-1111-111111111111"
EMAIL = "private-customer@example.com"
TOKEN = "synthetic-transport-token"  # nosec B105
URL = "https://test-store.retail.lightspeed.app/api/2026-10/search?email=" + quote(EMAIL)


@pytest.fixture
def source():
    return ExecutionContext(
        auth={"auth_type": "PlatformOauth2", "credentials": {"access_token": TOKEN}},
        metadata={"domain_prefix": "test-store"},
        request_config={"max_retries": 3, "timeout": 12},
        logger=logging.getLogger("autohive_integrations_sdk.integration"),
    )


@pytest.fixture
def http_response(monkeypatch):
    response = MagicMock()
    response.status = 422
    response.headers = {"Content-Type": "application/json", "Set-Cookie": TOKEN}
    response.json = AsyncMock(return_value={"email": EMAIL})
    response.text = AsyncMock(return_value=EMAIL)
    response.__aenter__.return_value = response
    session = MagicMock()
    session.request.return_value = response
    session.__aenter__.return_value = session
    factory = MagicMock(return_value=session)
    monkeypatch.setattr("lightspeed_transport.aiohttp.ClientSession", factory)
    return response, session, factory


def assert_private(capsys, caplog, message):
    captured = capsys.readouterr()
    for output in (captured.out, captured.err, caplog.text, message):
        assert EMAIL not in output
        assert quote(EMAIL) not in output
        assert TOKEN not in output
        assert "?email=" not in output


@pytest.mark.parametrize("status", [301, 401, 403, 422, 429, 500])
async def test_failed_transport_never_reads_or_logs_provider_data(source, http_response, capsys, caplog, status):
    response, session, _ = http_response
    response.status = status
    response.headers["Retry-After"] = "invalid-private-value"
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(HTTPError) as caught:
            await fetch(source, URL, method="PUT", json={"email": EMAIL})
    assert caught.value.status == status
    assert caught.value.headers == {}
    if status == 429:
        assert isinstance(caught.value, RateLimitError)
        assert caught.value.retry_after == 60
    response.json.assert_not_awaited()
    response.text.assert_not_awaited()
    session.request.assert_called_once()
    assert_private(capsys, caplog, str(caught.value))


@pytest.mark.parametrize(
    "action,inputs",
    [
        ("get_retailer", {}),
        ("search_customers", {"email": EMAIL}),
        ("search_sales", {"customer_name": EMAIL}),
        ("get_customer", {"customer_id": ID}),
        ("create_customer", {"customer": {"first_name": "Test", "last_name": "Customer", "email": EMAIL}}),
        ("update_customer", {"customer_id": ID, "changes": {"email": EMAIL}}),
    ],
)
async def test_action_error_logs_exclude_customer_data(source, http_response, capsys, caplog, action, inputs):
    with caplog.at_level(logging.DEBUG):
        result = await lightspeed.execute_action(action, inputs, source)
    assert result.type == ResultType.ACTION_ERROR
    assert "422" in result.result.message
    source.logger.error("Safe diagnostic: %s", result.result.message)
    assert_private(capsys, caplog, result.result.message)


async def test_success_preserves_json_auth_timeout_and_closes_session(source, http_response):
    response, session, factory = http_response
    response.status = 200
    result = await fetch(source, URL, method="PUT", headers={"Accept": "application/json"}, json={"email": EMAIL})
    assert result.data == {"email": EMAIL}
    assert result.status == 200
    request = session.request.call_args
    assert request.args == ("PUT", URL)
    assert request.kwargs["json"] == {"email": EMAIL}
    assert request.kwargs["headers"] == {"Accept": "application/json", "Authorization": f"Bearer {TOKEN}"}
    assert request.kwargs["allow_redirects"] is False
    assert factory.call_args.kwargs["timeout"].total == 12
    session.__aexit__.assert_awaited_once()
    assert source.config["max_retries"] == 3


async def test_invalid_success_json_does_not_log_parser_error(source, http_response, capsys, caplog):
    response, session, _ = http_response
    response.status = 200
    response.json.side_effect = ValueError(EMAIL)
    with pytest.raises(ValueError, match="invalid JSON") as caught:
        await fetch(source, URL)
    assert_private(capsys, caplog, str(caught.value))
    session.__aexit__.assert_awaited_once()


@pytest.mark.parametrize("action", ["get_retailer", "search_customers"])
@pytest.mark.parametrize("failure", [aiohttp.ClientConnectionError(EMAIL), TimeoutError(EMAIL)])
async def test_read_connection_failure_returns_safe_error(source, http_response, capsys, caplog, action, failure):
    _, session, _ = http_response
    session.request.side_effect = failure
    result = await lightspeed.execute_action(action, {}, source)
    assert result.type == ResultType.ACTION_ERROR
    assert "interrupted" in result.result.message
    session.request.assert_called_once()
    assert_private(capsys, caplog, result.result.message)


async def test_update_error_after_pre_read_does_not_log_customer_snapshot(source, http_response, capsys, caplog):
    failed, session, _ = http_response
    current = MagicMock()
    current.status = 200
    current.json = AsyncMock(return_value={"data": {"id": ID, "first_name": "Test", "last_name": "Customer"}})
    current.__aenter__.return_value = current
    session.request.side_effect = [current, failed]
    with caplog.at_level(logging.DEBUG):
        result = await lightspeed.execute_action(
            "update_customer", {"customer_id": ID, "changes": {"email": EMAIL}}, source
        )
    assert result.type == ResultType.ACTION_ERROR
    assert "422" in result.result.message
    assert [call.args[0] for call in session.request.call_args_list] == ["GET", "PUT"]
    assert session.request.call_args.kwargs["json"]["email"] == EMAIL
    assert_private(capsys, caplog, result.result.message)


async def test_socket_error_is_not_retried_by_aiohttp(source, monkeypatch, capsys, caplog):
    # Use aiohttp's real request loop with only the connection and send mocked.
    connect = AsyncMock(return_value=MagicMock())
    send = AsyncMock(side_effect=aiohttp.ClientOSError(104, EMAIL))
    monkeypatch.setattr(aiohttp.TCPConnector, "connect", connect)
    monkeypatch.setattr(aiohttp.ClientRequest, "send", send)
    with pytest.raises(aiohttp.ClientConnectionError) as caught:
        await fetch(source, URL, method="PUT", json={"email": EMAIL})
    send.assert_awaited_once()
    assert_private(capsys, caplog, str(caught.value))


@pytest.mark.parametrize("method", ["GET", "POST", "PUT"])
async def test_disconnect_sends_once_through_real_aiohttp(source, method, capsys, caplog):
    # A loopback peer reads the full request then disconnects without a response.
    # This reaches aiohttp's internal retry loop, unlike mocking session.request.
    requests = []
    tasks = set()

    async def disconnect(reader, writer):
        task = asyncio.current_task()
        tasks.add(task)
        try:
            header = await reader.readuntil(b"\r\n\r\n")
            length = next(
                (
                    int(line.split(b":", 1)[1])
                    for line in header.split(b"\r\n")
                    if line.lower().startswith(b"content-length:")
                ),
                0,
            )
            body = await reader.readexactly(length)
            requests.append((header, body))
        finally:
            writer.close()
            await writer.wait_closed()
            tasks.discard(task)

    server = await asyncio.start_server(disconnect, "127.0.0.1", 0)
    try:
        port = server.sockets[0].getsockname()[1]
        with pytest.raises(aiohttp.ClientConnectionError) as caught:
            await fetch(
                source, f"http://127.0.0.1:{port}/customers?email={quote(EMAIL)}", method=method, json={"email": EMAIL}
            )
        assert len(requests) == 1
        assert requests[0][0].startswith(method.encode() + b" /customers")
        assert EMAIL.encode() in requests[0][1]
        assert_private(capsys, caplog, str(caught.value))
    finally:
        server.close()
        await server.wait_closed()
        if tasks:
            await asyncio.gather(*tasks)


@pytest.mark.parametrize("action,inputs", [("list_products", {}), ("get_product", {"product_id": ID})])
async def test_composite_components_rejected_on_product_actions(lightspeed_context, action, inputs):
    result = await lightspeed.execute_action(
        action, {**inputs, "includes": ["composite_components"]}, lightspeed_context
    )
    assert result.type == ResultType.VALIDATION_ERROR
    lightspeed_context.fetch.assert_not_awaited()


async def test_composite_components_uses_family_endpoint(lightspeed_context):
    from autohive_integrations_sdk import FetchResponse

    lightspeed_context.fetch.return_value = FetchResponse(
        status=200, headers={}, data={"data": {"id": ID}, "includes": {"composite_components": [{"id": ID}]}}
    )
    result = await lightspeed.execute_action(
        "get_product_family", {"product_family_id": ID, "includes": ["composite_components"]}, lightspeed_context
    )
    assert result.type == ResultType.ACTION
    assert result.result.data["includes"]["composite_components"] == [{"id": ID}]
    assert lightspeed_context.fetch.call_args.args[0].endswith(
        f"/product_families/{ID}?includes%5B%5D=composite_components"
    )
