"""Live tests against a configured Core site. Certificate generation is opt-in."""

import base64
from datetime import UTC, datetime, timedelta
from io import BytesIO
from zipfile import is_zipfile

import pytest
import pytest_asyncio
from autohive_integrations_sdk import ExecutionContext, ResultType
from core_inspection import core_inspection

pytestmark = pytest.mark.integration


@pytest_asyncio.fixture
async def live_context(env_credentials):
    email = env_credentials("CORE_INSPECTION_EMAIL")
    password = env_credentials("CORE_INSPECTION_PASSWORD")
    if not email or not password:
        pytest.skip("Set CORE_INSPECTION_EMAIL and CORE_INSPECTION_PASSWORD for a Core API login.")
    auth = {"auth_type": "Custom", "credentials": {"email": email, "password": password}}
    async with ExecutionContext(auth=auth) as context:
        yield context


async def run(context, action, **inputs):
    result = await core_inspection.execute_action(action, inputs, context)
    assert result.type == ResultType.ACTION
    return result.result.data


def field(row, name):
    # List and detail responses use different field casing.
    return next((value for key, value in row.items() if key.lower() == name.lower()), None)


async def first_value(context, action, key, inputs):
    data = await run(context, action, **inputs)
    for row in data["items"]:
        if value := field(row, key):
            return value
    pytest.skip(f"No {key} in the first page of {action}.")


RECENT = {"modified_since": (datetime.now(UTC) - timedelta(days=30)).date().isoformat()}
ACTIVE = {"status_id": 2}
# List action, filters, primary key, corresponding detail action and input.
RESOURCES = [
    ("list_clients", {}, "ClientId", "get_client", "client_id"),
    ("list_equipment", RECENT, "EquipmentGuid", "get_equipment", "equipment_id"),
    ("list_equipment_types", {}, "EquipmentTypeId", "get_equipment_type", "equipment_type_id"),
    ("list_inspections", RECENT, "InspectionGuid", "get_inspection", "inspection_id"),
    ("list_jobs", ACTIVE, "JobGuid", "get_job", "job_id"),
    ("list_branches", {}, "BranchGuid", "get_branch", "branch_id"),
    ("list_parts", {}, "PartsGuid", "get_part", "part_id"),
    ("list_users", {"active_only": True}, "UserId", "get_user", "user_id"),
    ("list_service_records", RECENT, "ServiceRecordGuid", "get_service_record", "service_record_id"),
]


@pytest.mark.parametrize(
    "action,inputs,key",
    [
        *((name, filters, identifier) for name, filters, identifier, *_ in RESOURCES),
        ("list_user_groups", {}, "UserGroupId"),
        ("list_inspection_intervals", {}, "InspectionIntervalId"),
        ("list_job_statuses", {}, "StatusId"),
        ("count_equipment_by_location", {}, "ActiveEquipmentCount"),
    ],
)
async def test_list(live_context, action, inputs, key):
    data = await run(live_context, action, **inputs)
    rows = data["items"]
    assert isinstance(rows, list)
    assert all(field(row, key) is not None for row in rows)
    if action == "list_job_statuses":
        assert rows
    if action == "list_jobs":
        assert all(field(row, "StatusId") == inputs["status_id"] for row in rows)
    if "next_page" in data:
        assert len(rows) <= 200
        assert data["next_page"] in (None, 2)


@pytest.mark.parametrize("listing,inputs,key,detail,argument", RESOURCES)
async def test_detail(live_context, listing, inputs, key, detail, argument):
    identifier = await first_value(live_context, listing, key, inputs)
    data = await run(live_context, detail, **{argument: identifier})
    assert field(data["record"], key) == identifier


async def test_client_location(live_context):
    client = await first_value(live_context, "list_clients", "ClientId", {})
    data = await run(live_context, "get_client", client_id=client)
    locations = field(data["record"], "ClientLocations")
    if not locations:
        pytest.skip("First client has no locations.")
    identifier = field(locations[0], "LocationId")
    location = await run(live_context, "get_client_location", client_location_id=identifier)
    assert field(location["record"], "LocationId") == identifier


async def test_barcode(live_context):
    barcode = await first_value(live_context, "list_equipment", "Barcode", RECENT)
    data = await run(live_context, "find_equipment_by_barcode", barcode=barcode)
    assert field(data["record"], "Barcode") == barcode


@pytest.mark.parametrize("action", ["list_job_inspections", "list_job_parts", "list_job_service_records"])
async def test_job_details(live_context, action):
    job = await first_value(live_context, "list_jobs", "JobGuid", ACTIVE)
    data = await run(live_context, action, job_id=job)
    assert isinstance(data["items"], list)
    assert all(isinstance(row, dict) for row in data["items"])


async def test_report(live_context, env_credentials):
    report = env_credentials("CORE_INSPECTION_TEST_REPORT")
    if not report:
        pytest.skip("Set CORE_INSPECTION_TEST_REPORT to a report that requires no filters.")
    data = await run(live_context, "run_report", report_name=report, page_size=5)
    assert len(data["items"]) <= 5
    assert data["next_page"] in (None, 2)


@pytest.mark.destructive
@pytest.mark.parametrize(
    "action,variable,argument",
    [
        ("download_inspection_certificate", "CORE_INSPECTION_TEST_INSPECTION_ID", "inspection_id"),
        ("download_job_certificates", "CORE_INSPECTION_TEST_JOB_ID", "job_id"),
        ("download_certificates", "CORE_INSPECTION_TEST_CERTIFICATE_DATE", "from_date"),
    ],
)
async def test_certificates(live_context, env_credentials, action, variable, argument):
    value = env_credentials(variable)
    if not value:
        pytest.skip(f"Set {variable} to enable this certificate test.")
    inputs = {argument: value}
    if argument == "from_date":
        inputs["to_date"] = value
    data = await run(live_context, action, **inputs)
    assert len(data["files"]) == 1
    file = data["files"][0]
    content = base64.b64decode(file["content"], validate=True)
    if argument == "inspection_id":
        assert file["contentType"] == "application/pdf"
        assert content.startswith(b"%PDF-")
    else:
        assert file["contentType"] == "application/zip"
        assert is_zipfile(BytesIO(content))
