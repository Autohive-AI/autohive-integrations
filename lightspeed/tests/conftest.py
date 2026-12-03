import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture
def lightspeed_context(make_context, monkeypatch):
    context = make_context(
        auth={"auth_type": "PlatformOauth2", "credentials": {"access_token": "test-access-token"}}  # nosec B105
    )
    context.metadata = {"domain_prefix": "test-store"}

    # Action tests mock the shared transport; transport tests exercise aiohttp itself.
    async def fetch(source, url, **kwargs):
        assert source is context
        return await context.fetch(url, **kwargs)

    monkeypatch.setattr("read_actions.fetch", fetch)
    monkeypatch.setattr("lightspeed_integration.fetch", fetch)
    return context
