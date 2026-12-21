"""Offline checks for live-test write guards and failure cleanup, never API verification."""

import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from autohive_integrations_sdk import ExecutionContext, HTTPError

from figma.figma import figma
from figma.tests import test_figma_integration as live_tests

pytestmark = pytest.mark.unit


class CommentTransport:
    """Small transport fake to exercise the live harness without credentials or network."""

    def __init__(self, failed_delete=None, read_status=200):
        self.read_status = read_status
        self.comments = {}
        self.deleted = []
        self.failed_delete = failed_delete
        self.next_id = 1
        self.last_headers = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def close(self):
        pass

    def request(self, method, url, **kwargs):
        self.last_headers = kwargs["headers"]
        status = 200
        if method == "POST":
            comment_id = str(self.next_id)
            self.next_id += 1
            body = json.loads(kwargs["data"])
            data = {"id": comment_id, "message": body["message"], "parent_id": body.get("comment_id", "")}
            self.comments[comment_id] = data
        elif method == "DELETE":
            comment_id = url.rsplit("/", 1)[1]
            self.deleted.append(comment_id)
            if comment_id == self.failed_delete:
                status, data = 500, {"err": "simulated cleanup failure"}
            else:
                self.comments.pop(comment_id, None)
                data = None
        else:
            status = self.read_status
            data = {"comments": list(self.comments.values())}
        response = MagicMock(status=status, ok=status < 400, headers={"Content-Type": "application/json"})
        response.json = AsyncMock(return_value=data)
        response.text = AsyncMock(return_value=json.dumps(data) if data is not None else "")
        manager = MagicMock()
        manager.__aenter__ = AsyncMock(return_value=response)
        manager.__aexit__ = AsyncMock(return_value=False)
        return manager


def harness(monkeypatch, transport, enabled=True, marked=True):
    monkeypatch.setattr(live_tests.aiohttp, "ClientSession", lambda **kwargs: transport)
    values = {
        "FIGMA_ACCESS_TOKEN": "offline-placeholder",  # nosec B105
        "FIGMA_RUN_DESTRUCTIVE_TESTS": "1" if enabled else "0",
        "FIGMA_TEST_COMMENT_FILE_KEY": "TestFile",
    }
    request = MagicMock()
    request.node.get_closest_marker.return_value = object() if marked else None
    return live_tests.live_context.__wrapped__(values.__getitem__, values.get, request, {}), values


async def test_cleanup_runs_after_test_failure(monkeypatch):
    transport = CommentTransport()
    generator, _ = harness(monkeypatch, transport)
    context = await anext(generator)
    await figma.execute_action("create_comment", {"file_key": "TestFile", "message": "root"}, context)
    await figma.execute_action(
        "create_comment", {"file_key": "TestFile", "message": "reply", "comment_id": "1"}, context
    )
    with pytest.raises(AssertionError, match="simulated test failure"):
        await generator.athrow(AssertionError("simulated test failure"))
    assert transport.deleted == ["2", "1"]
    assert not transport.comments


async def test_cleanup_attempts_every_comment_and_reports_leftovers(monkeypatch):
    transport = CommentTransport(failed_delete="2")
    generator, _ = harness(monkeypatch, transport)
    context = await anext(generator)
    for message in ("root", "reply"):
        await figma.execute_action("create_comment", {"file_key": "TestFile", "message": message}, context)
    with pytest.raises(AssertionError, match="Could not clean up Figma test comment IDs"):
        await generator.aclose()
    assert transport.deleted == ["2", "1"]
    assert set(transport.comments) == {"2"}


@pytest.mark.parametrize("enabled,marked", [(False, True), (True, False)])
async def test_live_writes_require_opt_in_and_marker(monkeypatch, enabled, marked):
    transport = CommentTransport()
    generator, _ = harness(monkeypatch, transport, enabled=enabled, marked=marked)
    context = await anext(generator)
    try:
        with pytest.raises(AssertionError, match="Writes require"):
            await context.fetch(
                "https://api.figma.com/v1/files/TestFile/comments", method="POST", json={"message": "x"}
            )
    finally:
        await generator.aclose()
    assert not transport.comments


async def test_local_pat_fallback_does_not_use_oauth_bearer_header(monkeypatch):
    transport = CommentTransport()
    generator, values = harness(monkeypatch, transport, enabled=False)
    values["FIGMA_PERSONAL_ACCESS_TOKEN"] = values.pop("FIGMA_ACCESS_TOKEN")
    context = await anext(generator)
    try:
        await context.fetch("https://api.figma.com/v1/files/TestFile/comments")
    finally:
        await generator.aclose()
    assert transport.last_headers["X-Figma-Token"] == "offline-placeholder"
    assert "Authorization" not in transport.last_headers


async def test_oauth_takes_precedence_over_optional_local_pat(monkeypatch):
    transport = CommentTransport()
    generator, values = harness(monkeypatch, transport, enabled=False)
    values["FIGMA_PERSONAL_ACCESS_TOKEN"] = "unused-placeholder"  # nosec B105
    context = await anext(generator)
    try:
        await context.fetch("https://api.figma.com/v1/files/TestFile/comments")
    finally:
        await generator.aclose()
    assert transport.last_headers["Authorization"] == "Bearer offline-placeholder"
    assert "X-Figma-Token" not in transport.last_headers


async def test_comment_lifecycle_deletes_only_its_own_records(monkeypatch):
    transport = CommentTransport()
    transport.comments["existing"] = {"id": "existing", "message": "keep me"}
    generator, values = harness(monkeypatch, transport)
    context = await anext(generator)
    call = live_tests.call.__wrapped__(context, {})
    try:
        await live_tests.TestCommentLifecycle().test_create_reply_list_and_delete(
            values.get, values.__getitem__, context, call
        )
    finally:
        await generator.aclose()
    assert transport.deleted == ["2", "1"]
    assert set(transport.comments) == {"existing"}


def test_version_pagination_preserves_timestamp_cursor():
    link = "https://api.figma.com/v1/files/TestFile/versions?before=2026-11-29%2021%3A38%3A14%20UTC&page_size=1&column=date&secondary_column=default&secondary_after=123"
    assert live_tests.version_cursor(link, "TestFile") == {
        "before": "2026-11-29 21:38:14 UTC",
        "column": "date",
        "secondary_column": "default",
        "secondary_after": "123",
    }


@pytest.mark.parametrize("status", [401, 403, 429, 500])
async def test_live_harness_preserves_sdk_http_errors(monkeypatch, status):
    transport = CommentTransport(read_status=status)
    generator, _ = harness(monkeypatch, transport, enabled=False)
    context = await anext(generator)
    try:
        assert isinstance(context, ExecutionContext)
        with pytest.raises(HTTPError) as error:
            await context.fetch("https://api.figma.com/v1/files/TestFile/comments")
        assert error.value.status == status
        assert error.value.headers["Content-Type"] == "application/json"
    finally:
        await generator.aclose()


@pytest.mark.parametrize("reply_to", [None, "existing"])
async def test_accepted_comment_with_lost_response_is_not_replayed(monkeypatch, reply_to):
    transport = CommentTransport()
    original_request = transport.request

    def accept_without_response(method, url, **kwargs):
        manager = original_request(method, url, **kwargs)
        manager.__aenter__.side_effect = live_tests.aiohttp.ServerDisconnectedError()
        return manager

    monkeypatch.setattr(transport, "request", accept_without_response)
    monkeypatch.setattr(live_tests.asyncio, "sleep", AsyncMock())
    generator, _ = harness(monkeypatch, transport)
    context = await anext(generator)
    inputs = {"file_key": "TestFile", "message": "one write"}
    if reply_to is not None:
        inputs["comment_id"] = reply_to
    try:
        result = await figma.execute_action("create_comment", inputs, context)
    finally:
        await generator.aclose()

    assert result.type == live_tests.ResultType.ACTION_ERROR
    assert "Check the file before retrying" in result.result.message
    assert list(transport.comments.values()) == [{"id": "1", "message": "one write", "parent_id": reply_to or ""}]


async def test_live_read_retries_after_transient_disconnect(monkeypatch):
    transport = CommentTransport()
    original_request = transport.request
    attempts = []

    def disconnect_once(method, url, **kwargs):
        manager = original_request(method, url, **kwargs)
        attempts.append((method, url, kwargs["headers"]))
        if len(attempts) == 1:
            manager.__aenter__.side_effect = live_tests.aiohttp.ServerDisconnectedError()
        return manager

    monkeypatch.setattr(transport, "request", disconnect_once)
    monkeypatch.setattr(live_tests.asyncio, "sleep", AsyncMock())
    generator, _ = harness(monkeypatch, transport, enabled=False)
    context = await anext(generator)
    try:
        result = await figma.execute_action("list_comments", {"file_key": "TestFile", "as_md": True}, context)
    finally:
        await generator.aclose()

    assert result.type == live_tests.ResultType.ACTION
    assert result.result.data == {"comments": []}
    # SDK 2.1 carries the already serialized URL and caller headers into its retry.
    assert (
        attempts
        == [
            (
                "GET",
                "https://api.figma.com/v1/files/TestFile/comments?as_md=true",
                {"Accept": "application/json", "Authorization": "Bearer offline-placeholder"},
            )  # nosec B105
        ]
        * 2
    )
