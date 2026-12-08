import pytest
from autohive_integrations_sdk import FetchResponse
from autohive_integrations_sdk.integration import ResultType

from trademe_jobs import trademe_jobs

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("name", ["Autohive Sandbox Testing", "  Autohive Sandbox Testing  "])
async def test_create_company_request(mock_context, name):
    company = {"CompanyId": 123, "CompanyName": "Autohive Sandbox Testing", "IsCompanyOwner": True}
    mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data=company)
    result = await trademe_jobs.execute_action("create_company", {"company_name": name}, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data["company"] == company
    call = mock_context.fetch.call_args
    assert call.args[0] == "https://api.tmsandbox.co.nz/v1/Jobs/Companies.json"
    assert call.kwargs["method"] == "POST"
    assert call.kwargs["json"] == {"CompanyName": "Autohive Sandbox Testing"}
    assert call.kwargs["params"] == {}
    mock_context.fetch.assert_awaited_once()


@pytest.mark.parametrize("inputs", [{}, {"company_name": ""}, {"company_name": "   "}])
async def test_invalid_company_name_never_fetches(mock_context, inputs):
    result = await trademe_jobs.execute_action("create_company", inputs, mock_context)
    assert result.type != ResultType.ACTION
    mock_context.fetch.assert_not_awaited()


async def test_existing_company_returned_without_claiming_created(mock_context):
    company = {"CompanyId": 123, "CompanyName": "Existing company", "IsCompanyOwner": True}
    mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data=company)
    result = await trademe_jobs.execute_action("create_company", {"company_name": "Requested name"}, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data["company"] == company


async def test_company_access_denied(mock_context):
    mock_context.fetch.return_value = FetchResponse(status=403, headers={}, data={"private": "hidden"})
    result = await trademe_jobs.execute_action("create_company", {"company_name": "Test"}, mock_context)
    assert result.type != ResultType.ACTION
    assert "hidden" not in str(result)


@pytest.mark.parametrize("data", [{}, {"CompanyId": 0}, {"CompanyId": "123"}])
async def test_invalid_company_response(mock_context, data):
    mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data=data)
    result = await trademe_jobs.execute_action("create_company", {"company_name": "Test"}, mock_context)
    assert result.type != ResultType.ACTION
