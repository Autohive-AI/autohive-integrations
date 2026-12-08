"""Uncertain create reconciliation and completion audit-field regressions."""

import copy
from uuid import UUID

import pytest
from autohive_integrations_sdk import FetchResponse, HTTPError, ResultType

from unleashed.unleashed import unleashed

pytestmark = pytest.mark.unit
GUID = "00000000-0000-4000-8000-000000000301"
LINE = "00000000-0000-4000-8000-000000000302"


def order():
    return {
        "OrderDate": "2024-12-03",
        "RequiredDate": "2024-12-05",
        "Customer": {"CustomerCode": "EXAMPLE"},
        "Currency": {"CurrencyCode": "NZD"},
        "Warehouse": {"WarehouseCode": "MAIN"},
        "ExchangeRate": 1,
        "Tax": {"TaxRate": 0.15},
        "TaxRate": 0.15,
        "SalesOrderLines": [
            {
                "Guid": LINE,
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


@pytest.mark.parametrize("action", ["create_sales_order", "create_sales_shipment", "create_customer"])
@pytest.mark.parametrize("status", [500, 503])
@pytest.mark.parametrize("raised", [True, False])
@pytest.mark.parametrize("supplied_guid", [True, False])
async def test_uncertain_create_retains_guid_and_never_retries(mock_context, action, status, raised, supplied_guid):
    if action == "create_sales_order":
        key, body = "order", order()
    elif action == "create_sales_shipment":
        key, body = (
            "shipment",
            {
                "OrderNumber": "SO-EXAMPLE",
                "ShipmentStatus": "Parked",
                "SalesShipmentLines": [
                    {"Product": {"ProductCode": "WIDGET"}, "SalesOrderLineNumber": 1, "ShipmentQty": 1}
                ],
            },
        )
    else:
        key, body = "customer", {"CustomerCode": "EXAMPLE", "CustomerName": "Example"}
    if supplied_guid:
        body["Guid"] = GUID
    original = copy.deepcopy(body)
    if raised:
        mock_context.fetch.side_effect = HTTPError(status, "Server error")
    else:
        mock_context.fetch.return_value = FetchResponse(status, {}, {"Message": "Server error"})
    result = await unleashed.execute_action(action, {key: body}, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    mock_context.fetch.assert_awaited_once()
    sent = mock_context.fetch.call_args.kwargs["json"]
    assert str(UUID(sent["Guid"])) == sent["Guid"]
    assert f"Record GUID: {sent['Guid']}." in result.result.message
    assert "outcome is unconfirmed" in result.result.message
    assert "retrieve the record before retrying" in result.result.message
    assert sent["Guid"] == GUID if supplied_guid else "Guid" not in body
    assert body == original
    assert "test-unleashed-key" not in result.result.message


@pytest.mark.parametrize(
    "business_change",
    [None, "Guid", "Product", "OrderQuantity", "UnitPrice", "DiscountRate", "LineTotal", "LineTax", "Comments"],
)
async def test_completion_ignores_nested_audit_only_and_still_checks_business_fields(mock_context, business_change):
    before = {**order(), "Guid": GUID, "OrderNumber": "SO-EXAMPLE", "OrderStatus": "Parked"}
    line = before["SalesOrderLines"][0]
    line.update(
        LastModifiedOn="/Date(1733184000000)/",
        LastModifiedBy="old@example.com",
        Comments="Keep",
        AverageLandedPriceAtTimeOfSale=5,
    )
    line["Product"].update(LastModifiedOn="/Date(1733184000000)/")
    after = copy.deepcopy(before)
    after["OrderStatus"] = "Completed"
    saved = after["SalesOrderLines"][0]
    saved.update(
        LastModifiedOn="/Date(1733184001000)/",
        LastModifiedBy="new@example.com",
        AverageLandedPriceAtTimeOfSale=5.000001,
    )
    saved["Product"]["LastModifiedOn"] = "/Date(1733184001000)/"
    if business_change:
        saved[business_change] = {
            "Guid": GUID,
            "Product": {"ProductCode": "OTHER"},
            "OrderQuantity": 2,
            "UnitPrice": 11,
            "DiscountRate": 0.1,
            "LineTotal": 11,
            "LineTax": 1.65,
            "Comments": "Unexpected",
        }[business_change]

    def ok(data):
        return FetchResponse(200, {}, copy.deepcopy(data))

    mock_context.fetch.side_effect = [ok(before), ok(after), ok(after), ok({"Items": []}), ok({"Items": []})]
    result = await unleashed.execute_action("complete_sales_order", {"order_guid": GUID}, mock_context)
    assert result.type == ResultType.ACTION
    verification = result.result.data["verification"]
    assert verification["status"] == ("mismatch" if business_change else "verified")
    assert verification["requested_fields_not_saved"] == (["SalesOrderLines"] if business_change else [])
    assert sum(call.kwargs["method"] != "GET" for call in mock_context.fetch.call_args_list) == 1
    assert result.result.data["order"]["SalesOrderLines"][0]["LastModifiedOn"] == "/Date(1733184001000)/"
