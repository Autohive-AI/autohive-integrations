"""Opt-in, read-only API tests using the real SDK HTTP implementation.

Run explicitly with a dedicated test organisation:
python -m pytest workflowmax/tests/test_workflowmax_integration.py -m "integration and not destructive"
"""

import pytest
from autohive_integrations_sdk import ExecutionContext, ResultType

from workflow_max import workflow_max

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


@pytest.mark.parametrize(
    "action", ["get_me", "list_clients", "list_jobs", "list_staff", "list_tasks", "list_timesheets"]
)
async def test_live_read(action, env_credentials):
    token = env_credentials("WORKFLOWMAX_ACCESS_TOKEN")
    account_id = env_credentials("WORKFLOWMAX_ACCOUNT_ID")
    if not token or not account_id:
        pytest.skip("Set WORKFLOWMAX_ACCESS_TOKEN and WORKFLOWMAX_ACCOUNT_ID for a dedicated test organisation.")
    auth = {"auth_type": "PlatformOauth2", "credentials": {"access_token": token}}
    inputs = {"account_id": account_id}
    if action != "get_me":
        inputs["page_size"] = 1
    async with ExecutionContext(auth=auth, request_config={"max_retries": 0, "timeout": 30}) as context:
        result = await workflow_max.execute_action(action, inputs, context)
    # Avoid displaying organisation records or credentials in test failures.
    assert result.type == ResultType.ACTION, f"{action} failed; review the connection and permissions."
