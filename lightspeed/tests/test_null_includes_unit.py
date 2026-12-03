"""Related product records can be absent, null, or an object."""

from urllib.parse import parse_qs, urlsplit

import pytest
from autohive_integrations_sdk import FetchResponse
from autohive_integrations_sdk.integration import ResultType

from lightspeed_integration import lightspeed_integration as lightspeed

pytestmark = pytest.mark.unit

RECORD_ID = "11111111-1111-1111-1111-111111111111"


@pytest.mark.parametrize(
    "action,inputs,key",
    [
        ("get_product_family", {"product_family_id": RECORD_ID}, "product_family"),
        ("list_products", {"sku": "TEST-SKU"}, "products"),
    ],
)
@pytest.mark.parametrize("related", [{}, {"includes": None}, {"includes": {}}])
async def test_product_reads_accept_absent_or_empty_includes(lightspeed_context, action, inputs, key, related):
    record = {"id": RECORD_ID, "version": 19, "sku": "TEST-SKU"}
    lightspeed_context.fetch.return_value = FetchResponse(status=200, headers={}, data={"data": record, **related})

    result = await lightspeed.execute_action(action, inputs, lightspeed_context)

    assert result.type == ResultType.ACTION
    assert result.result.data["includes"] == {}
    assert result.result.data[key] == ([record] if key == "products" else record)
    query = parse_qs(urlsplit(lightspeed_context.fetch.call_args.args[0]).query)
    assert "includes[]" not in query
    if action == "list_products":
        assert query == {"sku": ["TEST-SKU"]}
        assert result.result.data["next_after"] is None


@pytest.mark.parametrize("related", [[], "invalid", 0, False])
async def test_product_family_rejects_non_object_includes(lightspeed_context, related):
    lightspeed_context.fetch.return_value = FetchResponse(
        status=200, headers={}, data={"data": {"id": RECORD_ID}, "includes": related}
    )

    result = await lightspeed.execute_action("get_product_family", {"product_family_id": RECORD_ID}, lightspeed_context)

    assert result.type == ResultType.ACTION_ERROR
    assert result.result.message == "Lightspeed returned invalid related records."
