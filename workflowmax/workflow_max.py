"""WorkflowMAX API v2 actions for client, job and time tracking workflows."""

import base64
import binascii
import json
from pathlib import Path
from datetime import date, time
from typing import Any
from urllib.parse import quote
from uuid import UUID

import aiohttp
from autohive_integrations_sdk import (
    ActionError,
    ActionHandler,
    ActionResult,
    ExecutionContext,
    HTTPError,
    Integration,
    RateLimitError,
)

workflow_max = Integration.load(Path(__file__).with_name("config.json"))
BASE_URL = "https://api.workflowmax.com/v2"


def resolve_account_id(context: ExecutionContext, account_id: str | None) -> str:
    """Choose request context only; decoding a stored OAuth token is not authentication."""
    if account_id is not None:
        return str(UUID(account_id))
    token = context.auth.get("credentials", {}).get("access_token")
    guidance = "Reconnect WorkflowMAX or supply account_id explicitly."
    if not isinstance(token, str) or len(token.split(".")) != 3:
        raise ValueError(f"Cannot determine the WorkflowMAX organisation from OAuth. {guidance}")
    try:
        encoded = token.split(".")[1]
        payload = json.loads(base64.b64decode(encoded + "=" * (-len(encoded) % 4), altchars=b"-_", validate=True))
        organizations = payload.get("org_ids") if isinstance(payload, dict) else None
        if not isinstance(organizations, list) or not organizations:
            raise ValueError
        # Validate every entry before considering the token unambiguous.
        ids = {str(UUID(value)) for value in organizations if isinstance(value, str)}
        if len(ids) == 0 or any(not isinstance(value, str) for value in organizations):
            raise ValueError
    except (ValueError, TypeError, binascii.Error):
        raise ValueError(f"Cannot determine the WorkflowMAX organisation from OAuth. {guidance}") from None
    if len(ids) != 1:
        raise ValueError("This OAuth connection includes multiple organisations. Supply account_id to choose one.")
    return ids.pop()


async def request(
    context: ExecutionContext,
    account_id: str | None,
    path: str,
    method: str = "GET",
    params: dict[str, Any] | None = None,
    payload: dict[str, Any] | None = None,
) -> Any:
    """Use platform OAuth; never replay writes or expose provider error bodies."""
    # API v2 endpoint contracts specify account-id; the general help article uses account_id.
    account_id = resolve_account_id(context, account_id)
    kwargs: dict[str, Any] = {
        "method": method,
        "headers": {"account-id": account_id, "Accept": "application/json"},
    }
    if params:
        kwargs["params"] = params
    if payload is not None:
        kwargs["json"] = payload
    if method != "GET":
        # SDK 2.1 has no per-request retry toggle. Starting at its retry limit
        # prevents replaying a write after an ambiguous network failure.
        kwargs["retry_count"] = context.config.get("max_retries", 3)
    try:
        response = await context.fetch(f"{BASE_URL}/{path}", **kwargs)
    except RateLimitError as exc:
        raise ValueError(f"WorkflowMAX rate limit reached. Retry after {exc.retry_after} seconds.") from None
    except HTTPError as exc:
        guidance = {
            400: "Check the supplied fields against the WorkflowMAX API v2 documentation.",
            401: "Reconnect the WorkflowMAX account; its access token may have expired.",
            403: "Check the organisation ID, subscription and authorising user's permissions.",
            404: "The requested record was not found in this organisation.",
            409: "The change conflicts with an existing record. Review it before trying again.",
            422: "WorkflowMAX rejected the supplied fields. Check dates and related record IDs.",
        }
        raise ValueError(
            f"WorkflowMAX returned HTTP {exc.status}. "
            + guidance.get(exc.status, "The request failed. Check WorkflowMAX status before trying again.")
        ) from None
    except (aiohttp.ClientError, TimeoutError):
        message = "WorkflowMAX could not be reached."
        if method != "GET":
            message += " The change may have succeeded; check the record before trying again."
        raise ValueError(message) from None
    return response.data


def encode_identifier(value: str) -> str:
    identifier = str(value).strip()
    if not identifier or identifier in {".", ".."}:
        raise ValueError("A non-empty record identifier is required.")
    return quote(identifier, safe="")


def validate_payload(result_key: str, payload: dict[str, Any]) -> None:
    if not payload:
        raise ValueError("Supply at least one field to change.")
    for field in ("date", "startDate", "dueDate"):
        if field in payload:
            try:
                value = payload[field]
                if len(value) != 10:
                    raise ValueError
                date.fromisoformat(value)
            except (ValueError, TypeError):
                raise ValueError(f"{field} must be a valid date in YYYY-MM-DD format.") from None
    if result_key == "timesheet":
        has_minutes = "minutes" in payload
        has_times = "startTime" in payload and "endTime" in payload
        partial_times = ("startTime" in payload) != ("endTime" in payload)
        if partial_times or has_minutes == has_times:
            raise ValueError("Supply either minutes or both start_time and end_time.")
        if has_minutes and payload["minutes"] <= 0:
            raise ValueError("Minutes must be greater than zero.")
        for field in ("startTime", "endTime"):
            if field in payload:
                try:
                    value = payload[field]
                    if len(value) != 5:
                        raise ValueError
                    time.fromisoformat(value)
                except (ValueError, TypeError):
                    raise ValueError(f"{field} must be a valid time in HH:MM format.") from None
    if result_key == "job":
        start = payload.get("startDate")
        due = payload.get("dueDate")
        if start and due and due < start:
            raise ValueError("The due date must not precede the start date.")


async def execute_request(
    context: ExecutionContext,
    account_id: str | None,
    path: str,
    result_key: str,
    method: str = "GET",
    params: dict[str, Any] | None = None,
    payload: dict[str, Any] | None = None,
    page: int | None = None,
    page_size: int = 100,
) -> ActionResult | ActionError:
    """Normalize documented response forms and retain explicit caller pagination."""
    try:
        params = {key: value for key, value in (params or {}).items() if value is not None}
        if payload is not None:
            payload = {key: value for key, value in payload.items() if value is not None}
            validate_payload(result_key, payload)
        raw = await request(context, account_id, path, method, params, payload)
        if not isinstance(raw, dict):
            raise ValueError("WorkflowMAX returned an unexpected response; expected a JSON object.")
        if page is not None:
            records = raw.get("data")
            if not isinstance(records, list) or any(not isinstance(item, dict) for item in records):
                raise ValueError("WorkflowMAX returned an unexpected list response.")
            meta = raw.get("meta") or {}
            if not isinstance(meta, dict):
                raise ValueError("WorkflowMAX returned invalid response metadata.")
            pagination = meta.get("pagination") or {}
            if not isinstance(pagination, dict):
                raise ValueError("WorkflowMAX returned invalid pagination metadata.")
            total = raw.get("total", pagination.get("total"))
            if total is not None and (not isinstance(total, (int, float)) or isinstance(total, bool) or total < 0):
                raise ValueError("WorkflowMAX returned an invalid total count.")
            total_pages = pagination.get("total_pages")
            next_page = None
            if total is not None:
                next_page = page + 1 if records and page * page_size < total else None
            elif isinstance(total_pages, int):
                next_page = page + 1 if records and page < total_pages else None
            elif len(records) == page_size:
                next_page = page + 1
            return ActionResult(
                data={
                    result_key: records,
                    "total": total,
                    "page": page,
                    "page_size": page_size,
                    "next_page": next_page,
                }
            )
        record = raw.get("data", raw)
        if not isinstance(record, dict):
            raise ValueError("WorkflowMAX returned an unexpected record response.")
        return ActionResult(data={result_key: record})
    except ValueError as exc:
        return ActionError(message=str(exc))


@workflow_max.action("get_me")
class GetMeAction(ActionHandler):
    """Get me."""

    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        path = "me"
        return await execute_request(
            context,
            inputs.get("account_id"),
            path,
            "profile",
            method="GET",
        )


@workflow_max.action("list_staff")
class ListStaffAction(ActionHandler):
    """List staff."""

    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        path = "staff"
        params = {
            "updatedSince": inputs.get("updated_since"),
            "status": inputs.get("status"),
            "includes": inputs.get("includes"),
            "page": inputs.get("page", 1),
            "pageSize": inputs.get("page_size", 100),
            "sort": inputs.get("sort"),
            "order": inputs.get("order"),
        }
        return await execute_request(
            context,
            inputs.get("account_id"),
            path,
            "staff",
            method="GET",
            params=params,
            page=inputs.get("page", 1),
            page_size=inputs.get("page_size", 100),
        )


@workflow_max.action("list_tasks")
class ListTasksAction(ActionHandler):
    """List tasks."""

    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        path = "tasks"
        params = {
            "name": inputs.get("name"),
            "updatedSince": inputs.get("updated_since"),
            "status": inputs.get("status"),
            "includes": inputs.get("includes"),
            "page": inputs.get("page", 1),
            "pageSize": inputs.get("page_size", 100),
            "sort": inputs.get("sort"),
            "order": inputs.get("order"),
        }
        return await execute_request(
            context,
            inputs.get("account_id"),
            path,
            "tasks",
            method="GET",
            params=params,
            page=inputs.get("page", 1),
            page_size=inputs.get("page_size", 100),
        )


@workflow_max.action("list_job_categories")
class ListJobCategoriesAction(ActionHandler):
    """List job categories."""

    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        path = "job-categories"
        params = {
            "status": inputs.get("status"),
            "updatedSince": inputs.get("updated_since"),
            "page": inputs.get("page", 1),
            "pageSize": inputs.get("page_size", 100),
            "order": inputs.get("order"),
            "sort": inputs.get("sort"),
        }
        return await execute_request(
            context,
            inputs.get("account_id"),
            path,
            "categories",
            method="GET",
            params=params,
            page=inputs.get("page", 1),
            page_size=inputs.get("page_size", 100),
        )


@workflow_max.action("list_clients")
class ListClientsAction(ActionHandler):
    """List clients."""

    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        path = "clients"
        params = {
            "name": inputs.get("name"),
            "page": inputs.get("page", 1),
            "pageSize": inputs.get("page_size", 100),
            "updatedSince": inputs.get("updated_since"),
            "status": inputs.get("status"),
            "includes": inputs.get("includes"),
            "sort": inputs.get("sort"),
            "order": inputs.get("order"),
        }
        return await execute_request(
            context,
            inputs.get("account_id"),
            path,
            "clients",
            method="GET",
            params=params,
            page=inputs.get("page", 1),
            page_size=inputs.get("page_size", 100),
        )


@workflow_max.action("get_client")
class GetClientAction(ActionHandler):
    """Get client."""

    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        try:
            path = "clients/" + encode_identifier(inputs["client_id"]) + ""
        except ValueError as exc:
            return ActionError(message=str(exc))
        params = {
            "includes": inputs.get("includes"),
        }
        return await execute_request(
            context,
            inputs.get("account_id"),
            path,
            "client",
            method="GET",
            params=params,
        )


@workflow_max.action("create_client")
class CreateClientAction(ActionHandler):
    """Create client."""

    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        path = "clients"
        payload = {
            "name": inputs["name"],
            "firstName": inputs.get("first_name"),
            "lastName": inputs.get("last_name"),
            "email": inputs.get("email"),
            "phone": inputs.get("phone"),
            "website": inputs.get("website"),
            "referralSource": inputs.get("referral_source"),
            "clientManagerUuid": inputs.get("client_manager_id"),
            "jobManagerUuid": inputs.get("job_manager_id"),
            "favorite": inputs.get("favorite"),
            "exportCode": inputs.get("export_code"),
            "customFields": inputs.get("custom_fields"),
        }
        return await execute_request(
            context,
            inputs.get("account_id"),
            path,
            "client",
            method="POST",
            payload=payload,
        )


@workflow_max.action("update_client")
class UpdateClientAction(ActionHandler):
    """Update client."""

    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        try:
            path = "clients/" + encode_identifier(inputs["client_id"]) + ""
        except ValueError as exc:
            return ActionError(message=str(exc))
        payload = {
            "name": inputs.get("name"),
            "firstName": inputs.get("first_name"),
            "lastName": inputs.get("last_name"),
            "email": inputs.get("email"),
            "phone": inputs.get("phone"),
            "website": inputs.get("website"),
            "referralSource": inputs.get("referral_source"),
            "clientManagerUUID": inputs.get("client_manager_id"),
            "jobManagerUUID": inputs.get("job_manager_id"),
            "favorite": inputs.get("favorite"),
            "exportCode": inputs.get("export_code"),
            "customFields": inputs.get("custom_fields"),
        }
        return await execute_request(
            context,
            inputs.get("account_id"),
            path,
            "client",
            method="PUT",
            payload=payload,
        )


@workflow_max.action("list_jobs")
class ListJobsAction(ActionHandler):
    """List jobs."""

    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        path = "jobs"
        params = {
            "client": inputs.get("client_id"),
            "staff": inputs.get("staff_id"),
            "updatedSince": inputs.get("updated_since"),
            "deletedSince": inputs.get("deleted_since"),
            "createdFrom": inputs.get("created_from"),
            "createdTo": inputs.get("created_to"),
            "status": inputs.get("status"),
            "includes": inputs.get("includes"),
            "page": inputs.get("page", 1),
            "pageSize": inputs.get("page_size", 100),
            "sort": inputs.get("sort"),
            "order": inputs.get("order"),
        }
        return await execute_request(
            context,
            inputs.get("account_id"),
            path,
            "jobs",
            method="GET",
            params=params,
            page=inputs.get("page", 1),
            page_size=inputs.get("page_size", 100),
        )


@workflow_max.action("get_job")
class GetJobAction(ActionHandler):
    """Get job."""

    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        try:
            path = "jobs/" + encode_identifier(inputs["job_id"]) + ""
        except ValueError as exc:
            return ActionError(message=str(exc))
        params = {
            "includes": inputs.get("includes"),
        }
        return await execute_request(
            context,
            inputs.get("account_id"),
            path,
            "job",
            method="GET",
            params=params,
        )


@workflow_max.action("create_job")
class CreateJobAction(ActionHandler):
    """Create job."""

    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        path = "jobs"
        payload = {
            "clientUUID": inputs["client_id"],
            "contactUUID": inputs.get("contact_id"),
            "jobNumber": inputs.get("job_number"),
            "jobName": inputs["job_name"],
            "clientOrderNumber": inputs.get("client_order_number"),
            "budget": inputs.get("budget"),
            "description": inputs.get("description"),
            "statusUUID": inputs["status_id"],
            "jobCategoryUUID": inputs.get("job_category_id"),
            "excludeFromEstimatedBillings": inputs.get("exclude_from_estimated_billings"),
            "startDate": inputs["start_date"],
            "dueDate": inputs["due_date"],
            "priority": inputs["priority"],
            "clientManagerUUID": inputs.get("client_manager_id"),
            "jobManagerUUID": inputs.get("job_manager_id"),
            "staffAssigned": inputs.get("staff_assigned"),
            "customFields": inputs.get("custom_fields"),
        }
        return await execute_request(
            context,
            inputs.get("account_id"),
            path,
            "job",
            method="POST",
            payload=payload,
        )


@workflow_max.action("update_job")
class UpdateJobAction(ActionHandler):
    """Update job."""

    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        try:
            path = "jobs/" + encode_identifier(inputs["job_id"]) + ""
        except ValueError as exc:
            return ActionError(message=str(exc))
        payload = {
            "clientUUID": inputs.get("client_id"),
            "contactUUID": inputs.get("contact_id"),
            "jobNumber": inputs.get("job_number"),
            "jobName": inputs.get("job_name"),
            "clientOrderNumber": inputs.get("client_order_number"),
            "budget": inputs.get("budget"),
            "description": inputs.get("description"),
            "statusUUID": inputs.get("status_id"),
            "jobCategoryUUID": inputs.get("job_category_id"),
            "excludeFromEstimatedBillings": inputs.get("exclude_from_estimated_billings"),
            "startDate": inputs.get("start_date"),
            "dueDate": inputs.get("due_date"),
            "priority": inputs.get("priority"),
            "clientManagerUUID": inputs.get("client_manager_id"),
            "jobManagerUUID": inputs.get("job_manager_id"),
            "customFields": inputs.get("custom_fields"),
        }
        return await execute_request(
            context,
            inputs.get("account_id"),
            path,
            "job",
            method="PUT",
            payload=payload,
        )


@workflow_max.action("list_job_notes")
class ListJobNotesAction(ActionHandler):
    """List job notes."""

    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        path = "jobs/notes"
        params = {
            "updatedSince": inputs.get("updated_since"),
            "client": inputs.get("client_id"),
            "job": inputs.get("job_id"),
            "jobTask": inputs.get("job_task"),
            "page": inputs.get("page", 1),
            "pageSize": inputs.get("page_size", 100),
            "order": inputs.get("order"),
            "sort": inputs.get("sort"),
        }
        return await execute_request(
            context,
            inputs.get("account_id"),
            path,
            "notes",
            method="GET",
            params=params,
            page=inputs.get("page", 1),
            page_size=inputs.get("page_size", 100),
        )


@workflow_max.action("add_job_note")
class AddJobNoteAction(ActionHandler):
    """Add job note."""

    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        try:
            path = "jobs/" + encode_identifier(inputs["job_id"]) + "/notes"
        except ValueError as exc:
            return ActionError(message=str(exc))
        payload = {
            "jobTaskUUID": inputs.get("job_task_id"),
            "phaseUUID": inputs.get("phase_id"),
            "title": inputs["title"],
            "note": inputs["note"],
            "createdByUUID": inputs.get("created_by_id"),
        }
        return await execute_request(
            context,
            inputs.get("account_id"),
            path,
            "note",
            method="POST",
            payload=payload,
        )


@workflow_max.action("list_timesheets")
class ListTimesheetsAction(ActionHandler):
    """List timesheets."""

    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        path = "timesheets"
        params = {
            "job": inputs.get("job_id"),
            "jobtask": inputs.get("job_task_id"),
            "staff": inputs.get("staff_id"),
            "updatedSince": inputs.get("updated_since"),
            "includes": inputs.get("includes"),
            "createdFrom": inputs.get("created_from"),
            "createdTo": inputs.get("created_to"),
            "dateFrom": inputs.get("date_from"),
            "dateTo": inputs.get("date_to"),
            "page": inputs.get("page", 1),
            "pageSize": inputs.get("page_size", 100),
            "sort": inputs.get("sort"),
            "order": inputs.get("order"),
            "invoice": inputs.get("invoice_id"),
        }
        return await execute_request(
            context,
            inputs.get("account_id"),
            path,
            "timesheets",
            method="GET",
            params=params,
            page=inputs.get("page", 1),
            page_size=inputs.get("page_size", 100),
        )


@workflow_max.action("get_timesheet")
class GetTimesheetAction(ActionHandler):
    """Get timesheet."""

    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        try:
            path = "timesheets/" + encode_identifier(inputs["timesheet_id"]) + ""
        except ValueError as exc:
            return ActionError(message=str(exc))
        params = {
            "includes": inputs.get("includes"),
        }
        return await execute_request(
            context,
            inputs.get("account_id"),
            path,
            "timesheet",
            method="GET",
            params=params,
        )


@workflow_max.action("create_timesheet")
class CreateTimesheetAction(ActionHandler):
    """Create timesheet."""

    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        path = "timesheets"
        payload = {
            "jobTaskUUID": inputs["job_task_id"],
            "staffUUID": inputs["staff_id"],
            "date": inputs["date"],
            "minutes": inputs.get("minutes"),
            "startTime": inputs.get("start_time"),
            "endTime": inputs.get("end_time"),
            "note": inputs.get("note"),
            "billable": inputs.get("billable"),
            "customFields": inputs.get("custom_fields"),
        }
        return await execute_request(
            context,
            inputs.get("account_id"),
            path,
            "timesheet",
            method="POST",
            payload=payload,
        )


@workflow_max.action("list_quotes")
class ListQuotesAction(ActionHandler):
    """List quotes."""

    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        path = "quotes"
        params = {
            "client": inputs.get("client_id"),
            "updatedSince": inputs.get("updated_since"),
            "deletedSince": inputs.get("deleted_since"),
            "createdFrom": inputs.get("created_from"),
            "createdTo": inputs.get("created_to"),
            "status": inputs.get("status"),
            "includes": inputs.get("includes"),
            "page": inputs.get("page", 1),
            "pageSize": inputs.get("page_size", 100),
            "sort": inputs.get("sort"),
            "order": inputs.get("order"),
        }
        return await execute_request(
            context,
            inputs.get("account_id"),
            path,
            "quotes",
            method="GET",
            params=params,
            page=inputs.get("page", 1),
            page_size=inputs.get("page_size", 100),
        )


@workflow_max.action("get_quote")
class GetQuoteAction(ActionHandler):
    """Get quote."""

    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        try:
            path = "quotes/" + encode_identifier(inputs["quote_id"]) + ""
        except ValueError as exc:
            return ActionError(message=str(exc))
        params = {
            "includes": inputs.get("includes"),
        }
        return await execute_request(
            context,
            inputs.get("account_id"),
            path,
            "quote",
            method="GET",
            params=params,
        )


@workflow_max.action("list_invoices")
class ListInvoicesAction(ActionHandler):
    """List invoices."""

    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        path = "invoices"
        params = {
            "client": inputs.get("client_id"),
            "updatedSince": inputs.get("updated_since"),
            "status": inputs.get("status"),
            "includes": inputs.get("includes"),
            "createdFrom": inputs.get("created_from"),
            "createdTo": inputs.get("created_to"),
            "page": inputs.get("page", 1),
            "pagesize": inputs.get("page_size", 100),
            "sort": inputs.get("sort"),
            "order": inputs.get("order"),
        }
        return await execute_request(
            context,
            inputs.get("account_id"),
            path,
            "invoices",
            method="GET",
            params=params,
            page=inputs.get("page", 1),
            page_size=inputs.get("page_size", 100),
        )


@workflow_max.action("get_invoice")
class GetInvoiceAction(ActionHandler):
    """Get invoice."""

    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        try:
            path = "invoices/" + encode_identifier(inputs["invoice_id"]) + ""
        except ValueError as exc:
            return ActionError(message=str(exc))
        params = {
            "includes": inputs.get("includes"),
        }
        return await execute_request(
            context,
            inputs.get("account_id"),
            path,
            "invoice",
            method="GET",
            params=params,
        )


@workflow_max.action("list_purchase_orders")
class ListPurchaseOrdersAction(ActionHandler):
    """List purchase orders."""

    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        path = "purchase-orders"
        params = {
            "job": inputs.get("job_id"),
            "supplier": inputs.get("supplier"),
            "updatedSince": inputs.get("updated_since"),
            "createdFrom": inputs.get("created_from"),
            "createdTo": inputs.get("created_to"),
            "status": inputs.get("status"),
            "stockReceiptStatus": inputs.get("stock_receipt_status"),
            "billingStatus": inputs.get("billing_status"),
            "includes": inputs.get("includes"),
            "page": inputs.get("page", 1),
            "pageSize": inputs.get("page_size", 100),
            "sort": inputs.get("sort"),
            "order": inputs.get("order"),
            "deletedSince": inputs.get("deleted_since"),
        }
        return await execute_request(
            context,
            inputs.get("account_id"),
            path,
            "purchase_orders",
            method="GET",
            params=params,
            page=inputs.get("page", 1),
            page_size=inputs.get("page_size", 100),
        )


@workflow_max.action("list_suppliers")
class ListSuppliersAction(ActionHandler):
    """List suppliers."""

    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        path = "suppliers"
        params = {
            "name": inputs.get("name"),
            "updatedSince": inputs.get("updated_since"),
            "status": inputs.get("status"),
            "includes": inputs.get("includes"),
            "page": inputs.get("page", 1),
            "pageSize": inputs.get("page_size", 100),
            "sort": inputs.get("sort"),
            "order": inputs.get("order"),
        }
        return await execute_request(
            context,
            inputs.get("account_id"),
            path,
            "suppliers",
            method="GET",
            params=params,
            page=inputs.get("page", 1),
            page_size=inputs.get("page_size", 100),
        )
