"""Real-workflow guarantees: accepted writes, independent verification and pricing context."""

import copy

import pytest
from autohive_integrations_sdk import FetchResponse, HTTPError, ResultType

from unleashed.unleashed import unleashed

pytestmark = pytest.mark.unit
GUID = "00000000-0000-4000-8000-000000000001"
CUSTOMER = {"Guid": GUID, "CustomerCode": "CUSTOMER", "CustomerName": "Example Ltd", "Notes": "Before"}
ORDER = {
    "OrderDate": "2024-12-02",
    "Guid": GUID,
    "OrderStatus": "Parked",
    "ExchangeRate": 1,
    "Tax": {"TaxRate": 0.15},
    "Warehouse": {"WarehouseCode": "MAIN"},
    "RequiredDate": None,
    "Comments": None,
}


def ok(data):
    return FetchResponse(200, {}, copy.deepcopy(data))


async def test_notes_update_is_verified_and_audit_changes_are_expected(mock_context):
    before = {
        **CUSTOMER,
        "LastModifiedOn": "/Date(1)/",
        "Currency": {"CurrencyCode": "NZD", "LastModifiedOn": "/Date(1)/"},
    }
    after = {
        **before,
        "Notes": "After",
        "LastModifiedOn": "/Date(2)/",
        "Currency": {"CurrencyCode": "NZD", "LastModifiedOn": "/Date(2)/"},
    }
    mock_context.fetch.side_effect = [ok(before), ok(after), ok(after)]
    result = await unleashed.execute_action(
        "update_customer", {"customer_guid": GUID, "customer": {"Notes": "After"}}, mock_context
    )
    assert result.type == ResultType.ACTION
    assert result.result.data["verification"]["status"] == "verified"
    assert result.result.data["verification"]["unexpected_business_changes"] == []
    assert [c.kwargs["method"] for c in mock_context.fetch.call_args_list] == ["GET", "POST", "GET"]


async def test_accepted_write_followed_by_failed_read_is_not_reported_as_failed_write(mock_context):
    mock_context.fetch.side_effect = [ok(CUSTOMER), ok({**CUSTOMER, "Notes": "After"}), HTTPError(503, "Unavailable")]
    result = await unleashed.execute_action(
        "update_customer", {"customer_guid": GUID, "customer": {"Notes": "After"}}, mock_context
    )
    assert result.type == ResultType.ACTION
    verification = result.result.data["verification"]
    assert verification["write_status"] == "accepted" and verification["status"] == "unverified"
    assert "Do not repeat" in verification["message"]
    assert mock_context.fetch.await_count == 3


async def test_customer_update_that_did_not_save_is_flagged(mock_context):
    mock_context.fetch.return_value = ok(CUSTOMER)
    result = await unleashed.execute_action(
        "update_customer", {"customer_guid": GUID, "customer": {"Notes": "After"}}, mock_context
    )
    assert result.type == ResultType.ACTION
    verification = result.result.data["verification"]
    assert verification["status"] == "mismatch"
    assert verification["requested_fields_not_saved"] == ["Notes"]
    assert mock_context.fetch.await_count == 3


async def test_null_to_empty_business_change_is_flagged(mock_context):
    before = {**CUSTOMER, "EmailCC": None}
    after = {**before, "Notes": "After", "EmailCC": ""}
    mock_context.fetch.side_effect = [ok(before), ok(after), ok(after)]
    result = await unleashed.execute_action(
        "update_customer", {"customer_guid": GUID, "customer": {"Notes": "After"}}, mock_context
    )
    assert result.result.data["verification"]["unexpected_business_changes"] == ["EmailCC"]
    assert result.result.data["verification"]["status"] == "mismatch"


async def test_null_order_date_blocks_before_write(mock_context):
    mock_context.fetch.return_value = ok(ORDER)
    result = await unleashed.execute_action(
        "update_sales_order", {"order_guid": GUID, "order": {"Comments": "After"}}, mock_context
    )
    assert result.type == ResultType.ACTION_ERROR
    assert "No write sent" in result.result.message
    mock_context.fetch.assert_awaited_once()


async def test_explicit_delivery_date_allows_real_order_update(mock_context):
    after = {**ORDER, "RequiredDate": "/Date(1734220800000)/", "Comments": "After"}
    mock_context.fetch.side_effect = [ok(ORDER), ok(after), ok(after)]
    result = await unleashed.execute_action(
        "update_sales_order",
        {
            "order_guid": GUID,
            "order": {"RequiredDate": "2024-12-15", "Comments": "After"},
        },
        mock_context,
    )
    assert result.type == ResultType.ACTION
    assert result.result.data["verification"]["status"] == "verified"
    body = mock_context.fetch.call_args_list[1].kwargs["json"]
    assert body["RequiredDate"] == "2024-12-15"
    assert "SalesOrderLines" not in body
    assert body["OrderDate"] == "2024-12-02"


async def test_unintended_order_date_change_is_reported_after_accepted_write(mock_context):
    before = {**ORDER, "RequiredDate": "/Date(1734220800000)/"}
    after = {**before, "RequiredDate": "/Date(1734307200000)/", "Comments": "After"}
    mock_context.fetch.side_effect = [ok(before), ok(after), ok(after)]
    result = await unleashed.execute_action(
        "update_sales_order", {"order_guid": GUID, "order": {"Comments": "After"}}, mock_context
    )
    assert result.type == ResultType.ACTION
    assert result.result.data["verification"]["status"] == "mismatch"
    assert result.result.data["verification"]["unexpected_business_changes"] == ["RequiredDate"]


async def test_create_customer_performs_independent_readback(mock_context):
    created = {**CUSTOMER, "Notes": "Ordinary business note"}
    mock_context.fetch.side_effect = [ok(created), ok(created)]
    result = await unleashed.execute_action("create_customer", {"customer": created}, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data["verification"]["status"] == "verified"
    assert [c.kwargs["method"] for c in mock_context.fetch.call_args_list] == ["POST", "GET"]


async def test_empty_accepted_write_response_is_verified_instead_of_retried(mock_context):
    mock_context.fetch.side_effect = [FetchResponse(204, {}, None), ok(CUSTOMER)]
    result = await unleashed.execute_action("create_customer", {"customer": CUSTOMER}, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data["verification"]["status"] == "verified"
    assert mock_context.fetch.await_count == 2


async def test_server_error_on_write_reports_uncertain_outcome(mock_context):
    mock_context.fetch.side_effect = HTTPError(500, "Error", {"Description": "Could not parse record"})
    result = await unleashed.execute_action("create_customer", {"customer": CUSTOMER}, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    assert "unconfirmed" in result.result.message
    assert "Could not parse record" in result.result.message
    mock_context.fetch.assert_awaited_once()


async def test_pricing_context_is_provider_data_and_does_not_invent_a_quote(mock_context):
    product = {
        "Guid": GUID,
        "ProductCode": "ITEM",
        "DefaultSellPrice": 12.5,
        "SellPriceTier1": 11,
        "ProductGroup": {"GroupName": "Office General"},
    }
    customer = {**CUSTOMER, "Currency": {"CurrencyCode": "GBP"}, "DiscountRate": 0.1, "SellPriceTier": "Wholesale"}
    product_rules = {"Items": [], "Pagination": {"NumberOfPages": 0}}
    group_rules = {"Items": [{"PriceType": "Discount %", "DiscountValue": 0.2}], "Pagination": {"NumberOfPages": 1}}
    mock_context.fetch.side_effect = [ok(product), ok(customer), ok(product_rules), ok(group_rules)]
    result = await unleashed.execute_action("get_product", {"product_guid": GUID, "customer_guid": GUID}, mock_context)
    assert result.type == ResultType.ACTION
    context = result.result.data["pricing_context"]
    assert context["customer_currency"] == "GBP"
    assert context["catalogue_default_sell_price"] == 12.5
    assert context["catalogue_sell_price_tiers"] == {"SellPriceTier1": 11}
    assert context["price_rules_complete"] is True
    assert context["price_rule_sources"][1]["response"] == group_rules
    assert "unit_price" not in context
    assert "%20" in mock_context.fetch.call_args.args[0]


async def test_pricing_rule_pagination_is_explicit(mock_context):
    mock_context.fetch.side_effect = [
        ok({"Guid": GUID, "ProductCode": "ITEM", "DefaultSellPrice": 10}),
        ok(CUSTOMER),
        ok({"Items": [], "Pagination": {"NumberOfPages": 2}}),
    ]
    result = await unleashed.execute_action("get_product", {"product_guid": GUID, "customer_guid": GUID}, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data["pricing_context"]["price_rules_complete"] is False


async def test_other_customers_price_rules_are_not_candidates(mock_context):
    own = {"Customer": {"Guid": GUID}, "CustomerPrice": 10}
    other = {"Customer": {"CustomerCode": "OTHER"}, "CustomerPrice": 1}
    general = {"Customer": None, "MinimumQuantity": 10, "CustomerPrice": 9}
    mock_context.fetch.side_effect = [
        ok({"Guid": GUID, "ProductCode": "ITEM"}),
        ok(CUSTOMER),
        ok({"Items": [own, other, general], "Pagination": {"NumberOfPages": 1}}),
    ]
    result = await unleashed.execute_action("get_product", {"product_guid": GUID, "customer_guid": GUID}, mock_context)
    assert result.type == ResultType.ACTION
    source = result.result.data["pricing_context"]["price_rule_sources"][0]
    assert source["response"]["Items"] == [own, general]
    assert source["excluded_other_customer_rules_in_page"] == 1


async def test_pricing_lookup_error_is_not_treated_as_no_rules(mock_context):
    mock_context.fetch.side_effect = [
        ok({"Guid": GUID, "ProductCode": "ITEM"}),
        ok(CUSTOMER),
        HTTPError(503, "Unavailable"),
    ]
    result = await unleashed.execute_action("get_product", {"product_guid": GUID, "customer_guid": GUID}, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    assert "503" in result.result.message


def ordinary_order():
    return {
        "Guid": GUID,
        "Customer": {"CustomerCode": "CUSTOMER"},
        "Currency": {"CurrencyCode": "EUR"},
        "Warehouse": {"WarehouseCode": "MAIN"},
        "Tax": {"TaxRate": 0.15},
        "TaxRate": 0.15,
        "ExchangeRate": 0.6,
        "RequiredDate": "2024-12-15",
        "SalesOrderLines": [
            {
                "Product": {"ProductCode": "ITEM"},
                "OrderQuantity": 3,
                "UnitPrice": 19.99,
                "DiscountRate": 0.1,
                "TaxRate": 0.15,
            }
        ],
    }


async def test_create_calculates_omitted_amounts_from_real_inputs(mock_context):
    order = ordinary_order()
    saved = {}

    async def provider(url, **kwargs):
        if kwargs["method"] == "POST":
            saved.update(copy.deepcopy(kwargs["json"]))
        return ok(saved)

    mock_context.fetch.side_effect = provider
    result = await unleashed.execute_action("create_sales_order", {"order": order}, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data["verification"]["status"] == "verified"
    assert saved["SubTotal"] == 53.97 and saved["TaxTotal"] == 8.10 and saved["Total"] == 62.07
    assert saved["SalesOrderLines"][0]["LineNumber"] == 1
    assert saved["SalesOrderLines"][0]["LineTotal"] == 53.97
    assert saved["OrderStatus"] == "Parked"
    assert "SubTotal" not in order and "LineNumber" not in order["SalesOrderLines"][0]


@pytest.mark.parametrize("date", ["2000-01-01", "1999-12-31", "2024-02-30", "not-a-date"])
async def test_invalid_required_date_is_rejected_before_create(mock_context, date):
    order = ordinary_order()
    order["RequiredDate"] = date
    result = await unleashed.execute_action("create_sales_order", {"order": order}, mock_context)
    assert result.type in {ResultType.ACTION_ERROR, ResultType.VALIDATION_ERROR}
    mock_context.fetch.assert_not_awaited()


async def test_order_create_requires_an_intended_delivery_date(mock_context):
    order = ordinary_order()
    order.pop("RequiredDate")
    result = await unleashed.execute_action("create_sales_order", {"order": order}, mock_context)
    assert result.type == ResultType.VALIDATION_ERROR
    mock_context.fetch.assert_not_awaited()
