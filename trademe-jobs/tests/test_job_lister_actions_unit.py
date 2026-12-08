from copy import deepcopy

import pytest
from autohive_integrations_sdk import FetchResponse
from autohive_integrations_sdk.integration import ResultType

from trademe_jobs import api_error, position_body, trademe_jobs

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "data",
    [
        {"ErrorDescription": "Cannot currently save draft positions"},
        '{"ErrorDescription": "Cannot currently save draft positions"}',
    ],
)
def test_known_draft_save_limitation(data):
    error = api_error(400, data)
    assert "Cannot currently save draft positions" in error.message


def test_unrecognised_provider_details_stay_private():
    error = api_error(400, {"private": "PRIVATE_PROVIDER_BODY"})
    assert "PRIVATE_PROVIDER_BODY" not in error.message


def response(data):
    return FetchResponse(status=200, headers={}, data=data)


def position(state="Draft"):
    return {
        "PositionId": 12,
        "PublishedState": state,
        "Title": "Engineer",
        "PayMin": 50,
        "PayMax": 90,
        "PositionCompanyName": "Employer",
        "TotalCandidates": 4,
        "Listings": [
            {
                "PositionListingId": 123,
                "ListingId": 999,
                "IsLive": state == "External",
                "Descriptions": [{"Type": "provider-confirmed", "Text": "Existing description"}],
                "ReferenceId": "REF",
                "ContactDetails": {"ContactName": "Hiring", "EmailAddress": "hiring@example.com"},
                "Promotions": {
                    "BundleType": 1,
                    "PromotionData": {
                        "Branding": [{"BrandingId": 7, "BrandingType": "Logo", "BrandingUri": "read-only"}],
                        "CandidateAccessQuota": 9,
                    },
                },
            }
        ],
    }


async def test_validate_is_always_dry_run(mock_context):
    mock_context.fetch.return_value = response({})
    result = await trademe_jobs.execute_action("validate_position", {"title": "Engineer"}, mock_context)
    assert result.type == ResultType.ACTION
    mock_context.fetch.assert_awaited_once()
    assert mock_context.fetch.call_args.kwargs["params"] == {"dry_run": "true"}


async def test_validate_preserves_existing_state(mock_context):
    mock_context.fetch.side_effect = [response(position("External")), response({})]
    result = await trademe_jobs.execute_action("validate_position", {"position_id": 12}, mock_context)
    assert result.type == ResultType.ACTION
    assert mock_context.fetch.call_args.kwargs["json"]["PublishedState"] == "External"
    assert mock_context.fetch.call_args.kwargs["params"]["dry_run"] == "true"


@pytest.mark.parametrize(
    "listing_changes,expected_key",
    [
        (None, "existing-video"),
        ([{"ReferenceId": "UPDATED"}], "existing-video"),
        ([{"VideoKey": "replacement-video"}], "replacement-video"),
    ],
)
async def test_validate_preserves_nested_video_unless_overridden(mock_context, listing_changes, expected_key):
    existing = position("External")
    existing["Listings"][0]["Video"] = {"VideoKey": "existing-video", "Thumbnails": [{"Url": "read-only"}]}
    original = deepcopy(existing)
    mock_context.fetch.side_effect = [response(existing), response({})]
    inputs = {"position_id": 12}
    if listing_changes is not None:
        inputs["position_listings"] = listing_changes
    result = await trademe_jobs.execute_action("validate_position", inputs, mock_context)
    assert result.type == ResultType.ACTION
    assert mock_context.fetch.await_count == 2
    first, second = mock_context.fetch.call_args_list
    assert first.kwargs["method"] == "GET"
    assert second.kwargs["method"] == "POST" and second.kwargs["params"] == {"dry_run": "true"}
    listing = second.kwargs["json"]["PositionListings"][0]
    assert listing["VideoKey"] == expected_key
    assert "Video" not in listing
    assert existing == original


@pytest.mark.parametrize(
    "action,path,key,data",
    [
        ("list_companies", "Jobs/Companies", "companies", []),
        ("get_job_categories", "categories/jobs", "categories", {"Number": "5000"}),
        ("get_job_locations", "localities", "locations", []),
        ("list_position_packages", "Jobs/Catalogue/PositionPackages", "packages", {"PackageData": []}),
    ],
)
async def test_lookup_shapes_and_paths(mock_context, action, path, key, data):
    mock_context.fetch.return_value = response(data)
    result = await trademe_jobs.execute_action(action, {}, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data[key] == data
    assert mock_context.fetch.call_args.args[0].endswith(f"/v1/{path}.json")


async def test_options_aggregate_four_catalogues(mock_context):
    mock_context.fetch.side_effect = [response([{"Value": str(i)}]) for i in range(4)]
    result = await trademe_jobs.execute_action("get_job_listing_options", {}, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data["options"] == {
        "employment_types": [{"Value": "0"}],
        "employment_duration_types": [{"Value": "1"}],
        "pay_types": [{"Value": "2"}],
        "application_modes": [{"Value": "3"}],
    }
    assert [c.args[0].rsplit("/", 1)[-1] for c in mock_context.fetch.call_args_list] == [
        "EmploymentTypes.json",
        "EmploymentDurationTypes.json",
        "PayTypes.json",
        "PreferredApplicationModes.json",
    ]


async def test_options_error_is_not_partial_success(mock_context):
    mock_context.fetch.side_effect = [response([]), FetchResponse(status=403, headers={}, data={})]
    result = await trademe_jobs.execute_action("get_job_listing_options", {}, mock_context)
    assert result.type != ResultType.ACTION
    assert mock_context.fetch.await_count == 2


async def test_package_filters(mock_context):
    mock_context.fetch.return_value = response({})
    await trademe_jobs.execute_action(
        "list_position_packages", {"category_id": 5000, "position_id": 12, "return_metadata": False}, mock_context
    )
    assert mock_context.fetch.call_args.kwargs["params"] == {
        "category_id": 5000,
        "position_id": 12,
        "return_metadata": "false",
    }


def test_merged_pay_validation():
    with pytest.raises(ValueError, match="Minimum pay"):
        position_body({"pay_min": 100}, position())


def test_historical_ads_require_explicit_selection():
    existing = position()
    existing["Listings"].append({"PositionListingId": 124, "Descriptions": []})
    with pytest.raises(ValueError, match="Multiple historical"):
        position_body({}, existing)
    body = position_body({"position_listings": [{"PositionListingId": 123, "ReferenceId": "NEW"}]}, existing)
    assert body["PositionListings"][0]["Descriptions"]
    assert body["PositionListings"][0]["ReferenceId"] == "NEW"
