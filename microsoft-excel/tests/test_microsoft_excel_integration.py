"""Live Excel checks. Writes only touch newly created disposable test files."""

import asyncio
import importlib.util
import os
import uuid
from pathlib import Path

import aiohttp
import pytest
import pytest_asyncio
from autohive_integrations_sdk import ExecutionContext, ResultType

spec = importlib.util.spec_from_file_location("excel_live", Path(__file__).parents[1] / "microsoft_excel.py")
excel = importlib.util.module_from_spec(spec)
spec.loader.exec_module(excel)
pytestmark = pytest.mark.integration
GRAPH = "https://graph.microsoft.com/v1.0"


@pytest_asyncio.fixture
async def live_context():
    token = os.environ.get("MICROSOFT_EXCEL_ACCESS_TOKEN")
    if not token:
        pytest.skip("MICROSOFT_EXCEL_ACCESS_TOKEN is not set")
    async with ExecutionContext(auth={"auth_type": "PlatformOauth2", "credentials": {"access_token": token}}) as ctx:
        yield ctx


async def action(ctx, name, inputs):
    result = await excel.microsoft_excel.execute_action(name, inputs, ctx)
    assert result.type == ResultType.ACTION, f"{name}: {result.type}"
    return result.result.data


@pytest.fixture
def existing_workbook():
    workbook_id = os.environ.get("MICROSOFT_EXCEL_TEST_WORKBOOK_ID")
    if not workbook_id:
        pytest.skip("MICROSOFT_EXCEL_TEST_WORKBOOK_ID is not set")
    inputs = {"workbook_id": workbook_id}
    if drive_id := os.environ.get("MICROSOFT_EXCEL_TEST_DRIVE_ID"):
        inputs["drive_id"] = drive_id
    return inputs


async def test_read_existing_workbook(live_context, existing_workbook):
    drive_url = excel.get_drive_url(existing_workbook.get("drive_id"))
    item_id = excel.encode_path_segment(existing_workbook["workbook_id"])
    item = (await live_context.fetch(f"{drive_url}/items/{item_id}", method="GET")).data
    assert (
        item.get("name", "").lower().endswith(".xlsx") and item.get("file", {}).get("mimeType") == excel.EXCEL_MIMETYPE
    ), (
        "MICROSOFT_EXCEL_TEST_WORKBOOK_ID must identify an XLSX workbook; "
        f"selected {item.get('name')!r} ({item.get('file', {}).get('mimeType')!r})"
    )
    book = await action(live_context, "excel_get_workbook", existing_workbook)
    assert book["workbook"]["id"] == existing_workbook["workbook_id"]
    sheets = await action(live_context, "excel_list_worksheets", existing_workbook)
    assert sheets["worksheets"], "Select an XLSX workbook containing at least one worksheet"
    ws = {**existing_workbook, "worksheet_name": sheets["worksheets"][0]["name"]}
    data = await action(live_context, "excel_read_range", {**ws, "range": "A1:B2"})
    assert "values" in data
    await action(live_context, "excel_get_used_range", {**ws, "values_only": True, "max_cells": 100})
    await action(live_context, "excel_list_tables", existing_workbook)


@pytest_asyncio.fixture
async def workbook_metadata(live_context, existing_workbook):
    drive_url = excel.get_drive_url(existing_workbook.get("drive_id"))
    item_id = excel.encode_path_segment(existing_workbook["workbook_id"])
    return (await live_context.fetch(f"{drive_url}/items/{item_id}", method="GET")).data


@pytest_asyncio.fixture
async def existing_worksheet(live_context, existing_workbook):
    sheets = await action(live_context, "excel_list_worksheets", existing_workbook)
    assert sheets["worksheets"], "The CI workbook must contain a worksheet"
    return {**existing_workbook, "worksheet_name": sheets["worksheets"][0]["name"]}


async def test_list_workbooks_in_fixture_folder(live_context, existing_workbook, workbook_metadata):
    # Resolve the real parent folder, so the fixture need not live at the drive root.
    parent_path = workbook_metadata["parentReference"]["path"]
    assert "root:" in parent_path, "Graph must return the fixture's drive-relative parent path"
    folder_path = parent_path.split("root:", 1)[1].strip("/")
    scope = {k: v for k, v in existing_workbook.items() if k == "drive_id"}
    inputs = {**scope, "folder_path": folder_path, "page_size": 1}
    first = await action(live_context, "excel_list_workbooks", inputs)
    seen_tokens = set()
    page = first
    found = []
    for _ in range(100):
        found.extend(page["workbooks"])
        token = page.get("next_page_token")
        if not token:
            break
        assert token not in seen_tokens, "Workbook pagination repeated a page token"
        seen_tokens.add(token)
        page = await action(live_context, "excel_list_workbooks", {**inputs, "page_token": token})
    else:
        pytest.fail("Place the CI workbook in a dedicated folder with fewer than 100 items")
    ids = [book["id"] for book in found]
    assert len(ids) == len(set(ids)), "Workbook pagination returned duplicate files"
    assert existing_workbook["workbook_id"] in ids
    fixture = next(book for book in found if book["id"] == existing_workbook["workbook_id"])
    assert fixture["drive_id"] == workbook_metadata["parentReference"]["driveId"]
    filtered = await action(
        live_context,
        "excel_list_workbooks",
        {**inputs, "page_size": 100, "name_contains": workbook_metadata["name"].upper()},
    )
    assert all(workbook_metadata["name"].lower() in book["name"].lower() for book in filtered["workbooks"])
    absent = await action(
        live_context,
        "excel_list_workbooks",
        {**inputs, "name_contains": uuid.uuid4().hex},
    )
    assert absent["workbooks"] == []


@pytest.mark.parametrize("render_option", ["FORMATTED_VALUE", "UNFORMATTED_VALUE", "FORMULA"])
async def test_range_render_options(live_context, existing_worksheet, render_option):
    data = await action(
        live_context,
        "excel_read_range",
        {**existing_worksheet, "range": "A1:B2", "value_render_option": render_option},
    )
    assert data["row_count"] == len(data["values"]) == 2
    assert data["column_count"] == 2
    assert all(len(row) == 2 for row in data["values"])
    if render_option == "FORMULA":
        assert len(data["formulas"]) == 2
    else:
        assert data["formulas"] == []


@pytest.mark.parametrize("values_only", [False, True])
async def test_used_range_options(live_context, existing_worksheet, values_only):
    data = await action(
        live_context,
        "excel_get_used_range",
        {**existing_worksheet, "values_only": values_only, "max_cells": 0},
    )
    assert data["range"]
    assert data["row_count"] >= len(data["values"])
    assert data["column_count"] >= max((len(row) for row in data["values"]), default=0)
    cells = data["row_count"] * data["column_count"]
    if cells > 1:
        result = await excel.microsoft_excel.execute_action(
            "excel_get_used_range",
            {**existing_worksheet, "values_only": values_only, "max_cells": cells - 1},
            live_context,
        )
        assert result.type == ResultType.ACTION_ERROR
        assert "exceeding max_cells" in result.result.message


async def test_tables_match_worksheet_scope(live_context, existing_workbook, existing_worksheet):
    workbook_tables = await action(live_context, "excel_list_tables", existing_workbook)
    sheet_tables = await action(live_context, "excel_list_tables", existing_worksheet)
    assert {table["id"] for table in sheet_tables["tables"]} <= {table["id"] for table in workbook_tables["tables"]}
    for table in sheet_tables["tables"]:
        inputs = {**existing_workbook, "table_name": table["name"]}
        full = await action(live_context, "excel_get_table_data", inputs)
        empty = await action(live_context, "excel_get_table_data", {**inputs, "top": 0})
        assert empty["rows"] == []
        assert empty["total_rows"] == full["total_rows"]
        page = await action(live_context, "excel_get_table_data", {**inputs, "skip": 1, "top": 1})
        assert page["rows"] == full["rows"][1:2]
        if full["headers"]:
            header = full["headers"][0]
            selected = await action(live_context, "excel_get_table_data", {**inputs, "select_columns": [header]})
            assert selected["headers"] == [header]
            assert selected["rows"] == [{header: row[header]} for row in full["rows"]]


@pytest.mark.parametrize(
    "name,extra",
    [
        ("excel_get_workbook", {}),
        ("excel_list_worksheets", {}),
        ("excel_read_range", {"worksheet_name": "Missing", "range": "A1"}),
        ("excel_get_used_range", {"worksheet_name": "Missing"}),
        ("excel_list_tables", {}),
        ("excel_get_table_data", {"table_name": "Missing"}),
    ],
)
async def test_missing_workbook_returns_action_error(live_context, existing_workbook, existing_worksheet, name, extra):
    # A valid fixture read above distinguishes a missing item from a broken CI connection.
    result = await excel.microsoft_excel.execute_action(
        name,
        {**existing_workbook, "workbook_id": uuid.uuid4().hex, **extra},
        live_context,
    )
    assert result.type == ResultType.ACTION_ERROR
    assert result.result.message


@pytest.mark.destructive
@pytest.mark.parametrize("mode", ["onedrive-default", "onedrive-explicit", "sharepoint"])
async def test_all_actions_on_disposable_workbooks(live_context, mode):
    if mode == "sharepoint":
        drive_id = os.environ.get("MICROSOFT_EXCEL_TEST_DRIVE_ID")
        if not drive_id:
            pytest.skip("MICROSOFT_EXCEL_TEST_DRIVE_ID must select a dedicated SharePoint test library")
    else:
        drive_id = ((await live_context.fetch(f"{GRAPH}/me/drive", method="GET")).data)["id"]
    folder = (
        await live_context.fetch(
            f"{GRAPH}/drives/{drive_id}/root/children",
            method="POST",
            json={
                "name": f"Autohive Excel QA {uuid.uuid4().hex}",
                "folder": {},
                "@microsoft.graph.conflictBehavior": "fail",
            },
        )
    ).data
    files = []
    headers = {"Authorization": f"Bearer {os.environ['MICROSOFT_EXCEL_ACCESS_TOKEN']}"}
    async with aiohttp.ClientSession(headers=headers, raise_for_status=True) as http:
        try:
            content = (Path(__file__).parent / "fixtures" / "register.xlsx").read_bytes()
            for name in ("Register.xlsx", "Pagination.xlsx"):
                async with http.put(
                    f"{GRAPH}/drives/{drive_id}/items/{folder['id']}:/{name}:/content",
                    data=content,
                    headers={"Content-Type": excel.EXCEL_MIMETYPE},
                ) as response:
                    files.append(await response.json())
            # Graph can expose a just-uploaded file before its XLSX MIME type is indexed.
            for _ in range(10):
                ready = (
                    await live_context.fetch(f"{GRAPH}/drives/{drive_id}/items/{folder['id']}/children", method="GET")
                ).data
                indexed = [
                    f for f in ready.get("value", []) if f.get("file", {}).get("mimeType") == excel.EXCEL_MIMETYPE
                ]
                if len(indexed) == 2:
                    break
                await asyncio.sleep(1)
            else:
                pytest.fail("Graph did not finish indexing the two uploaded XLSX fixtures")
            scope = {} if mode == "onedrive-default" else {"drive_id": drive_id}
            common = {**scope, "workbook_id": files[0]["id"]}
            ws = {**common, "worksheet_name": "Register"}
            listed = await action(
                live_context, "excel_list_workbooks", {**scope, "folder_path": folder["name"], "page_size": 1}
            )
            assert listed.get("next_page_token"), "Two files must produce a second page"
            second = await action(
                live_context,
                "excel_list_workbooks",
                {**scope, "folder_path": folder["name"], "page_size": 1, "page_token": listed["next_page_token"]},
            )
            assert {w["id"] for w in listed["workbooks"] + second["workbooks"]} == {f["id"] for f in files}
            book = await action(live_context, "excel_get_workbook", common)
            assert book["worksheets"], "Workbook metadata must include real worksheet results"
            sheets = await action(live_context, "excel_list_worksheets", common)
            assert "Register" in [s["name"] for s in sheets["worksheets"]]
            values = [["Name", "Quantity"], ["Gift B", 2], ["Gift A", 1]]
            await action(live_context, "excel_write_range", {**ws, "range": "A1:B3", "values": values})
            read = await action(live_context, "excel_read_range", {**ws, "range": "A1:B3"})
            assert read["values"] == values
            await action(live_context, "excel_get_used_range", ws)
            await action(live_context, "excel_get_used_range", {**ws, "values_only": True})
            await action(live_context, "excel_create_worksheet", {**common, "name": "Disposable"})
            await action(live_context, "excel_delete_worksheet", {**common, "worksheet_name": "Disposable"})
            created = await action(live_context, "excel_create_table", {**ws, "range": "A1:B3", "has_headers": True})
            # A successful write can precede its visibility to a separate workbook read.
            for _ in range(10):
                tables = await action(live_context, "excel_list_tables", common)
                if created["table"]["id"] in [t["id"] for t in tables["tables"]]:
                    break
                await asyncio.sleep(1)
            else:
                pytest.fail("The created table did not become visible")
            assert len(tables["tables"]) == 1
            table = {**common, "table_name": created["table"]["name"]}
            await action(live_context, "excel_get_table_data", table)
            await action(live_context, "excel_add_table_row", {**table, "rows": [["Gift C", 3]]})
            await action(
                live_context, "excel_update_table_row", {**table, "row_index": 0, "values": ["Gift Updated", 9]}
            )
            await action(live_context, "excel_delete_table_row", {**table, "row_index": 2})
            await action(
                live_context,
                "excel_apply_filter",
                {**table, "column_index": 0, "filter_criteria": {"filterOn": "values", "values": ["Gift A"]}},
            )
            await action(live_context, "excel_clear_filter", table)
            await action(
                live_context,
                "excel_sort_range",
                {**ws, "range": "A1:B3", "sort_fields": [{"column_index": 1, "ascending": True}], "has_headers": True},
            )
            await action(
                live_context,
                "excel_format_range",
                {**ws, "range": "A1:B1", "format": {"font": {"bold": True}, "fill": {"color": "#FFFF00"}}},
            )
            final = await action(live_context, "excel_read_range", {**ws, "range": "A1:B3"})
            assert final["values"] == [["Name", "Quantity"], ["Gift A", 1], ["Gift Updated", 9]]
        finally:
            # Excel's implicit coauthoring locks can outlive the last request.
            for file in files:
                async with http.delete(
                    f"{GRAPH}/drives/{drive_id}/items/{file['id']}", headers={"Prefer": "bypass-shared-lock"}
                ):
                    pass
            async with http.delete(f"{GRAPH}/drives/{drive_id}/items/{folder['id']}"):
                pass
