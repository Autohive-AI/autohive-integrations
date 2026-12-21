import json

import pytest
from autohive_integrations_sdk import FetchResponse, ResultType
from core_inspection import core_inspection

pytestmark = pytest.mark.unit
ID = "00000000-0000-4000-8000-000000000001"
SINCE = "2026-04-01T00:00:00"
MODIFIED = {"modified_since": SINCE}
PAGE = {"modifiedDt": SINCE, "pageNo": 1}
JOBS = {
    "status_id": 2,
    "branch_id": "3",
    "substatus_id": 4,
    "technician_id": ID,
    "approved_from": SINCE,
    "approved_before": "2026-05-03",
    "start_from": SINCE,
    "start_before": "2026-05-01",
    "completed_from": SINCE,
    "completed_before": "2026-05-02",
    **MODIFIED,
    "page": 2,
}
JOB_QUERY = {
    "statusId": 2,
    "branchid": "3",
    "substatusId": 4,
    "techId": ID,
    "dateApprovedFrom": SINCE,
    "dateApprovedTo": "2026-05-03",
    "dateFrom": SINCE,
    "dateTo": "2026-05-01",
    "dateCompletedFrom": SINCE,
    "dateCompletedTo": "2026-05-02",
    "modifiedDt": SINCE,
    "pageNo": 2,
}
REPORT = {"report_name": "Monthly work", "branch_id": -1, "month": 4, "year": 2026, "page_size": 12, "page": 3}
REPORT_QUERY = {"reportName": "Monthly work", "branchId": -1, "month": 4, "year": 2026, "pageSize": 12, "pageNumber": 3}

LISTS = [
    ("list_clients", MODIFIED, "/Clients", {"modifiedDt": SINCE}, {"clientId": ID, "name": "Example Client"}),
    (
        "list_equipment",
        {"location_id": ID, **MODIFIED},
        "/Equipment",
        {**PAGE, "locationId": ID},
        {"equipmentGuid": ID},
    ),
    (
        "count_equipment_by_location",
        {},
        "/Equipment/counts/byClientLocation",
        {},
        {"clientLocationId": ID, "activeEquipmentCount": 4},
    ),
    ("list_equipment_types", MODIFIED, "/EquipmentTypes", {"modifiedDt": SINCE}, {"EquipmentTypeId": 2}),
    ("list_inspections", MODIFIED, "/Inspections", PAGE, {"inspectionGuid": ID}),
    ("list_jobs", JOBS, "/Jobs", JOB_QUERY, {"jobGuid": ID, "statusId": 2}),
    ("list_job_inspections", {"job_id": ID}, f"/Jobs/{ID}/inspections", {}, {"inspectionGuid": ID}),
    ("list_job_parts", {"job_id": ID}, f"/Jobs/{ID}/parts", {}, {"partsGuid": ID}),
    ("list_job_service_records", {"job_id": ID}, f"/Jobs/{ID}/servicerecords", {}, {"serviceRecordGuid": ID}),
    ("list_branches", MODIFIED, "/Branches", {"modifiedDt": SINCE}, {"BranchGuid": ID}),
    ("list_parts", MODIFIED, "/Parts", {"modifiedDt": SINCE}, {"PartsGuid": ID}),
    ("list_users", {"active_only": False}, "/Users", {"ActiveOnly": False}, {"UserId": ID}),
    ("list_user_groups", {}, "/UserGroups", {}, {"UserGroupName": "Technicians"}),
    ("list_service_records", MODIFIED, "/ServiceRecords", PAGE, {"serviceRecordGuid": ID}),
    ("list_job_statuses", {}, "/JobStatuses", {}, {"StatusId": 2, "Description": "Active"}),
    ("list_inspection_intervals", {}, "/InspectionIntervals", {}, {"InspectionIntervalId": 1}),
    ("run_report", REPORT, "/Reports", REPORT_QUERY, {"Inspections": 7}),
]
SINGLES = [
    (
        "get_client",
        {"client_id": "A #3"},
        "/Clients/A%20%233",
        {"ClientId": ID, "ClientLocations": [{"LocationId": ID}]},
    ),
    ("get_client_location", {"client_location_id": "A1"}, "/ClientLocations/A1", {"LocationId": ID}),
    ("get_equipment", {"equipment_id": "E1"}, "/Equipment/E1", {"EquipmentGuid": ID}),
    ("find_equipment_by_barcode", {"barcode": "B?1"}, "/Equipment/search/barcode/B%3F1", {"Barcode": "B?1"}),
    ("get_equipment_type", {"equipment_type_id": 4}, "/EquipmentTypes/4", {"EquipmentTypeId": 4}),
    ("get_inspection", {"inspection_id": ID}, f"/Inspections/{ID}", {"InspectionGuid": ID}),
    ("get_job", {"job_id": "J1"}, "/Jobs/J1", {"JobGuid": ID}),
    ("get_branch", {"branch_id": "B1"}, "/Branches/B1", {"BranchGuid": ID}),
    ("get_part", {"part_id": "P1"}, "/Parts/P1", {"PartsGuid": ID}),
    ("get_user", {"user_id": ID}, f"/Users/{ID}", {"UserId": ID}),
    ("get_service_record", {"service_record_id": ID}, f"/ServiceRecords/{ID}", {"ServiceRecordGuid": ID}),
]


@pytest.mark.parametrize("name,inputs,path,query,row", LISTS)
@pytest.mark.parametrize("empty", [False, True])
async def test_list(mock_context, core_request, name, inputs, path, query, row, empty):
    rows = [] if empty else [row]
    core_request.return_value = FetchResponse(200, {}, json.dumps(rows).encode())
    result = await core_inspection.execute_action(name, inputs, mock_context)
    assert result.type == ResultType.ACTION
    expected = {"items": rows}
    if "pageNo" in query or "pageNumber" in query:
        expected["next_page"] = None
    assert result.result.data == expected
    core_request.assert_awaited_once_with(mock_context, path, params=query or None)


@pytest.mark.parametrize("name,inputs,path,row", SINGLES)
async def test_one(mock_context, core_request, name, inputs, path, row):
    core_request.return_value = FetchResponse(200, {}, json.dumps(row).encode())
    result = await core_inspection.execute_action(name, inputs, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data == {"record": row}
    core_request.assert_awaited_once_with(mock_context, path, params=None)


@pytest.mark.parametrize("name,inputs", [(n, i) for n, i, *_ in LISTS + SINGLES])
async def test_invalid_response(mock_context, core_request, name, inputs):
    core_request.return_value = FetchResponse(200, {}, b"null")
    result = await core_inspection.execute_action(name, inputs, mock_context)
    assert result.type == ResultType.ACTION_ERROR


@pytest.mark.parametrize(
    "name,inputs,count,headers,expected",
    [
        ("list_jobs", JOBS, 200, {}, 3),
        ("list_equipment", MODIFIED, 200, {"X-TOTAL-PAGES": "1"}, None),
        ("list_equipment", {"location_id": ID}, 200, {"X-TOTAL-PAGES": "2"}, 2),
        ("list_inspections", MODIFIED, 200, {"x-total-pages": "2"}, 2),
        ("list_service_records", MODIFIED, 200, {"X-Total-Pages": "unknown"}, 2),
        ("run_report", REPORT, 12, {}, 4),
    ],
)
async def test_pagination(mock_context, core_request, name, inputs, count, headers, expected):
    core_request.return_value = FetchResponse(200, headers, json.dumps([{"number": 1}] * count).encode())
    result = await core_inspection.execute_action(name, inputs, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data["next_page"] == expected


@pytest.mark.parametrize("inputs", [{}, {"page": 2}])
async def test_equipment_requires_a_filter(mock_context, core_request, inputs):
    result = await core_inspection.execute_action("list_equipment", inputs, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    assert "location_id" in result.result.message
    assert "modified_since" in result.result.message
    core_request.assert_not_awaited()


@pytest.mark.parametrize(
    "name,inputs",
    [
        ("list_inspections", {}),
        ("list_service_records", {}),
        ("list_jobs", {}),
        ("list_jobs", {"status_id": 1, "page": 0}),
        ("get_client", {"client_id": ".."}),
        ("get_client", {"client_id": "a/b"}),
        ("get_inspection", {"inspection_id": "external"}),
        ("run_report", {"report_name": "Totals", "month": 1}),
        ("run_report", {**REPORT, "page_size": 1001}),
    ],
)
async def test_invalid_filters(mock_context, core_request, name, inputs):
    result = await core_inspection.execute_action(name, inputs, mock_context)
    assert result.type == ResultType.VALIDATION_ERROR
    assert result.result["source"] == "input"
    core_request.assert_not_awaited()


def test_read_only_inventory():
    expected = {name for name, *_ in LISTS + SINGLES}
    expected.update({"download_inspection_certificate", "download_certificates", "download_job_certificates"})
    assert len(expected) == 31
    assert set(core_inspection.config.actions) == expected


@pytest.mark.parametrize(
    "payload",
    [b'{"error":"private"}', b'{"errors":["private"]}', b'{"title":"private","status":400}', b"{}", b"not JSON", b"[]"],
)
async def test_invalid_single_record(mock_context, core_request, payload):
    core_request.return_value = FetchResponse(200, {}, payload)
    result = await core_inspection.execute_action("get_job", {"job_id": ID}, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    assert "private" not in result.result.message


async def test_wrapped_text_response(mock_context, core_request):
    row = {"jobGuid": ID, "Attachments": [{"Filename": "note.txt", "ImageString": "private"}]}
    core_request.return_value = FetchResponse(200, {}, json.dumps(json.dumps(row)).encode())
    result = await core_inspection.execute_action("get_job", {"job_id": ID}, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data == {"record": {"jobGuid": ID, "Attachments": [{"Filename": "note.txt"}]}}


@pytest.mark.parametrize("number", ["NaN", "Infinity", "-Infinity", "1e309"])
@pytest.mark.parametrize("wrapped", [False, True])
async def test_nonfinite_numbers_in_nested_rows(mock_context, core_request, number, wrapped):
    payload = '[{"detail":{"amount":' + number + "}}]"
    if wrapped:
        payload = json.dumps(payload)
    core_request.return_value = FetchResponse(200, {}, payload.encode())
    result = await core_inspection.execute_action("run_report", REPORT, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    assert number not in result.result.message


@pytest.mark.parametrize(
    "name,inputs",
    [
        *(
            (name, {**inputs, "modified_since": "2026-02-30"})
            for name, inputs, *_ in LISTS
            if "modified_since" in inputs
        ),
        *(
            ("list_jobs", {"status_id": 2, key: "2026-01-01T25:70:80Z"})
            for key in (
                "start_from",
                "start_before",
                "completed_from",
                "completed_before",
                "approved_from",
                "approved_before",
            )
        ),
        ("list_clients", {"modified_since": SINCE + "\n"}),
        ("list_clients", {"modified_since": SINCE + "+02:70"}),
    ],
)
async def test_invalid_timestamp_stops_before_request(mock_context, core_request, name, inputs):
    core_request.return_value = FetchResponse(200, {}, b"[]")
    result = await core_inspection.execute_action(name, inputs, mock_context)
    assert result.type in (ResultType.ACTION_ERROR, ResultType.VALIDATION_ERROR)
    assert "2026-" not in repr(result)
    core_request.assert_not_awaited()


@pytest.mark.parametrize("stamp", ["2024-02-29", "2026-01-01T03:04Z", "2026-01-01T12:00:00.123+13:00"])
async def test_valid_timestamp_preserved(mock_context, core_request, stamp):
    core_request.return_value = FetchResponse(200, {}, b"[]")
    result = await core_inspection.execute_action("list_clients", {"modified_since": stamp}, mock_context)
    assert result.type == ResultType.ACTION
    assert core_request.call_args.kwargs["params"]["modifiedDt"] == stamp
