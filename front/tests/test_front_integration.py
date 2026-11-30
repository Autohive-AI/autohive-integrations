"""
Live integration tests for the Front integration.

Requires FRONT_ACCESS_TOKEN set in the environment or project .env.
FRONT_TEST_ATTACHMENT_MESSAGE_ID selects a known PDF message for the attachment regression.
TeamCity discovers this suite and runs non-destructive tests; tests/teamcity.env supplies the PDF fixture selector.

Safe read-only run:
    pytest front/tests/test_front_integration.py -m "integration and not destructive"

Including destructive (send messages):
    pytest front/tests/test_front_integration.py -m "integration"
"""

import base64
import json as _json
from unittest.mock import AsyncMock

import aiohttp
import pytest
from autohive_integrations_sdk import FetchResponse
from autohive_integrations_sdk.integration import ResultType

from front.front import front

pytestmark = pytest.mark.integration


@pytest.fixture
def live_context(env_credentials, make_context):
    access_token = env_credentials("FRONT_ACCESS_TOKEN")
    if not access_token:
        pytest.skip("FRONT_ACCESS_TOKEN not set — skipping integration tests")

    async def real_fetch(url, *, method="GET", json=None, headers=None, params=None, **kwargs):
        merged_headers = dict(headers or {})
        merged_headers["Authorization"] = f"Bearer {access_token}"

        async with aiohttp.ClientSession() as session:
            async with session.request(method, url, json=json, headers=merged_headers, params=params, **kwargs) as resp:
                text = await resp.text()
                resp.raise_for_status()
                data = _json.loads(text) if text.strip() else {}
                return FetchResponse(status=resp.status, headers=dict(resp.headers), data=data)

    ctx = make_context(
        auth={
            "auth_type": "PlatformOauth2",
            "credentials": {"access_token": access_token},
        }
    )
    ctx.fetch = AsyncMock(side_effect=real_fetch)
    return ctx


# ---------------------------------------------------------------------------
# Helpers — fetch live IDs to drive chained tests
# ---------------------------------------------------------------------------


async def _get_first_inbox_id(live_context):
    result = await front.execute_action("list_inboxes", {"limit": 1}, live_context)
    inboxes = result.result.data.get("inboxes", [])
    return inboxes[0]["id"] if inboxes else None


async def _get_first_conversation_id(inbox_id, live_context):
    result = await front.execute_action("list_inbox_conversations", {"inbox_id": inbox_id, "limit": 1}, live_context)
    if result.type != ResultType.ACTION:
        return None
    convs = result.result.data.get("conversations", [])
    return convs[0]["id"] if convs else None


async def _get_first_message_id(conversation_id, live_context):
    result = await front.execute_action(
        "list_conversation_messages", {"conversation_id": conversation_id, "limit": 1}, live_context
    )
    msgs = result.result.data.get("messages", [])
    return msgs[0]["id"] if msgs else None


async def _get_first_channel_id(live_context):
    result = await front.execute_action("list_channels", {"limit": 1}, live_context)
    channels = result.result.data.get("channels", [])
    return channels[0]["id"] if channels else None


async def _get_first_teammate_id(live_context):
    result = await front.execute_action("list_teammates", {"limit": 1}, live_context)
    teammates = result.result.data.get("teammates", [])
    return teammates[0]["id"] if teammates else None


async def _get_first_template_id(live_context):
    result = await front.execute_action("list_message_templates", {"limit": 1}, live_context)
    templates = result.result.data.get("templates", [])
    return templates[0]["id"] if templates else None


# ---------------------------------------------------------------------------
# Inboxes
# ---------------------------------------------------------------------------


async def test_list_inboxes(live_context):
    result = await front.execute_action("list_inboxes", {"limit": 5}, live_context)
    assert result.type == ResultType.ACTION
    assert "inboxes" in result.result.data
    assert isinstance(result.result.data["inboxes"], list)


async def test_get_inbox(live_context):
    inbox_id = await _get_first_inbox_id(live_context)
    if not inbox_id:
        pytest.skip("No inboxes in account")
    result = await front.execute_action("get_inbox", {"inbox_id": inbox_id}, live_context)
    assert result.type == ResultType.ACTION
    inbox = result.result.data["inbox"]
    assert "id" in inbox
    assert "name" in inbox


async def test_find_inbox(live_context):
    result = await front.execute_action("find_inbox", {"inbox_name": ""}, live_context)
    assert result.type == ResultType.ACTION
    assert "inboxes" in result.result.data
    assert "count" in result.result.data


# ---------------------------------------------------------------------------
# Conversations
# ---------------------------------------------------------------------------


async def test_list_inbox_conversations(live_context):
    inbox_id = await _get_first_inbox_id(live_context)
    if not inbox_id:
        pytest.skip("No inboxes in account")
    result = await front.execute_action("list_inbox_conversations", {"inbox_id": inbox_id, "limit": 5}, live_context)
    assert result.type == ResultType.ACTION
    assert "conversations" in result.result.data
    assert isinstance(result.result.data["conversations"], list)


async def test_get_conversation(live_context):
    inbox_id = await _get_first_inbox_id(live_context)
    if not inbox_id:
        pytest.skip("No inboxes in account")
    conversation_id = await _get_first_conversation_id(inbox_id, live_context)
    if not conversation_id:
        pytest.skip("No conversations in account")
    result = await front.execute_action("get_conversation", {"conversation_id": conversation_id}, live_context)
    assert result.type == ResultType.ACTION
    conv = result.result.data["conversation"]
    assert "id" in conv
    assert "subject" in conv
    assert "status" in conv


async def test_find_conversation(live_context):
    inbox_id = await _get_first_inbox_id(live_context)
    if not inbox_id:
        pytest.skip("No inboxes in account")
    result = await front.execute_action("find_conversation", {"inbox_id": inbox_id, "search_query": ""}, live_context)
    assert result.type == ResultType.ACTION
    assert "conversations" in result.result.data
    assert "count" in result.result.data


@pytest.mark.destructive
async def test_update_conversation(live_context):
    inbox_id = await _get_first_inbox_id(live_context)
    if not inbox_id:
        pytest.skip("No inboxes in account")
    conversation_id = await _get_first_conversation_id(inbox_id, live_context)
    if not conversation_id:
        pytest.skip("No conversations in account")
    current = await front.execute_action("get_conversation", {"conversation_id": conversation_id}, live_context)
    assert current.type == ResultType.ACTION
    status = current.result.data["conversation"]["status"]
    result = await front.execute_action(
        "update_conversation", {"conversation_id": conversation_id, "status": status}, live_context
    )
    assert result.type == ResultType.ACTION


# ---------------------------------------------------------------------------
# Messages
# ---------------------------------------------------------------------------


async def test_list_conversation_messages(live_context):
    inbox_id = await _get_first_inbox_id(live_context)
    if not inbox_id:
        pytest.skip("No inboxes in account")
    conversation_id = await _get_first_conversation_id(inbox_id, live_context)
    if not conversation_id:
        pytest.skip("No conversations in account")
    result = await front.execute_action(
        "list_conversation_messages", {"conversation_id": conversation_id, "limit": 5}, live_context
    )
    assert result.type == ResultType.ACTION
    assert "messages" in result.result.data
    assert isinstance(result.result.data["messages"], list)
    raw = await live_context.fetch(
        f"https://api2.frontapp.com/conversations/{conversation_id}/messages", params={"limit": 5}
    )
    assert raw.status == 200
    expected = {message["id"]: message.get("attachments") or [] for message in raw.data["_results"]}
    for message in result.result.data["messages"]:
        assert message["attachments"] == expected[message["id"]]


async def test_message_pdf_attachments(live_context, env_credentials):
    """Read a dedicated fixture message and download every PDF without writing to Front or Xero."""
    message_id = env_credentials("FRONT_TEST_ATTACHMENT_MESSAGE_ID")
    if not message_id:
        pytest.skip("FRONT_TEST_ATTACHMENT_MESSAGE_ID not set; choose a test message with known PDF attachments")

    raw = await live_context.fetch(f"https://api2.frontapp.com/messages/{message_id}")
    assert raw.status == 200
    raw_attachments = raw.data.get("attachments", [])
    assert any(a.get("content_type") == "application/pdf" for a in raw_attachments), "Fixture must contain a PDF"

    result = await front.execute_action("get_message", {"message_id": message_id}, live_context)
    assert result.type == ResultType.ACTION, result.result
    attachments = result.result.data["message"]["attachments"]
    assert attachments == raw_attachments

    for attachment in attachments:
        if attachment.get("content_type") != "application/pdf":
            continue
        downloaded = await front.execute_action(
            "download_message_attachment", {"attachment_url": attachment["url"]}, live_context
        )
        assert downloaded.type == ResultType.ACTION, downloaded.result
        file = downloaded.result.data["file"]
        content = base64.b64decode(file["content"], validate=True)
        assert content.startswith(b"%PDF-")
        assert file["contentType"].split(";")[0] == "application/pdf"
        assert file["size"] == len(content)
        assert len(content) == attachment["size"]


async def test_get_message(live_context):
    inbox_id = await _get_first_inbox_id(live_context)
    if not inbox_id:
        pytest.skip("No inboxes in account")
    conversation_id = await _get_first_conversation_id(inbox_id, live_context)
    if not conversation_id:
        pytest.skip("No conversations in account")
    message_id = await _get_first_message_id(conversation_id, live_context)
    if not message_id:
        pytest.skip("No messages in account")
    result = await front.execute_action("get_message", {"message_id": message_id}, live_context)
    assert result.type == ResultType.ACTION
    msg = result.result.data["message"]
    assert "id" in msg
    assert "type" in msg
    raw = await live_context.fetch(f"https://api2.frontapp.com/messages/{message_id}")
    assert raw.status == 200
    assert msg["attachments"] == (raw.data.get("attachments") or [])


# ---------------------------------------------------------------------------
# Channels
# ---------------------------------------------------------------------------


async def test_list_channels(live_context):
    result = await front.execute_action("list_channels", {"limit": 5}, live_context)
    assert result.type == ResultType.ACTION
    assert "channels" in result.result.data
    assert isinstance(result.result.data["channels"], list)


async def test_get_channel(live_context):
    channel_id = await _get_first_channel_id(live_context)
    if not channel_id:
        pytest.skip("No channels in account")
    result = await front.execute_action("get_channel", {"channel_id": channel_id}, live_context)
    assert result.type == ResultType.ACTION
    channel = result.result.data["channel"]
    assert "id" in channel
    assert "name" in channel


async def test_list_inbox_channels(live_context):
    inbox_id = await _get_first_inbox_id(live_context)
    if not inbox_id:
        pytest.skip("No inboxes in account")
    result = await front.execute_action("list_inbox_channels", {"inbox_id": inbox_id, "limit": 5}, live_context)
    assert result.type == ResultType.ACTION
    assert "channels" in result.result.data
    assert isinstance(result.result.data["channels"], list)


# ---------------------------------------------------------------------------
# Teammates
# ---------------------------------------------------------------------------


async def test_list_teammates(live_context):
    result = await front.execute_action("list_teammates", {"limit": 5}, live_context)
    assert result.type == ResultType.ACTION
    assert "teammates" in result.result.data
    assert isinstance(result.result.data["teammates"], list)


async def test_get_teammate(live_context):
    teammate_id = await _get_first_teammate_id(live_context)
    if not teammate_id:
        pytest.skip("No teammates in account")
    result = await front.execute_action("get_teammate", {"teammate_id": teammate_id}, live_context)
    assert result.type == ResultType.ACTION
    teammate = result.result.data["teammate"]
    assert "id" in teammate
    assert "email" in teammate


async def test_find_teammate(live_context):
    result = await front.execute_action("find_teammate", {"search_query": ""}, live_context)
    assert result.type == ResultType.ACTION
    assert "teammates" in result.result.data
    assert "count" in result.result.data


# ---------------------------------------------------------------------------
# Message templates
# ---------------------------------------------------------------------------


async def test_list_message_templates(live_context):
    result = await front.execute_action("list_message_templates", {"limit": 5}, live_context)
    assert result.type == ResultType.ACTION
    assert "templates" in result.result.data
    assert isinstance(result.result.data["templates"], list)


async def test_get_message_template(live_context):
    template_id = await _get_first_template_id(live_context)
    if not template_id:
        pytest.skip("No message templates in account")
    result = await front.execute_action("get_message_template", {"message_template_id": template_id}, live_context)
    assert result.type == ResultType.ACTION
    template = result.result.data["template"]
    assert "id" in template
    assert "name" in template


@pytest.mark.destructive
async def test_send_and_reply_with_pdf_attachments(live_context, env_credentials):
    """Send between explicitly selected test-account channels and verify both PDF downloads."""
    import asyncio
    from uuid import uuid4

    channel_id = env_credentials("FRONT_TEST_CHANNEL_ID")
    recipient_channel_id = env_credentials("FRONT_TEST_RECIPIENT_CHANNEL_ID")
    message_id = env_credentials("FRONT_TEST_ATTACHMENT_MESSAGE_ID")
    if not channel_id or not recipient_channel_id or not message_id:
        pytest.skip("Set the sending/receiving test channel IDs and the PDF fixture message ID for write tests")
    channel_response = await front.execute_action("get_channel", {"channel_id": recipient_channel_id}, live_context)
    assert channel_response.type == ResultType.ACTION
    channel = channel_response.result.data["channel"]
    recipient = channel.get("address", "")
    assert recipient.endswith("@in.frontapp.com"), "Select a Front-hosted inbound channel in the testing account"

    source = await front.execute_action("get_message", {"message_id": message_id}, live_context)
    assert source.type == ResultType.ACTION
    attachment = next(a for a in source.result.data["message"]["attachments"] if a["content_type"] == "application/pdf")
    downloaded = await front.execute_action(
        "download_message_attachment", {"attachment_url": attachment["url"]}, live_context
    )
    assert downloaded.type == ResultType.ACTION
    original = downloaded.result.data["file"]
    files = [{**original, "name": name} for name in ("invoice-test-a.pdf", "invoice-test-b.pdf")]

    sent = await front.execute_action(
        "create_message",
        {
            "channel_id": channel_id,
            "to": [recipient],
            "subject": f"Front attachment regression {uuid4().hex}",
            "body": "Integration test between test-account channels: two PDF attachments.",
            "files": files,
        },
        live_context,
    )
    assert sent.type == ResultType.ACTION, sent.result
    assert sent.result.data["message_uid"]

    async def resolve(uid):
        for _ in range(20):
            try:
                return await live_context.fetch(f"https://api2.frontapp.com/messages/alt:uid:{uid}")
            except aiohttp.ClientResponseError as error:
                if error.status != 404:
                    raise
                await asyncio.sleep(1)
        pytest.fail("Front did not finish processing the test message within 20 polls")

    raw_sent = await resolve(sent.result.data["message_uid"])
    assert not raw_sent.data.get("error_type"), f"Front delivery error: {raw_sent.data.get('error_type')}"
    assert not raw_sent.data.get("is_draft"), "Front has not sent the test message yet"
    retrieved = await front.execute_action("get_message", {"message_id": raw_sent.data["id"]}, live_context)
    assert retrieved.type == ResultType.ACTION, retrieved.result
    attachments = retrieved.result.data["message"]["attachments"]
    by_name = {a["filename"]: a for a in attachments}
    for file in files:
        assert file["name"] in by_name
        result = await front.execute_action(
            "download_message_attachment", {"attachment_url": by_name[file["name"]]["url"]}, live_context
        )
        assert result.type == ResultType.ACTION, result.result
        assert base64.b64decode(result.result.data["file"]["content"]) == base64.b64decode(original["content"])

    # Delivery can merge the outbound message into its inbound thread.
    current_message = await live_context.fetch(f"https://api2.frontapp.com/messages/{raw_sent.data['id']}")
    conversation = await live_context.fetch(current_message.data["_links"]["related"]["conversation"])
    conversation_id = conversation.data["id"]
    thread_messages = await live_context.fetch(f"https://api2.frontapp.com/conversations/{conversation_id}/messages")
    assert thread_messages.data.get("_results"), "Front's new test conversation has no delivered messages to reply to"
    replied = await front.execute_action(
        "create_message_reply",
        {
            "conversation_id": conversation_id,
            "channel_id": channel_id,
            "to": [recipient],
            "body": "Test-account attachment regression reply.",
            "file": files[0],
        },
        live_context,
    )
    assert replied.type == ResultType.ACTION, replied.result
    assert replied.result.data["message_uid"]
    raw_reply = await resolve(replied.result.data["message_uid"])
    assert any(a["filename"] == files[0]["name"] for a in raw_reply.data["attachments"])
