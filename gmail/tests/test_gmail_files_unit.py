"""Attachment regressions through the real SDK 3 file serializer; Google is mocked."""

import base64
from unittest.mock import MagicMock, patch

import pytest
from aiohttp import web
from autohive_integrations_sdk import ExecutionContext, ResultType

from gmail.gmail import gmail
from gmail.tests.test_gmail_unit import _sample_message

pytestmark = pytest.mark.unit


def attachment_service(data):
    service = MagicMock()
    message = _sample_message()
    message["payload"]["parts"] = [
        {
            "filename": "report.bin",
            "mimeType": "application/octet-stream",
            "body": {"attachmentId": "a1", "size": len(data)},
        }
    ]
    service.users().messages().get().execute.return_value = message
    service.users().drafts().get().execute.return_value = {"id": "d1", "message": message}
    service.users().messages().attachments().get().execute.return_value = {
        "data": base64.urlsafe_b64encode(data).decode().rstrip("=")
    }
    return service


@pytest.mark.parametrize(
    "action,inputs",
    [
        ("read_email", {"user_id": "me", "email_id": "m1"}),
        ("get_draft", {"draft_id": "d1"}),
    ],
)
@pytest.mark.parametrize("large", [False, True])
async def test_attachment_bytes_survive_sdk_transport(action, inputs, large):
    data = b"attachment\x00\xff" * (1_000_000 if large else 1)
    received = []

    async def upload(request):
        assert "Authorization" not in request.headers
        reader = await request.multipart()
        fields = {}
        async for part in reader:
            if part.name == "file":
                content = bytearray()
                while chunk := await part.read_chunk():
                    content.extend(chunk)
                received.append(bytes(content))
            else:
                fields[part.name] = await part.text()
        assert fields["key"].startswith("test-output/")
        return web.Response(status=204)

    app = web.Application()
    app.router.add_post("/upload", upload)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = runner.addresses[0][1]
    transport = {"upload": {"url": f"http://127.0.0.1:{port}/upload", "fields": {"key": "test-output/${filename}"}}}
    try:
        async with ExecutionContext(
            auth={"auth_type": "PlatformOauth2", "credentials": {"access_token": "offline-placeholder"}},  # nosec B105
            file_transport=transport,
        ) as context:
            with patch("gmail.gmail.build", return_value=attachment_service(data)):
                result = await gmail.execute_action(action, inputs, context)
        assert result.type == ResultType.ACTION
        file = result.result.data["files"][0]
        assert file["name"] == "report.bin"
        assert file["contentType"] == "application/octet-stream"
        if large:
            assert "content" not in file
            assert file["key"].startswith("test-output/")
            assert file["sizeBytes"] == len(data)
            assert received == [data]
        else:
            assert base64.b64decode(file["content"]) == data
            assert received == []
    finally:
        await runner.cleanup()


async def test_large_attachment_without_platform_grant_returns_error():
    async with ExecutionContext(auth={}) as context:
        with patch("gmail.gmail.build", return_value=attachment_service(b"x" * (4 * 1024 * 1024))):
            result = await gmail.execute_action("get_draft", {"draft_id": "d1"}, context)
    assert result.type == ResultType.ACTION_ERROR
    assert "no upload grant" in result.result.message
