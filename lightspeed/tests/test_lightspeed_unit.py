import pytest
from autohive_integrations_sdk import FetchResponse, HTTPError, RateLimitError
from autohive_integrations_sdk.integration import ResultType

from lightspeed_integration import lightspeed_integration as lightspeed

pytestmark = pytest.mark.unit


async def test_get_retailer(lightspeed_context):
    retailer = {"id": "retailer-123", "name": "Test Store", "currency": {"code": "NZD"}, "country": "NZ"}
    lightspeed_context.fetch.return_value = FetchResponse(status=200, headers={}, data={"data": retailer})

    result = await lightspeed.execute_action("get_retailer", {}, lightspeed_context)

    assert result.type == ResultType.ACTION
    assert result.result.data == {"retailer": retailer}
    lightspeed_context.fetch.assert_awaited_once_with(
        "https://test-store.retail.lightspeed.app/api/2026-10/retailer",
        method="GET",
        headers={"Accept": "application/json"},
    )


@pytest.mark.parametrize(
    "prefix",
    [
        None,
        "",
        "https://evil.example",
        "shop.evil.example",
        "shop/path",
        "shop@evil",
        "shop:443",
        "-shop",
        "shop-",
        "shop\n",
        "a" * 64,
        "SHOp",
        "st\u00f6re",
        123,
    ],
)
async def test_invalid_store_never_sends_token(lightspeed_context, prefix):
    lightspeed_context.metadata = {"domain_prefix": prefix}

    result = await lightspeed.execute_action("get_retailer", {}, lightspeed_context)

    assert result.type == ResultType.ACTION_ERROR
    assert "Reconnect" in result.result.message
    lightspeed_context.fetch.assert_not_awaited()


async def test_missing_store_metadata(lightspeed_context):
    lightspeed_context.metadata = None
    result = await lightspeed.execute_action("get_retailer", {}, lightspeed_context)
    assert result.type == ResultType.ACTION_ERROR
    lightspeed_context.fetch.assert_not_awaited()


@pytest.mark.parametrize("prefix", ["a", "a-b", "a" * 63])
async def test_valid_store_labels(lightspeed_context, prefix):
    lightspeed_context.metadata = {"domain_prefix": prefix}
    lightspeed_context.fetch.return_value = FetchResponse(status=200, headers={}, data={"data": {"id": "123"}})
    result = await lightspeed.execute_action("get_retailer", {}, lightspeed_context)
    assert result.type == ResultType.ACTION
    assert lightspeed_context.fetch.call_args.args[0].startswith(f"https://{prefix}.retail.lightspeed.app/")


@pytest.mark.parametrize("payload", [None, [], "not json", {}, {"data": []}, {"data": {}}, {"data": None}])
async def test_invalid_retailer_response(lightspeed_context, payload):
    lightspeed_context.fetch.return_value = FetchResponse(status=200, headers={}, data=payload)
    result = await lightspeed.execute_action("get_retailer", {}, lightspeed_context)
    assert result.type == ResultType.ACTION_ERROR
    assert result.result.message == "Lightspeed returned an invalid retailer response."


@pytest.mark.parametrize(
    "status, expected", [(401, "access token"), (403, "retailer:read"), (404, "HTTP 404"), (500, "HTTP 500")]
)
async def test_http_errors_do_not_expose_provider_body(lightspeed_context, status, expected):
    lightspeed_context.fetch.side_effect = HTTPError(status, "private-provider-detail", {"private": "value"})
    result = await lightspeed.execute_action("get_retailer", {}, lightspeed_context)
    assert result.type == ResultType.ACTION_ERROR
    assert expected in result.result.message
    assert "private" not in result.result.message


async def test_rate_limit_does_not_retry(lightspeed_context):
    lightspeed_context.fetch.side_effect = RateLimitError(30, 429, "private-provider-detail")
    result = await lightspeed.execute_action("get_retailer", {}, lightspeed_context)
    assert result.type == ResultType.ACTION_ERROR
    assert "rate limit" in result.result.message
    lightspeed_context.fetch.assert_awaited_once()
