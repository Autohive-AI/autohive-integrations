import sys
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture
def mock_context(make_context):
    credentials = {"email": "integration@example.org", "password": "test-only"}  # nosec B105 - mock credential
    return make_context(auth={"auth_type": "Custom", "credentials": credentials})


@pytest.fixture
def core_request(monkeypatch):
    request = AsyncMock()
    monkeypatch.setattr("core_api.request", request)
    return request
