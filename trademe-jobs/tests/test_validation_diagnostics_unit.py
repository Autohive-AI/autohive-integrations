import pytest
from autohive_integrations_sdk import FetchResponse
from autohive_integrations_sdk.integration import ResultType

from trademe_jobs import api_error, trademe_jobs

pytestmark = pytest.mark.unit


def test_validation_details_redact_secrets_and_ignore_request():
    error = api_error(
        400,
        {
            "Request": "DO_NOT_DISPLAY",
            "ErrorDescription": "Invalid credential sample-private",
            "Errors": [{"Code": "TooLong", "Message": "Reference too long"}],
        },
        ["sample-private"],
        "sandbox (https://api.tmsandbox.co.nz)",
    )
    assert "HTTP 400" in error.message and "TooLong" in error.message
    assert "Reference too long" in error.message and "sample-private" not in error.message
    assert "DO_NOT_DISPLAY" not in error.message


@pytest.mark.parametrize("field,limit", [("ReferenceId", 20), ("PayAndBenefits", 50)])
async def test_listing_lengths_rejected_before_request(mock_context, field, limit):
    result = await trademe_jobs.execute_action(
        "validate_position",
        {
            "title": "Test",
            "position_listings": [{field: "x" * (limit + 1)}],
        },
        mock_context,
    )
    assert result.type != ResultType.ACTION
    mock_context.fetch.assert_not_awaited()


async def test_validation_connection_metadata_and_immutable_dry_run(mock_context):
    mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data={"Position": None})
    result = await trademe_jobs.execute_action("validate_position", {"title": "Test"}, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data["connection"] == {
        "environment": "sandbox",
        "api_host": "https://api.tmsandbox.co.nz",
    }
    assert mock_context.fetch.call_args.kwargs["params"] == {"dry_run": "true"}


@pytest.mark.parametrize("field", ["consumer_key", "consumer_secret", "access_token", "access_token_secret"])
async def test_missing_required_credentials_never_fetch(mock_context, field):
    del mock_context.auth["credentials"][field]
    result = await trademe_jobs.execute_action("list_companies", {}, mock_context)
    assert result.type != ResultType.ACTION
    mock_context.fetch.assert_not_awaited()
