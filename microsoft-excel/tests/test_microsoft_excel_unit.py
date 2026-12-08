"""Regression tests for drive-scoped Excel actions; no Microsoft credentials needed."""

import importlib.util
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from autohive_integrations_sdk import FetchResponse, HTTPError, ResultType

spec = importlib.util.spec_from_file_location("excel_under_test", Path(__file__).parents[1] / "microsoft_excel.py")
excel = importlib.util.module_from_spec(spec)
spec.loader.exec_module(excel)
pytestmark = pytest.mark.unit


@pytest.fixture
def context():
    ctx = MagicMock()
    ctx.fetch = AsyncMock(
        return_value=FetchResponse(
            status=200,
            headers={},
            data={
                "id": "item-id",
                "name": "Register",
                "position": 0,
                "visibility": "Visible",
                "showHeaders": True,
                "values": [["Name"], ["Gift"]],
                "value": [{"id": "column-id", "name": "Name"}],
                "address": "Register!A1:A2",
            },
        )
    )
    return ctx


# Include every action, along with branches that build a different request URL.
CASES = [
    ("excel_get_workbook", {}, ["", "/workbook/worksheets", "/workbook/tables", "/workbook/names"]),
    ("excel_list_worksheets", {}, ["/workbook/worksheets"]),
    ("excel_read_range", {}, ["/workbook/worksheets/Register/range(address='A1:A2')"]),
    ("excel_write_range", {"values": [["Gift"], ["Sent"]]}, ["/workbook/worksheets/Register/range(address='A1:A2')"]),
    ("excel_list_tables", {}, ["/workbook/tables"]),
    ("excel_list_tables", {"worksheet_name": "Register"}, ["/workbook/worksheets/Register/tables"]),
    ("excel_get_table_data", {}, ["/workbook/tables/Gifts/headerRowRange", "/workbook/tables/Gifts/dataBodyRange"]),
    ("excel_add_table_row", {"rows": [["Gift"]]}, ["/workbook/tables/Gifts/rows/add", "/workbook/tables/Gifts/range"]),
    ("excel_get_used_range", {}, ["/workbook/worksheets/Register/usedRange"]),
    ("excel_get_used_range", {"values_only": True}, ["/workbook/worksheets/Register/usedRange(valuesOnly=true)"]),
    ("excel_create_worksheet", {"name": "Register"}, ["/workbook/worksheets/add"]),
    ("excel_delete_worksheet", {}, ["/workbook/worksheets/Register"]),
    ("excel_create_table", {}, ["/workbook/worksheets/Register/tables/add"]),
    ("excel_update_table_row", {"row_index": 0, "values": ["Gift"]}, ["/workbook/tables/Gifts/rows/itemAt(index=0)"]),
    ("excel_delete_table_row", {"row_index": 0}, ["/workbook/tables/Gifts/rows/itemAt(index=0)"]),
    (
        "excel_sort_range",
        {"sort_fields": [{"column_index": 0}]},
        ["/workbook/worksheets/Register/range(address='A1:A2')/sort/apply"],
    ),
    (
        "excel_apply_filter",
        {"column_index": 0, "filter_criteria": {"filterOn": "values", "values": ["Gift"]}},
        ["/workbook/tables/Gifts/columns", "/workbook/tables/Gifts/columns/column-id/filter/apply"],
    ),
    ("excel_clear_filter", {}, ["/workbook/tables/Gifts/clearFilters"]),
    (
        "excel_format_range",
        {
            "format": {
                "font": {"bold": True},
                "fill": {"color": "#FFFFFF"},
                "horizontalAlignment": "Center",
                "numberFormat": [["General"]],
            }
        },
        [
            "/workbook/worksheets/Register/range(address='A1:A2')/format/font",
            "/workbook/worksheets/Register/range(address='A1:A2')/format/fill",
            "/workbook/worksheets/Register/range(address='A1:A2')/format",
            "/workbook/worksheets/Register/range(address='A1:A2')",
        ],
    ),
]


@pytest.mark.parametrize(
    "drive_id,drive_path", [(None, "me/drive"), ("", "me/drive"), ("b!library", "drives/b%21library")]
)
@pytest.mark.parametrize("action,extra,suffixes", CASES)
async def test_workbook_actions(context, drive_id, drive_path, action, extra, suffixes):
    inputs = {"workbook_id": "item-id", "range": "A1:A2", "table_name": "Gifts"}
    if action != "excel_list_tables":
        inputs["worksheet_name"] = "Register"
    if drive_id is not None:
        inputs["drive_id"] = drive_id
    inputs.update(extra)
    result = await excel.microsoft_excel.execute_action(action, inputs, context)
    assert result.type == ResultType.ACTION
    base = f"https://graph.microsoft.com/v1.0/{drive_path}/items/item-id"
    assert [c.args[0] for c in context.fetch.call_args_list] == [base + suffix for suffix in suffixes]
    if action == "excel_write_range":
        assert context.fetch.call_args.kwargs == {"method": "PATCH", "json": {"values": inputs["values"]}}
        assert result.result.data["updated_cells"] == 2
    if action == "excel_read_range":
        assert result.result.data["values"] == [["Name"], ["Gift"]]


@pytest.mark.parametrize("drive_id,drive_path", [(None, "me/drive"), ("b!library", "drives/b%21library")])
@pytest.mark.parametrize(
    "folder_path,folder_url",
    [(None, "/root/children"), ("/Registers/Chocolate Gifting/", "/root:/Registers/Chocolate%20Gifting:/children")],
)
async def test_list_workbooks(context, drive_id, drive_path, folder_path, folder_url):
    next_link = f"https://graph.microsoft.com/v1.0/{drive_path}/root/children?$skiptoken=next"
    context.fetch.return_value = FetchResponse(
        status=200,
        headers={},
        data={
            "value": [
                {
                    "id": "item-id",
                    "name": "Register.xlsx",
                    "file": {"mimeType": excel.EXCEL_MIMETYPE},
                    "parentReference": {"driveId": "b!library"},
                },
                {"id": "other", "name": "Other.xlsx", "file": {"mimeType": excel.EXCEL_MIMETYPE}},
                {"id": "folder", "name": "Registers", "folder": {}},
            ],
            "@odata.nextLink": next_link,
        },
    )
    inputs = {"name_contains": "register", "page_size": 10}
    if drive_id:
        inputs["drive_id"] = drive_id
    if folder_path:
        inputs["folder_path"] = folder_path
    result = await excel.microsoft_excel.execute_action("excel_list_workbooks", inputs, context)
    assert result.type == ResultType.ACTION
    assert [(w["id"], w["drive_id"]) for w in result.result.data["workbooks"]] == [("item-id", "b!library")]
    assert result.result.data["next_page_token"] == next_link
    assert context.fetch.call_args.args == (f"https://graph.microsoft.com/v1.0/{drive_path}{folder_url}",)
    assert context.fetch.call_args.kwargs["params"]["$top"] == 10
    assert "parentReference" in context.fetch.call_args.kwargs["params"]["$select"].split(",")
    assert context.fetch.call_args.kwargs["params"]["$orderby"] == "lastModifiedDateTime desc,name"
    inputs["page_token"] = next_link
    await excel.microsoft_excel.execute_action("excel_list_workbooks", inputs, context)
    context.fetch.assert_awaited_with(next_link, method="GET", params=None)


async def test_sharepoint_error_does_not_fall_back_to_onedrive(context):
    context.fetch.side_effect = HTTPError(404, "itemNotFound")
    result = await excel.microsoft_excel.execute_action(
        "excel_read_range",
        {"drive_id": "library", "workbook_id": "item-id", "worksheet_name": "Register", "range": "A1"},
        context,
    )
    assert result.type == ResultType.ACTION_ERROR
    assert "itemNotFound" in result.result.message
    context.fetch.assert_awaited_once()
    assert "/drives/library/items/item-id/" in context.fetch.call_args.args[0]


def test_all_actions_have_optional_drive_id():
    for action in excel.microsoft_excel.config.actions.values():
        assert action.input_schema["properties"]["drive_id"]["type"] == "string"
        assert "drive_id" not in action.input_schema.get("required", [])
    assert {case[0] for case in CASES} | {"excel_list_workbooks"} == set(excel.microsoft_excel.config.actions)


@pytest.mark.parametrize("action,extra,suffixes", CASES + [("excel_list_workbooks", {}, [])])
async def test_api_failure_returns_action_error(context, action, extra, suffixes):
    context.fetch.side_effect = HTTPError(503, "Graph unavailable")
    inputs = {"workbook_id": "item-id", "worksheet_name": "Register", "range": "A1:A2", "table_name": "Gifts", **extra}
    result = await excel.microsoft_excel.execute_action(action, inputs, context)
    assert result.type == ResultType.ACTION_ERROR
    assert "Graph unavailable" in result.result.message


@pytest.mark.parametrize("failed_collection", ["worksheets", "tables", "named_ranges"])
async def test_workbook_preserves_metadata_when_optional_lookup_fails(context, failed_collection):
    responses = [FetchResponse(status=200, headers={}, data={"id": "item-id", "name": "Register.xlsx"})] + [
        context.fetch.return_value
    ] * 3
    responses[1 + ["worksheets", "tables", "named_ranges"].index(failed_collection)] = RuntimeError("Unavailable")
    context.fetch.side_effect = responses
    result = await excel.microsoft_excel.execute_action("excel_get_workbook", {"workbook_id": "item-id"}, context)
    data = result.result.data
    assert result.type == ResultType.ACTION
    assert data["workbook"]["id"] == "item-id"
    assert data[failed_collection] == []
    for key in {"worksheets", "tables", "named_ranges"} - {failed_collection}:
        assert len(data[key]) == 1
    assert context.fetch.await_count == 4


async def test_add_rows_retains_success_if_range_lookup_fails(context):
    context.fetch.side_effect = [FetchResponse(status=200, headers={}, data={}), RuntimeError("Range unavailable")]
    result = await excel.microsoft_excel.execute_action(
        "excel_add_table_row",
        {"workbook_id": "item-id", "table_name": "Gifts", "rows": [["Gift"]], "index": 0},
        context,
    )
    assert result.result.data == {"added_rows": 1, "table_range": ""}
    assert context.fetch.call_args_list[0].kwargs["json"] == {"values": [["Gift"]], "index": 0}


@pytest.mark.parametrize(
    "options,expected",
    [
        ({"select_columns": ["Gift", "Name"], "skip": 1, "top": 1}, [{"Gift": "Book", "Name": "Bob"}]),
        ({"top": 0, "skip": 0}, []),
        ({"max_rows": 0}, [{"Name": "Ada", "Gift": "Tea"}, {"Name": "Bob", "Gift": "Book"}]),
    ],
)
async def test_table_column_selection_and_pagination(context, options, expected):
    context.fetch.side_effect = [
        FetchResponse(status=200, headers={}, data={"values": [["Name", "Gift"]]}),
        FetchResponse(status=200, headers={}, data={"values": [["Ada", "Tea"], ["Bob", "Book"]]}),
    ]
    result = await excel.microsoft_excel.execute_action(
        "excel_get_table_data", {"workbook_id": "item-id", "table_name": "Gifts", **options}, context
    )
    assert result.result.data == {
        "headers": options.get("select_columns", ["Name", "Gift"]),
        "rows": expected,
        "total_rows": 2,
    }


@pytest.mark.parametrize(
    "options,error,calls",
    [({"select_columns": ["Missing"]}, "Columns not found", 1), ({"max_rows": 1}, "exceeding max_rows limit of 1", 2)],
)
async def test_table_rejects_missing_columns_and_oversized_results(context, options, error, calls):
    context.fetch.side_effect = [
        FetchResponse(status=200, headers={}, data={"values": [["Name"]]}),
        FetchResponse(status=200, headers={}, data={"values": [["Ada"], ["Bob"]]}),
    ]
    result = await excel.microsoft_excel.execute_action(
        "excel_get_table_data", {"workbook_id": "item-id", "table_name": "Gifts", **options}, context
    )
    assert result.type == ResultType.ACTION_ERROR
    assert error in result.result.message
    assert context.fetch.await_count == calls


@pytest.mark.parametrize("limit,success", [(3, False), (4, True), (0, True)])
async def test_used_range_cell_limit(context, limit, success):
    context.fetch.return_value = FetchResponse(
        status=200, headers={}, data={"values": [[1, 2], [3, 4]], "rowCount": 2, "columnCount": 2}
    )
    result = await excel.microsoft_excel.execute_action(
        "excel_get_used_range", {"workbook_id": "item-id", "worksheet_name": "Register", "max_cells": limit}, context
    )
    assert result.type == (ResultType.ACTION if success else ResultType.ACTION_ERROR)
    if success:
        assert result.result.data["values"] == [[1, 2], [3, 4]]
    else:
        assert "4 cells (2 rows x 2 cols), exceeding max_cells limit of 3" in result.result.message


@pytest.mark.parametrize(
    "columns,index,error",
    [([{"id": "a"}], -1, "out of range"), ([{"id": "a"}], 1, "out of range"), ([{}], 0, "has no ID")],
)
async def test_filter_invalid_column_never_applies_filter(context, columns, index, error):
    context.fetch.return_value = FetchResponse(status=200, headers={}, data={"value": columns})
    result = await excel.microsoft_excel.execute_action(
        "excel_apply_filter",
        {
            "workbook_id": "item-id",
            "table_name": "Gifts",
            "column_index": index,
            "filter_criteria": {"filterOn": "values", "values": ["Tea"]},
        },
        context,
    )
    assert result.type == ResultType.ACTION_ERROR
    assert error in result.result.message
    context.fetch.assert_awaited_once()


async def test_format_aggregates_failures_and_attempts_remaining_formats(context):
    context.fetch.side_effect = RuntimeError("Forbidden")
    result = await excel.microsoft_excel.execute_action(
        "excel_format_range",
        {
            "workbook_id": "item-id",
            "worksheet_name": "Register",
            "range": "A1",
            "format": {
                "font": {"bold": True},
                "fill": {"color": "#FFFFFF"},
                "verticalAlignment": "Center",
                "numberFormat": [["General"]],
            },
        },
        context,
    )
    assert result.type == ResultType.ACTION_ERROR
    assert result.result.message == "Font: Forbidden; Fill: Forbidden; Alignment: Forbidden; NumberFormat: Forbidden"
    assert context.fetch.await_count == 4
    assert context.fetch.call_args_list[2].kwargs["json"] == {"verticalAlignment": "Center"}


async def test_format_rejects_unencodable_workbook_id_before_making_requests(context):
    result = await excel.microsoft_excel.execute_action(
        "excel_format_range",
        {"workbook_id": "\ud800", "worksheet_name": "Register", "range": "A1", "format": {}},
        context,
    )
    assert result.type == ResultType.ACTION_ERROR
    assert "surrogates not allowed" in result.result.message
    context.fetch.assert_not_awaited()


@pytest.mark.parametrize(
    "name,inputs,expected",
    [
        ("excel_delete_worksheet", {"worksheet_name": "Disposable"}, {"deleted": True}),
        ("excel_delete_table_row", {"table_name": "Gifts", "row_index": 0}, {"deleted": True}),
        ("excel_clear_filter", {"table_name": "Gifts"}, {"cleared": True}),
    ],
)
async def test_empty_successful_graph_response(context, name, inputs, expected):
    context.fetch.return_value = FetchResponse(status=204, headers={}, data=None)
    result = await excel.microsoft_excel.execute_action(name, {"workbook_id": "item-id", **inputs}, context)
    assert result.type == ResultType.ACTION
    assert result.result.data == expected
    context.fetch.assert_awaited_once()


async def test_sdk_input_validation_prevents_graph_request(context):
    result = await excel.microsoft_excel.execute_action("excel_get_workbook", {}, context)
    assert result.type == ResultType.VALIDATION_ERROR
    assert result.result["source"] == "input"
    context.fetch.assert_not_awaited()
