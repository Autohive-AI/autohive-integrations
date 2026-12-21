import pytest

from api_call import PostRequest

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

    await PostRequest().execute({"url": url, **inputs}, mock_context)

    mock_context.fetch.assert_awaited_once_with(
        url=url, method="POST", headers=expected_headers, params={}, json=expected_json, data=expected_data
    )
