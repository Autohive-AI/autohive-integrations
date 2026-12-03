"""Regression tests for drive-scoped Excel actions; no Microsoft credentials needed."""

import importlib.util
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

spec = importlib.util.spec_from_file_location("excel_under_test", Path(__file__).parents[1] / "microsoft_excel.py")
excel = importlib.util.module_from_spec(spec)
spec.loader.exec_module(excel)
pytestmark = pytest.mark.unit


@pytest.fixture
def context():
    ctx = MagicMock()
    ctx.fetch = AsyncMock(
        return_value={
            "id": "item-id",
            "name": "Register",
            "position": 0,
            "visibility": "Visible",
            "showHeaders": True,
            "values": [["Name"], ["Gift"]],
            "value": [{"id": "column-id", "name": "Name"}],
            "address": "Register!A1:A2",
        }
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
    assert result.result.data["result"] is True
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
    context.fetch.return_value = {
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
    }
    inputs = {"name_contains": "register", "page_size": 10}
    if drive_id:
        inputs["drive_id"] = drive_id
    if folder_path:
        inputs["folder_path"] = folder_path
    result = await excel.microsoft_excel.execute_action("excel_list_workbooks", inputs, context)
    assert result.result.data["result"] is True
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
    context.fetch.side_effect = RuntimeError("404 itemNotFound")
    result = await excel.microsoft_excel.execute_action(
        "excel_read_range",
        {"drive_id": "library", "workbook_id": "item-id", "worksheet_name": "Register", "range": "A1"},
        context,
    )
    assert result.result.data == {"result": False, "error": "404 itemNotFound"}
    context.fetch.assert_awaited_once()
    assert "/drives/library/items/item-id/" in context.fetch.call_args.args[0]


def test_all_actions_have_optional_drive_id():
    for action in excel.microsoft_excel.config.actions.values():
        assert action.input_schema["properties"]["drive_id"]["type"] == "string"
        assert "drive_id" not in action.input_schema.get("required", [])
    assert {case[0] for case in CASES} | {"excel_list_workbooks"} == set(excel.microsoft_excel.config.actions)
