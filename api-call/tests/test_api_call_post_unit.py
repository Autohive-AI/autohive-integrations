import pytest

from autohive_integrations_sdk import ResultType

from api_call import api_call

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("inputs", "expected_json", "expected_data", "expected_headers"),
    [
        ({"body": "raw"}, None, "raw", {}),
        ({"json_body": None, "body": "raw"}, None, "raw", {}),
        ({"json_body": {}, "body": "raw"}, {}, None, {"Content-Type": "application/json"}),
        (
            {"json_body": {"x": 1}, "headers": {"CONTENT-TYPE": "application/custom+json"}},
            {"x": 1},
            None,
            {"CONTENT-TYPE": "application/custom+json"},
        ),
        ({}, None, None, {}),
    ],
)
async def test_post_request_routes_body(mock_context, inputs, expected_json, expected_data, expected_headers):
    url = "https://example.com"
    mock_context.fetch.return_value = {"ok": True}

    result = await api_call.execute_action("post_request", {"url": url, **inputs}, mock_context)

    assert result.type == ResultType.ACTION
    assert result.result.data["success"] is True

    mock_context.fetch.assert_awaited_once_with(
        url=url, method="POST", headers=expected_headers, params={}, json=expected_json, data=expected_data
    )


@pytest.mark.asyncio
async def test_post_request_does_not_mutate_caller_headers(mock_context):
    headers = {"Accept": "application/json"}
    mock_context.fetch.return_value = {"ok": True}

    result = await api_call.execute_action(
        "post_request",
        {"url": "https://example.com", "headers": headers, "json_body": {"key": "value"}},
        mock_context,
    )

    assert result.type == ResultType.ACTION
    assert headers == {"Accept": "application/json"}
    assert mock_context.fetch.await_args.kwargs["headers"] == {
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
