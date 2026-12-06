"""Read-only live test. Requires a current OAuth token and its store prefix."""

import pytest
import pytest_asyncio
from uuid import uuid4
from autohive_integrations_sdk import ExecutionContext
from autohive_integrations_sdk.integration import ResultType

from lightspeed_integration import lightspeed_integration as lightspeed
from write_actions import _write_request

pytestmark = pytest.mark.integration


@pytest_asyncio.fixture
async def live_context(env_credentials):
    access_token = env_credentials("LIGHTSPEED_ACCESS_TOKEN")
    domain_prefix = env_credentials("LIGHTSPEED_DOMAIN_PREFIX")
    if not access_token or not domain_prefix:
        pytest.skip("Set LIGHTSPEED_ACCESS_TOKEN and LIGHTSPEED_DOMAIN_PREFIX to run the live test.")
    async with ExecutionContext(
        auth={"auth_type": "PlatformOauth2", "credentials": {"access_token": access_token}},
        metadata={"domain_prefix": domain_prefix},
    ) as context:
        yield context


async def test_get_connected_retailer(live_context):
    result = await lightspeed.execute_action("get_retailer", {}, live_context)
    assert result.type == ResultType.ACTION
    retailer = result.result.data["retailer"]
    assert retailer["id"]
    assert retailer["name"]
    assert retailer["domain_prefix"] == live_context.metadata["domain_prefix"]


async def execute(live_context, action, inputs):
    result = await lightspeed.execute_action(action, inputs, live_context)
    assert result.type == ResultType.ACTION, getattr(result.result, "message", "Action failed")
    return result.result.data


@pytest.mark.parametrize(
    "action,key",
    [
        ("list_outlets", "outlets"),
        ("list_products", "products"),
        ("list_inventory", "inventory"),
        ("list_suppliers", "suppliers"),
        ("list_stock_orders", "stock_orders"),
    ],
)
async def test_live_versioned_lists(live_context, action, key):
    first = await execute(live_context, action, {"page_size": 2})
    assert isinstance(first[key], list)
    assert first["count"] == len(first[key])
    assert first["source_count"] >= first["count"]
    if first["next_after"] is not None:
        second = await execute(live_context, action, {"page_size": 2, "after": first["next_after"]})
        assert second["next_after"] is None or second["next_after"] > first["next_after"]


@pytest.mark.parametrize("action,key", [("search_sales", "sales"), ("search_customers", "customers")])
async def test_live_searches(live_context, action, key):
    first = await execute(live_context, action, {"page_size": 2})
    assert isinstance(first[key], list)
    assert first["count"] == len(first[key])
    assert first["total_count"] >= first["count"]
    if first["next_offset"] is not None:
        assert first["next_offset"] == len(first[key])
        second = await execute(live_context, action, {"page_size": 2, "offset": first["next_offset"]})
        assert isinstance(second[key], list)
        assert second["count"] == len(second[key])
        assert {item["id"] for item in first[key]}.isdisjoint(item["id"] for item in second[key])
        assert second["next_offset"] is None or second["next_offset"] == first["next_offset"] + len(second[key])


async def first_record(live_context, action, key):
    data = await execute(live_context, action, {"page_size": 1})
    if not data[key]:
        pytest.skip(f"Demo store has no records for {action}; no test records were created.")
    return data[key][0]


async def test_live_get_product(live_context):
    product = await first_record(live_context, "list_products", "products")
    data = await execute(live_context, "get_product", {"product_id": product["id"]})
    assert data["product"]["id"] == product["id"]
    assert "includes" in data


async def test_live_exact_sku_lookup(live_context):
    product = await first_record(live_context, "list_products", "products")
    assert product.get("sku"), "Demo product is missing its SKU"
    data = await execute(live_context, "list_products", {"sku": product["sku"]})
    assert any(item["id"] == product["id"] for item in data["products"])
    assert data["next_after"] is None


async def test_live_inventory_product_filter(live_context):
    product = await first_record(live_context, "list_products", "products")
    data = await execute(live_context, "list_inventory", {"product_id": product["id"], "page_size": 2})
    assert all(item["product_id"] == product["id"] for item in data["inventory"])


async def test_live_sales_nz_time_filters(live_context):
    data = await execute(
        live_context,
        "search_sales",
        {
            "date_from": "2026-12-03T00:00:00+13:00",
            "date_to": "2026-12-04T00:00:00+13:00",
            "time_from": "09:00",
            "time_to": "17:00",
            "timezone": "Pacific/Auckland",
            "page_size": 2,
        },
    )
    assert isinstance(data["sales"], list)


async def test_live_get_product_family(live_context):
    product = await first_record(live_context, "list_products", "products")
    assert product.get("family_id"), "Product is missing its family_id"
    data = await execute(live_context, "get_product_family", {"product_family_id": product["family_id"]})
    assert data["product_family"]["id"] == product["family_id"]
    assert data["product_family"]["products"]


async def test_live_get_sale(live_context):
    sale = await first_record(live_context, "search_sales", "sales")
    data = await execute(live_context, "get_sale", {"sale_id": sale["id"]})
    assert data["sale"]["id"] == sale["id"]


async def test_live_get_customer(live_context):
    customer = await first_record(live_context, "search_customers", "customers")
    data = await execute(live_context, "get_customer", {"customer_id": customer["id"]})
    assert data["customer"]["id"] == customer["id"]


async def test_live_get_stock_order(live_context):
    order = await first_record(live_context, "list_stock_orders", "stock_orders")
    data = await execute(live_context, "get_stock_order", {"stock_order_id": order["id"], "products_page_size": 2})
    assert data["stock_order"]["id"] == order["id"]
    assert data["stock_order"]["type"] == "SUPPLIER"
    assert isinstance(data["products"], list)


@pytest.fixture
def write_context(live_context, env_credentials):
    expected = env_credentials("LIGHTSPEED_WRITE_TEST_DOMAIN_PREFIX")
    if not expected:
        pytest.skip("Set LIGHTSPEED_WRITE_TEST_DOMAIN_PREFIX for deliberate demo-store writes.")
    if expected != live_context.metadata["domain_prefix"]:
        pytest.fail("Write-test target does not match the connected store.")
    return live_context


@pytest_asyncio.fixture
async def created_test_customer(write_context):
    marker = uuid4().hex
    data = await execute(
        write_context,
        "create_customer",
        {
            "customer": {
                "first_name": "AutohiveTest",
                "last_name": marker,
                "email": f"autohive-test-{marker}@example.invalid",
                "note": "Autohive integration test",
                "physical_postcode": "0110",
                "do_not_email": True,
                "enable_promotional_sms": False,
            }
        },
    )
    customer = data["customer"]
    try:
        yield customer
    finally:
        await _write_request(write_context, f"/customers/{customer['id']}", "DELETE")


@pytest.mark.destructive
async def test_create_customer_live(write_context, created_test_customer):
    customer = created_test_customer
    data = await execute(write_context, "get_customer", {"customer_id": customer["id"]})
    assert data["customer"]["first_name"] == "AutohiveTest"
    assert data["customer"]["physical_postcode"] == "0110"
    assert data["customer"]["do_not_email"] is True


@pytest.mark.destructive
async def test_update_customer_live(write_context, created_test_customer):
    customer = created_test_customer
    data = await execute(
        write_context,
        "update_customer",
        {
            "customer_id": customer["id"],
            "changes": {"email": None, "company_name": "Autohive Test Updated"},
        },
    )
    assert data["customer"]["id"] == customer["id"]
    persisted = (await execute(write_context, "get_customer", {"customer_id": customer["id"]}))["customer"]
    assert persisted["company_name"] == "Autohive Test Updated"
    assert persisted["email"] is None
    assert persisted["last_name"] == customer["last_name"]
    assert persisted["note"] == "Autohive integration test"
    assert persisted["physical_postcode"] == "0110"
    assert persisted["do_not_email"] is True
    assert persisted["enable_promotional_sms"] is False


@pytest.mark.destructive
async def test_create_stock_order_live(write_context):
    product = await first_record(write_context, "list_products", "products")
    family = await execute(write_context, "get_product_family", {"product_family_id": product["family_id"]})
    if family["product_family"]["classification"] == "COMPOSITE":
        pytest.skip("First demo product is composite; no stock order was created.")
    outlet = await first_record(write_context, "list_outlets", "outlets")
    reference = "AH-TEST-" + uuid4().hex
    order_id = None
    try:
        result = await lightspeed.execute_action(
            "create_stock_order",
            {
                "name": "Autohive integration test " + reference,
                "reference": reference,
                "outlet_id": outlet["id"],
                "products": [{"product_id": product["id"], "count": 1, "cost": 0}],
            },
            write_context,
        )
        if result.type == ResultType.ACTION:
            order_id = result.result.data["stock_order"]["id"]
        else:
            # A failed item request can leave a known OPEN order. Clean it up too.
            import re

            match = re.match(r"Stock order ([0-9a-f-]{36}) was created", getattr(result.result, "message", ""))
            if match:
                order_id = match.group(1)
        assert result.type == ResultType.ACTION, getattr(result.result, "message", "Action failed")
        data = await execute(write_context, "get_stock_order", {"stock_order_id": order_id})
        assert data["stock_order"]["status"] == "OPEN"
        assert data["stock_order"]["type"] == "SUPPLIER"
        assert data["stock_order"]["reference"] == reference
        assert any(item["product_id"] == product["id"] for item in data["products"])
    finally:
        if order_id:
            await _write_request(write_context, f"/consignments/{order_id}", "DELETE")
