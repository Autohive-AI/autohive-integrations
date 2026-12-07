"""Offline SDK context and import setup."""

import sys
from pathlib import Path
from unittest.mock import AsyncMock
import pytest
from autohive_integrations_sdk import ExecutionContext

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture
def mock_context():
    context = ExecutionContext(
        auth={"auth_type": "PlatformOauth2", "credentials": {"access_token": "test-only-access-token"}},  # nosec B105
        request_config={"max_retries": 0, "timeout": 30},
    )
    context.fetch = AsyncMock()
    return context
