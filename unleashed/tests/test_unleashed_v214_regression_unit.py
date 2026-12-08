"""Provider contract regressions for discount, contacts, pagination and completion evidence."""

import copy
from urllib.parse import urlsplit

import pytest
from autohive_integrations_sdk import FetchResponse, HTTPError, ResultType

from unleashed.unleashed import unleashed

pytestmark = pytest.mark.unit
GUID = "00000000-0000-4000-8000-000000000201"
LINE = "00000000-0000-4000-8000-000000000202"
OTHER = "00000000-0000-4000-8000-000000000203"
CONTACT = "00000000-0000-4000-8000-000000000204"


def ok(data):
    return FetchResponse(200, {}, copy.deepcopy(data))


def writes(context):
    return [call for call in context.fetch.call_args_list if call.kwargs["method"] != "GET"]


def order():
    return {
        "Guid": GUID,
        "OrderNumber": "SO-EXAMPLE",
        "OrderStatus": "Parked",
        "OrderDate": "2024-12-03",
        "RequiredDate": "2024-12-05",
        "Comments": "Preserve",
        "Customer": {"Guid": OTHER},
        "Currency": {"CurrencyCode": "NZD"},
        "SubTotal": 20,
        "TaxTotal": 3,
        "Total": 23,
        "SalesOrderLines": [
            {
                "Guid": LINE,
                "Product": {"ProductCode": "WIDGET"},
                "OrderQuantity": 2,
                "UnitPrice": 10,
                "DiscountRate": 0,
                "DiscountedUnitPrice": 10,
                "TaxRate": 0.15,
                "LineTotal": 20,
                "LineTax": 3,
            }
        ],
    }


@pytest.mark.parametrize(
    "changes,discounted,total,tax",
    [
        ({"UnitPrice": 1.0005, "DiscountRate": 0.01, "OrderQuantity": 10}, 0.990495, 9.91, 1.49),
        ({"DiscountRate": 0.01}, 9.9, 19.8, 2.97),
        ({"UnitPrice": 12}, 12, 24, 3.6),
        ({"OrderQuantity": 3}, 10, 30, 4.5),
        ({"DiscountRate": 0}, 10, 20, 3),
    ],
)
async def test_line_put_has_consistent_discount_companion_and_money(mock_context, changes, discounted, total, tax):
    before = order()
    if changes == {"DiscountRate": 0}:
        before["SalesOrderLines"][0].update(DiscountRate=0.1, DiscountedUnitPrice=9, LineTotal=18, LineTax=2.7)
        before.update(SubTotal=18, TaxTotal=2.7, Total=20.7)
    after = copy.deepcopy(before)
    after["SalesOrderLines"][0].update(changes, DiscountedUnitPrice=discounted, LineTotal=total, LineTax=tax)
    after.update(SubTotal=total, TaxTotal=tax, Total=round(total + tax, 2))
    mock_context.fetch.side_effect = [ok(before), ok({}), ok(after)]
    result = await unleashed.execute_action(
        "update_sales_order_line", {"order_guid": GUID, "line_guid": LINE, "line": changes}, mock_context
    )
    assert result.result.data["verification"]["status"] == "verified"
    body = writes(mock_context)[0].kwargs["json"]
    assert body["DiscountedUnitPrice"] == discounted
    assert body["DiscountRate"] == changes.get("DiscountRate", before["SalesOrderLines"][0]["DiscountRate"])
    assert "Product" not in body and "LineTotal" not in body
    assert len(writes(mock_context)) == 1


@pytest.mark.parametrize("problem", ["lost_discount", "wrong_line_tax", "wrong_order_total"])
async def test_wrong_saved_money_remains_mismatch_without_retry(mock_context, problem):
    before = order()
    after = copy.deepcopy(before)
    after["SalesOrderLines"][0].update(
        UnitPrice=1.0005, DiscountRate=0.01, OrderQuantity=10, LineTotal=9.91, LineTax=1.49
    )
    after.update(SubTotal=9.91, TaxTotal=1.49, Total=11.4)
    if problem == "lost_discount":
        after["SalesOrderLines"][0].update(DiscountRate=0, LineTotal=10.01, LineTax=1.5)
    elif problem == "wrong_line_tax":
        after["SalesOrderLines"][0]["LineTax"] = 1.5
    else:
        after["Total"] = 11.41
    mock_context.fetch.side_effect = [ok(before), ok({}), ok(after)]
    result = await unleashed.execute_action(
        "update_sales_order_line",
        {
            "order_guid": GUID,
            "line_guid": LINE,
            "line": {"UnitPrice": 1.0005, "DiscountRate": 0.01, "OrderQuantity": 10},
        },
        mock_context,
    )
    assert result.result.data["verification"]["status"] == "mismatch"
    assert len(writes(mock_context)) == 1


@pytest.mark.parametrize("action", ["create_customer", "update_customer"])
async def test_default_address_request_is_rejected_before_network(mock_context, action):
    customer = {"Addresses": [{"AddressType": "Shipping", "AddressName": "Example", "IsDefault": True}]}
    inputs = {"customer": customer}
    if action == "create_customer":
        customer.update(CustomerCode="EXAMPLE", CustomerName="Example")
    else:
        inputs["customer_guid"] = GUID
    result = await unleashed.execute_action(action, inputs, mock_context)
    assert result.type == ResultType.VALIDATION_ERROR
    mock_context.fetch.assert_not_awaited()


async def test_repeated_terminal_page_is_explicit_error(mock_context):
    mock_context.fetch.return_value = ok(
        {"Items": [{"Guid": OTHER}], "Pagination": {"PageNumber": 14, "NumberOfPages": 14}}
    )
    result = await unleashed.execute_action("list_products", {"page": 15, "page_size": 2}, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    assert "Requested page 15" in result.result.message and "returned page 14" in result.result.message


async def test_empty_zero_page_metadata_remains_success(mock_context):
    mock_context.fetch.return_value = ok(
        {"Items": [], "Pagination": {"PageNumber": 0, "NumberOfPages": 0, "NumberOfItems": 0}}
    )
    result = await unleashed.execute_action("list_products", {"page": 1}, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data["items"] == []
    assert result.result.data["has_more"] is False


def contacts():
    return [
        {"Guid": CONTACT, "IsDefault": True, "EmailAddress": "old@example.com", "Notes": "Keep"},
        {"Guid": OTHER, "IsDefault": False, "EmailAddress": "other@example.com", "Notes": "Keep secondary"},
    ]


@pytest.mark.parametrize("problem", [None, "secondary", "missing_after"])
async def test_contact_resource_fills_get_omissions_and_preserves_secondary(mock_context, problem):
    before = {
        "Guid": GUID,
        "CustomerCode": "EXAMPLE",
        "CustomerName": "Example",
        "Email": "old@example.com",
        "Contacts": [],
    }
    after = {**before, "Email": "new@example.com"}
    saved_contacts = contacts()
    saved_contacts[0]["EmailAddress"] = "new@example.com"
    if problem == "secondary":
        saved_contacts[1]["Notes"] = "Unexpected"
    last = HTTPError(503, "Unavailable") if problem == "missing_after" else ok({"Items": saved_contacts})
    # Read retries are bounded by context configuration for this failure fixture.
    mock_context.config["max_retries"] = 0
    mock_context.fetch.side_effect = [ok(before), ok({"Items": contacts()}), ok(after), ok(after), last]
    result = await unleashed.execute_action(
        "update_customer", {"customer_guid": GUID, "customer": {"Email": "new@example.com"}}, mock_context
    )
    expected = {None: "verified", "secondary": "mismatch", "missing_after": "unverified"}[problem]
    assert result.result.data["verification"]["status"] == expected
    assert len(writes(mock_context)) == 1
    assert urlsplit(mock_context.fetch.call_args.args[0]).path.endswith("/Contacts")


async def test_missing_contact_snapshot_prevents_unsafe_update(mock_context):
    mock_context.fetch.side_effect = [ok({"Guid": GUID, "Contacts": []}), ok({"wrong": []})]
    result = await unleashed.execute_action(
        "update_customer", {"customer_guid": GUID, "customer": {"Email": "new@example.com"}}, mock_context
    )
    assert result.type == ResultType.ACTION_ERROR and "No write sent" in result.result.message
    assert not writes(mock_context)


async def test_truncated_contact_snapshot_prevents_unsafe_update(mock_context):
    mock_context.fetch.side_effect = [ok({"Guid": GUID}), ok({"Items": contacts(), "Pagination": {"NumberOfPages": 2}})]
    result = await unleashed.execute_action(
        "update_customer", {"customer_guid": GUID, "customer": {"Email": "new@example.com"}}, mock_context
    )
    assert result.type == ResultType.ACTION_ERROR
    assert not writes(mock_context)


async def test_primary_names_omitted_by_get_are_preserved_from_contact_resource(mock_context):
    before = {
        "Guid": GUID,
        "CustomerCode": "EXAMPLE",
        "CustomerName": "Example",
        "Email": "old@example.com",
        "Contacts": [],
    }
    old_contacts = contacts()
    old_contacts[0].update(FirstName="Example", LastName="Person")
    saved_contacts = copy.deepcopy(old_contacts)
    saved_contacts[0]["EmailAddress"] = "new@example.com"
    after = {**before, "Email": "new@example.com"}
    mock_context.fetch.side_effect = [
        ok(before),
        ok({"Items": old_contacts}),
        ok(after),
        ok(after),
        ok({"Items": saved_contacts}),
    ]
    result = await unleashed.execute_action(
        "update_customer", {"customer_guid": GUID, "customer": {"Email": "new@example.com"}}, mock_context
    )
    assert result.result.data["verification"]["status"] == "verified"
    assert writes(mock_context)[0].kwargs["json"]["ContactFirstName"] == "Example"
    assert writes(mock_context)[0].kwargs["json"]["ContactLastName"] == "Person"


@pytest.mark.parametrize("problem", [None, "prior_day", "missing_documents", "unrelated_header"])
async def test_completion_reports_dates_and_protects_unrelated_fields(mock_context, problem):
    before = order()
    before["SalesOrderLines"][0]["AverageLandedPriceAtTimeOfSale"] = 5
    after = copy.deepcopy(before)
    after.update(OrderStatus="Completed", PaymentDueDate="2024-12-03", CompletedDate="2024-12-03T00:30:00Z")
    after["SalesOrderLines"][0]["AverageLandedPriceAtTimeOfSale"] = 5.00001
    if problem == "unrelated_header":
        after["Comments"] = "Unexpected"
    date = "/Date(1733097600000)/" if problem == "prior_day" else "2024-12-03"
    shipment = {"Guid": OTHER, "OrderNumber": before["OrderNumber"], "DispatchDate": date}
    invoice = {"Guid": CONTACT, "OrderNumber": before["OrderNumber"], "InvoiceDate": date, "DueDate": date}
    shipments = [] if problem == "missing_documents" else [shipment]
    mock_context.fetch.side_effect = [
        ok(before),
        ok(after),
        ok(after),
        ok({"Items": shipments}),
        ok({"Items": [invoice]}),
    ]
    result = await unleashed.execute_action("complete_sales_order", {"order_guid": GUID}, mock_context)
    data = result.result.data
    assert data["verification"]["status"] == ("mismatch" if problem == "unrelated_header" else "verified")
    effects = data["completion_effects"]
    assert effects["status"] == (
        {"prior_day": "review_required", "missing_documents": "unverified"}.get(problem, "observed")
    )
    assert effects["invoices"][0]["InvoiceDate"] == date
    assert effects["line_cost_changes"][0]["after"] == 5.00001
    assert "PaymentDueDate" in effects["changed_workflow_fields"]
    assert effects["external_accounting_status"] == "not_verified"
    assert len(writes(mock_context)) == 1
    assert "json" not in writes(mock_context)[0].kwargs


async def test_completion_evidence_failure_does_not_repeat_accepted_write(mock_context):
    before = order()
    after = {**before, "OrderStatus": "Completed"}
    mock_context.config["max_retries"] = 0
    mock_context.fetch.side_effect = [
        ok(before),
        ok(after),
        ok(after),
        HTTPError(503, "Unavailable"),
        ok({"Items": []}),
    ]
    result = await unleashed.execute_action("complete_sales_order", {"order_guid": GUID}, mock_context)
    assert result.result.data["verification"]["write_status"] == "accepted"
    assert result.result.data["completion_effects"]["status"] == "unverified"
    assert "Could not retrieve SalesShipments" in result.result.data["completion_effects"]["warnings"][0]
    assert len(writes(mock_context)) == 1
