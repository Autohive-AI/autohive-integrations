"""Sales and fulfilment contracts, preservation and uncertain-write behaviour."""

import copy
from urllib.parse import parse_qs, urlsplit

import pytest
from autohive_integrations_sdk import FetchResponse, HTTPError, ResultType

from unleashed.unleashed import unleashed

pytestmark = pytest.mark.unit
GUID = "00000000-0000-4000-8000-000000000001"
LINE = "00000000-0000-4000-8000-000000000002"
OTHER = "00000000-0000-4000-8000-000000000003"
ORDER = {
    "Guid": GUID,
    "OrderNumber": "SO-100",
    "OrderStatus": "Parked",
    "OrderDate": "/Date(1733011200000)/",
    "RequiredDate": "/Date(1734220800000)/",
    "ExchangeRate": 1,
    "Tax": {"TaxRate": 0.15},
    "Warehouse": {"WarehouseCode": "MAIN"},
    "Customer": {"CustomerCode": "ACME"},
    "Currency": {"CurrencyCode": "NZD"},
    "SubTotal": 20,
    "TaxTotal": 3,
    "Total": 23,
    "SalesOrderLines": [
        {
            "Guid": LINE,
            "LineNumber": 1,
            "LineType": None,
            "Product": {"Guid": OTHER, "ProductCode": "WIDGET"},
            "OrderQuantity": 2,
            "UnitPrice": 10,
            "DiscountRate": 0,
            "LineTotal": 20,
            "LineTax": 3,
            "Comments": None,
        }
    ],
}
SHIPMENT = {
    "Guid": GUID,
    "OrderNumber": "SO-100",
    "OrderGuid": OTHER,
    "ShipmentNumber": "SS-100",
    "ShipmentStatus": "Placed",
    "DispatchDate": "/Date(1733011200000)/",
    "TrackingNumber": "TRACK-1",
    "Comments": "Keep",
    "ShippingCompany": {"Guid": OTHER, "Name": "Carrier"},
    "SalesShipmentLines": [
        {
            "Guid": LINE,
            "Product": {"Guid": OTHER, "ProductCode": "WIDGET", "ProductDescription": "Widget"},
            "SalesOrderLineNumber": 1,
            "ShipmentQty": 1,
            "UnitCost": 5,
            "SerialNumbers": [{"Identifier": "SERIAL-1"}],
            "BatchNumbers": None,
        }
    ],
}
READS = [
    (
        "list_customer_delivery_addresses",
        "CustomerDeliveryAddresses",
        {"customer_code": "ACME", "page": 2, "page_size": 5},
    ),
    ("list_customer_types", "CustomerTypes", {}),
    ("list_sell_price_tiers", "SellPriceTiers", {}),
    ("list_delivery_methods", "DeliveryMethods", {"name": "Main Route"}),
    ("list_shipping_companies", "ShippingCompanies", {"include_obsolete": True}),
    ("list_salespersons", "Salespersons", {}),
    ("list_sales_order_groups", "SalesOrderGroups", {}),
    ("list_sales_invoices", "Invoices", {"invoice_status": "Completed", "payment_received": False}),
    ("get_sales_invoice", "Invoices", {"invoice_guid": GUID}),
    ("list_sales_quotes", "SalesQuotes", {"quote_status": "Parked"}),
    ("get_sales_quote", "SalesQuotes", {"quote_guid": GUID}),
    ("list_sales_shipments", "SalesShipments", {"shipment_status": "Dispatched", "serial_batch": True}),
    ("get_sales_shipment", "SalesShipments", {"shipment_guid": GUID}),
]


def ok(data, status=200):
    return FetchResponse(status, {}, copy.deepcopy(data))


def writes(context):
    return [c for c in context.fetch.call_args_list if c.kwargs["method"] != "GET"]


@pytest.mark.parametrize("action,resource,inputs", READS)
async def test_new_reads_use_documented_resources_and_page_metadata(mock_context, action, resource, inputs):
    data = {"Items": [{"Guid": GUID}], "Pagination": {"PageNumber": inputs.get("page", 1), "NumberOfPages": 3}}
    mock_context.fetch.return_value = ok(data)
    result = await unleashed.execute_action(action, inputs, mock_context)
    assert result.type == ResultType.ACTION, result.result
    call = mock_context.fetch.call_args
    path = urlsplit(call.args[0]).path
    suffix = GUID if action.startswith("get_") else "" if resource == "SellPriceTiers" else str(inputs.get("page", 1))
    assert path == f"/{resource}" + (f"/{suffix}" if suffix else "")
    if action.startswith("list_"):
        assert result.result.data["has_more"] is True
        assert result.result.data["pagination"] == data["Pagination"]
    if action == "list_sales_invoices":
        assert parse_qs(urlsplit(call.args[0]).query)["paymentReceived"] == ["false"]
    if action == "list_delivery_methods":
        assert parse_qs(urlsplit(call.args[0]).query)["name"] == ["Main Route"]


@pytest.mark.parametrize("action,resource,inputs", READS)
async def test_new_reads_surface_provider_errors(mock_context, action, resource, inputs):
    mock_context.fetch.side_effect = HTTPError(403, "Forbidden")
    result = await unleashed.execute_action(action, inputs, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    assert "403" in result.result.message
    assert not writes(mock_context)


async def test_order_date_is_preserved_on_comments_update_and_mismatch_still_detected(mock_context):
    after = {**ORDER, "Comments": "Updated"}
    mock_context.fetch.side_effect = [ok(ORDER), ok(after), ok(after)]
    result = await unleashed.execute_action(
        "update_sales_order", {"order_guid": GUID, "order": {"Comments": "Updated"}}, mock_context
    )
    assert result.result.data["verification"]["status"] == "verified"
    body = writes(mock_context)[0].kwargs["json"]
    assert body["OrderDate"] == "2024-12-01T00:00:00+00:00"
    assert body["RequiredDate"] == "2024-12-15T00:00:00+00:00"
    changed = {**after, "OrderDate": "/Date(1733097600000)/"}
    mock_context.fetch.side_effect = [ok(ORDER), ok(changed), ok(changed)]
    result = await unleashed.execute_action(
        "update_sales_order", {"order_guid": GUID, "order": {"Comments": "Updated"}}, mock_context
    )
    assert result.result.data["verification"]["unexpected_business_changes"] == ["OrderDate"]


async def test_missing_order_date_stops_header_update(mock_context):
    before = {**ORDER, "OrderDate": None}
    mock_context.fetch.return_value = ok(before)
    result = await unleashed.execute_action(
        "update_sales_order", {"order_guid": GUID, "order": {"Comments": "Updated"}}, mock_context
    )
    assert result.type == ResultType.ACTION_ERROR
    assert "OrderDate" in result.result.message
    assert not writes(mock_context)


@pytest.mark.parametrize("status", ["Parked", "Placed", "Backordered"])
async def test_open_order_status_update_uses_header_put(mock_context, status):
    before = {**ORDER, "OrderStatus": status}
    after = {**before, "OrderStatus": "Placed"}
    mock_context.fetch.side_effect = [ok(before), ok(after), ok(after)]
    result = await unleashed.execute_action(
        "update_sales_order", {"order_guid": GUID, "order": {"OrderStatus": "Placed"}}, mock_context
    )
    assert result.result.data["verification"]["status"] == "verified"
    assert writes(mock_context)[0].kwargs["json"]["OrderStatus"] == "Placed"


@pytest.mark.parametrize("operation", ["add", "update", "remove"])
async def test_line_workflow_uses_dedicated_endpoint_and_verifies_parent(mock_context, operation):
    after = copy.deepcopy(ORDER)
    inputs = {"order_guid": GUID}
    if operation == "add":
        inputs["line"] = {"Guid": OTHER, "Product": {"ProductCode": "SECOND"}, "OrderQuantity": 1, "UnitPrice": 5}
        after["SalesOrderLines"].append(inputs["line"])
    else:
        inputs["line_guid"] = LINE
        if operation == "update":
            inputs["line"] = {"OrderQuantity": 3, "UnitPrice": 12, "DiscountRate": 0.1}
            after["SalesOrderLines"][0].update(inputs["line"])
        else:
            after["SalesOrderLines"] = []
    after.update({"SubTotal": 25, "TaxTotal": 3.75, "Total": 28.75})
    mock_context.fetch.side_effect = [ok(ORDER), ok({}, 204), ok(after)]
    result = await unleashed.execute_action(operation + "_sales_order_line", inputs, mock_context)
    assert result.type == ResultType.ACTION, result.result
    assert result.result.data["verification"]["status"] == "verified"
    call = writes(mock_context)[0]
    suffix = "" if operation == "add" else f"/{LINE}"
    assert urlsplit(call.args[0]).path == f"/SalesOrders/{GUID}/Lines{suffix}"
    assert call.kwargs["method"] == {"add": "POST", "update": "PUT", "remove": "DELETE"}[operation]
    if operation == "update":
        assert "Product" not in call.kwargs["json"]
        assert "LineTotal" not in call.kwargs["json"]
    assert len(writes(mock_context)) == 1


async def test_line_update_flags_unrelated_line_change(mock_context):
    before = copy.deepcopy(ORDER)
    before["SalesOrderLines"].append({**before["SalesOrderLines"][0], "Guid": OTHER})
    after = copy.deepcopy(before)
    after["SalesOrderLines"][0]["Comments"] = "Changed"
    after["SalesOrderLines"][1]["OrderQuantity"] = 99
    mock_context.fetch.side_effect = [ok(before), ok(after), ok(after)]
    result = await unleashed.execute_action(
        "update_sales_order_line",
        {"order_guid": GUID, "line_guid": LINE, "line": {"Comments": "Changed"}},
        mock_context,
    )
    assert result.result.data["verification"]["status"] == "mismatch"


async def test_line_guid_must_belong_to_order(mock_context):
    mock_context.fetch.return_value = ok(ORDER)
    result = await unleashed.execute_action(
        "remove_sales_order_line", {"order_guid": GUID, "line_guid": OTHER}, mock_context
    )
    assert result.type == ResultType.ACTION_ERROR
    assert not writes(mock_context)


async def test_completion_is_explicit_and_independently_verified(mock_context):
    after = {**ORDER, "OrderStatus": "Completed", "CompletedDate": "/Date(1733097600000)/"}
    mock_context.fetch.side_effect = [ok(ORDER), ok(after), ok(after), ok({"Items": []}), ok({"Items": []})]
    result = await unleashed.execute_action("complete_sales_order", {"order_guid": GUID}, mock_context)
    assert result.result.data["verification"]["status"] == "verified"
    assert urlsplit(writes(mock_context)[0].args[0]).path.endswith("/Complete")


async def test_create_partial_shipment_verifies_quantities(mock_context):
    body = {
        "Guid": GUID,
        "OrderNumber": "SO-100",
        "ShipmentStatus": "Placed",
        "SalesShipmentLines": [{"Product": {"ProductCode": "WIDGET"}, "SalesOrderLineNumber": 1, "ShipmentQty": 0.5}],
    }
    mock_context.fetch.side_effect = [ok(body), ok(body)]
    result = await unleashed.execute_action("create_sales_shipment", {"shipment": body}, mock_context)
    assert result.result.data["verification"]["status"] == "verified"
    assert writes(mock_context)[0].kwargs["json"]["SalesShipmentLines"][0]["ShipmentQty"] == 0.5


async def test_shipment_metadata_edit_preserves_tracking_and_line_identity(mock_context):
    after = {**SHIPMENT, "TrackingNumber": "TRACK-2"}
    mock_context.fetch.side_effect = [ok(SHIPMENT), ok(after), ok(after)]
    result = await unleashed.execute_action(
        "update_sales_shipment", {"shipment_guid": GUID, "shipment": {"TrackingNumber": "TRACK-2"}}, mock_context
    )
    assert result.result.data["verification"]["status"] == "verified"
    body = writes(mock_context)[0].kwargs["json"]
    assert body["ShipmentStatus"] == "Placed"
    assert body["SalesShipmentLines"][0]["Guid"] == LINE
    assert body["SalesShipmentLines"][0]["SerialNumbers"] == [{"Identifier": "SERIAL-1"}]
    assert "UnitCost" not in body["SalesShipmentLines"][0]
    assert "OrderNumber" not in body and "ShipmentNumber" not in body


async def test_dispatch_preserves_partial_quantity_and_verifies_status(mock_context):
    after = {**SHIPMENT, "ShipmentStatus": "Dispatched", "DispatchDate": "/Date(1733097600000)/"}
    after = copy.deepcopy(after)
    after["SalesShipmentLines"][0]["UnitCostAtTimeOfDispatch"] = 6
    mock_context.fetch.side_effect = [ok(SHIPMENT), ok(after), ok(after)]
    result = await unleashed.execute_action(
        "dispatch_sales_shipment", {"shipment_guid": GUID, "dispatch_date": "2024-12-02"}, mock_context
    )
    assert result.result.data["verification"]["status"] == "verified"
    call = writes(mock_context)[0]
    assert call.kwargs["method"] == "PUT"
    assert call.kwargs["json"]["ShipmentStatus"] == "Dispatched"
    assert call.kwargs["json"]["SalesShipmentLines"][0]["ShipmentQty"] == 1


@pytest.mark.parametrize(
    "change",
    [
        {"SalesShipmentLines": [{"Product": {"ProductCode": "WIDGET"}, "SalesOrderLineNumber": 1, "ShipmentQty": 2}]},
        {"NumberOfPackages": 4},
    ],
)
async def test_dispatched_shipment_rejects_quantity_and_package_changes(mock_context, change):
    mock_context.fetch.return_value = ok({**SHIPMENT, "ShipmentStatus": "Dispatched"})
    result = await unleashed.execute_action(
        "update_sales_shipment", {"shipment_guid": GUID, "shipment": change}, mock_context
    )
    assert result.type == ResultType.ACTION_ERROR
    assert not writes(mock_context)


async def test_dispatched_shipment_allows_tracking_update(mock_context):
    before = {**SHIPMENT, "ShipmentStatus": "Dispatched"}
    after = {**before, "Comments": "Carrier notified"}
    mock_context.fetch.side_effect = [ok(before), ok(after), ok(after)]
    result = await unleashed.execute_action(
        "update_sales_shipment", {"shipment_guid": GUID, "shipment": {"Comments": "Carrier notified"}}, mock_context
    )
    assert result.result.data["verification"]["status"] == "verified"


async def test_retained_shipment_line_requires_existing_guid(mock_context):
    mock_context.fetch.return_value = ok(SHIPMENT)
    line = {"Product": {"ProductCode": "WIDGET"}, "SalesOrderLineNumber": 1, "ShipmentQty": 2}
    result = await unleashed.execute_action(
        "update_sales_shipment", {"shipment_guid": GUID, "shipment": {"SalesShipmentLines": [line]}}, mock_context
    )
    assert result.type == ResultType.ACTION_ERROR
    assert "existing Guid" in result.result.message
    assert not writes(mock_context)


@pytest.mark.parametrize(
    "action,inputs,before",
    [
        (
            "add_sales_order_line",
            {"order_guid": GUID, "line": {"Product": {"ProductCode": "WIDGET"}, "OrderQuantity": 1, "UnitPrice": 10}},
            ORDER,
        ),
        ("update_sales_order_line", {"order_guid": GUID, "line_guid": LINE, "line": {"Comments": "Updated"}}, ORDER),
        ("remove_sales_order_line", {"order_guid": GUID, "line_guid": LINE}, ORDER),
        ("complete_sales_order", {"order_guid": GUID}, ORDER),
        ("update_sales_shipment", {"shipment_guid": GUID, "shipment": {"Comments": "Updated"}}, SHIPMENT),
        ("dispatch_sales_shipment", {"shipment_guid": GUID, "dispatch_date": "2024-12-02"}, SHIPMENT),
    ],
)
async def test_new_writes_are_never_replayed_after_provider_error(mock_context, action, inputs, before):
    mock_context.fetch.side_effect = [ok(before), HTTPError(500, "Server error")]
    result = await unleashed.execute_action(action, inputs, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    assert len(writes(mock_context)) == 1
    assert writes(mock_context)[0].kwargs["retry_count"] == 3


async def test_accepted_dispatch_with_failed_readback_is_unverified_not_retryable(mock_context):
    mock_context.fetch.side_effect = [ok(SHIPMENT), ok({}, 204), HTTPError(503, "Unavailable")]
    result = await unleashed.execute_action(
        "dispatch_sales_shipment", {"shipment_guid": GUID, "dispatch_date": "2024-12-02"}, mock_context
    )
    assert result.type == ResultType.ACTION
    assert result.result.data["verification"]["status"] == "unverified"
    assert len(writes(mock_context)) == 1


@pytest.mark.parametrize(
    "action,inputs,before",
    [
        ("complete_sales_order", {"order_guid": GUID}, {**ORDER, "OrderStatus": "Completed"}),
        (
            "dispatch_sales_shipment",
            {"shipment_guid": GUID, "dispatch_date": "2024-12-02"},
            {**SHIPMENT, "ShipmentStatus": "Dispatched"},
        ),
    ],
)
async def test_already_finalised_records_do_not_trigger_another_write(mock_context, action, inputs, before):
    mock_context.fetch.return_value = ok(before)
    result = await unleashed.execute_action(action, inputs, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    assert not writes(mock_context)


async def test_shipment_open_status_changes_do_not_dispatch(mock_context):
    after = {**SHIPMENT, "ShipmentStatus": "Packed"}
    mock_context.fetch.side_effect = [ok(SHIPMENT), ok(after), ok(after)]
    result = await unleashed.execute_action(
        "update_sales_shipment", {"shipment_guid": GUID, "shipment": {"ShipmentStatus": "Packed"}}, mock_context
    )
    assert result.result.data["verification"]["status"] == "verified"
    assert writes(mock_context)[0].kwargs["json"]["ShipmentStatus"] == "Packed"


async def test_comments_line_edit_preserves_price_in_verification(mock_context):
    after = copy.deepcopy(ORDER)
    after["SalesOrderLines"][0].update({"Comments": "Changed", "UnitPrice": 999})
    mock_context.fetch.side_effect = [ok(ORDER), ok(after), ok(after)]
    result = await unleashed.execute_action(
        "update_sales_order_line",
        {"order_guid": GUID, "line_guid": LINE, "line": {"Comments": "Changed"}},
        mock_context,
    )
    assert result.result.data["verification"]["status"] == "mismatch"


async def test_partial_shipment_not_saved_is_reported(mock_context):
    body = {
        "Guid": GUID,
        "OrderNumber": "SO-100",
        "ShipmentStatus": "Placed",
        "SalesShipmentLines": [{"Product": {"ProductCode": "WIDGET"}, "SalesOrderLineNumber": 1, "ShipmentQty": 0.5}],
    }
    mock_context.fetch.side_effect = [ok(SHIPMENT), ok(SHIPMENT)]
    result = await unleashed.execute_action("create_sales_shipment", {"shipment": body}, mock_context)
    assert result.result.data["verification"]["status"] == "mismatch"
    assert "SalesShipmentLines" in result.result.data["verification"]["requested_fields_not_saved"]


async def test_create_shipment_provider_failure_is_not_retried(mock_context):
    body = {
        "Guid": GUID,
        "OrderNumber": "SO-100",
        "ShipmentStatus": "Placed",
        "SalesShipmentLines": [{"Product": {"ProductCode": "WIDGET"}, "SalesOrderLineNumber": 1, "ShipmentQty": 1}],
    }
    mock_context.fetch.side_effect = HTTPError(503, "Unavailable")
    result = await unleashed.execute_action("create_sales_shipment", {"shipment": body}, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    assert "unconfirmed" in result.result.message
    assert len(writes(mock_context)) == 1


async def test_invalid_dispatch_calendar_date_stops_before_put(mock_context):
    mock_context.fetch.return_value = ok(SHIPMENT)
    result = await unleashed.execute_action(
        "dispatch_sales_shipment", {"shipment_guid": GUID, "dispatch_date": "2024-02-30"}, mock_context
    )
    assert result.type in {ResultType.VALIDATION_ERROR, ResultType.ACTION_ERROR}
    assert not writes(mock_context)


async def test_changing_carrier_by_name_does_not_keep_old_guid(mock_context):
    after = {**SHIPMENT, "ShippingCompany": {"Name": "New Carrier", "Guid": LINE}}
    mock_context.fetch.side_effect = [ok(SHIPMENT), ok(after), ok(after)]
    result = await unleashed.execute_action(
        "update_sales_shipment",
        {"shipment_guid": GUID, "shipment": {"ShippingCompany": {"Name": "New Carrier"}}},
        mock_context,
    )
    assert result.result.data["verification"]["status"] == "verified"
    assert writes(mock_context)[0].kwargs["json"]["ShippingCompany"] == {"Name": "New Carrier"}


async def test_provider_shipment_line_order_does_not_cause_false_mismatch(mock_context):
    first = {"Product": {"ProductCode": "WIDGET"}, "SalesOrderLineNumber": 1, "ShipmentQty": 1}
    second = {"Product": {"ProductCode": "SECOND"}, "SalesOrderLineNumber": 2, "ShipmentQty": 2}
    body = {"Guid": GUID, "OrderNumber": "SO-100", "ShipmentStatus": "Placed", "SalesShipmentLines": [second, first]}
    saved = {**body, "SalesShipmentLines": [first, second]}
    mock_context.fetch.side_effect = [ok(saved), ok(saved)]
    result = await unleashed.execute_action("create_sales_shipment", {"shipment": body}, mock_context)
    assert result.result.data["verification"]["status"] == "verified"


async def test_unallocated_serials_are_a_verification_mismatch(mock_context):
    body = {
        "Guid": GUID,
        "OrderNumber": "SO-100",
        "ShipmentStatus": "Placed",
        "SalesShipmentLines": [
            {
                "Product": {"ProductCode": "WIDGET"},
                "SalesOrderLineNumber": 1,
                "ShipmentQty": 1,
                "SerialNumbers": [{"Identifier": "SERIAL-1"}],
            }
        ],
    }
    saved = copy.deepcopy(body)
    saved["SalesShipmentLines"][0]["SerialNumbers"] = []
    mock_context.fetch.side_effect = [ok(saved), ok(saved)]
    result = await unleashed.execute_action(
        "create_sales_shipment", {"shipment": body, "serial_batch": True}, mock_context
    )
    assert result.result.data["verification"]["status"] == "mismatch"


async def test_explicit_shipment_tracking_requires_assignment_flag(mock_context):
    mock_context.fetch.return_value = ok(SHIPMENT)
    line = {
        "Guid": LINE,
        "Product": {"ProductCode": "WIDGET"},
        "SalesOrderLineNumber": 1,
        "ShipmentQty": 1,
        "SerialNumbers": [{"Identifier": "OTHER"}],
    }
    result = await unleashed.execute_action(
        "update_sales_shipment", {"shipment_guid": GUID, "shipment": {"SalesShipmentLines": [line]}}, mock_context
    )
    assert result.type == ResultType.ACTION_ERROR
    assert "serial_batch=true" in result.result.message
    assert not writes(mock_context)
