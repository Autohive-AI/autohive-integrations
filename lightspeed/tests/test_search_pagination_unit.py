"""Regression tests for offset-based sale and customer searches."""

from urllib.parse import parse_qs, urlsplit

import pytest
from autohive_integrations_sdk import FetchResponse
from autohive_integrations_sdk.integration import ResultType

from lightspeed_integration import lightspeed_integration as lightspeed

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("action,key", [("search_sales", "sales"), ("search_customers", "customers")])
@pytest.mark.parametrize("start_offset", [0, 3])
async def test_search_pages_transmit_offsets_and_return_distinct_records(lightspeed_context, action, key, start_offset):
    records = [{"id": f"{number:08d}-1111-1111-1111-111111111111"} for number in range(1, 4)]
    pages = {start_offset: records[:2], start_offset + 2: records[2:]}

    async def fetch_page(url, **kwargs):
        params = parse_qs(urlsplit(url).query)
        assert urlsplit(url).path == "/api/2026-10/search"
        assert kwargs["method"] == "GET"
        assert params["type"] == [key]
        assert params["page_size"] == ["2"]
        assert "offset" in params
        offset = int(params["offset"][0])
        assert offset in pages
        return FetchResponse(
            status=200,
            headers={},
            data={
                "data": pages[offset],
                "total_count": start_offset + 3,
                "page_info": {"has_next_page": offset == start_offset},
            },
        )

    lightspeed_context.fetch.side_effect = fetch_page
    first = await lightspeed.execute_action(action, {"offset": start_offset, "page_size": 2}, lightspeed_context)
    assert first.type == ResultType.ACTION
    first_page = first.result.data
    assert first_page[key] == records[:2]
    assert first_page["count"] == 2
    assert first_page["next_offset"] == start_offset + 2

    second = await lightspeed.execute_action(
        action, {"offset": first_page["next_offset"], "page_size": 2}, lightspeed_context
    )
    assert second.type == ResultType.ACTION
    second_page = second.result.data
    assert second_page[key] == records[2:]
    assert second_page["count"] == 1
    assert second_page["next_offset"] is None
    assert first_page["total_count"] == second_page["total_count"] == start_offset + 3
    assert {record["id"] for record in first_page[key]}.isdisjoint(record["id"] for record in second_page[key])
    assert [parse_qs(urlsplit(call.args[0]).query)["offset"] for call in lightspeed_context.fetch.await_args_list] == [
        [str(start_offset)],
        [str(start_offset + 2)],
    ]
