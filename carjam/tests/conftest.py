import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture
def mock_context(make_context, monkeypatch):
    """Use the repository's shared context factory with dummy custom auth."""
    context = make_context(auth={"auth_type": "Custom", "credentials": {"api_key": "test-only-api-key"}})
    context.config = {"max_retries": 3, "timeout": 30}
    context.__aenter__.return_value = context
    context.__aexit__.return_value = False
    monkeypatch.setattr("carjam_api.ExecutionContext", lambda **kwargs: context)
    return context
