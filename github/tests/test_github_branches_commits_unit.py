import pytest
from autohive_integrations_sdk import FetchResponse
from autohive_integrations_sdk.integration import ResultType

from github import github

pytestmark = pytest.mark.unit

SAMPLE_COMMIT = {
    "sha": "abc123def456",
    "commit": {
        "author": {"name": "Octocat", "email": "octocat@github.com", "date": "2021-01-01T00:00:00Z"},
        "committer": {"name": "Octocat", "email": "octocat@github.com", "date": "2021-01-01T00:00:00Z"},
        "message": "Initial commit",
    },
    "html_url": "https://github.com/octocat/Hello-World/commit/abc123",
    "stats": {"additions": 10, "deletions": 2, "total": 12},
    "files": [],
}

SAMPLE_BRANCH = {
    "name": "main",
    "protected": True,
    "commit": {"sha": "abc123", "url": "https://api.github.com/repos/octocat/Hello-World/commits/abc123"},
    "protection": {},
}

# ---- Commit Actions ----


class TestGetCommit:
    @pytest.mark.asyncio
    async def test_returns_commit_data(self, mock_context):
        mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data=SAMPLE_COMMIT)

        result = await github.execute_action(
            "get_commit", {"owner": "octocat", "repo": "Hello-World", "sha": "abc123def456"}, mock_context
        )

        assert result.result.data["sha"] == "abc123def456"
        assert result.result.data["message"] == "Initial commit"
        assert result.result.data["author"]["name"] == "Octocat"

    @pytest.mark.asyncio
    async def test_url_includes_sha(self, mock_context):
        mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data=SAMPLE_COMMIT)

        await github.execute_action(
            "get_commit", {"owner": "octocat", "repo": "Hello-World", "sha": "abc123def456"}, mock_context
        )

        url = mock_context.fetch.call_args.args[0]
        assert "commits/abc123def456" in url

    @pytest.mark.asyncio
    async def test_exception_returns_action_error(self, mock_context):
        mock_context.fetch.side_effect = Exception("Commit not found")

        result = await github.execute_action(
            "get_commit", {"owner": "octocat", "repo": "Hello-World", "sha": "bad_sha"}, mock_context
        )

        assert result.type == ResultType.ACTION_ERROR

    @pytest.mark.asyncio
    async def test_null_author_does_not_crash(self, mock_context):
        commit_with_null_author = {
            "sha": "deadbeef",
            "commit": {
                "author": None,
                "committer": {"name": "Octocat", "email": "octocat@github.com", "date": "2021-01-01T00:00:00Z"},
                "message": "Orphan commit",
            },
            "html_url": "https://github.com/octocat/Hello-World/commit/deadbeef",
        }
        mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data=commit_with_null_author)

        result = await github.execute_action(
            "get_commit", {"owner": "octocat", "repo": "Hello-World", "sha": "deadbeef"}, mock_context
        )

        assert result.type == ResultType.ACTION
        assert result.result.data["author"] == {"name": None, "email": None, "date": None}


class TestListCommits:
    @pytest.mark.asyncio
    async def test_returns_list(self, mock_context):
        mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data=[SAMPLE_COMMIT])

        result = await github.execute_action("list_commits", {"owner": "octocat", "repo": "Hello-World"}, mock_context)

        assert isinstance(result.result.data, list)
        assert result.result.data[0]["sha"] == "abc123def456"
        assert "author" not in mock_context.fetch.call_args.kwargs["params"]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("author", ["octocat", "octocat@github.com"])
    async def test_author_filter_preserved_across_pages(self, mock_context, author):
        mock_context.fetch.side_effect = [
            FetchResponse(status=200, headers={}, data=[SAMPLE_COMMIT] * 100),
            FetchResponse(status=200, headers={}, data=[SAMPLE_COMMIT]),
        ]

        result = await github.execute_action(
            "list_commits",
            {
                "owner": "octocat",
                "repo": "Hello-World",
                "author": author,
                "sha": "feature-work",
                "path": "README.md",
                "since": "2021-01-01T00:00:00Z",
                "until": "2021-01-02T00:00:00Z",
                "max_pages": 2,
            },
            mock_context,
        )

        assert result.type == ResultType.ACTION
        assert len(result.result.data) == 101
        assert mock_context.fetch.call_count == 2
        for call in mock_context.fetch.call_args_list:
            assert call.kwargs["params"]["author"] == author
            assert call.kwargs["params"]["sha"] == "feature-work"
            assert call.kwargs["params"]["path"] == "README.md"
            assert call.kwargs["params"]["since"] == "2021-01-01T00:00:00Z"
            assert call.kwargs["params"]["until"] == "2021-01-02T00:00:00Z"

    @pytest.mark.asyncio
    async def test_author_without_matching_commits_returns_empty_list(self, mock_context):
        mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data=[])

        result = await github.execute_action(
            "list_commits", {"owner": "octocat", "repo": "Hello-World", "author": "another-user"}, mock_context
        )

        assert result.type == ResultType.ACTION
        assert result.result.data == []
        assert mock_context.fetch.call_args.kwargs["params"]["author"] == "another-user"

    @pytest.mark.asyncio
    async def test_filters_applied_to_params(self, mock_context):
        mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data=[])

        await github.execute_action(
            "list_commits",
            {"owner": "octocat", "repo": "Hello-World", "sha": "main", "since": "2021-01-01T00:00:00Z"},
            mock_context,
        )

        params = mock_context.fetch.call_args.kwargs["params"]
        assert params["sha"] == "main"
        assert params["since"] == "2021-01-01T00:00:00Z"

    @pytest.mark.asyncio
    async def test_null_author_does_not_crash(self, mock_context):
        # Repro for the Raygun "Unhandled" Lambda error: GitHub returns
        # commit.commit.author = null for commits whose email isn't linked
        # to a GitHub user. Previously this raised TypeError mid-action.
        commit_with_null_author = {
            "sha": "deadbeef",
            "commit": {
                "author": None,
                "committer": {"name": "Octocat", "email": "octocat@github.com", "date": "2021-01-01T00:00:00Z"},
                "message": "Orphan commit",
            },
            "html_url": "https://github.com/octocat/Hello-World/commit/deadbeef",
        }
        mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data=[commit_with_null_author])

        result = await github.execute_action("list_commits", {"owner": "octocat", "repo": "Hello-World"}, mock_context)

        assert result.type == ResultType.ACTION
        assert result.result.data[0]["author"] == {"name": None, "email": None, "date": None}
        assert result.result.data[0]["committer"]["name"] == "Octocat"

    @pytest.mark.asyncio
    async def test_null_committer_does_not_crash(self, mock_context):
        commit_with_null_committer = {
            "sha": "deadbeef",
            "commit": {
                "author": {"name": "Octocat", "email": "octocat@github.com", "date": "2021-01-01T00:00:00Z"},
                "committer": None,
                "message": "Bot commit",
            },
            "html_url": "https://github.com/octocat/Hello-World/commit/deadbeef",
        }
        mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data=[commit_with_null_committer])

        result = await github.execute_action("list_commits", {"owner": "octocat", "repo": "Hello-World"}, mock_context)

        assert result.type == ResultType.ACTION
        assert result.result.data[0]["committer"] == {"name": None, "email": None, "date": None}

    @pytest.mark.asyncio
    async def test_cancelled_error_returns_action_error(self, mock_context):
        # Simulates the Lambda runtime cancelling the task (e.g., timeout).
        # CancelledError is a BaseException, not Exception — without explicit
        # handling it bypasses the decorator and the Lambda returns "Unhandled".
        import asyncio as _asyncio

        mock_context.fetch.side_effect = _asyncio.CancelledError()

        result = await github.execute_action("list_commits", {"owner": "octocat", "repo": "Hello-World"}, mock_context)

        assert result.type == ResultType.ACTION_ERROR
        assert "cancelled" in result.result.message.lower()

    @pytest.mark.asyncio
    async def test_max_pages_cap_stops_unbounded_pagination(self, mock_context):
        # Each page returns a full 100 items so paginated_fetch would keep going
        # forever; the max_pages cap must stop it and surface a TimeoutError
        # which the decorator turns into an ActionError.
        full_page = [SAMPLE_COMMIT] * 100
        mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data=full_page)

        result = await github.execute_action(
            "list_commits",
            {"owner": "octocat", "repo": "Hello-World", "max_pages": 2},
            mock_context,
        )

        assert result.type == ResultType.ACTION_ERROR
        assert "2 pages" in result.result.message
        assert mock_context.fetch.call_count == 2

    @pytest.mark.asyncio
    async def test_default_max_pages_is_ten(self, mock_context):
        # When the caller omits max_pages, the default cap of 10 must apply.
        full_page = [SAMPLE_COMMIT] * 100
        mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data=full_page)

        result = await github.execute_action(
            "list_commits",
            {"owner": "octocat", "repo": "Hello-World"},
            mock_context,
        )

        assert result.type == ResultType.ACTION_ERROR
        assert mock_context.fetch.call_count == 10

    @pytest.mark.asyncio
    async def test_completes_under_cap_without_firing(self, mock_context):
        # Regression guard: 3 pages of data with cap of 10 must complete
        # naturally and return all items. Catches off-by-one bugs where the
        # cap fires one iteration too early and silently returns short data.
        full_page = [SAMPLE_COMMIT] * 100
        last_partial = [SAMPLE_COMMIT] * 30
        mock_context.fetch.side_effect = [
            FetchResponse(status=200, headers={}, data=full_page),
            FetchResponse(status=200, headers={}, data=full_page),
            FetchResponse(status=200, headers={}, data=last_partial),
        ]

        result = await github.execute_action(
            "list_commits",
            {"owner": "octocat", "repo": "Hello-World"},
            mock_context,
        )

        assert result.type == ResultType.ACTION
        assert len(result.result.data) == 230
        assert mock_context.fetch.call_count == 3


# ---- Branch Actions ----


class TestGetBranch:
    @pytest.mark.asyncio
    async def test_returns_branch_data(self, mock_context):
        mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data=SAMPLE_BRANCH)

        result = await github.execute_action(
            "get_branch", {"owner": "octocat", "repo": "Hello-World", "branch": "main"}, mock_context
        )

        assert result.result.data["name"] == "main"
        assert result.result.data["protected"] is True

    @pytest.mark.asyncio
    async def test_url_includes_branch_name(self, mock_context):
        mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data=SAMPLE_BRANCH)

        await github.execute_action(
            "get_branch", {"owner": "octocat", "repo": "Hello-World", "branch": "main"}, mock_context
        )

        url = mock_context.fetch.call_args.args[0]
        assert "branches/main" in url

    @pytest.mark.asyncio
    async def test_exception_returns_action_error(self, mock_context):
        mock_context.fetch.side_effect = Exception("Branch not found")

        result = await github.execute_action(
            "get_branch", {"owner": "octocat", "repo": "Hello-World", "branch": "nonexistent"}, mock_context
        )

        assert result.type == ResultType.ACTION_ERROR


class TestListBranches:
    @pytest.mark.asyncio
    async def test_returns_branches(self, mock_context):
        mock_context.fetch.return_value = FetchResponse(status=200, headers={}, data=[SAMPLE_BRANCH])

        result = await github.execute_action("list_branches", {"owner": "octocat", "repo": "Hello-World"}, mock_context)

        assert isinstance(result.result.data, list)
        assert result.result.data[0]["name"] == "main"


class TestCreateBranch:
    @pytest.mark.asyncio
    async def test_creates_branch(self, mock_context):
        mock_context.fetch.return_value = FetchResponse(
            status=201,
            headers={},
            data={
                "ref": "refs/heads/new-branch",
                "url": "https://api.github.com/repos/octocat/Hello-World/git/refs/heads/new-branch",
                "object": {"sha": "abc123", "type": "commit", "url": "https://..."},
            },
        )

        result = await github.execute_action(
            "create_branch",
            {"owner": "octocat", "repo": "Hello-World", "branch_name": "new-branch", "sha": "abc123"},
            mock_context,
        )

        assert result.result.data["ref"] == "refs/heads/new-branch"
        assert result.result.data["object"]["sha"] == "abc123"

    @pytest.mark.asyncio
    async def test_payload_contains_ref_and_sha(self, mock_context):
        mock_context.fetch.return_value = FetchResponse(
            status=201,
            headers={},
            data={"ref": "refs/heads/nb", "url": "", "object": {"sha": "abc", "type": "commit", "url": ""}},
        )

        await github.execute_action(
            "create_branch",
            {"owner": "octocat", "repo": "Hello-World", "branch_name": "nb", "sha": "abc"},
            mock_context,
        )

        payload = mock_context.fetch.call_args.kwargs["json"]
        assert payload["ref"] == "refs/heads/nb"
        assert payload["sha"] == "abc"


class TestDeleteBranch:
    @pytest.mark.asyncio
    async def test_delete_returns_deleted_true(self, mock_context):
        mock_context.fetch.return_value = FetchResponse(status=204, headers={}, data=None)

        result = await github.execute_action(
            "delete_branch", {"owner": "octocat", "repo": "Hello-World", "branch": "old-branch"}, mock_context
        )

        assert result.result.data["deleted"] is True
        assert result.result.data["branch"] == "old-branch"


class TestGetBranchProtection:
    @pytest.mark.asyncio
    async def test_returns_protection_data(self, mock_context):
        mock_context.fetch.return_value = FetchResponse(
            status=200,
            headers={},
            data={
                "required_status_checks": {"contexts": ["ci/test"]},
                "enforce_admins": {"enabled": True},
                "required_pull_request_reviews": {
                    "required_approving_review_count": 1,
                    "dismiss_stale_reviews": False,
                    "require_code_owner_reviews": False,
                },
                "restrictions": None,
            },
        )

        result = await github.execute_action(
            "get_branch_protection", {"owner": "octocat", "repo": "Hello-World", "branch": "main"}, mock_context
        )

        assert result.result.data["enabled"] is True
        assert result.result.data["enforce_admins"] is True

    @pytest.mark.asyncio
    async def test_exception_returns_action_error(self, mock_context):
        mock_context.fetch.side_effect = Exception("Branch has no protection rules")

        result = await github.execute_action(
            "get_branch_protection", {"owner": "octocat", "repo": "Hello-World", "branch": "main"}, mock_context
        )

        assert result.type == ResultType.ACTION_ERROR
        assert "Branch protection not available" in result.result.message


class TestDiffBranchToBranch:
    @pytest.mark.asyncio
    async def test_returns_diff_data(self, mock_context):
        mock_context.fetch.return_value = FetchResponse(
            status=200,
            headers={},
            data={
                "status": "ahead",
                "ahead_by": 3,
                "behind_by": 0,
                "total_commits": 3,
                "commits": [],
                "files": [],
            },
        )

        result = await github.execute_action(
            "diff_branch_to_branch",
            {"owner": "octocat", "repo": "Hello-World", "base_branch": "main", "head_branch": "feature"},
            mock_context,
        )

        assert result.result.data["status"] == "ahead"
        assert result.result.data["ahead_by"] == 3

    @pytest.mark.asyncio
    async def test_url_contains_compare(self, mock_context):
        mock_context.fetch.return_value = FetchResponse(
            status=200,
            headers={},
            data={"status": "identical", "ahead_by": 0, "behind_by": 0, "total_commits": 0, "commits": [], "files": []},
        )

        await github.execute_action(
            "diff_branch_to_branch",
            {"owner": "octocat", "repo": "Hello-World", "base_branch": "main", "head_branch": "feature"},
            mock_context,
        )

        url = mock_context.fetch.call_args.args[0]
        assert "compare/main...feature" in url


class TestDiffBranchToBranchNullAuthor:
    """Deleted accounts and some bot commits come back with a null author."""

    @pytest.mark.asyncio
    async def test_null_author_does_not_crash(self, mock_context):
        # Regression: diff_branch_to_branch indexed commit["commit"]["author"]["name"]
        # directly — the same crash list_commits was fixed for in 2.4.0.
        mock_context.fetch.return_value = FetchResponse(
            status=200,
            headers={},
            data={
                "status": "ahead",
                "ahead_by": 1,
                "behind_by": 0,
                "total_commits": 1,
                "commits": [
                    {
                        "sha": "abc123",
                        "html_url": "https://github.com/octocat/Hello-World/commit/abc123",
                        "commit": {"author": None, "message": "Bot commit"},
                    }
                ],
                "files": [],
            },
        )

        result = await github.execute_action(
            "diff_branch_to_branch",
            {"owner": "octocat", "repo": "Hello-World", "base_branch": "main", "head_branch": "dev"},
            mock_context,
        )

        assert result.type == ResultType.ACTION
        commit = result.result.data["commits"][0]
        assert commit["author"]["name"] is None
        assert commit["author"]["email"] is None
        assert commit["message"] == "Bot commit"

    @pytest.mark.asyncio
    async def test_missing_commit_object_does_not_crash(self, mock_context):
        mock_context.fetch.return_value = FetchResponse(
            status=200,
            headers={},
            data={
                "status": "ahead",
                "ahead_by": 1,
                "behind_by": 0,
                "total_commits": 1,
                "commits": [{"sha": "abc123"}],
                "files": [],
            },
        )

        result = await github.execute_action(
            "diff_branch_to_branch",
            {"owner": "octocat", "repo": "Hello-World", "base_branch": "main", "head_branch": "dev"},
            mock_context,
        )

        assert result.type == ResultType.ACTION
        assert result.result.data["commits"][0]["message"] is None
