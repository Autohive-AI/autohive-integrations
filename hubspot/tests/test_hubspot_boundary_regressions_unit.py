"""Provider failures, complete payloads and pagination boundaries missed by happy-path tests."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from autohive_integrations_sdk import FetchResponse, HTTPError
from autohive_integrations_sdk.integration import ResultType
from hubspot.hubspot import (
    hubspot,
    get_retry_after_seconds,
    _check_object_ids,
    _task_search_filters,
    _search_filter_groups,
)

pytestmark = pytest.mark.unit


def response(data, status=200):
    return FetchResponse(status=status, headers={}, data=data)


@pytest.fixture
def ctx():
    context = MagicMock(spec=["fetch", "config", "metadata"])
    context.fetch = AsyncMock()
    context.config = {"max_retries": 0}
    context.metadata = {}
    return context


@pytest.mark.parametrize("retry_after", [None, "invalid", object()])
def test_retry_delay_falls_back_for_absent_or_invalid_provider_values(retry_after):
    error = MagicMock(retry_after=retry_after)
    assert get_retry_after_seconds(error, 3) == 3


async def test_contact_lookup_propagates_non_not_found_failure(ctx):
    ctx.fetch.side_effect = HTTPError(403, "MISSING_SCOPES")
    with pytest.raises(HTTPError, match="MISSING_SCOPES"):
        await hubspot.execute_action("get_contact", {"contact_id": "12"}, ctx)


async def test_associated_record_lookup_does_not_treat_network_failure_as_missing(ctx):
    ctx.fetch.side_effect = TimeoutError("connection lost")
    result = await _check_object_ids("contacts", ["12"], ctx, {"remaining": 10})
    assert result["12"] and result["12"] != "missing"


TASK_FIELDS = {
    "hs_timestamp": "1700000000000",
    "hs_task_body": "Call donor",
    "hs_task_subject": "Follow up",
    "hs_task_status": "COMPLETED",
    "hs_task_priority": "HIGH",
    "hs_task_type": "CALL",
    "hubspot_owner_id": "42",
    "hs_task_reminders": 1700000000000,
}


@pytest.mark.parametrize("action", ["create_task", "update_task"])
async def test_task_writes_preserve_all_supplied_fields(ctx, action):
    ctx.fetch.return_value = response({"id": "12", "properties": {}})
    inputs = dict(TASK_FIELDS)
    if action == "update_task":
        inputs["hs_object_id"] = "12"
    result = await hubspot.execute_action(action, inputs, ctx)
    assert result.type == ResultType.ACTION
    assert ctx.fetch.call_args.kwargs["json"]["properties"] == {k: str(v) for k, v in TASK_FIELDS.items()}


def test_task_company_filter_uses_association_pseudo_property():
    assert _task_search_filters({"company_id": "42"}) == [
        {"propertyName": "associations.company", "operator": "EQ", "value": "42"}
    ]


async def test_task_owner_lookup_failure_is_reported(ctx):
    ctx.fetch.side_effect = HTTPError(403, "MISSING_SCOPES")
    result = await hubspot.execute_action("list_tasks", {"owner_email": "rep@example.com"}, ctx)
    assert result.type == ResultType.ACTION_ERROR
    assert "Failed to look up owner" in result.result.message


async def test_ticket_note_reports_failed_orphan_cleanup(ctx):
    ctx.fetch.side_effect = [response({"id": "12"}), response({"associations": {}}), HTTPError(403, "NO_DELETE")]
    result = await hubspot.execute_action("add_ticket_comment", {"ticket_id": "34", "comment": "Receipt query"}, ctx)
    assert result.type == ResultType.ACTION_ERROR
    assert "Cleanup of orphaned note 12 also failed" in result.result.message
    assert ctx.fetch.call_args.kwargs["method"] == "DELETE"


@pytest.mark.parametrize(
    "action,stats_attribute", [("get_deals", "_deduplication_stats"), ("search_deals", "_search_deduplication_stats")]
)
async def test_deal_pages_deduplicate_and_keep_sort_and_year_filters(ctx, action, stats_attribute):
    ctx.fetch.side_effect = [
        response(
            {
                "results": [{"id": "1", "properties": {}}, {"id": "2", "properties": {}}],
                "paging": {"next": {"after": "2"}},
            }
        ),
        response({"results": [{"id": "2", "properties": {}}, {"id": "3", "properties": {}}]}),
    ]
    inputs = {
        "limit": 2,
        "fetch_all": True,
        "max_total": 4,
        "year": 2026,
        "sort_property": "closedate",
        "sort_direction": "ASC",
    }
    if action == "get_deals":
        inputs["delay_between_requests"] = 0.1
    with patch("hubspot.hubspot.asyncio.sleep", new_callable=AsyncMock) as sleep:
        result = await hubspot.execute_action(action, inputs, ctx)
    assert result.type == ResultType.ACTION
    assert [r["id"] for r in result.result.data["results"]] == ["1", "2", "3"]
    assert getattr(ctx, stats_attribute)["total_duplicates_removed"] == 1
    first = ctx.fetch.call_args_list[0].kwargs["json"]
    assert first["sorts"][0]["propertyName"] == "closedate"
    filters = first["filterGroups"][0]["filters"]
    assert any(f["propertyName"] == "closedate" and f["operator"] == "GTE" for f in filters)
    if action == "get_deals":
        sleep.assert_awaited_once_with(0.1)


async def test_create_deal_keeps_explicit_associations(ctx):
    ctx.fetch.return_value = response({"id": "12", "properties": {}})
    associations = [{"to": {"id": "34"}, "types": [{"associationCategory": "HUBSPOT_DEFINED", "associationTypeId": 3}]}]
    result = await hubspot.execute_action(
        "create_deal", {"properties": {"dealname": "Gift"}, "associations": associations}, ctx
    )
    assert result.type == ResultType.ACTION
    assert ctx.fetch.call_args.kwargs["json"]["associations"] == associations


@pytest.mark.parametrize(
    "action,inputs,expected",
    [
        ("get_lists", {"list_ids": ["12"]}, {"listIds": ["12"]}),
        ("search_lists", {"processing_types": ["MANUAL"]}, {"processingTypes": ["MANUAL"]}),
    ],
)
async def test_list_search_passes_explicit_filters(ctx, action, inputs, expected):
    ctx.fetch.return_value = response({"lists": []})
    result = await hubspot.execute_action(action, inputs, ctx)
    assert result.type == ResultType.ACTION
    for key, value in expected.items():
        assert ctx.fetch.call_args.kwargs["json"][key] == value


async def test_raw_list_memberships_follow_cursor(ctx):
    ctx.fetch.side_effect = [
        response({"results": [{"recordId": "1"}], "paging": {"next": {"after": "cursor"}}}),
        response({"results": [{"recordId": "2"}]}),
    ]
    result = await hubspot.execute_action("get_list_memberships", {"list_id": "12", "batch_size": 1, "limit": 2}, ctx)
    assert result.type == ResultType.ACTION
    assert result.result.data["total_memberships"] == 2
    assert ctx.fetch.call_args.kwargs["params"]["after"] == "cursor"


@pytest.mark.parametrize(
    "action,key", [("get_company_associations", "company_id"), ("get_deal_associations", "deal_id")]
)
async def test_association_reads_report_failure(ctx, action, key):
    ctx.fetch.side_effect = HTTPError(403, "MISSING_SCOPES")
    result = await hubspot.execute_action(action, {key: "12"}, ctx)
    assert result.type == ResultType.ACTION_ERROR
    assert "MISSING_SCOPES" in result.result.message


async def test_list_members_report_unfinished_contact_lookup(ctx):
    ctx.fetch.side_effect = [
        response({"list": {"objectTypeId": "0-1"}}),
        response({"results": [{"recordId": "12", "membershipTimestamp": "2026-12-01T00:00:00Z"}]}),
        response({"status": "PENDING", "results": []}),
    ]
    result = await hubspot.execute_action("get_list_members", {"list_id": "34"}, ctx)
    assert result.type == ResultType.ACTION
    assert any("still processing" in error for error in result.result.data["errors"])


def test_crm_search_rejects_more_than_five_filter_groups():
    with pytest.raises(ValueError, match="at most 5 filter groups"):
        _search_filter_groups(
            {"filter_groups": [{"filters": [{"propertyName": "email", "operator": "HAS_PROPERTY"}]}] * 6}
        )


@pytest.mark.parametrize("failure", [TimeoutError("connection lost"), {"status": "PROCESSING"}])
async def test_crm_batch_read_does_not_claim_success_when_unconfirmed(ctx, failure):
    if isinstance(failure, Exception):
        ctx.fetch.side_effect = failure
    else:
        ctx.fetch.return_value = response(failure)
    result = await hubspot.execute_action("get_crm_objects", {"object_type": "contacts", "ids": ["12"]}, ctx)
    assert result.type == ResultType.ACTION_ERROR


async def test_pipeline_property_expands_external_pipeline_options(ctx):
    ctx.fetch.side_effect = [
        response(
            {"results": [{"name": "pipeline", "label": "Pipeline", "type": "enumeration", "externalOptions": True}]}
        ),
        response({"results": [{"id": "default", "label": "Donations", "stages": []}]}),
    ]
    result = await hubspot.execute_action(
        "get_object_properties", {"object_type": "deals", "include_details": True}, ctx
    )
    assert result.type == ResultType.ACTION
    assert result.result.data["properties"][0]["options"] == [{"label": "Donations", "value": "default"}]


@pytest.mark.parametrize(
    "action,inputs,expected",
    [
        ("get_campaigns", {"after": "next", "name": "Alpine"}, {"after": "next", "name": "Alpine"}),
        (
            "get_campaign",
            {"campaign_id": "test", "start_date": "2026-01-01", "end_date": "2026-12-31"},
            {"startDate": "2026-01-01", "endDate": "2026-12-31"},
        ),
        ("get_campaign_assets", {"campaign_id": "test", "asset_type": "FORM", "after": "next"}, {"after": "next"}),
    ],
)
async def test_campaign_reads_keep_filters(ctx, action, inputs, expected):
    ctx.fetch.return_value = response({"id": "test", "results": [], "properties": {"hs_name": "Alpine"}})
    result = await hubspot.execute_action(action, inputs, ctx)
    assert result.type == ResultType.ACTION
    for key, value in expected.items():
        assert ctx.fetch.call_args.kwargs["params"][key] == value


async def test_campaign_performance_aggregates_second_page(ctx):
    ctx.fetch.side_effect = [
        response({"results": [{"id": "1", "metrics": {"VIEWS": 2}}], "paging": {"next": {"after": "next"}}}),
        response({"results": [{"id": "2", "metrics": {"VIEWS": 3}}]}),
    ] + [response({"results": []})] * 3
    result = await hubspot.execute_action("get_campaign_performance", {"campaign_id": "test"}, ctx)
    assert result.type == ResultType.ACTION
    assert result.result.data["assets"]["landing_pages"]["totals"]["views"] == 5
    assert ctx.fetch.call_args_list[1].kwargs["params"]["after"] == "next"


@pytest.mark.parametrize(
    "owners", [None, [{"id": "1", "email": "rep@example.com"}, {"id": "2", "email": "rep@example.com"}]]
)
async def test_connected_user_reports_lookup_failure_or_ambiguity(ctx, owners):
    ctx.metadata = {"connected_user": "rep@example.com"}
    if owners is None:
        ctx.fetch.side_effect = HTTPError(403, "MISSING_SCOPES")
    else:
        ctx.fetch.return_value = response({"results": owners})
    result = await hubspot.execute_action("get_current_user", {}, ctx)
    assert result.type == ResultType.ACTION_ERROR
    assert "owner" in result.result.message


@pytest.mark.parametrize(
    "action,inputs",
    [
        ("create_call", {"title": "Donor call"}),
        ("update_meeting", {"meeting_id": "12", "title": "Donor meeting"}),
    ],
)
async def test_engagement_rejected_write_is_an_error(ctx, action, inputs):
    ctx.fetch.side_effect = HTTPError(403, "MISSING_SCOPES")
    result = await hubspot.execute_action(action, inputs, ctx)
    assert result.type == ResultType.ACTION_ERROR
    assert "HubSpot rejected" in result.result.message


async def test_lead_reads_serialize_explicit_archived_flag(ctx):
    ctx.fetch.return_value = response({"id": "12"})
    result = await hubspot.execute_action("get_lead", {"lead_id": "12", "archived": True}, ctx)
    assert result.type == ResultType.ACTION
    assert ctx.fetch.call_args.kwargs["params"]["archived"] == "true"


@pytest.mark.parametrize(
    "action,inputs",
    [
        ("get_lead", {"lead_id": "12"}),
        ("update_lead", {"lead_id": "12", "properties": {"hs_lead_name": "Updated"}}),
        ("batch_create_leads", {"leads": [{"name": "New", "contact_id": "34"}]}),
        ("batch_update_leads", {"leads": [{"lead_id": "12", "properties": {"hs_lead_name": "Updated"}}]}),
    ],
)
async def test_lead_handlers_return_provider_errors(ctx, action, inputs):
    ctx.fetch.side_effect = HTTPError(403, "MISSING_SCOPES")
    result = await hubspot.execute_action(action, inputs, ctx)
    assert result.type == ResultType.ACTION_ERROR
    assert "MISSING_SCOPES" in result.result.message


@pytest.mark.parametrize("records", [[{"id": "12", "properties": {}}], []])
async def test_recent_deals_live_assertion_reads_the_action_list_not_provider_envelope(ctx, monkeypatch, records):
    from hubspot.tests import test_hubspot_integration as live_tests

    monkeypatch.setattr(live_tests, "TEST_DEAL_ID", "12")
    ctx.fetch.return_value = response({"results": records})
    run = live_tests.TestRemainingActionCoverage().test_recent_deals_returns_seeded_records
    if records:
        await run(ctx)
    else:
        with pytest.raises(AssertionError, match="Seed donation deals"):
            await run(ctx)


@pytest.mark.parametrize("assets,provider_assets", [([{"id": "12"}], [{"id": "12"}]), ([], []), ([], [{"id": "12"}])])
async def test_marketing_email_live_assertion_preserves_provider_visibility(ctx, assets, provider_assets):
    from types import SimpleNamespace
    from hubspot.tests import test_hubspot_integration as live_tests

    values = {"HUBSPOT_TEST_CAMPAIGN_ID": "campaign", "HUBSPOT_TEST_CAMPAIGN_ASSETS": '{"MARKETING_EMAIL":"12"}'}
    ctx.api_responses = [{"results": provider_assets}]
    ctx.fetch.return_value = response({"campaign": "campaign"})
    results = [
        SimpleNamespace(type=ResultType.ACTION, result=SimpleNamespace(data={"assets": assets})),
        SimpleNamespace(
            type=ResultType.ACTION, result=SimpleNamespace(data={"emails": [{"id": "12", "state": "DRAFT"}]})
        ),
    ]
    run = live_tests.TestRemainingActionCoverage().test_each_campaign_asset_type
    with patch.object(hubspot, "execute_action", AsyncMock(side_effect=results)):
        if assets == provider_assets:
            await run(ctx, values.get, "MARKETING_EMAIL")
            ctx.fetch.assert_awaited_once_with("https://api.hubapi.com/marketing/v3/emails/12")
        else:
            with pytest.raises(AssertionError):
                await run(ctx, values.get, "MARKETING_EMAIL")
