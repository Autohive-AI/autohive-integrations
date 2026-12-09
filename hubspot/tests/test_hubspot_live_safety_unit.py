"""Live tests preserve SDK behavior and require explicit sandbox permission before writes."""

from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from autohive_integrations_sdk import FetchResponse
from hubspot.tests.test_hubspot_integration import live_context

pytestmark = pytest.mark.unit


def request_for(*, destructive=False, opt_in=False):
    request = MagicMock()
    request.node.get_closest_marker.return_value = object() if destructive else None
    request.config.getoption.return_value = opt_in
    return request


async def test_destructive_live_test_skips_before_reading_credentials_without_opt_in():
    credentials = MagicMock()
    generator = live_context.__wrapped__(request_for(destructive=True), credentials)
    with pytest.raises(pytest.skip.Exception, match="run-hubspot-destructive"):
        await anext(generator)
    credentials.assert_not_called()


@pytest.mark.parametrize("method", ["POST", "PATCH", "PUT", "DELETE"])
async def test_unmarked_live_test_blocks_mutation_before_sending_http_request(method):
    generator = live_context.__wrapped__(
        request_for(), lambda name: "fake-test-token" if name.endswith("ACCESS_TOKEN") else None
    )
    context = await anext(generator)
    try:
        with patch("aiohttp.ClientSession") as session:
            with pytest.raises(AssertionError, match="Read-only test blocked"):
                await context.fetch("https://api.hubapi.com/crm/objects/2026-09/contacts/1", method=method)
            session.assert_not_called()
    finally:
        await generator.aclose()


@pytest.mark.parametrize("account_type", ["DEVELOPER_TEST", "STANDARD"])
async def test_writes_require_the_separate_sandbox_token_and_developer_test_account(account_type):
    values = {"HUBSPOT_ACCESS_TOKEN": uuid4().hex, "HUBSPOT_SANDBOX_ACCESS_TOKEN": uuid4().hex}
    credentials = MagicMock(side_effect=values.get)
    context = MagicMock()
    sdk_fetch = AsyncMock(return_value=FetchResponse(status=200, headers={}, data={"accountType": account_type}))
    context.fetch = sdk_fetch
    manager = MagicMock()
    manager.__aenter__ = AsyncMock(return_value=context)
    manager.__aexit__ = AsyncMock(return_value=False)
    with patch("hubspot.tests.test_hubspot_integration.ExecutionContext", return_value=manager) as constructor:
        generator = live_context.__wrapped__(request_for(destructive=True, opt_in=True), credentials)
        if account_type == "DEVELOPER_TEST":
            prepared = await anext(generator)
            prepared.fetch.assert_not_awaited()
            await generator.aclose()
        else:
            with pytest.raises(AssertionError, match="Writes require a developer test account"):
                await anext(generator)
    assert constructor.call_args.kwargs["auth"]["credentials"]["access_token"] == values["HUBSPOT_SANDBOX_ACCESS_TOKEN"]
    credentials.assert_any_call("HUBSPOT_SANDBOX_ACCESS_TOKEN")
    sdk_fetch.assert_awaited_once_with("https://api.hubapi.com/account-info/v3/details")


@pytest.mark.parametrize(
    "verified,skips,complete",
    [
        ({"read", "write"}, 0, True),
        ({"read"}, 0, False),
        ({"read", "write"}, 1, False),
    ],
)
def test_full_live_coverage_cannot_pass_for_missing_actions_or_skips(verified, skips, complete):
    from hubspot.tests.conftest import action_coverage_summary

    result = action_coverage_summary({"read": {}, "write": {}}, verified, skips)
    assert result["complete"] is complete
    assert result["missing_actions"] == sorted({"read", "write"} - verified)


async def test_configured_fixture_account_must_match_before_tests_can_run():
    context = MagicMock()
    sdk_fetch = AsyncMock(
        return_value=FetchResponse(status=200, headers={}, data={"accountType": "DEVELOPER_TEST", "portalId": 222})
    )
    context.fetch = sdk_fetch
    manager = MagicMock()
    manager.__aenter__ = AsyncMock(return_value=context)
    manager.__aexit__ = AsyncMock(return_value=False)
    values = {"HUBSPOT_ACCESS_TOKEN": uuid4().hex, "HUBSPOT_TEST_PORTAL_ID": "111"}
    with patch("hubspot.tests.test_hubspot_integration.ExecutionContext", return_value=manager):
        generator = live_context.__wrapped__(request_for(), values.get)
        with pytest.raises(AssertionError, match="does not match the configured fixture account"):
            await anext(generator)
    sdk_fetch.assert_awaited_once_with("https://api.hubapi.com/account-info/v3/details")


async def test_guarded_read_tests_use_the_fixture_app_key_when_oauth_is_also_present():
    values = {
        "HUBSPOT_ACCESS_TOKEN": uuid4().hex,
        "HUBSPOT_SANDBOX_ACCESS_TOKEN": uuid4().hex,
        "HUBSPOT_TEST_PORTAL_ID": "248286972",
    }
    context = MagicMock()
    context.fetch = AsyncMock(
        return_value=FetchResponse(
            status=200,
            headers={},
            data={"accountType": "DEVELOPER_TEST", "portalId": 248286972},
        )
    )
    manager = MagicMock()
    manager.__aenter__ = AsyncMock(return_value=context)
    manager.__aexit__ = AsyncMock(return_value=False)
    with patch("hubspot.tests.test_hubspot_integration.ExecutionContext", return_value=manager) as constructor:
        generator = live_context.__wrapped__(request_for(), values.get)
        prepared = await anext(generator)
        try:
            assert (
                constructor.call_args.kwargs["auth"]["credentials"]["access_token"]
                == values["HUBSPOT_SANDBOX_ACCESS_TOKEN"]
            )
            with pytest.raises(AssertionError, match="Read-only test blocked"):
                await prepared.fetch("https://api.hubapi.com/crm/v3/objects/contacts", method="POST")
        finally:
            await generator.aclose()
