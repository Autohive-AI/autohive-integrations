"""Strict expected failures expose SDK 2.1.0 privacy defects, not passing privacy checks.

The real SDK fetch/validation paths run here. Only the HTTP session is mocked.
Remove an xfail only after its upstream defect is fixed and its assertion passes.
"""

from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp import ClientConnectionError
from autohive_integrations_sdk import ExecutionContext, ResultType

from carjam_api import carjam_api

pytestmark = [pytest.mark.unit, pytest.mark.asyncio]
PRIVATE_MARKER = "SYNTHETIC_PRIVATE_FIELD"


class SDKPrivacyLeak(AssertionError):
    """Only a reproduced privacy leak may satisfy the expected-failure marker."""


@pytest.fixture
def sdk_session(monkeypatch):
    session = MagicMock()
    session.close = AsyncMock()
    monkeypatch.setattr("autohive_integrations_sdk.integration.aiohttp.ClientSession", lambda: session)
    return session


@pytest.mark.xfail(
    strict=True,
    raises=SDKPrivacyLeak,
    reason="SDK 2.1.0 logs raw response bodies, URLs and parse errors before handler redaction",
)
@pytest.mark.parametrize("failure", ["http", "connection", "json"])
async def test_real_sdk_fetch_does_not_log_private_data(sdk_session, failure, capsys, caplog):
    response = MagicMock()
    response.status = 503 if failure == "http" else 200
    response.ok = failure != "http"
    response.headers = {"Content-Type": "application/json"}
    response.json = AsyncMock(return_value={"address": PRIVATE_MARKER})
    response.text = AsyncMock(return_value="invalid json")
    sdk_session.request.return_value.__aenter__ = AsyncMock(return_value=response)
    if failure == "connection":
        sdk_session.request.side_effect = ClientConnectionError(PRIVATE_MARKER)
    elif failure == "json":
        response.json.side_effect = ValueError(PRIVATE_MARKER)
    auth = {"auth_type": "Custom", "credentials": {"api_key": "dummy-test-key"}}
    async with ExecutionContext(auth=auth, request_config={"max_retries": 0, "timeout": 30}) as context:
        result = await carjam_api.execute_action("get_vehicle", {"plate": "TEST01"}, context)
    assert result.type == ResultType.ACTION_ERROR
    assert PRIVATE_MARKER not in result.result.message
    sdk_session.request.assert_called_once()
    captured = capsys.readouterr()
    if PRIVATE_MARKER in captured.out + captured.err + caplog.text:
        raise SDKPrivacyLeak("SDK logged private data before handler redaction")


@pytest.mark.xfail(
    strict=True, raises=SDKPrivacyLeak, reason="SDK 2.1.0 validation messages echo invalid input and auth values"
)
@pytest.mark.parametrize("source", ["auth", "input"])
async def test_real_sdk_validation_does_not_echo_private_values(mock_context, source):
    inputs = {"plate": "TEST01"}
    if source == "auth":
        mock_context.auth["credentials"]["api_key"] = {"secret": PRIVATE_MARKER}
    else:
        inputs["plate"] = PRIVATE_MARKER
    result = await carjam_api.execute_action("get_vehicle", inputs, mock_context)
    assert result.type == ResultType.VALIDATION_ERROR
    assert result.result["source"] == source
    mock_context.fetch.assert_not_awaited()
    if PRIVATE_MARKER in result.result["message"]:
        raise SDKPrivacyLeak("SDK validation echoed private input or credential data")
