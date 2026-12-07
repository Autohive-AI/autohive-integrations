"""Real SDK live tests. Writes require explicit opt-in on a disposable organisation."""

import json
from pathlib import Path
from uuid import UUID, uuid4
import pytest
from autohive_integrations_sdk import ExecutionContext, ResultType

from workflow_max import request, workflow_max

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


CASES = json.loads(Path(__file__).with_name("action_cases.json").read_text(encoding="utf-8"))
LISTS = [case for case in CASES if case["is_list"]]
ROUND_TRIPS = [
    ("list_clients", "clients", "get_client", "client_id", "client"),
    ("list_jobs", "jobs", "get_job", "job_id", "job"),
    ("list_timesheets", "timesheets", "get_timesheet", "timesheet_id", "timesheet"),
    ("list_quotes", "quotes", "get_quote", "quote_id", "quote"),
    ("list_invoices", "invoices", "get_invoice", "invoice_id", "invoice"),
]


@pytest.fixture
def live_auth(env_credentials):
    token = env_credentials("WORKFLOWMAX_ACCESS_TOKEN")
    if not token:
        pytest.skip("WORKFLOWMAX_ACCESS_TOKEN is required for live tests.")
    return {"auth_type": "PlatformOauth2", "credentials": {"access_token": token}}


async def action(context, name, inputs):
    result = await workflow_max.execute_action(name, inputs, context)
    assert result.type == ResultType.ACTION, f"{name} failed; inspect the dedicated test connection."
    return result.result.data


def field(record, name):
    return next((value for key, value in record.items() if key.lower() == name.lower()), None)


def record_id(record):
    value = field(record, "uuid")
    assert isinstance(value, str), "Expected a UUID on a returned record."
    return str(UUID(value))


def check_page(data, key, page):
    records = data[key]
    assert isinstance(records, list)
    assert len(records) <= 1, "Provider did not enforce page_size=1."
    assert data["page"] == page
    assert data["page_size"] == 1
    assert data["next_page"] in (None, page + 1)
    for record in records:
        assert isinstance(record, dict)
        record_id(record)
    return records


async def test_live_get_me_automatic_organisation(live_auth):
    async with ExecutionContext(auth=live_auth, request_config={"max_retries": 0, "timeout": 30}) as context:
        profile = (await action(context, "get_me", {}))["profile"]
    assert isinstance(field(profile, "user"), dict)
    assert isinstance(field(profile, "organization"), dict)


@pytest.mark.parametrize("case", LISTS, ids=lambda case: case["action"])
async def test_live_list_page_contract(case, live_auth):
    async with ExecutionContext(auth=live_auth, request_config={"max_retries": 0, "timeout": 30}) as context:
        data = await action(context, case["action"], {"page_size": 1, "page": 1})
        first = check_page(data, case["result_key"], 1)
        if data["next_page"] is not None:
            second_data = await action(context, case["action"], {"page_size": 1, "page": 2})
            second = check_page(second_data, case["result_key"], 2)
            assert not ({record_id(row) for row in first} & {record_id(row) for row in second})


@pytest.mark.parametrize("list_action,key,get_action,id_input,result_key", ROUND_TRIPS)
async def test_live_get_by_id_identity(list_action, key, get_action, id_input, result_key, live_auth):
    async with ExecutionContext(auth=live_auth, request_config={"max_retries": 0, "timeout": 30}) as context:
        records = (await action(context, list_action, {"page_size": 1}))[key]
        if not records:
            pytest.skip(f"No {key} available for get-by-ID verification.")
        identifier = record_id(records[0])
        record = (await action(context, get_action, {id_input: identifier}))[result_key]
        assert record_id(record) == identifier, "Get-by-ID returned a different record."


@pytest.mark.destructive
async def test_live_disposable_client_update_preserves_contact_and_billing(live_auth, env_credentials):
    if env_credentials("WORKFLOWMAX_RUN_DESTRUCTIVE_TESTS") != "1":
        pytest.skip("Set WORKFLOWMAX_RUN_DESTRUCTIVE_TESTS=1 only on a dedicated disposable organisation.")
    name = f"Autohive disposable preservation {uuid4().hex}"
    includes = "addresses,contacts,contact-details,billing-details,custom-fields"
    async with ExecutionContext(auth=live_auth, request_config={"max_retries": 0, "timeout": 30}) as context:
        # The raw documented API seeds billing fields not exposed by Create Client.
        raw = await request(
            context,
            None,
            "clients",
            method="POST",
            payload={
                "name": name,
                "email": "preservation-test@example.invalid",
                "phone": "+64 21 000 0000",
                "website": "https://example.invalid",
                "exportCode": "AH-PRESERVE-TEST",
                "customPaymentDay": 20,
                "customPaymentTerm": "day(s) after the invoice date",
                "markup": 12,
            },
        )
        identifier = record_id(raw.get("data", raw))
        before = (await action(context, "get_client", {"client_id": identifier, "includes": includes}))["client"]
        contact = field(before, "contactDetails")
        assert isinstance(contact, dict), "Contact details were not returned."
        assert field(contact, "email") == "preservation-test@example.invalid", "Contact seed was not persisted."
        billing = field(before, "billingDetails")
        assert isinstance(billing, dict) and field(billing, "markup") == 12, (
            "Billing markup seed was not persisted; stopping before update."
        )
        await action(context, "update_client", {"client_id": identifier, "name": name + " updated"})
        after = (await action(context, "get_client", {"client_id": identifier, "includes": includes}))["client"]
        assert record_id(after) == identifier
        assert field(after, "name") == name + " updated"
        protected = (
            "email",
            "phone",
            "website",
            "exportCode",
            "addresses",
            "contacts",
            "contactDetails",
            "billingDetails",
        )
        assert all(field(after, key) == field(before, key) for key in protected), (
            "Client update changed omitted fields."
        )
    # No delete action is exposed. Retain the labelled synthetic client for manual
    # cleanup rather than guessing an undocumented deletion route.
