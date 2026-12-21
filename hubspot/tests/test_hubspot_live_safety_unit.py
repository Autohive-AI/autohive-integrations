"""Live tests preserve SDK behavior and require explicit sandbox permission before writes."""

from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from autohive_integrations_sdk import FetchResponse
from hubspot.tests.test_hubspot_integration import live_context

pytestmark = pytest.mark.unit


def request_for(*, destructive=False, opt_in=False, strict=False):
    request = MagicMock()
    request.node.get_closest_marker.return_value = object() if destructive else None
    request.config.getoption.side_effect = lambda option: (
        strict if option == "--require-all-hubspot-actions" else opt_in
    )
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
    values = {
        "HUBSPOT_ACCESS_TOKEN": uuid4().hex,
        "HUBSPOT_SANDBOX_ACCESS_TOKEN": uuid4().hex,
        "HUBSPOT_TEST_PORTAL_ID": "248286972",
    }
    credentials = MagicMock(side_effect=values.get)
    context = MagicMock()
    sdk_fetch = AsyncMock(
        return_value=FetchResponse(status=200, headers={}, data={"accountType": account_type, "portalId": 248286972})
    )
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

    result = action_coverage_summary({"read": {}, "write": {}}, verified, skips, pytest.ExitCode.OK)
    assert result["complete"] is complete
    assert result["missing_actions"] == sorted({"read", "write"} - verified)


@pytest.mark.parametrize("destructive", [False, True])
async def test_configured_fixture_account_must_match_before_tests_can_run(destructive):
    context = MagicMock()
    sdk_fetch = AsyncMock(
        return_value=FetchResponse(status=200, headers={}, data={"accountType": "DEVELOPER_TEST", "portalId": 222})
    )
    context.fetch = sdk_fetch
    manager = MagicMock()
    manager.__aenter__ = AsyncMock(return_value=context)
    manager.__aexit__ = AsyncMock(return_value=False)
    values = {
        "HUBSPOT_ACCESS_TOKEN": uuid4().hex,
        "HUBSPOT_SANDBOX_ACCESS_TOKEN": uuid4().hex,
        "HUBSPOT_TEST_PORTAL_ID": "111",
    }
    with patch("hubspot.tests.test_hubspot_integration.ExecutionContext", return_value=manager):
        generator = live_context.__wrapped__(request_for(destructive=destructive, opt_in=True), values.get)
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


@pytest.mark.parametrize("portal", [None, "", "   "])
@pytest.mark.parametrize("destructive,strict", [(True, False), (False, True)])
async def test_destructive_and_strict_runs_require_portal_before_opening_sdk_context(portal, destructive, strict):
    with patch("hubspot.tests.test_hubspot_integration.ExecutionContext") as constructor:
        generator = live_context.__wrapped__(
            request_for(destructive=destructive, opt_in=True, strict=strict),
            {"HUBSPOT_TEST_PORTAL_ID": portal}.get,
        )
        with pytest.raises(pytest.fail.Exception, match="HUBSPOT_TEST_PORTAL_ID is required"):
            await anext(generator)
        constructor.assert_not_called()


@pytest.mark.parametrize("exitstatus", [pytest.ExitCode.OK, pytest.ExitCode.TESTS_FAILED, pytest.ExitCode.INTERRUPTED])
@pytest.mark.parametrize("missing,skipped", [(False, 0), (True, 0), (False, 1)])
def test_json_report_matches_final_strict_run_status(tmp_path, exitstatus, missing, skipped):
    import json
    from pathlib import Path
    from hubspot.tests.conftest import pytest_sessionfinish

    session = MagicMock()
    session.exitstatus = exitstatus
    report = tmp_path / "actions.json"
    session.config.getoption.side_effect = lambda option: str(report) if option == "--hubspot-action-report" else True
    config_path = Path(__file__).parents[1] / "config.json"
    expected = set(json.loads(config_path.read_text())["actions"])
    verified = expected - {sorted(expected)[0]} if missing else expected
    session.config._verified_hubspot_actions = verified
    session.config.pluginmanager.getplugin.return_value.stats = {"skipped": [object()] * skipped}
    pytest_sessionfinish(session, exitstatus)
    result = json.loads(report.read_text())
    final_status = (
        pytest.ExitCode.TESTS_FAILED if exitstatus == pytest.ExitCode.OK and (missing or skipped) else exitstatus
    )
    assert result["missing_actions"] == sorted(expected - verified)
    assert result["skipped_tests"] == skipped
    assert result["pytest_exit_code"] == int(final_status)
    assert result["suite_passed"] is (final_status == pytest.ExitCode.OK)
    assert result["complete"] is (final_status == pytest.ExitCode.OK)
    assert session.exitstatus == final_status
