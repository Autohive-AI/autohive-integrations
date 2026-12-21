"""
GitHub integration - Search actions - code, commits, issues, PRs, repositories, users, and orgs.

Seven actions sit on top of four Search API endpoints:

===========================  ==========================  ===============================
Action                       Endpoint                    Injected qualifier
===========================  ==========================  ===============================
``search_code``              ``GET /search/code``        --
``search_commits_by_query``           ``GET /search/commits``     --
``search_issues``            ``GET /search/issues``      ``is:issue``
``search_pull_requests_by_query``     ``GET /search/issues``      ``is:pr``
``search_repositories``      ``GET /search/repositories``--
``search_users``             ``GET /search/users``       ``type:user``
``search_orgs``              ``GET /search/users``       ``type:org``
===========================  ==========================  ===============================

There is no ``/search/orgs`` endpoint — it returns 404. Organizations are found
through ``/search/users`` with ``type:org``, which is why ``search_orgs`` and
``search_users`` share an endpoint the same way ``search_issues`` and
``search_pull_requests_by_query`` do.

Search is rate limited far more tightly than the rest of the REST API: 30
requests/minute for authenticated callers, and only 10/minute for code search.
Every query is also capped at 1000 results however far you paginate, so each
action returns ``total_count`` (the true match count) and ``capped`` alongside
the items.

Reference: https://docs.github.com/en/rest/search/search
"""

from autohive_integrations_sdk import ActionHandler, ActionResult, ExecutionContext
from typing import Dict, Any, Callable, Optional, Sequence
from datetime import datetime, timedelta, timezone

from github import github
from helpers import GitHubAPI, handle_github_errors, _commit_summary, _parse_iso_utc

# 100 results per page, so 10 pages covers the Search API's 1000-result ceiling.
# Without an explicit limit we stay at the helper's conservative default rather
# than burning the 30 req/min search budget on an open-ended query.
_RESULTS_PER_PAGE = 100
_DEFAULT_MAX_PAGES = 3
_MAX_PAGES_CAP = 10

# Qualifiers that already pin a /search/issues query to one result type. If the
# caller supplied any of these we leave the query alone rather than appending a
# second, contradictory one (e.g. "is:pr is:issue" matches nothing).
_ISSUE_TYPE_QUALIFIERS = (
    "is:issue",
    "is:pr",
    "is:pull-request",
    "type:issue",
    "type:pr",
    "type:pull-request",
)

# Same idea for /search/users, which returns personal accounts and
# organizations together unless the query narrows it.
_ACCOUNT_TYPE_QUALIFIERS = ("type:user", "type:org", "type:organization")


def _with_qualifier(query: str, qualifier: str, equivalents: Sequence[str]) -> str:
    """Append ``qualifier`` to ``query`` unless the caller already scoped it.

    ``equivalents`` lists every qualifier that answers the same question, so a
    user who writes their own ``is:pr`` isn't handed ``is:pr is:pr``.
    A leading ``-`` is stripped before comparing: an explicit ``-is:pr`` is
    still the caller taking control of the result type.
    """
    wanted = {token.lower() for token in equivalents}
    for token in (query or "").split():
        if token.lower().lstrip("-") in wanted:
            return query
    return f"{query} {qualifier}".strip() if query else qualifier


def _max_pages_for(limit: Optional[int]) -> int:
    """Pick a page budget that can actually satisfy ``limit``.

    ``GitHubAPI.search`` defaults to 3 pages to protect the search rate limit,
    which would silently truncate a caller asking for 500 results.
    """
    if not limit:
        return _DEFAULT_MAX_PAGES
    pages = -(-int(limit) // _RESULTS_PER_PAGE)
    return max(1, min(_MAX_PAGES_CAP, pages))


async def _run_search(
    context: ExecutionContext,
    endpoint: str,
    query: str,
    sort: Optional[str] = None,
    order: Optional[str] = None,
    limit: Optional[int] = None,
) -> Dict[str, Any]:
    """Run one Search API query.

    Takes sort/order/limit explicitly rather than the whole ``inputs`` dict so
    each action reads them via ``inputs.get(...)`` inside ``execute``, which is
    the only place the config-sync checker looks for input usage.
    """
    return await GitHubAPI.search(
        context,
        endpoint,
        query,
        sort=sort,
        order=order,
        limit=limit,
        max_pages=_max_pages_for(limit),
    )


def _search_result(results: Dict[str, Any], shaper: Callable[[Dict[str, Any]], Dict[str, Any]]) -> ActionResult:
    """Wrap shaped items in the envelope every search action returns.

    ``total_count`` is GitHub's true match count, which can be far larger than
    the items returned — ``capped`` flags exactly that case so a workflow can
    tell "1000 results" from "the first 1000 of 50,000".
    """
    return ActionResult(
        data={
            "total_count": results.get("total_count", 0),
            "incomplete_results": results.get("incomplete_results", False),
            "capped": results.get("capped", False),
            "items": [shaper(item) for item in results.get("items", [])],
        },
        cost_usd=0.0,
    )


# =============================================================================
# RESULT SHAPING
# =============================================================================


def _repo_full_name(item: Dict[str, Any]) -> Optional[str]:
    """Best-effort ``owner/repo`` for a search hit.

    Code and commit hits embed a full repository object; issue and PR hits only
    carry ``repository_url`` (``https://api.github.com/repos/owner/repo``), so
    the name is recovered from the tail of that URL.
    """
    repository = item.get("repository") or {}
    if repository.get("full_name"):
        return repository["full_name"]

    repository_url = item.get("repository_url") or ""
    marker = "/repos/"
    if marker in repository_url:
        return repository_url.split(marker, 1)[1] or None
    return None


def _account_summary(user: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    # GitHub nulls the actor on commits and issues from deleted accounts.
    if not user:
        return None
    return {"login": user.get("login"), "avatar_url": user.get("avatar_url")}


def _shape_repository(repo: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": repo.get("id"),
        "name": repo.get("name"),
        "full_name": repo.get("full_name"),
        "owner": _account_summary(repo.get("owner")),
        "description": repo.get("description"),
        "language": repo.get("language"),
        "stars": repo.get("stargazers_count"),
        "forks": repo.get("forks_count"),
        "open_issues": repo.get("open_issues_count"),
        "topics": repo.get("topics") or [],
        "private": repo.get("private"),
        "updated_at": repo.get("updated_at"),
        "url": repo.get("html_url"),
    }


def _shape_issue(item: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "number": item.get("number"),
        "title": item.get("title"),
        "state": item.get("state"),
        "author": _account_summary(item.get("user")),
        "repository": _repo_full_name(item),
        "labels": [label.get("name") for label in (item.get("labels") or [])],
        "comments": item.get("comments"),
        "created_at": item.get("created_at"),
        "updated_at": item.get("updated_at"),
        "url": item.get("html_url"),
    }


def _shape_pull_request(item: Dict[str, Any]) -> Dict[str, Any]:
    # /search/issues returns PRs in the issue shape; the PR-only extras live in
    # the nested "pull_request" object rather than at the top level.
    pull_request = item.get("pull_request") or {}
    shaped = _shape_issue(item)
    shaped["draft"] = item.get("draft")
    shaped["merged_at"] = pull_request.get("merged_at")
    return shaped


def _shape_code(item: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "name": item.get("name"),
        "path": item.get("path"),
        "sha": item.get("sha"),
        "repository": _repo_full_name(item),
        "url": item.get("html_url"),
    }


def _shape_account(item: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "login": item.get("login"),
        "id": item.get("id"),
        "type": item.get("type"),
        "avatar_url": item.get("avatar_url"),
        "url": item.get("html_url"),
    }


def _shape_commit(item: Dict[str, Any]) -> Dict[str, Any]:
    shaped = _commit_summary(item)
    shaped["repository"] = _repo_full_name(item)
    return shaped


# =============================================================================
# ACTIONS
# =============================================================================


@github.action("search_code")
class SearchCode(ActionHandler):
    """Search file contents across GitHub."""

    @handle_github_errors("search_code")
    async def execute(self, inputs: Dict[str, Any], context: ExecutionContext):
        results = await _run_search(
            context,
            "code",
            inputs["query"],
            sort=inputs.get("sort"),
            order=inputs.get("order"),
            limit=inputs.get("limit"),
        )
        return _search_result(results, _shape_code)


@github.action("search_commits_by_query")
class SearchCommitsByQuery(ActionHandler):
    """Search commit messages and metadata across GitHub."""

    @handle_github_errors("search_commits_by_query")
    async def execute(self, inputs: Dict[str, Any], context: ExecutionContext):
        results = await _run_search(
            context,
            "commits",
            inputs["query"],
            sort=inputs.get("sort"),
            order=inputs.get("order"),
            limit=inputs.get("limit"),
        )
        return _search_result(results, _shape_commit)


@github.action("search_issues")
class SearchIssues(ActionHandler):
    """Search issues across GitHub, excluding pull requests."""

    @handle_github_errors("search_issues")
    async def execute(self, inputs: Dict[str, Any], context: ExecutionContext):
        query = _with_qualifier(inputs["query"], "is:issue", _ISSUE_TYPE_QUALIFIERS)
        results = await _run_search(
            context,
            "issues",
            query,
            sort=inputs.get("sort"),
            order=inputs.get("order"),
            limit=inputs.get("limit"),
        )
        return _search_result(results, _shape_issue)


@github.action("search_pull_requests_by_query")
class SearchPullRequestsByQuery(ActionHandler):
    """Search pull requests across GitHub."""

    @handle_github_errors("search_pull_requests_by_query")
    async def execute(self, inputs: Dict[str, Any], context: ExecutionContext):
        query = _with_qualifier(inputs["query"], "is:pr", _ISSUE_TYPE_QUALIFIERS)
        results = await _run_search(
            context,
            "issues",
            query,
            sort=inputs.get("sort"),
            order=inputs.get("order"),
            limit=inputs.get("limit"),
        )
        return _search_result(results, _shape_pull_request)


@github.action("search_repositories")
class SearchRepositories(ActionHandler):
    """Search repositories across GitHub."""

    @handle_github_errors("search_repositories")
    async def execute(self, inputs: Dict[str, Any], context: ExecutionContext):
        results = await _run_search(
            context,
            "repositories",
            inputs["query"],
            sort=inputs.get("sort"),
            order=inputs.get("order"),
            limit=inputs.get("limit"),
        )
        return _search_result(results, _shape_repository)


@github.action("search_users")
class SearchUsers(ActionHandler):
    """Search personal GitHub accounts."""

    @handle_github_errors("search_users")
    async def execute(self, inputs: Dict[str, Any], context: ExecutionContext):
        query = _with_qualifier(inputs["query"], "type:user", _ACCOUNT_TYPE_QUALIFIERS)
        results = await _run_search(
            context,
            "users",
            query,
            sort=inputs.get("sort"),
            order=inputs.get("order"),
            limit=inputs.get("limit"),
        )
        return _search_result(results, _shape_account)


@github.action("search_orgs")
class SearchOrgs(ActionHandler):
    """Search GitHub organizations."""

    @handle_github_errors("search_orgs")
    async def execute(self, inputs: Dict[str, Any], context: ExecutionContext):
        # There is no /search/orgs endpoint (404) — organizations are accounts
        # on /search/users, separated from people by the type: qualifier.
        query = _with_qualifier(inputs["query"], "type:org", _ACCOUNT_TYPE_QUALIFIERS)
        results = await _run_search(
            context,
            "users",
            query,
            sort=inputs.get("sort"),
            order=inputs.get("order"),
            limit=inputs.get("limit"),
        )
        return _search_result(results, _shape_account)


def _search_date_range(since: Optional[str], until: Optional[str]) -> tuple[Optional[datetime], Optional[datetime]]:
    """Validate inclusive date bounds; bare dates cover a whole UTC day."""
    bounds = []
    for key, value in (("since", since), ("until", until)):
        parsed = _parse_iso_utc(value, end_of_day=key == "until") if value else None
        if value and parsed is None:
            raise ValueError(f"{key} must be an ISO 8601 date or timestamp")
        bounds.append(parsed)
    if all(bounds) and bounds[0] > bounds[1]:
        raise ValueError("since must be before or equal to until")
    return bounds[0], bounds[1]


async def _github_read(context: ExecutionContext, path: str, params: Dict[str, Any] = None):
    """Read a GitHub response, including contexts that return non-2xx responses."""
    fetch_result = await context.fetch(
        f"{GitHubAPI.BASE_URL}{path}", method="GET", params=params, headers=GitHubAPI.get_headers(context)
    )
    if fetch_result.status >= 400:
        message = (
            fetch_result.data.get("message", "Request failed")
            if isinstance(fetch_result.data, dict)
            else "Request failed"
        )
        raise ValueError(f"GitHub HTTP {fetch_result.status}: {message}")
    return fetch_result.data


async def _search_username(inputs: Dict[str, Any], context: ExecutionContext) -> str:
    if inputs.get("username"):
        return inputs["username"]
    user = await _github_read(context, "/user")
    return user["login"]


def _search_commit(commit: Dict[str, Any], repository: str) -> Dict[str, Any]:
    return {
        **_commit_summary(commit),
        "repository": repository,
        "author_login": (commit.get("author") or {}).get("login"),
        "committer_login": (commit.get("committer") or {}).get("login"),
    }


@github.action("search_commits")
class SearchCommits(ActionHandler):
    """Search a user's default-branch commits across accessible repositories."""

    @handle_github_errors("search_commits")
    async def execute(self, inputs: Dict[str, Any], context: ExecutionContext):
        since, until = _search_date_range(inputs.get("since"), inputs.get("until"))
        username = await _search_username(inputs, context)
        date_field = inputs.get("date_field", "author-date")
        qualifiers = [f"author:{username}"]
        if inputs.get("organization"):
            qualifiers.append(f"org:{inputs['organization']}")
        if inputs.get("repository"):
            qualifiers.append(f"repo:{inputs['repository']}")
        # Search indexes whole seconds. Keep the inclusive interval within the
        # requested bounds, including when the lower bound has a fractional part.
        if since and since.microsecond:
            since = since.replace(microsecond=0) + timedelta(seconds=1)
        if until:
            until = until.replace(microsecond=0)
        timestamps = [
            bound.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z") if bound else None
            for bound in (since, until)
        ]
        if since and until:
            qualifiers.append(f"{date_field}:{timestamps[0]}..{timestamps[1]}")
        elif since:
            qualifiers.append(f"{date_field}:>={timestamps[0]}")
        elif until:
            qualifiers.append(f"{date_field}:<={timestamps[1]}")
        if not inputs.get("include_merges", True):
            qualifiers.append("merge:false")
        query = " ".join(qualifiers)
        commits = []
        incomplete = False
        total = 0
        next_page = None
        pages_fetched = 0
        start_page = inputs.get("page", 1)
        for page in range(start_page, min(start_page + inputs.get("max_pages", 1), 11)):
            if since and until and since > until:
                break  # No indexed second falls within this subsecond interval.
            response = await _github_read(
                context,
                "/search/commits",
                {"q": query, "sort": date_field, "order": "desc", "per_page": 100, "page": page},
            )
            pages_fetched += 1
            total = response["total_count"]
            incomplete = incomplete or response.get("incomplete_results", False)
            items = response["items"]
            commits.extend(_search_commit(item, item["repository"]["full_name"]) for item in items)
            has_more = page * 100 < total and len(items) == 100
            next_page = page + 1 if has_more and page < 10 else None
            if not has_more:
                break
        truncated = next_page is not None or total > 1000
        warnings = [
            "Search only includes indexed commits on repository default branches; feature-branch work is excluded."
        ]
        if incomplete:
            warnings.append("GitHub reported incomplete search results; retry or narrow the date range.")
        if truncated:
            warnings.append(
                "More matches exist. Continue with next_page, or narrow the query if the 1,000-result cap was reached."
            )
        return ActionResult(
            data={
                "username": username,
                "query": query,
                "commits": commits,
                "total_count": total,
                "pages_fetched": pages_fetched,
                "next_page": next_page,
                "truncated": truncated,
                "incomplete_results": incomplete,
                "warnings": warnings,
            },
            cost_usd=0.0,
        )


def _pull_request_search_summary(item: Dict[str, Any]) -> Dict[str, Any]:
    if "pull_request" not in item:
        raise ValueError("GitHub returned a non-pull-request search result")
    return {
        "repository": item["repository_url"].removeprefix(f"{GitHubAPI.BASE_URL}/repos/"),
        "number": item["number"],
        "title": item["title"],
        "url": item["html_url"],
        "author": (item.get("user") or {}).get("login"),
        "state": item["state"],
        "draft": item.get("draft", False),
        "created_at": item["created_at"],
        "updated_at": item["updated_at"],
        "closed_at": item.get("closed_at"),
    }


@github.action("search_pull_requests")
class SearchPullRequests(ActionHandler):
    """Search authored pull requests across accessible repositories."""

    @handle_github_errors("search_pull_requests")
    async def execute(self, inputs: Dict[str, Any], context: ExecutionContext):
        since, until = _search_date_range(inputs.get("since"), inputs.get("until"))
        author = inputs.get("author") or await _search_username({}, context)
        qualifiers = ["is:pr", f"author:{author}"]
        organization = inputs.get("organization")
        repositories = inputs.get("repositories", [])
        if organization:
            if any(repo.split("/", 1)[0].lower() != organization.lower() for repo in repositories):
                raise ValueError("Selected repositories must belong to the specified organization")
            # Repository scopes already enforce ownership. Avoid mixing broad
            # organization scopes with a caller's explicitly selected repos.
            if not repositories:
                qualifiers.append(f"org:{organization}")
        qualifiers.extend(f"repo:{repo}" for repo in repositories)
        state = inputs.get("state", "all")
        if state == "merged":
            qualifiers.append("is:merged")
        elif state != "all":
            qualifiers.append(f"state:{state}")
        # GitHub search indexes timestamps at whole-second precision.
        if since and since.microsecond:
            since = since.replace(microsecond=0) + timedelta(seconds=1)
        if until:
            until = until.replace(microsecond=0)
        timestamps = [
            bound.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z") if bound else None
            for bound in (since, until)
        ]
        date_field = inputs.get("date_field", "updated")
        if since and until:
            qualifiers.append(f"{date_field}:{timestamps[0]}..{timestamps[1]}")
        elif since:
            qualifiers.append(f"{date_field}:>={timestamps[0]}")
        elif until:
            qualifiers.append(f"{date_field}:<={timestamps[1]}")
        query = " ".join(qualifiers)
        pull_requests = []
        total = 0
        incomplete = False
        pages_fetched = 0
        next_page = None
        start_page = inputs.get("page", 1)
        for page in range(start_page, min(start_page + inputs.get("max_pages", 1), 11)):
            if since and until and since > until:
                break
            response = await _github_read(
                context,
                "/search/issues",
                {
                    "q": query,
                    "sort": inputs.get("sort", "updated"),
                    "order": inputs.get("order", "desc"),
                    "per_page": 100,
                    "page": page,
                },
            )
            pages_fetched += 1
            total = response["total_count"]
            incomplete = incomplete or response.get("incomplete_results", False)
            items = response["items"]
            pull_requests.extend(_pull_request_search_summary(item) for item in items)
            has_more = page * 100 < total and len(items) == 100
            next_page = page + 1 if has_more and page < 10 else None
            if not has_more:
                break
        truncated = next_page is not None or total > 1000
        warnings = [
            "Search uses GitHub's index and may lag behind repository changes; results are not guaranteed real-time.",
            "Results include only accessible pull requests, not a history of all user activity.",
        ]
        if incomplete:
            warnings.append("GitHub reported incomplete search results; retry or narrow the date range.")
        if truncated:
            warnings.append("More matches exist; continue with next_page or narrow the query at the 1,000-result cap.")
        return ActionResult(
            data={
                "author": author,
                "query": query,
                "pull_requests": pull_requests,
                "total_count": total,
                "pages_fetched": pages_fetched,
                "next_page": next_page,
                "truncated": truncated,
                "incomplete_results": incomplete,
                "warnings": warnings,
            },
            cost_usd=0.0,
        )
