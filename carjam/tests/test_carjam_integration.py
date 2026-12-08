"""Live service status and free test-environment vehicle queries only."""

import pytest
import pytest_asyncio
from autohive_integrations_sdk import ExecutionContext, ResultType

from carjam_api import carjam_api as carjam

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


@pytest_asyncio.fixture
async def live_context(env_credentials):
    api_key = env_credentials("CARJAM_TEST_API_KEY")
    if not api_key:
        pytest.skip("CARJAM_TEST_API_KEY not set; a CarJam test Development Connection is required")
    auth = {"auth_type": "Custom", "credentials": {"api_key": api_key, "environment": "test"}}
    async with ExecutionContext(auth=auth, request_config={"max_retries": 0, "timeout": 30}) as context:
        yield context


async def test_public_service_status():
    # The SDK requires the auth envelope, but this action never sends the placeholder key.
    auth = {"auth_type": "Custom", "credentials": {"api_key": "unused-placeholder", "environment": "production"}}
    async with ExecutionContext(auth=auth, request_config={"max_retries": 0, "timeout": 30}) as context:
        result = await carjam.execute_action("get_service_status", {}, context)
    assert result.type == ResultType.ACTION
    assert all(isinstance(result.result.data[name], bool) for name in ("carjam", "mvr", "ppsr", "alive"))


async def test_form_encoded_key_is_read_by_test_api():
    # An intentionally invalid key must be rejected as invalid, not reported as missing.
    auth = {"auth_type": "Custom", "credentials": {"api_key": "invalid-test-key", "environment": "test"}}
    async with ExecutionContext(auth=auth, request_config={"max_retries": 0, "timeout": 30}) as context:
        result = await carjam.execute_action("get_vehicle", {"plate": "TEST01"}, context)
    assert result.type == ResultType.ACTION_ERROR
    assert "rejected the API key" in result.result.message


@pytest.mark.parametrize(
    "options",
    [
        {},
        {
            "include_ppsr": True,
            "include_past_plate_ppsr": True,
            "include_ruc_history": True,
            "include_fuel_info": True,
            "include_warnings": True,
            "include_damage_warnings": True,
            "use_cache": True,
        },
    ],
)
async def test_vehicle_in_free_test_environment(live_context, env_credentials, options):
    plate = env_credentials("CARJAM_TEST_PLATE")
    if not plate:
        pytest.skip("CARJAM_TEST_PLATE not set; choose a plate from CarJam's test plates page")
    result = await carjam.execute_action("get_vehicle", {"plate": plate, **options}, live_context)
    assert result.type == ResultType.ACTION
    assert result.result.data["environment"] == "test"
    assert isinstance(result.result.data["vehicle_data"]["idh"]["vehicle"], dict)
    assert result.result.data["vehicle_data"]["idh"]["vehicle"].get("make")
    if options.get("include_ppsr"):
        assert "ppsr" in result.result.data["vehicle_data"]


async def test_lookup_by_vin(live_context, env_credentials):
    plate = env_credentials("CARJAM_TEST_PLATE")
    if not plate:
        pytest.skip("CARJAM_TEST_PLATE not set; choose a plate from CarJam's test plates page")
    first = await carjam.execute_action("get_vehicle", {"plate": plate}, live_context)
    assert first.type == ResultType.ACTION
    vin = first.result.data["vehicle_data"]["idh"]["vehicle"].get("vin")
    if not vin:
        pytest.skip("The selected CarJam test vehicle has no VIN")
    result = await carjam.execute_action("get_vehicle", {"plate": vin.lower()}, live_context)
    assert result.type == ResultType.ACTION
    assert result.result.data["vehicle_data"]["idh"]["vehicle"]["vin"] == vin
