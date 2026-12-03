"""Opt-in, read-only smoke tests against the user's selected Unleashed company."""

import os

import pytest
import pytest_asyncio
from autohive_integrations_sdk import ExecutionContext, ResultType

from unleashed.unleashed import unleashed

pytestmark = pytest.mark.integration


@pytest_asyncio.fixture
async def live_context():
    api_id = os.environ.get("UNLEASHED_API_ID")
    api_key = os.environ.get("UNLEASHED_API_KEY")
    if not api_id or not api_key:
        pytest.skip("Set UNLEASHED_API_ID and UNLEASHED_API_KEY to run live read-only tests.")
    async with ExecutionContext(
        auth={"auth_type": "Custom", "credentials": {"api_id": api_id, "api_key": api_key}}
    ) as context:
        yield context


async def test_connected_company(live_context):
    result = await unleashed.get_connected_account(live_context)
    assert result.type == ResultType.CONNECTED_ACCOUNT
    assert result.result.organization


async def test_company_currency(live_context):
    result = await unleashed.execute_action("get_company", {}, live_context)
    assert result.type == ResultType.ACTION, result.result
    assert result.result.data["company"]["BaseCurrencyCode"]


@pytest.mark.parametrize(
    "action,field,env_var",
    [
        ("list_sales_orders", "custom_order_status", "UNLEASHED_TEST_CUSTOM_STATUS"),
        ("list_stock_on_hand", "warehouse_name", "UNLEASHED_TEST_WAREHOUSE_NAME"),
    ],
)
async def test_space_filter(live_context, action, field, env_var):
    value = os.environ.get(env_var)
    if not value:
        pytest.skip(f"Set {env_var} to an existing space-containing value for live regression checks.")
    result = await unleashed.execute_action(action, {field: value, "page_size": 5}, live_context)
    assert result.type == ResultType.ACTION, result.result


@pytest.mark.parametrize(
    "action",
    [
        "list_products",
        "list_stock_on_hand",
        "list_product_prices",
        "list_customers",
        "list_sales_orders",
        "list_warehouses",
        "list_currencies",
        "list_taxes",
        "list_payment_terms",
        "list_sales_order_statuses",
        "list_customer_delivery_addresses",
        "list_customer_types",
        "list_sell_price_tiers",
        "list_delivery_methods",
        "list_shipping_companies",
        "list_salespersons",
        "list_sales_order_groups",
        "list_sales_invoices",
        "list_sales_quotes",
        "list_sales_shipments",
    ],
)
async def test_read_action(live_context, action):
    inputs = (
        {} if action in {"list_currencies", "list_sales_order_statuses", "list_sell_price_tiers"} else {"page_size": 1}
    )
    result = await unleashed.execute_action(action, inputs, live_context)
    assert result.type == ResultType.ACTION, result.result
    assert isinstance(result.result.data["items"], list)
