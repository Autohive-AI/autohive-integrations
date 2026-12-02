"""Synthetic regression cases for pricing, pagination and companion-field verification."""

import copy
import json
from pathlib import Path

import pytest
from autohive_integrations_sdk import FetchResponse, HTTPError, ResultType

from unleashed.unleashed import unleashed

pytestmark = pytest.mark.unit
GUID = "00000000-0000-4000-8000-000000000101"
CONTACT = "00000000-0000-4000-8000-000000000102"
OTHER = "00000000-0000-4000-8000-000000000103"
TYPE = "00000000-0000-4000-8000-000000000104"
CUSTOMER = {"Guid": GUID, "CustomerCode": "EXAMPLE", "CustomerName": "Example", "Notes": "Keep"}
ORDER = {
    "Guid": GUID,
    "Customer": {"CustomerCode": "EXAMPLE"},
    "Currency": {"CurrencyCode": "NZD"},
    "Warehouse": {"WarehouseCode": "MAIN"},
    "Tax": {"TaxRate": 0.15},
    "TaxRate": 0.15,
    "ExchangeRate": 1,
    "OrderStatus": "Parked",
    "OrderDate": "2024-12-01",
    "RequiredDate": "2024-12-05",
    "SalesOrderLines": [
        {
            "LineNumber": 1,
            "Product": {"ProductCode": "WIDGET"},
            "OrderQuantity": 10,
            "UnitPrice": 1.0005,
            "DiscountRate": 0.01,
            "TaxRate": 0.15,
        }
    ],
}


def ok(value):
    return FetchResponse(200, {}, copy.deepcopy(value))


@pytest.mark.parametrize("explicit", [False, True])
async def test_four_decimal_discount_rounding_then_quantity_accepts_provider_totals(mock_context, explicit):
    order = copy.deepcopy(ORDER)
    saved = copy.deepcopy(order)
    saved["SalesOrderLines"][0].update({"LineTotal": 9.91, "LineTax": 1.49})
    saved.update({"SubTotal": 9.91, "TaxTotal": 1.49, "Total": 11.40})
    if explicit:
        order = copy.deepcopy(saved)
    mock_context.fetch.side_effect = [ok(saved), ok(saved)]
    result = await unleashed.execute_action("create_sales_order", {"order": order}, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data["verification"]["status"] == "verified"
    body = mock_context.fetch.call_args_list[0].kwargs["json"]
    assert body["SalesOrderLines"][0]["UnitPrice"] == 1.0005
    assert body["SalesOrderLines"][0]["LineTotal"] == 9.91
    assert body["Total"] == 11.40


async def test_unrounded_discount_extension_is_rejected_before_write(mock_context):
    order = copy.deepcopy(ORDER)
    order["SalesOrderLines"][0].update({"LineTotal": 9.90, "LineTax": 1.49})
    result = await unleashed.execute_action("create_sales_order", {"order": order}, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    assert "9.91" in result.result.message
    mock_context.fetch.assert_not_awaited()


@pytest.mark.parametrize(
    "count,metadata,expected",
    [
        (2, None, True),
        (2, {}, True),
        (2, {"PageNumber": 2}, True),
        (1, None, False),
        (0, {}, False),
        (2, {"PageNumber": 2, "NumberOfPages": 2}, False),
        (1, {"PageNumber": 2, "NumberOfPages": 3}, True),
    ],
)
async def test_page_completion_uses_metadata_or_full_page_fallback(mock_context, count, metadata, expected):
    data = {"Items": [{"CustomerCode": str(i)} for i in range(count)]}
    if metadata is not None:
        data["Pagination"] = metadata
    mock_context.fetch.return_value = ok(data)
    result = await unleashed.execute_action("list_customers", {"page": 2, "page_size": 2}, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data["has_more"] is expected
    assert result.result.data["pagination"] == (metadata or {})


async def test_unpaginated_endpoint_never_uses_full_page_fallback(mock_context):
    mock_context.fetch.return_value = ok({"Items": [{"CurrencyCode": str(i)} for i in range(200)]})
    result = await unleashed.execute_action("list_currencies", {}, mock_context)
    assert result.result.data["has_more"] is False


def contact_customer():
    return {
        **CUSTOMER,
        "Email": "old@example.com",
        "ContactFirstName": "Example",
        "ContactLastName": "Person",
        "Contacts": [
            {
                "Guid": CONTACT,
                "IsDefault": True,
                "EmailAddress": "old@example.com",
                "FirstName": "Example",
                "LastName": "Person",
                "Notes": "Keep primary",
            },
            {"Guid": OTHER, "IsDefault": False, "EmailAddress": "other@example.com", "Notes": "Keep other"},
        ],
    }


@pytest.mark.parametrize("problem", [None, "primary_email", "secondary", "primary_notes"])
async def test_primary_contact_companion_is_checked_without_ignoring_other_changes(mock_context, problem):
    before = contact_customer()
    after = copy.deepcopy(before)
    after["Email"] = "new@example.com"
    after["Contacts"][0]["EmailAddress"] = "new@example.com"
    if problem == "primary_email":
        after["Contacts"][0]["EmailAddress"] = "wrong@example.com"
    elif problem == "secondary":
        after["Contacts"][1]["Notes"] = "Unexpected"
    elif problem == "primary_notes":
        after["Contacts"][0]["Notes"] = "Unexpected"
    mock_context.fetch.side_effect = [ok(before), ok(after), ok(after)]
    result = await unleashed.execute_action(
        "update_customer", {"customer_guid": GUID, "customer": {"Email": "new@example.com"}}, mock_context
    )
    verification = result.result.data["verification"]
    assert verification["status"] == ("verified" if problem is None else "mismatch")
    assert verification["requested_fields_not_saved"] == ([] if problem is None else ["Contacts"])


async def test_creating_first_primary_contact_is_verified(mock_context):
    before = {**CUSTOMER, "Contacts": []}
    after = {
        **before,
        "Email": "new@example.com",
        "Contacts": [{"Guid": CONTACT, "IsDefault": True, "EmailAddress": "new@example.com"}],
    }
    mock_context.fetch.side_effect = [ok(before), ok({"Items": []}), ok(after), ok(after)]
    result = await unleashed.execute_action(
        "update_customer", {"customer_guid": GUID, "customer": {"Email": "new@example.com"}}, mock_context
    )
    assert result.result.data["verification"]["status"] == "verified"


@pytest.mark.parametrize(
    "source,value,companion,expected,resource,record",
    [
        (
            "CustomerType",
            "Wholesale",
            "CustomerTypeGuid",
            TYPE,
            "CustomerTypes",
            {"Guid": TYPE, "TypeName": "Wholesale"},
        ),
        (
            "CustomerTypeGuid",
            TYPE,
            "CustomerType",
            "Wholesale",
            "CustomerTypes",
            {"Guid": TYPE, "TypeName": "Wholesale"},
        ),
        ("TaxCode", "GST", "TaxRate", 0.15, "Taxes", {"TaxCode": "GST", "TaxRate": 0.15}),
        ("TaxRate", 0.15, "TaxCode", "GST", "Taxes", {"TaxCode": "GST", "TaxRate": 0.15}),
    ],
)
@pytest.mark.parametrize("wrong", [False, True])
async def test_reference_pair_uses_authoritative_config(
    mock_context, source, value, companion, expected, resource, record, wrong
):
    before = {**CUSTOMER, "CustomerType": "Old", "CustomerTypeGuid": OTHER, "TaxCode": "OLD", "TaxRate": 0.1}
    after = {**before, source: value, companion: expected}
    if wrong:
        after[companion] = before[companion]
    mock_context.fetch.side_effect = [ok(before), ok(after), ok(after), ok({"Items": [record]})]
    result = await unleashed.execute_action(
        "update_customer", {"customer_guid": GUID, "customer": {source: value}}, mock_context
    )
    assert result.type == ResultType.ACTION
    verification = result.result.data["verification"]
    assert verification["status"] == ("mismatch" if wrong else "verified")
    assert verification["requested_fields_not_saved"] == ([companion] if wrong else [])
    assert f"/{resource}/1" in mock_context.fetch.call_args.args[0]


async def test_reference_lookup_failure_keeps_accepted_write_unverified(mock_context):
    before = {**CUSTOMER, "CustomerType": "Old", "CustomerTypeGuid": OTHER}
    after = {**before, "CustomerType": "Wholesale", "CustomerTypeGuid": TYPE}
    mock_context.fetch.side_effect = [ok(before), ok(after), ok(after), HTTPError(503, "Unavailable")]
    result = await unleashed.execute_action(
        "update_customer", {"customer_guid": GUID, "customer": {"CustomerType": "Wholesale"}}, mock_context
    )
    assert result.type == ResultType.ACTION
    assert result.result.data["verification"]["status"] == "unverified"
    assert result.result.data["verification"]["write_status"] == "accepted"
    assert len([c for c in mock_context.fetch.call_args_list if c.kwargs["method"] != "GET"]) == 1


@pytest.mark.parametrize("clear", [None, ""])
async def test_normalized_contact_clear_verifies_saved_null(mock_context, clear):
    before = {**ORDER, "DeliveryContact": {"Guid": CONTACT}}
    after = {**before, "DeliveryContact": None}
    mock_context.fetch.side_effect = [ok(before), ok(after), ok(after)]
    result = await unleashed.execute_action(
        "update_sales_order", {"order_guid": GUID, "order": {"DeliveryContact": {"Guid": clear}}}, mock_context
    )
    assert result.result.data["verification"]["status"] == "verified"
    assert mock_context.fetch.call_args_list[1].kwargs["json"]["DeliveryContact"] == {"Guid": None}


def test_guid_descriptions_identify_actual_resources():
    actions = json.loads(Path(__file__).parents[1].joinpath("config.json").read_text())["actions"]
    for action, field, resource in [
        ("get_sales_invoice", "invoice_guid", "invoice"),
        ("get_sales_quote", "quote_guid", "quote"),
        ("get_sales_shipment", "shipment_guid", "shipment"),
        ("update_sales_order_line", "line_guid", "order line"),
    ]:
        assert resource in actions[action]["input_schema"]["properties"][field]["description"].lower()


@pytest.mark.parametrize("problem", [None, "wrong_city", "lookup_failed", "partial_source"])
async def test_default_contact_address_is_verified_against_customer_source(mock_context, problem):
    before = {
        **copy.deepcopy(ORDER),
        "Customer": {"Guid": GUID, "CustomerCode": "EXAMPLE"},
        "DeliveryContact": {"Guid": OTHER},
        "DeliveryCity": "Old city",
    }
    address = {
        "AddressName": "Dispatch",
        "StreetAddress": "1 Example Road",
        "StreetAddress2": "",
        "Suburb": "Example suburb",
        "City": "Example city",
        "Region": "Example region",
        "Country": "Example country",
        "PostalCode": "0000",
    }
    mapping = {
        "DeliveryName": "AddressName",
        "DeliveryStreetAddress": "StreetAddress",
        "DeliveryStreetAddress2": "StreetAddress2",
        "DeliverySuburb": "Suburb",
        "DeliveryCity": "City",
        "DeliveryRegion": "Region",
        "DeliveryCountry": "Country",
        "DeliveryPostCode": "PostalCode",
    }
    after = {**before, "DeliveryContact": {"Guid": CONTACT}, **{k: address[v] for k, v in mapping.items()}}
    if problem == "wrong_city":
        after["DeliveryCity"] = "Wrong city"
    if problem == "partial_source":
        address.pop("PostalCode")
    contacts = {"Items": [{"Guid": CONTACT, "DeliveryAddress": "Dispatch"}]}
    responses = [ok(before), ok(after), ok(after)]
    responses += (
        [HTTPError(503, "Unavailable")] if problem == "lookup_failed" else [ok(contacts), ok({"Addresses": [address]})]
    )
    mock_context.fetch.side_effect = responses
    result = await unleashed.execute_action(
        "update_sales_order",
        {
            "order_guid": GUID,
            "order": {
                "DeliveryContact": {"Guid": CONTACT, "UseDefaultDeliveryAddress": True},
                "DeliveryCity": "Explicit field ignored by the documented default-address instruction",
            },
        },
        mock_context,
    )
    assert result.type == ResultType.ACTION
    expected = "verified" if problem is None else "mismatch" if problem == "wrong_city" else "unverified"
    assert result.result.data["verification"]["status"] == expected
    if problem == "wrong_city":
        assert "DeliveryCity" in result.result.data["verification"]["requested_fields_not_saved"]
    assert len([c for c in mock_context.fetch.call_args_list if c.kwargs["method"] != "GET"]) == 1
