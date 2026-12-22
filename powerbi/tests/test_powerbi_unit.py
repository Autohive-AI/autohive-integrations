import base64
from unittest.mock import AsyncMock, MagicMock, call
from urllib.parse import unquote

from aiohttp import web
from aiohttp.test_utils import TestServer
import pytest
from autohive_integrations_sdk import ExecutionContext, FetchResponse
from autohive_integrations_sdk.integration import ResultType

import powerbi.powerbi as powerbi_module

powerbi = powerbi_module.powerbi

pytestmark = pytest.mark.unit


@pytest.fixture
def mock_context():
    context = MagicMock()
    context.fetch = AsyncMock()
    context.config = {"max_retries": 3}
    return context


def make_file(content=b"test report bytes", name="Sales.pbix", content_type="application/octet-stream"):
    return {
        "content": base64.b64encode(content).decode("ascii"),
        "name": name,
        "contentType": content_type,
    }


@pytest.mark.parametrize(
    ("action_name", "inputs"),
    [
        ("list_workspaces", {}),
        ("get_workspace", {"workspace_id": "workspace-1"}),
        ("list_datasets", {}),
        ("get_dataset", {"dataset_id": "dataset-1"}),
        ("refresh_dataset", {"dataset_id": "dataset-1"}),
        ("get_refresh_history", {"dataset_id": "dataset-1"}),
        ("list_reports", {}),
        ("get_report", {"report_id": "report-1"}),
        ("get_report_datasources", {"report_id": "report-1"}),
        ("clone_report", {"report_id": "report-1", "name": "Report copy"}),
        ("export_report", {"report_id": "report-1"}),
        ("get_export_status", {"report_id": "report-1", "export_id": "export-1"}),
        ("list_dashboards", {}),
        ("get_dashboard", {"dashboard_id": "dashboard-1"}),
        ("get_dashboard_tiles", {"dashboard_id": "dashboard-1"}),
        ("execute_queries", {"dataset_id": "dataset-1", "queries": [{"query": "EVALUATE ROW(1)"}]}),
    ],
)
@pytest.mark.asyncio
async def test_existing_actions_use_sdk_2_result_contract(mock_context, action_name, inputs):
    mock_context.fetch.return_value = FetchResponse(
        status=200,
        headers={"x-ms-request-id": "request-1"},
        data={
            "value": [],
            "id": "result-1",
            "name": "Test report",
            "webUrl": "https://app.powerbi.com/reports/result-1",
            "embedUrl": "https://app.powerbi.com/reportEmbed?reportId=result-1",
            "datasetId": "dataset-1",
            "status": "Running",
            "percentComplete": 25,
            "results": [{"tables": [{"rows": [{"[AutohiveIntegrationTest]": 1}]}]}],
        },
    )

    result = await powerbi.execute_action(action_name, inputs, mock_context)

    assert result.type == ResultType.ACTION
    if action_name == "execute_queries":
        assert result.result.data["results"][0]["tables"][0]["rows"] == [{"[AutohiveIntegrationTest]": 1}]


@pytest.mark.parametrize(
    ("action_name", "inputs", "status", "response_data", "expected_data"),
    [
        (
            "get_report_datasources",
            {"workspace_id": "workspace-1", "report_id": "report-1"},
            200,
            {"value": [{"datasourceType": "Sql", "connectionDetails": {"server": "example", "database": "sales"}}]},
            {
                "datasources": [
                    {"datasourceType": "Sql", "connectionDetails": {"server": "example", "database": "sales"}}
                ]
            },
        ),
        (
            "get_dashboard_tiles",
            {"workspace_id": "workspace-1", "dashboard_id": "dashboard-1"},
            200,
            {"value": [{"id": "tile-1", "embedUrl": "https://app.powerbi.com/tileEmbed"}]},
            {
                "tiles": [
                    {
                        "id": "tile-1",
                        "embedUrl": "https://app.powerbi.com/tileEmbed",
                        "datasetId": None,
                        "reportId": None,
                    }
                ]
            },
        ),
        (
            "refresh_dataset",
            {"workspace_id": "workspace-1", "dataset_id": "dataset-1"},
            202,
            None,
            {"message": "Dataset refresh initiated successfully"},
        ),
    ],
)
@pytest.mark.asyncio
async def test_actions_accept_responses_without_optional_fields(
    mock_context, action_name, inputs, status, response_data, expected_data
):
    mock_context.fetch.return_value = FetchResponse(status=status, headers={}, data=response_data)

    result = await powerbi.execute_action(action_name, inputs, mock_context)

    assert result.type == ResultType.ACTION
    assert result.result.data == expected_data


@pytest.mark.asyncio
async def test_import_powerbi_file_rejects_xlsx_before_upload(mock_context):
    result = await powerbi.execute_action(
        "import_powerbi_file",
        {"file": make_file(name="Data.xlsx")},
        mock_context,
    )

    assert result.type == ResultType.ACTION_ERROR
    assert "unsupported Power BI import file type '.xlsx'" in result.result.message
    mock_context.fetch.assert_not_awaited()


@pytest.mark.asyncio
async def test_import_powerbi_file_uploads_binary_multipart_to_workspace(monkeypatch):
    captured = {}

    async def receive_import(request):
        part = await (await request.multipart()).next()
        captured.update(
            query=dict(request.query),
            name=part.name,
            filename=unquote(part.filename),
            content_type=part.headers["Content-Type"],
            payload=bytes(await part.read()),
        )
        return web.json_response({"id": "import-1"}, status=202)

    app = web.Application()
    app.router.add_post("/groups/workspace-1/imports", receive_import)
    async with TestServer(app) as server:
        monkeypatch.setattr(powerbi_module, "POWERBI_API_BASE", str(server.make_url("/")).rstrip("/"))
        async with ExecutionContext(auth={}) as context:
            result = await powerbi.execute_action(
                "import_powerbi_file",
                {
                    "file": make_file(content=b"PK\x00\xffbinary", name="Quarterly Sales.pbix"),
                    "workspace_id": "workspace-1",
                    "display_name": "Quarterly Sales",
                    "name_conflict": "CreateOrOverwrite",
                    "skip_report": True,
                    "override_model_label": False,
                },
                context,
            )

    assert result.type == ResultType.ACTION
    assert result.result.data == {
        "import_id": "import-1",
        "import_state": "Publishing",
        "name": "Quarterly Sales.pbix",
        "reports": [],
        "datasets": [],
    }
    assert captured == {
        "query": {
            "datasetDisplayName": "Quarterly Sales.pbix",
            "nameConflict": "CreateOrOverwrite",
            "skipReport": "true",
            "overrideModelLabel": "false",
        },
        "name": "file",
        "filename": "Quarterly Sales.pbix",
        "content_type": "application/octet-stream",
        "payload": b"PK\x00\xffbinary",
    }


@pytest.mark.asyncio
async def test_import_powerbi_file_defaults_rdl_conflict_to_abort(mock_context):
    mock_context.fetch.return_value = FetchResponse(
        status=202, headers={}, data={"id": "import-rdl", "importState": "Publishing"}
    )

    result = await powerbi.execute_action(
        "import_powerbi_file",
        {"file": make_file(name="Invoice.rdl", content_type="application/xml")},
        mock_context,
    )

    assert result.type == ResultType.ACTION
    assert mock_context.fetch.await_args.kwargs["params"]["nameConflict"] == "Abort"
    assert mock_context.fetch.await_args.args[0].endswith("/imports")
    assert "/groups/" not in mock_context.fetch.await_args.args[0]


@pytest.mark.asyncio
async def test_import_powerbi_file_rejects_invalid_rdl_conflict_without_api_call(mock_context):
    result = await powerbi.execute_action(
        "import_powerbi_file",
        {
            "file": make_file(name="Invoice.rdl", content_type="application/xml"),
            "name_conflict": "Ignore",
        },
        mock_context,
    )

    assert result.type == ResultType.ACTION_ERROR
    assert "Abort or Overwrite" in result.result.message
    mock_context.fetch.assert_not_awaited()


@pytest.mark.asyncio
async def test_import_powerbi_file_rejects_non_model_json(mock_context):
    result = await powerbi.execute_action(
        "import_powerbi_file",
        {"file": make_file(name="report.json", content_type="application/json")},
        mock_context,
    )

    assert result.type == ResultType.ACTION_ERROR
    assert "model.json" in result.result.message
    mock_context.fetch.assert_not_awaited()


@pytest.mark.asyncio
async def test_import_powerbi_file_rejects_skip_report_for_non_pbix(mock_context):
    result = await powerbi.execute_action(
        "import_powerbi_file",
        {"file": make_file(name="Invoice.rdl"), "skip_report": True},
        mock_context,
    )

    assert result.type == ResultType.ACTION_ERROR
    assert "PBIX" in result.result.message
    mock_context.fetch.assert_not_awaited()


@pytest.mark.asyncio
async def test_import_powerbi_file_rejects_label_overrides_for_non_pbix(mock_context):
    result = await powerbi.execute_action(
        "import_powerbi_file",
        {"file": make_file(name="Invoice.rdl"), "override_report_label": True},
        mock_context,
    )

    assert result.type == ResultType.ACTION_ERROR
    assert "PBIX" in result.result.message
    mock_context.fetch.assert_not_awaited()


@pytest.mark.asyncio
async def test_import_powerbi_file_rejects_malformed_base64(mock_context):
    result = await powerbi.execute_action(
        "import_powerbi_file",
        {
            "file": {
                "content": "not valid base64!",
                "name": "Sales.pbix",
                "contentType": "application/octet-stream",
            }
        },
        mock_context,
    )

    assert result.type == ResultType.ACTION_ERROR
    assert "valid base64" in result.result.message
    mock_context.fetch.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_import_status_returns_created_reports_and_datasets(mock_context):
    mock_context.fetch.return_value = FetchResponse(
        status=200,
        headers={},
        data={
            "id": "import-1",
            "importState": "Succeeded",
            "name": "Quarterly Sales",
            "createdDateTime": "2026-09-01T00:00:00Z",
            "updatedDateTime": "2026-09-01T00:01:00Z",
            "reports": [{"id": "report-1", "name": "Quarterly Sales"}],
            "datasets": [{"id": "dataset-1", "name": "Quarterly Sales"}],
        },
    )

    result = await powerbi.execute_action(
        "get_import_status",
        {"import_id": "import-1", "workspace_id": "workspace-1"},
        mock_context,
    )

    assert result.type == ResultType.ACTION
    assert result.result.data["import_state"] == "Succeeded"
    assert result.result.data["reports"][0]["id"] == "report-1"
    assert result.result.data["datasets"][0]["id"] == "dataset-1"
    assert mock_context.fetch.await_args.args[0].endswith("/groups/workspace-1/imports/import-1")


@pytest.mark.parametrize("provider_error", ["Invalid package", {"code": "ImportFailed", "details": []}])
@pytest.mark.asyncio
async def test_get_import_status_preserves_provider_failure_details(mock_context, provider_error):
    mock_context.fetch.return_value = FetchResponse(
        status=200,
        headers={},
        data={
            "id": "import-1",
            "importState": "Failed",
            "name": "Quarterly Sales",
            "error": provider_error,
        },
    )

    result = await powerbi.execute_action("get_import_status", {"import_id": "import-1"}, mock_context)

    assert result.type == ResultType.ACTION
    assert result.result.data["import_state"] == "Failed"
    assert result.result.data["import_error"] == provider_error


@pytest.mark.asyncio
async def test_import_does_not_replay_after_response_is_lost(monkeypatch):
    attempts = 0

    async def accept_then_disconnect(request):
        nonlocal attempts
        await request.read()
        attempts += 1
        if attempts == 1:
            request.transport.abort()
        return web.json_response({"id": "import-1"}, status=202)

    app = web.Application()
    app.router.add_post("/imports", accept_then_disconnect)
    async with TestServer(app) as server:
        monkeypatch.setattr(powerbi_module, "POWERBI_API_BASE", str(server.make_url("/")).rstrip("/"))
        async with ExecutionContext(auth={}) as context:
            result = await powerbi.execute_action("import_powerbi_file", {"file": make_file()}, context)

    assert result.type == ResultType.ACTION_ERROR
    assert attempts == 1


@pytest.mark.asyncio
async def test_list_reports_accepts_paginated_report_without_dataset(mock_context):
    report = {
        "id": "report-1",
        "name": "Paginated report",
        "webUrl": "https://example.com/view",
        "embedUrl": "https://example.com/embed",
    }
    mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data={"value": [report]})

    result = await powerbi.execute_action("list_reports", {}, mock_context)

    assert result.type == ResultType.ACTION
    assert result.result.data["reports"] == [{**report, "datasetId": None}]


@pytest.mark.asyncio
async def test_refresh_history_accepts_in_progress_refresh_without_end_time(mock_context):
    refresh = {
        "refreshType": "ViaApi",
        "startTime": "2026-12-22T00:00:00Z",
        "status": "Unknown",
        "requestId": "refresh-1",
    }
    mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data={"value": [refresh]})

    result = await powerbi.execute_action("get_refresh_history", {"dataset_id": "dataset-1"}, mock_context)

    assert result.type == ResultType.ACTION
    assert result.result.data["refreshes"] == [{**refresh, "endTime": None}]


@pytest.mark.asyncio
async def test_refresh_report_posts_to_associated_workspace_dataset(mock_context):
    mock_context.fetch.side_effect = [
        FetchResponse(status=200, headers={}, data={"name": "Test report", "datasetId": "dataset-1"}),
        FetchResponse(status=202, headers={}, data=None),
    ]
    workspace_url = f"{powerbi_module.POWERBI_API_BASE}/groups/workspace-1"

    result = await powerbi.execute_action(
        "refresh_report", {"workspace_id": "workspace-1", "report_id": "report-1"}, mock_context
    )

    assert result.type == ResultType.ACTION
    assert result.result.data["dataset_id"] == "dataset-1"
    assert mock_context.fetch.await_args_list == [
        call(f"{workspace_url}/reports/report-1"),
        call(f"{workspace_url}/datasets/dataset-1/refreshes", method="POST", json={"notifyOption": "NoNotification"}),
    ]
