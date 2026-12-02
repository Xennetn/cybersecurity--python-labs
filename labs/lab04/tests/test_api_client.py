from unittest.mock import Mock

import pytest
import requests

from labs.lab04 import api_client

URL = "https://services.nvd.nist.gov/rest/json/cves/2.0"


def make_response(status=200, payload=None):
    response = Mock(spec=requests.Response)
    response.status_code = status
    response.json.return_value = {} if payload is None else payload
    return response


def patch_get(monkeypatch, response=None, side_effect=None):
    fake_get = Mock(return_value=response, side_effect=side_effect)
    monkeypatch.setattr(api_client.requests, "get", fake_get)
    return fake_get


def test_headers_without_key():
    assert api_client.build_headers() == {"Accept": "application/json"}


@pytest.mark.parametrize("value", ["", "   ", "\t\n"])
def test_headers_blank_key_means_no_key(monkeypatch, value):
    monkeypatch.setenv("NVD_API_KEY", value)
    assert api_client.build_headers() == {"Accept": "application/json"}


def test_headers_with_fake_key_stripped(monkeypatch):
    monkeypatch.setenv("NVD_API_KEY", "  fake-key-123  ")
    assert api_client.build_headers() == {
        "Accept": "application/json",
        "apiKey": "fake-key-123",
    }


def test_key_is_read_at_call_time(monkeypatch):
    assert "apiKey" not in api_client.build_headers()
    monkeypatch.setenv("NVD_API_KEY", "late-key")
    assert api_client.build_headers()["apiKey"] == "late-key"


def test_fetch_uses_expected_request(monkeypatch):
    payload = {"startIndex": 0, "totalResults": 0, "vulnerabilities": []}
    response = make_response(200, payload)
    fake_get = patch_get(monkeypatch, response)

    assert api_client.fetch_response("CVE-2099-10001") == payload

    fake_get.assert_called_once_with(
        URL,
        params={"cveId": "CVE-2099-10001"},
        headers={"Accept": "application/json"},
        timeout=(3.05, 10),
        allow_redirects=False,
    )
    response.raise_for_status.assert_called_once_with()


def test_fetch_sends_key_in_header_not_in_params(monkeypatch):
    fake_get = patch_get(monkeypatch, make_response())
    monkeypatch.setenv("NVD_API_KEY", "fake-key")
    api_client.fetch_response("CVE-2099-10001")
    kwargs = fake_get.call_args.kwargs
    assert kwargs["headers"]["apiKey"] == "fake-key"
    assert kwargs["params"] == {"cveId": "CVE-2099-10001"}
    assert "fake-key" not in str(fake_get.call_args.args)


@pytest.mark.parametrize(
    "error",
    [
        requests.exceptions.ConnectTimeout("t"),
        requests.exceptions.ReadTimeout("t"),
        requests.exceptions.ConnectionError("c"),
    ],
)
def test_network_errors_propagate(monkeypatch, error):
    patch_get(monkeypatch, side_effect=error)
    with pytest.raises(type(error)):
        api_client.fetch_response("CVE-2099-10001")


def test_http_error_propagates(monkeypatch):
    response = make_response(500)
    response.raise_for_status.side_effect = requests.exceptions.HTTPError(
        "boom", response=response
    )
    patch_get(monkeypatch, response)
    with pytest.raises(requests.exceptions.HTTPError) as info:
        api_client.fetch_response("CVE-2099-10001")
    assert info.value.response.status_code == 500


def test_status_without_exception_is_not_mocked_http_error(monkeypatch):
    # Лише status_code=500 у Mock не піднімає виняток: raise_for_status — двійник.
    response = make_response(500)
    patch_get(monkeypatch, response)
    with pytest.raises(api_client.UnexpectedStatusError) as info:
        api_client.fetch_response("CVE-2099-10001")
    assert info.value.status_code == 500


@pytest.mark.parametrize("status", [204, 301, 302])
def test_unexpected_success_or_redirect_status(monkeypatch, status):
    patch_get(monkeypatch, make_response(status))
    with pytest.raises(api_client.UnexpectedStatusError) as info:
        api_client.fetch_response("CVE-2099-10001")
    assert info.value.status_code == status


def test_invalid_json_propagates(monkeypatch):
    response = make_response(200)
    response.json.side_effect = requests.exceptions.JSONDecodeError(
        "Invalid JSON", "{", 1
    )
    patch_get(monkeypatch, response)
    with pytest.raises(requests.exceptions.JSONDecodeError):
        api_client.fetch_response("CVE-2099-10001")


def test_real_network_is_blocked():
    with pytest.raises(AttributeError):
        requests.Session().request("GET", "https://example.invalid")
