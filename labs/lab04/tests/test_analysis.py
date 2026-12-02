import copy
import math

import pytest

from labs.lab04 import analysis

CVE = "CVE-2099-10001"
VARIANT = 9  # attackVector == LOCAL, score >= 5.0


def cve_of(payload):
    return payload["vulnerabilities"][0]["cve"]


def metric_of(payload):
    return cve_of(payload)["metrics"]["cvssMetricV31"][0]


def cvss_of(payload):
    return metric_of(payload)["cvssData"]


def report_for(payload, variant=VARIANT):
    record = analysis.extract_record(payload, CVE)
    return analysis.build_report(record, CVE, variant)


# ---------- правило варіанта 9 ----------


@pytest.mark.parametrize(
    ("score", "vector", "expected"),
    [
        (4.9, "LOCAL", "other"),  # нижче порога
        (5.0, "LOCAL", "review"),  # на порозі
        (5.1, "LOCAL", "review"),  # вище порога
        (10, "LOCAL", "review"),
        (0, "LOCAL", "other"),
        (9.8, "NETWORK", "other"),  # висока оцінка, невідповідна ознака
        (5.0, "PHYSICAL", "other"),
        (4.9, "NETWORK", "other"),
    ],
)
def test_variant_9_decision(sample_payload, score, vector, expected):
    cvss_of(sample_payload).update(baseScore=score, attackVector=vector)
    report = report_for(sample_payload)
    assert report["decision"] == expected
    assert report["observed"] == vector
    assert report["score"] == float(score)


def test_sample_file_gives_other_for_variant_9(sample_payload):
    assert report_for(sample_payload) == {
        "cve_id": CVE,
        "variant": 9,
        "description": "Synthetic vulnerability for offline API testing.",
        "vuln_status": "Analyzed",
        "cvss_version": "3.1",
        "score": 9.8,
        "score_source": "nvd@nist.gov",
        "vector": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H",
        "rule": {"threshold": 5.0, "field": "attackVector", "expected": "LOCAL"},
        "observed": "NETWORK",
        "decision": "other",
    }


@pytest.mark.parametrize(
    ("variant", "expected_decision"),
    [(1, "review")] + [(v, "other") for v in range(8, 16) if v != 9] + [(2, "review")],
)
def test_sample_file_decisions_for_other_variants(
    sample_payload, variant, expected_decision
):
    assert report_for(sample_payload, variant)["decision"] == expected_decision


@pytest.mark.parametrize(
    ("variant", "rule"),
    [
        (1, (7.0, "attackVector", "NETWORK")),
        (2, (8.0, "attackComplexity", "LOW")),
        (3, (7.0, "privilegesRequired", "NONE")),
        (4, (8.0, "userInteraction", "NONE")),
        (5, (7.0, "confidentialityImpact", "HIGH")),
        (6, (7.0, "integrityImpact", "HIGH")),
        (7, (7.0, "availabilityImpact", "HIGH")),
        (8, (9.0, "scope", "CHANGED")),
        (9, (5.0, "attackVector", "LOCAL")),
        (10, (6.0, "privilegesRequired", "LOW")),
        (11, (6.0, "userInteraction", "REQUIRED")),
        (12, (6.0, "confidentialityImpact", "LOW")),
        (13, (6.0, "integrityImpact", "LOW")),
        (14, (6.0, "availabilityImpact", "LOW")),
        (15, (8.0, "attackComplexity", "HIGH")),
    ],
)
def test_rule_table(variant, rule):
    report = analysis.build_report(None, CVE, variant)
    assert report["rule"] == {
        "threshold": rule[0],
        "field": rule[1],
        "expected": rule[2],
    }


@pytest.mark.parametrize("variant", [0, 16, -1, True, False, "9", 9.0, None])
def test_invalid_variant_raises(sample_payload, variant):
    record = analysis.extract_record(sample_payload, CVE)
    with pytest.raises(ValueError):
        analysis.build_report(record, CVE, variant)


# ---------- стани ----------


def test_not_found(sample_payload):
    sample_payload["vulnerabilities"] = []
    assert analysis.extract_record(sample_payload, CVE) is None
    assert report_for(sample_payload) == {
        "cve_id": CVE,
        "variant": 9,
        "description": None,
        "vuln_status": None,
        "cvss_version": None,
        "score": None,
        "score_source": None,
        "vector": None,
        "rule": {"threshold": 5.0, "field": "attackVector", "expected": "LOCAL"},
        "observed": None,
        "decision": "not_found",
    }


def test_rejected_ignores_high_score(sample_payload):
    cve_of(sample_payload)["vulnStatus"] = "Rejected"
    cvss_of(sample_payload).update(attackVector="LOCAL", baseScore=10)
    report = report_for(sample_payload)
    assert report["decision"] == "rejected"
    assert report["vuln_status"] == "Rejected"
    assert report["description"] == "Synthetic vulnerability for offline API testing."
    assert report["score"] is None
    assert report["observed"] is None
    assert report["vector"] is None
    assert report["cvss_version"] is None


def test_rejected_does_not_validate_metrics(sample_payload):
    cve_of(sample_payload)["vulnStatus"] = "Rejected"
    cve_of(sample_payload)["metrics"] = None
    assert report_for(sample_payload)["decision"] == "rejected"


def test_missing_status_is_insufficient_data(sample_payload):
    del cve_of(sample_payload)["vulnStatus"]
    report = report_for(sample_payload)
    assert report["decision"] == "insufficient_data"
    assert report["vuln_status"] is None
    assert report["description"] == "Synthetic vulnerability for offline API testing."
    assert report["score"] is None


@pytest.mark.parametrize("mode", ["no_metrics", "no_v31", "empty_list"])
def test_missing_score_is_insufficient_data(sample_payload, mode):
    cve = cve_of(sample_payload)
    if mode == "no_metrics":
        del cve["metrics"]
    elif mode == "no_v31":
        cve["metrics"] = {"cvssMetricV30": []}
    else:
        cve["metrics"]["cvssMetricV31"] = []
    report = report_for(sample_payload)
    assert report["decision"] == "insufficient_data"
    assert report["score"] is None
    assert report["observed"] is None
    assert report["vuln_status"] == "Analyzed"


def test_missing_variant_field_is_insufficient_data(sample_payload):
    del cvss_of(sample_payload)["attackVector"]
    report = report_for(sample_payload)
    assert report["decision"] == "insufficient_data"
    assert report["score"] == 9.8
    assert report["observed"] is None


@pytest.mark.parametrize("value", [None, "WRONG", "local", 5, ["LOCAL"]])
def test_invalid_variant_field_value_raises(sample_payload, value):
    cvss_of(sample_payload)["attackVector"] = value
    record = analysis.extract_record(sample_payload, CVE)
    with pytest.raises(ValueError):
        analysis.build_report(record, CVE, VARIANT)


def test_other_variant_field_is_not_checked_for_variant_9(sample_payload):
    cvss_of(sample_payload)["scope"] = "garbage"
    assert report_for(sample_payload)["decision"] == "other"


# ---------- вибір оцінки ----------


def secondary_and_primary(sample_payload):
    primary = copy.deepcopy(metric_of(sample_payload))
    primary["cvssData"].update(baseScore=6.0, attackVector="LOCAL")
    secondary = copy.deepcopy(primary)
    secondary.update(source="other@example.invalid", type="Secondary")
    secondary["cvssData"].update(baseScore=3.0, attackVector="NETWORK")
    return secondary, primary


def test_primary_wins_over_earlier_secondary(sample_payload):
    secondary, primary = secondary_and_primary(sample_payload)
    cve_of(sample_payload)["metrics"]["cvssMetricV31"] = [secondary, primary]
    report = report_for(sample_payload)
    assert report["score"] == 6.0
    assert report["score_source"] == "nvd@nist.gov"
    assert report["decision"] == "review"


def test_first_metric_used_when_no_primary(sample_payload):
    secondary, other = secondary_and_primary(sample_payload)
    other["type"] = "Secondary"
    cve_of(sample_payload)["metrics"]["cvssMetricV31"] = [secondary, other]
    report = report_for(sample_payload)
    assert report["score"] == 3.0
    assert report["score_source"] == "other@example.invalid"
    assert report["decision"] == "other"


def test_missing_source_type_version_vector_give_none(sample_payload):
    metric = metric_of(sample_payload)
    del metric["source"], metric["type"]
    del metric["cvssData"]["version"], metric["cvssData"]["vectorString"]
    report = report_for(sample_payload)
    assert report["score_source"] is None
    assert report["cvss_version"] is None
    assert report["vector"] is None
    assert report["score"] == 9.8


def test_english_description_selection(sample_payload):
    cve_of(sample_payload)["descriptions"] = [
        {"lang": "es", "value": "Descripción"},
        {"lang": "en", "value": "  "},
        {"lang": "en", "value": "First English"},
        {"lang": "en", "value": "Second English"},
    ]
    assert report_for(sample_payload)["description"] == "First English"


def test_description_missing_or_no_english_gives_none(sample_payload):
    cve_of(sample_payload)["descriptions"] = [{"lang": "es", "value": "Hola"}]
    assert report_for(sample_payload)["description"] is None
    del cve_of(sample_payload)["descriptions"]
    assert report_for(sample_payload)["description"] is None


# ---------- помилки структури ----------


@pytest.mark.parametrize("payload", [None, [], "text", 5])
def test_payload_must_be_dict(payload):
    with pytest.raises(ValueError):
        analysis.extract_record(payload, CVE)


def test_vulnerabilities_missing_or_wrong_type(sample_payload):
    del sample_payload["vulnerabilities"]
    with pytest.raises(ValueError):
        analysis.extract_record(sample_payload, CVE)
    sample_payload["vulnerabilities"] = {}
    with pytest.raises(ValueError):
        analysis.extract_record(sample_payload, CVE)


def test_more_than_one_item_raises(sample_payload):
    sample_payload["vulnerabilities"].append(
        copy.deepcopy(sample_payload["vulnerabilities"][0])
    )
    with pytest.raises(ValueError):
        analysis.extract_record(sample_payload, CVE)


@pytest.mark.parametrize("item", [None, "x", [], {}, {"cve": None}, {"cve": []}])
def test_bad_item_raises(sample_payload, item):
    sample_payload["vulnerabilities"] = [item]
    with pytest.raises(ValueError):
        analysis.extract_record(sample_payload, CVE)


def test_id_mismatch_raises(sample_payload):
    with pytest.raises(ValueError):
        analysis.extract_record(sample_payload, "CVE-2099-99999")


@pytest.mark.parametrize("status", ["", "   ", None, 5, []])
def test_bad_status_raises(sample_payload, status):
    cve_of(sample_payload)["vulnStatus"] = status
    with pytest.raises(ValueError):
        analysis.extract_record(sample_payload, CVE)


@pytest.mark.parametrize(
    "descriptions",
    [
        None,
        "text",
        {},
        ["x"],
        [{"lang": "en"}],
        [{"lang": 1, "value": "x"}],
        [{"lang": "en", "value": None}],
    ],
)
def test_bad_descriptions_raise(sample_payload, descriptions):
    cve_of(sample_payload)["descriptions"] = descriptions
    with pytest.raises(ValueError):
        analysis.extract_record(sample_payload, CVE)


@pytest.mark.parametrize("metrics", [None, [], "x", 5])
def test_bad_metrics_raise(sample_payload, metrics):
    cve_of(sample_payload)["metrics"] = metrics
    with pytest.raises(ValueError):
        analysis.extract_record(sample_payload, CVE)


@pytest.mark.parametrize("v31", [None, {}, "x", 5])
def test_bad_v31_raises(sample_payload, v31):
    cve_of(sample_payload)["metrics"]["cvssMetricV31"] = v31
    with pytest.raises(ValueError):
        analysis.extract_record(sample_payload, CVE)


def test_non_dict_metric_element_raises(sample_payload):
    cve_of(sample_payload)["metrics"]["cvssMetricV31"].append("x")
    with pytest.raises(ValueError):
        analysis.extract_record(sample_payload, CVE)


@pytest.mark.parametrize("cvss_data", [None, [], "x"])
def test_bad_cvss_data_raises(sample_payload, cvss_data):
    metric_of(sample_payload)["cvssData"] = cvss_data
    with pytest.raises(ValueError):
        analysis.extract_record(sample_payload, CVE)


def test_missing_cvss_data_raises(sample_payload):
    del metric_of(sample_payload)["cvssData"]
    with pytest.raises(ValueError):
        analysis.extract_record(sample_payload, CVE)


@pytest.mark.parametrize(
    "score", ["9.8", True, False, None, [], math.nan, math.inf, -math.inf, -0.1, 10.1]
)
def test_bad_base_score_raises(sample_payload, score):
    cvss_of(sample_payload)["baseScore"] = score
    with pytest.raises(ValueError):
        analysis.extract_record(sample_payload, CVE)


def test_missing_base_score_raises(sample_payload):
    del cvss_of(sample_payload)["baseScore"]
    with pytest.raises(ValueError):
        analysis.extract_record(sample_payload, CVE)


@pytest.mark.parametrize("version", ["3.0", "4.0", 3.1, None, ""])
def test_bad_version_raises(sample_payload, version):
    cvss_of(sample_payload)["version"] = version
    with pytest.raises(ValueError):
        analysis.extract_record(sample_payload, CVE)


@pytest.mark.parametrize("key", ["vectorString"])
@pytest.mark.parametrize("value", ["", None, 5])
def test_bad_vector_raises(sample_payload, key, value):
    cvss_of(sample_payload)[key] = value
    with pytest.raises(ValueError):
        analysis.extract_record(sample_payload, CVE)


@pytest.mark.parametrize("value", ["", None, 5])
def test_bad_source_raises(sample_payload, value):
    metric_of(sample_payload)["source"] = value
    with pytest.raises(ValueError):
        analysis.extract_record(sample_payload, CVE)


def test_functions_do_not_mutate_payload(sample_payload):
    before = copy.deepcopy(sample_payload)
    report_for(sample_payload)
    assert sample_payload == before
