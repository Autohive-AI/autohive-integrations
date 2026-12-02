"""Unleashed inventory, customer and sales order actions for Autohive."""

import asyncio
import base64
import copy
import hashlib
import hmac
import json
import re
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any
from urllib.parse import quote, quote_plus, unquote, urlencode
from uuid import UUID, uuid4

import aiohttp
from yarl import URL
from autohive_integrations_sdk import (
    ActionError,
    ActionHandler,
    ActionResult,
    ConnectedAccountHandler,
    ConnectedAccountInfo,
    ExecutionContext,
    HTTPError,
    Integration,
)

unleashed = Integration.load(str(Path(__file__).with_name("config.json")))
BASE_URL = "https://api.unleashedsoftware.com"
CLIENT_TYPE = "autohive/unleashed"
DELIVERY_ADDRESS_FIELDS = {
    "DeliveryName",
    "DeliveryStreetAddress",
    "DeliveryStreetAddress2",
    "DeliverySuburb",
    "DeliveryCity",
    "DeliveryRegion",
    "DeliveryCountry",
    "DeliveryPostCode",
}
PRIMARY_CONTACT_FIELDS = {
    "ContactFirstName": "FirstName",
    "ContactLastName": "LastName",
    "Email": "EmailAddress",
    "PhoneNumber": "PhoneNumber",
    "MobileNumber": "MobilePhone",
    "FaxNumber": "FaxNumber",
    "TollFreeNumber": "TollFreeNumber",
    "DDINumber": "DDINumber",
    "Website": "Website",
}


def _guid(value: str) -> str:
    """Validate identifiers before interpolating them into endpoint paths."""
    return str(UUID(value))


def _validation_details(data: Any, secrets: tuple[str, ...]) -> str:
    """Read only provider validation messages, never arbitrary response objects or HTML."""
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except (ValueError, TypeError):
            return ""
    messages: list[str] = []

    def visit(value: Any) -> None:
        if isinstance(value, str):
            messages.append(value)
        elif isinstance(value, list):
            for item in value:
                visit(item)
        elif isinstance(value, dict):
            for key in (
                "ErrorDescription",
                "Message",
                "message",
                "Description",
                "Errors",
                "errors",
                "ValidationErrors",
            ):
                if key in value:
                    visit(value[key])

    if isinstance(data, (dict, list)):
        visit(data)
    text = " ".join(dict.fromkeys(messages))
    for secret in secrets:
        if secret:
            for encoded in (secret, quote(secret, safe=""), quote_plus(secret)):
                text = text.replace(encoded, "[redacted]")
    return " ".join(text.split())[:800]


def _http_error(status: int, headers: dict[str, str], data: Any = None, secrets: tuple[str, ...] = ()) -> ActionError:
    hints = {
        400: " Check required fields, references, totals and the record's editable status.",
        401: " Check the API ID and API Key for this Unleashed company.",
        403: (
            " Check query encoding/signing as well as the API ID and API Key;"
            " this alone does not prove invalid credentials."
        ),
        404: " Check the record GUID and the connected company.",
        409: " Reload the record before retrying the change.",
        429: " The account's API usage or request limit has been reached.",
        503: " Unleashed is temporarily unavailable. Retry reads later; verify writes before retrying.",
    }
    message = f"Unleashed request failed (HTTP {status})." + hints.get(status, "")
    retry = next((v for k, v in headers.items() if k.lower() == "retry-after"), None)
    if status == 429 and retry:
        message += f" Retry after {retry} seconds."
    if status in {400, 409, 422, 500}:
        detail = _validation_details(data, secrets)
        if detail:
            message += f" Provider validation: {detail}"
    return ActionError(message=message)


async def _request(
    context: ExecutionContext,
    path: str,
    *,
    params: dict[str, Any] | None = None,
    method: str = "GET",
    body: dict[str, Any] | None = None,
) -> dict[str, Any] | ActionError:
    """Sign the percent-decoded query while transmitting an encoded URL (verified against Unleashed)."""
    credentials = context.auth.get("credentials", {})
    api_id = credentials.get("api_id", "")
    api_key = credentials.get("api_key", "")
    if not isinstance(api_id, str) or not api_id.strip() or not isinstance(api_key, str) or not api_key.strip():
        return ActionError(message="An Unleashed API ID and API Key are required.")
    values = {
        key: str(value).lower() if isinstance(value, bool) else value
        for key, value in (params or {}).items()
        if value is not None
    }
    # Use URI escaping (%20), not form-style '+' for spaces. Sign after canonicalization.
    query = urlencode(values, quote_via=quote)
    url = URL(f"{BASE_URL}{path}" + (f"?{query}" if values else ""))
    kwargs: dict[str, Any] = {
        "method": method,
        "headers": {
            "api-auth-id": api_id,
            "client-type": CLIENT_TYPE,
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        "timeout": 20,
    }
    if body is not None:
        kwargs["json"] = body
    # A lost write response does not prove the operation failed. Do not replay writes.
    if method != "GET":
        kwargs["retry_count"] = context.config.get("max_retries", 3)
    signature = base64.b64encode(
        hmac.new(api_key.encode("utf-8"), unquote(url.raw_query_string).encode("utf-8"), hashlib.sha256).digest()
    ).decode("ascii")
    kwargs["headers"]["api-auth-signature"] = signature
    secrets = (api_id, api_key, signature)
    try:
        response = await context.fetch(str(url), **kwargs)
    except HTTPError as exc:
        error = _http_error(exc.status, exc.headers, exc.response_data, secrets)
        if method != "GET" and exc.status >= 500:
            error.message += " Write outcome is unconfirmed; retrieve the record before retrying."
            if body and body.get("Guid"):
                error.message += f" Record GUID: {body['Guid']}."
        return error
    except (aiohttp.ClientError, asyncio.TimeoutError):
        message = "Unleashed could not be reached."
        if method != "GET":
            message += " The write may have succeeded; check the record before retrying."
            if body and body.get("Guid"):
                message += f" Record GUID: {body['Guid']}."
        return ActionError(message=message)
    if response.status >= 400:
        error = _http_error(response.status, response.headers, response.data, secrets)
        if method != "GET" and response.status >= 500:
            error.message += " Write outcome is unconfirmed; retrieve the record before retrying."
            if body and body.get("Guid"):
                error.message += f" Record GUID: {body['Guid']}."
        return error
    if not isinstance(response.data, dict):
        if method != "GET":
            # HTTP accepted the write. Resolve its result through the independent GET,
            # including providers that return an empty 204 response.
            return {}
        return ActionError(message="Unleashed returned an unexpected response format.")
    return response.data


async def _list(
    context: ExecutionContext,
    resource: str,
    params: dict[str, Any],
    *,
    page: int | None = None,
    page_size: int = 200,
) -> ActionResult | ActionError:
    params = dict(params)
    path = f"/{resource}"
    if page is not None:
        path += f"/{page}"
        params["pageSize"] = page_size
    data = await _request(context, path, params=params)
    if isinstance(data, ActionError):
        return data
    if not isinstance(data.get("Items"), list):
        return ActionError(message="Unleashed returned a list without an Items array.")
    pagination = data.get("Pagination") or {}
    current_page = pagination.get("PageNumber")
    total_pages = pagination.get("NumberOfPages")
    empty_first_page = page == 1 and not data["Items"] and current_page == 0 and total_pages == 0
    if page is not None and isinstance(current_page, int) and current_page != page and not empty_first_page:
        return ActionError(
            message=(
                f"Requested page {page}, but Unleashed returned page {current_page}. "
                "No repeated records returned by this action. Stop at the reported final page; "
                "do not count this response as another page."
            )
        )
    if isinstance(current_page, int) and isinstance(total_pages, int):
        has_more = current_page < total_pages
    else:
        has_more = page is not None and len(data["Items"]) >= page_size
    result = {
        "items": data["Items"],
        "pagination": pagination,
        "has_more": has_more,
    }
    return ActionResult(data=result)


async def _get(context: ExecutionContext, resource: str, identifier: str, key: str) -> ActionResult | ActionError:
    data = await _request(context, f"/{resource}/{_guid(identifier)}")
    if isinstance(data, ActionError):
        return data
    return ActionResult(data={key: data})


def _merge(existing: dict[str, Any], changes: dict[str, Any]) -> dict[str, Any]:
    """Preserve omitted fields, merge nested objects, replace explicitly supplied arrays."""
    merged = copy.deepcopy(existing)
    for key, value in changes.items():
        if key in {
            "Currency",
            "Warehouse",
            "DefaultWarehouse",
            "Salesperson",
            "DeliveryContact",
            "Tax",
            "ShippingCompany",
        }:
            # References may be identified by GUID or code. Never combine a new code with an old GUID.
            merged[key] = copy.deepcopy(value)
        elif isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def _write_object(body: dict[str, Any], properties: dict[str, Any]) -> dict[str, Any]:
    """Project GET data onto write schemas recursively, excluding absent/null values."""
    result = {}
    for key, schema in properties.items():
        value = body.get(key)
        if value is None:
            continue
        if isinstance(value, dict) and "properties" in schema:
            value = _write_object(value, schema["properties"])
            if not value:
                continue
        elif isinstance(value, list) and "properties" in schema.get("items", {}):
            value = [_write_object(item, schema["items"]["properties"]) for item in value]
        result[key] = copy.deepcopy(value)
    return result


def _update_body(current: dict[str, Any], changes: dict[str, Any], resource: str) -> dict[str, Any]:
    """Serialize only fields documented for Customer POST or Sales Order header PUT."""
    customer = resource == "Customers"
    action, field = ("create_customer", "customer") if customer else ("update_sales_order", "order")
    properties = copy.deepcopy(unleashed.config.actions[action].input_schema["properties"][field]["properties"])
    if not customer:
        # Preserved PUT fields that are deliberately not editable in the action UI.
        properties.update({"OrderStatus": {}, "DiscountRate": {}, "SourceId": {}, "OrderDate": {}})
    merged = _merge(current, changes)
    body = _write_object(merged, properties)
    for name, code in (
        ("Currency", "CurrencyCode"),
        ("DefaultWarehouse", "WarehouseCode"),
        ("Warehouse", "WarehouseCode"),
        ("Salesperson", None),
    ):
        reference = body.get(name)
        if not isinstance(reference, dict):
            continue
        # An object with only empty identifiers is not a valid reference.
        valid_guid = reference.get("Guid") not in (None, "", "00000000-0000-0000-0000-000000000000")
        if not valid_guid:
            reference.pop("Guid", None)
        if not valid_guid and (not code or not reference.get(code)):
            body.pop(name, None)
    if customer:
        for address in body.get("Addresses", []):
            address.pop("IsDefault", None)
        for name, identifier in (("CustomerType", "CustomerTypeGuid"), ("TaxCode", "TaxRate")):
            if name in changes and identifier not in changes:
                body.pop(identifier, None)
            elif identifier in changes and name not in changes:
                body.pop(name, None)
        if "SellPriceTier" in changes:
            body.pop("SellPriceTierReference", None)
        # Sending empty phone/contact fields can trigger primary-contact validation.
        for name in ("DDINumber", "FaxNumber", "MobileNumber", "PhoneNumber", "TollFreeNumber", "Website"):
            if not body.get(name) and name not in changes:
                body.pop(name, None)
    else:
        # Beta evidence: omitting OrderDate on PUT defaults it despite the API's N/A label.
        # Carry the fetched value for preservation only; callers cannot edit it here.
        for field in ("RequiredDate", "OrderDate"):
            if field in body:
                body[field] = _iso_date(body[field])
        # A null Guid here intentionally clears the contact and must survive normalization.
        contact = changes.get("DeliveryContact")
        if isinstance(contact, dict) and contact.get("Guid") in (None, ""):
            body["DeliveryContact"] = {"Guid": None}
    return body


def _guid_key(value: Any) -> Any:
    """Compare GUID text without changing provider records or other business text."""
    return value.lower() if isinstance(value, str) else value


def _business_value(value: Any, field: str = "") -> Any:
    """Exclude provider audit metadata while preserving null versus empty business values."""
    audit = {"CreatedBy", "CreatedOn", "LastModifiedBy", "LastModifiedOn"}
    if isinstance(value, dict):
        return {key: _business_value(item, key) for key, item in value.items() if key not in audit}
    if isinstance(value, list):
        return [_business_value(item) for item in value]
    return _guid_key(value) if field.endswith("Guid") else value


def _matches_change(actual: Any, expected: Any, field: str | None = None) -> bool:
    """Match partial reference inputs against rich provider records, including dates."""
    if isinstance(expected, dict):
        if field == "DeliveryContact" and actual is None and expected == {"Guid": None}:
            return True
        return isinstance(actual, dict) and all(
            key in actual and _matches_change(actual[key], item, key) for key, item in expected.items()
        )
    if isinstance(expected, list):
        if field == "SalesShipmentLines" and isinstance(actual, list) and len(actual) == len(expected):
            # Shipments are returned in sales-order-line order, not caller array order.
            remaining = list(actual)
            for item in expected:
                index = next((i for i, candidate in enumerate(remaining) if _matches_change(candidate, item)), None)
                if index is None:
                    return False
                remaining.pop(index)
            return True
        if expected and all(isinstance(item, dict) and item.get("Guid") for item in expected):
            if not isinstance(actual, list) or len(actual) != len(expected):
                return False
            lookup = {_guid_key(item.get("Guid")): item for item in actual if isinstance(item, dict)}
            return all(
                _guid_key(item["Guid"]) in lookup and _matches_change(lookup[_guid_key(item["Guid"])], item)
                for item in expected
            )
        return (
            isinstance(actual, list)
            and len(actual) == len(expected)
            and all(_matches_change(a, e) for a, e in zip(actual, expected))
        )
    if (
        field in {"RequiredDate", "OrderDate", "DispatchDate", "ExpiryDate"}
        and isinstance(actual, str)
        and isinstance(expected, str)
    ):
        match = re.fullmatch(r"/Date\((-?\d+)(?:[+-]\d{4})?\)/", actual)
        if match and re.match(r"\d{4}-\d{2}-\d{2}", expected):
            return datetime.fromtimestamp(int(match[1]) / 1000, tz=timezone.utc).date().isoformat() == expected[:10]
    if field == "DiscountedUnitPrice" and isinstance(actual, (int, float)) and isinstance(expected, (int, float)):
        precision = Decimal("0.0001")
        return Decimal(str(actual)).quantize(precision, rounding=ROUND_HALF_UP) == Decimal(str(expected)).quantize(
            precision, rounding=ROUND_HALF_UP
        )
    if field and field.endswith("Guid"):
        return _guid_key(actual) == _guid_key(expected)
    return actual == expected


def _iso_date(value: str) -> str:
    match = re.fullmatch(r"/Date\((-?\d+)(?:[+-]\d{4})?\)/", value)
    if match:
        return datetime.fromtimestamp(int(match[1]) / 1000, tz=timezone.utc).isoformat()
    datetime.fromisoformat(value.replace("Z", "+00:00"))
    return value


def _validate_delivery_date(value: str) -> None:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("RequiredDate must be a valid calendar date in YYYY-MM-DD format.")
    try:
        parsed = datetime.strptime(value, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError("RequiredDate must be a valid calendar date in YYYY-MM-DD format.") from exc
    if parsed <= datetime(2000, 1, 1):
        raise ValueError("RequiredDate must be after 2000-01-01.")


def _validate_order_dates(order: dict[str, Any]) -> None:
    """Reject a date conflict before Unleashed silently normalises the required date."""
    order_date = order.get("OrderDate")
    required_date = order.get("RequiredDate")
    if not order_date or not required_date:
        return
    try:
        ordered = datetime.fromisoformat(_iso_date(order_date).replace("Z", "+00:00")).date()
        required = datetime.fromisoformat(_iso_date(required_date).replace("Z", "+00:00")).date()
    except (ValueError, TypeError) as exc:
        raise ValueError("Cannot safely establish OrderDate and RequiredDate from the record.") from exc
    if required < ordered:
        raise ValueError(
            f"RequiredDate {required.isoformat()} is before OrderDate {ordered.isoformat()}. "
            "Unleashed can move the required date to the order date when saving. "
            "Supply the intended RequiredDate on or after OrderDate explicitly; no date was changed."
        )


async def _customer_contacts(context: ExecutionContext, guid: str) -> list[dict[str, Any]] | None:
    """Read contacts from their authoritative resource; an omitted collection is not empty."""
    data = await _request(context, f"/Customers/{_guid(guid)}/Contacts")
    if isinstance(data, ActionError) or not isinstance(data.get("Items"), list):
        return None
    pagination = data.get("Pagination") or {}
    if pagination.get("NumberOfPages", 1) > 1 or pagination.get("NumberOfItems", len(data["Items"])) > len(
        data["Items"]
    ):
        return None
    return data["Items"]


def _validate_customer_addresses(changes: dict[str, Any]) -> None:
    for address in changes.get("Addresses", []):
        if address.get("IsDefault") is True:
            raise ValueError(
                "Address IsDefault=true is not a supported customer write. "
                "A contact's default delivery address must be assigned to an existing named address "
                "through Unleashed customer contacts. No customer write sent."
            )


async def _customer_companions(
    context: ExecutionContext, before: dict[str, Any], saved: dict[str, Any], changes: dict[str, Any]
) -> tuple[dict[str, Any], set[str]]:
    """Verify dependent fields against retained contacts and authoritative reference data."""
    expected: dict[str, Any] = {}
    unknown: set[str] = set()
    contact_changes = {
        target: changes[source] for source, target in PRIMARY_CONTACT_FIELDS.items() if source in changes
    }
    if contact_changes and not saved.get("Contacts"):
        contacts = await _customer_contacts(context, saved["Guid"])
        if contacts is None:
            unknown.add("Contacts")
        else:
            saved["Contacts"] = contacts
    if contact_changes and "Contacts" not in unknown:
        saved_primary = [contact for contact in saved.get("Contacts", []) if contact.get("IsDefault") is True]
        if len(saved_primary) == 1:
            for source, target in PRIMARY_CONTACT_FIELDS.items():
                if saved.get(source) is None and target in saved_primary[0]:
                    saved[source] = saved_primary[0][target]
        contacts = before.get("Contacts") or []
        primary = [i for i, contact in enumerate(contacts) if contact.get("IsDefault") is True]
        if len(primary) == 1:
            expected["Contacts"] = _business_value(contacts)
            expected["Contacts"][primary[0]].update(contact_changes)
        elif not contacts and isinstance(saved.get("Contacts"), list) and len(saved["Contacts"]) == 1:
            contact = saved["Contacts"][0]
            if contact.get("IsDefault") is True and contact.get("Guid"):
                expected["Contacts"] = [{"Guid": contact["Guid"], "IsDefault": True, **contact_changes}]
            else:
                unknown.add("Contacts")
        else:
            unknown.add("Contacts")
    for resource, left, right, left_key, right_key, filters in (
        ("CustomerTypes", "CustomerType", "CustomerTypeGuid", "TypeName", "Guid", {}),
        ("Taxes", "TaxCode", "TaxRate", "TaxCode", "TaxRate", {"canApplyToRevenue": True}),
    ):
        if (left in changes) == (right in changes):
            continue
        source, companion, source_key, companion_key = (
            (left, right, left_key, right_key) if left in changes else (right, left, right_key, left_key)
        )
        records = await _list(context, resource, filters, page=1, page_size=1000)
        if isinstance(records, ActionError):
            unknown.add(companion)
            continue
        matches = [
            record
            for record in records.data["items"]
            if source_key in record
            and companion_key in record
            and _matches_change(record[source_key], changes[source], source)
        ]
        if not matches:
            # An absent reference on this page is not proof of a bad saved value.
            unknown.add(companion)
            continue
        reference = next(
            (record for record in matches if _matches_change(saved.get(companion), record[companion_key], companion)),
            matches[0],
        )
        expected[companion] = reference[companion_key]
    return expected, unknown


async def _contact_delivery_address(
    context: ExecutionContext, saved: dict[str, Any], contact: dict[str, Any]
) -> dict[str, Any] | None:
    """Resolve the selected contact's named address through read-only customer resources."""
    customer_guid = (saved.get("Customer") or {}).get("Guid")
    if not customer_guid:
        return None
    try:
        customer_guid = _guid(customer_guid)
    except (ValueError, TypeError):
        return None
    contacts = await _request(context, f"/Customers/{customer_guid}/Contacts")
    if isinstance(contacts, ActionError) or not isinstance(contacts.get("Items"), list):
        return None
    matches = [item for item in contacts["Items"] if _guid_key(item.get("Guid")) == _guid_key(contact.get("Guid"))]
    if len(matches) != 1 or not matches[0].get("DeliveryAddress"):
        return None
    customer = await _request(context, f"/Customers/{customer_guid}")
    if isinstance(customer, ActionError):
        return None
    addresses = [
        item for item in customer.get("Addresses", []) if item.get("AddressName") == matches[0]["DeliveryAddress"]
    ]
    if len(addresses) != 1:
        return None
    fields = {
        "DeliveryName": "AddressName",
        "DeliveryStreetAddress": "StreetAddress",
        "DeliveryStreetAddress2": "StreetAddress2",
        "DeliverySuburb": "Suburb",
        "DeliveryCity": "City",
        "DeliveryRegion": "Region",
        "DeliveryCountry": "Country",
        "DeliveryPostCode": "PostalCode",
    }
    expected = {target: addresses[0][source] for target, source in fields.items() if source in addresses[0]}
    for field, value in expected.items():
        if value in (None, "") and saved.get(field) in (None, ""):
            # Provider-selected empty address components may use either representation.
            expected[field] = saved.get(field)
    return expected


async def _verify_write(
    context: ExecutionContext,
    resource: str,
    guid: str,
    key: str,
    accepted: dict[str, Any],
    changes: dict[str, Any],
    before: dict[str, Any] | None = None,
    allowed_changes: set[str] | None = None,
    params: dict[str, Any] | None = None,
    added_line: dict[str, Any] | None = None,
) -> ActionResult:
    """Do not turn an accepted write into a retryable error if its read-back fails."""
    saved = await _request(context, f"/{resource}/{guid}", params=params)
    verification: dict[str, Any] = {
        "write_status": "accepted",
        "record_guid": guid,
        "status": "unverified",
        "requested_fields_not_saved": [],
        "unexpected_business_changes": [],
    }
    if isinstance(saved, ActionError):
        verification["message"] = f"Write accepted; read-back failed. Do not repeat the write. {saved.message}"
        return ActionResult(data={key: accepted, "verification": verification})
    changes = copy.deepcopy(changes)
    allowed = set(allowed_changes or ())
    unknown_companions: set[str] = set()
    if resource == "Customers" and before is not None:
        companions, unknown_companions = await _customer_companions(context, before, saved, changes)
        changes.update(companions)
        # Missing evidence stays unverified, rather than claiming lost contacts.
        # When available, contact snapshots are compared strictly, including secondary contacts.
        allowed.update(unknown_companions)
    default_address_unverified = False
    contact = changes.get("DeliveryContact")
    if resource == "SalesOrders" and isinstance(contact, dict):
        if contact.get("Guid") in (None, ""):
            contact["Guid"] = None
        # This is a write-only instruction, not a property returned by GET.
        use_default = contact.pop("UseDefaultDeliveryAddress", False)
        if use_default and contact.get("Guid") and _matches_change(saved.get("DeliveryContact"), contact):
            # Explicit address fields are ignored for this documented instruction.
            address = await _contact_delivery_address(context, saved, contact)
            default_address_unverified = address is None or set(address) != DELIVERY_ADDRESS_FIELDS
            allowed.update(DELIVERY_ADDRESS_FIELDS - set(address or {}))
            for field in DELIVERY_ADDRESS_FIELDS:
                changes.pop(field, None)
            changes.update(address or {})
    addition_ambiguous = False
    if (
        resource == "SalesShipments"
        and "ShipmentStatus" in changes
        and _matches_change(saved.get("ShipmentStatus"), changes["ShipmentStatus"])
    ):
        # Provider's companion enum follows an explicitly requested, confirmed status.
        # Do not ignore enum drift during unrelated metadata-only updates.
        allowed.add("ShipmentStatusEnum")
    if added_line is not None and before is not None:
        existing = before.get("SalesOrderLines", [])
        previous_guids = {_guid_key(line.get("Guid")) for line in existing}
        new_lines = [
            line
            for line in saved.get("SalesOrderLines", [])
            if line.get("Guid") and _guid_key(line["Guid"]) not in previous_guids
        ]
        if len(new_lines) == 1 and all(previous_guids):
            # POST can assign its own GUID. Prove exactly one new line appeared and
            # verify its business values plus every retained line, using the saved ID.
            expected = {k: v for k, v in added_line.items() if k != "Guid"}
            expected["Guid"] = new_lines[0]["Guid"]
            changes["SalesOrderLines"] = [_business_value(line) for line in existing] + [expected]
        else:
            # An ambiguous/missing addition must never be mistaken for a clean pass.
            addition_ambiguous = True
    verification["requested_fields_not_saved"] = [
        field
        for field, value in changes.items()
        if field not in saved or not _matches_change(saved[field], value, field)
    ]
    if addition_ambiguous and "SalesOrderLines" not in verification["requested_fields_not_saved"]:
        verification["requested_fields_not_saved"].append("SalesOrderLines")
    if before is not None:
        audit = {"CreatedBy", "CreatedOn", "LastModifiedBy", "LastModifiedOn"}
        verification["unexpected_business_changes"] = [
            field
            for field in before
            if field not in changes
            and field not in allowed
            and field not in audit
            and (field not in saved or _business_value(before[field], field) != _business_value(saved[field], field))
        ]
    mismatch = verification["requested_fields_not_saved"] or verification["unexpected_business_changes"]
    unverified = default_address_unverified or bool(unknown_companions)
    verification["status"] = "mismatch" if mismatch else "unverified" if unverified else "verified"
    verification["message"] = (
        "Write accepted, but read-back differed. Review the saved record; do not automatically retry."
        if mismatch
        else "Write accepted and independently verified; audit metadata may change."
    )
    if default_address_unverified:
        verification["message"] = (
            "Write accepted; default delivery-address selection cannot be independently verified from GET. "
            "Review the returned delivery address; do not repeat the write."
            if not mismatch
            else verification["message"] + " Default delivery-address selection also remains unverified."
        )
    if unknown_companions:
        fields = ", ".join(sorted(unknown_companions))
        verification["message"] = (
            f"Write accepted; dependent fields could not be independently verified: {fields}. "
            "Review the returned record; do not repeat the write."
            if not mismatch
            else verification["message"] + f" Dependent fields also remain unverified: {fields}."
        )
    return ActionResult(data={key: saved, "verification": verification})


async def _update(
    context: ExecutionContext,
    resource: str,
    identifier: str,
    changes: dict[str, Any],
    *,
    key: str,
    method: str,
) -> ActionResult | ActionError:
    guid = _guid(identifier)
    if resource == "Customers":
        try:
            _validate_customer_addresses(changes)
        except ValueError as exc:
            return ActionError(message=f"No write sent: {exc}")
    current = await _request(context, f"/{resource}/{guid}")
    if isinstance(current, ActionError):
        return current
    if resource == "Customers" and set(changes) & PRIMARY_CONTACT_FIELDS.keys() and not current.get("Contacts"):
        contacts = await _customer_contacts(context, guid)
        if contacts is None:
            return ActionError(
                message="No write sent: could not retrieve a complete primary-contact preservation snapshot."
            )
        current["Contacts"] = contacts
    if resource == "Customers" and set(changes) & PRIMARY_CONTACT_FIELDS.keys():
        primary = [contact for contact in current.get("Contacts", []) if contact.get("IsDefault") is True]
        if len(primary) == 1:
            for field, contact_field in PRIMARY_CONTACT_FIELDS.items():
                if current.get(field) is None and contact_field in primary[0]:
                    current[field] = primary[0][contact_field]
    if resource == "SalesOrders" and current.get("OrderStatus", "").lower() not in {"parked", "placed", "backordered"}:
        return ActionError(message="Only open Parked, Placed or Backordered sales orders can be edited.")
    if resource == "SalesOrders" and not current.get("RequiredDate") and "RequiredDate" not in changes:
        return ActionError(
            message=(
                "No write sent: this order has no RequiredDate. Unleashed can default it during updates. "
                "Supply the intended RequiredDate explicitly with the header changes; no date will be invented."
            )
        )
    if resource == "SalesOrders" and "RequiredDate" in changes:
        try:
            _validate_delivery_date(changes["RequiredDate"])
        except ValueError as exc:
            return ActionError(message=f"No write sent: {exc}")
    if resource == "SalesOrders" and not current.get("OrderDate"):
        return ActionError(message="No write sent: the fetched order has no OrderDate to preserve.")
    try:
        if resource == "SalesOrders":
            _validate_order_dates(_merge(current, changes))
        body = _update_body(current, changes, resource)
    except (ValueError, TypeError) as exc:
        return ActionError(message=f"No write sent: {exc}")
    if resource == "Customers":
        body["Guid"] = guid
        required = ("CustomerCode", "CustomerName")
    else:
        required = ("OrderStatus", "ExchangeRate", "Tax", "Warehouse")
    missing = [name for name in required if body.get(name) is None]
    if missing:
        return ActionError(
            message=f"Cannot safely update: fetched record is missing required fields: {', '.join(missing)}."
        )
    result = await _request(context, f"/{resource}/{guid}", method=method, body=body)
    if isinstance(result, ActionError):
        return result
    allowed = {"AllocateProduct"} if resource == "SalesOrders" and "OrderStatus" in changes else set()
    return await _verify_write(context, resource, guid, key, result, changes, current, allowed)


def _money(value: Any) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _line_total(line: dict[str, Any]) -> Decimal:
    """Unleashed rounds the discounted unit price to 4dp before extending quantity."""
    discounted = (Decimal(str(line["UnitPrice"])) * (1 - Decimal(str(line.get("DiscountRate", 0))))).quantize(
        Decimal("0.0001"), rounding=ROUND_HALF_UP
    )
    return _money(discounted * Decimal(str(line["OrderQuantity"])))


def _prepare_order_amounts(order: dict[str, Any]) -> None:
    """Calculate omitted amounts from explicit quantity, price, discount and tax inputs."""
    for index, line in enumerate(order["SalesOrderLines"], start=1):
        line.setdefault("LineNumber", index)
        total = _line_total(line)
        line.setdefault("LineTotal", float(total))
        line.setdefault("LineTax", float(_money(total * Decimal(str(line["TaxRate"])))))
    subtotal = sum((_money(line["LineTotal"]) for line in order["SalesOrderLines"]), Decimal(0))
    tax = sum((_money(line["LineTax"]) for line in order["SalesOrderLines"]), Decimal(0))
    order.setdefault("SubTotal", float(subtotal))
    order.setdefault("TaxTotal", float(tax))
    order.setdefault("Total", float(subtotal + tax))


def _validate_totals(order: dict[str, Any]) -> None:
    """Unleashed requires callers to provide totals; reject inconsistent values locally."""
    lines = order["SalesOrderLines"]
    if len({line["LineNumber"] for line in lines}) != len(lines):
        raise ValueError("Sales order line numbers must be unique.")
    for line in lines:
        expected = _line_total(line)
        if Decimal(str(line["LineTotal"])) != expected:
            raise ValueError(f"Line {line['LineNumber']} total must equal {expected} after discount.")
        if Decimal(str(line["LineTax"])) != _money(expected * Decimal(str(line["TaxRate"]))):
            raise ValueError(f"Line {line['LineNumber']} tax must equal the rounded line total times its tax rate.")
    subtotal = sum((_money(line["LineTotal"]) for line in lines), Decimal(0))
    tax_total = sum((_money(line["LineTax"]) for line in lines), Decimal(0))
    for field, expected in (("SubTotal", subtotal), ("TaxTotal", tax_total), ("Total", subtotal + tax_total)):
        if Decimal(str(order[field])) != expected:
            raise ValueError(f"{field} must equal {expected} based on the supplied line totals.")


@unleashed.connected_account()
class UnleashedConnectedAccountHandler(ConnectedAccountHandler):
    """Identify the company associated with custom API credentials."""

    async def get_account_info(self, context: ExecutionContext) -> ConnectedAccountInfo:
        data = await _request(context, "/Companies")
        if isinstance(data, ActionError):
            raise ValueError(data.message)
        companies = data.get("Items", [])
        if not companies or not companies[0].get("CompanyName"):
            raise ValueError("Unleashed returned no company information for these credentials.")
        company = companies[0]
        return ConnectedAccountInfo(
            username=company["CompanyName"],
            organization=company["CompanyName"],
            user_id=company.get("Guid"),
        )


@unleashed.action("get_company")
class GetCompanyAction(ActionHandler):
    """Expose authoritative company/base-currency information to workflow agents."""

    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        data = await _request(context, "/Companies")
        if isinstance(data, ActionError):
            return data
        companies = data.get("Items")
        if not isinstance(companies, list) or len(companies) != 1 or not isinstance(companies[0], dict):
            return ActionError(message="Unleashed did not return exactly one connected company.")
        return ActionResult(data={"company": companies[0], "integration_version": unleashed.config.version})


@unleashed.action("list_products")
class ListProductsAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        return await _list(
            context,
            "Products",
            {
                "product": inputs.get("search"),
                "productCode": inputs.get("product_code"),
                "productDescription": inputs.get("product_description"),
                "ProductBarcode": inputs.get("barcode"),
                "productGroup": inputs.get("product_group"),
                "productBrand": inputs.get("product_brand"),
                "customerCode": inputs.get("customer_code"),
                "includeObsolete": inputs.get("include_obsolete"),
                "includeAttributes": inputs.get("include_attributes"),
                "modifiedSince": inputs.get("modified_since"),
                "orderBy": inputs.get("order_by"),
            },
            page=inputs.get("page", 1),
            page_size=inputs.get("page_size", 200),
        )


@unleashed.action("get_product")
class GetProductAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        result = await _get(context, "Products", inputs["product_guid"], "product")
        customer_guid = inputs.get("customer_guid")
        if isinstance(result, ActionError) or not customer_guid:
            return result
        customer = await _request(context, f"/Customers/{_guid(customer_guid)}")
        if isinstance(customer, ActionError):
            return customer
        product = result.data["product"]
        rules = await _request(
            context, "/ProductPrices/1", params={"productCode": product.get("ProductCode"), "pageSize": 200}
        )
        if isinstance(rules, ActionError):
            return rules
        rule_sources = [{"scope": "product", "response": rules}]
        group = product.get("ProductGroup") or {}
        if group.get("GroupName"):
            group_rules = await _request(
                context,
                "/ProductPrices/1",
                params={
                    "productGroupPrices": group["GroupName"],
                    "pageSize": 200,
                },
            )
            if isinstance(group_rules, ActionError):
                return group_rules
            rule_sources.append({"scope": "product_group", "response": group_rules})
        for source in rule_sources:
            if not isinstance(source["response"].get("Items"), list):
                return ActionError(message="Unleashed returned pricing data without an Items array.")
            all_rules = source["response"]["Items"]
            source["provider_items_in_page"] = len(all_rules)
            applicable_scope = [
                rule
                for rule in all_rules
                if rule.get("Customer") is None
                or (rule.get("Customer") or {}).get("Guid") == customer_guid
                or (
                    (rule.get("Customer") or {}).get("CustomerCode") is not None
                    and (rule.get("Customer") or {}).get("CustomerCode") == customer.get("CustomerCode")
                )
            ]
            source["excluded_other_customer_rules_in_page"] = len(all_rules) - len(applicable_scope)
            source["provider_pagination_is_before_customer_filter"] = True
            source["response"]["Items"] = applicable_scope
        result.data["pricing_context"] = {
            "customer_guid": customer.get("Guid"),
            "customer_code": customer.get("CustomerCode"),
            "customer_currency": (customer.get("Currency") or {}).get("CurrencyCode"),
            "customer_sell_price_tier": customer.get("SellPriceTier"),
            "customer_discount_rate": customer.get("DiscountRate"),
            "catalogue_default_sell_price": product.get("DefaultSellPrice"),
            "catalogue_sell_price_tiers": {
                key: value for key, value in product.items() if re.fullmatch(r"SellPriceTier\d+", key)
            },
            "price_rule_sources": rule_sources,
            "price_rules_complete": all(
                (source["response"].get("Pagination") or {}).get("NumberOfPages", 2) <= 1
                or (not source["response"].get("Pagination") and source["provider_items_in_page"] < 200)
                for source in rule_sources
            ),
            "hierarchy": ["customer_pricing", "quantity_pricing", "customer_sell_price_tier", "default_sell_price"],
            "guidance": (
                "Catalogue prices are candidates, not a resolved quote. Check ProductPrices rules, validity dates, "
                "quantity thresholds and the customer's tier/discount. An empty ProductPrices result is not a "
                "missing product default price. Do not invent an exchange rate or treat tier names as currency codes."
            ),
        }
        return result


@unleashed.action("list_stock_on_hand")
class ListStockOnHandAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        return await _list(
            context,
            "StockOnHand",
            {
                "productId": inputs.get("product_guids"),
                "warehouseCode": inputs.get("warehouse_code"),
                "warehouseName": inputs.get("warehouse_name"),
                "asAtDate": inputs.get("as_at_date"),
                "modifiedSince": inputs.get("modified_since"),
                "isAssembled": inputs.get("is_assembled"),
                "orderBy": inputs.get("order_by"),
            },
            page=inputs.get("page", 1),
            page_size=inputs.get("page_size", 200),
        )


@unleashed.action("get_product_stock")
class GetProductStockAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        guid = _guid(inputs["product_guid"])
        data = await _request(
            context,
            f"/StockOnHand/{guid}/AllWarehouses",
            params={"asAtDate": inputs.get("as_at_date"), "isAssembled": inputs.get("is_assembled")},
        )
        return data if isinstance(data, ActionError) else ActionResult(data={"stock": data})


@unleashed.action("list_product_prices")
class ListProductPricesAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        return await _list(
            context,
            "ProductPrices",
            {
                "productCode": inputs.get("product_code"),
                "customerCode": inputs.get("customer_code"),
                "asAtDate": inputs.get("as_at_date"),
                "modifiedSince": inputs.get("modified_since"),
                "productGroupPrices": inputs.get("product_group_prices"),
            },
            page=inputs.get("page", 1),
            page_size=inputs.get("page_size", 200),
        )


@unleashed.action("list_customers")
class ListCustomersAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        return await _list(
            context,
            "Customers",
            {
                "customer": inputs.get("search"),
                "customerCode": inputs.get("customer_code"),
                "customerName": inputs.get("customer_name"),
                "contactEmail": inputs.get("contact_email"),
                "currency": inputs.get("currency"),
                "customerType": inputs.get("customer_type"),
                "includeObsolete": inputs.get("include_obsolete"),
                "includeAllContacts": inputs.get("include_all_contacts"),
                "modifiedSince": inputs.get("modified_since"),
                "orderBy": inputs.get("order_by"),
            },
            page=inputs.get("page", 1),
            page_size=inputs.get("page_size", 200),
        )


@unleashed.action("get_customer")
class GetCustomerAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        return await _get(context, "Customers", inputs["customer_guid"], "customer")


@unleashed.action("create_customer")
class CreateCustomerAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        body = copy.deepcopy(inputs["customer"])
        body.setdefault("Guid", str(uuid4()))
        try:
            _validate_customer_addresses(body)
        except ValueError as exc:
            return ActionError(message=f"No write sent: {exc}")
        result = await _request(context, "/Customers", method="POST", body=body)
        if isinstance(result, ActionError):
            return result
        return await _verify_write(context, "Customers", body["Guid"], "customer", result, body)


@unleashed.action("update_customer")
class UpdateCustomerAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        return await _update(
            context, "Customers", inputs["customer_guid"], inputs["customer"], key="customer", method="POST"
        )


@unleashed.action("list_sales_orders")
class ListSalesOrdersAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        return await _list(
            context,
            "SalesOrders",
            {
                "orderNumber": inputs.get("order_number"),
                "customerCode": inputs.get("customer_code"),
                "orderStatus": inputs.get("order_status"),
                "customOrderStatus": inputs.get("custom_order_status"),
                "warehouseCode": inputs.get("warehouse_code"),
                "startDate": inputs.get("start_date"),
                "endDate": inputs.get("end_date"),
                "modifiedSince": inputs.get("modified_since"),
            },
            page=inputs.get("page", 1),
            page_size=inputs.get("page_size", 200),
        )


@unleashed.action("get_sales_order")
class GetSalesOrderAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        return await _get(context, "SalesOrders", inputs["order_guid"], "order")


@unleashed.action("create_sales_order")
class CreateSalesOrderAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        body = copy.deepcopy(inputs["order"])
        body["OrderStatus"] = "Parked"
        body.setdefault("Guid", str(uuid4()))
        try:
            _validate_delivery_date(body["RequiredDate"])
            _validate_order_dates(body)
            _prepare_order_amounts(body)
            _validate_totals(body)
        except ValueError as exc:
            return ActionError(message=str(exc))
        result = await _request(context, "/SalesOrders", method="POST", body=body)
        if isinstance(result, ActionError):
            return result
        return await _verify_write(context, "SalesOrders", body["Guid"], "order", result, body)


@unleashed.action("update_sales_order")
class UpdateSalesOrderAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        return await _update(context, "SalesOrders", inputs["order_guid"], inputs["order"], key="order", method="PUT")


@unleashed.action("list_warehouses")
class ListWarehousesAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        return await _list(
            context,
            "Warehouses",
            {
                "warehouseCode": inputs.get("warehouse_code"),
                "warehouseName": inputs.get("warehouse_name"),
                "includeObsolete": inputs.get("include_obsolete"),
                "modifiedSince": inputs.get("modified_since"),
            },
            page=inputs.get("page", 1),
            page_size=inputs.get("page_size", 200),
        )


@unleashed.action("list_currencies")
class ListCurrenciesAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        return await _list(context, "Currencies", {"inUse": inputs.get("in_use")})


@unleashed.action("list_taxes")
class ListTaxesAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        return await _list(
            context,
            "Taxes",
            {
                "canApplyToRevenue": inputs.get("can_apply_to_revenue"),
                "canApplyToExpenses": inputs.get("can_apply_to_expenses"),
            },
            page=inputs.get("page", 1),
            page_size=inputs.get("page_size", 200),
        )


@unleashed.action("list_payment_terms")
class ListPaymentTermsAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        return await _list(
            context, "PaymentTerms", {}, page=inputs.get("page", 1), page_size=inputs.get("page_size", 200)
        )


@unleashed.action("list_sales_order_statuses")
class ListSalesOrderStatusesAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        return await _list(
            context,
            "SalesOrderStatuses",
            {"includeObsolete": inputs.get("include_obsolete"), "modifiedSince": inputs.get("modified_since")},
        )


async def _open_order(context: ExecutionContext, identifier: str) -> dict[str, Any] | ActionError:
    order = await _request(context, f"/SalesOrders/{_guid(identifier)}", params={"serialBatch": True})
    if isinstance(order, ActionError):
        return order
    if order.get("OrderStatus", "").lower() not in {"parked", "placed", "backordered"}:
        return ActionError(message="No write sent: the sales order is not open for editing.")
    return order


async def _edit_order_line(
    context: ExecutionContext,
    order_guid: str,
    operation: str,
    *,
    line_guid: str | None = None,
    line_changes: dict[str, Any] | None = None,
    serial_batch: bool = False,
) -> ActionResult | ActionError:
    guid = _guid(order_guid)
    current = await _open_order(context, guid)
    if isinstance(current, ActionError):
        return current
    lines = current.get("SalesOrderLines", [])
    target = None
    if operation != "add":
        line_guid = _guid(line_guid)
        target = next((line for line in lines if _guid_key(line.get("Guid")) == line_guid), None)
        if target is None:
            return ActionError(message="No write sent: the line GUID does not belong to this order.")
        if target.get("LineType"):
            return ActionError(message="No write sent: these actions edit product lines, not charge lines.")
    path = f"/SalesOrders/{guid}/Lines"
    params = {"serialBatch": serial_batch} if operation == "add" else None
    if operation == "add":
        body = copy.deepcopy(line_changes)
        if body.get("Guid") and any(_guid_key(line.get("Guid")) == _guid_key(body["Guid"]) for line in lines):
            return ActionError(message="No write sent: that line GUID already exists on this order.")
        if (body.get("SerialNumbers") or body.get("BatchNumbers")) and not serial_batch:
            return ActionError(message="No write sent: supplied tracking requires serial_batch=true.")
        expected_lines = [_business_value(line) for line in lines] + [body]
        method = "POST"
    elif operation == "update":
        properties = unleashed.config.actions["update_sales_order_line"].input_schema["properties"]["line"][
            "properties"
        ]
        body = _write_object(_merge(target, line_changes), properties)
        body["Guid"] = line_guid
        if body.get("OrderQuantity") is None:
            return ActionError(message="No write sent: the fetched line has no quantity to preserve.")
        if body.get("UnitPrice") is None or body.get("DiscountRate") is None:
            return ActionError(message="No write sent: fetched line lacks price or discount needed for preservation.")
        # PUT has a discounted-price companion. Never retain a stale provider value
        # or omit it while changing its price/rate inputs. The API requires the exact
        # product here; its monetary extension uses the documented 4dp rounding.
        body["DiscountedUnitPrice"] = float(Decimal(str(body["UnitPrice"])) * (1 - Decimal(str(body["DiscountRate"]))))
        derived_line = {
            "LineTotal",
            "LineTax",
            "DiscountedUnitPrice",
            "BCLineTotal",
            "BCLineTax",
            "BCUnitPrice",
            "UnitCost",
            "AverageLandedPriceAtTimeOfSale",
            "Volume",
            "Weight",
        }
        expected_lines = [
            {**{k: v for k, v in _business_value(line).items() if k not in derived_line}, **line_changes}
            if _guid_key(line.get("Guid")) == line_guid
            else _business_value(line)
            for line in lines
        ]
        expected_target = next(line for line in expected_lines if _guid_key(line.get("Guid")) == line_guid)
        if "DiscountedUnitPrice" in target:
            expected_target["DiscountedUnitPrice"] = body["DiscountedUnitPrice"]
        if target.get("TaxRate") is not None:
            total = _line_total(body)
            expected_target.update(
                {
                    "LineTotal": float(total),
                    "LineTax": float(_money(total * Decimal(str(target["TaxRate"])))),
                }
            )
        method = "PUT"
        path += f"/{line_guid}"
    else:
        body = None
        expected_lines = [_business_value(line) for line in lines if _guid_key(line.get("Guid")) != line_guid]
        method = "DELETE"
        path += f"/{line_guid}"
    result = await _request(context, path, method=method, body=body, params=params)
    if isinstance(result, ActionError):
        return result
    # Totals, weight and stock allocation can legitimately follow the line mutation.
    derived = {
        "SubTotal",
        "TaxTotal",
        "Total",
        "BCSubTotal",
        "BCTaxTotal",
        "BCTotal",
        "TotalVolume",
        "TotalWeight",
        "AllocateProduct",
    }
    expected_changes = {"SalesOrderLines": expected_lines}
    if operation == "update" and all("LineTotal" in line and "LineTax" in line for line in expected_lines):
        subtotal = sum((_money(line["LineTotal"]) for line in expected_lines), Decimal(0))
        tax = sum((_money(line["LineTax"]) for line in expected_lines), Decimal(0))
        expected_changes.update({"SubTotal": float(subtotal), "TaxTotal": float(tax), "Total": float(subtotal + tax)})
    return await _verify_write(
        context,
        "SalesOrders",
        guid,
        "order",
        result,
        expected_changes,
        current,
        derived,
        {"serialBatch": True},
        added_line=body if operation == "add" else None,
    )


@unleashed.action("add_sales_order_line")
class AddSalesOrderLineAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        return await _edit_order_line(
            context,
            inputs["order_guid"],
            "add",
            line_changes=inputs["line"],
            serial_batch=inputs.get("serial_batch", False),
        )


@unleashed.action("update_sales_order_line")
class UpdateSalesOrderLineAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        return await _edit_order_line(
            context, inputs["order_guid"], "update", line_guid=inputs["line_guid"], line_changes=inputs["line"]
        )


@unleashed.action("remove_sales_order_line")
class RemoveSalesOrderLineAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        return await _edit_order_line(context, inputs["order_guid"], "remove", line_guid=inputs["line_guid"])


@unleashed.action("complete_sales_order")
class CompleteSalesOrderAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        guid = _guid(inputs["order_guid"])
        current = await _open_order(context, guid)
        if isinstance(current, ActionError):
            return current
        result = await _request(context, f"/SalesOrders/{guid}/Complete", method="POST")
        if isinstance(result, ActionError):
            return result
        # Protect the whole order except explicit completion companions, rather than
        # ignoring every business field outside a small identity subset.
        protected = _business_value(current)
        for line in protected.get("SalesOrderLines", []):
            for field in ("AverageLandedPriceAtTimeOfSale", "UnitCost", "SerialNumbers", "BatchNumbers"):
                line.pop(field, None)
        allowed = {
            "CompletedDate",
            "PaymentDueDate",
            "ReceivedDate",
            "AllocateProduct",
            "InvoiceNumber",
            "ShipmentNumber",
            "Invoices",
            "Shipments",
        }
        verified = await _verify_write(
            context,
            "SalesOrders",
            guid,
            "order",
            result,
            {"OrderStatus": "Completed", "SalesOrderLines": protected.get("SalesOrderLines", [])},
            protected,
            allowed,
        )
        if isinstance(verified, ActionError):
            return verified
        order = verified.data["order"]
        effects = await _completion_effects(context, order)
        effects["changed_workflow_fields"] = {
            field: {"before": current.get(field), "after": order.get(field)}
            for field in allowed
            if current.get(field) != order.get(field)
        }
        effects["line_cost_changes"] = [
            {"line_guid": line.get("Guid"), "field": field, "before": old.get(field), "after": line.get(field)}
            for line in order.get("SalesOrderLines", [])
            for old in current.get("SalesOrderLines", [])
            if _guid_key(old.get("Guid")) == _guid_key(line.get("Guid"))
            for field in ("AverageLandedPriceAtTimeOfSale", "UnitCost")
            if old.get(field) != line.get(field)
        ]
        verified.data["completion_effects"] = effects
        return verified


async def _completion_effects(context: ExecutionContext, order: dict[str, Any]) -> dict[str, Any]:
    """Surface provider document dates without shifting dates or repeating completion."""
    effects: dict[str, Any] = {
        "status": "observed",
        "shipments": [],
        "invoices": [],
        "warnings": [],
        "date_policy": (
            "Dates below preserve provider values. Calendar comparisons use the API's UTC representation; "
            "account settings, including Sales Date Refactor, can change date semantics. Completion does "
            "not accept invoice/dispatch dates here. Different dates require review in Unleashed, "
            "not an automatic day adjustment."
        ),
        "external_accounting_status": "not_verified",
    }
    if not order.get("OrderNumber"):
        effects["status"] = "unverified"
        effects["warnings"].append("Saved order has no OrderNumber for related-document retrieval.")
        return effects
    order_date = _calendar_date(order.get("OrderDate"))
    for resource, key, date_fields in (
        ("SalesShipments", "shipments", ("DispatchDate",)),
        ("Invoices", "invoices", ("InvoiceDate", "DueDate")),
    ):
        records = await _list(context, resource, {"orderNumber": order["OrderNumber"]}, page=1, page_size=200)
        if isinstance(records, ActionError):
            effects["status"] = "unverified"
            effects["warnings"].append(f"Could not retrieve {resource} after accepted completion: {records.message}")
            continue
        if records.data["has_more"] or not records.data["items"]:
            effects["status"] = "unverified"
            effects["warnings"].append(
                f"{resource} evidence is incomplete or empty; retrieve related documents separately."
            )
        for document in records.data["items"]:
            if document.get("OrderNumber") != order["OrderNumber"]:
                effects["status"] = "unverified"
                effects["warnings"].append(f"Excluded {resource} record whose OrderNumber did not match.")
                continue
            summary = {
                field: document.get(field)
                for field in (
                    "Guid",
                    "OrderNumber",
                    "ShipmentNumber",
                    "InvoiceNumber",
                    "ShipmentStatus",
                    "InvoiceStatus",
                    *date_fields,
                )
                if field in document
            }
            summary["calendar_dates"] = {field: _calendar_date(document.get(field)) for field in date_fields}
            effects[key].append(summary)
            for field, date in summary["calendar_dates"].items():
                if date is None:
                    effects["status"] = "unverified"
                    effects["warnings"].append(f"{resource} {field} was absent or not interpretable.")
                elif order_date and date != order_date:
                    if effects["status"] == "observed":
                        effects["status"] = "review_required"
                    effects["warnings"].append(
                        f"{resource} {field} calendar date {date} differs from OrderDate {order_date}; "
                        "provider business-date defaults are not independently verified."
                    )
    return effects


def _calendar_date(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        return _iso_date(value)[:10]
    except (ValueError, TypeError, OverflowError, OSError):
        return None


@unleashed.action("list_sales_shipments")
class ListSalesShipmentsAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        return await _list(
            context,
            "SalesShipments",
            {
                "orderNumber": inputs.get("order_number"),
                "shipmentStatus": inputs.get("shipment_status"),
                "warehouseCode": inputs.get("warehouse_code"),
                "startDate": inputs.get("start_date"),
                "endDate": inputs.get("end_date"),
                "modifiedSince": inputs.get("modified_since"),
                "serialBatch": inputs.get("serial_batch"),
                "orderBy": inputs.get("order_by"),
                "sort": inputs.get("sort"),
            },
            page=inputs.get("page", 1),
            page_size=inputs.get("page_size", 200),
        )


@unleashed.action("get_sales_shipment")
class GetSalesShipmentAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        data = await _request(
            context, f"/SalesShipments/{_guid(inputs['shipment_guid'])}", params={"serialBatch": True}
        )
        return data if isinstance(data, ActionError) else ActionResult(data={"shipment": data})


def _shipment_body(current: dict[str, Any], changes: dict[str, Any]) -> dict[str, Any]:
    properties = copy.deepcopy(
        unleashed.config.actions["create_sales_shipment"].input_schema["properties"]["shipment"]["properties"]
    )
    properties["SalesShipmentLines"] = unleashed.config.actions["update_sales_shipment"].input_schema["properties"][
        "shipment"
    ]["properties"]["SalesShipmentLines"]
    body = _write_object(_merge(current, changes), properties)
    body.pop("OrderNumber", None)
    if body.get("DispatchDate"):
        body["DispatchDate"] = _iso_date(body["DispatchDate"])[:10]
    for line in body.get("SalesShipmentLines", []):
        for batch in line.get("BatchNumbers", []):
            if batch.get("ExpiryDate"):
                batch["ExpiryDate"] = _iso_date(batch["ExpiryDate"])[:10]
    return body


def _validate_shipment(body: dict[str, Any], *, creating: bool = False) -> None:
    if body.get("DispatchDate"):
        try:
            datetime.strptime(body["DispatchDate"], "%Y-%m-%d")
        except (ValueError, TypeError) as exc:
            raise ValueError("DispatchDate must be a valid calendar date in YYYY-MM-DD format.") from exc
    lines = body.get("SalesShipmentLines", [])
    if not lines:
        raise ValueError("At least one shipment line is required.")
    identities = [_guid_key(line["Guid"]) for line in lines if line.get("Guid")]
    if len(identities) != len(set(identities)):
        raise ValueError("Shipment line GUIDs must be unique.")
    for line in lines:
        if not line.get("Product", {}).get("ProductCode") or line.get("ShipmentQty", 0) <= 0:
            raise ValueError("Each shipment line needs a product code and positive quantity.")
        for serial in line.get("SerialNumbers", []):
            if not (serial.get("Identifier") or serial.get("Guid")):
                raise ValueError("A serial identifier or GUID is required.")
            if creating and not serial.get("Identifier"):
                raise ValueError("Shipment creation requires serial identifiers.")
        for batch in line.get("BatchNumbers", []):
            if not (batch.get("Number") or batch.get("Guid")) or batch.get("Quantity", 0) <= 0:
                raise ValueError("A batch number or GUID and positive quantity are required.")


@unleashed.action("create_sales_shipment")
class CreateSalesShipmentAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        body = copy.deepcopy(inputs["shipment"])
        body.setdefault("Guid", str(uuid4()))
        try:
            _validate_shipment(body, creating=True)
        except ValueError as exc:
            return ActionError(message=f"No write sent: {exc}")
        tracking = any(line.get("SerialNumbers") or line.get("BatchNumbers") for line in body["SalesShipmentLines"])
        if tracking and not inputs.get("serial_batch"):
            return ActionError(message="No write sent: supplied tracking requires serial_batch=true.")
        # On POST line GUID is not writable. Let the provider assign it.
        for line in body["SalesShipmentLines"]:
            line.pop("Guid", None)
        result = await _request(
            context,
            "/SalesShipments",
            method="POST",
            body=body,
            params={"serialBatch": inputs.get("serial_batch", False)},
        )
        if isinstance(result, ActionError):
            return result
        return await _verify_write(
            context, "SalesShipments", body["Guid"], "shipment", result, body, params={"serialBatch": True}
        )


async def _update_shipment(
    context: ExecutionContext,
    shipment_guid: str,
    changes: dict[str, Any],
    *,
    dispatch: bool = False,
    serial_batch: bool = False,
) -> ActionResult | ActionError:
    guid = _guid(shipment_guid)
    current = await _request(context, f"/SalesShipments/{guid}", params={"serialBatch": True})
    if isinstance(current, ActionError):
        return current
    status = current.get("ShipmentStatus", "").lower()
    if status not in {"parked", "placed", "picking", "picked", "packed", "dispatched"}:
        return ActionError(message="No write sent: unknown or non-editable shipment status.")
    changes = copy.deepcopy(changes)
    if dispatch:
        if status == "dispatched":
            return ActionError(message="No write sent: this shipment is already dispatched; retrieve it instead.")
    elif status == "dispatched" and set(changes) - {"Comments", "TrackingNumber", "ShippingCompany"}:
        return ActionError(
            message=(
                "No write sent: dispatched shipments permit only comments, tracking number and shipping company edits."
            )
        )
    if "SalesShipmentLines" in changes:
        supplied_tracking = any(
            line.get("SerialNumbers") or line.get("BatchNumbers") for line in changes["SalesShipmentLines"]
        )
        if supplied_tracking and not serial_batch:
            return ActionError(message="No write sent: supplied tracking requires serial_batch=true.")
        old_guids = {_guid_key(line.get("Guid")) for line in current.get("SalesShipmentLines", [])}
        for line in changes["SalesShipmentLines"]:
            if line.get("Guid") and _guid_key(line["Guid"]) not in old_guids:
                return ActionError(message="No write sent: a line GUID does not belong to this shipment.")
            # Do not silently recreate a retained line when the caller omitted its GUID.
            if not line.get("Guid") and any(
                old.get("SalesOrderLineNumber") == line.get("SalesOrderLineNumber")
                and old.get("Product", {}).get("ProductCode") == line.get("Product", {}).get("ProductCode")
                for old in current.get("SalesShipmentLines", [])
            ):
                return ActionError(message="No write sent: include existing Guid for every retained shipment line.")
    try:
        body = _shipment_body(current, changes)
        body["Guid"] = guid
        _validate_shipment(body)
    except ValueError as exc:
        return ActionError(message=f"No write sent: {exc}")
    # Always carry tracking through full PUT; GET-only cost/audit fields are excluded.
    params = {"serialBatch": True}
    result = await _request(context, f"/SalesShipments/{guid}", method="PUT", body=body, params=params)
    if isinstance(result, ActionError):
        return result
    expected = copy.deepcopy(changes)
    expected["SalesShipmentLines"] = body["SalesShipmentLines"]
    allowed = {"DispatchDate"} if dispatch else set()
    return await _verify_write(context, "SalesShipments", guid, "shipment", result, expected, current, allowed, params)


@unleashed.action("update_sales_shipment")
class UpdateSalesShipmentAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        return await _update_shipment(
            context, inputs["shipment_guid"], inputs["shipment"], serial_batch=inputs.get("serial_batch", False)
        )


@unleashed.action("dispatch_sales_shipment")
class DispatchSalesShipmentAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        changes = {"ShipmentStatus": "Dispatched", "DispatchDate": inputs["dispatch_date"]}
        carrier = inputs.get("shipping_company")
        tracking = inputs.get("tracking_number")
        if carrier is not None:
            changes["ShippingCompany"] = carrier
        if tracking is not None:
            changes["TrackingNumber"] = tracking
        return await _update_shipment(context, inputs["shipment_guid"], changes, dispatch=True)


@unleashed.action("list_customer_delivery_addresses")
class ListCustomerDeliveryAddressesAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        return await _list(
            context,
            "CustomerDeliveryAddresses",
            {"customerCode": inputs.get("customer_code"), "modifiedSince": inputs.get("modified_since")},
            page=inputs.get("page", 1),
            page_size=inputs.get("page_size", 200),
        )


@unleashed.action("list_customer_types")
class ListCustomerTypesAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        return await _list(
            context, "CustomerTypes", {}, page=inputs.get("page", 1), page_size=inputs.get("page_size", 200)
        )


@unleashed.action("list_sell_price_tiers")
class ListSellPriceTiersAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        return await _list(context, "SellPriceTiers", {})


@unleashed.action("list_delivery_methods")
class ListDeliveryMethodsAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        return await _list(
            context,
            "DeliveryMethods",
            {"name": inputs.get("name"), "modifiedSince": inputs.get("modified_since")},
            page=inputs.get("page", 1),
            page_size=inputs.get("page_size", 200),
        )


@unleashed.action("list_shipping_companies")
class ListShippingCompaniesAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        return await _list(
            context,
            "ShippingCompanies",
            {"includeObsolete": inputs.get("include_obsolete")},
            page=inputs.get("page", 1),
            page_size=inputs.get("page_size", 200),
        )


@unleashed.action("list_salespersons")
class ListSalespersonsAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        return await _list(
            context, "Salespersons", {}, page=inputs.get("page", 1), page_size=inputs.get("page_size", 200)
        )


@unleashed.action("list_sales_order_groups")
class ListSalesOrderGroupsAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        return await _list(
            context, "SalesOrderGroups", {}, page=inputs.get("page", 1), page_size=inputs.get("page_size", 200)
        )


@unleashed.action("list_sales_invoices")
class ListSalesInvoicesAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        return await _list(
            context,
            "Invoices",
            {
                "customerCode": inputs.get("customer_code"),
                "startDate": inputs.get("start_date"),
                "endDate": inputs.get("end_date"),
                "modifiedSince": inputs.get("modified_since"),
                "orderNumber": inputs.get("order_number"),
                "invoiceNumber": inputs.get("invoice_number"),
                "invoiceStatus": inputs.get("invoice_status"),
                "paymentReceived": inputs.get("payment_received"),
                "serialBatch": inputs.get("serial_batch"),
            },
            page=inputs.get("page", 1),
            page_size=inputs.get("page_size", 200),
        )


@unleashed.action("list_sales_quotes")
class ListSalesQuotesAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        return await _list(
            context,
            "SalesQuotes",
            {
                "customerCode": inputs.get("customer_code"),
                "startDate": inputs.get("start_date"),
                "endDate": inputs.get("end_date"),
                "modifiedSince": inputs.get("modified_since"),
                "quoteNumber": inputs.get("quote_number"),
                "quoteStatus": inputs.get("quote_status"),
                "sourceId": inputs.get("source_id"),
            },
            page=inputs.get("page", 1),
            page_size=inputs.get("page_size", 200),
        )


@unleashed.action("get_sales_invoice")
class GetSalesInvoiceAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        return await _get(context, "Invoices", inputs["invoice_guid"], "invoice")


@unleashed.action("get_sales_quote")
class GetSalesQuoteAction(ActionHandler):
    async def execute(self, inputs: dict[str, Any], context: ExecutionContext) -> ActionResult | ActionError:
        return await _get(context, "SalesQuotes", inputs["quote_guid"], "quote")
