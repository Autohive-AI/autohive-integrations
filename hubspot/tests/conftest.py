import os
import sys
import json
from pathlib import Path

import pytest

# Make hubspot.py importable as a top-level module
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))


def pytest_configure(config):
    # HiveUp's isolated runner imports this suite without the repository's marker declarations.
    config.addinivalue_line("markers", "integration: Live API tests, excluded from offline runs")
    config.addinivalue_line("markers", "destructive: Explicitly opted-in sandbox mutations")


def pytest_addoption(parser):
    parser.addoption(
        "--run-hubspot-destructive",
        action="store_true",
        default=False,
        help="Allow explicitly marked destructive HubSpot tests to mutate a dedicated test account",
    )
    parser.addoption(
        "--require-all-hubspot-actions",
        action="store_true",
        default=False,
        help="Fail a full live run for any unverified action or skipped test",
    )
    parser.addoption("--hubspot-action-report", default=None, help="Write live action coverage as JSON")


def action_coverage_summary(expected, verified, skipped, exitstatus):
    missing = sorted(set(expected) - set(verified))
    return {
        "total_actions": len(expected),
        "verified_actions": sorted(verified),
        "missing_actions": missing,
        "skipped_tests": skipped,
        "pytest_exit_code": int(exitstatus),
        "suite_passed": exitstatus == pytest.ExitCode.OK,
        "complete": not missing and skipped == 0 and exitstatus == pytest.ExitCode.OK,
    }


@pytest.fixture(autouse=True)
def audit_live_hubspot_actions(request, monkeypatch):
    if not request.config.getoption("--require-all-hubspot-actions"):
        return
    if request.node.get_closest_marker("integration") is None:
        return
    if not request.config.getoption("--run-hubspot-destructive"):
        pytest.fail("Full live coverage requires --run-hubspot-destructive and a dedicated sandbox")
    from autohive_integrations_sdk import ExecutionContext
    from autohive_integrations_sdk.integration import ResultType
    from hubspot.hubspot import hubspot

    verified = getattr(request.config, "_verified_hubspot_actions", set())
    request.config._verified_hubspot_actions = verified
    execute = hubspot.execute_action

    async def tracked(action, inputs, context):
        result = await execute(action, inputs, context)
        if isinstance(context, ExecutionContext) and (
            result.type == ResultType.ACTION
            or (
                action == "merge_leads"
                and result.type == ResultType.ACTION_ERROR
                and "does not support merging Lead records" in result.result.message
            )
        ):
            verified.add(action)
        return result

    monkeypatch.setattr(hubspot, "execute_action", tracked)


def pytest_sessionfinish(session, exitstatus):
    if not session.config.getoption("--require-all-hubspot-actions"):
        return
    expected = json.loads((Path(__file__).parents[1] / "config.json").read_text())["actions"]
    reporter = session.config.pluginmanager.getplugin("terminalreporter")
    skipped = len(reporter.stats.get("skipped", [])) if reporter else 0
    verified = getattr(session.config, "_verified_hubspot_actions", set())
    final_status = exitstatus
    if exitstatus == pytest.ExitCode.OK and (set(expected) - verified or skipped):
        final_status = pytest.ExitCode.TESTS_FAILED
    session.exitstatus = final_status
    summary = action_coverage_summary(expected, verified, skipped, final_status)
    report_path = session.config.getoption("--hubspot-action-report")
    if report_path:
        Path(report_path).write_text(json.dumps(summary, indent=2) + "\n")
    if reporter:
        reporter.write_sep("=", "HubSpot live action completeness")
        reporter.write_line(json.dumps(summary, indent=2))
