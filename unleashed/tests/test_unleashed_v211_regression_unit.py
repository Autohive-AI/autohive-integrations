"""Synthetic regression cases: invalid dates, provider line IDs and shipment enums."""

import copy

import pytest
from autohive_integrations_sdk import FetchResponse, ResultType

from unleashed.unleashed import unleashed

pytestmark = pytest.mark.unit
ORDER_GUID = "00000000-0000-4000-8000-00000000000b"
LINE_GUID = "00000000-0000-4000-8000-000000000007"
REQUESTED_GUID = "00000000-0000-4000-8000-000000000009"
SAVED_GUID = "00000000-0000-4000-8000-000000000005"
EXTRA_GUID = "00000000-0000-4000-8000-000000000008"
ORDER = {
    "Guid": ORDER_GUID,
    "OrderNumber": "SO-EXAMPLE",
    "OrderStatus": "Parked",
    "OrderDate": "/Date(1733097600000)/",  # 2 December 2024
    "RequiredDate": "/Date(1733702400000)/",  # 9 December 2024
    "Comments": None,
    "ExchangeRate": 1,
    "Warehouse": {"WarehouseCode": "MAIN"},
    "Tax": {"TaxRate": 0.15},
    "SalesOrderLines": [
        {
            "Guid": LINE_GUID,
            "LineNumber": 1,
            "Product": {"ProductCode": "WIDGET"},
            "OrderQuantity": 2,
            "UnitPrice": 20,
            "DiscountRate": 0,
            "Comments": "Original",
            "LineTotal": 40,
            "LineTax": 6,
        }
    ],
}
ADDED = {
    "Product": {"ProductCode": "WIDGET"},
    "OrderQuantity": 1,
    "UnitPrice": 20,
    "Comments": "Additional removable line",
}
SHIPMENT = {
    "Guid": ORDER_GUID,
    "ShipmentStatus": "Parked",
    "ShipmentStatusEnum": 0,
    "Comments": None,
    "TrackingNumber": None,
    "DispatchDate": None,
    "SalesShipmentLines": [
        {"Guid": LINE_GUID, "Product": {"ProductCode": "WIDGET"}, "SalesOrderLineNumber": 1, "ShipmentQty": 1}
    ],
}


def ok(data):
    return FetchResponse(200, {}, copy.deepcopy(data))


def writes(context):
    return [call for call in context.fetch.call_args_list if call.kwargs["method"] != "GET"]


@pytest.mark.parametrize("changes", [{"Comments": "Only comments"}, {"OrderStatus": "Placed"}])
async def test_report_date_conflict_blocks_before_any_header_write(mock_context, changes):
    before = {**ORDER, "RequiredDate": "/Date(1733011200000)/"}  # Dec 1 < Dec 2
    original = copy.deepcopy(before)
    mock_context.fetch.return_value = ok(before)
    result = await unleashed.execute_action(
        "update_sales_order", {"order_guid": ORDER_GUID, "order": changes}, mock_context
    )
    assert result.type == ResultType.ACTION_ERROR
    assert "RequiredDate 2024-12-01 is before OrderDate 2024-12-02" in result.result.message
    assert "No write sent" in result.result.message
    assert not writes(mock_context)
    assert before == original


@pytest.mark.parametrize("intended", ["2024-12-02", "2024-12-09"])
async def test_explicit_valid_required_date_resolves_legacy_conflict(mock_context, intended):
    before = {**ORDER, "RequiredDate": "/Date(1733011200000)/"}
    after = {**before, "RequiredDate": intended, "Comments": "Corrected explicitly"}
    mock_context.fetch.side_effect = [ok(before), ok(after), ok(after)]
    result = await unleashed.execute_action(
        "update_sales_order",
        {"order_guid": ORDER_GUID, "order": {"RequiredDate": intended, "Comments": "Corrected explicitly"}},
        mock_context,
    )
    assert result.type == ResultType.ACTION
    assert result.result.data["verification"]["status"] == "verified"
    assert writes(mock_context)[0].kwargs["json"]["RequiredDate"] == intended
    assert writes(mock_context)[0].kwargs["json"]["OrderDate"] == "2024-12-02T00:00:00+00:00"


async def test_explicit_invalid_required_date_is_rejected_even_on_healthy_record(mock_context):
    mock_context.fetch.return_value = ok(ORDER)
    result = await unleashed.execute_action(
        "update_sales_order", {"order_guid": ORDER_GUID, "order": {"RequiredDate": "2024-12-01"}}, mock_context
    )
    assert result.type == ResultType.ACTION_ERROR
    assert not writes(mock_context)


async def test_create_rejects_conflicting_explicit_dates_before_post(mock_context):
    order = {
        "Customer": {"CustomerCode": "EXAMPLE"},
        "Currency": {"CurrencyCode": "NZD"},
        "Warehouse": {"WarehouseCode": "MAIN"},
        "Tax": {"TaxRate": 0.15},
        "TaxRate": 0.15,
        "ExchangeRate": 1,
        "OrderDate": "2024-12-02",
        "RequiredDate": "2024-12-01",
        "SalesOrderLines": [{**ADDED, "TaxRate": 0.15}],
    }
    result = await unleashed.execute_action("create_sales_order", {"order": order}, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    assert "before OrderDate" in result.result.message
    mock_context.fetch.assert_not_awaited()


async def test_comments_update_preserves_valid_past_order_date_and_future_required_date(mock_context):
    before = {**ORDER, "OrderDate": "/Date(1733011200000)/"}
    after = {**before, "Comments": "Changed", "LastModifiedOn": "/Date(1733103719230)/"}
    mock_context.fetch.side_effect = [ok(before), ok(after), ok(after)]
    result = await unleashed.execute_action(
        "update_sales_order", {"order_guid": ORDER_GUID, "order": {"Comments": "Changed"}}, mock_context
    )
    assert result.result.data["verification"]["status"] == "verified"
    body = writes(mock_context)[0].kwargs["json"]
    assert body["OrderDate"].startswith("2024-12-01")
    assert body["RequiredDate"].startswith("2024-12-09")


@pytest.mark.parametrize("send_guid", [False, True])
async def test_addition_accepts_provider_assigned_guid_and_reads_authoritative_identity(mock_context, send_guid):
    requested = {**ADDED, **({"Guid": REQUESTED_GUID} if send_guid else {})}
    after = copy.deepcopy(ORDER)
    after["SalesOrderLines"].append(
        {
            **ADDED,
            "Guid": SAVED_GUID,
            "LineNumber": 2,
            "Product": {"ProductCode": "WIDGET", "Guid": EXTRA_GUID},
            "DiscountRate": 0,
            "LineTotal": 20,
            "LineTax": 3,
        }
    )
    mock_context.fetch.side_effect = [ok(ORDER), ok({"Guid": SAVED_GUID}), ok(after)]
    result = await unleashed.execute_action(
        "add_sales_order_line", {"order_guid": ORDER_GUID, "line": requested}, mock_context
    )
    assert result.type == ResultType.ACTION
    assert result.result.data["verification"]["status"] == "verified"
    assert result.result.data["order"]["SalesOrderLines"][1]["Guid"] == SAVED_GUID
    if not send_guid:
        assert "Guid" not in writes(mock_context)[0].kwargs["json"]
    assert len(writes(mock_context)) == 1


@pytest.mark.parametrize("problem", ["missing", "two_additions", "old_line_changed", "wrong_price", "missing_old_line"])
async def test_added_line_verification_still_detects_real_or_ambiguous_failures(mock_context, problem):
    after = copy.deepcopy(ORDER)
    after["SalesOrderLines"].append({**ADDED, "Guid": SAVED_GUID})
    if problem == "missing":
        after["SalesOrderLines"].pop()
    elif problem == "two_additions":
        after["SalesOrderLines"].append({**ADDED, "Guid": EXTRA_GUID})
    elif problem == "old_line_changed":
        after["SalesOrderLines"][0]["OrderQuantity"] = 99
    elif problem == "wrong_price":
        after["SalesOrderLines"][1]["UnitPrice"] = 999
    else:
        after["SalesOrderLines"].pop(0)
    mock_context.fetch.side_effect = [ok(ORDER), ok({}), ok(after)]
    result = await unleashed.execute_action(
        "add_sales_order_line", {"order_guid": ORDER_GUID, "line": ADDED}, mock_context
    )
    assert result.result.data["verification"]["status"] == "mismatch"
    assert "SalesOrderLines" in result.result.data["verification"]["requested_fields_not_saved"]
    assert len(writes(mock_context)) == 1


@pytest.mark.parametrize("operation", ["update", "dispatch"])
async def test_report_shipment_status_and_companion_enum_changes_verify(mock_context, operation):
    before = (
        SHIPMENT
        if operation == "update"
        else {
            **SHIPMENT,
            "ShipmentStatus": "Packed",
            "ShipmentStatusEnum": 4,
            "Comments": "Packed",
            "TrackingNumber": "TEST-TRACK",
        }
    )
    changes = {"ShipmentStatus": "Packed", "Comments": "Packed", "TrackingNumber": "TEST-TRACK"}
    after = {**before, **changes, "ShipmentStatusEnum": 4}
    if operation == "dispatch":
        after.update({"ShipmentStatus": "Dispatched", "ShipmentStatusEnum": 5, "DispatchDate": "/Date(1733097600000)/"})
        inputs = {"shipment_guid": ORDER_GUID, "dispatch_date": "2024-12-02"}
    else:
        inputs = {"shipment_guid": ORDER_GUID, "shipment": changes}
    mock_context.fetch.side_effect = [ok(before), ok(after), ok(after)]
    result = await unleashed.execute_action(operation + "_sales_shipment", inputs, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data["verification"]["status"] == "verified"
    assert result.result.data["verification"]["unexpected_business_changes"] == []


async def test_enum_drift_is_not_ignored_on_comments_only_shipment_update(mock_context):
    after = {**SHIPMENT, "Comments": "Metadata only", "ShipmentStatusEnum": 4}
    mock_context.fetch.side_effect = [ok(SHIPMENT), ok(after), ok(after)]
    result = await unleashed.execute_action(
        "update_sales_shipment", {"shipment_guid": ORDER_GUID, "shipment": {"Comments": "Metadata only"}}, mock_context
    )
    assert result.result.data["verification"]["status"] == "mismatch"
    assert result.result.data["verification"]["unexpected_business_changes"] == ["ShipmentStatusEnum"]


async def test_wrong_saved_shipment_status_is_not_hidden_by_enum_allowance(mock_context):
    after = {**SHIPMENT, "ShipmentStatus": "Picking", "ShipmentStatusEnum": 2}
    mock_context.fetch.side_effect = [ok(SHIPMENT), ok(after), ok(after)]
    result = await unleashed.execute_action(
        "update_sales_shipment", {"shipment_guid": ORDER_GUID, "shipment": {"ShipmentStatus": "Packed"}}, mock_context
    )
    verification = result.result.data["verification"]
    assert verification["status"] == "mismatch"
    assert "ShipmentStatus" in verification["requested_fields_not_saved"]
    assert "ShipmentStatusEnum" in verification["unexpected_business_changes"]


async def test_status_change_does_not_hide_unrelated_shipment_quantity_drift(mock_context):
    after = copy.deepcopy(SHIPMENT)
    after.update({"ShipmentStatus": "Packed", "ShipmentStatusEnum": 4})
    after["SalesShipmentLines"][0]["ShipmentQty"] = 99
    mock_context.fetch.side_effect = [ok(SHIPMENT), ok(after), ok(after)]
    result = await unleashed.execute_action(
        "update_sales_shipment", {"shipment_guid": ORDER_GUID, "shipment": {"ShipmentStatus": "Packed"}}, mock_context
    )
    assert result.result.data["verification"]["status"] == "mismatch"
    assert "SalesShipmentLines" in result.result.data["verification"]["requested_fields_not_saved"]
