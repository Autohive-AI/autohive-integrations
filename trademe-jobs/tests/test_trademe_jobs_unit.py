from urllib.parse import unquote

import pytest
from autohive_integrations_sdk import FetchResponse, HTTPError
from autohive_integrations_sdk.integration import ResultType

from trademe_jobs import oauth_header, trademe_jobs

pytestmark = pytest.mark.unit


def response(data, status=200):
    return FetchResponse(status=status, headers={}, data=data)


def test_oauth_encoding():
    header = oauth_header("key/+", "secret& /", "token/+", "token&secret")
    values = dict(part.strip().split("=", 1) for part in header.removeprefix("OAuth ").split(","))
    values = {key: unquote(value.strip('"')) for key, value in values.items()}
    assert values["oauth_signature"] == "secret%26%20%2F&token%26secret"
    assert values["oauth_token"] == "token/+"


async def test_pagination_filters_preserve_false(mock_context):
    mock_context.fetch.return_value = response({"List": None, "TotalCount": 0, "Page": 2, "PageSize": 10})
    result = await trademe_jobs.execute_action(
        "list_positions",
        {
            "archived": False,
            "current": True,
            "company_id": 5,
            "page": 2,
            "rows": 10,
        },
        mock_context,
    )
    assert result.type == ResultType.ACTION
    assert result.result.data["positions"] == []
    assert mock_context.fetch.call_args.kwargs["params"] == {
        "page": 2,
        "rows": 10,
        "archived": "false",
        "current": "true",
        "company_id": 5,
    }
    mock_context.fetch.assert_awaited_once()


async def test_explicit_test_harness_sandbox(mock_context):
    mock_context.fetch.return_value = response({"PositionId": 12})
    result = await trademe_jobs.execute_action("get_position", {"position_id": 12}, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data["position"] == {"PositionId": 12}
    assert mock_context.fetch.call_args.args[0] == "https://api.tmsandbox.co.nz/v1/Jobs/Positions/12.json"


async def test_normal_connection_defaults_to_production(mock_context):
    mock_context.metadata = {}
    mock_context.fetch.return_value = response({"PositionId": 12})
    await trademe_jobs.execute_action("get_position", {"position_id": 12}, mock_context)
    assert mock_context.fetch.call_args.args[0].startswith("https://api.trademe.co.nz/")


@pytest.mark.parametrize("test_flag", [None, False, "true", True])
async def test_routing_ignores_legacy_auth_environment(mock_context, test_flag):
    mock_context.auth["credentials"]["environment"] = "sandbox"
    mock_context.metadata = {} if test_flag is None else {"trademe_jobs_sandbox": test_flag}
    mock_context.fetch.return_value = response({"PositionId": 12})
    result = await trademe_jobs.execute_action("get_position", {"position_id": 12}, mock_context)
    assert result.type == ResultType.ACTION
    expected = "sandbox" if test_flag is True else "production"
    host = "https://api.tmsandbox.co.nz" if expected == "sandbox" else "https://api.trademe.co.nz"
    assert mock_context.fetch.call_args.args[0] == f"{host}/v1/Jobs/Positions/12.json"
    assert result.result.data["connection"] == {"environment": expected, "api_host": host}


@pytest.mark.parametrize("status", [400, 401, 403, 404, 429, 500])
@pytest.mark.parametrize("raised", [True, False])
async def test_errors_redact_provider_body(mock_context, status, raised):
    if raised:
        mock_context.fetch.side_effect = HTTPError(status=status, message="PRIVATE_PROVIDER_BODY")
    else:
        mock_context.fetch.return_value = response({"private": "PRIVATE_PROVIDER_BODY"}, status)
    result = await trademe_jobs.execute_action("get_position", {"position_id": 12}, mock_context)
    assert result.type != ResultType.ACTION
    assert "PRIVATE_PROVIDER_BODY" not in str(result)


@pytest.mark.parametrize("inputs", [{"position_id": -1}, {"position_id": "../Summary"}])
async def test_invalid_id_never_fetches(mock_context, inputs):
    result = await trademe_jobs.execute_action("get_position", inputs, mock_context)
    assert result.type != ResultType.ACTION
    mock_context.fetch.assert_not_awaited()


async def test_invalid_pay_never_fetches(mock_context):
    result = await trademe_jobs.execute_action(
        "validate_position",
        {
            "title": "Engineer",
            "pay_min": 100,
            "pay_max": 50,
        },
        mock_context,
    )
    assert result.type != ResultType.ACTION
    mock_context.fetch.assert_not_awaited()


async def test_invalid_response(mock_context):
    mock_context.fetch.return_value = response("unexpected")
    result = await trademe_jobs.execute_action("get_position", {"position_id": 12}, mock_context)
    assert result.type != ResultType.ACTION
