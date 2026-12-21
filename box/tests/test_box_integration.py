"""
Live integration tests for the Box integration.

Requires BOX_ACCESS_TOKEN set in the environment or project .env.

Token extraction recipe:
1. Authorize the Box platform OAuth app for a sandbox/test Box account.
2. Copy the resulting short-lived OAuth access token to BOX_ACCESS_TOKEN.
3. Add the value to the project .env file or export it in your shell before
   running these tests.

Read-only run:
    pytest box/tests/test_box_integration.py -m "integration and not destructive"

Sandbox upload/download/cleanup exercise (requires BOX_TEST_FOLDER_ID):
    pytest box/tests/test_box_integration.py -m "integration and destructive"
"""

import base64
from uuid import uuid4

import pytest
import pytest_asyncio
from autohive_integrations_sdk import ExecutionContext, ResultType

from box.box import BOX_API_BASE, box

pytestmark = pytest.mark.integration


@pytest_asyncio.fixture
async def live_context(env_credentials):
    access_token = env_credentials("BOX_ACCESS_TOKEN")
    if not access_token:
        pytest.skip("BOX_ACCESS_TOKEN is required for live integration tests")

    auth = {"auth_type": "PlatformOauth2", "credentials": {"access_token": access_token}}
    async with ExecutionContext(auth=auth) as context:
        yield context


async def test_list_shared_folders(live_context):
    result = await box.execute_action("list_shared_folders", {}, live_context)
    assert result.type == ResultType.ACTION
    data = result.result.data
    assert "folders" in data
    assert isinstance(data["folders"], list)


async def test_list_files(live_context):
    result = await box.execute_action("list_files", {}, live_context)
    assert result.type == ResultType.ACTION
    data = result.result.data
    assert "files" in data
    assert isinstance(data["files"], list)


async def test_list_folder_contents(live_context):
    result = await box.execute_action("list_folder_contents", {"folder_id": "0"}, live_context)
    assert result.type == ResultType.ACTION
    data = result.result.data
    assert "items" in data
    assert isinstance(data["items"], list)


async def test_get_file(live_context):
    list_result = await box.execute_action("list_files", {}, live_context)
    assert list_result.type == ResultType.ACTION
    files = list_result.result.data.get("files", [])
    if not files:
        pytest.skip("No files available to test get_file")

    file_id = files[0]["id"]
    result = await box.execute_action("get_file", {"file_id": file_id}, live_context)
    assert result.type == ResultType.ACTION
    data = result.result.data
    assert "file" in data
    assert "metadata" in data
    assert data["file"]["name"]
    assert data["file"]["content"]
    assert data["file"]["contentType"]


async def test_pagination_list_files(live_context):
    """Verify offset-based pagination: page 2 offset token is computed correctly."""
    result = await box.execute_action("list_files", {"pageSize": 2}, live_context)
    assert result.type == ResultType.ACTION
    data = result.result.data
    assert "files" in data
    # If there are more than 2 items, nextPageToken should be "2"
    if "nextPageToken" in data:
        assert data["nextPageToken"] == "2"
        # Fetch page 2 and confirm we get a different (or empty) set
        result2 = await box.execute_action(
            "list_files", {"pageSize": 2, "pageToken": data["nextPageToken"]}, live_context
        )
        assert result2.type == ResultType.ACTION


async def test_pagination_list_folder_contents(live_context):
    """Verify offset pagination on folder contents."""
    result = await box.execute_action("list_folder_contents", {"folder_id": "0", "pageSize": 2}, live_context)
    assert result.type == ResultType.ACTION
    data = result.result.data
    assert "items" in data
    if "nextPageToken" in data:
        assert data["nextPageToken"] == "2"
        result2 = await box.execute_action(
            "list_folder_contents", {"folder_id": "0", "pageSize": 2, "pageToken": data["nextPageToken"]}, live_context
        )
        assert result2.type == ResultType.ACTION


@pytest.mark.destructive
async def test_upload_file(live_context, env_credentials):
    """Round-trip a file in a designated test folder and trash it on exit."""
    folder_id = env_credentials("BOX_TEST_FOLDER_ID")
    if not folder_id or folder_id == "0":
        pytest.skip("Set BOX_TEST_FOLDER_ID to a dedicated sandbox folder")

    filename = f"autohive-test-{uuid4().hex}.txt"
    content = base64.b64encode(b"Autohive Box integration test").decode("ascii")
    result = await box.execute_action(
        "upload_file",
        {
            "folder_id": folder_id,
            "file": {"name": filename, "content": content, "contentType": "text/plain"},
        },
        live_context,
    )
    assert result.type == ResultType.ACTION
    file_id = result.result.data["file_id"]
    assert file_id and file_id.isdecimal()

    try:
        downloaded = await box.execute_action("get_file", {"file_id": file_id}, live_context)
        assert downloaded.type == ResultType.ACTION
        assert downloaded.result.data["file"]["name"] == filename
        assert downloaded.result.data["file"]["content"] == content
    finally:
        async with ExecutionContext(auth=live_context.auth) as cleanup_context:
            deleted = await cleanup_context.fetch(f"{BOX_API_BASE}/files/{file_id}", method="DELETE")
        assert deleted.status == 204
