import os
from pathlib import Path
import stat
from urllib.parse import unquote
from unittest.mock import AsyncMock, MagicMock

import pytest
from autohive_integrations_sdk import FetchResponse, HTTPError, RateLimitError
from autohive_integrations_sdk.integration import ResultType

from authorize_sandbox import exchange, save_credentials
from test_trademe_integration import live_context as sandbox_live_context
from test_trademe_integration import test_property_seller_filter as check_property_seller_filter
from trademe.trademe import oauth_header, trademe

pytestmark = pytest.mark.unit

LISTS = [
    ("list_selling_items", "SellingItems", "All"),
    ("list_sold_items", "SoldItems", "Last45Days"),
    ("list_unsold_items", "UnsoldItems", "Last45Days"),
]


def response(data, status=200):
    return FetchResponse(status=status, headers={}, data=data)


def test_oauth_encoding():
    header = oauth_header("key /+", "secret&= /", "token/+", "token&secret")
    values = dict(part.strip().split("=", 1) for part in header.removeprefix("OAuth ").split(","))
    values = {key: unquote(value.strip('"')) for key, value in values.items()}
    assert values == {
        "oauth_consumer_key": "key /+",
        "oauth_token": "token/+",  # nosec B105 - mock credential
        "oauth_signature_method": "PLAINTEXT",
        "oauth_signature": "secret%26%3D%20%2F&token%26secret",
    }


async def test_profile(mock_context):
    mock_context.fetch.return_value = response({"SellingCount": 3, "SoldCount": 2})
    result = await trademe.execute_action("get_profile", {}, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data == {"profile": {"SellingCount": 3, "SoldCount": 2}}
    call = mock_context.fetch.call_args
    assert call.args[0] == "https://api.trademe.co.nz/v1/MyTradeMe/Summary.json"
    assert call.kwargs["method"] == "GET"
    assert call.kwargs["headers"]["Authorization"] == (
        'OAuth oauth_consumer_key="test-consumer", oauth_signature_method="PLAINTEXT", '
        'oauth_signature="test-consumer-secret%26test-token-secret", oauth_token="test-token"'
    )


@pytest.mark.parametrize("environment", [None, "sandbox", "production", "https://other.example"])
async def test_production_host(environment, mock_context):
    if environment is not None:
        mock_context.auth["credentials"]["environment"] = environment
    mock_context.fetch.return_value = response({"SellingCount": 0})
    result = await trademe.execute_action("get_profile", {}, mock_context)
    assert result.type == ResultType.ACTION
    assert mock_context.fetch.call_args.args[0] == "https://api.trademe.co.nz/v1/MyTradeMe/Summary.json"
    assert "environment" not in trademe.config.auth["fields"]["properties"]


@pytest.mark.parametrize("test_flag", [None, False, "true", 1, True])
async def test_routing_uses_only_explicit_sandbox_metadata(test_flag, mock_context):
    mock_context.auth["credentials"]["environment"] = "sandbox"
    mock_context.metadata = {} if test_flag is None else {"trademe_sandbox": test_flag}
    mock_context.fetch.return_value = response({"SellingCount": 0})
    result = await trademe.execute_action("get_profile", {}, mock_context)
    assert result.type == ResultType.ACTION
    host = "https://api.tmsandbox.co.nz" if test_flag is True else "https://api.trademe.co.nz"
    assert mock_context.fetch.call_args.args[0] == f"{host}/v1/MyTradeMe/Summary.json"


async def test_live_fixture_uses_sandbox_and_restores_production(mock_context):
    fixture = sandbox_live_context.__wrapped__(lambda name: "test-credential")
    try:
        context = await anext(fixture)
        context.fetch = AsyncMock(return_value=response({"SellingCount": 0}))
        result = await trademe.execute_action("get_profile", {}, context)
        assert result.type == ResultType.ACTION
        assert context.fetch.call_args.args[0] == "https://api.tmsandbox.co.nz/v1/MyTradeMe/Summary.json"
    finally:
        await fixture.aclose()
    mock_context.fetch.return_value = response({"SellingCount": 0})
    result = await trademe.execute_action("get_profile", {}, mock_context)
    assert result.type == ResultType.ACTION
    assert mock_context.fetch.call_args.args[0] == "https://api.trademe.co.nz/v1/MyTradeMe/Summary.json"


@pytest.mark.parametrize("action,resource,default_filter", LISTS)
async def test_list_defaults(action, resource, default_filter, mock_context):
    body = {"List": [{"ListingId": 123}], "TotalCount": 65, "Page": 1, "PageSize": 50}
    mock_context.fetch.return_value = response(body)
    result = await trademe.execute_action(action, {}, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data == {"items": body["List"], "total_count": 65, "page": 1, "page_size": 50}
    call = mock_context.fetch.call_args
    assert call.args[0] == f"https://api.trademe.co.nz/v1/MyTradeMe/{resource}/{default_filter}.json"
    assert call.kwargs["params"] == {"page": 1, "rows": 50}


@pytest.mark.parametrize("action,resource,default_filter", LISTS)
@pytest.mark.parametrize("number_type", [int, float])
async def test_list_next_page(action, resource, default_filter, number_type, mock_context):
    chosen_filter = "ClosingToday" if resource == "SellingItems" else "LastHour"
    mock_context.fetch.return_value = response({"List": None, "TotalCount": 2, "Page": 2, "PageSize": 0})
    result = await trademe.execute_action(
        action, {"filter": chosen_filter, "page": number_type(2), "rows": number_type(2)}, mock_context
    )
    assert result.type == ResultType.ACTION
    assert result.result.data == {"items": [], "total_count": 2, "page": 2, "page_size": 0}
    assert mock_context.fetch.call_args.args[0].endswith(f"/{chosen_filter}.json")
    assert mock_context.fetch.call_args.kwargs["params"] == {"page": 2, "rows": 2}
    assert all(type(value) is int for value in mock_context.fetch.call_args.kwargs["params"].values())
    mock_context.fetch.assert_awaited_once()


@pytest.mark.parametrize("listing_id", [123, 123.0])
async def test_owned_listing(listing_id, mock_context):
    mock_context.fetch.return_value = response({"Title": "Sandbox listing", "Description": ["Example"]})
    result = await trademe.execute_action("get_selling_listing", {"listing_id": listing_id}, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data["listing"]["Title"] == "Sandbox listing"
    assert mock_context.fetch.call_args.args[0] == "https://api.trademe.co.nz/v1/Selling/Listings/123.json"


@pytest.mark.parametrize("status", [400, 401, 403, 404, 429, 500])
async def test_safe_errors(status, mock_context):
    headers = {"X-Private-Header": "private-header-data"}
    mock_context.fetch.side_effect = (
        RateLimitError(3600, 429, "private-provider-data", headers=headers)
        if status == 429
        else HTTPError(status, "private-provider-data", headers=headers)
    )
    result = await trademe.execute_action("get_profile", {}, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    assert "Trade Me" in result.result.message
    assert "private-provider-data" not in result.result.message
    assert "private-header-data" not in result.result.message
    if status == 429:
        assert "rate limit" in result.result.message


@pytest.mark.parametrize(
    "action,inputs", [(name, {}) for name, _, _ in LISTS] + [("get_selling_listing", {"listing_id": 1})]
)
async def test_action_errors(action, inputs, mock_context):
    mock_context.fetch.side_effect = HTTPError(401, "Unauthorized")
    result = await trademe.execute_action(action, inputs, mock_context)
    assert result.type == ResultType.ACTION_ERROR


@pytest.mark.parametrize("data", [None, [], "not json"])
async def test_invalid_provider_response(data, mock_context):
    mock_context.fetch.return_value = response(data)
    result = await trademe.execute_action("get_profile", {}, mock_context)
    assert result.type == ResultType.ACTION_ERROR


@pytest.mark.parametrize(
    "action,inputs",
    [
        ("get_selling_listing", {}),
        ("get_selling_listing", {"listing_id": "../Summary"}),
        ("list_selling_items", {"page": 0}),
        ("list_sold_items", {"rows": 101}),
        ("list_unsold_items", {"filter": "All"}),
    ],
)
async def test_invalid_inputs(action, inputs, mock_context):
    result = await trademe.execute_action(action, inputs, mock_context)
    assert result.type == ResultType.VALIDATION_ERROR
    mock_context.fetch.assert_not_awaited()


@pytest.mark.parametrize("field", ["consumer_key", "consumer_secret", "access_token", "access_token_secret"])
async def test_missing_credentials(field, mock_context):
    del mock_context.auth["credentials"][field]
    result = await trademe.execute_action("get_profile", {}, mock_context)
    assert result.type == ResultType.VALIDATION_ERROR
    assert result.result["source"] == "auth"
    mock_context.fetch.assert_not_awaited()


def test_save_credentials(tmp_path):
    path = tmp_path / ".env"
    path.write_text("OTHER_KEY=preserve\nTRADEME_ACCESS_TOKEN=old\n")
    save_credentials(path, {"TRADEME_ACCESS_TOKEN": "new"})  # nosec B105 - mock credential
    assert path.read_text() == 'OTHER_KEY=preserve\nTRADEME_ACCESS_TOKEN="new"\n'


@pytest.mark.skipif(os.name != "posix", reason="Unix file modes require a POSIX filesystem")
@pytest.mark.parametrize("existing", [False, True])
def test_save_credentials_permissions(tmp_path, monkeypatch, existing):
    path = tmp_path / ".env"
    if existing:
        path.write_text("OTHER_KEY=preserve\n")
        path.chmod(0o644)
    replace = Path.replace

    def check_replace(source, destination):
        assert source.parent == path.parent
        assert stat.S_IMODE(source.stat().st_mode) == 0o600
        if existing:
            assert stat.S_IMODE(path.stat().st_mode) == 0o600
            assert path.read_text() == "OTHER_KEY=preserve\n"
        else:
            assert not path.exists()
        return replace(source, destination)

    monkeypatch.setattr(Path, "replace", check_replace)
    previous_umask = os.umask(0o022)
    try:
        save_credentials(path, {"TRADEME_ACCESS_TOKEN": "new"})  # nosec B105 - mock credential
    finally:
        os.umask(previous_umask)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert list(tmp_path.iterdir()) == [path]


def test_save_credentials_replace_failure(tmp_path, monkeypatch):
    path = tmp_path / ".env"
    path.write_text("OTHER_KEY=preserve\n")

    def fail_replace(source, destination):
        raise OSError("Replacement failed")

    monkeypatch.setattr(Path, "replace", fail_replace)
    with pytest.raises(OSError, match="Replacement failed"):
        save_credentials(path, {"TRADEME_ACCESS_TOKEN": "new"})  # nosec B105 - mock credential
    assert path.read_text() == "OTHER_KEY=preserve\n"
    assert list(tmp_path.iterdir()) == [path]


async def test_token_exchange():
    session = MagicMock()
    result = MagicMock(status=200)
    result.text = AsyncMock(return_value="oauth_token=token%2B&oauth_token_secret=secret%26")
    session.post.return_value.__aenter__ = AsyncMock(return_value=result)
    assert await exchange(session, "RequestToken", "OAuth example", {"scope": "MyTradeMeRead"}) == ("token+", "secret&")
    call = session.post.call_args
    assert call.args[0] == "https://api.tmsandbox.co.nz/Oauth/RequestToken"
    assert call.kwargs["allow_redirects"] is False
    assert call.kwargs["params"] == {"scope": "MyTradeMeRead"}


async def test_token_error_does_not_expose_response():
    session = MagicMock()
    session.post.return_value.__aenter__ = AsyncMock(return_value=MagicMock(status=401))
    with pytest.raises(RuntimeError, match="HTTP 401"):
        await exchange(session, "AccessToken", "private-header")


PROPERTY_SEARCHES = [
    ("search_residential_properties", "Residential"),
    ("search_rental_properties", "Rental"),
    ("search_commercial_properties", "CommercialSale"),
]
PROPERTY_ACTIONS = [(name, {}) for name, _ in PROPERTY_SEARCHES] + [
    ("get_property_listing", {"listing_id": 123}),
    ("get_property_locations", {}),
]


@pytest.mark.parametrize("action,resource", PROPERTY_SEARCHES)
async def test_property_search_defaults(action, resource, mock_context):
    mock_context.fetch.return_value = response({"List": None, "TotalCount": 0, "Page": 1, "PageSize": 0})
    result = await trademe.execute_action(action, {}, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data == {
        "items": [],
        "total_count": 0,
        "page": 1,
        "page_size": 0,
        "total_count_truncated": False,
    }
    call = mock_context.fetch.call_args
    assert call.args[0] == f"https://api.trademe.co.nz/v1/Search/Property/{resource}.json"
    assert call.kwargs["params"] == {"page": 1, "rows": 50}
    assert call.kwargs["method"] == "GET"
    assert "Authorization" in call.kwargs["headers"]
    mock_context.fetch.assert_awaited_once()


@pytest.mark.parametrize("action,resource", PROPERTY_SEARCHES)
@pytest.mark.parametrize("number_type", [int, float])
async def test_property_search_filters_and_paging(action, resource, number_type, mock_context):
    inputs = {
        "member_listing": 456,
        "region": 1,
        "district": 2,
        "suburb": "3,4",
        "search_string": "sunny home",
        "price_min": 1000,
        "price_max": 2000,
        "bedrooms_min": 0,
        "bedrooms_max": 3,
        "bathrooms_min": 1,
        "bathrooms_max": 2,
        "property_type": "House",
        "sort_order": "PriceAsc",
        "page": 2,
        "rows": 1,
    }
    if resource == "CommercialSale":
        for key in ["bedrooms_min", "bedrooms_max", "bathrooms_min", "bathrooms_max", "property_type"]:
            del inputs[key]
        inputs["usage"] = "Office"
    if resource == "Rental":
        inputs.update(pets_ok=True, available_now=False)
    item = {"ListingId": 123, "Title": "Sunny home", "Bedrooms": 3}
    mock_context.fetch.return_value = response(
        {"List": [item], "TotalCount": 500, "TotalCountTruncated": True, "Page": 2, "PageSize": 1}
    )
    request_inputs = {key: number_type(value) if type(value) is int else value for key, value in inputs.items()}
    result = await trademe.execute_action(action, request_inputs, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data == {
        "items": [item],
        "total_count": 500,
        "total_count_truncated": True,
        "page": 2,
        "page_size": 1,
    }
    expected = {**inputs}
    if resource == "Rental":
        expected.update(pets_ok="true", available_now="false")
    assert mock_context.fetch.call_args.kwargs["params"] == expected
    for key, value in inputs.items():
        if type(value) is int:
            assert type(mock_context.fetch.call_args.kwargs["params"][key]) is int
    mock_context.fetch.assert_awaited_once()


@pytest.mark.parametrize("area", [2, "Property"])
@pytest.mark.parametrize("listing_id", [123, 123.0])
async def test_property_listing(area, listing_id, mock_context):
    listing = {"ListingId": 123, "AreaOfBusiness": area, "Title": "Home", "OpenHomes": []}
    mock_context.fetch.return_value = response(listing)
    result = await trademe.execute_action("get_property_listing", {"listing_id": listing_id}, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data == {"listing": listing}
    call = mock_context.fetch.call_args
    assert call.args[0] == "https://api.trademe.co.nz/v1/Listings/123.json"
    assert call.kwargs["params"] == {"increment_view_count": "false"}
    mock_context.fetch.assert_awaited_once()


@pytest.mark.parametrize("area", [None, 0, 1, 3, 4, "Marketplace"])
async def test_property_listing_rejects_other_categories(area, mock_context):
    mock_context.fetch.return_value = response({"ListingId": 123, "AreaOfBusiness": area})
    result = await trademe.execute_action("get_property_listing", {"listing_id": 123}, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    assert "property listing" in result.result.message


@pytest.mark.parametrize(
    "inputs,expected_ids,expected_districts",
    [
        ({}, [1, 2], [10, 11, 20]),
        ({"region": 1}, [1], [10, 11]),
        ({"district": 11}, [1], [11]),
        ({"region": 1, "district": 20}, [], []),
        ({"region": 99}, [], []),
    ],
)
async def test_property_locations(inputs, expected_ids, expected_districts, mock_context):
    suburbs = [{"SuburbId": 100, "Name": "Test suburb", "AdjacentSuburbs": [101]}]
    data = [
        {
            "LocalityId": 1,
            "Name": "First",
            "Districts": [{"DistrictId": 10, "Suburbs": []}, {"DistrictId": 11, "Suburbs": suburbs}],
        },
        {"LocalityId": 2, "Name": "Second", "Districts": [{"DistrictId": 20, "Suburbs": []}]},
    ]
    mock_context.fetch.return_value = response(data)
    result = await trademe.execute_action("get_property_locations", inputs, mock_context)
    assert result.type == ResultType.ACTION
    locations = result.result.data["locations"]
    assert [item["LocalityId"] for item in locations] == expected_ids
    assert [d["DistrictId"] for r in locations for d in r["Districts"]] == expected_districts
    if 11 in expected_districts:
        assert locations[0]["Districts"][-1]["Suburbs"] == suburbs
    assert len(data[0]["Districts"]) == 2
    call = mock_context.fetch.call_args
    assert call.args[0] == "https://api.trademe.co.nz/v1/Localities.json"
    assert call.kwargs["params"] == {}


async def test_empty_property_locations(mock_context):
    mock_context.fetch.return_value = response([])
    result = await trademe.execute_action("get_property_locations", {}, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data == {"locations": []}


@pytest.mark.parametrize("action,inputs", PROPERTY_ACTIONS)
@pytest.mark.parametrize("status", [401, 403, 404, 429])
async def test_property_errors(action, inputs, status, mock_context):
    mock_context.fetch.side_effect = HTTPError(status, "private-provider-data")
    result = await trademe.execute_action(action, inputs, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    assert "private-provider-data" not in result.result.message


@pytest.mark.parametrize("action,inputs", PROPERTY_ACTIONS)
async def test_property_wrong_response_shape(action, inputs, mock_context):
    mock_context.fetch.return_value = response({} if action == "get_property_locations" else [])
    result = await trademe.execute_action(action, inputs, mock_context)
    assert result.type == ResultType.ACTION_ERROR


@pytest.mark.parametrize("action,resource", PROPERTY_SEARCHES)
@pytest.mark.parametrize(
    "inputs",
    [
        {"member_listing": -1},
        {"member_listing": "me"},
        {"member_listing": 456.5},
        {"member_listing": True},
        {"page": 0},
        {"rows": 101},
        {"suburb": "1,../2"},
        {"region": 0},
        {"price_min": -1},
        {"bedrooms_min": -1},
        {"property_type": "Boat"},
        {"sort_order": "BestMatch"},
        {"unknown": True},
    ],
)
async def test_invalid_property_search_inputs(action, resource, inputs, mock_context):
    result = await trademe.execute_action(action, inputs, mock_context)
    assert result.type == ResultType.VALIDATION_ERROR
    mock_context.fetch.assert_not_awaited()


@pytest.mark.parametrize(
    "action,resource,field",
    [
        (a, r, f)
        for a, r in PROPERTY_SEARCHES
        for f in (["price"] if r == "CommercialSale" else ["price", "bedrooms", "bathrooms"])
    ],
)
async def test_property_inverted_ranges(action, resource, field, mock_context):
    result = await trademe.execute_action(action, {f"{field}_min": 3, f"{field}_max": 2}, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    mock_context.fetch.assert_not_awaited()


@pytest.mark.parametrize(
    "action,inputs",
    [
        ("get_property_listing", {}),
        ("get_property_listing", {"listing_id": "../Summary"}),
        ("get_property_listing", {"listing_id": 0}),
        ("get_property_listing", {"listing_id": 123.5}),
        ("get_property_listing", {"listing_id": True}),
        ("get_property_locations", {"district": 0}),
    ],
)
async def test_invalid_property_detail_inputs(action, inputs, mock_context):
    result = await trademe.execute_action(action, inputs, mock_context)
    assert result.type == ResultType.VALIDATION_ERROR
    mock_context.fetch.assert_not_awaited()


@pytest.mark.parametrize("owners", [[456, 456], [999], [None, 999], [456, None], [0], []])
async def test_live_seller_filter_checks_ownership(owners, mock_context):
    items = [{"ListingId": 100 + index} for index in range(len(owners))]
    mock_context.fetch.side_effect = [
        response({"List": items, "TotalCount": len(items), "Page": 1, "PageSize": len(items)}),
        *[
            response({"ListingId": item["ListingId"], "AreaOfBusiness": 2, "Member": {"MemberId": owner}})
            for item, owner in zip(items, owners)
        ],
    ]
    variables = {"TRADEME_TEST_PROPERTY_MEMBER_ID": "456", "TRADEME_TEST_PROPERTY_LISTING_ID": "100"}
    if any(not owner or owner != 456 for owner in owners) or not owners:
        with pytest.raises(AssertionError):
            await check_property_seller_filter(mock_context, variables.get)
    else:
        await check_property_seller_filter(mock_context, variables.get)
    call = mock_context.fetch.call_args_list[0]
    assert call.args[0].endswith("/Search/Property/CommercialSale.json")
    assert call.kwargs["params"] == {"member_listing": 456, "page": 1, "rows": 100}


async def test_live_seller_filter_requires_known_listing(mock_context):
    mock_context.fetch.side_effect = [
        response({"List": [{"ListingId": 101}], "TotalCount": 1, "Page": 1, "PageSize": 1}),
        response({"ListingId": 101, "AreaOfBusiness": 2, "Member": {"MemberId": 456}}),
    ]
    variables = {"TRADEME_TEST_PROPERTY_MEMBER_ID": "456", "TRADEME_TEST_PROPERTY_LISTING_ID": "100"}
    with pytest.raises(AssertionError, match="known property listing fixture"):
        await check_property_seller_filter(mock_context, variables.get)


async def test_live_seller_filter_finds_fixture_on_later_page(mock_context):
    mock_context.fetch.side_effect = [
        response({"List": [{"ListingId": 101}], "TotalCount": 101, "Page": 1, "PageSize": 100}),
        response({"ListingId": 101, "AreaOfBusiness": 2, "Member": {"MemberId": 456}}),
        response({"List": [{"ListingId": 100}], "TotalCount": 101, "Page": 2, "PageSize": 1}),
        response({"ListingId": 100, "AreaOfBusiness": 2, "Member": {"MemberId": 456}}),
    ]
    variables = {"TRADEME_TEST_PROPERTY_MEMBER_ID": "456", "TRADEME_TEST_PROPERTY_LISTING_ID": "100"}
    await check_property_seller_filter(mock_context, variables.get)
    assert mock_context.fetch.call_args_list[2].kwargs["params"]["page"] == 2
