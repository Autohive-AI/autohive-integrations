"""Read-only live checks, pinned to sandbox regardless of connection defaults."""

import pytest
from autohive_integrations_sdk import ExecutionContext
from autohive_integrations_sdk.integration import ResultType
from trademe_jobs import trademe_jobs

pytestmark = pytest.mark.integration


@pytest.fixture
async def live_context(env_credentials):
    fields = ("consumer_key", "consumer_secret", "access_token", "access_token_secret")
    credentials = {field: env_credentials(f"TRADEME_JOBS_{field.upper()}") for field in fields}
    if not all(credentials.values()):
        pytest.skip("Run trademe-jobs/tests/authorize_sandbox.py to save sandbox credentials first.")
    async with ExecutionContext(
        auth={"auth_type": "Custom", "credentials": credentials},
        metadata={"trademe_jobs_sandbox": True},
    ) as context:
        yield context


async def test_list_positions(live_context):
    result = await trademe_jobs.execute_action("list_positions", {"page": 1, "rows": 2}, live_context)
    assert result.type == ResultType.ACTION, "Sandbox Jobs list failed; check credentials, permissions and Jobs access."
    assert isinstance(result.result.data["positions"], list)
    assert result.result.data["page"] == 1
    assert result.result.data["total_count"] >= 0


async def test_get_position_when_available(live_context):
    listed = await trademe_jobs.execute_action("list_positions", {"page": 1, "rows": 1}, live_context)
    assert listed.type == ResultType.ACTION, "Sandbox Jobs list failed."
    positions = listed.result.data["positions"]
    if not positions:
        pytest.skip("No sandbox positions exist yet; list access was verified.")
    position_id = positions[0]["PositionId"]
    result = await trademe_jobs.execute_action("get_position", {"position_id": position_id}, live_context)
    assert result.type == ResultType.ACTION, "Sandbox position retrieval failed."
    assert result.result.data["position"]["PositionId"] == position_id


@pytest.mark.parametrize(
    "action,key",
    [
        ("list_companies", "companies"),
        ("get_job_listing_options", "options"),
        ("get_job_categories", "categories"),
        ("get_job_locations", "locations"),
        ("list_position_packages", "packages"),
    ],
)
async def test_employer_lookups(live_context, action, key):
    result = await trademe_jobs.execute_action(action, {}, live_context)
    assert result.type == ResultType.ACTION, "Sandbox employer lookup failed."
    assert key in result.result.data
    assert result.result.data["connection"]["environment"] == "sandbox"


async def test_rich_validation_only(live_context):
    result = await trademe_jobs.execute_action(
        "validate_position",
        {
            "title": "Integration sandbox validation test",
            "position_listings": [
                {"ReferenceId": "AH-SANDBOX-TEST", "PayAndBenefits": "Synthetic test; not a real vacancy"}
            ],
        },
        live_context,
    )
    assert result.type == ResultType.ACTION, "Sandbox position validation failed."
    assert result.result.data["dry_run"] is True
    assert result.result.data["response"].get("Position") is None
    assert result.result.data["connection"]["environment"] == "sandbox"
