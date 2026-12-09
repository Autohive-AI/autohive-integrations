"""
Unit tests for the Google Ads integration.

Uses a real GoogleAdsClient so request messages are the library's real proto types,
with only the service calls mocked.

Run with:
    pytest google-ads/tests/test_google_ads_unit.py -m unit
"""

import os
import sys
import importlib.util
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4
from unittest.mock import MagicMock, patch

import pytest
from autohive_integrations_sdk import ResultType
from google.ads.googleads.client import GoogleAdsClient
from google.auth.credentials import AnonymousCredentials
from google.auth.exceptions import RefreshError

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import google_ads as google_ads_module  # noqa: E402
from google_ads import _to_campaign_date_time, google_ads  # noqa: E402

pytestmark = pytest.mark.unit

AUTH = {"auth_type": "PlatformOauth2", "credentials": {"access_token": uuid4().hex}}
CAMPAIGN_INPUTS = {
    "login_customer_id": "1111111111",
    "customer_id": "2222222222",
    "campaign_name": "Test Campaign",
    "budget_amount_micros": 10_000_000,
}


@pytest.fixture
def ads_client():
    """Real offline client with mocked services; captures the operations sent to each mutate call."""
    client = GoogleAdsClient(
        credentials=AnonymousCredentials(),
        use_proto_plus=True,
        version="v24",
    )

    budget_service = MagicMock(name="CampaignBudgetService")
    budget_service.mutate_campaign_budgets.return_value.results = [
        MagicMock(resource_name="customers/2222222222/campaignBudgets/1")
    ]
    campaign_service = MagicMock(name="CampaignService")
    campaign_service.mutate_campaigns.return_value.results = [
        MagicMock(resource_name="customers/2222222222/campaigns/3")
    ]
    ga_service = MagicMock(name="GoogleAdsService")
    ga_service.search.return_value = [_customer_row("Pacific/Auckland")]
    ad_group_service = MagicMock(name="AdGroupService")
    ad_group_service.ad_group_path.return_value = "customers/2222222222/adGroups/5"
    ad_group_ad_service = MagicMock(name="AdGroupAdService")
    ad_group_ad_service.mutate_ad_group_ads.return_value.results = [
        MagicMock(resource_name="customers/2222222222/adGroupAds/5~7")
    ]
    services = {
        "CampaignBudgetService": budget_service,
        "CampaignService": campaign_service,
        "GoogleAdsService": ga_service,
        "AdGroupService": ad_group_service,
        "AdGroupAdService": ad_group_ad_service,
    }
    client.get_service = lambda name, **kwargs: services[name]

    with patch.object(google_ads_module, "_get_google_ads_client", return_value=client):
        yield SimpleNamespace(
            budget=budget_service, campaign=campaign_service, ga=ga_service, ad_group_ad=ad_group_ad_service
        )


def _customer_row(time_zone):
    row = MagicMock(name="GoogleAdsRow")
    row.customer.time_zone = time_zone
    return row


def _freeze_utc_now(value):
    """Patches the module's datetime so now() returns the given UTC moment."""

    class FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            frozen = datetime.fromisoformat(value).replace(tzinfo=timezone.utc)
            return frozen.astimezone(tz) if tz else frozen.replace(tzinfo=None)

    return patch.object(google_ads_module, "datetime", FrozenDatetime)


def _sent_campaign(campaign_service):
    operations = campaign_service.mutate_campaigns.call_args.kwargs["operations"]
    return operations[0].create


# ---- _to_campaign_date_time ----


@pytest.mark.parametrize(
    "value, time_of_day, expected",
    [
        ("20261110", "00:00:00", "2026-11-10 00:00:00"),
        ("2026-11-10", "23:59:59", "2026-11-10 23:59:59"),
        (" 2026-11-10 ", "00:00:00", "2026-11-10 00:00:00"),
        ("2026-11-10 08:30:00", "00:00:00", "2026-11-10 08:30:00"),
        ("2026-12-1 8:05:00", "00:00:00", "2026-12-01 08:05:00"),
        ("2026-12-1", "00:00:00", "2026-12-01 00:00:00"),
        (20261110, "00:00:00", "2026-11-10 00:00:00"),
    ],
)
def test_to_campaign_date_time_converts(value, time_of_day, expected):
    assert _to_campaign_date_time(value, time_of_day) == expected


@pytest.mark.parametrize("value", ["10/11/2026", "2026-13-01", "", "tomorrow"])
def test_to_campaign_date_time_rejects_invalid(value):
    with pytest.raises(ValueError, match="Invalid date"):
        _to_campaign_date_time(value, "00:00:00")


# ---- create_campaign ----


async def test_create_campaign_sets_date_time_fields(make_context, ads_client):
    inputs = {**CAMPAIGN_INPUTS, "start_date": "20261201", "end_date": "2026-12-31"}

    result = await google_ads.execute_action("create_campaign", inputs, make_context(auth=AUTH))

    assert result.type == ResultType.ACTION
    assert result.result.data["campaign_id"] == "3"
    campaign = _sent_campaign(ads_client.campaign)
    assert campaign.start_date_time == "2026-12-01 00:00:00"
    assert campaign.end_date_time == "2026-12-31 23:59:59"
    ads_client.ga.search.assert_not_called()


@pytest.mark.parametrize(
    "utc_now, time_zone, expected_start, expected_end",
    [
        # 21:00 UTC is already 10:00 the next day in Auckland.
        ("2026-11-09T21:00:00", "Pacific/Auckland", "2026-11-11 00:00:00", "2027-11-11 23:59:59"),
        # 05:00 UTC is still 21:00 the previous day in Los Angeles.
        ("2026-11-10T05:00:00", "America/Los_Angeles", "2026-11-10 00:00:00", "2027-11-10 23:59:59"),
    ],
)
async def test_create_campaign_defaults_use_account_time_zone(
    make_context, ads_client, utc_now, time_zone, expected_start, expected_end
):
    ads_client.ga.search.return_value = [_customer_row(time_zone)]

    with _freeze_utc_now(utc_now):
        result = await google_ads.execute_action("create_campaign", CAMPAIGN_INPUTS, make_context(auth=AUTH))

    assert result.type == ResultType.ACTION
    campaign = _sent_campaign(ads_client.campaign)
    assert campaign.start_date_time == expected_start
    assert campaign.end_date_time == expected_end


async def test_create_campaign_default_end_follows_start_date(make_context, ads_client):
    inputs = {**CAMPAIGN_INPUTS, "start_date": "2028-03-01"}

    result = await google_ads.execute_action("create_campaign", inputs, make_context(auth=AUTH))

    assert result.type == ResultType.ACTION
    campaign = _sent_campaign(ads_client.campaign)
    assert campaign.start_date_time == "2028-03-01 00:00:00"
    assert campaign.end_date_time == "2029-03-01 23:59:59"


async def test_create_campaign_normalises_unpadded_dates(make_context, ads_client):
    inputs = {**CAMPAIGN_INPUTS, "start_date": "2026-12-1 00:00:00", "end_date": "2026-12-02"}

    result = await google_ads.execute_action("create_campaign", inputs, make_context(auth=AUTH))

    assert result.type == ResultType.ACTION
    campaign = _sent_campaign(ads_client.campaign)
    assert campaign.start_date_time == "2026-12-01 00:00:00"
    assert campaign.end_date_time == "2026-12-02 23:59:59"


@pytest.mark.parametrize(
    "date_inputs, error",
    [
        ({"start_date": "01/12/2026"}, "Invalid date"),
        ({"start_date": "2026-12-31", "end_date": "2026-12-01"}, "must be before end_date"),
        ({"start_date": "2026-12-01 23:59:59", "end_date": "2026-11-30"}, "must be before end_date"),
    ],
)
async def test_create_campaign_bad_dates_create_no_budget(make_context, ads_client, date_inputs, error):
    inputs = {**CAMPAIGN_INPUTS, **date_inputs}

    result = await google_ads.execute_action("create_campaign", inputs, make_context(auth=AUTH))

    assert result.type == ResultType.ACTION_ERROR
    assert error in result.result.message

    ads_client.budget.mutate_campaign_budgets.assert_not_called()
    ads_client.campaign.mutate_campaigns.assert_not_called()


@pytest.mark.parametrize("action", ["retrieve_campaign_metrics", "retrieve_keyword_metrics"])
async def test_failed_report_returns_safe_action_error(make_context, ads_client, action):
    ads_client.ga.search.side_effect = RefreshError("sensitive provider response")
    inputs = {"login_customer_id": "1111111111", "customer_id": "2222222222", "date_ranges": ["LAST_7_DAYS"]}

    if action == "retrieve_keyword_metrics":
        inputs.update(campaign_ids=[], ad_group_ids=[])

    result = await google_ads.execute_action(action, inputs, make_context(auth=AUTH))

    assert result.type == ResultType.ACTION_ERROR
    assert "Reconnect your Google Ads account" in result.result.message
    assert "sensitive provider response" not in result.result.message


# ---- create_responsive_search_ad ----

RSA_INPUTS = {
    "login_customer_id": "1111111111",
    "customer_id": "2222222222",
    "ad_group_id": "5",
    "headlines": ["Headline one", "Headline two", "Headline three"],
    "descriptions": ["Description one.", "Description two."],
    "final_url": "https://example.com",
}


def _sent_rsa(ad_group_ad_service):
    operations = ad_group_ad_service.mutate_ad_group_ads.call_args.kwargs["operations"]
    return operations[0].create.ad.responsive_search_ad


async def test_create_rsa_sends_text_at_the_limit_unchanged(make_context, ads_client):
    headline = "H" * 30
    description = "D" * 90
    inputs = {
        **RSA_INPUTS,
        "headlines": [headline, "Headline two", "Headline three"],
        "descriptions": [description, "Description two."],
        "path1": "P" * 15,
    }

    result = await google_ads.execute_action("create_responsive_search_ad", inputs, make_context(auth=AUTH))

    assert result.type == ResultType.ACTION
    rsa = _sent_rsa(ads_client.ad_group_ad)
    assert rsa.headlines[0].text == headline
    assert rsa.descriptions[0].text == description
    assert rsa.path1 == "P" * 15


@pytest.mark.parametrize(
    "overrides, expected",
    [
        ({"headlines": ["H" * 31, "Headline two", "Headline three"]}, "headline 1 is 31 characters (max 30)"),
        ({"descriptions": ["Description one.", "D" * 95]}, "description 2 is 95 characters (max 90)"),
        ({"path1": "P" * 16}, "path1 is 16 characters (max 15)"),
        ({"path2": "P" * 20}, "path2 is 20 characters (max 15)"),
    ],
)
async def test_create_rsa_rejects_over_limit_text_instead_of_truncating(make_context, ads_client, overrides, expected):
    inputs = {**RSA_INPUTS, **overrides}

    result = await google_ads.execute_action("create_responsive_search_ad", inputs, make_context(auth=AUTH))

    assert result.type == ResultType.ACTION_ERROR
    assert expected in result.result.message
    ads_client.ad_group_ad.mutate_ad_group_ads.assert_not_called()


async def test_create_rsa_names_every_over_limit_item(make_context, ads_client):
    inputs = {
        **RSA_INPUTS,
        "headlines": ["H" * 31, "Headline two", "H" * 33],
        "descriptions": ["D" * 91, "Description two."],
    }

    result = await google_ads.execute_action("create_responsive_search_ad", inputs, make_context(auth=AUTH))

    assert result.type == ResultType.ACTION_ERROR
    for expected in ("headline 1 is 31", "headline 3 is 33", "description 1 is 91"):
        assert expected in result.result.message
    for text in (*inputs["headlines"], *inputs["descriptions"], AUTH["credentials"]["access_token"]):
        assert text not in result.result.message
    ads_client.ad_group_ad.mutate_ad_group_ads.assert_not_called()


@pytest.mark.parametrize(
    "field, text, expected_length, limit",
    [
        ("headlines", "界" * 16, 32, 30),
        ("headlines", "A" * 29 + "界", 31, 30),
        ("descriptions", "界" * 46, 92, 90),
        ("path1", "界" * 8, 16, 15),
        ("path2", "A" * 14 + "界", 16, 15),
        ("path2", "Ａ" * 8, 16, 15),
    ],
)
async def test_create_rsa_rejects_double_width_over_limit(
    make_context, ads_client, field, text, expected_length, limit
):
    inputs = {**RSA_INPUTS, "path1": "valid"}
    inputs[field] = [text, *inputs[field][1:]] if field in ("headlines", "descriptions") else text

    result = await google_ads.execute_action("create_responsive_search_ad", inputs, make_context(auth=AUTH))

    assert result.type == ResultType.ACTION_ERROR
    assert f"is {expected_length} characters (max {limit})" in result.result.message
    assert text not in result.result.message
    ads_client.ad_group_ad.mutate_ad_group_ads.assert_not_called()


async def test_create_rsa_preserves_mixed_width_text_at_limits_and_maximum_asset_counts(make_context, ads_client):
    inputs = {
        **RSA_INPUTS,
        "headlines": ["界" * 14 + "AB", "ｱ" * 30, "é" * 30, *[f"Headline {i}" for i in range(12)]],
        "descriptions": ["界" * 44 + "AB", "Description two", "Description three", "Description four"],
        "path1": "界" * 7 + "A",
        "path2": "Ａ" * 7 + "B",
    }

    result = await google_ads.execute_action("create_responsive_search_ad", inputs, make_context(auth=AUTH))

    assert result.type == ResultType.ACTION
    rsa = _sent_rsa(ads_client.ad_group_ad)
    assert [asset.text for asset in rsa.headlines] == inputs["headlines"]
    assert [asset.text for asset in rsa.descriptions] == inputs["descriptions"]
    assert rsa.path1 == inputs["path1"]
    assert rsa.path2 == inputs["path2"]


@pytest.mark.parametrize(
    "field, text",
    [
        ("headlines", "Buy {KeyWord:Chocolate} Online Now"),
        ("headlines", "Free Shipping in {LOCATION(City):Your City}"),
        ("headlines", "Luxury cruise to {CUSTOMIZER.Destination:Venus}"),
        ("headlines", 'Sale ends in {COUNTDOWN("2027/12/31 23:59:59","en-US",5)}'),
        ("headlines", 'Sale ends in {GLOBAL_COUNTDOWN("2027/12/31 23:59:59","en-US",5)}'),
        ("descriptions", "A" * 70 + " {CUSTOMIZER.Destination:Venus}"),
        ("path1", "{keyword:deals}"),
        ("path2", "{keyword:specials}"),
    ],
)
async def test_create_rsa_defers_dynamic_text_validation_to_google(make_context, ads_client, field, text):
    inputs = {**RSA_INPUTS, "path1": "valid"}
    inputs[field] = [text, *inputs[field][1:]] if field in ("headlines", "descriptions") else text

    result = await google_ads.execute_action("create_responsive_search_ad", inputs, make_context(auth=AUTH))

    assert result.type == ResultType.ACTION
    rsa = _sent_rsa(ads_client.ad_group_ad)
    sent_text = getattr(rsa, field)[0].text if field in ("headlines", "descriptions") else getattr(rsa, field)
    assert sent_text == text


@pytest.mark.parametrize(
    "overrides, expected",
    [
        ({"headlines": ["One", "Two"]}, "At least 3 headlines"),
        ({"descriptions": ["One"]}, "At least 2 descriptions"),
        ({"headlines": ["X" * 31, "Two", "Three"]}, "headline 1 is 31"),
        ({"headlines": ["{not_a_google_expression}" + "X" * 31, "Two", "Three"]}, "headline 1 is"),
        ({"ad_group_id": ""}, "ad_group_id"),
    ],
)
async def test_create_rsa_rejects_invalid_inputs_before_client_creation(make_context, overrides, expected):
    with patch.object(google_ads_module, "_get_google_ads_client") as create_client:
        result = await google_ads.execute_action(
            "create_responsive_search_ad", {**RSA_INPUTS, **overrides}, make_context(auth=AUTH)
        )

    assert result.type == ResultType.ACTION_ERROR
    assert expected in result.result.message
    create_client.assert_not_called()


async def test_create_rsa_valid_inputs_still_authenticate(make_context):
    with patch(
        "google_ads._get_google_ads_client",
        side_effect=RefreshError("sensitive provider response"),
    ):
        result = await google_ads.execute_action("create_responsive_search_ad", RSA_INPUTS, make_context(auth=AUTH))

    assert result.type == ResultType.ACTION_ERROR
    assert "Reconnect your Google Ads account" in result.result.message
    assert "sensitive provider response" not in result.result.message


# ---- Responsive Search Ad asset counts ----


@pytest.mark.parametrize("headline_count, description_count", [(3, 2), (15, 2), (3, 4), (15, 4)])
async def test_rsa_preserves_all_valid_assets(make_context, ads_client, headline_count, description_count):
    inputs = {
        "login_customer_id": "1111111111",
        "customer_id": "2222222222",
        "ad_group_id": "3",
        "headlines": [f"Headline {i}" for i in range(headline_count)],
        "descriptions": [f"Description {i}" for i in range(description_count)],
        "final_url": "https://example.com",
    }
    result = await google_ads.execute_action("create_responsive_search_ad", inputs, make_context(auth=AUTH))
    assert result.type == ResultType.ACTION
    ads_client.ad_group_ad.mutate_ad_group_ads.assert_called_once()
    operation = ads_client.ad_group_ad.mutate_ad_group_ads.call_args.kwargs["operations"][0]
    ad = operation.create.ad.responsive_search_ad
    assert [asset.text for asset in ad.headlines] == inputs["headlines"]
    assert [asset.text for asset in ad.descriptions] == inputs["descriptions"]


@pytest.mark.parametrize("field, count", [("headlines", 16), ("descriptions", 5)])
async def test_rsa_rejects_excess_assets(make_context, ads_client, field, count):
    inputs = {
        "login_customer_id": "1111111111",
        "customer_id": "2222222222",
        "ad_group_id": "3",
        "headlines": [f"Headline {i}" for i in range(3)],
        "descriptions": [f"Description {i}" for i in range(2)],
        "final_url": "https://example.com",
        field: [f"Asset {i}" for i in range(count)],
    }
    result = await google_ads.execute_action("create_responsive_search_ad", inputs, make_context(auth=AUTH))
    assert result.type == ResultType.VALIDATION_ERROR
    assert field in str(result.result)
    ads_client.ad_group_ad.mutate_ad_group_ads.assert_not_called()


# ---- Platform-managed OAuth ----


def test_import_without_authentication_environment_variables(monkeypatch):
    for key in list(os.environ):
        if key.startswith(("ADWORDS_", "GOOGLE_ADS_")):
            monkeypatch.delenv(key)
    spec = importlib.util.spec_from_file_location("google_ads_without_env", google_ads_module.__file__)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.google_ads is not None


def test_client_uses_platform_access_token_without_refresh_or_developer_credentials():
    token = AUTH["credentials"]["access_token"]
    with patch("google.oauth2.credentials.Credentials.refresh") as refresh:
        client = google_ads_module._get_google_ads_client(token, "1111111111")
        headers = {}
        client.credentials.before_request(MagicMock(), "POST", "https://googleads.googleapis.com", headers)
        client.get_service("GoogleAdsService")

    assert headers["authorization"] == f"Bearer {token}"
    assert client.credentials.refresh_token is None
    assert client.credentials.client_id is None
    assert client.credentials.client_secret is None
    assert client.developer_token is None
    assert client.login_customer_id == "1111111111"
    assert client.version == "v24"
    refresh.assert_not_called()


@pytest.mark.parametrize("credentials", [{}, {"refresh_token": uuid4().hex}, {"access_token": ""}])  # nosec B105
@pytest.mark.parametrize(
    "action, inputs",
    [("get_accessible_accounts", {}), ("create_campaign", CAMPAIGN_INPUTS)],
)
async def test_actions_require_platform_access_token(make_context, action, inputs, credentials):
    with patch.object(google_ads_module, "_get_google_ads_client") as create_client:
        result = await google_ads.execute_action(
            action, inputs, make_context(auth={"auth_type": "PlatformOauth2", "credentials": credentials})
        )

    assert result.type == ResultType.ACTION_ERROR
    assert "Access token is required" in result.result.message
    create_client.assert_not_called()


@pytest.mark.parametrize(
    "strategy, field, option",
    [
        ("MAXIMIZE_CLICKS", "target_spend", "cpc_bid_ceiling_micros"),
        ("TARGET_SPEND", "target_spend", "target_spend_micros"),
        ("MAXIMIZE_CONVERSIONS", "maximize_conversions", "target_cpa_micros"),
    ],
)
@pytest.mark.parametrize("constraint", [None, 1_500_000])
async def test_create_campaign_automated_bidding(make_context, ads_client, strategy, field, option, constraint):
    inputs = {**CAMPAIGN_INPUTS, "bidding_strategy": strategy, "start_date": "2026-12-10"}
    if constraint is not None:
        inputs[option] = constraint

    result = await google_ads.execute_action("create_campaign", inputs, make_context(auth=AUTH))

    assert result.type == ResultType.ACTION
    campaign = _sent_campaign(ads_client.campaign)
    assert campaign._pb.WhichOneof("campaign_bidding_strategy") == field
    assert getattr(getattr(campaign, field), option) == (constraint or 0)
    ads_client.campaign.mutate_campaigns.assert_called_once()


@pytest.fixture
def live_test_module():
    spec = importlib.util.spec_from_file_location(
        "google_ads_live_tests", os.path.join(os.path.dirname(__file__), "test_google_ads_integration.py")
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("manager", [False, True])
def test_live_account_discovery_selects_client_and_preserves_login(live_test_module, make_context, manager):
    client = MagicMock()
    client.get_service.return_value.list_accessible_customers.return_value.resource_names = ["customers/111"]
    root = SimpleNamespace(customer=SimpleNamespace(id=111, manager=manager))
    child = SimpleNamespace(customer_client=SimpleNamespace(id=222))
    service = client.get_service.return_value
    service.search.side_effect = [[root], [child]]
    with patch.object(google_ads_module, "_get_google_ads_client", return_value=client) as factory:
        result = live_test_module.discover_account_inputs(google_ads_module, make_context(auth=AUTH))
    assert result == {"customer_id": "222" if manager else "111", "login_customer_id": "111"}
    assert factory.call_args.args == (AUTH["credentials"]["access_token"], "111")
    assert service.search.call_count == (2 if manager else 1)
    if manager:
        assert "customer_client.manager = FALSE" in service.search.call_args.kwargs["query"]
        assert "customer_client.status = 'ENABLED'" in service.search.call_args.kwargs["query"]


def test_live_account_discovery_reports_missing_client(live_test_module, make_context):
    client = MagicMock()
    client.get_service.return_value.list_accessible_customers.return_value.resource_names = ["customers/111"]
    client.get_service.return_value.search.return_value = []
    with patch.object(google_ads_module, "_get_google_ads_client", return_value=client):
        with pytest.raises(pytest.fail.Exception, match="No enabled client account"):
            live_test_module.discover_account_inputs(google_ads_module, make_context(auth=AUTH))


def test_live_account_override_does_not_discover(live_test_module):
    credentials = {"GOOGLE_ADS_TEST_CUSTOMER_ID": "222", "GOOGLE_ADS_TEST_LOGIN_CUSTOMER_ID": "111"}
    with patch.object(live_test_module, "discover_account_inputs") as discover:
        result = live_test_module.account_inputs.__wrapped__(credentials.get, None)
    assert result == {"customer_id": "222", "login_customer_id": "111"}
    discover.assert_not_called()


def test_live_account_fixture_discovers_when_ids_unset(live_test_module, make_context):
    expected = {"customer_id": "222", "login_customer_id": "111"}
    context = make_context(auth=AUTH)
    with patch.object(live_test_module, "discover_account_inputs", return_value=expected) as discover:
        result = live_test_module.account_inputs.__wrapped__(lambda _: None, (google_ads, context))
    assert result == expected
    discover.assert_called_once_with(google_ads_module, context)


@pytest.mark.parametrize("key", ["GOOGLE_ADS_TEST_CUSTOMER_ID", "GOOGLE_ADS_TEST_LOGIN_CUSTOMER_ID"])
def test_live_account_fixture_rejects_partial_override(live_test_module, key):
    with pytest.raises(pytest.fail.Exception, match="Set both"):
        live_test_module.account_inputs.__wrapped__({key: "111"}.get, None)
