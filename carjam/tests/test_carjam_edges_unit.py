"""Independent option controls, useful errors and malformed provider responses."""

from itertools import product

import pytest
from autohive_integrations_sdk import FetchResponse, HTTPError, RateLimitError, ResultType

from carjam_api import carjam_api

pytestmark = [pytest.mark.unit, pytest.mark.asyncio]

OPTION_PARAMETERS = {
    "include_ppsr": "ppsr",
    "include_ruc_history": "rucs",
    "include_fuel_info": "motfuel",
    "include_warnings": "warnings",
    "include_damage_warnings": "fws",
}
SYNTHETIC_VEHICLE = {"idh": {"vehicle": {"plate": "TEST01", "make": "EXAMPLE"}}}


@pytest.mark.parametrize("option,parameter", OPTION_PARAMETERS.items())
async def test_each_option_enables_only_its_product(mock_context, option, parameter):
    mock_context.fetch.return_value = FetchResponse(200, {}, SYNTHETIC_VEHICLE)
    result = await carjam_api.execute_action("get_vehicle", {"plate": "TEST01", option: True}, mock_context)
    assert result.type == ResultType.ACTION
    params = mock_context.fetch.call_args.kwargs["params"]
    assert {name: params[name] for name in (*OPTION_PARAMETERS.values(), "ppsrh")} == {
        name: "1" if name == parameter else "0" for name in (*OPTION_PARAMETERS.values(), "ppsrh")
    }
    mock_context.fetch.assert_awaited_once()


@pytest.mark.parametrize("enabled", [False, True])
async def test_past_plate_search_is_explicit(mock_context, enabled):
    mock_context.fetch.return_value = FetchResponse(200, {}, SYNTHETIC_VEHICLE)
    result = await carjam_api.execute_action(
        "get_vehicle", {"plate": "TEST01", "include_ppsr": True, "include_past_plate_ppsr": enabled}, mock_context
    )
    assert result.type == ResultType.ACTION
    params = mock_context.fetch.call_args.kwargs["params"]
    assert params["ppsr"] == "1"
    assert params["ppsrh"] == ("1" if enabled else "0")


async def test_unrequested_products_are_not_returned(mock_context):
    mock_context.fetch.return_value = FetchResponse(
        200,
        {},
        {
            **SYNTHETIC_VEHICLE,
            "ppsr": {"private": "SYNTHETIC_PRIVATE_FIELD"},
            "ppsr_details": [{"private": "SYNTHETIC_PRIVATE_FIELD"}],
            "money_owing": {},
            "irh": {},
            "hirh": {},
            "motfuel": {},
            "warnings": [],
            "flood": [],
            "ico": {"owner_name": "SYNTHETIC_PRIVATE_FIELD"},
            "ioh": {},
            "hioh": {},
            "credentials": {"api_key": "SYNTHETIC_PRIVATE_FIELD"},
        },
    )
    result = await carjam_api.execute_action("get_vehicle", {"plate": "TEST01"}, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data["vehicle_data"] == SYNTHETIC_VEHICLE
    assert "SYNTHETIC_PRIVATE_FIELD" not in repr(result.result.data)


@pytest.mark.parametrize(
    "body,expected",
    [
        ({"error": {"code": -1, "scode": "err-invalid-api-key"}}, "rejected the API key"),
        ({"error": {}}, "Check your API access, account balance and usage cap"),
        ({"scode": "undocumented-error", **SYNTHETIC_VEHICLE}, "Check your API access, account balance and usage cap"),
        (
            {"class": "wterror", "message": "SYNTHETIC_PRIVATE_FIELD"},
            "Check your API access, account balance and usage cap",
        ),
    ],
)
async def test_provider_error_shapes_give_actionable_errors(mock_context, body, expected):
    mock_context.fetch.return_value = FetchResponse(200, {}, body)
    result = await carjam_api.execute_action("get_vehicle", {"plate": "TEST01"}, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    assert expected in result.result.message
    assert "SYNTHETIC_PRIVATE_FIELD" not in result.result.message
    mock_context.fetch.assert_awaited_once()


@pytest.mark.parametrize(
    "status,expected",
    [
        (401, "Check the API key and selected environment"),
        (403, "Check Development Connection approval, product access and IP restrictions"),
        (404, "API endpoint was not found"),
        (400, "Check the inputs and API access"),
        (500, "Try again later"),
        (503, "Try again later"),
    ],
)
async def test_http_errors_are_specific_and_do_not_echo_payloads(mock_context, status, expected, capsys, caplog):
    mock_context.fetch.side_effect = HTTPError(
        status,
        "SYNTHETIC_PRIVATE_FIELD",
        {"address": "SYNTHETIC_PRIVATE_FIELD"},
        headers={"Set-Cookie": "SYNTHETIC_PRIVATE_FIELD"},
    )
    result = await carjam_api.execute_action("get_vehicle", {"plate": "TEST01"}, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    assert expected in result.result.message
    captured = capsys.readouterr()
    assert "SYNTHETIC_PRIVATE_FIELD" not in result.result.message + captured.out + captured.err + caplog.text
    mock_context.fetch.assert_awaited_once()


@pytest.mark.parametrize(
    "delay,expected", [(0, "2 seconds"), (7, "7 seconds"), (-1, "Wait before"), ("private", "Wait before")]
)
async def test_retry_delay_is_bounded_and_safe(mock_context, delay, expected):
    mock_context.fetch.side_effect = RateLimitError(delay, 429, "SYNTHETIC_PRIVATE_FIELD")
    result = await carjam_api.execute_action("get_vehicle", {"plate": "TEST01"}, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    assert expected in result.result.message
    assert "SYNTHETIC_PRIVATE_FIELD" not in result.result.message
    mock_context.fetch.assert_awaited_once()


@pytest.mark.parametrize("action", ["get_vehicle", "get_service_status"])
async def test_invalid_response_metadata_has_safe_error(mock_context, action):
    mock_context.fetch.side_effect = ValueError("SYNTHETIC_PRIVATE_FIELD")
    result = await carjam_api.execute_action(
        action, {"plate": "TEST01"} if action == "get_vehicle" else {}, mock_context
    )
    assert result.type == ResultType.ACTION_ERROR
    assert "data or headers" in result.result.message
    assert "SYNTHETIC_PRIVATE_FIELD" not in result.result.message


@pytest.mark.parametrize(
    "body,expected",
    [
        (None, "invalid vehicle response"),
        ({}, "no basic vehicle data"),
        ({"idh": {"vehicle": []}}, "no vehicle details"),
        ({"idh": {"header": {"not_found": True}}}, "test plates list"),
        ({"idh": {"header": {"not_assigned": True}}}, "not assigned to a vehicle"),
    ],
)
async def test_test_environment_errors_never_suggest_real_charges(mock_context, body, expected):
    mock_context.auth["credentials"]["environment"] = "test"
    mock_context.fetch.return_value = FetchResponse(200, {}, body)
    result = await carjam_api.execute_action("get_vehicle", {"plate": "TEST01"}, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    assert expected in result.result.message
    assert "charge" not in result.result.message


@pytest.mark.parametrize(
    "body",
    [
        "<!DOCTYPE message><message><carjam>1</carjam><mvr>1</mvr><ppsr>1</ppsr><alive>1</alive></message>",
        "<message><carjam>1</carjam><carjam>0</carjam><mvr>1</mvr><ppsr>1</ppsr><alive>1</alive></message>",
        "<message><carjam>1</carjam><mvr>1</mvr><ppsr>1</ppsr></message>",
        "<wrong><carjam>1</carjam><mvr>1</mvr><ppsr>1</ppsr><alive>1</alive></wrong>",
    ],
)
async def test_status_rejects_ambiguous_or_unsafe_xml(mock_context, body):
    mock_context.fetch.return_value = FetchResponse(200, {}, body)
    result = await carjam_api.execute_action("get_service_status", {}, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    assert "service status response" in result.result.message


@pytest.mark.parametrize("values", list(product((0, 1), repeat=4)))
async def test_all_service_status_combinations(mock_context, values):
    fields = ("carjam", "mvr", "ppsr", "alive")
    xml = "<message>" + "".join(f"<{name}> {value} </{name}>" for name, value in zip(fields, values)) + "</message>"
    mock_context.fetch.return_value = FetchResponse(200, {}, xml)
    result = await carjam_api.execute_action("get_service_status", {}, mock_context)
    if bool(values[3]) != all(values[:3]):
        assert result.type == ResultType.ACTION_ERROR
        assert "conflicting service status values" in result.result.message
    else:
        assert result.type == ResultType.ACTION
        assert {name: result.result.data[name] for name in fields} == dict(zip(fields, map(bool, values)))


@pytest.mark.parametrize(
    "auth",
    [{}, {"api_key": "dummy"}, {"credentials": {"api_key": "dummy"}}, {"auth_type": "Custom", "credentials": []}],
)
async def test_invalid_auth_envelopes_do_not_fetch(mock_context, auth):
    mock_context.auth = auth
    result = await carjam_api.execute_action("get_vehicle", {"plate": "TEST01"}, mock_context)
    assert result.type == ResultType.VALIDATION_ERROR
    assert result.result["source"] == "auth"
    assert result.result["message"]
    mock_context.fetch.assert_not_awaited()
