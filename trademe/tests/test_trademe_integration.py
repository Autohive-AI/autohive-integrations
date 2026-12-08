"""Read-only live tests. Sandbox credentials are required in root .env."""

from unittest.mock import patch

import pytest
from autohive_integrations_sdk import ExecutionContext
from autohive_integrations_sdk.integration import ResultType

from trademe.trademe import trademe

pytestmark = pytest.mark.integration


@pytest.fixture
async def live_context(env_credentials):
    credentials = {
        name: env_credentials(variable)
        for name, variable in {
            "consumer_key": "TRADEME_CONSUMER_KEY",
            "consumer_secret": "TRADEME_CONSUMER_SECRET",  # nosec B105 - environment variable name
            "access_token": "TRADEME_ACCESS_TOKEN",  # nosec B105 - environment variable name
            "access_token_secret": "TRADEME_ACCESS_TOKEN_SECRET",  # nosec B105 - environment variable name
        }.items()
    }
    if not all(credentials.values()):
        pytest.skip("Trade Me sandbox credentials are missing. See trademe/README.md.")
    with patch("trademe.trademe.API_HOST", "https://api.tmsandbox.co.nz"):
        async with ExecutionContext(auth={"auth_type": "Custom", "credentials": credentials}) as context:
            yield context


async def test_profile(live_context):
    result = await trademe.execute_action("get_profile", {}, live_context)
    assert result.type == ResultType.ACTION
    assert "SellingCount" in result.result.data["profile"]


@pytest.mark.parametrize("action", ["list_selling_items", "list_sold_items", "list_unsold_items"])
async def test_seller_lists(action, live_context):
    result = await trademe.execute_action(action, {"page": 1, "rows": 2}, live_context)
    assert result.type == ResultType.ACTION
    assert isinstance(result.result.data["items"], list)
    assert result.result.data["page"] == 1
    assert result.result.data["total_count"] >= 0


async def test_owned_listing(live_context, env_credentials):
    listing_id = env_credentials("TRADEME_TEST_LISTING_ID")
    if not listing_id:
        pytest.skip("Set TRADEME_TEST_LISTING_ID to a listing owned by the sandbox member.")
    result = await trademe.execute_action("get_selling_listing", {"listing_id": int(listing_id)}, live_context)
    assert result.type == ResultType.ACTION
    assert "Title" in result.result.data["listing"]


@pytest.mark.parametrize(
    "action", ["search_residential_properties", "search_rental_properties", "search_commercial_properties"]
)
async def test_property_search(action, live_context):
    result = await trademe.execute_action(action, {"page": 1, "rows": 2}, live_context)
    assert result.type == ResultType.ACTION
    assert isinstance(result.result.data["items"], list)
    assert result.result.data["page"] == 1
    assert result.result.data["total_count"] >= 0
    assert isinstance(result.result.data["total_count_truncated"], bool)


async def test_property_seller_filter(live_context, env_credentials):
    member_id = env_credentials("TRADEME_TEST_PROPERTY_MEMBER_ID")
    listing_id = env_credentials("TRADEME_TEST_PROPERTY_LISTING_ID")
    if not member_id or not listing_id:
        pytest.skip("Set the sandbox commercial seller member ID and property listing ID.")
    page = 1
    found_fixture = False
    while True:
        result = await trademe.execute_action(
            "search_commercial_properties", {"member_listing": int(member_id), "page": page, "rows": 100}, live_context
        )
        assert result.type == ResultType.ACTION
        data = result.result.data
        items = data["items"]
        assert isinstance(items, list)
        for item in items:
            details = await trademe.execute_action(
                "get_property_listing", {"listing_id": item["ListingId"]}, live_context
            )
            assert details.type == ResultType.ACTION
            listing = details.result.data["listing"]
            assert listing["ListingId"] == item["ListingId"]
            owner_id = (listing.get("Member") or {}).get("MemberId")
            assert owner_id, "Trade Me hid a listing owner ID; seller scoping cannot be verified."
            assert owner_id == int(member_id), "Seller-filter search returned a listing owned by another member."
            found_fixture |= item["ListingId"] == int(listing_id)
        if found_fixture or not items or page * 100 >= data["total_count"]:
            break
        page += 1
    assert found_fixture, "Commercial seller search did not return the known property listing fixture."


async def test_property_listing(live_context, env_credentials):
    listing_id = env_credentials("TRADEME_TEST_PROPERTY_LISTING_ID")
    if not listing_id:
        pytest.skip("Set TRADEME_TEST_PROPERTY_LISTING_ID to an accessible sandbox property listing ID.")
    result = await trademe.execute_action("get_property_listing", {"listing_id": int(listing_id)}, live_context)
    assert result.type == ResultType.ACTION
    assert result.result.data["listing"]["ListingId"] == int(listing_id)
    assert result.result.data["listing"]["AreaOfBusiness"] in (2, "Property")


async def test_property_locations(live_context):
    result = await trademe.execute_action("get_property_locations", {}, live_context)
    assert result.type == ResultType.ACTION
    locations = result.result.data["locations"]
    assert isinstance(locations, list)
    assert locations
    assert "LocalityId" in locations[0]
    assert "Districts" in locations[0]
