import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture
def mock_context(make_context):
    """Use the repository's shared context factory with dummy custom auth."""
    return make_context(auth={"auth_type": "Custom", "credentials": {"api_key": "test-only-api-key"}})
