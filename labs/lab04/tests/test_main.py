import json
from unittest.mock import Mock

import pytest
import requests

from labs.lab04 import api_client, main

CVE = "CVE-2099-10001"


def run(capsys, *argv):
    code = main.main(list(argv))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def write_json(tmp_path, data, name="resp.json"):
    path = tmp_path / name
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def forbid_network(monkeypatch):
    def boom(*args, **kwargs):
        raise AssertionError("network must not be used")

    monkeypatch.setattr(main.api_client, "fetch_response", boom)


# ---------- локальний режим ----------


def test_local_run_outputs_single_json_report(capsys, monkeypatch, sample_path):
    forbid_network(monkeypatch)
    code, out, err = run(capsys, "--cve", CVE, "--input", str(sample_path))
    assert code == 0
    assert err == ""
    report = json.loads(out)
    assert report["decision"] == "other"
    assert report["variant"] == 9
    assert report["observed"] == "NETWORK"
    assert report["rule"] == {
        "threshold": 5.0,
        "field": "attackVector",
        "expected": "LOCAL",
    }


def test_local_run_review_when_local(capsys, monkeypatch, tmp_path, sample_payload):
    forbid_network(monkeypatch)
    cvss = sample_payload["vulnerabilities"][0]["cve"]["metrics"]["cvssMetricV31"][0][
        "cvssData"
    ]
    cvss.update(attackVector="LOCAL", baseScore=5.0)
    path = write_json(tmp_path, sample_payload)
    code, out, _ = run(capsys, "--cve", CVE, "--input", str(path))
    assert code == 0
    assert json.loads(out)["decision"] == "review"


def test_not_found_exits_zero(capsys, tmp_path, sample_payload):
    sample_payload["vulnerabilities"] = []
    path = write_json(tmp_path, sample_payload)
    code, out, err = run(capsys, "--cve", CVE, "--input", str(path))
    assert code == 0
    assert err == ""
    assert json.loads(out)["decision"] == "not_found"


def test_non_ascii_not_escaped(capsys, tmp_path, sample_payload):
    sample_payload["vulnerabilities"][0]["cve"]["descriptions"][0]["value"] = "Опис"
    path = write_json(tmp_path, sample_payload)
    _, out, _ = run(capsys, "--cve", CVE, "--input", str(path))
    assert "Опис" in out
    assert "\\u" not in out


def test_missing_file(capsys, tmp_path):
    code, out, err = run(capsys, "--cve", CVE, "--input", str(tmp_path / "none.json"))
    assert (code, out) == (1, "")
    assert "Помилка" in err
    assert "Traceback" not in err


def test_invalid_json_file(capsys, tmp_path):
    path = tmp_path / "bad.json"
    path.write_text("{not json", encoding="utf-8")
    code, out, err = run(capsys, "--cve", CVE, "--input", str(path))
    assert (code, out) == (1, "")
    assert "JSON" in err


def test_non_utf8_file(capsys, tmp_path):
    path = tmp_path / "bad.json"
    path.write_bytes(b"\xff\xfe\x00")
    code, out, err = run(capsys, "--cve", CVE, "--input", str(path))
    assert (code, out) == (1, "")
    assert err != ""


def test_structure_error_exits_one(capsys, tmp_path, sample_payload):
    sample_payload["vulnerabilities"][0]["cve"]["id"] = "CVE-2099-99999"
    path = write_json(tmp_path, sample_payload)
    code, out, err = run(capsys, "--cve", CVE, "--input", str(path))
    assert (code, out) == (1, "")
    assert "Помилка даних" in err


def test_invalid_variant_field_exits_one(capsys, tmp_path, sample_payload):
    cvss = sample_payload["vulnerabilities"][0]["cve"]["metrics"]["cvssMetricV31"][0][
        "cvssData"
    ]
    cvss["attackVector"] = None
    path = write_json(tmp_path, sample_payload)
    code, out, err = run(capsys, "--cve", CVE, "--input", str(path))
    assert (code, out) == (1, "")
    assert "attackVector" in err


# ---------- аргументи та варіант ----------


@pytest.mark.parametrize(
    "bad_cve",
    [
        "cve-2099-10001",
        "CVE-99-10001",
        "CVE-2099-123",
        "CVE-2099-10001 ",
        "CVE-2099-10001\n",
        "abc",
        "",
    ],
)
def test_invalid_cve_argument_exits_two(capsys, bad_cve):
    with pytest.raises(SystemExit) as info:
        main.main(["--cve", bad_cve])
    assert info.value.code == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err != ""


def test_missing_cve_argument_exits_two(capsys):
    with pytest.raises(SystemExit) as info:
        main.main([])
    assert info.value.code == 2


def test_long_cve_number_is_accepted(capsys, monkeypatch):
    monkeypatch.setattr(
        main.api_client, "fetch_response", Mock(return_value={"vulnerabilities": []})
    )
    code, out, _ = run(capsys, "--cve", "CVE-1999-1234567")
    assert code == 0
    assert json.loads(out)["decision"] == "not_found"


@pytest.mark.parametrize("variant", [0, 16, -3, True, "9", 9.0, None])
def test_invalid_variant_number_returns_two(capsys, monkeypatch, sample_path, variant):
    monkeypatch.setattr(main, "VARIANT_NUMBER", variant)
    code, out, err = run(capsys, "--cve", CVE, "--input", str(sample_path))
    assert code == 2
    assert out == ""
    assert "VARIANT_NUMBER" in err


def test_variant_is_taken_from_imported_name(capsys, monkeypatch, sample_path):
    monkeypatch.setattr(main, "VARIANT_NUMBER", 1)
    code, out, _ = run(capsys, "--cve", CVE, "--input", str(sample_path))
    assert code == 0
    report = json.loads(out)
    assert report["variant"] == 1
    assert report["decision"] == "review"


# ---------- мережевий режим (підміна fetch_response) ----------


def test_network_mode_calls_client_with_cve(capsys, monkeypatch, sample_payload):
    fake = Mock(return_value=sample_payload)
    monkeypatch.setattr(main.api_client, "fetch_response", fake)
    code, out, _ = run(capsys, "--cve", CVE)
    assert code == 0
    fake.assert_called_once_with(CVE)
    assert json.loads(out)["decision"] == "other"


def http_error(status):
    response = Mock(spec=requests.Response)
    response.status_code = status
    return requests.exceptions.HTTPError("SECRET-DETAILS", response=response)


@pytest.mark.parametrize(
    ("error", "fragment"),
    [
        (requests.exceptions.ConnectTimeout("SECRET-DETAILS"), "час очікування"),
        (requests.exceptions.ReadTimeout("SECRET-DETAILS"), "час очікування"),
        (requests.exceptions.ConnectionError("SECRET-DETAILS"), "з'єднатися"),
        (http_error(404), "404"),
        (http_error(503), "503"),
        (requests.exceptions.JSONDecodeError("SECRET-DETAILS", "{", 1), "JSON"),
        (api_client.UnexpectedStatusError(302), "302"),
        (requests.exceptions.RequestException("SECRET-DETAILS"), "запит"),
    ],
)
def test_network_errors_exit_one_without_leaks(capsys, monkeypatch, error, fragment):
    monkeypatch.setattr(main.api_client, "fetch_response", Mock(side_effect=error))
    monkeypatch.setenv("NVD_API_KEY", "SECRET-KEY")
    code, out, err = run(capsys, "--cve", CVE)
    assert code == 1
    assert out == ""
    assert fragment in err
    assert "SECRET" not in err
    assert "Traceback" not in err


def test_http_404_is_error_not_not_found(capsys, monkeypatch):
    monkeypatch.setattr(
        main.api_client, "fetch_response", Mock(side_effect=http_error(404))
    )
    code, out, _ = run(capsys, "--cve", CVE)
    assert code == 1
    assert "not_found" not in out


def test_import_has_no_side_effects(capsys):
    import importlib

    importlib.reload(main)
    assert capsys.readouterr() == ("", "")
