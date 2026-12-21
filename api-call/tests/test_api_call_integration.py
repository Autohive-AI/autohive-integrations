"""Live API Call tests against a public HTTP echo endpoint.

Set API_CALL_TEST_BASE_URL in the environment or repository-root .env to
override the default httpbin endpoint. Use only synthetic payloads.
"""

import pytest
from autohive_integrations_sdk import ExecutionContext, ResultType

from api_call import api_call

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


@pytest.fixture
def echo_url(env_credentials):
    base_url = env_credentials("API_CALL_TEST_BASE_URL") or "https://httpbin.org"
    return base_url.rstrip("/")


async def test_get_query_parameters(echo_url):
    async with ExecutionContext(auth={}) as context:
        result = await api_call.execute_action(
            "get_request",
            {"url": f"{echo_url}/get", "params": {"source": "autohive-live-test"}},
            context,
        )

    assert result.type == ResultType.ACTION
    assert result.result.data["success"] is True, result.result.data.get("error")
    assert result.result.data["response_data"]["args"]["source"] == "autohive-live-test"


@pytest.mark.parametrize("use_json", [False, True], ids=["raw-body-with-null-json", "json-body"])
async def test_post_body(echo_url, use_json):
    body = "autohive-live-test"
    payload = {"source": body} if use_json else None
    async with ExecutionContext(auth={}) as context:
        result = await api_call.execute_action(
            "post_request",
            {"url": f"{echo_url}/post", "body": body, "json_body": payload},
            context,
        )

    assert result.type == ResultType.ACTION
    assert result.result.data["success"] is True, result.result.data.get("error")
    echoed = result.result.data["response_data"]
    assert echoed["json"] == payload
    if not use_json:
        assert echoed["data"] == body
