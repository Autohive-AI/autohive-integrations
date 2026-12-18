"""
End-to-end integration tests for the Canva integration.

These tests call the real Canva Connect API and require a valid OAuth access
token set in the CANVA_ACCESS_TOKEN environment variable (the token must carry
the scopes declared in config.json).

Run read-only tests:
    pytest canva/tests/test_canva_integration.py -m "integration and not destructive"

Run destructive tests (creates/updates/deletes real resources in the account):
    pytest canva/tests/test_canva_integration.py -m "integration and destructive"

Never runs in CI — the default pytest marker filter (-m unit) excludes these.
"""

import os
import asyncio
import base64
from uuid import uuid4
import sys

import pytest
import pytest_asyncio
from autohive_integrations_sdk import ExecutionContext, ResultType

_parent = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, _parent)

import canva.canva as canva_mod  # noqa: E402

canva_integration = canva_mod.canva

# Read-only fixtures verified on the Canva test account. Environment values override
# these defaults for other accounts. Never store OAuth tokens or expiring job IDs here.
TEST_RESOURCE_DEFAULTS = {
    "CANVA_TEST_FOLDER_ID": "root",
    "CANVA_TEST_ASSET_ID": "MAHHux5pAzc",  # Auckland skyline image; metadata reads only.
}

pytestmark = pytest.mark.integration

# A tiny 1x1 red-pixel PNG for upload/asset lifecycle tests.
PNG_B64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFBQIAX8jx0gAAAABJRU5ErkJggg=="


@pytest_asyncio.fixture
async def live_context(env_credentials):
    access_token = env_credentials("CANVA_ACCESS_TOKEN")
    if not access_token:
        pytest.skip("CANVA_ACCESS_TOKEN not set — skipping integration tests")
    auth = {"auth_type": "PlatformOauth2", "credentials": {"access_token": access_token}}
    async with ExecutionContext(auth=auth) as context:
        yield context


# =============================================================================
# CONNECTED ACCOUNT
# =============================================================================


class TestConnectedAccount:
    async def test_get_account_info(self, live_context):
        result = await canva_mod.CanvaConnectedAccountHandler().get_account_info(live_context)
        assert result.username is not None
        assert result.user_id is not None


# =============================================================================
# READ-ONLY ACTIONS
# =============================================================================


class TestGetUserCapabilities:
    async def test_returns_capabilities(self, live_context):
        result = await canva_integration.execute_action("get_user_capabilities", {}, live_context)
        assert result.type == ResultType.ACTION
        assert isinstance(result.result.data["capabilities"], list)


class TestListDesigns:
    async def test_returns_designs_list(self, live_context):
        result = await canva_integration.execute_action("list_designs", {}, live_context)
        assert result.type == ResultType.ACTION
        assert isinstance(result.result.data["designs"], list)

    async def test_sort_by_forwarded(self, live_context):
        result = await canva_integration.execute_action(
            "list_designs", {"sort_by": "modified_descending"}, live_context
        )
        assert result.type == ResultType.ACTION
        assert isinstance(result.result.data["designs"], list)

    async def test_get_existing_design(self, live_context):
        list_result = await canva_integration.execute_action("list_designs", {}, live_context)
        assert list_result.type == ResultType.ACTION
        designs = list_result.result.data["designs"]
        if not designs:
            pytest.skip("No designs on this account")
        design_id = designs[0]["id"]
        result = await canva_integration.execute_action("get_design", {"design_id": design_id}, live_context)
        assert result.type == ResultType.ACTION
        assert result.result.data["design"]["id"] == design_id


# =============================================================================
# DESTRUCTIVE — design lifecycle (create → get → export → poll status)
# =============================================================================


@pytest.mark.destructive
class TestDesignLifecycle:
    async def test_create_get_export(self, live_context):
        create_result = await canva_integration.execute_action(
            "create_design",
            {"preset_type": "presentation", "title": f"Integration Test Deck {uuid4().hex[:8]}"},
            live_context,
        )
        assert create_result.type == ResultType.ACTION
        design_id = create_result.result.data["design"]["id"]
        assert design_id

        get_result = await canva_integration.execute_action("get_design", {"design_id": design_id}, live_context)
        assert get_result.type == ResultType.ACTION
        assert get_result.result.data["design"]["id"] == design_id

        export_result = await canva_integration.execute_action(
            "export_design", {"design_id": design_id, "format": "pdf"}, live_context
        )
        assert export_result.type == ResultType.ACTION
        export_job_id = export_result.result.data.get("job_id")
        assert export_job_id

        completed = await poll_job(live_context, "get_export_status", {"export_id": export_job_id})
        assert completed["urls"]


# =============================================================================
# DESTRUCTIVE — folder lifecycle (create → get → list → update → delete)
# =============================================================================


@pytest.mark.destructive
class TestFolderLifecycle:
    async def test_full_lifecycle(self, live_context):
        create_result = await canva_integration.execute_action(
            "create_folder", {"name": f"Integration Test Folder {uuid4().hex[:8]}"}, live_context
        )
        assert create_result.type == ResultType.ACTION
        folder_id = create_result.result.data["folder"]["id"]
        assert folder_id

        try:
            get_result = await canva_integration.execute_action("get_folder", {"folder_id": folder_id}, live_context)
            assert get_result.type == ResultType.ACTION
            assert get_result.result.data["folder"]["id"] == folder_id

            list_result = await canva_integration.execute_action(
                "list_folder_items", {"folder_id": folder_id}, live_context
            )
            assert list_result.type == ResultType.ACTION
            assert isinstance(list_result.result.data["items"], list)

            update_result = await canva_integration.execute_action(
                "update_folder", {"folder_id": folder_id, "name": "Integration Test Folder (renamed)"}, live_context
            )
            assert update_result.type == ResultType.ACTION
        finally:
            delete_result = await canva_integration.execute_action(
                "delete_folder", {"folder_id": folder_id}, live_context
            )
            assert delete_result.type == ResultType.ACTION


# =============================================================================
# DESTRUCTIVE — asset lifecycle (upload → poll → get → update → delete)
# =============================================================================


@pytest.mark.destructive
class TestAssetLifecycle:
    async def test_full_lifecycle(self, live_context):
        upload_result = await canva_integration.execute_action(
            "upload_asset",
            {"file": {"content": PNG_B64, "name": "integration_test.png", "contentType": "image/png"}},
            live_context,
        )
        assert upload_result.type == ResultType.ACTION
        job_id = upload_result.result.data.get("job_id")
        assert job_id

        # Poll until the upload job completes (asset_id appears on success).
        asset_id = None
        for _ in range(10):
            status_result = await canva_integration.execute_action(
                "get_asset_upload_status", {"job_id": job_id}, live_context
            )
            assert status_result.type == ResultType.ACTION
            asset = status_result.result.data.get("asset")
            if asset and asset.get("id"):
                asset_id = asset["id"]
                break
            assert status_result.result.data.get("status") != "failed", "Asset upload failed"
            await asyncio.sleep(2)

        if not asset_id:
            pytest.fail("Asset upload did not finish in time")

        try:
            get_result = await canva_integration.execute_action("get_asset", {"asset_id": asset_id}, live_context)
            assert get_result.type == ResultType.ACTION
            assert get_result.result.data["asset"]["id"] == asset_id

            update_result = await canva_integration.execute_action(
                "update_asset", {"asset_id": asset_id, "tags": ["integration-test"]}, live_context
            )
            assert update_result.type == ResultType.ACTION
        finally:
            delete_result = await canva_integration.execute_action("delete_asset", {"asset_id": asset_id}, live_context)
            assert delete_result.type == ResultType.ACTION


async def execute(context, action, inputs):
    result = await canva_integration.execute_action(action, inputs, context)
    assert result.type == ResultType.ACTION, f"{action} failed with {result.type}"
    return result.result.data


async def poll_job(context, action, inputs):
    """Bounded polling: pending jobs time out as failures, not successful skips."""
    for attempt in range(30):
        data = await execute(context, action, inputs)
        assert data["status"] != "failed", f"{action} reported a failed job"
        if data["status"] == "success":
            return data
        assert data["status"] == "in_progress"
        if attempt < 29:
            await asyncio.sleep(2)
    pytest.fail(f"{action} did not complete within the polling budget")


def require_resource(env_credentials, name):
    value = env_credentials(name) or TEST_RESOURCE_DEFAULTS.get(name)
    if not value:
        pytest.skip(f"{name} not set — supply a dedicated test resource")
    return value


class TestReadOnlyResources:
    async def test_user_profile(self, live_context):
        data = await execute(live_context, "get_user_profile", {})
        assert isinstance(data["profile"], dict)
        if "display_name" in data["profile"]:
            assert isinstance(data["profile"]["display_name"], str)

    async def test_get_folder(self, live_context, env_credentials):
        folder_id = require_resource(env_credentials, "CANVA_TEST_FOLDER_ID")
        data = await execute(live_context, "get_folder", {"folder_id": folder_id})
        assert data["folder"]["id"] == folder_id

    async def test_list_folder_items(self, live_context, env_credentials):
        folder_id = require_resource(env_credentials, "CANVA_TEST_FOLDER_ID")
        data = await execute(live_context, "list_folder_items", {"folder_id": folder_id})
        assert isinstance(data["items"], list)

    async def test_get_asset(self, live_context, env_credentials):
        asset_id = require_resource(env_credentials, "CANVA_TEST_ASSET_ID")
        data = await execute(live_context, "get_asset", {"asset_id": asset_id})
        assert data["asset"]["id"] == asset_id

    async def test_template_fields(self, live_context, env_credentials):
        template_id = require_resource(env_credentials, "CANVA_TEST_BRAND_TEMPLATE_ID")
        data = await execute(live_context, "get_brand_template_dataset", {"brand_template_id": template_id})
        assert isinstance(data["dataset"], dict)
        for field in data["dataset"].values():
            assert isinstance(field["type"], str)

    async def test_design_pagination(self, live_context):
        first = await execute(live_context, "list_designs", {})
        if not first.get("continuation"):
            pytest.skip("Account has no second design page")
        second = await execute(live_context, "list_designs", {"continuation": first["continuation"]})
        assert isinstance(second["designs"], list)
        assert {item["id"] for item in first["designs"]}.isdisjoint(item["id"] for item in second["designs"])

    async def test_folder_pagination(self, live_context, env_credentials):
        folder_id = require_resource(env_credentials, "CANVA_TEST_FOLDER_ID")
        first = await execute(live_context, "list_folder_items", {"folder_id": folder_id})
        if not first.get("continuation"):
            pytest.skip("Test folder has no second page")
        second = await execute(
            live_context, "list_folder_items", {"folder_id": folder_id, "continuation": first["continuation"]}
        )
        assert isinstance(second["items"], list)

    @pytest.mark.parametrize(
        "action,key,variable",
        [
            ("get_asset_upload_status", "job_id", "CANVA_TEST_ASSET_UPLOAD_JOB_ID"),
            ("get_export_status", "export_id", "CANVA_TEST_EXPORT_JOB_ID"),
            ("get_design_import_status", "job_id", "CANVA_TEST_IMPORT_JOB_ID"),
            ("get_url_import_status", "job_id", "CANVA_TEST_URL_IMPORT_JOB_ID"),
            ("get_design_autofill_status", "job_id", "CANVA_TEST_AUTOFILL_JOB_ID"),
        ],
    )
    async def test_existing_job_status(self, live_context, env_credentials, action, key, variable):
        job_id = require_resource(env_credentials, variable)
        data = await execute(live_context, action, {key: job_id})
        assert data["status"] in {"in_progress", "success"}, f"{action} failed; use a known successful job fixture"


@pytest.mark.destructive
class TestTemplateJpegWorkflow:
    @pytest.mark.parametrize("with_image", [False, True], ids=["text", "text-and-image"])
    async def test_autofill_then_export_jpeg(self, live_context, env_credentials, with_image):
        template_id = require_resource(env_credentials, "CANVA_TEST_BRAND_TEMPLATE_ID")
        text_field = require_resource(env_credentials, "CANVA_TEST_TEXT_FIELD")
        image_field = require_resource(env_credentials, "CANVA_TEST_IMAGE_FIELD") if with_image else None
        image_id = require_resource(env_credentials, "CANVA_TEST_ASSET_ID") if with_image else None
        dataset = (await execute(live_context, "get_brand_template_dataset", {"brand_template_id": template_id}))[
            "dataset"
        ]
        assert dataset.get(text_field, {}).get("type") == "text", "Configured text field is absent or has changed type"
        fields = {text_field: {"type": "text", "text": f"Autohive test {uuid4().hex[:8]}"}}
        if with_image:
            assert dataset.get(image_field, {}).get("type") == "image"
            fields[image_field] = {"type": "image", "asset_id": image_id}
        job = await execute(
            live_context,
            "autofill_brand_template",
            {"brand_template_id": template_id, "data": fields, "title": f"Autohive autofill test {uuid4().hex[:8]}"},
        )
        if job["status"] != "success":
            job = await poll_job(live_context, "get_design_autofill_status", {"job_id": job["job_id"]})
        design_id = job["design"]["id"]
        design = await execute(live_context, "get_design", {"design_id": design_id})
        assert design["design"]["id"] == design_id
        exported = await execute(live_context, "export_design", {"design_id": design_id, "format": "jpg", "pages": [1]})
        completed = await poll_job(live_context, "get_export_status", {"export_id": exported["job_id"]})
        assert completed["urls"]
        # Use a separate unauthenticated session: never send Canva OAuth to signed download URLs.
        import aiohttp

        async with aiohttp.ClientSession() as session:
            async with session.get(completed["urls"][0]) as download:
                assert download.status == 200
                assert (await download.content.readexactly(3)) == b"\xff\xd8\xff", "Export is not a JPEG"
        # Canva exposes no design-delete action. Remove generated test designs manually.


@pytest.mark.destructive
class TestImportAndMove:
    async def test_import_pdf(self, live_context, env_credentials):
        from pathlib import Path

        fixture_path = require_resource(env_credentials, "CANVA_TEST_IMPORT_FILE")
        content = Path(fixture_path).read_bytes()
        assert content.startswith(b"%PDF-"), "Use a small, non-sensitive PDF fixture"
        job = await execute(
            live_context,
            "import_design",
            {
                "file": {
                    "content": base64.b64encode(content).decode("ascii"),
                    "name": f"Autohive import {uuid4().hex[:8]}.pdf",
                    "contentType": "application/pdf",
                }
            },
        )
        completed = await poll_job(live_context, "get_design_import_status", {"job_id": job["job_id"]})
        assert completed["designs"]
        for design in completed["designs"]:
            assert design["id"]

    async def test_import_public_url(self, live_context, env_credentials):
        url = require_resource(env_credentials, "CANVA_TEST_IMPORT_URL")
        job = await execute(
            live_context, "import_design_from_url", {"url": url, "title": f"Autohive URL import {uuid4().hex[:8]}"}
        )
        completed = await poll_job(live_context, "get_url_import_status", {"job_id": job["job_id"]})
        assert completed["designs"]
        for design in completed["designs"]:
            assert design["id"]

    async def test_move_new_folder(self, live_context):
        # Move only folders owned by this test; never relocate an existing user item.
        parent = await execute(live_context, "create_folder", {"name": f"Autohive parent {uuid4().hex[:8]}"})
        parent_id = parent["folder"]["id"]
        child_id = None
        moved = False
        try:
            child = await execute(live_context, "create_folder", {"name": f"Autohive child {uuid4().hex[:8]}"})
            child_id = child["folder"]["id"]
            await execute(
                live_context, "move_item_to_folder", {"item_id": child_id, "destination_folder_id": parent_id}
            )
            moved = True
            items = (await execute(live_context, "list_folder_items", {"folder_id": parent_id}))["items"]
            assert any(item.get("folder", {}).get("id") == child_id for item in items)
        finally:
            try:
                if child_id:
                    if moved:
                        await execute(
                            live_context, "move_item_to_folder", {"item_id": child_id, "destination_folder_id": "root"}
                        )
                    await execute(live_context, "delete_folder", {"folder_id": child_id})
            finally:
                await execute(live_context, "delete_folder", {"folder_id": parent_id})
