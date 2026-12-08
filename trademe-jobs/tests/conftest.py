import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture
def mock_context():
    context = MagicMock(name="ExecutionContext")
    context.fetch = AsyncMock()
    context.metadata = {"trademe_jobs_sandbox": True}
    context.auth = {
        "auth_type": "Custom",
        "credentials": {
            "consumer_key": "example-key",
            "consumer_secret": "example-secret",  # nosec B105 - synthetic test credential
            "access_token": "example-token",  # nosec B105 - synthetic test credential
            "access_token_secret": "example-token-secret",  # nosec B105 - synthetic test credential
        },
    }
    return context
