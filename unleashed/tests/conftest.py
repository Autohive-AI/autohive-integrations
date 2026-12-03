"""Mock the same custom credential envelope used by Autohive."""

import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


@pytest.fixture
def mock_context():
    context = MagicMock(name="ExecutionContext")
    context.auth = {
        "auth_type": "Custom",
        "credentials": {"api_id": "test-unleashed-id", "api_key": "test-unleashed-key"},
    }
    context.config = {"max_retries": 3, "timeout": 30}
    context.fetch = AsyncMock()
    return context
