"""Request contracts and failures exercised through the released SDK."""

import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from autohive_integrations_sdk import ExecutionContext, FetchResponse, HTTPError, RateLimitError, ResultType
import aiohttp

from workflow_max import BASE_URL, workflow_max as workflowmax

pytestmark = [pytest.mark.unit, pytest.mark.asyncio]
CASES = json.loads(Path(__file__).with_name("action_cases.json").read_text(encoding="utf-8"))
ACCOUNT_ID = "00000000-0000-4000-8000-000000000123"


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["action"])
async def test_action_contract(case, mock_context):
    record = {"uuid": "00000000-0000-4000-8000-000000000456", "name": "Example"}
    raw = {"data": [record], "total": 1} if case["is_list"] else record
    mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data=raw)
    result = await workflowmax.execute_action(case["action"], case["inputs"], mock_context)
    assert result.type == ResultType.ACTION, result
    assert result.result.data[case["result_key"]] == ([record] if case["is_list"] else record)
    args, kwargs = mock_context.fetch.call_args
    assert args == (f"{BASE_URL}/{case['path']}",)
    assert kwargs["method"] == case["method"]
    assert kwargs["headers"] == {"account-id": ACCOUNT_ID, "Accept": "application/json"}
    assert "Authorization" not in kwargs["headers"]  # The SDK injects platform OAuth.
    if case["method"] != "GET":
        assert kwargs["json"] == case["body"]
        assert "account_id" not in kwargs["json"]
    if case["is_list"]:
        assert kwargs["params"]["page"] == 1
        assert result.result.data["next_page"] is None


async def test_query_names_and_pagination(mock_context):
    mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data={"data": [{"uuid": "j"}], "total": 3})
    result = await workflowmax.execute_action(
        "list_jobs",
        {"account_id": ACCOUNT_ID, "client_id": ACCOUNT_ID, "updated_since": "2026-12-01", "page": 2, "page_size": 1},
        mock_context,
    )
    assert result.type == ResultType.ACTION
    assert result.result.data["next_page"] == 3
    assert mock_context.fetch.call_args.kwargs["params"] == {
        "client": ACCOUNT_ID,
        "updatedSince": "2026-12-01",
        "page": 2,
        "pageSize": 1,
    }


async def test_invoice_page_size_uses_documented_spelling(mock_context):
    mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data={"data": [], "total": 0})
    result = await workflowmax.execute_action(
        "list_invoices", {"account_id": ACCOUNT_ID, "page_size": 25}, mock_context
    )
    assert result.type == ResultType.ACTION
    assert mock_context.fetch.call_args.kwargs["params"] == {"page": 1, "pagesize": 25}


@pytest.mark.parametrize(
    "raw, expected",
    [
        ({"data": [{"uuid": "j"}], "meta": {"pagination": {"total_pages": 2}}}, 2),
        ({"data": [{"uuid": "j"}]}, 2),
        ({"data": []}, None),
        ({"data": [{"uuid": "j"}], "total": 1}, None),
    ],
)
async def test_pagination_variants(raw, expected, mock_context):
    mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data=raw)
    result = await workflowmax.execute_action("list_jobs", {"account_id": ACCOUNT_ID, "page_size": 1}, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data["next_page"] == expected


async def test_single_record_envelope(mock_context):
    mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data={"data": {"uuid": "j"}})
    result = await workflowmax.execute_action("get_job", {"account_id": ACCOUNT_ID, "job_id": "J000001"}, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data == {"job": {"uuid": "j"}}


async def test_update_preserves_false_and_zero(mock_context):
    mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data={"uuid": "j"})
    result = await workflowmax.execute_action(
        "update_job",
        {"account_id": ACCOUNT_ID, "job_id": "J000001", "budget": 0, "exclude_from_estimated_billings": False},
        mock_context,
    )
    assert result.type == ResultType.ACTION
    assert mock_context.fetch.call_args.kwargs["json"] == {"budget": 0, "excludeFromEstimatedBillings": False}


@pytest.mark.parametrize("status", [400, 401, 403, 404, 409, 422, 500])
async def test_provider_error_is_sanitized(status, mock_context):
    mock_context.fetch.side_effect = HTTPError(
        status,
        "sensitive provider body",
        response_data={"token": "do-not-return"},  # nosec B105
    )
    result = await workflowmax.execute_action("get_me", {"account_id": ACCOUNT_ID}, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    assert str(status) in result.result.message
    assert "sensitive" not in result.result.message
    assert "do-not-return" not in result.result.message
    mock_context.fetch.assert_awaited_once()


async def test_rate_limit_no_retry(mock_context):
    mock_context.fetch.side_effect = RateLimitError(17, 429, "Too many requests", headers={"Retry-After": "17"})
    result = await workflowmax.execute_action("get_me", {"account_id": ACCOUNT_ID}, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    assert "17 seconds" in result.result.message
    mock_context.fetch.assert_awaited_once()


@pytest.mark.parametrize("raw", [[], {"data": {}}, {"data": ["bad"]}, {"data": [], "total": "bad"}])
async def test_malformed_response(raw, mock_context):
    mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data=raw)
    result = await workflowmax.execute_action("list_jobs", {"account_id": ACCOUNT_ID}, mock_context)
    assert result.type == ResultType.ACTION_ERROR


@pytest.mark.parametrize("inputs", [{}, {"page": 0}, {"page_size": 1001}, {"unexpected": True}])
async def test_invalid_inputs_do_not_call_api(inputs, mock_context):
    if inputs:
        inputs = {"account_id": ACCOUNT_ID, **inputs}
    result = await workflowmax.execute_action("list_jobs", inputs, mock_context)
    assert result.type == ResultType.VALIDATION_ERROR
    mock_context.fetch.assert_not_called()


async def test_empty_update_rejected(mock_context):
    result = await workflowmax.execute_action("update_job", {"account_id": ACCOUNT_ID, "job_id": "J1"}, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    mock_context.fetch.assert_not_called()


async def test_path_identifier_cannot_inject_query(mock_context):
    mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data={"uuid": "j"})
    result = await workflowmax.execute_action(
        "get_job",
        {"account_id": ACCOUNT_ID, "job_id": "J/1?includes=all"},
        mock_context,
    )
    assert result.type == ResultType.ACTION
    assert mock_context.fetch.call_args.args[0].endswith("/jobs/J%2F1%3Fincludes%3Dall")


@pytest.mark.parametrize(
    "timing", [{}, {"start_time": "09:00"}, {"minutes": 30, "start_time": "09:00", "end_time": "10:00"}]
)
async def test_invalid_timesheet_timing(timing, mock_context):
    inputs = {
        "account_id": ACCOUNT_ID,
        "job_task_id": ACCOUNT_ID,
        "staff_id": ACCOUNT_ID,
        "date": "2026-12-04",
        **timing,
    }
    result = await workflowmax.execute_action("create_timesheet", inputs, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    mock_context.fetch.assert_not_called()


async def test_sdk_injects_bearer_token_and_does_not_replay_write():
    context = ExecutionContext(
        auth={"auth_type": "PlatformOauth2", "credentials": {"access_token": "test-only-token"}},  # nosec B105
        request_config={"max_retries": 3, "timeout": 30},
    )
    session = MagicMock()
    # The SDK's actual request method must see a transport failure only once.
    session.request.side_effect = aiohttp.ClientConnectionError("simulated connection failure")
    session.close = AsyncMock()
    context._session = session
    async with context:
        result = await workflowmax.execute_action(
            "create_client", {"account_id": ACCOUNT_ID, "name": "Example test client"}, context
        )
    assert result.type == ResultType.ACTION_ERROR
    session.request.assert_called_once()
    assert session.request.call_args.kwargs["headers"]["Authorization"] == "Bearer test-only-token"
    assert session.request.call_args.kwargs["headers"]["account-id"] == ACCOUNT_ID


@pytest.mark.parametrize("changes", [{"date": "2026-02-30"}, {"start_time": "25:00", "end_time": "26:00"}])
async def test_invalid_timesheet_dates_and_times(changes, mock_context):
    inputs = {
        "account_id": ACCOUNT_ID,
        "job_task_id": ACCOUNT_ID,
        "staff_id": ACCOUNT_ID,
        "date": "2026-12-04",
        "minutes": 30,
    }
    if "start_time" in changes:
        inputs.pop("minutes")
    inputs.update(changes)
    result = await workflowmax.execute_action("create_timesheet", inputs, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    mock_context.fetch.assert_not_called()


async def test_start_finish_timesheet(mock_context):
    mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data={"uuid": "t"})
    result = await workflowmax.execute_action(
        "create_timesheet",
        {
            "account_id": ACCOUNT_ID,
            "job_task_id": ACCOUNT_ID,
            "staff_id": ACCOUNT_ID,
            "date": "2026-12-04",
            "start_time": "09:00",
            "end_time": "10:00",
            "billable": False,
        },
        mock_context,
    )
    assert result.type == ResultType.ACTION
    assert mock_context.fetch.call_args.kwargs["json"]["billable"] is False
