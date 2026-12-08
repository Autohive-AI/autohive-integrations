"""
End-to-end integration tests for the Netlify integration.

These tests call the real Netlify API and require a valid personal access token
set in the NETLIFY_ACCESS_TOKEN environment variable.

Run all read-only tests:
    pytest netlify/tests/test_netlify_integration.py -m "integration and not destructive"

Run destructive tests (sites / deploys created on the real account):
    pytest netlify/tests/test_netlify_integration.py -m "integration and destructive"

Never runs in CI — the default pytest marker filter (-m unit) excludes these.
"""

import asyncio

import aiohttp
import pytest
import pytest_asyncio
from autohive_integrations_sdk import ExecutionContext
from autohive_integrations_sdk.integration import ResultType

import netlify as netlify_mod  # noqa: E402

netlify_integration = netlify_mod.netlify

pytestmark = pytest.mark.integration


async def cleanup_site(live_context, site_id):
    """Delete a test site and fail loudly if the deletion did not happen.

    delete_site converts HTTP failures into an ActionError instead of raising,
    so an unasserted cleanup call lets a destructive test pass while leaving a
    real site behind on the account. Assert the outcome so a leak is visible.
    """
    if not site_id:
        return

    result = await netlify_integration.execute_action("delete_site", {"site_id": site_id}, live_context)

    assert result.type == ResultType.ACTION, (
        f"cleanup failed, site {site_id} may still exist: {getattr(result.result, 'message', '')}"
    )
    assert result.result.data.get("deleted") is True, f"cleanup did not report deletion for site {site_id}"


async def fetch_deployed_page(url, attempts=10, delay=3):
    """GET a deployed URL, retrying while Netlify finishes propagating it.

    Returns (status, body). A freshly created deploy can 404 at the edge for a
    few seconds before it goes live, so a single request would be flaky.
    """
    status, body = None, ""
    async with aiohttp.ClientSession() as session:
        for _ in range(attempts):
            async with session.get(url) as resp:
                status = resp.status
                body = await resp.text()
            if status == 200:
                break
            await asyncio.sleep(delay)
    return status, body


@pytest_asyncio.fixture
async def live_context(env_credentials, request):
    token = env_credentials("NETLIFY_ACCESS_TOKEN")
    if not token:
        pytest.skip("NETLIFY_ACCESS_TOKEN not set — skipping integration tests")
    auth = {"auth_type": "PlatformOauth2", "credentials": {"access_token": token}}
    async with ExecutionContext(auth=auth) as context:
        # Each destructive test creates at most one site and one deploy; let the quota window clear.
        if request.node.get_closest_marker("destructive"):
            await asyncio.sleep(65)
        yield context


# =============================================================================
# LIST SITES
# =============================================================================


class TestListSites:
    async def test_returns_list(self, live_context):
        result = await netlify_integration.execute_action("list_sites", {}, live_context)
        data = result.result.data
        assert "sites" in data
        assert isinstance(data["sites"], list)

    async def test_site_items_have_id_and_name(self, live_context):
        result = await netlify_integration.execute_action("list_sites", {}, live_context)
        sites = result.result.data["sites"]
        if not sites:
            pytest.skip("No sites on this account")
        site = sites[0]
        assert "id" in site
        assert "name" in site


# =============================================================================
# GET SITE
# =============================================================================


class TestGetSite:
    async def test_returns_site_details(self, live_context):
        list_result = await netlify_integration.execute_action("list_sites", {}, live_context)
        sites = list_result.result.data["sites"]
        if not sites:
            pytest.skip("No sites on this account")

        site_id = sites[0]["id"]
        result = await netlify_integration.execute_action("get_site", {"site_id": site_id}, live_context)
        data = result.result.data
        assert "site" in data
        assert data["site"]["id"] == site_id

    async def test_site_has_expected_fields(self, live_context):
        list_result = await netlify_integration.execute_action("list_sites", {}, live_context)
        sites = list_result.result.data["sites"]
        if not sites:
            pytest.skip("No sites on this account")

        site_id = sites[0]["id"]
        result = await netlify_integration.execute_action("get_site", {"site_id": site_id}, live_context)
        site = result.result.data["site"]
        assert "id" in site
        assert "name" in site
        assert "url" in site or "ssl_url" in site


# =============================================================================
# LIST DEPLOYS
# =============================================================================


class TestListDeploys:
    async def test_returns_deploys_list(self, live_context):
        list_result = await netlify_integration.execute_action("list_sites", {}, live_context)
        sites = list_result.result.data["sites"]
        if not sites:
            pytest.skip("No sites on this account")

        site_id = sites[0]["id"]
        result = await netlify_integration.execute_action("list_deploys", {"site_id": site_id}, live_context)
        data = result.result.data
        assert "deploys" in data
        assert isinstance(data["deploys"], list)

    async def test_deploy_items_have_id_and_state(self, live_context):
        list_result = await netlify_integration.execute_action("list_sites", {}, live_context)
        sites = list_result.result.data["sites"]
        if not sites:
            pytest.skip("No sites on this account")

        site_id = sites[0]["id"]
        result = await netlify_integration.execute_action("list_deploys", {"site_id": site_id}, live_context)
        deploys = result.result.data["deploys"]
        if not deploys:
            pytest.skip("No deploys on this site")
        deploy = deploys[0]
        assert "id" in deploy
        assert "state" in deploy


# =============================================================================
# GET DEPLOY
# =============================================================================


class TestGetDeploy:
    async def test_returns_deploy_details(self, live_context):
        list_result = await netlify_integration.execute_action("list_sites", {}, live_context)
        sites = list_result.result.data["sites"]
        if not sites:
            pytest.skip("No sites on this account")

        site_id = sites[0]["id"]
        deploys_result = await netlify_integration.execute_action("list_deploys", {"site_id": site_id}, live_context)
        deploys = deploys_result.result.data["deploys"]
        if not deploys:
            pytest.skip("No deploys on this site")

        deploy_id = deploys[0]["id"]
        result = await netlify_integration.execute_action("get_deploy", {"deploy_id": deploy_id}, live_context)
        data = result.result.data
        assert "deploy" in data
        assert data["deploy"]["id"] == deploy_id

    async def test_deploy_has_state_field(self, live_context):
        list_result = await netlify_integration.execute_action("list_sites", {}, live_context)
        sites = list_result.result.data["sites"]
        if not sites:
            pytest.skip("No sites on this account")

        site_id = sites[0]["id"]
        deploys_result = await netlify_integration.execute_action("list_deploys", {"site_id": site_id}, live_context)
        deploys = deploys_result.result.data["deploys"]
        if not deploys:
            pytest.skip("No deploys on this site")

        deploy_id = deploys[0]["id"]
        result = await netlify_integration.execute_action("get_deploy", {"deploy_id": deploy_id}, live_context)
        assert "state" in result.result.data["deploy"]


# =============================================================================
# DESTRUCTIVE — create/update/delete site and deploy (writes to real account)
# Only run with: pytest -m "integration and destructive"
# =============================================================================


@pytest.mark.destructive
class TestSiteLifecycle:
    """Create site → update it → delete it.

    Uses a unique test name to avoid collisions. Cleans up even on failure
    via the site_id tracking pattern.
    """

    async def test_full_lifecycle(self, live_context):
        import time

        test_name = f"autohive-test-{int(time.time())}"
        site_id = None

        try:
            # Create
            create_result = await netlify_integration.execute_action("create_site", {"name": test_name}, live_context)
            assert "site" in create_result.result.data
            site_id = create_result.result.data["site"]["id"]
            assert site_id

            # Get — verify it exists
            get_result = await netlify_integration.execute_action("get_site", {"site_id": site_id}, live_context)
            assert get_result.result.data["site"]["id"] == site_id

            # Update name
            new_name = f"{test_name}-updated"
            update_result = await netlify_integration.execute_action(
                "update_site", {"site_id": site_id, "name": new_name}, live_context
            )
            assert "site" in update_result.result.data

        finally:
            await cleanup_site(live_context, site_id)


@pytest.mark.destructive
class TestDeployLifecycle:
    """Create a site, deploy a file to it, then clean up.

    This tests the full create_deploy flow including file hashing and
    (potentially) file upload when Netlify requests the content.
    """

    async def test_create_deploy_and_verify(self, live_context):
        import time

        site_name = f"autohive-deploy-test-{int(time.time())}"
        site_id = None

        try:
            # Create a site to deploy to
            create_site_result = await netlify_integration.execute_action(
                "create_site", {"name": site_name}, live_context
            )
            site_id = create_site_result.result.data["site"]["id"]
            assert site_id

            # Deploy a simple HTML file
            deploy_result = await netlify_integration.execute_action(
                "create_deploy",
                {
                    "site_id": site_id,
                    "files": {"/index.html": "<html><body><h1>Autohive Integration Test</h1></body></html>"},
                },
                live_context,
            )
            assert deploy_result.type == ResultType.ACTION, getattr(deploy_result.result, "message", "")
            data = deploy_result.result.data
            assert "deploy" in data
            assert "deploy_url" in data
            assert data["deploy"]["id"]

        finally:
            await cleanup_site(live_context, site_id)


@pytest.mark.destructive
class TestDeployFilePathNormalization:
    """Deploying with an unslashed path must work and must actually serve the file.

    Regression cover for the upload URL being built as ".../filesindex.html"
    instead of ".../files/index.html", which made every deploy keyed on
    "index.html" fail with HTTP 404.
    """

    async def test_deploy_succeeds_with_path_missing_leading_slash(self, live_context):
        import time

        site_name = f"autohive-noslash-test-{int(time.time())}"
        site_id = None

        try:
            create_site_result = await netlify_integration.execute_action(
                "create_site", {"name": site_name}, live_context
            )
            site_id = create_site_result.result.data["site"]["id"]
            assert site_id

            # "index.html", not "/index.html" — this is what used to 404.
            deploy_result = await netlify_integration.execute_action(
                "create_deploy",
                {
                    "site_id": site_id,
                    "files": {"index.html": "<html><body><h1>No Leading Slash</h1></body></html>"},
                },
                live_context,
            )

            assert deploy_result.type == ResultType.ACTION, getattr(deploy_result.result, "message", "")
            data = deploy_result.result.data
            assert data["deploy"]["id"]
            assert data["deploy_url"]

        finally:
            await cleanup_site(live_context, site_id)

    async def test_deployed_file_is_actually_served(self, live_context):
        """The uploaded content is retrievable — proves the file reached Netlify.

        A deploy can report success while serving nothing if the declared
        digest paths and the upload URL disagree, so assert on the live page.
        """
        import time

        site_name = f"autohive-serve-test-{int(time.time())}"
        marker = f"autohive-marker-{int(time.time())}"
        site_id = None

        try:
            create_site_result = await netlify_integration.execute_action(
                "create_site", {"name": site_name}, live_context
            )
            site_id = create_site_result.result.data["site"]["id"]

            deploy_result = await netlify_integration.execute_action(
                "create_deploy",
                {"site_id": site_id, "files": {"index.html": f"<html><body><p>{marker}</p></body></html>"}},
                live_context,
            )
            assert deploy_result.type == ResultType.ACTION, getattr(deploy_result.result, "message", "")

            deploy_url = deploy_result.result.data["deploy_url"]
            assert deploy_url

            status, body = await fetch_deployed_page(deploy_url)
            assert status == 200, f"{deploy_url} returned {status}"
            assert marker in body, "deploy reported success but the file was not served"

        finally:
            await cleanup_site(live_context, site_id)

    async def test_slashed_and_unslashed_paths_both_deploy(self, live_context):
        """Both spellings of the same path are accepted, in one multi-file deploy."""
        import time

        site_name = f"autohive-mixed-test-{int(time.time())}"
        site_id = None

        try:
            create_site_result = await netlify_integration.execute_action(
                "create_site", {"name": site_name}, live_context
            )
            site_id = create_site_result.result.data["site"]["id"]

            deploy_result = await netlify_integration.execute_action(
                "create_deploy",
                {
                    "site_id": site_id,
                    "files": {
                        "index.html": "<html><body>root</body></html>",
                        "/about.html": "<html><body>about</body></html>",
                        "styles/main.css": "body { color: rebeccapurple; }",
                    },
                },
                live_context,
            )

            assert deploy_result.type == ResultType.ACTION, getattr(deploy_result.result, "message", "")
            assert deploy_result.result.data["deploy"]["id"]

        finally:
            await cleanup_site(live_context, site_id)


@pytest.mark.destructive
class TestDeployPathEscaping:
    """Paths needing percent-encoding must still be served at their logical path.

    The digest key is unescaped and the upload URL is escaped, so these prove
    the two agree against the real API rather than only in unit assertions.
    """

    async def test_paths_needing_escaping_are_served(self, live_context):
        import time

        site_name = f"autohive-escape-test-{int(time.time())}"
        marker = f"escape-marker-{int(time.time())}"
        site_id = None

        try:
            create_site_result = await netlify_integration.execute_action(
                "create_site", {"name": site_name}, live_context
            )
            site_id = create_site_result.result.data["site"]["id"]

            deploy_result = await netlify_integration.execute_action(
                "create_deploy",
                {
                    "site_id": site_id,
                    "files": {
                        "index.html": f"<html><body>{marker}</body></html>",
                        "my page.html": f"<html><body>{marker}-space</body></html>",
                        "assets/deep dir/style sheet.css": f"/* {marker}-nested */",
                    },
                },
                live_context,
            )

            assert deploy_result.type == ResultType.ACTION, getattr(deploy_result.result, "message", "")
            deploy_url = deploy_result.result.data["deploy_url"]
            assert deploy_url

            # The space-containing paths must resolve at their logical location.
            status, body = await fetch_deployed_page(f"{deploy_url}/my%20page.html")
            assert status == 200, f"escaped path returned {status}"
            assert f"{marker}-space" in body

            status, body = await fetch_deployed_page(f"{deploy_url}/assets/deep%20dir/style%20sheet.css")
            assert status == 200, f"nested escaped path returned {status}"
            assert f"{marker}-nested" in body

        finally:
            await cleanup_site(live_context, site_id)

    async def test_unsafe_paths_are_rejected_without_creating_a_deploy(self, live_context):
        """Validation happens before the deploy POST, so nothing is left behind."""
        import time

        site_name = f"autohive-reject-test-{int(time.time())}"
        site_id = None

        try:
            create_site_result = await netlify_integration.execute_action(
                "create_site", {"name": site_name}, live_context
            )
            site_id = create_site_result.result.data["site"]["id"]

            for bad_path in ["../secret.txt", "assets/../index.html", "a?b.html", "a#b.html"]:
                result = await netlify_integration.execute_action(
                    "create_deploy",
                    {"site_id": site_id, "files": {bad_path: "<html>nope</html>"}},
                    live_context,
                )
                assert result.type == ResultType.ACTION_ERROR, f"{bad_path} should have been rejected"

            # No deploy should have been created by any of the rejected calls.
            deploys = await netlify_integration.execute_action("list_deploys", {"site_id": site_id}, live_context)
            assert deploys.result.data["deploys"] == []

        finally:
            await cleanup_site(live_context, site_id)


@pytest.mark.destructive
class TestZipDeployLifecycle:
    async def test_zip_serves_complete_html_and_binary_asset(self, live_context):
        import base64
        from io import BytesIO
        from uuid import uuid4
        from zipfile import ZipFile

        # A real PNG and a large generated page catch text conversion/truncation.
        image = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aZ1cAAAAASUVORK5CYII="
        )
        html = ("<!doctype html><html><body>" + "<!-- generated content -->" * 20000 + "ZIP-END</body></html>").encode()
        buffer = BytesIO()
        with ZipFile(buffer, "w") as archive:
            archive.writestr("index.html", html)
            archive.writestr("assets/pixel.png", image)

        site_id = None
        try:
            created = await netlify_integration.execute_action(
                "create_site", {"name": f"autohive-zip-test-{uuid4().hex[:12]}"}, live_context
            )
            assert created.type == ResultType.ACTION, getattr(created.result, "message", "")
            site_id = created.result.data["site"]["id"]
            result = await netlify_integration.execute_action(
                "create_deploy",
                {
                    "site_id": site_id,
                    "file": {
                        "name": "site.zip",
                        "contentType": "application/zip",
                        "content": base64.b64encode(buffer.getvalue()).decode("ascii"),
                    },
                },
                live_context,
            )
            assert result.type == ResultType.ACTION, getattr(result.result, "message", "")
            deploy = result.result.data["deploy"]
            for _ in range(40):
                if deploy["state"] in {"ready", "error"}:
                    break
                await asyncio.sleep(3)
                polled = await netlify_integration.execute_action(
                    "get_deploy", {"deploy_id": deploy["id"]}, live_context
                )
                assert polled.type == ResultType.ACTION, getattr(polled.result, "message", "")
                deploy = polled.result.data["deploy"]
            assert deploy["state"] == "ready", f"ZIP deploy did not become ready: {deploy['state']}"
            url = deploy.get("deploy_ssl_url") or result.result.data["deploy_url"]
            assert url
            async with aiohttp.ClientSession() as session:
                for path, expected in [("/index.html", html), ("/assets/pixel.png", image)]:
                    async with session.get(url.rstrip("/") + path) as response:
                        assert response.status == 200
                        assert await response.read() == expected, f"Deployed bytes differ for {path}"
        finally:
            await cleanup_site(live_context, site_id)
