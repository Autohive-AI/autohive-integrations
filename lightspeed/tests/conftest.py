import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture
def lightspeed_context(make_context):
    context = make_context(
        auth={"auth_type": "PlatformOauth2", "credentials": {"access_token": "test-access-token"}}  # nosec B105
    )
    context.metadata = {"domain_prefix": "test-store"}
    return context
