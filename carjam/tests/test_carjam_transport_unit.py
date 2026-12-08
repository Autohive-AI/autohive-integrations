"""Exercise the direct transport without making network requests."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp import ClientConnectionError
from autohive_integrations_sdk import ExecutionContext, ResultType

from carjam_api import TEST_HEADERS, carjam_api

pytestmark = [pytest.mark.unit, pytest.mark.asyncio]


@pytest.fixture
def direct_session(monkeypatch):
    session = MagicMock()
    session.close = AsyncMock()
    session.__aenter__.return_value = session

    async def close_session(*args):
        await session.close()

    session.__aexit__.side_effect = close_session
    monkeypatch.setattr("carjam_runtime.aiohttp.ClientSession", lambda: session)
    response = MagicMock()
    response.status = 200
    response.headers = {"Content-Type": "application/json"}
    response.json = AsyncMock(return_value={"idh": {"vehicle": {"make": "EXAMPLE"}}})
    response.text = AsyncMock(
        return_value="<message><carjam>1</carjam><mvr>1</mvr><ppsr>1</ppsr><alive>1</alive></message>"
    )
    session.request.return_value.__aenter__ = AsyncMock(return_value=response)
    return session, response


@pytest.mark.parametrize("action", ["get_vehicle", "get_service_status"])
async def test_direct_transport_preserves_request_contract_and_closes_session(direct_session, action):
    session, response = direct_session
    if action == "get_service_status":
        response.headers = {"Content-Type": "application/xml"}
    context = ExecutionContext(
        auth={"auth_type": "Custom", "credentials": {"api_key": "dummy-test-key", "environment": "test"}},
        request_config={"max_retries": 5, "timeout": 11},
    )
    context.fetch = AsyncMock(side_effect=AssertionError("SDK fetch must not run"))
    inputs = {"plate": "test 01"} if action == "get_vehicle" else {}

    result = await carjam_api.execute_action(action, inputs, context)

    assert result.type == ResultType.ACTION
    context.fetch.assert_not_awaited()
    session.request.assert_called_once()
    session.close.assert_awaited_once()
    args = session.request.call_args.kwargs
    assert args["allow_redirects"] is False
    assert args["raise_for_status"] is False
    assert args["ssl"] is True
    assert args["timeout"].total == 11
    assert args["headers"]["Authorization"] == TEST_HEADERS["Authorization"]
    assert session._retry_connection is False
    assert context.config == {"max_retries": 5, "timeout": 11}
    if action == "get_vehicle":
        assert args["method"] == "POST"
        assert args["url"] == "https://test.carjam.co.nz/api/car/"
        assert args["params"]["plate"] == "TEST01"
        assert "key" not in args["params"]
        assert args["data"] == {"key": "dummy-test-key"}
        assert args["headers"]["Content-Type"] == "application/x-www-form-urlencoded"
    else:
        assert args["method"] == "GET"
        assert args["url"] == "https://test.carjam.co.nz/api/availability/"
        assert args["params"] is None
        assert args["data"] is None


@pytest.mark.parametrize("retry_after", ["7", "invalid", "-1"])
async def test_http_rate_limit_is_not_retried_or_parsed(direct_session, retry_after):
    session, response = direct_session
    response.status = 429
    response.headers["Retry-After"] = retry_after
    context = ExecutionContext(auth={"auth_type": "Custom", "credentials": {"api_key": "dummy-test-key"}})

    result = await carjam_api.execute_action("get_vehicle", {"plate": "TEST01"}, context)

    assert result.type == ResultType.ACTION_ERROR
    assert "rate limit reached" in result.result.message
    if retry_after == "7":
        assert "7 seconds" in result.result.message
    session.request.assert_called_once()
    session.close.assert_awaited_once()
    response.json.assert_not_awaited()
    response.text.assert_not_awaited()


async def test_redirect_is_not_followed_or_read(direct_session):
    session, response = direct_session
    response.status = 302
    response.headers = {"Location": "https://example.invalid/private"}
    context = ExecutionContext(auth={"auth_type": "Custom", "credentials": {"api_key": "dummy-test-key"}})

    result = await carjam_api.execute_action("get_vehicle", {"plate": "TEST01"}, context)

    assert result.type == ResultType.ACTION_ERROR
    assert "302" in result.result.message
    session.request.assert_called_once()
    response.json.assert_not_awaited()
    response.text.assert_not_awaited()


async def test_unknown_replay_control_fails_before_sending(direct_session):
    session, _ = direct_session
    del session._retry_connection
    context = ExecutionContext(auth={"auth_type": "Custom", "credentials": {"api_key": "dummy-test-key"}})

    result = await carjam_api.execute_action("get_vehicle", {"plate": "TEST01"}, context)

    assert result.type == ResultType.ACTION_ERROR
    session.request.assert_not_called()
    session.close.assert_awaited_once()


@pytest.mark.parametrize("status", [200, 400])
async def test_provider_not_found_code_survives_direct_transport(direct_session, status, capsys, caplog):
    session, response = direct_session
    response.status = status
    response.json.return_value = {
        "scode": "err-motochek-plate-or-vin-not-found",
        "message": "SYNTHETIC_PRIVATE_FIELD",
    }
    context = ExecutionContext(auth={"auth_type": "Custom", "credentials": {"api_key": "dummy-test-key"}})

    result = await carjam_api.execute_action("get_vehicle", {"plate": "TEST01"}, context)

    assert result.type == ResultType.ACTION_ERROR
    assert "No vehicle was found" in result.result.message
    captured = capsys.readouterr()
    assert "SYNTHETIC_PRIVATE_FIELD" not in repr(result) + captured.out + captured.err + caplog.text
    session.request.assert_called_once()


async def test_only_documented_uncharged_throttle_is_retried(direct_session, monkeypatch):
    session, response = direct_session
    response.json.side_effect = [
        {"scode": "err-too-many-requests"},
        {"idh": {"vehicle": {"make": "EXAMPLE"}}},
    ]
    sleep = AsyncMock()
    monkeypatch.setattr("carjam_api.asyncio.sleep", sleep)
    context = ExecutionContext(auth={"auth_type": "Custom", "credentials": {"api_key": "dummy-test-key"}})

    result = await carjam_api.execute_action("get_vehicle", {"plate": "TEST01"}, context)

    assert result.type == ResultType.ACTION
    assert session.request.call_count == 2
    assert session.close.await_count == 2
    sleep.assert_awaited_once_with(2)


@pytest.mark.parametrize("error", [ClientConnectionError("connection lost"), TimeoutError("response timed out")])
async def test_vehicle_transport_failure_sends_only_one_request(monkeypatch, error):
    session = MagicMock()
    session.__aenter__.return_value = session
    session.close = AsyncMock()

    async def close_session(*args):
        await session.close()

    session.__aexit__.side_effect = close_session
    session.request.side_effect = error
    monkeypatch.setattr("carjam_runtime.aiohttp.ClientSession", lambda: session)
    sleep = AsyncMock()
    monkeypatch.setattr("carjam_api.asyncio.sleep", sleep)
    context = ExecutionContext(auth={"auth_type": "Custom", "credentials": {"api_key": "dummy-test-key"}})
    original_config = context.config

    result = await carjam_api.execute_action("get_vehicle", {"plate": "TEST01"}, context)

    assert result.type == ResultType.ACTION_ERROR
    assert "request did not complete" in result.result.message
    assert "charge may apply" in result.result.message
    session.request.assert_called_once()
    assert session.request.call_args.kwargs["method"] == "POST"
    sleep.assert_not_awaited()
    session.close.assert_awaited_once()
    assert context.config is original_config
    assert context.config == {"max_retries": 3, "timeout": 30}
