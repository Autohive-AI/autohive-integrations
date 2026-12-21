import base64
from io import BytesIO
from unittest.mock import MagicMock
from zipfile import ZipFile

import aiohttp
import core_api
import pytest
from autohive_integrations_sdk import ActionError, FetchResponse, ResultType
from core_inspection import core_inspection

pytestmark = pytest.mark.unit
ID = "00000000-0000-4000-8000-000000000001"
DATES = {"from_date": "2026-01-01", "to_date": "2026-01-31"}


@pytest.fixture
def http(monkeypatch):
    session = MagicMock()
    session.__aenter__.return_value = session
    monkeypatch.setattr(aiohttp, "ClientSession", MagicMock(return_value=session))
    return session


def respond(session, status, *chunks):
    async def stream(size):
        assert size == 65536
        for chunk in chunks:
            yield chunk

    response = session.request.return_value.__aenter__.return_value
    response.status = status
    response.headers = {}
    response.content.iter_chunked = stream


async def test_connection(mock_context, http):
    respond(http, 200, b'[{"UserId":"example",', b'"AutoLoginUrl":"private"}]')
    result = await core_inspection.execute_action("list_users", {"active_only": False}, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data == {"items": [{"UserId": "example"}]}
    basic = base64.b64encode(b"integration@example.org:test-only").decode()
    http.request.assert_called_once_with(
        "GET",
        "https://api4.coreinspection.com/Users",
        headers={"Authorization": f"Basic {basic}"},
        params={"ActiveOnly": "False"},
        allow_redirects=False,
    )
    http.__aexit__.assert_awaited_once()


@pytest.mark.parametrize("key", ["email", "password"])
async def test_missing_login(key, mock_context, http):
    del mock_context.auth["credentials"][key]
    result = await core_inspection.execute_action("list_clients", {}, mock_context)
    assert result.type == ResultType.VALIDATION_ERROR
    assert result.result["source"] == "auth"
    http.request.assert_not_called()
    mock_context.fetch.assert_not_awaited()


@pytest.mark.parametrize("code", [302, 400, 401, 403, 404, 429, 500, 503])
async def test_http_failure(code, mock_context, http, capsys):
    respond(http, code, b"private data")
    result = await core_inspection.execute_action("list_clients", {}, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    assert str(code) in result.result.message
    assert "private" not in result.result.message + str(capsys.readouterr())
    http.request.assert_called_once()
    assert http.request.call_args.kwargs["params"] == {}


@pytest.mark.parametrize("error", [TimeoutError(), aiohttp.ServerDisconnectedError("private")])
async def test_network_failure(error, mock_context, http):
    http.request.return_value.__aenter__.side_effect = error
    result = await core_inspection.execute_action("list_clients", {}, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    assert "private" not in result.result.message


async def test_response_limit(mock_context, http, monkeypatch):
    monkeypatch.setattr(core_api, "MAX_BYTES", 10)
    respond(http, 200, b"%PDF-1.5", b"extra")
    result = await core_inspection.execute_action(
        "download_inspection_certificate", {"inspection_id": ID}, mock_context
    )
    assert result.type == ResultType.ACTION_ERROR
    assert "exceeds" in result.result.message


FILES = [
    (
        "download_inspection_certificate",
        {"inspection_id": ID},
        f"/Inspections/{ID}/certificate",
        None,
        f"inspection-{ID}.pdf",
    ),
    ("download_job_certificates", {"job_id": ID}, f"/Jobs/{ID}/certificates", None, f"job-{ID}.zip"),
    (
        "download_certificates",
        DATES,
        "/Certificates",
        {"from": "2026-01-01", "to": "2026-01-31"},
        "certificates-2026-01-01-2026-01-31.zip",
    ),
]


@pytest.mark.parametrize("name,inputs,path,query,filename", FILES)
async def test_certificate_files(mock_context, core_request, name, inputs, path, query, filename):
    raw = b"%PDF-1.7\n\xff\xfe\n%%EOF"
    mime = "application/pdf"
    if filename.endswith(".zip"):
        buffer = BytesIO()
        with ZipFile(buffer, "w") as archive:
            archive.writestr("inspection.pdf", raw)
        raw = buffer.getvalue()
        mime = "application/zip"
    core_request.return_value = FetchResponse(200, {}, raw)
    result = await core_inspection.execute_action(name, inputs, mock_context)
    assert result.type == ResultType.ACTION
    assert result.result.data == {
        "files": [{"name": filename, "contentType": mime, "content": base64.b64encode(raw).decode()}]
    }
    core_request.assert_awaited_once_with(mock_context, path, params=query)


@pytest.mark.parametrize("name,inputs", [(n, i) for n, i, *_ in FILES])
@pytest.mark.parametrize("response", [FetchResponse(200, {}, b"<html>Error</html>"), ActionError(message="Missing")])
async def test_bad_file(mock_context, core_request, name, inputs, response):
    core_request.return_value = response
    result = await core_inspection.execute_action(name, inputs, mock_context)
    assert result.type == ResultType.ACTION_ERROR


@pytest.mark.parametrize("start", ["2026-02-30", "2026-02-01"])
async def test_bad_dates(mock_context, core_request, start):
    result = await core_inspection.execute_action("download_certificates", {**DATES, "from_date": start}, mock_context)
    assert result.type == ResultType.ACTION_ERROR
    core_request.assert_not_awaited()


@pytest.mark.parametrize("name,inputs", [(n, i) for n, i, *_ in FILES[1:]])
@pytest.mark.parametrize("partial", [True, False])
async def test_certificate_warnings(mock_context, core_request, name, inputs, partial):
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        archive.writestr("inspection.pdf", b"%PDF-1.7")
        if partial:
            archive.writestr("_errors.txt", "private details")
    core_request.return_value = FetchResponse(200, {}, buffer.getvalue())
    result = await core_inspection.execute_action(name, inputs, mock_context)
    assert result.type == ResultType.ACTION
    if partial:
        assert "_errors.txt" in result.result.data["warning"]
        assert "private" not in result.result.data["warning"]
    else:
        assert "warning" not in result.result.data


@pytest.mark.parametrize(
    "name,inputs,path,query,body",
    [
        ("get_equipment_type", {"equipment_type_id": 4.0}, "/EquipmentTypes/4", {}, b'{"EquipmentTypeId":4}'),
        ("list_jobs", {"status_id": 2.0, "page": 3.0}, "/Jobs", {"statusId": "2", "pageNo": "3"}, b"[]"),
        (
            "run_report",
            {"report_name": "Monthly", "month": 1.0, "year": 2026.0},
            "/Reports",
            {"reportName": "Monthly", "month": "1", "year": "2026", "pageNumber": "1", "pageSize": "100"},
            b"[]",
        ),
    ],
)
async def test_integer_wire_format(mock_context, http, name, inputs, path, query, body):
    respond(http, 200, body)
    result = await core_inspection.execute_action(name, inputs, mock_context)
    assert result.type == ResultType.ACTION
    assert http.request.call_args.kwargs["params"] == query
    assert http.request.call_args.args == ("GET", "https://api4.coreinspection.com" + path)


@pytest.mark.parametrize("status,body", [(206, b"%PDF-1.7\npartial\n%%EOF"), (200, b"%PDF-1.7")])
async def test_incomplete_pdf(mock_context, http, status, body):
    respond(http, status, body)
    result = await core_inspection.execute_action(
        "download_inspection_certificate", {"inspection_id": ID}, mock_context
    )
    assert result.type == ResultType.ACTION_ERROR


@pytest.mark.parametrize(
    "name,field",
    [
        ("download_inspection_certificate", "inspection_id"),
        ("download_job_certificates", "job_id"),
        ("get_user", "user_id"),
        ("list_equipment", "location_id"),
    ],
)
async def test_guid_cannot_end_in_newline(mock_context, http, name, field):
    respond(http, 200, b"%PDF-1.7\n%%EOF")
    result = await core_inspection.execute_action(name, {field: ID + "\n"}, mock_context)
    assert result.type == ResultType.VALIDATION_ERROR
    http.request.assert_not_called()


@pytest.mark.parametrize(
    "credentials,inputs,source",
    [
        ({"email": "private-marker"}, {}, "auth"),
        ({"password": {"value": "private-marker"}}, {}, "auth"),
        ({}, {"modified_since": "private-marker"}, "input"),
    ],
)
async def test_validation_keeps_rejected_values_private(
    mock_context, http, capsys, caplog, credentials, inputs, source
):
    mock_context.auth["credentials"].update(credentials)
    result = await core_inspection.execute_action("list_clients", inputs, mock_context)
    assert result.type == ResultType.VALIDATION_ERROR
    assert result.result["source"] == source
    assert "private-marker" not in repr(result) + str(capsys.readouterr()) + caplog.text
    http.request.assert_not_called()
