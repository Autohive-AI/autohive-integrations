import os
import sys
import importlib
import base64
import json

_parent = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
_deps = os.path.abspath(os.path.join(os.path.dirname(__file__), "../dependencies"))
sys.path.insert(0, _parent)
sys.path.insert(0, _deps)

import pytest  # noqa: E402
from unittest.mock import AsyncMock, MagicMock  # noqa: E402
from autohive_integrations_sdk import FetchResponse  # noqa: E402
from autohive_integrations_sdk.integration import ResultType  # noqa: E402

_spec = importlib.util.spec_from_file_location("front_mod", os.path.join(_parent, "front.py"))
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)

front = _mod.front  # the Integration instance
FrontDataParser = _mod.FrontDataParser

pytestmark = pytest.mark.unit

# ---- Sample Data ----

SAMPLE_MESSAGE = {
    "id": "msg_123",
    "type": "email",
    "is_inbound": True,
    "author": None,
    "subject": "Help needed",
    "body": "<p>Hello</p>",
    "created_at": 1700000000,
}


# ---- Fixtures ----


@pytest.fixture
def mock_context():
    ctx = MagicMock(name="ExecutionContext")
    ctx.fetch = AsyncMock(name="fetch")
    ctx.auth = {
        "auth_type": "PlatformOauth2",
        "credentials": {"access_token": "test_token"},  # nosec B105
    }
    return ctx


# ---- Helper Tests ----


class TestFrontDataParserMessage:
    def test_parse_message_required_fields(self):
        raw = {"id": "msg_1", "type": "email", "is_inbound": True, "author": None}
        result = FrontDataParser.parse_message(raw)
        assert result["id"] == "msg_1"
        assert result["type"] == "email"
        assert result["is_inbound"] is True
        assert result["author"] is None

    def test_parse_message_optional_fields(self):
        raw = {
            "id": "msg_1",
            "type": "email",
            "is_inbound": False,
            "author": {"id": "tea_1"},
            "subject": "Test",
            "body": "<p>Hello</p>",
            "recipients": [{"handle": "x@x.com", "role": "to"}],
            "created_at": 1700000000,
        }
        result = FrontDataParser.parse_message(raw)
        assert result["subject"] == "Test"
        assert result["body"] == "<p>Hello</p>"
        assert result["created_at"] == 1700000000
        assert len(result["recipients"]) == 1


# ---- Messages ----


class TestListConversationMessages:
    @pytest.mark.asyncio
    async def test_happy_path(self, mock_context):
        mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data={"_results": [SAMPLE_MESSAGE]})

        result = await front.execute_action("list_conversation_messages", {"conversation_id": "cnv_123"}, mock_context)

        assert len(result.result.data["messages"]) == 1
        assert result.result.data["messages"][0]["id"] == "msg_123"

    @pytest.mark.asyncio
    async def test_request_url_and_limit(self, mock_context):
        mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data={"_results": []})

        await front.execute_action(
            "list_conversation_messages",
            {"conversation_id": "cnv_123", "limit": 30},
            mock_context,
        )

        call_args = mock_context.fetch.call_args
        assert "conversations/cnv_123/messages" in call_args.args[0]
        assert call_args.kwargs["params"]["limit"] == 30

    @pytest.mark.asyncio
    async def test_limit_clamped_to_100(self, mock_context):
        mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data={"_results": []})

        await front.execute_action(
            "list_conversation_messages",
            {"conversation_id": "cnv_123", "limit": 200},
            mock_context,
        )

        assert mock_context.fetch.call_args.kwargs["params"]["limit"] == 100

    @pytest.mark.asyncio
    async def test_empty_results(self, mock_context):
        mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data={"_results": []})

        result = await front.execute_action("list_conversation_messages", {"conversation_id": "cnv_123"}, mock_context)

        assert result.result.data["messages"] == []

    @pytest.mark.asyncio
    async def test_exception_returns_action_error(self, mock_context):
        mock_context.fetch.side_effect = Exception("Timeout")

        result = await front.execute_action("list_conversation_messages", {"conversation_id": "cnv_123"}, mock_context)

        assert result.type == ResultType.ACTION_ERROR


@pytest.mark.parametrize("action", ["get_message", "list_conversation_messages"])
@pytest.mark.parametrize(
    "attachments",
    [
        "missing",
        None,
        [],
        [
            {
                "filename": "logo.png",
                "url": "https://api2.frontapp.com/download/fil_inline",
                "content_type": "image/png",
                "metadata": {"is_inline": True, "cid": "logo"},
            },
            {
                "filename": "invoice.pdf",
                "url": "https://api2.frontapp.com/download/fil_pdf",
                "content_type": "application/pdf",
                "metadata": {"is_inline": False},
            },
        ],
        [
            {
                "filename": "invoice.pdf",
                "url": "https://api2.frontapp.com/download/fil_invoice",
                "content_type": "application/pdf",
                "size": 24,
                "metadata": {"is_inline": False},
            },
            {
                "filename": "receipt.pdf",
                "url": "https://api2.frontapp.com/download/fil_receipt",
                "content_type": "application/pdf",
                "size": 24,
                "metadata": {"is_inline": False},
            },
        ],
    ],
)
async def test_message_attachment_metadata(mock_context, action, attachments):
    message = dict(SAMPLE_MESSAGE)
    if attachments != "missing":
        message["attachments"] = attachments
    is_list = action == "list_conversation_messages"
    mock_context.fetch.return_value = FetchResponse(
        status=200, headers={}, data={"_results": [message]} if is_list else message
    )
    inputs = {"conversation_id": "cnv_123"} if is_list else {"message_id": "msg_123"}

    result = await front.execute_action(action, inputs, mock_context)

    assert result.type == ResultType.ACTION
    data = result.result.data
    returned = data["messages"][0] if is_list else data["message"]
    assert returned["attachments"] == ([] if attachments == "missing" else attachments or [])
    # Check the advertised schema too; SDK validation allows extra output fields.
    with open(os.path.join(_parent, "config.json")) as config_file:
        output = json.load(config_file)["actions"][action]["output_schema"]["properties"]
    message_schema = output["messages"]["items"] if is_list else output["message"]
    assert "attachments" in message_schema["properties"]


class TestGetMessage:
    @pytest.mark.asyncio
    async def test_happy_path(self, mock_context):
        mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data=SAMPLE_MESSAGE)

        result = await front.execute_action("get_message", {"message_id": "msg_123"}, mock_context)

        assert result.result.data["message"]["id"] == "msg_123"
        assert result.result.data["message"]["type"] == "email"

    @pytest.mark.asyncio
    async def test_request_url(self, mock_context):
        mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data=SAMPLE_MESSAGE)

        await front.execute_action("get_message", {"message_id": "msg_123"}, mock_context)

        assert mock_context.fetch.call_args.args[0] == "https://api2.frontapp.com/messages/msg_123"

    @pytest.mark.asyncio
    async def test_api_error(self, mock_context):
        mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data={"error": "Message not found"})

        result = await front.execute_action("get_message", {"message_id": "msg_bad"}, mock_context)

        assert result.type == ResultType.ACTION_ERROR
        assert "Message not found" in result.result.message

    @pytest.mark.asyncio
    async def test_exception_returns_action_error(self, mock_context):
        mock_context.fetch.side_effect = Exception("Connection error")

        result = await front.execute_action("get_message", {"message_id": "msg_123"}, mock_context)

        assert result.type == ResultType.ACTION_ERROR
        assert "Connection error" in result.result.message

    @pytest.mark.asyncio
    async def test_response_has_message_key(self, mock_context):
        mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data=SAMPLE_MESSAGE)

        result = await front.execute_action("get_message", {"message_id": "msg_123"}, mock_context)

        assert "message" in result.result.data


class TestCreateMessage:
    @pytest.mark.asyncio
    async def test_happy_path(self, mock_context):
        mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data={"message_uid": "uid_new123"})

        result = await front.execute_action(
            "create_message",
            {"channel_id": "cha_123", "body": "Hello!", "to": ["user@example.com"]},
            mock_context,
        )

        assert result.result.data["message_uid"] == "uid_new123"

    @pytest.mark.asyncio
    async def test_request_url_and_method(self, mock_context):
        mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data={"message_uid": "uid_new123"})

        await front.execute_action(
            "create_message",
            {"channel_id": "cha_123", "body": "Hello!", "to": ["user@example.com"]},
            mock_context,
        )

        call_args = mock_context.fetch.call_args
        assert "channels/cha_123/messages" in call_args.args[0]
        assert call_args.kwargs["method"] == "POST"

    @pytest.mark.asyncio
    async def test_payload_includes_recipients(self, mock_context):
        mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data={"message_uid": "uid_new123"})

        await front.execute_action(
            "create_message",
            {
                "channel_id": "cha_123",
                "body": "Hello!",
                "to": ["user@example.com"],
                "cc": ["cc@example.com"],
                "subject": "Test",
            },
            mock_context,
        )

        payload = mock_context.fetch.call_args.kwargs["json"]
        assert payload["to"] == ["user@example.com"]
        assert payload["cc"] == ["cc@example.com"]
        assert payload["subject"] == "Test"

    @pytest.mark.asyncio
    async def test_api_error_in_body(self, mock_context):
        mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data={"error": "Channel not found"})

        result = await front.execute_action(
            "create_message",
            {"channel_id": "cha_bad", "body": "Hello!", "to": ["user@example.com"]},
            mock_context,
        )

        assert result.type == ResultType.ACTION_ERROR

    @pytest.mark.asyncio
    async def test_exception_returns_action_error(self, mock_context):
        mock_context.fetch.side_effect = Exception("Forbidden")

        result = await front.execute_action(
            "create_message",
            {"channel_id": "cha_123", "body": "Hello!", "to": ["user@example.com"]},
            mock_context,
        )

        assert result.type == ResultType.ACTION_ERROR
        assert "Forbidden" in result.result.message


class TestCreateMessageReply:
    @pytest.mark.asyncio
    async def test_happy_path(self, mock_context):
        mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data={"message_uid": "uid_abc123"})

        result = await front.execute_action(
            "create_message_reply",
            {"conversation_id": "cnv_123", "body": "Thanks for your message!"},
            mock_context,
        )

        assert result.result.data["message_uid"] == "uid_abc123"

    @pytest.mark.asyncio
    async def test_request_url_and_method(self, mock_context):
        mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data={"message_uid": "uid_abc123"})

        await front.execute_action(
            "create_message_reply",
            {"conversation_id": "cnv_123", "body": "Reply here"},
            mock_context,
        )

        call_args = mock_context.fetch.call_args
        assert "conversations/cnv_123/messages" in call_args.args[0]
        assert call_args.kwargs["method"] == "POST"

    @pytest.mark.asyncio
    async def test_optional_fields_in_payload(self, mock_context):
        mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data={"message_uid": "uid_abc123"})

        await front.execute_action(
            "create_message_reply",
            {
                "conversation_id": "cnv_123",
                "body": "Reply",
                "to": ["user@example.com"],
                "subject": "Re: Issue",
            },
            mock_context,
        )

        payload = mock_context.fetch.call_args.kwargs["json"]
        assert payload["to"] == ["user@example.com"]
        assert payload["subject"] == "Re: Issue"

    @pytest.mark.asyncio
    async def test_api_error(self, mock_context):
        mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data={"error": "Conversation archived"})

        result = await front.execute_action(
            "create_message_reply",
            {"conversation_id": "cnv_123", "body": "Reply"},
            mock_context,
        )

        assert result.type == ResultType.ACTION_ERROR
        assert "Conversation archived" in result.result.message

    @pytest.mark.asyncio
    async def test_exception_returns_action_error(self, mock_context):
        mock_context.fetch.side_effect = Exception("Connection refused")

        result = await front.execute_action(
            "create_message_reply",
            {"conversation_id": "cnv_123", "body": "Reply"},
            mock_context,
        )

        assert result.type == ResultType.ACTION_ERROR


class TestDownloadMessageAttachment:
    @pytest.mark.asyncio
    async def test_missing_auth_token_returns_error(self, mock_context):
        mock_context.auth = {"auth_type": "PlatformOauth2", "credentials": {}}

        result = await front.execute_action(
            "download_message_attachment",
            {"attachment_url": "https://api2.frontapp.com/attachments/att_123"},
            mock_context,
        )

        assert result.type == ResultType.ACTION_ERROR
        assert "No authentication token" in result.result.message

    @pytest.mark.asyncio
    async def test_exception_returns_action_error(self, mock_context, monkeypatch):
        session_factory = MagicMock(side_effect=RuntimeError("Connection failed"))
        monkeypatch.setattr(_mod.aiohttp, "ClientSession", session_factory)

        result = await front.execute_action(
            "download_message_attachment",
            {"attachment_url": "https://api2.frontapp.com/download/fil_123"},
            mock_context,
        )

        assert result.type == ResultType.ACTION_ERROR
        assert "Connection failed" in result.result.message

    @pytest.mark.asyncio
    async def test_get_message_then_download_each_pdf(self, mock_context, monkeypatch):
        files = {"invoice.pdf": b"%PDF-1.4\ninvoice\n%%EOF", "receipt.pdf": b"%PDF-1.4\nreceipt\n%%EOF"}
        attachments = [
            {
                "filename": name,
                "url": f"https://api2.frontapp.com/download/fil_{index}",
                "content_type": "application/pdf",
                "size": len(content),
                "metadata": {"is_inline": False},
            }
            for index, (name, content) in enumerate(files.items())
        ]
        mock_context.fetch.return_value = FetchResponse(
            status=200, headers={}, data={**SAMPLE_MESSAGE, "attachments": attachments}
        )
        session = MagicMock()
        session_factory = MagicMock()
        session_factory.return_value.__aenter__ = AsyncMock(return_value=session)
        session_factory.return_value.__aexit__ = AsyncMock(return_value=False)
        monkeypatch.setattr(_mod.aiohttp, "ClientSession", session_factory)

        message_result = await front.execute_action("get_message", {"message_id": "msg_123"}, mock_context)
        assert message_result.type == ResultType.ACTION
        for attachment in message_result.result.data["message"]["attachments"]:
            response = MagicMock(status=200)
            response.headers = {
                "content-type": "application/pdf",
                "content-disposition": f'attachment; filename="{attachment["filename"]}"',
            }
            response.read = AsyncMock(return_value=files[attachment["filename"]])
            session.get.return_value.__aenter__ = AsyncMock(return_value=response)
            session.get.return_value.__aexit__ = AsyncMock(return_value=False)

            downloaded = await front.execute_action(
                "download_message_attachment", {"attachment_url": attachment["url"]}, mock_context
            )

            assert downloaded.type == ResultType.ACTION
            file = downloaded.result.data["file"]
            assert file["name"] == attachment["filename"]
            assert file["contentType"] == "application/pdf"
            assert file["size"] == attachment["size"]
            assert base64.b64decode(file["content"]) == files[attachment["filename"]]
            session.get.assert_called_with(attachment["url"], headers={"Authorization": "Bearer test_token"})
        assert session.get.call_count == 2


@pytest.fixture
def attachment_response(monkeypatch):
    response = MagicMock(status=200)
    response.headers = {"content-type": "application/pdf"}
    response.read = AsyncMock(return_value=b"%PDF-1.4\n%%EOF")
    response.text = AsyncMock(return_value="Download denied")
    session = MagicMock()
    session.get.return_value.__aenter__ = AsyncMock(return_value=response)
    session.get.return_value.__aexit__ = AsyncMock(return_value=False)
    factory = MagicMock()
    factory.return_value.__aenter__ = AsyncMock(return_value=session)
    factory.return_value.__aexit__ = AsyncMock(return_value=False)
    monkeypatch.setattr(_mod.aiohttp, "ClientSession", factory)
    return response


@pytest.mark.parametrize("status", [401, 403, 404, 429, 500])
async def test_attachment_http_error(mock_context, attachment_response, status):
    attachment_response.status = status
    result = await front.execute_action(
        "download_message_attachment", {"attachment_url": "https://api2.frontapp.com/download/fil_123"}, mock_context
    )
    assert result.type == ResultType.ACTION_ERROR
    assert f"HTTP {status}" in result.result.message
    attachment_response.read.assert_not_awaited()


async def test_attachment_interrupted_download(mock_context, attachment_response):
    attachment_response.read.side_effect = TimeoutError("Download timed out")
    result = await front.execute_action(
        "download_message_attachment", {"attachment_url": "https://api2.frontapp.com/download/fil_123"}, mock_context
    )
    assert result.type == ResultType.ACTION_ERROR
    assert "Download timed out" in result.result.message


@pytest.mark.parametrize(
    "disposition, expected",
    [
        ('attachment; filename="Invoice 123.pdf"; size=10', "Invoice 123.pdf"),
        ("attachment; filename*=UTF-8''facture-%C3%A9.pdf", "facture-é.pdf"),
        ("attachment; filename=\"facture-e.pdf\"; filename*=UTF-8''facture-%C3%A9.pdf", "facture-é.pdf"),
        ("attachment; filename*=UTF-8''facture-%C3%A9.pdf; filename=\"facture-e.pdf\"", "facture-é.pdf"),
        ("", "fil_123"),
    ],
)
async def test_attachment_filename(mock_context, attachment_response, disposition, expected):
    if disposition:
        attachment_response.headers["content-disposition"] = disposition
    result = await front.execute_action(
        "download_message_attachment", {"attachment_url": "https://api2.frontapp.com/download/fil_123"}, mock_context
    )
    assert result.type == ResultType.ACTION
    assert result.result.data["file"]["name"] == expected


async def test_attachment_invalid_utf8_filename_uses_ascii_fallback(mock_context, attachment_response):
    attachment_response.headers["content-disposition"] = "attachment; filename=fallback.pdf; filename*=UTF-8''%FF.pdf"
    with pytest.warns(_mod.aiohttp.multipart.BadContentDispositionParam):
        result = await front.execute_action(
            "download_message_attachment",
            {"attachment_url": "https://api2.frontapp.com/download/fil_123"},
            mock_context,
        )
    assert result.type == ResultType.ACTION
    assert result.result.data["file"]["name"] == "fallback.pdf"
