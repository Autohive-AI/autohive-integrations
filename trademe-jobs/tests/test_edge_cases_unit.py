import pytest
from autohive_integrations_sdk import ActionError, FetchResponse
from autohive_integrations_sdk.integration import ResultType

from trademe_jobs import position_body, request, trademe_jobs, validation_details

pytestmark = pytest.mark.unit


def response(data, status=200):
    return FetchResponse(status=status, headers={}, data=data)


def test_invalid_json_error_body_is_not_disclosed():
    assert validation_details("<html>private proxy response</html>") == ""


def test_deep_error_details_are_bounded():
    value = {"Message": "untrusted nested value"}
    for _ in range(6):
        value = {"Error": value}
    assert validation_details(value) == ""


@pytest.mark.parametrize("change", [{"environment": "other"}, {"consumer_key": ""}])
async def test_request_guard_does_not_send_invalid_connection(mock_context, change):
    mock_context.auth["credentials"].update(change)
    result = await request(mock_context, "Jobs/Companies")
    assert isinstance(result, ActionError)
    mock_context.fetch.assert_not_awaited()


@pytest.mark.parametrize("action", ["list_positions", "list_companies", "validate_position"])
async def test_action_propagates_denial_without_success_data(mock_context, action):
    mock_context.fetch.return_value = response({}, 403)
    inputs = {"title": "Test"} if action == "validate_position" else {}
    result = await trademe_jobs.execute_action(action, inputs, mock_context)
    assert result.type != ResultType.ACTION
    mock_context.fetch.assert_awaited_once()


async def test_incomplete_pagination_is_not_reported_as_an_empty_success(mock_context):
    mock_context.fetch.return_value = response({"List": []})
    result = await trademe_jobs.execute_action("list_positions", {}, mock_context)
    assert result.type != ResultType.ACTION


async def test_inaccessible_existing_position_never_posts_validation(mock_context):
    mock_context.fetch.return_value = response({}, 404)
    result = await trademe_jobs.execute_action("validate_position", {"position_id": 12}, mock_context)
    assert result.type != ResultType.ACTION
    mock_context.fetch.assert_awaited_once()
    assert mock_context.fetch.call_args.kwargs["method"] == "GET"


@pytest.mark.parametrize("inputs", [{}, {"title": "Test", "published_state": "External"}])
async def test_incomplete_position_fails_before_network_call(mock_context, inputs):
    result = await trademe_jobs.execute_action("validate_position", inputs, mock_context)
    assert result.type != ResultType.ACTION
    mock_context.fetch.assert_not_awaited()


async def test_rich_validation_maps_fields_and_always_dry_runs(mock_context):
    mock_context.fetch.return_value = response({"Position": None})
    listing = {"ContactDetails": {"ContactName": "Test contact", "PreferredApplicationMethod": "N"}}
    result = await trademe_jobs.execute_action(
        "validate_position",
        {
            "title": "Test",
            "district_ids": [47],
            "published_state": "External",
            "position_listings": [listing],
            "is_entry_level": False,
        },
        mock_context,
    )
    assert result.type == ResultType.ACTION
    mock_context.fetch.assert_awaited_once()
    call = mock_context.fetch.call_args
    assert call.kwargs["params"] == {"dry_run": "true"}
    assert call.kwargs["json"]["Locations"] == [{"DistrictId": 47}]
    assert call.kwargs["json"]["PositionListings"] == [listing]
    assert call.kwargs["json"]["PublishedState"] == "External"
    assert call.kwargs["json"]["IsEntryLevel"] is False


async def test_nested_contact_override_preserves_email_and_source(mock_context):
    existing = {
        "Title": "Test",
        "PublishedState": "Draft",
        "Listings": [
            {
                "PositionListingId": 123,
                "ContactDetails": {"ContactName": "Original", "EmailAddress": "test@example.com"},
            }
        ],
    }
    mock_context.fetch.side_effect = [response(existing), response({})]
    result = await trademe_jobs.execute_action(
        "validate_position",
        {
            "position_id": 12,
            "position_listings": [{"ContactDetails": {"ContactName": "Updated"}}],
        },
        mock_context,
    )
    assert result.type == ResultType.ACTION
    contact = mock_context.fetch.call_args.kwargs["json"]["PositionListings"][0]["ContactDetails"]
    assert contact == {"ContactName": "Updated", "EmailAddress": "test@example.com"}
    assert existing["Listings"][0]["ContactDetails"]["ContactName"] == "Original"


def test_unknown_historical_listing_is_rejected():
    existing = {"Title": "Test", "Listings": [{"PositionListingId": 1}, {"PositionListingId": 2}]}
    with pytest.raises(ValueError, match="Select an existing PositionListingId"):
        position_body({"position_listings": [{"PositionListingId": 3}]}, existing)


async def test_validation_error_redacts_text_nested_inside_listing_array(mock_context):
    mock_context.fetch.return_value = response({"ErrorDescription": "Invalid contact: Private Test Contact"}, 400)
    result = await trademe_jobs.execute_action(
        "validate_position",
        {
            "title": "Test",
            "position_listings": [{"ContactDetails": {"ContactName": "Private Test Contact"}}],
        },
        mock_context,
    )
    assert result.type != ResultType.ACTION
    assert "Private Test Contact" not in str(result)
    assert "[REDACTED]" in str(result)
