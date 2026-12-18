"""Template filling contracts: field mapping, asynchronous jobs and JPEG handoff."""

import pytest
from autohive_integrations_sdk import FetchResponse, HTTPError, ResultType

from canva.canva import canva

pytestmark = [pytest.mark.unit, pytest.mark.asyncio]


def response(data):
    return FetchResponse(status=200, headers={}, data=data)


async def test_dataset_preserves_field_names_and_types(mock_context):
    dataset = {"Candidate name": {"type": "text"}, "Portrait": {"type": "image"}}
    mock_context.fetch.return_value = response({"dataset": dataset})
    result = await canva.execute_action("get_brand_template_dataset", {"brand_template_id": "template/1"}, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data == {"dataset": dataset}
    mock_context.fetch.assert_awaited_once_with(
        "https://api.canva.com/rest/v1/brand-templates/template%2F1/dataset", method="GET"
    )


@pytest.mark.parametrize("body", [{"dataset": {}}, {}])
async def test_empty_dataset(mock_context, body):
    mock_context.fetch.return_value = response(body)
    result = await canva.execute_action("get_brand_template_dataset", {"brand_template_id": "template1"}, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data == {"dataset": {}}


@pytest.mark.parametrize("title", [None, "Candidate summary"])
async def test_fill_request(mock_context, title):
    data = {"Name": {"type": "text", "text": "Example candidate"}, "Portrait": {"type": "image", "asset_id": "asset1"}}
    inputs = {"brand_template_id": "template1", "data": data}
    if title is not None:
        inputs["title"] = title
    mock_context.fetch.return_value = response({"job": {"id": "job1", "status": "in_progress"}})
    result = await canva.execute_action("autofill_brand_template", inputs, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data == {"job_id": "job1", "status": "in_progress"}
    mock_context.fetch.assert_awaited_once_with("https://api.canva.com/rest/v1/autofills", method="POST", json=inputs)


@pytest.mark.parametrize(
    "data",
    [{}, {"Name": "value"}, {"Name": {"type": "text"}}, {"Photo": {"type": "image"}}, {"Name": {"type": "chart"}}],
)
async def test_invalid_fields_do_not_call_canva(mock_context, data):
    result = await canva.execute_action(
        "autofill_brand_template", {"brand_template_id": "template1", "data": data}, mock_context
    )
    assert result.type == ResultType.VALIDATION_ERROR
    mock_context.fetch.assert_not_awaited()


@pytest.mark.parametrize("status", ["in_progress", "success", "failed"])
async def test_poll_job_states(mock_context, status):
    job = {"id": "job1", "status": status}
    if status == "success":
        job["result"] = {"design": {"id": "design1", "title": "Candidate summary"}}
    if status == "failed":
        job["error"] = {"code": "autofill_error", "message": "Provider diagnostic"}
    mock_context.fetch.return_value = response({"job": job})
    result = await canva.execute_action("get_design_autofill_status", {"job_id": "job1"}, mock_context)
    mock_context.fetch.assert_awaited_once_with("https://api.canva.com/rest/v1/autofills/job1", method="GET")
    if status == "failed":
        assert result.type == ResultType.ACTION_ERROR
        assert "autofill_error" in result.result.message
    else:
        assert result.type == ResultType.ACTION
        assert result.result.data["status"] == status
        if status == "success":
            assert result.result.data["design"]["id"] == "design1"


@pytest.mark.parametrize(
    "action,inputs",
    [
        ("get_brand_template_dataset", {"brand_template_id": "template1"}),
        ("autofill_brand_template", {"brand_template_id": "template1", "data": {"Name": {"type": "text", "text": ""}}}),
        ("get_design_autofill_status", {"job_id": "job1"}),
    ],
)
async def test_http_errors_are_action_errors(mock_context, action, inputs):
    mock_context.fetch.side_effect = HTTPError(403, "private provider diagnostic")
    result = await canva.execute_action(action, inputs, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    assert "403" in result.result.message
    assert "private provider diagnostic" not in result.result.message


async def test_fill_then_export_jpeg(mock_context):
    mock_context.fetch.side_effect = [
        response({"job": {"id": "fill1", "status": "in_progress"}}),
        response({"job": {"id": "fill1", "status": "success", "result": {"design": {"id": "design1"}}}}),
        response({"job": {"id": "export1"}}),
        response({"job": {"status": "success", "urls": ["https://example.com/candidate.jpg"]}}),
    ]
    fill = await canva.execute_action(
        "autofill_brand_template",
        {"brand_template_id": "template1", "data": {"Name": {"type": "text", "text": "Example"}}},
        mock_context,
    )
    assert fill.type == ResultType.ACTION
    done = await canva.execute_action(
        "get_design_autofill_status", {"job_id": fill.result.data["job_id"]}, mock_context
    )
    assert done.type == ResultType.ACTION
    export = await canva.execute_action(
        "export_design", {"design_id": done.result.data["design"]["id"], "format": "jpg"}, mock_context
    )
    assert export.type == ResultType.ACTION
    downloaded = await canva.execute_action(
        "get_export_status", {"export_id": export.result.data["job_id"]}, mock_context
    )
    assert downloaded.type == ResultType.ACTION
    assert downloaded.result.data["urls"] == ["https://example.com/candidate.jpg"]
    assert mock_context.fetch.call_args_list[2].kwargs["json"] == {
        "design_id": "design1",
        "format": {"type": "jpg", "quality": 85},
    }


@pytest.mark.parametrize("status", ["success", "failed"])
async def test_create_can_return_terminal_job(mock_context, status):
    job = {"id": "fill1", "status": status}
    if status == "success":
        job["result"] = {"design": {"id": "design1"}}
    else:
        job["error"] = {"code": "autofill_error"}
    mock_context.fetch.return_value = response({"job": job})
    result = await canva.execute_action(
        "autofill_brand_template",
        {"brand_template_id": "template1", "data": {"Name": {"type": "text", "text": ""}}},
        mock_context,
    )
    if status == "success":
        assert result.type == ResultType.ACTION
        assert result.result.data["design"]["id"] == "design1"
        assert mock_context.fetch.call_args.kwargs["json"]["data"]["Name"]["text"] == ""
    else:
        assert result.type == ResultType.ACTION_ERROR


@pytest.mark.parametrize("profile", [{"display_name": "Example User"}, {}])
async def test_get_user_profile(mock_context, profile):
    mock_context.auth = {"auth_type": "PlatformOauth2", "credentials": {"access_token": "test-token"}}  # nosec B105
    mock_context.fetch.return_value = response({"profile": profile})
    result = await canva.execute_action("get_user_profile", {}, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data == {"profile": profile}
    mock_context.fetch.assert_awaited_once_with("https://api.canva.com/rest/v1/users/me/profile", method="GET")


async def test_get_user_profile_http_error(mock_context):
    mock_context.fetch.side_effect = HTTPError(401, "private diagnostic")
    result = await canva.execute_action("get_user_profile", {}, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    assert "401" in result.result.message
    assert "private diagnostic" not in result.result.message
