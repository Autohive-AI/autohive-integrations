import os
from pathlib import Path
import stat
from urllib.parse import unquote
from unittest.mock import AsyncMock, MagicMock

import pytest
from autohive_integrations_sdk import FetchResponse, HTTPError, RateLimitError
from autohive_integrations_sdk.integration import ResultType

from authorize_sandbox import exchange, save_credentials
from trademe.trademe import oauth_header, trademe

pytestmark = pytest.mark.unit

LISTS = [
    ("list_selling_items", "SellingItems", "All"),
    ("list_sold_items", "SoldItems", "Last45Days"),
    ("list_unsold_items", "UnsoldItems", "Last45Days"),
]


def response(data, status=200):
    return FetchResponse(status=status, headers={}, data=data)


def test_oauth_encoding():
    header = oauth_header("key /+", "secret&= /", "token/+", "token&secret")
    values = dict(part.strip().split("=", 1) for part in header.removeprefix("OAuth ").split(","))
    values = {key: unquote(value.strip('"')) for key, value in values.items()}
    assert values == {
        "oauth_consumer_key": "key /+",
        "oauth_token": "token/+",  # nosec B105 - mock credential
        "oauth_signature_method": "PLAINTEXT",
        "oauth_signature": "secret%26%3D%20%2F&token%26secret",
    }


async def test_profile(mock_context):
    mock_context.fetch.return_value = response({"SellingCount": 3, "SoldCount": 2})
    result = await trademe.execute_action("get_profile", {}, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data == {"profile": {"SellingCount": 3, "SoldCount": 2}}
    call = mock_context.fetch.call_args
    assert call.args[0] == "https://api.tmsandbox.co.nz/v1/MyTradeMe/Summary.json"
    assert call.kwargs["method"] == "GET"
    assert call.kwargs["headers"]["Authorization"] == (
        'OAuth oauth_consumer_key="test-consumer", oauth_signature_method="PLAINTEXT", '
        'oauth_signature="test-consumer-secret%26test-token-secret", oauth_token="test-token"'
    )


@pytest.mark.parametrize(
    "environment,host",
    [
        ("sandbox", "https://api.tmsandbox.co.nz/"),
        ("Sandbox", "https://api.tmsandbox.co.nz/"),
        ("SANDBOX", "https://api.tmsandbox.co.nz/"),
        ("sAnDbOx", "https://api.tmsandbox.co.nz/"),
        ("production", "https://api.trademe.co.nz/"),
        ("Production", "https://api.trademe.co.nz/"),
        ("PRODUCTION", "https://api.trademe.co.nz/"),
        ("pRoDuCtIoN", "https://api.trademe.co.nz/"),
    ],
)
async def test_environment_case(environment, host, mock_context):
    mock_context.auth["credentials"]["environment"] = environment
    mock_context.fetch.return_value = response({"SellingCount": 0})
    result = await trademe.execute_action("get_profile", {}, mock_context)
    assert result.type == ResultType.ACTION
    assert mock_context.fetch.call_args.args[0] == f"{host}v1/MyTradeMe/Summary.json"


async def test_default_is_sandbox(mock_context):
    del mock_context.auth["credentials"]["environment"]
    mock_context.fetch.return_value = response({"SellingCount": 0})
    result = await trademe.execute_action("get_profile", {}, mock_context)
    assert result.type == ResultType.ACTION
    assert mock_context.fetch.call_args.args[0].startswith("https://api.tmsandbox.co.nz/")


@pytest.mark.parametrize("action,resource,default_filter", LISTS)
async def test_list_defaults(action, resource, default_filter, mock_context):
    body = {"List": [{"ListingId": 123}], "TotalCount": 65, "Page": 1, "PageSize": 50}
    mock_context.fetch.return_value = response(body)
    result = await trademe.execute_action(action, {}, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data == {"items": body["List"], "total_count": 65, "page": 1, "page_size": 50}
    call = mock_context.fetch.call_args
    assert call.args[0] == f"https://api.tmsandbox.co.nz/v1/MyTradeMe/{resource}/{default_filter}.json"
    assert call.kwargs["params"] == {"page": 1, "rows": 50}


@pytest.mark.parametrize("action,resource,default_filter", LISTS)
async def test_list_next_page(action, resource, default_filter, mock_context):
    chosen_filter = "ClosingToday" if resource == "SellingItems" else "LastHour"
    mock_context.fetch.return_value = response({"List": None, "TotalCount": 2, "Page": 2, "PageSize": 0})
    result = await trademe.execute_action(action, {"filter": chosen_filter, "page": 2, "rows": 2}, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data == {"items": [], "total_count": 2, "page": 2, "page_size": 0}
    assert mock_context.fetch.call_args.args[0].endswith(f"/{chosen_filter}.json")
    assert mock_context.fetch.call_args.kwargs["params"] == {"page": 2, "rows": 2}
    mock_context.fetch.assert_awaited_once()


async def test_owned_listing(mock_context):
    mock_context.fetch.return_value = response({"Title": "Sandbox listing", "Description": ["Example"]})
    result = await trademe.execute_action("get_selling_listing", {"listing_id": 123}, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data["listing"]["Title"] == "Sandbox listing"
    assert mock_context.fetch.call_args.args[0] == "https://api.tmsandbox.co.nz/v1/Selling/Listings/123.json"


@pytest.mark.parametrize("status", [400, 401, 403, 404, 429, 500])
async def test_safe_errors(status, mock_context):
    headers = {"X-Private-Header": "private-header-data"}
    mock_context.fetch.side_effect = (
        RateLimitError(3600, 429, "private-provider-data", headers=headers)
        if status == 429
        else HTTPError(status, "private-provider-data", headers=headers)
    )
    result = await trademe.execute_action("get_profile", {}, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    assert "Trade Me" in result.result.message
    assert "private-provider-data" not in result.result.message
    assert "private-header-data" not in result.result.message
    if status == 429:
        assert "rate limit" in result.result.message


@pytest.mark.parametrize(
    "action,inputs", [(name, {}) for name, _, _ in LISTS] + [("get_selling_listing", {"listing_id": 1})]
)
async def test_action_errors(action, inputs, mock_context):
    mock_context.fetch.side_effect = HTTPError(401, "Unauthorized")
    result = await trademe.execute_action(action, inputs, mock_context)
    assert result.type == ResultType.ACTION_ERROR


@pytest.mark.parametrize("data", [None, [], "not json"])
async def test_invalid_provider_response(data, mock_context):
    mock_context.fetch.return_value = response(data)
    result = await trademe.execute_action("get_profile", {}, mock_context)
    assert result.type == ResultType.ACTION_ERROR


@pytest.mark.parametrize(
    "action,inputs",
    [
        ("get_selling_listing", {}),
        ("get_selling_listing", {"listing_id": "../Summary"}),
        ("list_selling_items", {"page": 0}),
        ("list_sold_items", {"rows": 101}),
        ("list_unsold_items", {"filter": "All"}),
    ],
)
async def test_invalid_inputs(action, inputs, mock_context):
    result = await trademe.execute_action(action, inputs, mock_context)
    assert result.type == ResultType.VALIDATION_ERROR
    mock_context.fetch.assert_not_awaited()


@pytest.mark.parametrize("environment", ["https://other.example", "staging", "", "sandbox.example", None, 1])
async def test_invalid_environment(environment, mock_context):
    mock_context.auth["credentials"]["environment"] = environment
    result = await trademe.execute_action("get_profile", {}, mock_context)
    assert result.type == ResultType.VALIDATION_ERROR
    mock_context.fetch.assert_not_awaited()


@pytest.mark.parametrize("field", ["consumer_key", "consumer_secret", "access_token", "access_token_secret"])
async def test_missing_credentials(field, mock_context):
    del mock_context.auth["credentials"][field]
    result = await trademe.execute_action("get_profile", {}, mock_context)
    assert result.type == ResultType.VALIDATION_ERROR
    assert result.result["source"] == "auth"
    mock_context.fetch.assert_not_awaited()


def test_save_credentials(tmp_path):
    path = tmp_path / ".env"
    path.write_text("OTHER_KEY=preserve\nTRADEME_ACCESS_TOKEN=old\n")
    save_credentials(path, {"TRADEME_ACCESS_TOKEN": "new"})  # nosec B105 - mock credential
    assert path.read_text() == 'OTHER_KEY=preserve\nTRADEME_ACCESS_TOKEN="new"\n'


@pytest.mark.skipif(os.name != "posix", reason="Unix file modes require a POSIX filesystem")
@pytest.mark.parametrize("existing", [False, True])
def test_save_credentials_permissions(tmp_path, monkeypatch, existing):
    path = tmp_path / ".env"
    if existing:
        path.write_text("OTHER_KEY=preserve\n")
        path.chmod(0o644)
    replace = Path.replace

    def check_replace(source, destination):
        assert source.parent == path.parent
        assert stat.S_IMODE(source.stat().st_mode) == 0o600
        if existing:
            assert stat.S_IMODE(path.stat().st_mode) == 0o600
            assert path.read_text() == "OTHER_KEY=preserve\n"
        else:
            assert not path.exists()
        return replace(source, destination)

    monkeypatch.setattr(Path, "replace", check_replace)
    previous_umask = os.umask(0o022)
    try:
        save_credentials(path, {"TRADEME_ACCESS_TOKEN": "new"})  # nosec B105 - mock credential
    finally:
        os.umask(previous_umask)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert list(tmp_path.iterdir()) == [path]


def test_save_credentials_replace_failure(tmp_path, monkeypatch):
    path = tmp_path / ".env"
    path.write_text("OTHER_KEY=preserve\n")

    def fail_replace(source, destination):
        raise OSError("Replacement failed")

    monkeypatch.setattr(Path, "replace", fail_replace)
    with pytest.raises(OSError, match="Replacement failed"):
        save_credentials(path, {"TRADEME_ACCESS_TOKEN": "new"})  # nosec B105 - mock credential
    assert path.read_text() == "OTHER_KEY=preserve\n"
    assert list(tmp_path.iterdir()) == [path]


async def test_token_exchange():
    session = MagicMock()
    result = MagicMock(status=200)
    result.text = AsyncMock(return_value="oauth_token=token%2B&oauth_token_secret=secret%26")
    session.post.return_value.__aenter__ = AsyncMock(return_value=result)
    assert await exchange(session, "RequestToken", "OAuth example", {"scope": "MyTradeMeRead"}) == ("token+", "secret&")
    call = session.post.call_args
    assert call.args[0] == "https://api.tmsandbox.co.nz/Oauth/RequestToken"
    assert call.kwargs["allow_redirects"] is False
    assert call.kwargs["params"] == {"scope": "MyTradeMeRead"}


async def test_token_error_does_not_expose_response():
    session = MagicMock()
    session.post.return_value.__aenter__ = AsyncMock(return_value=MagicMock(status=401))
    with pytest.raises(RuntimeError, match="HTTP 401"):
        await exchange(session, "AccessToken", "private-header")
