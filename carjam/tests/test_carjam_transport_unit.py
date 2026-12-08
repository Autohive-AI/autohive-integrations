"""Exercise real SDK transport retry behavior without making network requests."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp import ClientConnectionError
from autohive_integrations_sdk import ExecutionContext, ResultType

from carjam_api import carjam_api

pytestmark = [pytest.mark.unit, pytest.mark.asyncio]


@pytest.mark.parametrize("error", [ClientConnectionError("connection lost"), TimeoutError("response timed out")])
async def test_vehicle_transport_failure_sends_only_one_request(monkeypatch, error):
    session = MagicMock()
    session.close = AsyncMock()
    session.request.side_effect = error
    monkeypatch.setattr("autohive_integrations_sdk.integration.aiohttp.ClientSession", lambda: session)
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
