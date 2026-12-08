"""Offline tests use synthetic vehicle data, not stored CarJam query results."""

from copy import deepcopy
from unittest.mock import AsyncMock, patch

import pytest
from aiohttp import ClientConnectionError
from autohive_integrations_sdk import FetchResponse, HTTPError, RateLimitError, ResultType

from carjam_api import ATTRIBUTION, TEST_HEADERS, carjam_api as carjam

pytestmark = [pytest.mark.unit, pytest.mark.asyncio]

VEHICLE = {
    "idh": {
        "header": {"not_found": ""},
        "vehicle": {"plate": "TEST01", "make": "EXAMPLE", "reported_stolen": "U"},
        "odometer_history": [{"odometer_reading": "100", "odometer_date": "1700000000"}],
    },
    "hidh": {"vehicle": {"fuel_type": "Petrol"}},
    "charges": {"cents": 21},
}
STATUS_XML = (
    '<?xml version="1.0"?><message><carjam>1</carjam><mvr>0</mvr>'
    "<ppsr>1</ppsr><alive>0</alive><message></message></message>"
)
THROTTLED = {"code": -1, "scode": "err-too-many-requests", "message": "Too many requests.", "class": "apperror"}


class TestGetVehicle:
    @pytest.mark.parametrize("plate,expected", [("test 01", "TEST01"), ("KMHH351EMKU00TEST", "KMHH351EMKU00TEST")])
    async def test_basic_lookup_is_one_paid_component(self, mock_context, plate, expected):
        mock_context.fetch.return_value = FetchResponse(200, {}, deepcopy(VEHICLE))
        result = await carjam.execute_action("get_vehicle", {"plate": plate}, mock_context)
        assert result.type == ResultType.ACTION
        assert result.result.data == {
            "vehicle_data": VEHICLE,
            "environment": "production",
            "attribution": ATTRIBUTION,
        }
        mock_context.fetch.assert_awaited_once()
        call = mock_context.fetch.call_args
        assert call.args == ("https://www.carjam.co.nz/api/car/",)
        assert call.kwargs["method"] == "POST"
        assert call.kwargs["content_type"] == "application/x-www-form-urlencoded"
        assert call.kwargs["headers"] == {}
        assert call.kwargs["data"] == {"key": mock_context.auth["credentials"]["api_key"]}
        assert "key" not in call.kwargs["params"]
        assert call.kwargs["params"] == {
            "plate": expected,
            "f": "json",
            "basic": "1",
            "translate": "1",
            "charges": "1",
            "owner": "0",
            "owners": "0",
            "cache": "0",
            "ppsr": "0",
            "ppsrh": "0",
            "rucs": "0",
            "motfuel": "0",
            "warnings": "0",
            "fws": "0",
        }

    @pytest.mark.parametrize(
        "message",
        ["Plate ABC123 does not exist.", "Vehicle not found", "Plate or VIN not found.", "VIN 'ABC123' was not found!"],
    )
    @pytest.mark.parametrize("status", [200, 400])
    async def test_missing_vehicle_message_without_recognised_code(self, mock_context, message, status):
        body = {"code": -1, "class": "apperror", "message": message}
        if status == 200:
            mock_context.fetch.return_value = FetchResponse(200, {}, body)
        else:
            mock_context.fetch.side_effect = HTTPError(status, "private request URL", body)
        result = await carjam.execute_action("get_vehicle", {"plate": "ABC123"}, mock_context)
        assert result.type == ResultType.ACTION_ERROR
        assert result.result.message == (
            "No vehicle was found for the supplied plate or VIN. A vehicle-not-found charge may apply."
        )
        mock_context.fetch.assert_awaited_once()

    @pytest.mark.parametrize(
        "body",
        [
            {"code": -1, "message": "API key not found"},
            {"code": -1, "message": "SYNTHETIC_PRIVATE_FIELD"},
            {"code": -1, "message": {"error": "Vehicle not found"}},
            {"code": -1, "scode": "err-invalid-api-key", "message": "Vehicle not found"},
        ],
    )
    async def test_other_provider_errors_are_not_reported_as_missing_vehicles(self, mock_context, body):
        mock_context.fetch.return_value = FetchResponse(200, {}, body)
        result = await carjam.execute_action("get_vehicle", {"plate": "ABC123"}, mock_context)
        assert result.type == ResultType.ACTION_ERROR
        assert "No vehicle was found" not in result.result.message
        assert "SYNTHETIC_PRIVATE_FIELD" not in result.result.message
        if body.get("scode") == "err-invalid-api-key":
            assert "rejected the API key" in result.result.message
        mock_context.fetch.assert_awaited_once()

    async def test_test_environment_and_all_options(self, mock_context):
        mock_context.auth["credentials"]["environment"] = "test"
        data = deepcopy(VEHICLE)
        data.update(
            {
                "ppsr": [{"count": 1}],
                "ppsr_details": [{"reference": "test-reference"}],
                "money_owing": {"match": "U"},
                "irh": [],
                "hirh": {},
                "warnings": [],
                "motfuel": {},
                "flood": [],
            }
        )
        mock_context.fetch.return_value = FetchResponse(200, {}, data)
        result = await carjam.execute_action(
            "get_vehicle",
            {
                "plate": "TEST01",
                "include_ppsr": True,
                "include_past_plate_ppsr": True,
                "include_ruc_history": True,
                "include_fuel_info": True,
                "include_warnings": True,
                "include_damage_warnings": True,
                "use_cache": True,
            },
            mock_context,
        )
        assert result.type == ResultType.ACTION
        assert result.result.data["vehicle_data"]["money_owing"]["match"] == "U"
        assert result.result.data["vehicle_data"] == data
        assert result.result.data["environment"] == "test"
        call = mock_context.fetch.call_args
        assert call.args == ("https://test.carjam.co.nz/api/car/",)
        assert call.kwargs["headers"] == TEST_HEADERS
        body = call.kwargs["params"]
        assert body["cache"] == "-1 day"
        assert all(body[name] == "1" for name in ("ppsr", "ppsrh", "rucs", "motfuel", "warnings", "fws"))

    async def test_past_plate_search_requires_ppsr_before_fetch(self, mock_context):
        result = await carjam.execute_action(
            "get_vehicle",
            {
                "plate": "TEST01",
                "include_past_plate_ppsr": True,
            },
            mock_context,
        )
        assert result.type == ResultType.ACTION_ERROR
        mock_context.fetch.assert_not_awaited()

    @pytest.mark.parametrize(
        "inputs",
        [
            {},
            {"plate": ""},
            {"plate": "   "},
            {"plate": "A" * 21},
            {"plate": "../test"},
            {"plate": "TEST01", "include_ppsr": "true"},
            {"plate": "TEST01", "owner": True},
        ],
    )
    async def test_invalid_input_does_not_make_paid_request(self, mock_context, inputs):
        result = await carjam.execute_action("get_vehicle", inputs, mock_context)
        assert result.type == ResultType.VALIDATION_ERROR
        assert result.result["source"] == "input"
        mock_context.fetch.assert_not_awaited()

    @pytest.mark.parametrize(
        "credentials",
        [{}, {"api_key": ""}, {"api_key": " "}, {"api_key": "dummy", "environment": "https://evil.example"}],
    )
    async def test_invalid_credentials_do_not_fetch(self, mock_context, credentials):
        mock_context.auth["credentials"] = credentials
        result = await carjam.execute_action("get_vehicle", {"plate": "TEST01"}, mock_context)
        assert result.type == ResultType.VALIDATION_ERROR
        assert result.result["source"] == "auth"
        mock_context.fetch.assert_not_awaited()

    @pytest.mark.parametrize("environment", ["test", "production"])
    @pytest.mark.parametrize("status", [200, 400, 401, 404])
    @pytest.mark.parametrize("nested", [False, True])
    async def test_provider_plate_not_found_is_not_an_account_error(self, mock_context, environment, status, nested):
        mock_context.auth["credentials"]["environment"] = environment
        body = {
            "code": -1,
            "scode": "err-motochek-plate-or-vin-not-found",
            "class": "apperror",
            "message": "Plate ABC123 does not exist. SYNTHETIC_PRIVATE_FIELD",
        }
        if nested:
            body = {"error": body}
        if status == 200:
            mock_context.fetch.return_value = FetchResponse(200, {}, body)
        else:
            mock_context.fetch.side_effect = HTTPError(status, "SYNTHETIC_PRIVATE_FIELD", body)
        result = await carjam.execute_action("get_vehicle", {"plate": "ABC123"}, mock_context)
        assert result.type == ResultType.ACTION_ERROR
        assert "No vehicle was found for the supplied plate or VIN" in result.result.message
        assert "account" not in result.result.message
        assert "API key" not in result.result.message
        assert "SYNTHETIC_PRIVATE_FIELD" not in result.result.message
        if environment == "test":
            assert "test plates list" in result.result.message
            assert "charge" not in result.result.message
        else:
            assert "charge may apply" in result.result.message
        mock_context.fetch.assert_awaited_once()

    @pytest.mark.parametrize(
        "body",
        [
            {"code": -1, "scode": "err-invalid-api-key"},
            {"code": -1, "scode": "unknown-code"},
            {"error": {"code": -1}},
        ],
    )
    async def test_provider_errors_with_http_200_are_sanitized(self, mock_context, body):
        body = {**body, "message": mock_context.auth["credentials"]["api_key"]}
        mock_context.fetch.return_value = FetchResponse(200, {}, body)
        result = await carjam.execute_action("get_vehicle", {"plate": "TEST01"}, mock_context)
        assert result.type == ResultType.ACTION_ERROR
        assert mock_context.auth["credentials"]["api_key"] not in result.result.message
        mock_context.fetch.assert_awaited_once()

    @pytest.mark.parametrize("body", [None, [], "<error/>", {}, {"idh": {}}, {"idh": {"vehicle": []}}])
    async def test_invalid_success_body_is_not_success(self, mock_context, body):
        mock_context.fetch.return_value = FetchResponse(200, {}, body)
        result = await carjam.execute_action("get_vehicle", {"plate": "TEST01"}, mock_context)
        assert result.type == ResultType.ACTION_ERROR
        mock_context.fetch.assert_awaited_once()

    @pytest.mark.parametrize("not_found", [True, 1, "1", "Y"])
    async def test_not_found_preserves_charge_warning(self, mock_context, not_found):
        mock_context.fetch.return_value = FetchResponse(200, {}, {"idh": {"header": {"not_found": not_found}}})
        result = await carjam.execute_action("get_vehicle", {"plate": "TEST01"}, mock_context)
        assert result.type == ResultType.ACTION_ERROR
        assert "charge may apply" in result.result.message

    async def test_ownership_and_unexpected_sections_are_excluded(self, mock_context):
        data = {**deepcopy(VEHICLE), "ioh": {"owners": []}, "ico": {}, "hioh": {}, "key": "echoed-secret"}
        mock_context.fetch.return_value = FetchResponse(200, {}, data)
        result = await carjam.execute_action("get_vehicle", {"plate": "TEST01"}, mock_context)
        assert result.type == ResultType.ACTION
        assert result.result.data["vehicle_data"] == VEHICLE

    @patch("carjam_api.asyncio.sleep", new_callable=AsyncMock)
    async def test_only_documented_uncharged_throttle_is_retried(self, sleep, mock_context):
        mock_context.fetch.side_effect = [FetchResponse(200, {}, THROTTLED), FetchResponse(200, {}, VEHICLE)]
        result = await carjam.execute_action("get_vehicle", {"plate": "TEST01"}, mock_context)
        assert result.type == ResultType.ACTION
        sleep.assert_awaited_once_with(2)
        assert mock_context.fetch.await_count == 2

    @patch("carjam_api.asyncio.sleep", new_callable=AsyncMock)
    async def test_throttle_retry_is_bounded(self, sleep, mock_context):
        mock_context.fetch.return_value = FetchResponse(200, {}, THROTTLED)
        result = await carjam.execute_action("get_vehicle", {"plate": "TEST01"}, mock_context)
        assert result.type == ResultType.ACTION_ERROR
        assert "rate limit" in result.result.message
        sleep.assert_awaited_once_with(2)
        assert mock_context.fetch.await_count == 2

    @pytest.mark.parametrize(
        "error",
        [
            HTTPError(403, "secret-url"),
            RateLimitError(5, 429, "secret-url"),
            ClientConnectionError("secret-url"),
            TimeoutError("secret-url"),
        ],
    )
    async def test_transport_errors_do_not_expose_provider_text(self, mock_context, error):
        mock_context.fetch.side_effect = error
        result = await carjam.execute_action("get_vehicle", {"plate": "TEST01"}, mock_context)
        assert result.type == ResultType.ACTION_ERROR
        assert "secret-url" not in result.result.message
        mock_context.fetch.assert_awaited_once()


class TestGetServiceStatus:
    @pytest.mark.parametrize("environment", ["production", "test"])
    async def test_no_paid_query_or_api_key_is_sent(self, mock_context, environment):
        mock_context.auth["credentials"]["environment"] = environment
        mock_context.fetch.return_value = FetchResponse(200, {}, STATUS_XML)
        result = await carjam.execute_action("get_service_status", {}, mock_context)
        assert result.type == ResultType.ACTION
        assert result.result.data == {
            "carjam": True,
            "mvr": False,
            "ppsr": True,
            "alive": False,
            "environment": environment,
            "attribution": ATTRIBUTION,
        }
        host = "www" if environment == "production" else "test"
        mock_context.fetch.assert_awaited_once_with(
            f"https://{host}.carjam.co.nz/api/availability/",
            method="GET",
            headers=TEST_HEADERS if environment == "test" else {},
        )

    @pytest.mark.parametrize(
        "body",
        [
            None,
            {},
            "not xml",
            "<error><message>private provider message</message></error>",
            "<message><carjam>1</carjam></message>",
            "<message><carjam>2</carjam><mvr>1</mvr><ppsr>1</ppsr><alive>1</alive></message>",
            '<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><message>&xxe;</message>',
        ],
    )
    async def test_invalid_or_unsafe_xml_returns_error(self, mock_context, body):
        mock_context.fetch.return_value = FetchResponse(200, {}, body)
        result = await carjam.execute_action("get_service_status", {}, mock_context)
        assert result.type == ResultType.ACTION_ERROR
        assert "private provider message" not in result.result.message

    @pytest.mark.parametrize(
        "error",
        [
            HTTPError(503, "private response"),
            ClientConnectionError("private response"),
            TimeoutError("private response"),
        ],
    )
    async def test_transport_failure_is_sanitized(self, mock_context, error):
        mock_context.fetch.side_effect = error
        result = await carjam.execute_action("get_service_status", {}, mock_context)
        assert result.type == ResultType.ACTION_ERROR
        assert "private response" not in result.result.message

    async def test_rejects_vehicle_query_input(self, mock_context):
        result = await carjam.execute_action("get_service_status", {"plate": "TEST01"}, mock_context)
        assert result.type == ResultType.VALIDATION_ERROR
        mock_context.fetch.assert_not_awaited()
