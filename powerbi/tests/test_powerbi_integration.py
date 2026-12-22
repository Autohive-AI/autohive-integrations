"""Live tests for Power BI with real SDK HTTP transport.

Authorize the Power BI platform OAuth app against a dedicated test tenant.
Export its short-lived token as POWERBI_ACCESS_TOKEN or add it to root .env.
Read-only smoke: pytest powerbi/tests/test_powerbi_integration.py -m "integration and not destructive"
Sandbox only: pytest powerbi/tests/test_powerbi_integration.py -m "integration and destructive"
"""

from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from autohive_integrations_sdk import ExecutionContext, ResultType

from powerbi.powerbi import POWERBI_API_BASE, powerbi

pytestmark = pytest.mark.integration


@pytest_asyncio.fixture
async def live_context(env_credentials):
    access_token = env_credentials("POWERBI_ACCESS_TOKEN")
    if not access_token:
        pytest.skip("POWERBI_ACCESS_TOKEN is required for live Power BI tests")
    auth = {"auth_type": "PlatformOauth2", "credentials": {"access_token": access_token}}
    async with ExecutionContext(auth=auth) as context:
        yield context


@pytest.fixture
def sandbox_workspace(env_credentials):
    workspace_id = env_credentials("POWERBI_TEST_WORKSPACE_ID")
    if not workspace_id:
        pytest.skip("Set POWERBI_TEST_WORKSPACE_ID to a dedicated sandbox workspace")
    return str(UUID(workspace_id))


def sandbox_item(env_credentials, variable):
    item_id = env_credentials(variable)
    if not item_id:
        pytest.skip(f"Set {variable} to a dedicated sandbox resource")
    return str(UUID(item_id))


async def _first_workspace_id(live_context):
    result = await powerbi.execute_action("list_workspaces", {"top": 5}, live_context)
    assert result.type == ResultType.ACTION, result.result

    workspaces = result.result.data["workspaces"]
    if not workspaces:
        pytest.skip("No Power BI workspaces available for workspace-scoped tests")
    return workspaces[0]["id"]


async def _first_dataset_id(live_context):
    result = await powerbi.execute_action("list_datasets", {}, live_context)
    assert result.type == ResultType.ACTION, result.result

    datasets = result.result.data["datasets"]
    if not datasets:
        pytest.skip("No Power BI datasets available for query tests")
    return datasets[0]["id"]


async def test_list_workspaces_returns_workspaces(live_context):
    result = await powerbi.execute_action("list_workspaces", {"top": 5}, live_context)

    assert result.type == ResultType.ACTION
    assert isinstance(result.result.data["workspaces"], list)


async def test_list_datasets_returns_datasets(live_context):
    result = await powerbi.execute_action("list_datasets", {}, live_context)

    assert result.type == ResultType.ACTION
    assert isinstance(result.result.data["datasets"], list)


async def test_list_reports_returns_reports(live_context):
    result = await powerbi.execute_action("list_reports", {}, live_context)

    assert result.type == ResultType.ACTION
    assert isinstance(result.result.data["reports"], list)


async def test_list_dashboards_returns_dashboards(live_context):
    result = await powerbi.execute_action("list_dashboards", {}, live_context)

    assert result.type == ResultType.ACTION
    assert isinstance(result.result.data["dashboards"], list)


async def test_execute_queries_returns_results(live_context):
    dataset_id = await _first_dataset_id(live_context)

    result = await powerbi.execute_action(
        "execute_queries",
        {"dataset_id": dataset_id, "queries": [{"query": 'EVALUATE ROW("AutohiveIntegrationTest", 1)'}]},
        live_context,
    )

    assert result.type == ResultType.ACTION
    assert result.result.data["results"][0]["tables"][0]["rows"] == [{"[AutohiveIntegrationTest]": 1}]


async def test_get_workspace_returns_workspace_shape(live_context):
    workspace_id = await _first_workspace_id(live_context)

    result = await powerbi.execute_action("get_workspace", {"workspace_id": workspace_id}, live_context)

    assert result.type == ResultType.ACTION
    assert result.result.data["workspace"]["id"] == workspace_id


@pytest.mark.destructive
async def test_refresh_dataset(live_context, env_credentials, sandbox_workspace):
    dataset_id = sandbox_item(env_credentials, "POWERBI_TEST_DATASET_ID")
    result = await powerbi.execute_action(
        "refresh_dataset",
        {"workspace_id": sandbox_workspace, "dataset_id": dataset_id},
        live_context,
    )
    assert result.type == ResultType.ACTION, result.result
    assert result.result.data["message"]


@pytest.mark.destructive
async def test_clone_report(live_context, env_credentials, sandbox_workspace):
    report_id = sandbox_item(env_credentials, "POWERBI_TEST_REPORT_ID")
    name = f"autohive-test-{uuid4().hex}"
    result = await powerbi.execute_action(
        "clone_report",
        {"workspace_id": sandbox_workspace, "report_id": report_id, "name": name},
        live_context,
    )
    assert result.type == ResultType.ACTION, result.result
    cloned_id = str(UUID(result.result.data["id"]))
    assert cloned_id != report_id
    try:
        assert result.result.data["name"] == name
    finally:
        response = await live_context.fetch(
            f"{POWERBI_API_BASE}/groups/{sandbox_workspace}/reports/{cloned_id}", method="DELETE"
        )
        assert response.status == 200


@pytest.mark.destructive
async def test_export_report(live_context, env_credentials, sandbox_workspace):
    report_id = sandbox_item(env_credentials, "POWERBI_TEST_REPORT_ID")
    result = await powerbi.execute_action(
        "export_report",
        {"workspace_id": sandbox_workspace, "report_id": report_id, "format": "PDF"},
        live_context,
    )
    assert result.type == ResultType.ACTION, result.result
    assert result.result.data["export_id"]
