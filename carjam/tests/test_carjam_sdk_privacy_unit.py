"""CarJam-local privacy protections exercised through the SDK action boundary."""

import traceback
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp import ClientConnectionError, ClientError
from autohive_integrations_sdk import ActionResult, ExecutionContext, ResultType

from carjam_api import carjam_api
from carjam_runtime import request

pytestmark = [pytest.mark.unit, pytest.mark.asyncio]
PRIVATE_MARKER = "SYNTHETIC_PRIVATE_FIELD"


@pytest.fixture
def http_session(monkeypatch):
    session = MagicMock()
    session.close = AsyncMock()
    session.__aenter__.return_value = session

    async def close_session(*args):
        await session.close()

    session.__aexit__.side_effect = close_session
    monkeypatch.setattr("carjam_runtime.aiohttp.ClientSession", lambda: session)
    return session


@pytest.mark.parametrize("action", ["get_vehicle", "get_service_status"])
@pytest.mark.parametrize("failure", ["http", "connection", "json"])
async def test_transport_does_not_log_private_data(http_session, action, failure, capsys, caplog):
    response = MagicMock()
    response.status = 503 if failure == "http" else 200
    response.headers = {"Content-Type": "application/json"}
    response.json = AsyncMock(return_value={"address": PRIVATE_MARKER})
    response.text = AsyncMock(return_value=PRIVATE_MARKER)
    http_session.request.return_value.__aenter__ = AsyncMock(return_value=response)
    if failure == "connection":
        http_session.request.side_effect = ClientConnectionError(PRIVATE_MARKER)
    elif failure == "json":
        response.json.side_effect = ValueError(PRIVATE_MARKER)
    context = ExecutionContext(auth={"auth_type": "Custom", "credentials": {"api_key": PRIVATE_MARKER}})
    context.fetch = AsyncMock(side_effect=AssertionError("SDK fetch must not run"))

    inputs = {"plate": "TEST01"} if action == "get_vehicle" else {}
    result = await carjam_api.execute_action(action, inputs, context)

    assert result.type == ResultType.ACTION_ERROR
    context.fetch.assert_not_awaited()
    http_session.request.assert_called_once()
    http_session.close.assert_awaited_once()
    captured = capsys.readouterr()
    assert PRIVATE_MARKER not in captured.out + captured.err + caplog.text + repr(result)


@pytest.mark.parametrize("source", ["auth", "input", "unknown_auth_type", "extra_auth", "extra_input", "action"])
async def test_validation_does_not_echo_private_values(mock_context, source, capsys, caplog):
    inputs = {"plate": "TEST01"}
    action = "get_vehicle"
    expected_source = "input"
    if source == "auth":
        mock_context.auth["credentials"]["api_key"] = {"secret": PRIVATE_MARKER}
        expected_source = "auth"
    elif source == "unknown_auth_type":
        mock_context.auth["auth_type"] = PRIVATE_MARKER
        expected_source = "auth"
    elif source == "extra_auth":
        mock_context.auth["credentials"][PRIVATE_MARKER] = PRIVATE_MARKER
        expected_source = "auth"
    elif source == "extra_input":
        inputs[PRIVATE_MARKER] = PRIVATE_MARKER
    elif source == "action":
        action = PRIVATE_MARKER
        expected_source = "legacy"
    else:
        inputs["plate"] = PRIVATE_MARKER

    result = await carjam_api.execute_action(action, inputs, mock_context)

    assert result.type == ResultType.VALIDATION_ERROR
    assert result.result["source"] == expected_source
    assert result.result["property"] is None
    assert result.result["value"] is None
    mock_context.fetch.assert_not_awaited()
    captured = capsys.readouterr()
    assert PRIVATE_MARKER not in repr(result) + captured.out + captured.err + caplog.text


async def test_output_validation_does_not_echo_private_values(mock_context, monkeypatch, capsys, caplog):
    handler = carjam_api._action_handlers["get_vehicle"]
    monkeypatch.setattr(handler, "execute", AsyncMock(return_value=ActionResult(data={"private": PRIVATE_MARKER})))

    result = await carjam_api.execute_action("get_vehicle", {"plate": "TEST01"}, mock_context)

    assert result.type == ResultType.VALIDATION_ERROR
    assert result.result["source"] == "output"
    captured = capsys.readouterr()
    assert PRIVATE_MARKER not in repr(result) + captured.out + captured.err + caplog.text


async def test_transport_exception_traceback_excludes_private_details(http_session):
    http_session.request.side_effect = ClientConnectionError(PRIVATE_MARKER)
    context = ExecutionContext(auth={})

    with pytest.raises(ClientError) as error:
        await request(context, f"https://example.invalid/{PRIVATE_MARKER}")

    assert PRIVATE_MARKER not in "".join(traceback.format_exception(error.value))
    assert error.value.__suppress_context__ is True
