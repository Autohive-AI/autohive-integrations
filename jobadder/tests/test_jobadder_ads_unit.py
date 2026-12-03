import pytest
from autohive_integrations_sdk import FetchResponse, HTTPError
from autohive_integrations_sdk.integration import ResultType

from jobadder.jobadder import jobadder


pytestmark = pytest.mark.unit
BASE = "https://au-api.jobadder.com/v2"
AD = {"adId": 52, "state": "Draft", "title": "Engineer"}


class TestListJobAds:
    async def test_preserves_ad_state_dates_and_pagination(self, mock_context):
        ads = [
            {
                "adId": 42,
                "title": "Recruitment Coordinator",
                "state": "Posted",
                "postAt": "2026-11-02T00:00:00Z",
                "expireAt": "2026-12-02T00:00:00Z",
            },
            {"adId": 43, "title": "Office Manager", "state": "Draft", "expireAt": None},
        ]
        links = {"next": "https://au-api.jobadder.com/v2/jobads?offset=6&limit=2"}
        mock_context.fetch.return_value = FetchResponse(
            status=200, headers={}, data={"items": ads, "totalCount": 9, "links": links}
        )

        result = await jobadder.execute_action("list_job_ads", {"offset": 4, "limit": 2}, mock_context)

        assert result.type == ResultType.ACTION
        assert result.result.data == {"job_ads": ads, "total_count": 9, "links": links}
        mock_context.fetch.assert_awaited_once_with(
            "https://au-api.jobadder.com/v2/jobads", method="GET", params={"offset": 4, "limit": 2}
        )

    @pytest.mark.parametrize(("inputs", "sent_limit", "total"), [({}, 100, 0), ({"limit": 0}, 0, 12)])
    async def test_empty_and_count_only_responses(self, mock_context, inputs, sent_limit, total):
        mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data={"totalCount": total})

        result = await jobadder.execute_action("list_job_ads", inputs, mock_context)

        assert result.type == ResultType.ACTION
        assert result.result.data == {"job_ads": [], "total_count": total, "links": {}}
        mock_context.fetch.assert_awaited_once_with(
            "https://au-api.jobadder.com/v2/jobads", method="GET", params={"offset": 0, "limit": sent_limit}
        )

    async def test_permission_error(self, mock_context):
        mock_context.fetch.side_effect = HTTPError(403, "Job ad access denied")

        result = await jobadder.execute_action("list_job_ads", {}, mock_context)

        assert result.type == ResultType.ACTION_ERROR
        assert "Job ad access denied" in result.result.message


class TestGetJobAd:
    @pytest.mark.parametrize("description", ["<p>Applications close on 2 December.</p>", None])
    async def test_returns_provider_ad_details(self, mock_context, description):
        ad = {
            "adId": 42,
            "title": "Recruitment Coordinator",
            "summary": "Join our recruitment team.",
            "bulletPoints": ["Full time"],
            "description": description,
            "expireAt": "2026-12-02T00:00:00Z",
        }
        mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data=ad)

        result = await jobadder.execute_action("get_job_ad", {"ad_id": 42}, mock_context)

        assert result.type == ResultType.ACTION
        assert result.result.data == {"job_ad": ad}
        mock_context.fetch.assert_awaited_once_with("https://au-api.jobadder.com/v2/jobads/42", method="GET")

    @pytest.mark.parametrize("inputs", [{}, {"ad_id": 0}])
    async def test_requires_a_positive_ad_id(self, mock_context, inputs):
        result = await jobadder.execute_action("get_job_ad", inputs, mock_context)

        assert result.type == ResultType.VALIDATION_ERROR
        mock_context.fetch.assert_not_awaited()

    async def test_missing_ad_returns_action_error(self, mock_context):
        mock_context.fetch.side_effect = HTTPError(404, "Job ad not found")

        result = await jobadder.execute_action("get_job_ad", {"ad_id": 42}, mock_context)

        assert result.type == ResultType.ACTION_ERROR
        assert "Job ad not found" in result.result.message


async def test_create_job_ad_draft_maps_write_fields(mock_context):
    mock_context.fetch.return_value = FetchResponse(status=201, headers={}, data=AD)
    result = await jobadder.execute_action(
        "create_job_ad_draft",
        {
            "title": "Engineer",
            "owner_user_id": 8,
            "job_id": 11,
            "reference": "ENG-11",
            "summary": "Build APIs",
            "bullet_points": ["Remote"],
            "description": "Design and maintain APIs.",
        },
        mock_context,
    )

    assert result.type == ResultType.ACTION
    assert result.result.data == {"job_ad": AD}
    mock_context.fetch.assert_awaited_once_with(
        f"{BASE}/jobads",
        method="POST",
        headers={"Content-Type": "application/json"},
        json={
            "title": "Engineer",
            "ownerUserId": 8,
            "jobId": 11,
            "reference": "ENG-11",
            "summary": "Build APIs",
            "bulletPoints": ["Remote"],
            "description": "Design and maintain APIs.",
        },
    )


@pytest.mark.parametrize("status", [200, 204])
async def test_update_job_ad_draft_sends_only_supplied_fields_and_handles_empty_response(mock_context, status):
    mock_context.fetch.return_value = FetchResponse(status=status, headers={}, data=None)
    result = await jobadder.execute_action(
        "update_job_ad_draft", {"ad_id": 52, "summary": None, "bullet_points": []}, mock_context
    )

    assert result.type == ResultType.ACTION
    assert result.result.data == {"updated": True, "ad_id": 52}
    mock_context.fetch.assert_awaited_once_with(
        f"{BASE}/jobads/52",
        method="PUT",
        headers={"Content-Type": "application/json"},
        json={"summary": None, "bulletPoints": []},
    )


async def test_update_job_ad_draft_rejects_empty_body(mock_context):
    result = await jobadder.execute_action("update_job_ad_draft", {"ad_id": 52}, mock_context)

    assert result.type == ResultType.ACTION_ERROR
    assert "at least one job ad field" in result.result.message
    mock_context.fetch.assert_not_awaited()


@pytest.mark.parametrize(
    "action,suffix", [("list_job_ad_applications", ""), ("list_job_ad_active_applications", "/active")]
)
async def test_list_job_ad_applications_uses_ad_id_and_pagination(mock_context, action, suffix):
    applications = [{"applicationId": 31}]
    links = {"next": f"{BASE}/jobads/52/applications{suffix}?Offset=3&Limit=1"}
    mock_context.fetch.return_value = FetchResponse(
        status=200, headers={}, data={"items": applications, "totalCount": 4, "links": links}
    )
    result = await jobadder.execute_action(action, {"ad_id": 52, "offset": 2, "limit": 1}, mock_context)

    assert result.type == ResultType.ACTION
    assert result.result.data == {"applications": applications, "total_count": 4, "links": links}
    mock_context.fetch.assert_awaited_once_with(
        f"{BASE}/jobads/52/applications{suffix}", method="GET", params={"offset": 2, "limit": 1}
    )


@pytest.mark.parametrize(
    "action, inputs",
    [
        ("create_job_ad_draft", {"title": "Engineer"}),
        ("create_job_ad_draft", {"title": "", "owner_user_id": 8}),
        ("update_job_ad_draft", {"ad_id": 52, "title": "A" * 81}),
        ("update_job_ad_draft", {"ad_id": 52, "job_id": None}),
        ("list_job_ad_applications", {"ad_id": "52"}),
        ("list_job_ad_active_applications", {}),
    ],
)
async def test_job_ad_inputs_are_validated_before_request(mock_context, action, inputs):
    result = await jobadder.execute_action(action, inputs, mock_context)

    assert result.type == ResultType.VALIDATION_ERROR
    mock_context.fetch.assert_not_awaited()


@pytest.mark.parametrize(
    "action, inputs",
    [
        ("create_job_ad_draft", {"title": "Engineer", "owner_user_id": 8}),
        ("update_job_ad_draft", {"ad_id": 52, "title": "Engineer"}),
        ("list_job_ad_applications", {"ad_id": 52}),
        ("list_job_ad_active_applications", {"ad_id": 52}),
    ],
)
async def test_job_ad_actions_return_provider_error(mock_context, action, inputs):
    mock_context.fetch.side_effect = HTTPError(403, "JobAdder denied job ad access")
    result = await jobadder.execute_action(action, inputs, mock_context)

    assert result.type == ResultType.ACTION_ERROR
    assert "JobAdder denied job ad access" in result.result.message
