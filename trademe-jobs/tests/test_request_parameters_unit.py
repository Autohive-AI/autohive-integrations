from unittest.mock import AsyncMock, MagicMock
from urllib.parse import parse_qs, urlsplit

import pytest
from autohive_integrations_sdk import ExecutionContext
from autohive_integrations_sdk.integration import ResultType

from trademe_jobs import trademe_jobs

pytestmark = pytest.mark.unit


@pytest.fixture
async def transport_context(monkeypatch, mock_context):
    """Run SDK validation and URL serialization without network access."""
    response = MagicMock(status=200, ok=True, headers={"Content-Type": "application/json"})
    response.json = AsyncMock()
    session = MagicMock()
    session.close = AsyncMock()
    session.request.return_value.__aenter__.return_value = response
    monkeypatch.setattr("aiohttp.ClientSession", lambda: session)
    async with ExecutionContext(auth=mock_context.auth, metadata=mock_context.metadata) as context:
        yield context, session.request, response.json


@pytest.mark.parametrize("position_id", [12, 12.0])
async def test_get_position_uses_integer_path(transport_context, position_id):
    context, transport, response_json = transport_context
    response_json.return_value = {"PositionId": 12}

    result = await trademe_jobs.execute_action("get_position", {"position_id": position_id}, context)

    assert result.type == ResultType.ACTION
    transport.assert_called_once()
    assert transport.call_args.kwargs["method"] == "GET"
    assert transport.call_args.kwargs["url"] == "https://api.tmsandbox.co.nz/v1/Jobs/Positions/12.json"


@pytest.mark.parametrize("position_id", [12, 12.0])
async def test_validate_position_uses_integer_path_for_both_requests(transport_context, position_id):
    context, transport, response_json = transport_context
    response_json.side_effect = [{"PositionId": 12, "Title": "Engineer", "PublishedState": "Draft"}, {}]

    result = await trademe_jobs.execute_action("validate_position", {"position_id": position_id}, context)

    assert result.type == ResultType.ACTION
    assert result.result.data["dry_run"] is True
    assert [(call.kwargs["method"], call.kwargs["url"]) for call in transport.call_args_list] == [
        ("GET", "https://api.tmsandbox.co.nz/v1/Jobs/Positions/12.json"),
        ("POST", "https://api.tmsandbox.co.nz/v1/Jobs/Positions/12.json?dry_run=true"),
    ]


@pytest.mark.parametrize("number", [int, float], ids=["integer", "integral_float"])
async def test_list_positions_uses_integer_query_parameters(transport_context, number):
    context, transport, response_json = transport_context
    response_json.return_value = {"List": [], "TotalCount": 0, "Page": 2, "PageSize": 10}

    result = await trademe_jobs.execute_action(
        "list_positions",
        {"page": number(2), "rows": number(10), "company_id": number(5), "archived": False, "current": True},
        context,
    )

    assert result.type == ResultType.ACTION
    transport.assert_called_once()
    assert parse_qs(urlsplit(transport.call_args.kwargs["url"]).query) == {
        "page": ["2"],
        "rows": ["10"],
        "company_id": ["5"],
        "archived": ["false"],
        "current": ["true"],
    }


@pytest.mark.parametrize("number", [int, float], ids=["integer", "integral_float"])
async def test_position_packages_uses_integer_query_parameters(transport_context, number):
    context, transport, response_json = transport_context
    response_json.return_value = {"PackageData": []}

    result = await trademe_jobs.execute_action(
        "list_position_packages",
        {"category_id": number(5000), "position_id": number(12), "return_metadata": False},
        context,
    )

    assert result.type == ResultType.ACTION
    transport.assert_called_once()
    assert parse_qs(urlsplit(transport.call_args.kwargs["url"]).query) == {
        "category_id": ["5000"],
        "position_id": ["12"],
        "return_metadata": ["false"],
    }


@pytest.mark.parametrize(
    "action,field",
    [
        ("get_position", "position_id"),
        ("validate_position", "position_id"),
        ("list_positions", "page"),
        ("list_positions", "rows"),
        ("list_positions", "company_id"),
        ("list_position_packages", "category_id"),
        ("list_position_packages", "position_id"),
    ],
)
async def test_fractional_integer_parameters_fail_before_transport(transport_context, action, field):
    context, transport, _ = transport_context

    result = await trademe_jobs.execute_action(action, {field: 12.5}, context)

    assert result.type == ResultType.VALIDATION_ERROR
    transport.assert_not_called()
