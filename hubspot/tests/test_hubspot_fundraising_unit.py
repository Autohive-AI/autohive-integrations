"""Record writes and property metadata needed by fundraising webhook workflows."""

from unittest.mock import AsyncMock, MagicMock, create_autospec
from uuid import uuid4

import aiohttp

import pytest
from autohive_integrations_sdk import ExecutionContext, FetchResponse, HTTPError
from autohive_integrations_sdk.integration import ResultType

from hubspot.hubspot import OBJECTS_API_URL, PROPERTIES_API_URL, hubspot

pytestmark = pytest.mark.unit


@pytest.fixture
def ctx(mock_context):
    mock_context.fetch = create_autospec(ExecutionContext, instance=True).fetch
    mock_context.config = {"max_retries": 3}
    return mock_context


def ok(data, status=200):
    return FetchResponse(status=status, headers={}, data=data)


@pytest.mark.parametrize("object_type", ["contacts", "companies", "deals", "2-123"])
async def test_create_custom_properties_through_sdk(ctx, object_type):
    properties = {"amount": "125.50", "receipt_issued": "false", "roles": "Parent;Donor", "old_value": ""}
    record = {"id": "42", "properties": properties}
    ctx.fetch.return_value = ok(record, 201)
    result = await hubspot.execute_action(
        "create_crm_object",
        {
            "object_type": object_type,
            "properties": {"amount": 125.5, "receipt_issued": False, "roles": ["Parent", "Donor"], "old_value": None},
        },
        ctx,
    )
    assert result.type == ResultType.ACTION
    assert result.result.data["record"] == record
    call = ctx.fetch.call_args
    assert call.args[0] == f"{OBJECTS_API_URL}/{object_type}"
    assert call.kwargs["method"] == "POST"
    assert call.kwargs["json"]["properties"] == {**properties, "amount": "125.5"}
    assert call.kwargs["retry_count"] == ctx.config["max_retries"]


async def test_update_retains_append_checkbox_syntax(ctx):
    ctx.fetch.return_value = ok({"id": "42", "properties": {"contact_type": "Parent;Donor"}})
    result = await hubspot.execute_action(
        "update_crm_object",
        {"object_type": "contacts", "record_id": "42", "properties": {"contact_type": ";Donor"}},
        ctx,
    )
    assert result.type == ResultType.ACTION
    assert ctx.fetch.call_args.args[0] == f"{OBJECTS_API_URL}/contacts/42"
    assert ctx.fetch.call_args.kwargs["method"] == "PATCH"
    assert ctx.fetch.call_args.kwargs["json"] == {"properties": {"contact_type": ";Donor"}}
    assert ctx.fetch.call_args.kwargs["retry_count"] == ctx.config["max_retries"]


@pytest.mark.parametrize("action,extra", [("create_crm_object", {}), ("update_crm_object", {"record_id": "42"})])
@pytest.mark.parametrize("bad_type", ["../contacts", "contacts?archived=true", "https://example.com", "tickets"])
async def test_unsupported_object_types_cannot_change_endpoint(ctx, action, extra, bad_type):
    result = await hubspot.execute_action(
        action, {"object_type": bad_type, "properties": {"name": "test"}, **extra}, ctx
    )
    assert result.type == ResultType.VALIDATION_ERROR
    ctx.fetch.assert_not_called()


async def test_create_timeout_does_not_resend(ctx):
    ctx.fetch.side_effect = TimeoutError("request timed out")
    result = await hubspot.execute_action(
        "create_crm_object", {"object_type": "2-123", "properties": {"name": "Gift"}}, ctx
    )
    assert result.type == ResultType.ACTION_ERROR
    assert "may have been created" in result.result.message
    ctx.fetch.assert_awaited_once()


async def test_update_permission_error_is_not_success(ctx):
    ctx.fetch.side_effect = HTTPError(403, "Missing custom-object write access")
    result = await hubspot.execute_action(
        "update_crm_object", {"object_type": "2-123", "record_id": "42", "properties": {"amount": 100}}, ctx
    )
    assert result.type == ResultType.ACTION_ERROR
    assert "write access" in result.result.message


UPSERT = {
    "object_type": "2-123",
    "id_property": "stripe_payment_id",
    "id_value": "pi_example",
    "properties": {"amount_received": 25},
}


async def test_native_upsert_includes_same_unique_value_on_create_and_retry(ctx):
    record = {"id": "42", "properties": {"stripe_payment_id": "pi_example", "amount_received": "25"}}
    ctx.fetch.side_effect = [ok({"hasUniqueValue": True}), ok({"status": "COMPLETE", "results": [record]})] * 2
    for _ in range(2):
        result = await hubspot.execute_action("upsert_crm_object", UPSERT, ctx)
        assert result.type == ResultType.ACTION
        assert result.result.data["record"]["id"] == "42"
    calls = ctx.fetch.call_args_list
    assert calls[0].args[0] == f"{PROPERTIES_API_URL}/2-123/stripe_payment_id"
    assert calls[1].args[0] == f"{OBJECTS_API_URL}/2-123/batch/upsert"
    assert (
        calls[1].kwargs["json"]
        == calls[3].kwargs["json"]
        == {"inputs": [{"idProperty": "stripe_payment_id", "id": "pi_example", "properties": record["properties"]}]}
    )


@pytest.mark.parametrize(
    "definition",
    [{}, {"hasUniqueValue": False}, {"hasUniqueValue": True, "modificationMetadata": {"readOnlyValue": True}}],
)
async def test_upsert_rejects_unverified_or_readonly_unique_key(ctx, definition):
    ctx.fetch.return_value = ok(definition)
    result = await hubspot.execute_action("upsert_crm_object", UPSERT, ctx)
    assert result.type == ResultType.ACTION_ERROR
    ctx.fetch.assert_awaited_once()


async def test_upsert_rejects_conflicting_identifier_before_writing(ctx):
    result = await hubspot.execute_action(
        "upsert_crm_object", {**UPSERT, "properties": {"stripe_payment_id": "pi_other"}}, ctx
    )
    assert result.type == ResultType.ACTION_ERROR
    ctx.fetch.assert_not_called()


@pytest.mark.parametrize(
    "response",
    [
        {"status": "PENDING", "results": [{"id": "42", "properties": {}}]},
        {"status": "PROCESSING", "results": [{"id": "42", "properties": {}}]},
        {"status": "CANCELED", "results": [{"id": "42", "properties": {}}]},
        {"status": "COMPLETE", "results": []},
        {"status": "COMPLETE", "results": [{"id": "42"}], "numErrors": 1},
        {"status": "COMPLETE", "results": [{"id": "42"}], "errors": [{"message": "Invalid amount"}]},
        {"status": "COMPLETE", "results": [{"id": "42"}, {"id": "43"}]},
    ],
)
async def test_upsert_never_reports_incomplete_or_failed_batch_as_success(ctx, response):
    ctx.fetch.side_effect = [ok({"hasUniqueValue": True}), ok(response)]
    result = await hubspot.execute_action("upsert_crm_object", UPSERT, ctx)
    assert result.type == ResultType.ACTION_ERROR


async def test_upsert_metadata_permission_failure_prevents_write(ctx):
    ctx.fetch.side_effect = HTTPError(403, "Missing permission")
    result = await hubspot.execute_action("upsert_crm_object", UPSERT, ctx)
    assert result.type == ResultType.ACTION_ERROR
    ctx.fetch.assert_awaited_once()


@pytest.mark.parametrize(
    "action,inputs",
    [
        ("get_object_properties", {"object_type": "2-123"}),
        ("get_contact_properties", {}),
        ("get_company_properties", {}),
        ("get_deal_properties", {}),
    ],
)
async def test_property_details_preserve_writability_and_uniqueness(ctx, action, inputs):
    metadata = {"modificationMetadata": {"readOnlyValue": True}, "calculated": True, "hasUniqueValue": False}
    ctx.fetch.return_value = ok(
        {
            "results": [
                {
                    "name": "calculated_total",
                    "label": "Total",
                    "type": "number",
                    "fieldType": "calculation_equation",
                    "groupName": "donations",
                    **metadata,
                }
            ]
        }
    )
    result = await hubspot.execute_action(action, {**inputs, "include_details": True}, ctx)
    assert result.type == ResultType.ACTION
    prop = result.result.data["properties"][0]
    assert {key: prop[key] for key in metadata} == metadata


async def test_missing_metadata_is_not_invented(ctx):
    ctx.fetch.return_value = ok({"results": [{"name": "legacy", "label": "Legacy", "type": "string"}]})
    result = await hubspot.execute_action(
        "get_object_properties", {"object_type": "2-123", "include_details": True}, ctx
    )
    assert result.type == ResultType.ACTION
    assert "modificationMetadata" not in result.result.data["properties"][0]


@pytest.mark.parametrize("action,extra", [("create_crm_object", {}), ("update_crm_object", {"record_id": "42"})])
@pytest.mark.parametrize("failure", [aiohttp.ClientConnectionError, TimeoutError])
async def test_record_writes_use_real_sdk_without_replaying_uncertain_requests(action, extra, failure):
    test_credential = uuid4().hex
    context = ExecutionContext(
        auth={"auth_type": "PlatformOauth2", "credentials": {"access_token": test_credential}},
        request_config={"max_retries": 3, "timeout": 30},
    )
    session = MagicMock()
    session.request.side_effect = failure("simulated transport failure")
    session.close = AsyncMock()
    context._session = session
    async with context:
        result = await hubspot.execute_action(
            action, {"object_type": "2-123", "properties": {"amount": 25}, **extra}, context
        )
    assert result.type == ResultType.ACTION_ERROR
    assert "simulated transport failure" in result.result.message
    if action == "create_crm_object":
        assert "may have been created" in result.result.message
    session.request.assert_called_once()
    call = session.request.call_args
    assert call.kwargs["headers"]["Authorization"] == f"Bearer {test_credential}"
