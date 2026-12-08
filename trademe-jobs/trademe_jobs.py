"""Employer-owned Trade Me Jobs positions using bring-your-own OAuth credentials."""

from copy import deepcopy
import json
from pathlib import Path
from urllib.parse import quote
import re

from autohive_integrations_sdk import (
    ActionError,
    ActionHandler,
    ActionResult,
    ExecutionContext,
    HTTPError,
    Integration,
)

trademe_jobs = Integration.load(str(Path(__file__).with_name("config.json")))
API_HOSTS = {
    "sandbox": "https://api.tmsandbox.co.nz",
    "production": "https://api.trademe.co.nz",
}


def oauth_header(consumer_key, consumer_secret, token=None, token_secret=None, **parameters):
    """Match the existing Trade Me integration's OAuth PLAINTEXT HTTPS signing."""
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


def validation_details(response_data, sensitive_values=()):
    """Select validation fields only, redact request values/credentials, and bound output."""
    if isinstance(response_data, str):
        try:
            response_data = json.loads(response_data)
        except ValueError:
            return ""
    selected = []

    def visit(value, depth=0):
        if depth > 4:
            return
        if isinstance(value, dict):
            for key in (
                "ErrorDescription",
                "Code",
                "UserDescription",
                "Message",
                "FieldName",
                "Error",
                "Errors",
                "ValidationErrors",
            ):
                if key in value:
                    visit(value[key], depth + 1)
        elif isinstance(value, list):
            for item in value[:8]:
                visit(item, depth + 1)
        elif isinstance(value, (str, int)):
            text = str(value)
            if "<" not in text and ">" not in text:
                selected.append(text)

    visit(response_data)
    details = "; ".join(dict.fromkeys(selected))
    for value in sorted((str(v) for v in sensitive_values if v), key=len, reverse=True):
        for token in (value, quote(value, safe="~")):
            details = details.replace(token, "[REDACTED]")
    details = re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", "[REDACTED EMAIL]", details)
    return " ".join(details.split())[:1200]


def api_error(status, response_data=None, sensitive_values=(), destination=""):
    messages = {
        400: "Trade Me rejected the request.",
        401: "Trade Me authentication failed. Check credentials and environment.",
        403: "Trade Me denied access. Check Jobs access and MyTradeMeRead/MyTradeMeWrite permissions.",
        404: "Trade Me could not find the position, or it is not accessible to this account.",
        429: "Trade Me rate limit reached. Try again later.",
    }
    message = f"HTTP {status}: " + messages.get(status, "Trade Me request failed.")
    if destination:
        message += f" Destination: {destination}."
    if status in (400, 403):
        details = validation_details(response_data, sensitive_values)
        if details:
            message += " Trade Me validation: " + details
    return ActionError(message=message)


def api_environment(context):
    """Normal connections use production; only the test harness opts into sandbox."""
    return "sandbox" if context.metadata.get("trademe_jobs_sandbox") is True else "production"


def action_result(context, *, data):
    environment = api_environment(context)
    return ActionResult(data={**data, "connection": {"environment": environment, "api_host": API_HOSTS[environment]}})


def request_values(value):
    if isinstance(value, dict):
        return [s for v in value.values() for s in request_values(v)]
    if isinstance(value, list):
        return [s for v in value for s in request_values(v)]
    return [value] if isinstance(value, str) and len(value) > 3 else []


async def request(context: ExecutionContext, path, *, method="GET", params=None, body=None, collection=False):
    credentials = context.auth["credentials"]
    environment = api_environment(context)
    fields = ("consumer_key", "consumer_secret", "access_token", "access_token_secret")
    if any(not credentials.get(field) for field in fields):
        return ActionError(message="Supply consumer key, consumer secret, access token and access token secret.")
    headers = {
        "Authorization": oauth_header(*(credentials[field] for field in fields)),
        "Accept": "application/json",
    }
    kwargs = {"method": method, "headers": headers, "params": params or {}}
    if body is not None:
        kwargs["json"] = body
    try:
        response = await context.fetch(f"{API_HOSTS[environment]}/v1/{path}.json", **kwargs)
    except HTTPError as error:
        return api_error(
            error.status,
            error.response_data,
            [*(credentials[field] for field in fields), *request_values(body)],
            f"{environment} ({API_HOSTS[environment]})",
        )
    if response.status >= 400:
        return api_error(
            response.status,
            response.data,
            [*(credentials[field] for field in fields), *request_values(body)],
            f"{environment} ({API_HOSTS[environment]})",
        )
    if not isinstance(response.data, (dict, list) if collection else dict):
        return ActionError(message="Trade Me returned an invalid response. Expected a JSON object.")
    return response.data


@trademe_jobs.action("list_positions")
class ListPositionsAction(ActionHandler):
    async def execute(self, inputs, context):
        params = {"page": int(inputs.get("page", 1)), "rows": int(inputs.get("rows", 20))}
        filters = {
            "archived": inputs.get("archived"),
            "current": inputs.get("current"),
            "company_id": inputs.get("company_id"),
        }
        for field, value in filters.items():
            if value is not None:
                params[field] = str(value).lower() if isinstance(value, bool) else int(value)
        data = await request(context, "Jobs/Positions", params=params)
        if isinstance(data, ActionError):
            return data
        if not all(key in data for key in ("TotalCount", "Page", "PageSize")):
            return ActionError(message="Trade Me returned incomplete pagination information.")
        return action_result(
            context,
            data={
                "positions": data.get("List") or [],
                "total_count": data["TotalCount"],
                "page": data["Page"],
                "page_size": data["PageSize"],
                "counts": data.get("Counts") or {},
            },
        )


@trademe_jobs.action("get_position")
class GetPositionAction(ActionHandler):
    async def execute(self, inputs, context):
        data = await request(context, f"Jobs/Positions/{int(inputs['position_id'])}")
        if isinstance(data, ActionError):
            return data
        return action_result(context, data={"position": data})


TOP_FIELDS = (
    "Title",
    "PublishedState",
    "PositionCompanyName",
    "CategoryIds",
    "PayType",
    "PayMin",
    "PayMax",
    "EmploymentType",
    "EmploymentDurationType",
    "Locations",
    "IsEntryLevel",
    "IsWorkFromHome",
    "DraftId",
)
LISTING_FIELDS = (
    "PositionListingId",
    "ShortDescription",
    "ReferenceId",
    "PayAndBenefits",
    "ContactDetails",
    "Descriptions",
    "Promotions",
    "PhotoIds",
    "VideoKey",
    "SalaryOptIn",
)


def clean_listing(value):
    """Copy writable fields only, dropping read-only listing and branding response metadata."""
    listing = {k: deepcopy(v) for k, v in value.items() if k in LISTING_FIELDS and v is not None}
    video = value.get("Video")
    if "VideoKey" not in listing and isinstance(video, dict) and video.get("VideoKey") is not None:
        listing["VideoKey"] = video["VideoKey"]
    if "Promotions" in listing:
        promo = listing["Promotions"]
        promo = {
            k: v
            for k, v in promo.items()
            if k in ("BundleType", "PromotionData", "EnabledPromotions") and v is not None
        }
        if "PromotionData" in promo:
            data = promo["PromotionData"]
            data = {k: v for k, v in data.items() if k in ("Branding", "BulletPoints") and v is not None}
            if "Branding" in data:
                data["Branding"] = [
                    {k: v for k, v in item.items() if k in ("BrandingId", "BrandingType")} for item in data["Branding"]
                ]
            promo["PromotionData"] = data
        listing["Promotions"] = promo
    return listing


def writable_position(existing, *, changes=None):
    body = {k: deepcopy(v) for k, v in existing.items() if k in TOP_FIELDS and v is not None}
    listings = existing.get("Listings") or []
    # Historical ads are not resubmitted as new live ads. Preserve the live ad, or the single draft ad.
    selected = [item for item in listings if item.get("IsLive")] or (listings if len(listings) == 1 else [])
    if listings and not selected and changes:
        ids = {item.get("PositionListingId") for item in changes}
        selected = [item for item in listings if item.get("PositionListingId") in ids]
        if not selected:
            raise ValueError("Select an existing PositionListingId when multiple historical ads exist.")
    if listings and not selected:
        raise ValueError("Multiple historical listings exist. Supply position_listings explicitly to select content.")
    if selected:
        body["PositionListings"] = [clean_listing(item) for item in selected]
    return body


def merge_listing(existing, changes):
    result = deepcopy(existing)
    for key, value in changes.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = merge_listing(result[key], value)
        else:
            result[key] = deepcopy(value)
    return result


def position_body(inputs, existing=None, *, state="Draft"):
    body = writable_position(existing, changes=inputs.get("position_listings")) if existing else {}
    fields = {
        "Title": inputs.get("title"),
        "PositionCompanyName": inputs.get("company_name"),
        "CategoryIds": inputs.get("category_ids"),
        "PayType": inputs.get("pay_type"),
        "PayMin": inputs.get("pay_min"),
        "PayMax": inputs.get("pay_max"),
        "EmploymentType": inputs.get("employment_type"),
        "EmploymentDurationType": inputs.get("employment_duration_type"),
        "IsEntryLevel": inputs.get("is_entry_level"),
        "IsWorkFromHome": inputs.get("is_work_from_home"),
    }
    body.update({k: v for k, v in fields.items() if v is not None})
    district_ids = inputs.get("district_ids")
    if district_ids is not None:
        body["Locations"] = [{"DistrictId": value} for value in district_ids]
    changes = inputs.get("position_listings")
    if changes is not None:
        originals = body.get("PositionListings", [])
        merged = []
        for listing in changes:
            match = next(
                (
                    v
                    for v in originals
                    if listing.get("PositionListingId") is not None
                    and v.get("PositionListingId") == listing["PositionListingId"]
                ),
                None,
            )
            if match is None and len(originals) == 1 and len(changes) == 1 and "PositionListingId" not in listing:
                match = originals[0]
            merged.append(merge_listing(match or {}, listing))
        body["PositionListings"] = merged
    body["PublishedState"] = state
    if not body.get("Title"):
        raise ValueError("A position title is required.")
    if body.get("PayMin") is not None and body.get("PayMax") is not None and body["PayMin"] > body["PayMax"]:
        raise ValueError("Minimum pay cannot exceed maximum pay.")
    if state == "External" and not body.get("PositionListings"):
        raise ValueError("Publishing requires position_listings with the ad content and application details.")
    return body


async def validate_position_request(payload, context):
    existing = None
    position_id = payload.get("position_id")
    if position_id is not None:
        position_id = int(position_id)
        existing = await request(context, f"Jobs/Positions/{position_id}")
        if isinstance(existing, ActionError):
            return existing
    state = payload.get("published_state", (existing or {}).get("PublishedState", "Draft"))
    try:
        body = position_body(payload, existing, state=state)
    except ValueError as error:
        return ActionError(message=str(error))
    path = "Jobs/Positions" if position_id is None else f"Jobs/Positions/{position_id}"
    data = await request(context, path, method="POST", params={"dry_run": "true"}, body=body)
    if isinstance(data, ActionError):
        return data
    return action_result(context, data={"response": data, "dry_run": True})


def position_inputs(inputs):
    """Read common position fields explicitly; omission means preserve existing values."""
    values = {
        "title": inputs.get("title"),
        "company_name": inputs.get("company_name"),
        "category_ids": inputs.get("category_ids"),
        "pay_type": inputs.get("pay_type"),
        "pay_min": inputs.get("pay_min"),
        "pay_max": inputs.get("pay_max"),
        "employment_type": inputs.get("employment_type"),
        "employment_duration_type": inputs.get("employment_duration_type"),
        "is_entry_level": inputs.get("is_entry_level"),
        "is_work_from_home": inputs.get("is_work_from_home"),
        "district_ids": inputs.get("district_ids"),
        "position_listings": inputs.get("position_listings"),
    }
    return {key: value for key, value in values.items() if value is not None}


@trademe_jobs.action("validate_position")
class ValidatePositionAction(ActionHandler):
    async def execute(self, inputs, context):
        payload = position_inputs(inputs)
        payload["position_id"] = inputs.get("position_id")
        if inputs.get("published_state") is not None:
            payload["published_state"] = inputs.get("published_state")
        return await validate_position_request(payload, context)


async def lookup(context, path, key, params=None):
    data = await request(context, path, collection=True, params=params)
    if isinstance(data, ActionError):
        return data
    return action_result(context, data={key: data})


@trademe_jobs.action("list_companies")
class ListCompaniesAction(ActionHandler):
    async def execute(self, inputs, context):
        return await lookup(context, "Jobs/Companies", "companies")


@trademe_jobs.action("create_company")
class CreateCompanyAction(ActionHandler):
    async def execute(self, inputs, context):
        company_name = inputs["company_name"].strip()
        if not company_name:
            return ActionError(message="Company name must not be blank.")
        # This endpoint has no documented dry-run switch. It can return an existing company.
        data = await request(context, "Jobs/Companies", method="POST", body={"CompanyName": company_name})
        if isinstance(data, ActionError):
            return data
        if not isinstance(data.get("CompanyId"), int) or data["CompanyId"] <= 0:
            return ActionError(message="Trade Me returned an invalid company response: missing positive CompanyId.")
        return action_result(context, data={"company": data})


@trademe_jobs.action("get_job_categories")
class GetJobCategoriesAction(ActionHandler):
    async def execute(self, inputs, context):
        return await lookup(context, "categories/jobs", "categories")


@trademe_jobs.action("get_job_locations")
class GetJobLocationsAction(ActionHandler):
    async def execute(self, inputs, context):
        return await lookup(context, "localities", "locations")


@trademe_jobs.action("get_job_listing_options")
class GetJobListingOptionsAction(ActionHandler):
    async def execute(self, inputs, context):
        options = {}
        for key, endpoint in (
            ("employment_types", "EmploymentTypes"),
            ("employment_duration_types", "EmploymentDurationTypes"),
            ("pay_types", "PayTypes"),
            ("application_modes", "PreferredApplicationModes"),
        ):
            data = await request(context, f"Jobs/Catalogue/{endpoint}", collection=True)
            if isinstance(data, ActionError):
                return data
            options[key] = data
        return action_result(context, data={"options": options})


@trademe_jobs.action("list_position_packages")
class ListPositionPackagesAction(ActionHandler):
    async def execute(self, inputs, context):
        params = {
            "category_id": inputs.get("category_id"),
            "position_id": inputs.get("position_id"),
            "return_metadata": inputs.get("return_metadata", True),
        }
        params = {k: str(v).lower() if isinstance(v, bool) else int(v) for k, v in params.items() if v is not None}
        return await lookup(context, "Jobs/Catalogue/PositionPackages", "packages", params)
