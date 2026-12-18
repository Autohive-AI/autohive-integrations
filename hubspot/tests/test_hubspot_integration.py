"""
End-to-end integration tests for the HubSpot CRM integration.

These tests call the real HubSpot API and require a valid OAuth access token
set in the HUBSPOT_ACCESS_TOKEN environment variable (via .env or export).

Read-only tests require specific object IDs set in environment variables:
    HUBSPOT_TEST_CONTACT_ID, HUBSPOT_TEST_COMPANY_ID, HUBSPOT_TEST_DEAL_ID,
    HUBSPOT_TEST_TICKET_ID, HUBSPOT_TEST_LIST_ID, HUBSPOT_TEST_OWNER_ID

Destructive tests also use HUBSPOT_TEST_CONTACT_EMAIL (contact upsert) and
HUBSPOT_TEST_COMPANY_ID (record linking).

The list-membership tests require HUBSPOT_TEST_LIST_ID to identify a MANUAL or
SNAPSHOT list and HUBSPOT_TEST_CONTACT_ID to identify the contact to update.

Run read-only tests with:
    pytest hubspot/tests/test_hubspot_integration.py -m "integration and not destructive"

Tests that create, update, or delete data are marked @pytest.mark.destructive.
Run them deliberately on a test account only; this command mutates real data:
    pytest hubspot/tests/test_hubspot_integration.py -m "integration and destructive" --run-hubspot-destructive

For the targeted nullable-subject regression, set
HUBSPOT_TEST_UNSET_SUBJECT_TICKET_ID to a ticket returned in the latest 100
modified tickets whose search response has subject=null. No tickets are created
or modified to prepare this test.

Never runs in CI — the default pytest marker filter (-m unit) excludes these,
and the file naming (test_*_integration.py) is not matched by python_files.
"""

import asyncio
import json
import os
import time
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock
from urllib.parse import quote, urlsplit
from uuid import uuid4

import aiohttp
import pytest
import pytest_asyncio
from autohive_integrations_sdk import ExecutionContext, HTTPError
from autohive_integrations_sdk.integration import ResultType

from hubspot.hubspot import OBJECTS_API_URL, PROPERTIES_API_URL, hubspot

pytestmark = pytest.mark.integration

TEST_CONTACT_ID = os.environ.get("HUBSPOT_TEST_CONTACT_ID", "")
TEST_COMPANY_ID = os.environ.get("HUBSPOT_TEST_COMPANY_ID", "")
TEST_DEAL_ID = os.environ.get("HUBSPOT_TEST_DEAL_ID", "")
TEST_TICKET_ID = os.environ.get("HUBSPOT_TEST_TICKET_ID", "")
TEST_LIST_ID = os.environ.get("HUBSPOT_TEST_LIST_ID", "")
TEST_OWNER_ID = os.environ.get("HUBSPOT_TEST_OWNER_ID", "")
TEST_CONTACT_EMAIL = os.environ.get("HUBSPOT_TEST_CONTACT_EMAIL", "")


@pytest_asyncio.fixture
async def live_context(request, env_credentials):
    """Use the real SDK transport/auth; spy on calls for response and efficiency assertions."""
    allow_writes = request.node.get_closest_marker("destructive") is not None
    if allow_writes and not request.config.getoption("--run-hubspot-destructive"):
        pytest.skip("Destructive HubSpot tests require --run-hubspot-destructive and a dedicated test account")
    expected_portal = (env_credentials("HUBSPOT_TEST_PORTAL_ID") or "").strip()
    if (allow_writes or request.config.getoption("--require-all-hubspot-actions")) and not expected_portal:
        pytest.fail("HUBSPOT_TEST_PORTAL_ID is required for destructive and strict HubSpot tests")
    sandbox_token = env_credentials("HUBSPOT_SANDBOX_ACCESS_TOKEN")
    # App-owned fixtures must be read with the same app that created them.
    use_sandbox = allow_writes or (expected_portal and sandbox_token)
    token_name = "HUBSPOT_SANDBOX_ACCESS_TOKEN" if use_sandbox else "HUBSPOT_ACCESS_TOKEN"
    token = env_credentials(token_name)
    if not token:
        pytest.skip(f"{token_name} not set")
    async with ExecutionContext(
        auth={"auth_type": "PlatformOauth2", "credentials": {"access_token": token}},
        request_config={"max_retries": 0, "timeout": 30},
    ) as context:
        sdk_fetch = context.fetch
        if allow_writes or expected_portal:
            sandbox_response = await sdk_fetch("https://api.hubapi.com/account-info/v3/details")
            assert sandbox_response.data["accountType"] == "DEVELOPER_TEST", "Writes require a developer test account"
            if expected_portal:
                assert str(sandbox_response.data["portalId"]) == expected_portal, (
                    "CI HubSpot connection does not match the configured fixture account"
                )
        context.api_responses = []

        async def traced_fetch(url, *, method="GET", **kwargs):
            target = urlsplit(url)
            assert target.scheme == "https" and target.netloc == "api.hubapi.com", "Unexpected HubSpot API host"
            if not allow_writes:
                assert method.upper() == "GET" or (
                    method.upper() == "POST" and target.path.endswith(("/search", "/batch/read"))
                ), f"Read-only test blocked {method} {target.path}"
            response = await sdk_fetch(url, method=method, **kwargs)
            context.api_responses.append(deepcopy(response.data))
            return response

        context.fetch = AsyncMock(side_effect=traced_fetch)
        yield context


@pytest.fixture
def readonly_context(live_context):
    """Reject writes before sending a request; POST search and batch/read are read-only."""
    real_fetch = live_context.fetch.side_effect

    async def guarded_fetch(url, *, method="GET", **kwargs):
        target = urlsplit(url)
        is_read = method.upper() == "GET" or (
            method.upper() == "POST" and target.path.endswith(("/search", "/batch/read"))
        )
        assert target.scheme == "https" and target.netloc == "api.hubapi.com", "Unexpected HubSpot API host"
        assert is_read, f"Read-only test blocked {method} {target.path}"
        return await real_fetch(url, method=method, **kwargs)

    live_context.fetch = AsyncMock(side_effect=guarded_fetch)
    return live_context


def require_contact_id():
    if not TEST_CONTACT_ID:
        pytest.skip("HUBSPOT_TEST_CONTACT_ID not set")


def require_contact_email():
    if not TEST_CONTACT_EMAIL:
        pytest.skip("HUBSPOT_TEST_CONTACT_EMAIL not set")


def require_company_id():
    if not TEST_COMPANY_ID:
        pytest.skip("HUBSPOT_TEST_COMPANY_ID not set")


def require_deal_id():
    if not TEST_DEAL_ID:
        pytest.skip("HUBSPOT_TEST_DEAL_ID not set")


def require_ticket_id():
    if not TEST_TICKET_ID:
        pytest.skip("HUBSPOT_TEST_TICKET_ID not set")


def require_list_id():
    if not TEST_LIST_ID:
        pytest.skip("HUBSPOT_TEST_LIST_ID not set")


def require_owner_id():
    if not TEST_OWNER_ID:
        pytest.skip("HUBSPOT_TEST_OWNER_ID not set")


async def contact_is_in_test_list(context):
    """Return whether the configured contact currently belongs to the configured list."""
    response = await context.fetch(
        f"https://api.hubapi.com/crm/lists/2026-03/records/0-1/{TEST_CONTACT_ID}/memberships",
        method="GET",
    )
    return any(str(membership.get("listId")) == str(TEST_LIST_ID) for membership in response.data.get("results", []))


# ---- Contact Management (Read-Only) ----


class TestGetContact:
    async def test_read_by_id(self, live_context):
        require_contact_id()
        result = await hubspot.execute_action(
            "get_contact", {"contact_id": TEST_CONTACT_ID, "properties": ["email"]}, live_context
        )
        assert result.type == ResultType.ACTION, result.result
        assert result.result.data["contact"]["id"] == TEST_CONTACT_ID
        assert "email" in result.result.data["contact"]["properties"]

    async def test_search_by_email(self, live_context):
        require_contact_email()
        result = await hubspot.execute_action("get_contact", {"email": TEST_CONTACT_EMAIL}, live_context)
        data = result.result.data
        assert "contact" in data
        assert "id" in data["contact"]

    async def test_returns_contact_properties(self, live_context):
        require_contact_email()
        result = await hubspot.execute_action(
            "get_contact",
            {
                "email": TEST_CONTACT_EMAIL,
                "properties": ["email", "firstname", "lastname"],
            },
            live_context,
        )
        data = result.result.data
        assert "contact" in data
        assert "properties" in data["contact"]


class TestSearchContacts:
    async def test_search_returns_results(self, live_context):
        result = await hubspot.execute_action("search_contacts", {"query": "test", "limit": 5}, live_context)
        data = result.result.data
        assert "results" in data

    async def test_respects_limit(self, live_context):
        result = await hubspot.execute_action("search_contacts", {"query": "a", "limit": 2}, live_context)
        data = result.result.data
        assert len(data.get("results", [])) <= 2


class TestGetRecentContacts:
    async def test_returns_contacts(self, live_context):
        result = await hubspot.execute_action("get_recent_contacts", {"limit": 5}, live_context)
        data = result.result.data
        assert "recent_contacts" in data


class TestGetContactEmails:
    async def test_returns_emails(self, live_context):
        require_contact_id()
        result = await hubspot.execute_action(
            "get_contact_emails",
            {"contact_id": TEST_CONTACT_ID, "email_limit": 3},
            live_context,
        )
        data = result.result.data
        assert "contact_id" in data
        assert "recent_emails" in data
        assert data["contact_id"] == TEST_CONTACT_ID


class TestGetContactNotes:
    async def test_returns_notes(self, live_context):
        require_contact_id()
        result = await hubspot.execute_action(
            "get_contact_notes",
            {"contact_id": TEST_CONTACT_ID, "limit": 5},
            live_context,
        )
        data = result.result.data
        assert data["contact_id"] == TEST_CONTACT_ID
        assert "notes" in data
        assert "total" in data


# ---- Company Management (Read-Only) ----


class TestGetCompany:
    async def test_returns_company(self, live_context):
        require_company_id()
        result = await hubspot.execute_action("get_company", {"company_id": TEST_COMPANY_ID}, live_context)
        data = result.result.data
        assert "company" in data
        assert data["company"]["id"] == TEST_COMPANY_ID


class TestSearchCompanies:
    async def test_search_returns_results(self, live_context):
        result = await hubspot.execute_action("search_companies", {"query": "test", "limit": 5}, live_context)
        data = result.result.data
        assert "results" in data


class TestGetCompanyNotes:
    async def test_returns_notes(self, live_context):
        require_company_id()
        result = await hubspot.execute_action(
            "get_company_notes",
            {"company_id": TEST_COMPANY_ID, "limit": 5},
            live_context,
        )
        data = result.result.data
        assert data["company_id"] == TEST_COMPANY_ID
        assert "notes" in data


# ---- Deal Management (Read-Only) ----


class TestGetDeals:
    async def test_single_page(self, live_context):
        result = await hubspot.execute_action(
            "get_deals",
            {
                "limit": 5,
                "sort_property": "hs_lastmodifieddate",
                "sort_direction": "DESC",
                "fetch_all": False,
            },
            live_context,
        )
        data = result.result.data
        assert "results" in data
        assert "total" in data

    async def test_respects_limit(self, live_context):
        result = await hubspot.execute_action("get_deals", {"limit": 2, "fetch_all": False}, live_context)
        data = result.result.data
        assert len(data.get("results", [])) <= 2


class TestGetDeal:
    async def test_returns_deal(self, live_context):
        require_deal_id()
        result = await hubspot.execute_action("get_deal", {"deal_id": TEST_DEAL_ID}, live_context)
        data = result.result.data
        assert "deal" in data

    async def test_custom_properties(self, live_context):
        require_deal_id()
        result = await hubspot.execute_action(
            "get_deal",
            {
                "deal_id": TEST_DEAL_ID,
                "properties": ["dealname", "amount", "closedate"],
            },
            live_context,
        )
        data = result.result.data
        assert "deal" in data


class TestSearchDeals:
    async def test_search_returns_results(self, live_context):
        result = await hubspot.execute_action(
            "search_deals",
            {"query": "deal", "limit": 5, "fetch_all": False},
            live_context,
        )
        data = result.result.data
        assert "results" in data


class TestGetDealPipelines:
    async def test_returns_pipelines(self, live_context):
        result = await hubspot.execute_action("get_deal_pipelines", {}, live_context)
        data = result.result.data
        assert "pipelines" in data
        assert len(data["pipelines"]) > 0


class TestGetDealNotes:
    async def test_returns_notes(self, live_context):
        require_deal_id()
        result = await hubspot.execute_action("get_deal_notes", {"deal_id": TEST_DEAL_ID, "limit": 5}, live_context)
        data = result.result.data
        assert data["deal_id"] == TEST_DEAL_ID
        assert "notes" in data


# ---- Ticket Management (Read-Only) ----


class TestGetRecentTickets:
    @pytest.mark.parametrize("limit", [5, 100])
    async def test_returns_provider_response_without_dropping_tickets(self, live_context, limit):
        result = await hubspot.execute_action(
            "get_recent_tickets",
            {
                "limit": limit,
                "sort_property": "hs_lastmodifieddate",
                "sort_direction": "DESC",
            },
            live_context,
        )
        assert result.type == ResultType.ACTION, f"Unexpected SDK result type: {result.type}"
        tickets = result.result.data["tickets"]
        assert tickets == live_context.api_responses[-1]
        assert isinstance(tickets["total"], int)
        assert isinstance(tickets["results"], list)
        assert len(tickets["results"]) <= limit
        if not tickets["results"]:
            pytest.skip("No tickets in the test account; ticket-record assertions were not exercised")
        for ticket in tickets["results"]:
            assert isinstance(ticket["id"], str)
            assert isinstance(ticket["properties"], dict)
            for value in ticket["properties"].values():
                assert value is None or isinstance(value, str)
        modified_dates = [ticket["properties"].get("hs_lastmodifieddate") for ticket in tickets["results"]]
        modified_dates = [value for value in modified_dates if value]
        assert modified_dates == sorted(modified_dates, reverse=True)
        if "paging" in tickets:
            assert "after" in tickets["paging"]["next"]

    async def test_known_null_subject_ticket_is_preserved(self, live_context, env_credentials):
        ticket_id = env_credentials("HUBSPOT_TEST_UNSET_SUBJECT_TICKET_ID")
        if not ticket_id:
            pytest.skip("HUBSPOT_TEST_UNSET_SUBJECT_TICKET_ID not set — null-subject live regression not exercised")

        result = await hubspot.execute_action("get_recent_tickets", {"limit": 100}, live_context)

        assert result.type == ResultType.ACTION, f"Unexpected SDK result type: {result.type}"
        provider_response = live_context.api_responses[-1]
        target = next((ticket for ticket in provider_response["results"] if ticket["id"] == ticket_id), None)
        assert target is not None, "Configured ticket must be among the latest 100 modified tickets in this account"
        assert "subject" in target["properties"], (
            "Configured fixture must have an explicit null subject, not an omitted one"
        )
        assert target["properties"]["subject"] is None, (
            "Configured fixture must have subject=null in the search response"
        )
        assert result.result.data["tickets"] == provider_response


# ---- Properties Discovery (Read-Only) ----


class TestGetDealProperties:
    async def test_returns_properties(self, live_context):
        result = await hubspot.execute_action("get_deal_properties", {"include_details": True}, live_context)
        data = result.result.data
        assert "properties" in data
        assert data["total_properties"] > 0

    async def test_custom_properties_counted(self, live_context):
        result = await hubspot.execute_action("get_deal_properties", {"include_details": True}, live_context)
        data = result.result.data
        assert "custom_properties_count" in data
        assert isinstance(data["custom_properties_count"], int)


class TestGetContactProperties:
    async def test_returns_properties(self, live_context):
        result = await hubspot.execute_action("get_contact_properties", {"include_details": False}, live_context)
        data = result.result.data
        assert "properties" in data
        assert data["total_properties"] > 0


class TestGetCompanyProperties:
    async def test_returns_properties(self, live_context):
        result = await hubspot.execute_action("get_company_properties", {"include_details": False}, live_context)
        data = result.result.data
        assert "properties" in data
        assert data["total_properties"] > 0


# ---- Lists (Read-Only) ----


class TestGetLists:
    async def test_returns_lists(self, live_context):
        result = await hubspot.execute_action("get_lists", {"processing_types": ["DYNAMIC", "MANUAL"]}, live_context)
        data = result.result.data
        assert "lists" in data
        assert "total_lists" in data


class TestGetList:
    async def test_returns_list_details(self, live_context):
        require_list_id()
        result = await hubspot.execute_action("get_list", {"list_id": TEST_LIST_ID}, live_context)
        data = result.result.data
        assert "list" in data


class TestSearchLists:
    async def test_search_returns_results(self, live_context):
        result = await hubspot.execute_action("search_lists", {"query": "Customer", "count": 5}, live_context)
        data = result.result.data
        assert "results" in data


class TestGetListMemberships:
    async def test_returns_memberships(self, live_context):
        require_list_id()
        result = await hubspot.execute_action(
            "get_list_memberships", {"list_id": TEST_LIST_ID, "limit": 10}, live_context
        )
        data = result.result.data
        assert "memberships" in data


# ---- Associations (Read-Only) ----


class TestGetContactAssociations:
    async def test_returns_associations(self, live_context):
        require_contact_id()
        result = await hubspot.execute_action(
            "get_contact_associations",
            {
                "contact_id": TEST_CONTACT_ID,
                "association_types": ["companies", "deals"],
            },
            live_context,
        )
        data = result.result.data
        assert data["contact_id"] == TEST_CONTACT_ID
        assert "errors" not in data, data.get("errors")
        assert set(data["has_more"]) == {"companies", "deals"}
        for link in data["associations"]["companies"] + data["associations"]["deals"]:
            assert link["toObjectId"]
            assert all("typeId" in association_type for association_type in link["associationTypes"])


class TestGetCompanyAssociations:
    async def test_returns_associations(self, live_context):
        require_company_id()
        result = await hubspot.execute_action(
            "get_company_associations",
            {"company_id": TEST_COMPANY_ID, "association_types": ["contacts", "deals"]},
            live_context,
        )
        data = result.result.data
        assert data["company_id"] == TEST_COMPANY_ID
        assert "associations" in data


class TestGetDealAssociations:
    async def test_returns_associations(self, live_context):
        require_deal_id()
        result = await hubspot.execute_action(
            "get_deal_associations",
            {"deal_id": TEST_DEAL_ID, "association_types": ["contacts", "companies"]},
            live_context,
        )
        data = result.result.data
        assert data["deal_id"] == TEST_DEAL_ID
        assert "associations" in data
        assert "errors" not in data, data.get("errors")


class TestGetAssociationLabels:
    async def test_lists_deal_to_contact_types(self, live_context):
        result = await hubspot.execute_action(
            "get_association_labels", {"from_object_type": "deals", "to_object_type": "contacts"}, live_context
        )
        assert result.type == ResultType.ACTION, result.result
        labels = result.result.data["labels"]
        # Every portal has HubSpot's unlabelled deal-to-contact type
        assert any(label["category"] == "HUBSPOT_DEFINED" for label in labels)
        assert all(isinstance(label["typeId"], int) for label in labels)


# ---- Owner (Read-Only) ----


class TestGetOwner:
    async def test_returns_owner(self, live_context):
        require_owner_id()
        result = await hubspot.execute_action("get_owner", {"owner_id": TEST_OWNER_ID}, live_context)
        data = result.result.data
        assert "owner" in data
        assert data["owner"]["id"] == TEST_OWNER_ID

    async def test_owner_has_expected_fields(self, live_context):
        require_owner_id()
        result = await hubspot.execute_action("get_owner", {"owner_id": TEST_OWNER_ID}, live_context)
        owner = result.result.data["owner"]
        assert "email" in owner
        assert "firstName" in owner
        assert "lastName" in owner


class TestSearchOwners:
    async def test_finds_owner_by_email_and_name(self, live_context):
        require_owner_id()
        owner = (await hubspot.execute_action("get_owner", {"owner_id": TEST_OWNER_ID}, live_context)).result.data
        email = owner["owner"]["email"]

        by_email = await hubspot.execute_action("search_owners", {"email": email}, live_context)
        assert by_email.type == ResultType.ACTION, by_email.result
        assert [found["id"] for found in by_email.result.data["owners"]] == [TEST_OWNER_ID]

        name = owner["owner"]["lastName"] or owner["owner"]["firstName"]
        if name:
            by_name = await hubspot.execute_action("search_owners", {"name": name.upper()}, live_context)
            assert TEST_OWNER_ID in [found["id"] for found in by_name.result.data["owners"]]


# ---- Any object type (Read-Only) ----


class TestSearchCrmObjects:
    async def test_pages_through_deals(self, live_context):
        first = await hubspot.execute_action(
            "search_crm_objects",
            {"object_type": "deals", "limit": 1, "sort_property": "createdate", "sort_direction": "DESCENDING"},
            live_context,
        )
        assert first.type == ResultType.ACTION, first.result
        data = first.result.data
        if not data["has_more"]:
            pytest.skip("The portal needs at least 2 deals")
        second = await hubspot.execute_action(
            "search_crm_objects",
            {
                "object_type": "deals",
                "limit": 1,
                "sort_property": "createdate",
                "sort_direction": "DESCENDING",
                "after": data["after"],
            },
            live_context,
        )
        assert second.result.data["results"][0]["id"] != data["results"][0]["id"]

    async def test_contacts_linked_to_company_with_urls(self, live_context):
        require_company_id()
        result = await hubspot.execute_action(
            "search_crm_objects",
            {
                "object_type": "contacts",
                "associated_with": {"object_type": "companies", "id": TEST_COMPANY_ID},
                "properties": ["email"],
                "include_urls": True,
            },
            live_context,
        )
        assert result.type == ResultType.ACTION, result.result
        for contact in result.result.data["results"]:
            assert f"/record/0-1/{contact['id']}" in contact["url"]

    async def test_owner_filter_matches_records(self, live_context):
        require_owner_id()
        result = await hubspot.execute_action(
            "search_crm_objects",
            {
                "object_type": "deals",
                "filters": [{"propertyName": "hubspot_owner_id", "operator": "EQ", "value": TEST_OWNER_ID}],
                "properties": ["hubspot_owner_id"],
                "limit": 20,
            },
            live_context,
        )
        assert result.type == ResultType.ACTION, result.result
        for deal in result.result.data["results"]:
            assert deal["properties"]["hubspot_owner_id"] == TEST_OWNER_ID


class TestGetCrmObjects:
    async def test_reads_contact_with_companies(self, live_context):
        require_contact_id()
        result = await hubspot.execute_action(
            "get_crm_objects",
            {
                "object_type": "contacts",
                "ids": [TEST_CONTACT_ID, "1"],
                "properties": ["email"],
                "associations": ["companies"],
            },
            live_context,
        )
        assert result.type == ResultType.ACTION, result.result
        data = result.result.data
        contact = next(record for record in data["results"] if record["id"] == TEST_CONTACT_ID)
        assert "email" in contact["properties"]
        assert isinstance(contact["associations"]["companies"], list)
        assert "errors" not in data, data.get("errors")


class TestGetObjectProperties:
    async def test_finds_deal_stage_with_options(self, live_context):
        result = await hubspot.execute_action(
            "get_object_properties",
            {"object_type": "deals", "query": "deal stage", "include_details": True},
            live_context,
        )
        assert result.type == ResultType.ACTION, result.result
        stage = next(prop for prop in result.result.data["properties"] if prop["name"] == "dealstage")
        assert stage["options"] and all(option["value"] for option in stage["options"])


class TestGetAccountDetails:
    async def test_returns_portal_and_time_zone(self, live_context):
        result = await hubspot.execute_action("get_account_details", {}, live_context)
        assert result.type == ResultType.ACTION, result.result
        account = result.result.data["account"]
        assert isinstance(account["portalId"], int)
        assert account["timeZone"]


# ---- Tasks (Read-Only) ----


async def search_tasks(live_context, inputs):
    result = await hubspot.execute_action("list_tasks", inputs, live_context)
    assert result.type == ResultType.ACTION, result.result
    return result.result.data


class TestListTasksSearch:
    async def test_owner_open_tasks_due_before_tomorrow(self, live_context):
        require_owner_id()
        due_before = (datetime.now(timezone.utc) + timedelta(days=1)).replace(microsecond=0)
        data = await search_tasks(
            live_context,
            {
                "owner_id": TEST_OWNER_ID,
                "exclude_completed": True,
                "due_before": due_before.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "hs_task_properties": ["hs_task_status", "hubspot_owner_id", "hs_timestamp"],
                "limit": 20,
            },
        )
        assert data["total_matching"] >= data["total"]
        for task in data["tasks"]:
            assert task["properties"]["hubspot_owner_id"] == TEST_OWNER_ID
            assert task["properties"]["hs_task_status"] != "COMPLETED"
            # Due dates come back as e.g. "27 Oct 2026 08:00 PM UTC"; dropping the seconds only makes them earlier
            due = datetime.strptime(task["properties"]["hs_timestamp"], "%d %b %Y %I:%M %p UTC").replace(
                tzinfo=timezone.utc
            )
            assert due < due_before
            assert "associations" not in task

    async def test_owner_email_finds_same_tasks_as_owner_id(self, live_context):
        require_owner_id()
        owner = (await hubspot.execute_action("get_owner", {"owner_id": TEST_OWNER_ID}, live_context)).result.data
        by_id = await search_tasks(live_context, {"owner_id": TEST_OWNER_ID, "limit": 1})
        by_email = await search_tasks(live_context, {"owner_email": owner["owner"]["email"], "limit": 1})
        assert by_email["total_matching"] == by_id["total_matching"]

    async def test_contact_filter_returns_tasks_linked_to_contact(self, live_context):
        require_contact_id()
        data = await search_tasks(
            live_context, {"contact_id": TEST_CONTACT_ID, "limit": 20, "include_associations": True}
        )
        if not data["tasks"]:
            pytest.skip("No tasks linked to HUBSPOT_TEST_CONTACT_ID; association filter not exercised")
        for task in data["tasks"]:
            linked = [contact["id"] for contact in task["associations"].get("contacts", {}).get("results", [])]
            assert TEST_CONTACT_ID in linked


# ---- Calls and Meetings (Read-Only) ----


class TestGetContactCallsAndMeetings:
    async def test_returns_calls_and_meetings(self, live_context):
        require_contact_id()
        result = await hubspot.execute_action(
            "get_contact_calls_and_meetings",
            {"contact_id": TEST_CONTACT_ID, "limit": 5},
            live_context,
        )
        data = result.result.data
        assert data["contact_id"] == TEST_CONTACT_ID
        assert "calls" in data
        assert "meetings" in data
        assert "total_calls" in data
        assert "total_meetings" in data


class TestGetDealCallsAndMeetings:
    async def test_returns_calls_and_meetings(self, live_context):
        require_deal_id()
        result = await hubspot.execute_action(
            "get_deal_calls_and_meetings",
            {"deal_id": TEST_DEAL_ID, "limit": 5},
            live_context,
        )
        data = result.result.data
        assert data["deal_id"] == TEST_DEAL_ID
        assert "calls" in data
        assert "meetings" in data


# ---- Legacy read optimizations (no records are created or changed) ----


class TestLegacyReadEfficiency:
    async def test_filtered_tasks_return_one_small_page_without_associations(self, readonly_context):
        result = await hubspot.execute_action(
            "list_tasks",
            {"exclude_completed": True, "limit": 1, "hs_task_properties": ["hs_task_subject"]},
            readonly_context,
        )
        assert result.type == ResultType.ACTION, result.result
        data = result.result.data
        assert len(data["tasks"]) <= 1
        assert data["total_matching"] >= len(data["tasks"])
        assert len(readonly_context.api_responses) == 1
        assert all("associations" not in task for task in data["tasks"])

    async def test_deal_date_filter_matches_real_closedates(self, readonly_context):
        require_deal_id()
        response = await readonly_context.fetch(
            f"https://api.hubapi.com/crm/objects/2026-09/deals/{TEST_DEAL_ID}", params={"properties": "closedate"}
        )
        closedate = response.data["properties"].get("closedate")
        if not closedate:
            pytest.skip("Configured deal has no closedate; use a deal with a close date")
        close_time = datetime.fromisoformat(closedate.replace("Z", "+00:00"))
        start = close_time - timedelta(seconds=1)
        end = close_time + timedelta(seconds=1)
        result = await hubspot.execute_action(
            "search_deals",
            {
                "close_date_start": start.strftime("%Y-%m-%d %H:%M:%S"),
                "close_date_end": end.strftime("%Y-%m-%d %H:%M:%S"),
                "properties": ["closedate"],
                "limit": 2,
            },
            readonly_context,
        )
        assert result.type == ResultType.ACTION, result.result
        data = result.result.data
        assert data["results"], "Known deal was not found in its close-date window; confirm it is search-indexed"
        assert data["total_matching"] >= len(data["results"])
        assert len(readonly_context.api_responses) == 2  # Fixture lookup, then one search page
        # The saved response is before the action converts dates to display strings.
        for deal in readonly_context.api_responses[-1]["results"]:
            actual = datetime.fromisoformat(deal["properties"]["closedate"].replace("Z", "+00:00"))
            assert start.replace(microsecond=0) <= actual <= end.replace(microsecond=0)

    async def test_list_member_ids_skip_contact_reads(self, readonly_context):
        require_list_id()
        result = await hubspot.execute_action(
            "get_list_members",
            {"list_id": TEST_LIST_ID, "limit": 1, "include_contact_details": False},
            readonly_context,
        )
        assert result.type == ResultType.ACTION, result.result
        data = result.result.data
        assert len(readonly_context.api_responses) == 2  # Metadata and memberships only
        assert len(data["members"]) <= 1
        for member in data["members"]:
            assert member["contact_id"]
            assert "properties" not in member
        assert data["has_more"] == (data["after"] is not None)

    async def test_list_member_details_and_continuation(self, readonly_context):
        require_list_id()
        first = await hubspot.execute_action(
            "get_list_members", {"list_id": TEST_LIST_ID, "limit": 1}, readonly_context
        )
        assert first.type == ResultType.ACTION, first.result
        page = first.result.data
        assert not page.get("errors"), page.get("errors")
        if not page["members"]:
            pytest.skip("Configured list has no readable contacts; contact detail assertion not exercised")
        assert "properties" in page["members"][0]
        if not page["has_more"]:
            pytest.skip("Use a contact list with at least two members to exercise continuation")
        second = await hubspot.execute_action(
            "get_list_members", {"list_id": TEST_LIST_ID, "limit": 1, "after": page["after"]}, readonly_context
        )
        assert second.type == ResultType.ACTION, second.result
        assert not second.result.data.get("errors"), second.result.data.get("errors")
        assert second.result.data["members"], "Membership cursor did not return the next member"
        assert second.result.data["members"][0]["contact_id"] != page["members"][0]["contact_id"]

    async def test_company_owner_id_skips_owner_lookup(self, readonly_context):
        require_owner_id()
        result = await hubspot.execute_action(
            "search_companies_by_owner_name",
            {"owner_id": TEST_OWNER_ID, "limit": 1, "properties": ["hubspot_owner_id"]},
            readonly_context,
        )
        assert result.type == ResultType.ACTION, result.result
        assert len(readonly_context.api_responses) == 1
        assert readonly_context.fetch.call_args.args[0].endswith("/companies/search")
        assert result.result.data["owner"]["id"] == TEST_OWNER_ID
        for company in result.result.data["companies"]:
            assert company["properties"]["hubspot_owner_id"] == TEST_OWNER_ID

    async def test_company_owner_email_uses_filtered_owner_lookup(self, readonly_context):
        require_owner_id()
        owner = await hubspot.execute_action("get_owner", {"owner_id": TEST_OWNER_ID}, readonly_context)
        assert owner.type == ResultType.ACTION, owner.result
        email = owner.result.data["owner"].get("email")
        if not email:
            pytest.skip("Configured owner has no email")
        result = await hubspot.execute_action(
            "search_companies_by_owner_name", {"owner_email": email, "limit": 1}, readonly_context
        )
        assert result.type == ResultType.ACTION, result.result
        assert result.result.data["owner"]["id"] == TEST_OWNER_ID
        assert len(readonly_context.api_responses) == 3  # Fixture lookup, filtered owners, companies
        lookup = readonly_context.fetch.call_args_list[-2]
        assert lookup.kwargs["params"]["email"] == email

    @pytest.mark.parametrize("object_type", ["contact", "deal"])
    async def test_call_history_reads_metadata_without_transcripts(self, readonly_context, object_type):
        object_id = TEST_CONTACT_ID if object_type == "contact" else TEST_DEAL_ID
        if not object_id:
            pytest.skip(f"HUBSPOT_TEST_{object_type.upper()}_ID not set")
        result = await hubspot.execute_action(
            f"get_{object_type}_calls_and_meetings", {f"{object_type}_id": object_id, "limit": 2}, readonly_context
        )
        assert result.type == ResultType.ACTION, result.result
        assert len(readonly_context.api_responses) == 2
        assert all("transcript" not in call for call in result.result.data["calls"])
        assert all("/transcripts/" not in call.args[0] for call in readonly_context.fetch.call_args_list)

    @pytest.mark.parametrize("object_type", ["contact", "deal"])
    async def test_call_transcripts_can_be_requested_explicitly(self, readonly_context, object_type):
        object_id = TEST_CONTACT_ID if object_type == "contact" else TEST_DEAL_ID
        if not object_id:
            pytest.skip(f"HUBSPOT_TEST_{object_type.upper()}_ID not set")
        inputs = {f"{object_type}_id": object_id, "limit": 5}
        action = f"get_{object_type}_calls_and_meetings"
        metadata = await hubspot.execute_action(action, inputs, readonly_context)
        assert metadata.type == ResultType.ACTION, metadata.result
        transcribed_ids = {
            call["id"]
            for call in metadata.result.data["calls"]
            if call.get("properties", {}).get("hs_call_transcription_id")
        }
        if not transcribed_ids:
            pytest.skip("Use a record with a real transcript ID among its five latest calls")
        result = await hubspot.execute_action(action, {**inputs, "include_transcripts": True}, readonly_context)
        assert result.type == ResultType.ACTION, result.result
        calls = [call for call in result.result.data["calls"] if call["id"] in transcribed_ids]
        assert calls, "Transcribed fixture calls changed between reads"
        for call in calls:
            assert "transcript_error" not in call, call.get("transcript_error")
            assert isinstance(call.get("transcript"), list)

    async def test_known_ticket_conversation_uses_current_record_endpoint(self, readonly_context, env_credentials):
        ticket_id = env_credentials("HUBSPOT_TEST_CONVERSATION_TICKET_ID")
        if not ticket_id:
            pytest.skip("Set HUBSPOT_TEST_CONVERSATION_TICKET_ID to a ticket with existing message replies")
        result = await hubspot.execute_action("get_ticket_conversation", {"ticket_id": ticket_id}, readonly_context)
        assert result.type == ResultType.ACTION, result.result
        conversation = result.result.data["conversation"]
        assert conversation["thread_id"], "Configured ticket must have a linked conversation"
        assert conversation["results"], "Configured ticket must contain readable message replies"
        assert (
            readonly_context.fetch.call_args_list[0]
            .args[0]
            .startswith(f"https://api.hubapi.com/crm/objects/2026-09/tickets/{ticket_id}?")
        )
        for message in conversation["results"]:
            assert message["message_id"] and message["message"]


# ---- Destructive Tests (Write Operations) ----
# These create, update, or delete real data in HubSpot.
# Only run with: pytest -m "integration and destructive" --run-hubspot-destructive


@pytest.mark.destructive
class TestAddContactToList:
    async def test_add_contact_to_static_list(self, live_context):
        require_contact_id()
        require_list_id()

        was_member = await contact_is_in_test_list(live_context)
        try:
            result = await hubspot.execute_action(
                "add_contact_to_list",
                {"list_id": TEST_LIST_ID, "contact_id": TEST_CONTACT_ID},
                live_context,
            )
            api_result = result.result.data["result"]

            assert "category" not in api_result
            assert await contact_is_in_test_list(live_context)
        finally:
            if not was_member:
                await hubspot.execute_action(
                    "remove_contact_from_list",
                    {"list_id": TEST_LIST_ID, "contact_id": TEST_CONTACT_ID},
                    live_context,
                )


@pytest.mark.destructive
class TestRemoveContactFromList:
    async def test_remove_contact_from_static_list(self, live_context):
        require_contact_id()
        require_list_id()

        was_member = await contact_is_in_test_list(live_context)
        try:
            if not was_member:
                await hubspot.execute_action(
                    "add_contact_to_list",
                    {"list_id": TEST_LIST_ID, "contact_id": TEST_CONTACT_ID},
                    live_context,
                )

            result = await hubspot.execute_action(
                "remove_contact_from_list",
                {"list_id": TEST_LIST_ID, "contact_id": TEST_CONTACT_ID},
                live_context,
            )
            api_result = result.result.data["result"]

            assert TEST_CONTACT_ID in api_result.get("recordIdsRemoved", [])
            assert not await contact_is_in_test_list(live_context)
        finally:
            restore_action = "add_contact_to_list" if was_member else "remove_contact_from_list"
            await hubspot.execute_action(
                restore_action,
                {"list_id": TEST_LIST_ID, "contact_id": TEST_CONTACT_ID},
                live_context,
            )


@pytest.mark.destructive
class TestCreateContact:
    async def test_creates_contact(self, live_context):
        result = await hubspot.execute_action(
            "create_contact",
            {
                "properties": {
                    "email": f"integration-test-{os.getpid()}@example.com",
                    "firstname": "Integration",
                    "lastname": "Test",
                }
            },
            live_context,
        )
        data = result.result.data
        assert "contact" in data
        assert data["contact"]["id"] is not None


@pytest.mark.destructive
class TestUpdateContact:
    async def test_updates_contact(self, live_context):
        require_contact_id()
        result = await hubspot.execute_action(
            "update_contact",
            {
                "contact_id": TEST_CONTACT_ID,
                "properties": {"jobtitle": "Integration Test"},
            },
            live_context,
        )
        data = result.result.data
        assert "contact" in data


@pytest.mark.destructive
class TestCreateCompany:
    async def test_creates_company(self, live_context):
        result = await hubspot.execute_action(
            "create_company",
            {
                "properties": {
                    "name": f"Integration Test Co {os.getpid()}",
                    "domain": "integration-test.example.com",
                }
            },
            live_context,
        )
        data = result.result.data
        assert "company" in data
        assert data["company"]["id"] is not None


@pytest.mark.destructive
class TestUpdateCompany:
    async def test_updates_company(self, live_context):
        require_company_id()
        result = await hubspot.execute_action(
            "update_company",
            {
                "company_id": TEST_COMPANY_ID,
                "properties": {"description": "Integration test update"},
            },
            live_context,
        )
        data = result.result.data
        assert "company" in data


@pytest.mark.destructive
class TestCreateDeal:
    async def test_creates_deal(self, live_context):
        result = await hubspot.execute_action(
            "create_deal",
            {
                "properties": {
                    "dealname": f"Integration Test Deal {os.getpid()}",
                    "amount": "1000",
                    "pipeline": "default",
                }
            },
            live_context,
        )
        data = result.result.data
        assert "deal" in data


@pytest.mark.destructive
class TestUpdateDeal:
    async def test_updates_deal(self, live_context):
        require_deal_id()
        result = await hubspot.execute_action(
            "update_deal",
            {
                "deal_id": TEST_DEAL_ID,
                "properties": {"dealname": "Integration Test Updated Deal"},
            },
            live_context,
        )
        data = result.result.data
        assert "deal" in data


@pytest.mark.destructive
class TestNoteWorkflow:
    """End-to-end workflow: create → read → update → delete a note."""

    async def test_full_note_lifecycle(self, live_context):
        require_contact_id()
        note_id = None
        try:
            # Step 1: Create
            create_result = await hubspot.execute_action(
                "create_note",
                {
                    "note_body": "Integration test note — will be deleted.",
                    "contact_id": TEST_CONTACT_ID,
                },
                live_context,
            )
            assert create_result.result.data["success"] is True
            note_id = create_result.result.data["note"]["id"]
            assert note_id is not None

            # Step 2: Read. get_contact_notes uses HubSpot search, which takes a few seconds to index a new note
            note_ids = []
            for _ in range(15):
                read_result = await hubspot.execute_action(
                    "get_contact_notes",
                    {"contact_id": TEST_CONTACT_ID, "limit": 5},
                    live_context,
                )
                note_ids = [n["id"] for n in read_result.result.data["notes"]]
                if note_id in note_ids:
                    break
                await asyncio.sleep(2)
            assert note_id in note_ids

            # Step 3: Update
            update_result = await hubspot.execute_action(
                "update_note",
                {"note_id": note_id, "note_body": "Updated integration test note."},
                live_context,
            )
            assert update_result.result.data["success"] is True

            # Step 4: Delete
            delete_result = await hubspot.execute_action("delete_note", {"note_id": note_id}, live_context)
            assert delete_result.result.data["success"] is True
            note_id = None
        finally:
            if note_id:
                await hubspot.execute_action("delete_note", {"note_id": note_id}, live_context)


@pytest.mark.destructive
class TestAddTicketComment:
    async def test_adds_internal_note_and_associates_it_to_ticket(self, live_context):
        require_ticket_id()
        note_id = None
        try:
            result = await hubspot.execute_action(
                "add_ticket_comment",
                {
                    "ticket_id": TEST_TICKET_ID,
                    "comment": f"Integration test internal ticket note {os.getpid()}",
                },
                live_context,
            )
            data = result.result.data
            assert data["result"]["success"] is True
            note_id = data["result"]["note"]["id"]
            assert note_id
            assert data["result"]["verification"] is not None

            verification_response = await live_context.fetch(
                f"https://api.hubapi.com/crm/v3/objects/notes/{note_id}",
                method="GET",
                params={"associations": "ticket"},
            )
            association_results = verification_response.data.get("associations", {}).get("tickets", {}).get(
                "results", []
            ) or verification_response.data.get("associations", {}).get("ticket", {}).get("results", [])
            assert any(str(association.get("id")) == str(TEST_TICKET_ID) for association in association_results)
        finally:
            if note_id:
                await hubspot.execute_action("delete_note", {"note_id": note_id}, live_context)


CONTACTS_URL = "https://api.hubapi.com/crm/v3/objects/contacts"


def unique_suffix():
    return f"{os.getpid()}{int(time.time() * 1000)}"


async def create_disposable_contact(context, created_contact_ids, **properties):
    response = await context.fetch(CONTACTS_URL, method="POST", json={"properties": properties})
    contact_id = str(response.data["id"])
    created_contact_ids.append(contact_id)
    return contact_id


async def delete_contacts(context, contact_ids):
    for contact_id in contact_ids:
        await context.fetch(f"{CONTACTS_URL}/{contact_id}", method="DELETE")


async def wait_until_name_is_searchable(context, first_name, last_name, contact_id):
    # Name matching uses HubSpot search, which takes a few seconds to index a new contact and
    # answers inconsistently for a while after, so require several hits in a row
    filters = [
        {"propertyName": "firstname", "operator": "EQ", "value": first_name},
        {"propertyName": "lastname", "operator": "EQ", "value": last_name},
    ]
    hits = 0
    for _ in range(20):
        response = await context.fetch(
            f"{CONTACTS_URL}/search", method="POST", json={"filterGroups": [{"filters": filters}], "limit": 5}
        )
        found = [str(c["id"]) for c in response.data.get("results", [])] == [contact_id]
        hits = hits + 1 if found else 0
        if hits == 3:
            return
        await asyncio.sleep(2)
    pytest.fail(f"Contact {contact_id} never became searchable by name")


async def log_and_collect_created_ids(context, inputs, created_ids):
    """Run log_linkedin_messages, keeping every ID from HubSpot's raw batch response for cleanup."""
    responses_before = len(context.api_responses)
    try:
        return await hubspot.execute_action("log_linkedin_messages", inputs, context)
    finally:
        for body in context.api_responses[responses_before:]:
            if isinstance(body, dict) and any(
                "hs_communication_body" in (r.get("properties") or {}) for r in body.get("results", [])
            ):
                created_ids.update(str(item["id"]) for item in body["results"] if item.get("id"))


async def linked_contact_ids(context, communication_id):
    result = await hubspot.execute_action("get_linkedin_message", {"communication_id": communication_id}, context)
    communication = result.result.data["communication"]
    contact_ids = frozenset(
        str(a["id"]) for a in communication.get("associations", {}).get("contacts", {}).get("results", [])
    )
    return communication["properties"]["hs_communication_body"], contact_ids


@pytest.mark.destructive
class TestBulkLinkedInMessages:
    """Bulk logging against real HubSpot: several contacts, each matching method, and a mixed batch."""

    async def test_logs_distinct_messages_on_contacts_found_by_id_email_and_name(self, live_context):
        suffix = unique_suffix()
        contact_ids, created_ids = [], set()
        try:
            by_id = await create_disposable_contact(live_context, contact_ids, email=f"li-id-{suffix}@example.com")
            email = f"li-email-{suffix}@example.com"
            by_email = await create_disposable_contact(live_context, contact_ids, email=email)
            first_name, last_name = f"Linked{suffix}", "Bulktest"
            by_name = await create_disposable_contact(
                live_context,
                contact_ids,
                email=f"li-name-{suffix}@example.com",
                firstname=first_name,
                lastname=last_name,
            )
            await wait_until_name_is_searchable(live_context, first_name, last_name, by_name)

            rows = [
                ({"contact_id": by_id}, by_id),
                ({"email": email.upper()}, by_email),
                ({"first_name": first_name, "last_name": last_name}, by_name),
            ]
            bodies = [f"Bulk LinkedIn test {suffix} row {i}" for i in range(len(rows))]
            result = await log_and_collect_created_ids(
                live_context,
                {"messages": [{**row, "message_body": body} for (row, _), body in zip(rows, bodies)]},
                created_ids,
            )

            data = result.result.data
            assert (data["logged"], data["success"]) == (3, True), data
            assert [(r["status"], r["contact_id"]) for r in data["results"]] == [("logged", c) for _, c in rows]
            # HubSpot may not say which ID is which row, so every created ID is on a row or listed as unmatched
            reported_ids = [r["communication_id"] for r in data["results"] if r["communication_id"]]
            assert sorted(reported_ids + data["unmatched_communication_ids"]) == sorted(created_ids)
            saved = {await linked_contact_ids(live_context, created_id) for created_id in created_ids}
            assert saved == {(body, frozenset({contact_id})) for (_, contact_id), body in zip(rows, bodies)}
        finally:
            for created_id in created_ids:
                await hubspot.execute_action("delete_linkedin_message", {"communication_id": created_id}, live_context)
            await delete_contacts(live_context, contact_ids)

    async def test_mixed_batch_with_a_missing_contact(self, live_context):
        suffix = unique_suffix()
        contact_ids, created_ids = [], set()
        try:
            valid_id = await create_disposable_contact(
                live_context, contact_ids, email=f"li-mixed-{suffix}@example.com"
            )
            body = f"Mixed batch LinkedIn test {suffix}"
            result = await log_and_collect_created_ids(
                live_context,
                {"messages": [{"contact_id": valid_id}, {"contact_id": "1"}], "default_message_body": body},
                created_ids,
            )

            # HubSpot rejects a whole create batch that links a missing contact, so that row is skipped up front
            data = result.result.data
            assert [r["status"] for r in data["results"]] == ["logged", "not_found"], data
            assert data["success"] is False
            assert data["results"][0]["communication_id"] in created_ids
            assert len(created_ids) == 1
            assert await linked_contact_ids(live_context, next(iter(created_ids))) == (body, frozenset({valid_id}))
        finally:
            for created_id in created_ids:
                await hubspot.execute_action("delete_linkedin_message", {"communication_id": created_id}, live_context)
            await delete_contacts(live_context, contact_ids)


@pytest.mark.destructive
class TestLinkedInMessageWorkflow:
    """End-to-end workflow: log → read → update → delete a LinkedIn message on the test contact."""

    async def test_full_linkedin_message_lifecycle(self, live_context):
        require_contact_id()
        # IDs come from HubSpot's raw create response, so cleanup doesn't depend on the action matching rows
        created_ids = set()
        try:
            log_result = await log_and_collect_created_ids(
                live_context,
                {
                    "messages": [{"contact_id": TEST_CONTACT_ID}],
                    "default_message_body": f"Integration test LinkedIn message {os.getpid()} — will be deleted.",
                },
                created_ids,
            )
            row = log_result.result.data["results"][0]
            communication_id = row["communication_id"]
            assert row["status"] == "logged", row
            assert communication_id

            get_result = await hubspot.execute_action(
                "get_linkedin_message", {"communication_id": communication_id}, live_context
            )
            communication = get_result.result.data["communication"]
            assert communication["properties"]["hs_communication_channel_type"] == "LINKEDIN_MESSAGE"
            contact_ids = [
                str(a["id"]) for a in communication.get("associations", {}).get("contacts", {}).get("results", [])
            ]
            assert str(TEST_CONTACT_ID) in contact_ids

            updated_body = f"Updated integration test LinkedIn message {os.getpid()}."
            update_result = await hubspot.execute_action(
                "update_linkedin_message",
                {"communication_id": communication_id, "message_body": updated_body},
                live_context,
            )
            assert update_result.result.data["success"] is True

            reread = await hubspot.execute_action(
                "get_linkedin_message", {"communication_id": communication_id}, live_context
            )
            assert reread.result.data["communication"]["properties"]["hs_communication_body"] == updated_body

            delete_result = await hubspot.execute_action(
                "delete_linkedin_message", {"communication_id": communication_id}, live_context
            )
            assert delete_result.result.data["success"] is True
            created_ids.discard(communication_id)

            # A deleted (archived) communication is no longer returned by a normal read
            with pytest.raises(HTTPError, match="HTTP 404"):
                await live_context.fetch(
                    f"https://api.hubapi.com/crm/v3/objects/communications/{communication_id}", method="GET"
                )
        finally:
            for created_id in created_ids:
                await hubspot.execute_action("delete_linkedin_message", {"communication_id": created_id}, live_context)


@pytest.mark.destructive
class TestUpsertContacts:
    async def test_creates_then_updates_a_disposable_contact(self, live_context):
        email = f"upsert-{unique_suffix()}@example.com"
        contact_url = f"{CONTACTS_URL}/{email}"
        lookup_params = {"idProperty": "email", "properties": "email,firstname,jobtitle"}
        try:
            created = await hubspot.execute_action(
                "upsert_contacts",
                {"contacts": [{"email": email, "first_name": "Upsert", "properties": {"jobtitle": "First"}}]},
                live_context,
            )
            created_row = created.result.data["results"][0]
            assert created_row["status"] == "created", created_row

            # email is sent only as the upsert key, so check HubSpot still stored it on the new contact
            stored = await live_context.fetch(contact_url, method="GET", params=lookup_params)
            assert str(stored.data["id"]) == created_row["contact_id"]
            assert stored.data["properties"]["email"] == email
            assert stored.data["properties"]["firstname"] == "Upsert"
            assert stored.data["properties"]["jobtitle"] == "First"

            updated = await hubspot.execute_action(
                "upsert_contacts", {"contacts": [{"email": email, "properties": {"jobtitle": "Second"}}]}, live_context
            )
            updated_row = updated.result.data["results"][0]
            assert (updated_row["status"], updated_row["contact_id"]) == ("updated", created_row["contact_id"])

            after = await live_context.fetch(contact_url, method="GET", params=lookup_params)
            assert str(after.data["id"]) == created_row["contact_id"]
            assert after.data["properties"]["jobtitle"] == "Second"
            assert after.data["properties"]["firstname"] == "Upsert"
        finally:
            # Find the contact by email, so it is removed even if the action failed to report its ID
            try:
                found = await live_context.fetch(contact_url, method="GET", params={"idProperty": "email"})
            except HTTPError as e:
                # Only a missing contact means there is nothing to clean up
                if e.status != 404:
                    raise
            else:
                await delete_contacts(live_context, [str(found.data["id"])])

    async def test_upsert_existing_contact_by_email_updates_property(self, live_context):
        require_contact_email()
        contact_url = f"https://api.hubapi.com/crm/v3/objects/contacts/{TEST_CONTACT_EMAIL}"
        lookup_params = {"idProperty": "email", "properties": "jobtitle"}
        before = await live_context.fetch(contact_url, method="GET", params=lookup_params)
        original_job_title = before.data["properties"].get("jobtitle") or ""
        marker = f"Integration test {os.getpid()}"
        try:
            result = await hubspot.execute_action(
                "upsert_contacts",
                {"contacts": [{"email": TEST_CONTACT_EMAIL, "properties": {"jobtitle": marker}}]},
                live_context,
            )
            row = result.result.data["results"][0]
            assert row["status"] == "updated", row
            assert row["contact_id"] == str(before.data["id"])

            after = await live_context.fetch(contact_url, method="GET", params=lookup_params)
            assert str(after.data["id"]) == str(before.data["id"])
            assert after.data["properties"]["jobtitle"] == marker
        finally:
            restore = await hubspot.execute_action(
                "upsert_contacts",
                {"contacts": [{"email": TEST_CONTACT_EMAIL, "properties": {"jobtitle": original_job_title}}]},
                live_context,
            )
            assert restore.type == ResultType.ACTION, f"Could not restore jobtitle: {restore.result}"
            restored = await live_context.fetch(contact_url, method="GET", params=lookup_params)
            assert (restored.data["properties"].get("jobtitle") or "") == original_job_title


@pytest.mark.destructive
class TestCreateAssociation:
    async def test_links_disposable_contact_and_company(self, live_context):
        context = live_context
        created = []
        try:
            for object_type, properties in [
                ("contacts", {"firstname": "Autohive", "lastname": "Association regression"}),
                ("companies", {"name": "Autohive disposable association company"}),
            ]:
                fixture_response = await context.fetch(
                    f"{OBJECTS_API_URL}/{object_type}", method="POST", json={"properties": properties}
                )
                created.append((object_type, fixture_response.data["id"]))
            contact_id, company_id = created[0][1], created[1][1]
            result = await hubspot.execute_action(
                "create_association",
                {
                    "from_object_type": "contacts",
                    "from_object_id": contact_id,
                    "to_object_type": "companies",
                    "to_object_id": company_id,
                },
                context,
            )
            assert result.type == ResultType.ACTION, result.result
            assert result.result.data["success"] is True
            linked_response = await context.fetch(f"{OBJECTS_API_URL}/contacts/{contact_id}/associations/companies")
            assert company_id in {str(row["toObjectId"]) for row in linked_response.data["results"]}
        finally:
            failures = []
            for object_type, record_id in reversed(created):
                try:
                    await context.fetch(f"{OBJECTS_API_URL}/{object_type}/{record_id}", method="DELETE")
                except HTTPError as error:
                    failures.append(f"{object_type}/{record_id}: HTTP {error.status}")
            assert not failures, f"Clean up disposable association fixtures: {failures}"


class TestGapFollowups:
    async def test_searches_conversations_with_cursor_contract(self, live_context):
        result = await hubspot.execute_action("search_conversations", {"limit": 2}, live_context)
        assert result.type == ResultType.ACTION, result.result
        data = result.result.data
        assert isinstance(data["results"], list)
        assert len(data["results"]) <= 2
        assert data["has_more"] == (data["after"] is not None)
        if data["has_more"]:
            next_result = await hubspot.execute_action(
                "search_conversations", {"limit": 2, "after": data["after"]}, live_context
            )
            assert next_result.type == ResultType.ACTION, next_result.result
            assert not {row["id"] for row in data["results"]} & {
                row["id"] for row in next_result.result.data["results"]
            }

    async def test_reads_custom_object_with_granted_scope(self, live_context):
        object_type = os.environ.get("HUBSPOT_TEST_CUSTOM_OBJECT_TYPE", "")
        if not object_type:
            pytest.skip("HUBSPOT_TEST_CUSTOM_OBJECT_TYPE not set")
        schemas = await hubspot.execute_action("get_object_schemas", {}, live_context)
        assert schemas.type == ResultType.ACTION, schemas.result
        assert any(row["objectTypeId"] == object_type for row in schemas.result.data["schemas"])
        properties = await hubspot.execute_action("get_object_properties", {"object_type": object_type}, live_context)
        assert properties.type == ResultType.ACTION, properties.result
        result = await hubspot.execute_action(
            "search_crm_objects", {"object_type": object_type, "limit": 1}, live_context
        )
        assert result.type == ResultType.ACTION, result.result
        records = result.result.data["results"]
        if records:
            read = await hubspot.execute_action(
                "get_crm_objects", {"object_type": object_type, "ids": [records[0]["id"]]}, live_context
            )
            assert read.type == ResultType.ACTION, read.result
            assert read.result.data["results"][0]["id"] == records[0]["id"]

    @pytest.mark.destructive
    async def test_creates_and_updates_test_ticket(self, live_context):
        stage = os.environ.get("HUBSPOT_TEST_TICKET_STAGE_ID", "")
        pipeline = os.environ.get("HUBSPOT_TEST_TICKET_PIPELINE_ID", "")
        if not stage or not pipeline:
            pytest.skip("Set HUBSPOT_TEST_TICKET_STAGE_ID and HUBSPOT_TEST_TICKET_PIPELINE_ID on a test portal")
        created = await hubspot.execute_action(
            "create_ticket",
            {
                "subject": "Autohive integration test",
                "hs_pipeline_stage": stage,
                "hs_pipeline": pipeline,
            },
            live_context,
        )
        assert created.type == ResultType.ACTION, created.result
        ticket_id = created.result.data["ticket"]["id"]
        try:
            updated = await hubspot.execute_action(
                "update_ticket",
                {"ticket_id": ticket_id, "properties": {"content": "Autohive test update"}},
                live_context,
            )
            assert updated.type == ResultType.ACTION, updated.result
            assert updated.result.data["ticket"]["properties"]["content"] == "Autohive test update"
        finally:
            await live_context.fetch(f"https://api.hubapi.com/crm/objects/2026-09/tickets/{ticket_id}", method="DELETE")


@pytest.mark.destructive
class TestTaskWorkflow:
    async def test_creates_reads_updates_and_deletes_task(self, live_context):
        task_id = None
        try:
            created = await hubspot.execute_action(
                "create_task",
                {"hs_timestamp": str(int(time.time() * 1000)), "hs_task_subject": "Autohive disposable E2E task"},
                live_context,
            )
            assert created.type == ResultType.ACTION, created.result
            task_id = created.result.data["task"]["id"]
            updated = await hubspot.execute_action(
                "update_task", {"hs_object_id": task_id, "hs_task_body": "Updated by E2E test"}, live_context
            )
            assert updated.type == ResultType.ACTION, updated.result
            read = await hubspot.execute_action("get_task", {"hs_object_id": task_id}, live_context)
            assert read.type == ResultType.ACTION, read.result
            assert read.result.data["task"]["properties"]["hs_task_body"] == "Updated by E2E test"
        finally:
            if task_id:
                deleted = await hubspot.execute_action("delete_task", {"hs_object_id": task_id}, live_context)
                assert deleted.type == ResultType.ACTION, deleted.result
                assert deleted.result.data["success"] is True


@pytest.mark.parametrize("object_type", ["products", "line_items", "quotes"])
async def test_reads_known_catalog_fixture(live_context, object_type):
    record_id = os.environ.get(f"HUBSPOT_TEST_{object_type.upper()}_ID", "")
    if not record_id:
        pytest.skip(f"HUBSPOT_TEST_{object_type.upper()}_ID not set")
    result = await hubspot.execute_action(
        "get_crm_objects", {"object_type": object_type, "ids": [record_id]}, live_context
    )
    assert result.type == ResultType.ACTION, result.result
    assert result.result.data["results"][0]["id"] == record_id


@pytest.mark.destructive
async def test_create_call_activity(live_context):
    result = await hubspot.execute_action("create_call", {"title": "Autohive integration test call"}, live_context)
    assert result.type == ResultType.ACTION, result.result
    call_id = result.result.data["call"]["id"]
    try:
        assert result.result.data["call"]["properties"]["hs_call_title"] == "Autohive integration test call"
    finally:
        await live_context.fetch(f"https://api.hubapi.com/crm/v3/objects/calls/{call_id}", method="DELETE")


@pytest.mark.destructive
async def test_update_meeting_activity(live_context):
    url = "https://api.hubapi.com/crm/v3/objects/meetings"
    created = await live_context.fetch(
        url,
        method="POST",
        json={
            "properties": {"hs_timestamp": datetime.now(timezone.utc).isoformat(), "hs_meeting_title": "Autohive test"}
        },
    )
    meeting_id = created.data["id"]
    try:
        result = await hubspot.execute_action(
            "update_meeting", {"meeting_id": meeting_id, "title": "Autohive test updated"}, live_context
        )
        assert result.type == ResultType.ACTION, result.result
        assert result.result.data["meeting"]["properties"]["hs_meeting_title"] == "Autohive test updated"
    finally:
        await live_context.fetch(f"{url}/{meeting_id}", method="DELETE")


@pytest.mark.skipif(
    os.environ.get("HUBSPOT_RUN_LEAD_TESTS") != "1",
    reason="Set HUBSPOT_RUN_LEAD_TESTS=1 only for a dedicated Lead-enabled test account",
)
class TestLeadCleanup:
    @pytest.mark.destructive
    @pytest.mark.parametrize("association_label", [None, "Primary"])
    async def test_removes_selected_company_label_and_preserves_other_associations(
        self, sdk_live_context, association_label
    ):
        context = sdk_live_context
        sandbox_details_response = await context.fetch("https://api.hubapi.com/account-info/v3/details")
        assert sandbox_details_response.data["accountType"] == "DEVELOPER_TEST", "Use a developer test account"
        created = []
        try:
            for object_type, properties in [
                ("contacts", {"firstname": "Autohive", "lastname": "Lead association regression"}),
                ("companies", {"name": "Autohive disposable lead association company"}),
            ]:
                response = await context.fetch(
                    f"{OBJECTS_API_URL}/{object_type}", method="POST", json={"properties": properties}
                )
                created.append((object_type, response.data["id"]))
            contact_id, company_id = created[0][1], created[1][1]
            lead = await hubspot.execute_action(
                "create_lead", {"name": "Autohive association regression", "contact_id": contact_id}, context
            )
            assert lead.type == ResultType.ACTION, lead.result
            lead_id = lead.result.data["lead"]["id"]
            created.append(("leads", lead_id))
            linked = await hubspot.execute_action(
                "create_association",
                {
                    "from_object_type": "leads",
                    "from_object_id": lead_id,
                    "to_object_type": "companies",
                    "to_object_id": company_id,
                    **({"label": association_label} if association_label else {}),
                },
                context,
            )
            assert linked.type == ResultType.ACTION, linked.result
            company_links_before_response = await context.fetch(
                f"{OBJECTS_API_URL}/leads/{lead_id}/associations/companies"
            )
            before = next(
                link
                for link in company_links_before_response.data["results"]
                if str(link["toObjectId"]) == str(company_id)
            )
            before_types = {item["typeId"] for item in before["associationTypes"]}
            labels = await hubspot.execute_action(
                "get_association_labels", {"from_object_type": "leads", "to_object_type": "companies"}, context
            )
            assert labels.type == ResultType.ACTION, labels.result
            selected = next(label for label in labels.result.data["labels"] if label["label"] == association_label)
            assert selected["typeId"] in before_types
            removed = await hubspot.execute_action(
                "remove_lead_association",
                {
                    "lead_id": lead_id,
                    "to_object_type": "companies",
                    "to_object_id": company_id,
                    "association_type_id": selected["typeId"],
                },
                context,
            )
            assert removed.type == ResultType.ACTION, removed.result
            assert removed.result.data["removed"] is True
            company_links = await context.fetch(f"{OBJECTS_API_URL}/leads/{lead_id}/associations/companies")
            if association_label:
                remaining = next(
                    link for link in company_links.data["results"] if str(link["toObjectId"]) == str(company_id)
                )
                assert {item["typeId"] for item in remaining["associationTypes"]} == before_types - {selected["typeId"]}
                assert any(item["label"] is None for item in remaining["associationTypes"])
            else:
                assert str(company_id) not in {str(link["toObjectId"]) for link in company_links.data["results"]}
            contact_links = await context.fetch(f"{OBJECTS_API_URL}/leads/{lead_id}/associations/contacts")
            assert str(contact_id) in {str(link["toObjectId"]) for link in contact_links.data["results"]}
            lead_response = await context.fetch(f"{OBJECTS_API_URL}/leads/{lead_id}")
            assert lead_response.data["archived"] is False
        finally:
            failures = []
            for object_type, record_id in reversed(created):
                try:
                    await context.fetch(f"{OBJECTS_API_URL}/{object_type}/{record_id}", method="DELETE")
                except HTTPError as error:
                    failures.append(f"{object_type}/{record_id}: HTTP {error.status}")
            assert not failures, f"Clean up disposable sandbox records: {failures}"

    async def test_reads_leads(self, live_context):
        result = await hubspot.execute_action("list_leads", {"limit": 1}, live_context)
        assert result.type == ResultType.ACTION, result.result
        assert isinstance(result.result.data["leads"], list)

    @pytest.mark.destructive
    @pytest.mark.parametrize("delete_action", ["delete_lead", "batch_delete_leads"])
    async def test_creates_reads_updates_and_deletes_test_leads(self, live_context, delete_action):
        base_url = "https://api.hubapi.com/crm/objects/2026-09"
        contact = await live_context.fetch(
            f"{base_url}/contacts",
            method="POST",
            json={"properties": {"firstname": "Autohive", "lastname": "Lead cleanup test"}},
        )
        contact_id = contact.data["id"]
        lead_ids = []
        try:
            for index in range(2 if delete_action == "batch_delete_leads" else 1):
                created = await hubspot.execute_action(
                    "create_lead",
                    {"name": f"Autohive cleanup test {index}", "contact_id": contact_id},
                    live_context,
                )
                assert created.type == ResultType.ACTION, created.result
                lead_id = created.result.data["lead"]["id"]
                lead_ids.append(lead_id)
                updated = await hubspot.execute_action(
                    "update_lead",
                    {"lead_id": lead_id, "properties": {"hs_lead_name": f"Autohive cleanup updated {index}"}},
                    live_context,
                )
                assert updated.type == ResultType.ACTION, updated.result
                read = await hubspot.execute_action(
                    "get_lead", {"lead_id": lead_id, "properties": ["hs_lead_name"]}, live_context
                )
                assert read.type == ResultType.ACTION, read.result
                assert read.result.data["lead"]["properties"]["hs_lead_name"] == f"Autohive cleanup updated {index}"
            inputs = {"lead_ids": lead_ids} if delete_action == "batch_delete_leads" else {"lead_id": lead_ids[0]}
            deleted = await hubspot.execute_action(delete_action, inputs, live_context)
            assert deleted.type == ResultType.ACTION, deleted.result
            assert deleted.result.data["archived"] is True
            for lead_id in lead_ids:
                read = await hubspot.execute_action("get_lead", {"lead_id": lead_id, "archived": True}, live_context)
                assert read.type == ResultType.ACTION, read.result
                assert read.result.data["lead"]["archived"] is True
        finally:
            try:
                for lead_id in lead_ids:
                    await live_context.fetch(f"{base_url}/leads/{lead_id}", method="DELETE")
            finally:
                await live_context.fetch(f"{base_url}/contacts/{contact_id}", method="DELETE")


class TestFundraisingCustomObjectReads:
    """Run against an explicitly selected test object; never infer a customer object."""

    async def test_custom_object_metadata(self, sdk_live_context):
        object_type = os.environ.get("HUBSPOT_TEST_CUSTOM_OBJECT_TYPE", "")
        if not object_type:
            pytest.skip("HUBSPOT_TEST_CUSTOM_OBJECT_TYPE not set")
        result = await hubspot.execute_action(
            "get_object_properties", {"object_type": object_type, "include_details": True}, sdk_live_context
        )
        assert result.type == ResultType.ACTION
        properties = result.result.data["properties"]
        assert properties, "The test object must have properties"
        response = await sdk_live_context.fetch(f"{PROPERTIES_API_URL}/{object_type}")
        raw = {prop["name"]: prop for prop in response.data["results"]}
        for prop in properties:
            for key in ("modificationMetadata", "calculated", "hasUniqueValue"):
                if key in raw[prop["name"]]:
                    assert prop[key] == raw[prop["name"]][key]

    async def test_custom_object_search(self, sdk_live_context):
        object_type = os.environ.get("HUBSPOT_TEST_CUSTOM_OBJECT_TYPE", "")
        if not object_type:
            pytest.skip("HUBSPOT_TEST_CUSTOM_OBJECT_TYPE not set")
        result = await hubspot.execute_action(
            "search_crm_objects", {"object_type": object_type, "limit": 1}, sdk_live_context
        )
        assert result.type == ResultType.ACTION
        assert len(result.result.data["results"]) <= 1


@pytest.fixture
def sdk_live_context(live_context):
    """Retain the fundraising fixture name while sharing the real SDK safety guard."""
    return live_context


@pytest_asyncio.fixture
async def fundraising_sandbox(sdk_live_context, env_credentials):
    """Use only explicitly configured sandbox properties and unique keys owned by this test."""
    raw = env_credentials("HUBSPOT_TEST_FUNDRAISING_FIXTURE")
    if not raw:
        pytest.skip("HUBSPOT_TEST_FUNDRAISING_FIXTURE not set; see README sandbox setup")
    config = json.loads(raw)
    assert config["object_type"].startswith("2-") and config["object_type"][2:].isdigit()
    names = [config[key] for key in ("id_property", "text_property", "checkbox_property")]
    assert len(set(names)) == 3, "Use three different sandbox properties"
    response = await sdk_live_context.fetch(f"{PROPERTIES_API_URL}/{config['object_type']}")
    definitions = {prop["name"]: prop for prop in response.data["results"]}
    for name in names:
        assert name in definitions and not (definitions[name].get("modificationMetadata") or {}).get("readOnlyValue")
    assert definitions[config["id_property"]].get("hasUniqueValue") is True
    assert definitions[config["text_property"]]["type"] == "string"
    checkbox = definitions[config["checkbox_property"]]
    assert checkbox["fieldType"] == "checkbox"
    values = config["checkbox_values"]
    assert len(values) == 2 and len(set(values)) == 2 and all(values)
    assert set(values) <= {option["value"] for option in checkbox["options"]}
    assert not set(config.get("required_properties", {})) & set(names)
    assert all(isinstance(value, str) for value in config.get("required_properties", {}).values())
    keys = []
    try:
        yield config, keys
    finally:
        # Look up our UUID keys even after an uncertain create, not only confirmed IDs.
        failures = []
        for key in keys:
            try:
                response = await sdk_live_context.fetch(
                    f"{OBJECTS_API_URL}/{config['object_type']}/{quote(key, safe='')}",
                    params={"idProperty": config["id_property"]},
                )
                await sdk_live_context.fetch(
                    f"{OBJECTS_API_URL}/{config['object_type']}/{response.data['id']}",
                    method="DELETE",
                    retry_count=sdk_live_context.config["max_retries"],
                )
            except HTTPError as error:
                if error.status != 404:
                    failures.append(f"{key}: HTTP {error.status}")
            except (aiohttp.ClientError, OSError, asyncio.TimeoutError) as error:
                failures.append(f"{key}: {type(error).__name__}")
        assert not failures, f"Clean up sandbox keys manually: {failures}"


@pytest.mark.destructive
class TestFundraisingSandboxWrites:
    """Disposable custom-object lifecycle tests; never use a production token."""

    async def test_create_and_update_preserve_append_replace_and_clear(self, sdk_live_context, fundraising_sandbox):
        config, keys = fundraising_sandbox
        key = f"autohive-test-{uuid4().hex}"
        keys.append(key)
        first, second = config["checkbox_values"]
        text = config["text_property"]
        checkbox = config["checkbox_property"]
        properties = {
            **config.get("required_properties", {}),
            config["id_property"]: key,
            text: "preserve this value",
            checkbox: [first],
        }
        created = await hubspot.execute_action(
            "create_crm_object", {"object_type": config["object_type"], "properties": properties}, sdk_live_context
        )
        assert created.type == ResultType.ACTION, "Sandbox create failed"
        record_id = created.result.data["record"]["id"]
        url = f"{OBJECTS_API_URL}/{config['object_type']}/{record_id}"
        response = await sdk_live_context.fetch(url, params={"properties": ",".join(properties)})
        assert response.data["properties"][config["id_property"]] == key
        assert response.data["properties"][text] == "preserve this value"
        assert response.data["properties"][checkbox] == first
        for changes, expected, expected_text in [
            ({checkbox: f";{second}"}, {first, second}, "preserve this value"),
            ({checkbox: [second]}, {second}, "preserve this value"),
            ({checkbox: [], text: None}, set(), ""),
        ]:
            updated = await hubspot.execute_action(
                "update_crm_object",
                {"object_type": config["object_type"], "record_id": record_id, "properties": changes},
                sdk_live_context,
            )
            assert updated.type == ResultType.ACTION, "Sandbox update failed"
            response = await sdk_live_context.fetch(url, params={"properties": ",".join(properties)})
            actual = response.data["properties"]
            assert set(filter(None, (actual.get(checkbox) or "").split(";"))) == expected
            assert (actual.get(text) or "") == expected_text
            assert actual[config["id_property"]] == key
            for name, value in config.get("required_properties", {}).items():
                assert actual[name] == str(value)

    async def test_upsert_reuses_one_key_and_keeps_different_keys_separate(self, sdk_live_context, fundraising_sandbox):
        config, keys = fundraising_sandbox
        keys.extend(f"autohive-test-{uuid4().hex}" for _ in range(2))
        ids = []
        for key, value in [(keys[0], "first"), (keys[0], "updated"), (keys[1], "different")]:
            result = await hubspot.execute_action(
                "upsert_crm_object",
                {
                    "object_type": config["object_type"],
                    "id_property": config["id_property"],
                    "id_value": key,
                    "properties": {**config.get("required_properties", {}), config["text_property"]: value},
                },
                sdk_live_context,
            )
            assert result.type == ResultType.ACTION, "Sandbox upsert failed"
            record_id = result.result.data["record"]["id"]
            ids.append(record_id)
            response = await sdk_live_context.fetch(
                f"{OBJECTS_API_URL}/{config['object_type']}/{record_id}",
                params={"properties": f"{config['id_property']},{config['text_property']}"},
            )
            assert response.data["properties"][config["id_property"]] == key
            assert response.data["properties"][config["text_property"]] == value
        assert ids[0] == ids[1]
        assert ids[2] != ids[0]


class TestRemainingActionCoverage:
    """Permanent read regressions for actions previously covered only by manual probes."""

    async def test_current_user_resolves_real_owner_with_connection_metadata(self, live_context, env_credentials):
        owner_id = env_credentials("HUBSPOT_TEST_OWNER_ID")
        if not owner_id:
            pytest.skip("HUBSPOT_TEST_OWNER_ID not set")
        owner = await hubspot.execute_action("get_owner", {"owner_id": owner_id}, live_context)
        assert owner.type == ResultType.ACTION, owner.result
        email = owner.result.data["owner"]["email"]
        # Supply the metadata contract directly; this test deliberately does not install an OAuth app.
        live_context.metadata.update({"connected_user": email})
        result = await hubspot.execute_action("get_current_user", {}, live_context)
        assert result.type == ResultType.ACTION, result.result
        assert result.result.data["owner"]["id"] == owner_id
        assert result.result.data["email"] == email

    async def test_recent_deals_returns_seeded_records(self, live_context):
        require_deal_id()
        result = await hubspot.execute_action("get_recent_deals", {"limit": 5}, live_context)
        assert result.type == ResultType.ACTION, result.result
        assert isinstance(result.result.data["deals"], list)
        assert result.result.data["deals"], "Seed donation deals before running the complete suite"

    @pytest.mark.parametrize("action", ["get_campaigns", "get_campaign", "get_campaign_performance"])
    async def test_campaign_reads(self, live_context, env_credentials, action):
        campaign_id = env_credentials("HUBSPOT_TEST_CAMPAIGN_ID")
        if not campaign_id:
            pytest.skip("HUBSPOT_TEST_CAMPAIGN_ID not set")
        inputs = {"limit": 100} if action == "get_campaigns" else {"campaign_id": campaign_id}
        if action == "get_campaign_performance" and not env_credentials("HUBSPOT_TEST_CAMPAIGN_ASSETS"):
            pytest.skip("HUBSPOT_TEST_CAMPAIGN_ASSETS not set; attach populated campaign assets")
        result = await hubspot.execute_action(action, inputs, live_context)
        assert result.type == ResultType.ACTION, result.result
        data = result.result.data
        if action == "get_campaigns":
            assert any(row["id"] == campaign_id for row in data["campaigns"])
        elif action == "get_campaign":
            assert data["campaign"]["id"] == campaign_id and data["campaign"]["name"]
        else:
            assert data["campaign_id"] == campaign_id
            assert any(group["assets"] for group in data["assets"].values()), "Attach campaign assets to the fixture"
            assert all("totals" in group for group in data["assets"].values())

    @pytest.mark.parametrize("asset_type", ["LANDING_PAGE", "MARKETING_EMAIL", "FORM", "BLOG_POST"])
    async def test_each_campaign_asset_type(self, live_context, env_credentials, asset_type):
        campaign_id = env_credentials("HUBSPOT_TEST_CAMPAIGN_ID")
        if not campaign_id:
            pytest.skip("HUBSPOT_TEST_CAMPAIGN_ID not set")
        expected_assets = json.loads(env_credentials("HUBSPOT_TEST_CAMPAIGN_ASSETS") or "{}")
        if asset_type not in expected_assets:
            pytest.skip(f"No {asset_type} fixture in HUBSPOT_TEST_CAMPAIGN_ASSETS")
        result = await hubspot.execute_action(
            "get_campaign_assets", {"campaign_id": campaign_id, "asset_type": asset_type}, live_context
        )
        assert result.type == ResultType.ACTION, result.result
        assets = result.result.data["assets"]
        if asset_type == "MARKETING_EMAIL":
            # Draft visibility differs between apps; preserve the actual provider response.
            provider_assets = live_context.api_responses[-1]["results"]
            assert [str(asset["id"]) for asset in assets] == [str(asset["id"]) for asset in provider_assets]
            emails = await hubspot.execute_action("get_marketing_emails", {"limit": 100}, live_context)
            assert emails.type == ResultType.ACTION, emails.result
            email = next(
                row for row in emails.result.data["emails"] if str(row["id"]) == str(expected_assets[asset_type])
            )
            assert email["state"] == "DRAFT", "Use an unsent sandbox email fixture"
            stored_email = await live_context.fetch(f"https://api.hubapi.com/marketing/v3/emails/{email['id']}")
            assert stored_email.data["campaign"] == campaign_id
            return
        assert assets, f"Attach a {asset_type} asset to the campaign fixture"
        assert any(str(asset["id"]) == str(expected_assets[asset_type]) for asset in assets)

    async def test_marketing_emails_include_fixture(self, live_context, env_credentials):
        email_id = env_credentials("HUBSPOT_TEST_MARKETING_EMAIL_ID")
        if not email_id:
            pytest.skip("HUBSPOT_TEST_MARKETING_EMAIL_ID not set")
        result = await hubspot.execute_action("get_marketing_emails", {"limit": 100}, live_context)
        assert result.type == ResultType.ACTION, result.result
        assert any(str(email["id"]) == email_id for email in result.result.data["emails"])

    async def test_call_transcript_contains_utterances(self, live_context, env_credentials):
        transcript_id = env_credentials("HUBSPOT_TEST_TRANSCRIPT_ID")
        if not transcript_id:
            pytest.skip("HUBSPOT_TEST_TRANSCRIPT_ID not set")
        result = await hubspot.execute_action("get_call_transcript", {"transcript_id": transcript_id}, live_context)
        assert result.type == ResultType.ACTION, result.result
        data = result.result.data
        assert data["transcript_id"] == transcript_id
        assert data["utterances"] and data["total_utterances"] == len(data["utterances"])
        assert all(utterance["text"] and utterance["speaker"] for utterance in data["utterances"])

    async def test_merge_is_explicitly_unsupported_without_provider_write(self, live_context):
        result = await hubspot.execute_action(
            "merge_leads", {"primary_lead_id": "1", "lead_id_to_merge": "2"}, live_context
        )
        assert result.type == ResultType.ACTION_ERROR
        assert "does not support merging Lead records" in result.result.message
        live_context.fetch.assert_not_awaited()


@pytest.mark.skipif(os.environ.get("HUBSPOT_RUN_LEAD_TESTS") != "1", reason="Requires a Lead-enabled test account")
@pytest.mark.destructive
class TestBatchLeadLifecycle:
    @pytest.mark.parametrize("archive_action", ["batch_archive_leads", "batch_delete_leads"])
    async def test_batch_create_update_read_and_archive(self, live_context, archive_action):
        context = live_context
        created_contacts, created_leads = [], []
        try:
            for index in range(2):
                contact_response = await context.fetch(
                    f"{OBJECTS_API_URL}/contacts",
                    method="POST",
                    json={"properties": {"firstname": "Autohive", "lastname": f"Batch Lead regression {index}"}},
                )
                created_contacts.append(contact_response.data["id"])
            result = await hubspot.execute_action(
                "batch_create_leads",
                {
                    "leads": [
                        {"name": f"Autohive batch test {index}", "contact_id": contact_id}
                        for index, contact_id in enumerate(created_contacts)
                    ]
                },
                context,
            )
            assert result.type == ResultType.ACTION, result.result
            payload = result.result.data
            created_leads.extend(row["id"] for row in payload.get("results", []))
            assert not payload.get("errors") and len(created_leads) == 2
            updated = await hubspot.execute_action(
                "batch_update_leads",
                {
                    "leads": [
                        {"lead_id": lead_id, "properties": {"hs_lead_name": "Autohive batch test updated"}}
                        for lead_id in created_leads
                    ]
                },
                context,
            )
            assert updated.type == ResultType.ACTION, updated.result
            assert not updated.result.data.get("errors")
            for lead_id in created_leads:
                read = await hubspot.execute_action(
                    "get_lead", {"lead_id": lead_id, "properties": ["hs_lead_name"]}, context
                )
                assert read.type == ResultType.ACTION, read.result
                assert read.result.data["lead"]["properties"]["hs_lead_name"] == "Autohive batch test updated"
            archived = await hubspot.execute_action(archive_action, {"lead_ids": created_leads}, context)
            assert archived.type == ResultType.ACTION and archived.result.data["archived"] is True
            for lead_id in created_leads:
                read = await hubspot.execute_action("get_lead", {"lead_id": lead_id, "archived": True}, context)
                assert read.type == ResultType.ACTION and read.result.data["lead"]["archived"] is True
        finally:
            failures = []
            for object_type, ids in [("leads", created_leads), ("contacts", created_contacts)]:
                for record_id in ids:
                    try:
                        await context.fetch(f"{OBJECTS_API_URL}/{object_type}/{record_id}", method="DELETE")
                    except HTTPError as error:
                        failures.append(f"{object_type}/{record_id}: HTTP {error.status}")
            assert not failures, f"Clean up disposable batch fixtures: {failures}"

    async def test_archive_single_lead(self, live_context):
        context = live_context
        contact_response = await context.fetch(
            f"{OBJECTS_API_URL}/contacts",
            method="POST",
            json={"properties": {"firstname": "Autohive", "lastname": "Archive Lead regression"}},
        )
        contact_id, lead_id = contact_response.data["id"], None
        try:
            created = await hubspot.execute_action(
                "create_lead", {"name": "Autohive archive test", "contact_id": contact_id}, context
            )
            assert created.type == ResultType.ACTION, created.result
            lead_id = created.result.data["lead"]["id"]
            archived = await hubspot.execute_action("archive_lead", {"lead_id": lead_id}, context)
            assert archived.type == ResultType.ACTION and archived.result.data["archived"] is True
            read = await hubspot.execute_action("get_lead", {"lead_id": lead_id, "archived": True}, context)
            assert read.type == ResultType.ACTION and read.result.data["lead"]["archived"] is True
        finally:
            if lead_id:
                await context.fetch(f"{OBJECTS_API_URL}/leads/{lead_id}", method="DELETE")
            await context.fetch(f"{OBJECTS_API_URL}/contacts/{contact_id}", method="DELETE")


@pytest.mark.destructive
async def test_call_fields_create_update_round_trip(live_context, env_credentials):
    """Verify persisted call fields on a disposable record, including PATCH omission semantics."""
    call_type = env_credentials("HUBSPOT_TEST_CALL_TYPE")
    updated_type = env_credentials("HUBSPOT_TEST_UPDATED_CALL_TYPE")
    if not call_type or not updated_type:
        pytest.skip("Configure HUBSPOT_TEST_CALL_TYPE and HUBSPOT_TEST_UPDATED_CALL_TYPE in the sandbox")
    call_id = None
    url = f"{OBJECTS_API_URL}/calls"
    fields = (
        "hs_call_title,hs_timestamp,hs_call_body,hs_call_duration,"
        "hs_call_direction,hs_call_disposition,hs_activity_type"
    )
    try:
        created = await hubspot.execute_action(
            "create_call",
            {
                "title": "Autohive disposable call fields regression",
                "body": "Initial notes",
                "duration_ms": 12000,
                "direction": "OUTBOUND",
                "outcome": "f240bbac-87c9-4f6e-bf70-924b57d47db7",
                "call_type": call_type,
            },
            live_context,
        )
        assert created.type == ResultType.ACTION, created.result
        call_id = created.result.data["call"]["id"]
        before = (await live_context.fetch(f"{url}/{call_id}", params={"properties": fields})).data["properties"]
        assert before["hs_call_direction"] == "OUTBOUND"
        assert before["hs_call_disposition"] == "f240bbac-87c9-4f6e-bf70-924b57d47db7"
        assert before["hs_activity_type"] == call_type
        updated = await hubspot.execute_action(
            "update_call",
            {
                "call_id": call_id,
                "body": "",
                "duration_ms": 0,
                "direction": "INBOUND",
                "outcome": "73a0d17f-1163-4015-bdd5-ec830791da20",
                "call_type": updated_type,
            },
            live_context,
        )
        assert updated.type == ResultType.ACTION, updated.result
        after = (await live_context.fetch(f"{url}/{call_id}", params={"properties": fields})).data["properties"]
        assert after["hs_call_direction"] == "INBOUND"
        assert after["hs_call_disposition"] == "73a0d17f-1163-4015-bdd5-ec830791da20"
        assert after["hs_activity_type"] == updated_type
        assert after["hs_call_body"] in ("", None)
        assert after["hs_call_duration"] == "0"
        assert after["hs_call_title"] == before["hs_call_title"]
        assert after["hs_timestamp"] == before["hs_timestamp"]
    finally:
        if call_id:
            await live_context.fetch(f"{url}/{call_id}", method="DELETE")
            archived = await live_context.fetch(f"{url}/{call_id}", params={"archived": "true"})
            assert archived.data["archived"] is True
