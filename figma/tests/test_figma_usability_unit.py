"""Verify copied links and connected-account behavior through the SDK."""

from urllib.parse import parse_qs, urlsplit

import pytest
from autohive_integrations_sdk import FetchResponse, HTTPError, ResultType

from figma.figma import figma
from figma.tests.test_figma_contract_unit import CASES

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("action,inputs,path,data", [case for case in CASES if "file_key" in case[1]])
async def test_all_file_actions_accept_links(mock_context, action, inputs, path, data):
    mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data=data)
    result = await figma.execute_action(
        action, {**inputs, "file_key": "https://www.figma.com/design/AbC123/Test?node-id=1-2&t=share"}, mock_context
    )
    assert result.type == ResultType.ACTION
    assert mock_context.fetch.call_args.args[0].partition("?")[0] == f"https://api.figma.com/v1{path}"


@pytest.mark.parametrize("kind", ["file", "design", "board", "slides", "proto"])
async def test_branch_links_use_branch_key(mock_context, kind):
    mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data={"name": "Branch", "document": {}})
    result = await figma.execute_action(
        "get_file", {"file_key": f"https://www.figma.com/{kind}/Main/branch/Branch/Test"}, mock_context
    )
    assert result.type == ResultType.ACTION
    assert mock_context.fetch.call_args.args == ("https://api.figma.com/v1/files/Branch",)


@pytest.mark.parametrize("action", ["get_file", "get_file_nodes", "export_images"])
async def test_link_node_ids_are_normalized(mock_context, action):
    mock_context.fetch.return_value = FetchResponse(
        status=200, headers={}, data={"name": "Design", "document": {}, "nodes": {}, "images": {}}
    )
    result = await figma.execute_action(action, {"file_key": "AbC123", "ids": ["1-2", "3:4"]}, mock_context)
    assert result.type == ResultType.ACTION
    assert parse_qs(urlsplit(mock_context.fetch.call_args.args[0]).query)["ids"] == ["1:2,3:4"]


@pytest.mark.parametrize(
    "url",
    [
        "https://figma.com.evil.test/design/AbC123/Test",
        "https://www.figma.com@evil.test/design/AbC123/Test",
        "http://www.figma.com/design/AbC123/Test",
        "https://www.figma.com/files/team/123",
        "https://www.figma.com/design/",
    ],
)
async def test_invalid_links_never_send_credentials(mock_context, url):
    result = await figma.execute_action("get_file", {"file_key": url}, mock_context)
    assert result.type == ResultType.VALIDATION_ERROR
    mock_context.fetch.assert_not_awaited()


async def test_connected_account_identity(mock_context):
    mock_context.fetch.return_value = FetchResponse(
        status=200,
        headers={},
        data={
            "id": "123",
            "handle": "Designer",
            "email": "designer@example.com",
            "img_url": "https://example.com/avatar.png",
        },
    )
    result = await figma.get_connected_account(mock_context)
    assert result.type == ResultType.CONNECTED_ACCOUNT
    assert result.result.user_id == "123"
    assert result.result.username == "Designer"
    assert result.result.email == "designer@example.com"
    assert result.result.avatar_url == "https://example.com/avatar.png"


async def test_connected_account_http_error_is_nonfatal(mock_context):
    mock_context.fetch.side_effect = HTTPError(401, "sensitive provider body")
    result = await figma.get_connected_account(mock_context)
    assert result.type == ResultType.CONNECTED_ACCOUNT
    assert result.result.user_id is None
    assert result.result.email is None


@pytest.mark.parametrize(
    "action,suffix",
    [
        ("list_file_components", "components"),
        ("list_file_component_sets", "component_sets"),
        ("list_file_styles", "styles"),
    ],
)
async def test_published_library_branch_link_uses_main_file(mock_context, action, suffix):
    mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data={"meta": {suffix: []}})
    result = await figma.execute_action(
        action, {"file_key": "https://www.figma.com/design/Main/branch/Branch/Test"}, mock_context
    )

    assert result.type == ResultType.ACTION
    assert mock_context.fetch.call_args.args == (f"https://api.figma.com/v1/files/Main/{suffix}",)
