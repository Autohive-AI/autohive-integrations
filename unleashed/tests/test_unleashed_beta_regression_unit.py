"""Regressions for space filters, real-shaped GET records and safe provider diagnostics."""

import base64
import copy
import hashlib
import hmac
import importlib
from urllib.parse import quote, urlsplit, unquote

import pytest
from autohive_integrations_sdk import FetchResponse, HTTPError, ResultType

from unleashed.unleashed import unleashed

module = importlib.import_module("unleashed.unleashed")
pytestmark = pytest.mark.unit
GUID = "00000000-0000-4000-8000-000000000006"


def ok(data):
    return FetchResponse(status=200, headers={}, data=copy.deepcopy(data))


@pytest.mark.parametrize(
    "action,inputs,expected",
    [
        (
            "list_sales_orders",
            {"custom_order_status": "Awaiting Assem", "page_size": 5},
            "customOrderStatus=Awaiting%20Assem&pageSize=5",
        ),
        (
            "list_stock_on_hand",
            {"warehouse_name": "Example Warehouse", "page_size": 5},
            "warehouseName=Example%20Warehouse&pageSize=5",
        ),
        (
            "list_sales_orders",
            {"custom_order_status": "AwaitingPayment", "page_size": 5},
            "customOrderStatus=AwaitingPayment&pageSize=5",
        ),
        ("list_products", {"search": "A+B & C", "page_size": 5}, "product=A%2BB+%26+C&pageSize=5"),
    ],
)
async def test_space_filters_have_explicit_uri_escaping(mock_context, action, inputs, expected):
    mock_context.fetch.return_value = ok({"Items": []})
    result = await unleashed.execute_action(action, inputs, mock_context)
    assert result.type == ResultType.ACTION
    call = mock_context.fetch.call_args
    query = urlsplit(call.args[0]).query
    # A literal plus in data is escaped; spaces are always percent escapes.
    expected = expected.replace("+%26+", "%20%26%20")
    assert query == expected
    signature = base64.b64encode(
        hmac.new(b"test-unleashed-key", unquote(expected).encode(), hashlib.sha256).digest()
    ).decode()
    assert call.kwargs["headers"]["api-auth-signature"] == signature


async def test_customer_notes_update_excludes_nulls_and_readonly_nested_fields(mock_context):
    current = {
        "Guid": GUID,
        "CustomerCode": "TEST",
        "CustomerName": "Test Customer",
        "Notes": "Original",
        "Currency": {
            "CurrencyCode": "NZD",
            "Guid": GUID,
            "Description": "New Zealand Dollars",
            "DefaultBuyRate": None,
            "LastModifiedOn": "/Date(1704067200000)/",
        },
        "PaymentTerm": "On Delivery",
        "TaxRate": None,
        "CreditLimit": None,
        "DiscountRate": None,
        "HasCreditLimit": False,
        "Taxable": True,
        "StopCredit": False,
        "DefaultWarehouse": None,
        "Salesperson": None,
        "SellPriceTierReference": None,
        "ContactFirstName": None,
        "ContactLastName": None,
        "Email": None,
        "PhoneNumber": None,
        "MobileNumber": None,
        "DDINumber": "",
        "Contacts": [],
        "CreatedOn": "/Date(1704067200000)/",
        "LastModifiedBy": "someone",
        "Addresses": [
            {
                "AddressType": "Postal",
                "AddressName": "Office",
                "City": "Auckland",
                "Guid": GUID,
                "IsDefault": True,
                "DeliveryInstruction": "Reception",
                "LastModifiedOn": "/Date(1704067200000)/",
            }
        ],
    }
    snapshot = copy.deepcopy(current)
    mock_context.fetch.side_effect = [
        ok(current),
        ok({**current, "Notes": "Updated"}),
        ok({**current, "Notes": "Updated"}),
    ]
    result = await unleashed.execute_action(
        "update_customer",
        {
            "customer_guid": GUID,
            "customer": {"Notes": "Updated"},
        },
        mock_context,
    )
    assert result.type == ResultType.ACTION
    body = write_call(mock_context).kwargs["json"]
    assert body == {
        "Guid": GUID,
        "CustomerCode": "TEST",
        "CustomerName": "Test Customer",
        "Notes": "Updated",
        "Currency": {"CurrencyCode": "NZD", "Guid": GUID},
        "PaymentTerm": "On Delivery",
        "HasCreditLimit": False,
        "Taxable": True,
        "StopCredit": False,
        "Addresses": [
            {
                "AddressType": "Postal",
                "AddressName": "Office",
                "City": "Auckland",
                "DeliveryInstruction": "Reception",
            }
        ],
    }
    assert current == snapshot


async def test_order_put_is_a_header_dto_not_a_get_or_create_record(mock_context):
    current = {
        "Guid": GUID,
        "OrderStatus": "Parked",
        "ExchangeRate": 1,
        "DiscountRate": 0,
        "Comments": None,
        "CustomerRef": "TEST-REF",
        "RequiredDate": "/Date(1704067200000)/",
        "OrderDate": "/Date(1704067200000)/",
        "OrderNumber": "SO-TEST",
        "CreatedBy": "someone",
        "Customer": {"Guid": GUID},
        "Currency": {"CurrencyCode": "NZD"},
        "Tax": {
            "TaxCode": "G.S.T.",
            "TaxRate": 0.15,
            "Guid": "00000000-0000-0000-0000-000000000000",
            "Description": "GST",
            "Obsolete": False,
        },
        "Warehouse": {
            "WarehouseCode": "MAIN",
            "WarehouseName": "Example Warehouse",
            "Guid": GUID,
            "LastModifiedOn": "/Date(1704067200000)/",
        },
        "TaxRate": 0.15,
        "SubTotal": 1,
        "TaxTotal": 0.15,
        "Total": 1.15,
        "SalesOrderLines": [{"Product": {"ProductCode": "WIDGET"}, "OrderQuantity": 1}],
        "Salesperson": None,
        "DeliveryContact": None,
        "DeliveryName": None,
    }
    mock_context.fetch.side_effect = [
        ok(current),
        ok({**current, "Comments": "Updated"}),
        ok({**current, "Comments": "Updated"}),
    ]
    result = await unleashed.execute_action(
        "update_sales_order",
        {
            "order_guid": GUID,
            "order": {"Comments": "Updated"},
        },
        mock_context,
    )
    assert result.type == ResultType.ACTION
    body = write_call(mock_context).kwargs["json"]
    assert body == {
        "OrderStatus": "Parked",
        "ExchangeRate": 1,
        "DiscountRate": 0,
        "Comments": "Updated",
        "CustomerRef": "TEST-REF",
        "RequiredDate": "2024-01-01T00:00:00+00:00",
        "OrderDate": "2024-01-01T00:00:00+00:00",
        "Tax": {"TaxCode": "G.S.T.", "TaxRate": 0.15},
        "Warehouse": {"WarehouseCode": "MAIN", "Guid": GUID},
    }


@pytest.mark.parametrize("guid", [None, ""])
async def test_explicit_delivery_contact_clear_survives_normalization(mock_context, guid):
    current = {
        "OrderDate": "2024-12-02",
        "OrderStatus": "Parked",
        "RequiredDate": "2024-12-15",
        "ExchangeRate": 1,
        "Tax": {"TaxRate": 0},
        "Warehouse": {"WarehouseCode": "MAIN"},
        "DeliveryContact": {"Guid": GUID, "FirstName": "Jane"},
    }
    mock_context.fetch.return_value = ok(current)
    result = await unleashed.execute_action(
        "update_sales_order",
        {
            "order_guid": GUID,
            "order": {"DeliveryContact": {"Guid": guid}},
        },
        mock_context,
    )
    assert result.type == ResultType.ACTION
    assert write_call(mock_context).kwargs["json"]["DeliveryContact"] == {"Guid": None}


async def test_incomplete_order_get_does_not_send_invalid_put(mock_context):
    mock_context.fetch.return_value = ok(
        {
            "OrderDate": "2024-12-02",
            "OrderStatus": "Parked",
            "RequiredDate": "2024-12-15",
            "ExchangeRate": 1,
            "Tax": None,
            "Warehouse": None,
        }
    )
    result = await unleashed.execute_action(
        "update_sales_order",
        {
            "order_guid": GUID,
            "order": {"Comments": "New"},
        },
        mock_context,
    )
    assert result.type == ResultType.ACTION_ERROR
    assert "Tax, Warehouse" in result.result.message
    mock_context.fetch.assert_awaited_once()


@pytest.mark.parametrize(
    "data",
    [
        {"ErrorDescription": "Warehouse is required.", "Items": [{"Description": "ignored record"}]},
        {"Errors": [{"Message": "Warehouse is required."}]},
        '{"Message":"Warehouse is required."}',
    ],
)
async def test_provider_validation_is_useful_without_whole_response(mock_context, data):
    mock_context.fetch.side_effect = HTTPError(400, "opaque", data)
    result = await unleashed.execute_action("list_products", {}, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    assert "Warehouse is required." in result.result.message
    assert "ignored record" not in result.result.message


async def test_error_redacts_raw_and_encoded_credentials(mock_context):
    secret = "private key+value"  # nosec B105
    mock_context.auth["credentials"]["api_key"] = secret
    mock_context.fetch.side_effect = HTTPError(
        500,
        "opaque",
        {
            "ErrorDescription": f"Invalid payload {secret} {quote(secret, safe='')} test-unleashed-id",
        },
    )
    result = await unleashed.execute_action("list_products", {}, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    assert "[redacted]" in result.result.message
    assert secret not in result.result.message and quote(secret, safe="") not in result.result.message
    assert "test-unleashed-id" not in result.result.message


async def test_403_is_not_reported_as_definitive_credentials_problem(mock_context):
    mock_context.fetch.side_effect = HTTPError(403, "opaque")
    result = await unleashed.execute_action("list_products", {}, mock_context)
    assert "encoding/signing" in result.result.message
    assert "does not prove" in result.result.message


async def test_company_action_exposes_authoritative_currency(mock_context):
    company = {"Guid": GUID, "CompanyName": "Test Company", "BaseCurrencyCode": "NZD", "DefaultTaxRate": 0.15}
    mock_context.fetch.return_value = ok({"Items": [company]})
    result = await unleashed.execute_action("get_company", {}, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data == {"company": company, "integration_version": unleashed.config.version}


@pytest.mark.parametrize("data", [{"Items": []}, {"Items": [{}, {}]}, {"wrong": True}])
async def test_company_action_does_not_invent_metadata(mock_context, data):
    mock_context.fetch.return_value = ok(data)
    result = await unleashed.execute_action("get_company", {}, mock_context)
    assert result.type == ResultType.ACTION_ERROR


def write_call(context):
    return next(call for call in reversed(context.fetch.call_args_list) if call.kwargs.get("method") in {"POST", "PUT"})
