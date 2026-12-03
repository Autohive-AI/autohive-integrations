"""Verification follows write-only address semantics and case-insensitive GUID identity."""

import copy

import pytest
from autohive_integrations_sdk import FetchResponse, ResultType

from unleashed.unleashed import unleashed

pytestmark = pytest.mark.unit
GUID = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
CONTACT = "bbbbbbbb-cccc-4ddd-8eee-ffffffffffff"
LINE = "cccccccc-dddd-4eee-8fff-aaaaaaaaaaaa"
OTHER = "dddddddd-eeee-4fff-8aaa-bbbbbbbbbbbb"
ORDER = {
    "Guid": GUID,
    "OrderDate": "2024-12-01",
    "RequiredDate": "2024-12-05",
    "OrderStatus": "Parked",
    "Customer": {"CustomerCode": "EXAMPLE"},
    "Currency": {"CurrencyCode": "NZD"},
    "ExchangeRate": 1,
    "Warehouse": {"WarehouseCode": "MAIN"},
    "Tax": {"TaxRate": 0.15},
    "TaxRate": 0.15,
    "DeliveryCity": "Original city",
    "DeliveryInstruction": "Original instruction",
    "Comments": "Original comments",
    "SubTotal": 10,
    "TaxTotal": 1.5,
    "Total": 11.5,
    "SalesOrderLines": [
        {
            "Guid": LINE,
            "LineNumber": 1,
            "Product": {"ProductCode": "WIDGET"},
            "OrderQuantity": 1,
            "UnitPrice": 10,
            "DiscountRate": 0,
            "TaxRate": 0.15,
            "LineTotal": 10,
            "LineTax": 1.5,
        }
    ],
}


def ok(data):
    return FetchResponse(200, {}, copy.deepcopy(data))


@pytest.mark.parametrize("action", ["create_sales_order", "update_sales_order"])
@pytest.mark.parametrize("use_default", [False, True])
async def test_write_only_address_instruction_is_not_a_missing_saved_field(mock_context, action, use_default):
    changes = {
        "DeliveryContact": {"Guid": CONTACT.upper(), "UseDefaultDeliveryAddress": use_default},
        "DeliveryCity": "Explicit city",
        "DeliveryInstruction": "Leave at reception",
    }
    after = {
        **copy.deepcopy(ORDER),
        **changes,
        "DeliveryContact": {"Guid": CONTACT, "FirstName": "Example"},
        "DeliveryCity": "Contact city" if use_default else "Explicit city",
    }
    if action == "create_sales_order":
        inputs = {"order": {**copy.deepcopy(ORDER), **changes}}
        mock_context.fetch.side_effect = [ok(after), ok(after)]
    else:
        inputs = {"order_guid": GUID, "order": changes}
        mock_context.fetch.side_effect = [ok(ORDER), ok(after), ok(after)]
    original = copy.deepcopy(inputs)
    result = await unleashed.execute_action(action, inputs, mock_context)
    assert result.type == ResultType.ACTION
    verification = result.result.data["verification"]
    assert verification["status"] == ("unverified" if use_default else "verified")
    assert verification["requested_fields_not_saved"] == []
    assert verification["unexpected_business_changes"] == []
    assert result.result.data["order"] == after
    if use_default:
        assert "default delivery-address selection" in verification["message"]
        assert "do not repeat" in verification["message"]
    writes = [call for call in mock_context.fetch.call_args_list if call.kwargs["method"] != "GET"]
    assert len(writes) == 1
    assert writes[0].kwargs["json"]["DeliveryContact"]["UseDefaultDeliveryAddress"] is use_default
    assert inputs == original


@pytest.mark.parametrize("problem", ["contact", "instruction", "comments", "date"])
async def test_default_address_selection_does_not_hide_other_mismatches(mock_context, problem):
    changes = {
        "DeliveryContact": {"Guid": CONTACT, "UseDefaultDeliveryAddress": True},
        "DeliveryInstruction": "Leave at reception",
    }
    after = {**ORDER, **changes, "DeliveryContact": {"Guid": CONTACT}, "DeliveryCity": "Contact city"}
    field = {
        "contact": "DeliveryContact",
        "instruction": "DeliveryInstruction",
        "comments": "Comments",
        "date": "RequiredDate",
    }[problem]
    after[field] = {"Guid": OTHER} if problem == "contact" else "Wrong value"
    mock_context.fetch.side_effect = [ok(ORDER), ok(after), ok(after)]
    result = await unleashed.execute_action("update_sales_order", {"order_guid": GUID, "order": changes}, mock_context)
    assert result.type == ResultType.ACTION
    verification = result.result.data["verification"]
    assert verification["status"] == "mismatch"
    assert field in verification["requested_fields_not_saved"] + verification["unexpected_business_changes"]


@pytest.mark.parametrize("wrong_guid", [False, True])
async def test_customer_create_compares_guid_identity_not_letter_case(mock_context, wrong_guid):
    customer = {
        "Guid": GUID.upper(),
        "CustomerCode": "EXAMPLE",
        "CustomerName": "Example",
        "Currency": {"Guid": CONTACT.upper()},
        "CustomerTypeGuid": OTHER.upper(),
    }
    saved = {**customer, "Guid": GUID, "Currency": {"Guid": CONTACT}, "CustomerTypeGuid": OTHER}
    if wrong_guid:
        saved["Guid"] = LINE
    mock_context.fetch.side_effect = [ok(saved), ok(saved)]
    result = await unleashed.execute_action("create_customer", {"customer": customer}, mock_context)
    assert result.type == ResultType.ACTION
    verification = result.result.data["verification"]
    assert verification["status"] == ("mismatch" if wrong_guid else "verified")
    assert verification["requested_fields_not_saved"] == (["Guid"] if wrong_guid else [])
    assert customer["Guid"] == GUID.upper()
    assert result.result.data["customer"]["Guid"] == saved["Guid"]


@pytest.mark.parametrize("changed_code", [False, True])
async def test_preservation_normalizes_only_guid_fields(mock_context, changed_code):
    before = {
        "Guid": GUID.upper(),
        "CustomerCode": "EXAMPLE",
        "CustomerName": "Example",
        "Currency": {"Guid": CONTACT.upper(), "CurrencyCode": "NZD"},
        "CustomerTypeGuid": OTHER.upper(),
    }
    after = {
        **before,
        "Guid": GUID,
        "Currency": {"Guid": CONTACT, "CurrencyCode": "NZD"},
        "CustomerTypeGuid": OTHER,
        "Notes": "Changed",
    }
    if changed_code:
        after["CustomerCode"] = "example"
    mock_context.fetch.side_effect = [ok(before), ok(after), ok(after)]
    result = await unleashed.execute_action(
        "update_customer", {"customer_guid": GUID, "customer": {"Notes": "Changed"}}, mock_context
    )
    assert result.type == ResultType.ACTION
    verification = result.result.data["verification"]
    assert verification["status"] == ("mismatch" if changed_code else "verified")
    assert verification["unexpected_business_changes"] == (["CustomerCode"] if changed_code else [])


@pytest.mark.parametrize("operation", ["add", "update", "remove"])
async def test_line_lookups_and_verification_ignore_guid_case(mock_context, operation):
    before = copy.deepcopy(ORDER)
    before["SalesOrderLines"][0]["Guid"] = LINE.upper()
    before["SalesOrderLines"].append({**before["SalesOrderLines"][0], "Guid": OTHER, "LineNumber": 2})
    after = copy.deepcopy(before)
    after["SalesOrderLines"][0]["Guid"] = LINE
    after["SalesOrderLines"][1]["Guid"] = OTHER.upper()
    inputs = {"order_guid": GUID.upper()}
    if operation == "add":
        inputs["line"] = {"Product": {"ProductCode": "WIDGET"}, "OrderQuantity": 1, "UnitPrice": 10}
        after["SalesOrderLines"].append({**inputs["line"], "Guid": CONTACT, "LineNumber": 3})
    else:
        inputs["line_guid"] = LINE
        if operation == "remove":
            after["SalesOrderLines"].pop(0)
        else:
            inputs["line"] = {"Comments": "Changed"}
            after["SalesOrderLines"][0]["Comments"] = "Changed"
            after.update(SubTotal=20, TaxTotal=3, Total=23)
    after["SalesOrderLines"].reverse()
    mock_context.fetch.side_effect = [ok(before), ok({}), ok(after)]
    result = await unleashed.execute_action(operation + "_sales_order_line", inputs, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data["verification"]["status"] == "verified"


async def test_existing_line_guid_cannot_be_added_again_with_different_case(mock_context):
    mock_context.fetch.return_value = ok(ORDER)
    result = await unleashed.execute_action(
        "add_sales_order_line",
        {
            "order_guid": GUID,
            "line": {"Guid": LINE.upper(), "Product": {"ProductCode": "WIDGET"}, "OrderQuantity": 1, "UnitPrice": 10},
        },
        mock_context,
    )
    assert result.type == ResultType.ACTION_ERROR
    assert "already exists" in result.result.message
    mock_context.fetch.assert_awaited_once()


@pytest.mark.parametrize("duplicate", [False, True])
async def test_shipment_line_identity_is_case_insensitive_including_duplicate_guard(mock_context, duplicate):
    line = {"Guid": LINE, "Product": {"ProductCode": "WIDGET"}, "SalesOrderLineNumber": 1, "ShipmentQty": 1}
    before = {"Guid": GUID, "ShipmentStatus": "Parked", "SalesShipmentLines": [line]}
    lines = [{**line, "Guid": LINE.upper()}]
    if duplicate:
        lines.append(line)
    mock_context.fetch.side_effect = [ok(before), ok(before), ok(before)]
    result = await unleashed.execute_action(
        "update_sales_shipment", {"shipment_guid": GUID, "shipment": {"SalesShipmentLines": lines}}, mock_context
    )
    if duplicate:
        assert result.type == ResultType.ACTION_ERROR
        assert "must be unique" in result.result.message
        mock_context.fetch.assert_awaited_once()
    else:
        assert result.type == ResultType.ACTION
        assert result.result.data["verification"]["status"] == "verified"
