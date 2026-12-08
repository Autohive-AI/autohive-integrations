"""Read Trade Me account data, seller listings, and property listings with OAuth 1.0a."""

from pathlib import Path
from urllib.parse import quote

from autohive_integrations_sdk import (
    ActionError,
    ActionHandler,
    ActionResult,
    ExecutionContext,
    HTTPError,
    Integration,
)

trademe = Integration.load(str(Path(__file__).with_name("config.json")))

API_HOSTS = {
    "sandbox": "https://api.tmsandbox.co.nz",
    "production": "https://api.trademe.co.nz",
}


def oauth_header(consumer_key, consumer_secret, token=None, token_secret=None, **parameters):
    """Encode the OAuth PLAINTEXT signing key, then each header value (RFC 5849)."""
    signature = f"{quote(consumer_secret, safe='~')}&{quote(token_secret or '', safe='~')}"
    values = {
        "oauth_consumer_key": consumer_key,
        "oauth_signature_method": "PLAINTEXT",
        "oauth_signature": signature,
        **parameters,
    }
    if token:
        values["oauth_token"] = token
    return "OAuth " + ", ".join(f'{key}="{quote(value, safe="~")}"' for key, value in values.items())


def api_error(status):
    """Return a useful error without exposing provider bodies or request headers."""
    if status in (401, 403):
        return ActionError(
            message=(
                "Trade Me denied access. Check the credentials, required permissions, "
                "and application approval for this API."
            )
        )
    if status == 429:
        return ActionError(message="Trade Me rate limit reached. Try again after the hourly limit resets.")
    if status == 400:
        return ActionError(message="Trade Me rejected the request. Check the inputs and listing ownership.")
    if status == 404:
        return ActionError(message="Trade Me could not find the requested resource.")
    return ActionError(message=f"Trade Me request failed (HTTP {status}).")


def api_environment(context):
    """Normal connections use production; only the test harness opts into sandbox."""
    return "sandbox" if context.metadata.get("trademe_sandbox") is True else "production"


async def get(context: ExecutionContext, path: str, params=None, expected_type=dict):
    credentials = context.auth["credentials"]
    host = API_HOSTS[api_environment(context)]
    headers = {
        "Authorization": oauth_header(
            credentials["consumer_key"],
            credentials["consumer_secret"],
            credentials["access_token"],
            credentials["access_token_secret"],
        ),
        "Accept": "application/json",
    }
    try:
        response = await context.fetch(f"{host}/v1/{path}.json", method="GET", headers=headers, params=params or {})
    except HTTPError as error:
        return api_error(error.status)
    if response.status >= 400:
        return api_error(response.status)
    if not isinstance(response.data, expected_type):
        shape = "array" if expected_type is list else "object"
        return ActionError(message=f"Trade Me returned an invalid response. Expected a JSON {shape}.")
    return response.data


async def list_items(context, inputs, resource, default_filter):
    data = await get(
        context,
        f"MyTradeMe/{resource}/{inputs.get('filter', default_filter)}",
        {"page": int(inputs.get("page", 1)), "rows": int(inputs.get("rows", 50))},
    )
    if isinstance(data, ActionError):
        return data
    return ActionResult(
        data={
            "items": data.get("List") or [],
            "total_count": data["TotalCount"],
            "page": data["Page"],
            "page_size": data["PageSize"],
        }
    )


@trademe.action("get_profile")
class GetProfileAction(ActionHandler):
    async def execute(self, inputs, context):
        data = await get(context, "MyTradeMe/Summary")
        if isinstance(data, ActionError):
            return data
        return ActionResult(data={"profile": data})


@trademe.action("list_selling_items")
class ListSellingItemsAction(ActionHandler):
    async def execute(self, inputs, context):
        return await list_items(context, inputs, "SellingItems", "All")


@trademe.action("list_sold_items")
class ListSoldItemsAction(ActionHandler):
    async def execute(self, inputs, context):
        return await list_items(context, inputs, "SoldItems", "Last45Days")


@trademe.action("list_unsold_items")
class ListUnsoldItemsAction(ActionHandler):
    async def execute(self, inputs, context):
        return await list_items(context, inputs, "UnsoldItems", "Last45Days")


@trademe.action("get_selling_listing")
class GetSellingListingAction(ActionHandler):
    async def execute(self, inputs, context):
        data = await get(context, f"Selling/Listings/{int(inputs['listing_id'])}")
        if isinstance(data, ActionError):
            return data
        return ActionResult(data={"listing": data})


async def search_properties(context, inputs, resource):
    for name in ("price", "bedrooms", "bathrooms"):
        minimum, maximum = inputs.get(f"{name}_min"), inputs.get(f"{name}_max")
        if minimum is not None and maximum is not None and minimum > maximum:
            return ActionError(message=f"{name}_min must not exceed {name}_max.")
    params = {"page": 1, "rows": 50, **inputs}
    for key, value in params.items():
        # aiohttp query parameters do not accept Python booleans.
        if isinstance(value, bool):
            params[key] = str(value).lower()
        # JSON Schema accepts whole-number floats for integer fields.
        elif isinstance(value, float) and value.is_integer():
            params[key] = int(value)
    data = await get(context, f"Search/Property/{resource}", params)
    if isinstance(data, ActionError):
        return data
    return ActionResult(
        data={
            "items": data.get("List") or [],
            "total_count": data["TotalCount"],
            "total_count_truncated": data.get("TotalCountTruncated", False),
            "page": data["Page"],
            "page_size": data["PageSize"],
        }
    )


@trademe.action("search_residential_properties")
class SearchResidentialPropertiesAction(ActionHandler):
    async def execute(self, inputs, context):
        return await search_properties(context, inputs, "Residential")


@trademe.action("search_rental_properties")
class SearchRentalPropertiesAction(ActionHandler):
    async def execute(self, inputs, context):
        return await search_properties(context, inputs, "Rental")


@trademe.action("search_commercial_properties")
class SearchCommercialPropertiesAction(ActionHandler):
    async def execute(self, inputs, context):
        return await search_properties(context, inputs, "CommercialSale")


@trademe.action("get_property_listing")
class GetPropertyListingAction(ActionHandler):
    async def execute(self, inputs, context):
        data = await get(context, f"Listings/{int(inputs['listing_id'])}", {"increment_view_count": "false"})
        if isinstance(data, ActionError):
            return data
        if data.get("AreaOfBusiness") not in (2, "Property"):
            return ActionError(message="Trade Me did not return a property listing for this listing ID.")
        return ActionResult(data={"listing": data})


@trademe.action("get_property_locations")
class GetPropertyLocationsAction(ActionHandler):
    async def execute(self, inputs, context):
        data = await get(context, "Localities", expected_type=list)
        if isinstance(data, ActionError):
            return data
        region_id, district_id = inputs.get("region"), inputs.get("district")
        locations = []
        for region in data:
            if region_id is not None and region["LocalityId"] != region_id:
                continue
            if district_id is not None:
                districts = [item for item in region.get("Districts") or [] if item["DistrictId"] == district_id]
                if not districts:
                    continue
                region = {**region, "Districts": districts}
            locations.append(region)
        return ActionResult(data={"locations": locations})
