"""Перевірка відповіді NVD та правило аналізу за варіантом."""

from __future__ import annotations

import copy
import math
from typing import Any

SUPPORTED_VERSION = "3.1"

ALLOWED_VALUES: dict[str, frozenset[str]] = {
    "attackVector": frozenset({"NETWORK", "ADJACENT_NETWORK", "LOCAL", "PHYSICAL"}),
    "attackComplexity": frozenset({"LOW", "HIGH"}),
    "privilegesRequired": frozenset({"NONE", "LOW", "HIGH"}),
    "userInteraction": frozenset({"NONE", "REQUIRED"}),
    "scope": frozenset({"UNCHANGED", "CHANGED"}),
    "confidentialityImpact": frozenset({"NONE", "LOW", "HIGH"}),
    "integrityImpact": frozenset({"NONE", "LOW", "HIGH"}),
    "availabilityImpact": frozenset({"NONE", "LOW", "HIGH"}),
}

# variant -> (threshold, field, expected)
VARIANT_RULES: dict[int, tuple[float, str, str]] = {
    1: (7.0, "attackVector", "NETWORK"),
    2: (8.0, "attackComplexity", "LOW"),
    3: (7.0, "privilegesRequired", "NONE"),
    4: (8.0, "userInteraction", "NONE"),
    5: (7.0, "confidentialityImpact", "HIGH"),
    6: (7.0, "integrityImpact", "HIGH"),
    7: (7.0, "availabilityImpact", "HIGH"),
    8: (9.0, "scope", "CHANGED"),
    9: (5.0, "attackVector", "LOCAL"),
    10: (6.0, "privilegesRequired", "LOW"),
    11: (6.0, "userInteraction", "REQUIRED"),
    12: (6.0, "confidentialityImpact", "LOW"),
    13: (6.0, "integrityImpact", "LOW"),
    14: (6.0, "availabilityImpact", "LOW"),
    15: (8.0, "attackComplexity", "HIGH"),
}


def _invalid(message: str) -> ValueError:
    """Створює ValueError для порушення контракту даних."""
    return ValueError(message)


def is_valid_variant(variant: Any) -> bool:
    """Ціле число від 1 до 15, що не є bool."""
    return (
        isinstance(variant, int)
        and not isinstance(variant, bool)
        and 1 <= variant <= len(VARIANT_RULES)
    )


def _optional_str(container: dict[str, Any], key: str, label: str) -> str | None:
    """Відсутнє поле -> None; наявне має бути непорожнім рядком."""
    if key not in container:
        return None
    value = container[key]
    if not isinstance(value, str) or not value.strip():
        raise _invalid(f"{label} має бути непорожнім рядком")
    return value


def _english_description(cve: dict[str, Any]) -> str | None:
    if "descriptions" not in cve:
        return None
    descriptions = cve["descriptions"]
    if not isinstance(descriptions, list):
        raise _invalid("descriptions має бути списком")
    chosen: str | None = None
    for item in descriptions:
        if not isinstance(item, dict):
            raise _invalid("елемент descriptions має бути об'єктом")
        lang, value = item.get("lang"), item.get("value")
        if not isinstance(lang, str) or not isinstance(value, str):
            raise _invalid("lang і value в descriptions мають бути рядками")
        if chosen is None and lang == "en" and value.strip():
            chosen = value
    return chosen


def _validated_score(value: Any) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or not 0 <= value <= 10
    ):
        raise _invalid("baseScore має бути скінченним числом від 0 до 10")
    return float(value)


def _select_metric(cve: dict[str, Any]) -> dict[str, Any] | None:
    """Вибирає оцінку v3.1 (перша Primary або перша в списку); None, якщо оцінок немає."""
    if "metrics" not in cve:
        return None
    metrics = cve["metrics"]
    if not isinstance(metrics, dict):
        raise _invalid("metrics має бути об'єктом")
    if "cvssMetricV31" not in metrics:
        return None
    items = metrics["cvssMetricV31"]
    if not isinstance(items, list):
        raise _invalid("cvssMetricV31 має бути списком")
    if not items:
        return None
    if not all(isinstance(item, dict) for item in items):
        raise _invalid("елементи cvssMetricV31 мають бути об'єктами")
    for item in items:
        if item.get("type") == "Primary":
            return item
    return items[0]


def extract_record(payload: Any, cve_id: str) -> dict[str, Any] | None:
    """Перевіряє відповідь NVD і повертає внутрішній запис або None, якщо запису немає.

    Формат запису (словник):
        cve_id: str            — запитаний ідентифікатор;
        status: str | None     — vulnStatus;
        description: str | None — перший непорожній англійський опис;
        score: float | None    — baseScore вибраної оцінки v3.1;
        source: str | None     — source вибраної оцінки;
        version: str | None    — cvssData.version ("3.1" або None);
        vector: str | None     — cvssData.vectorString;
        metrics: dict          — копії наявних полів cvssData з ALLOWED_VALUES
                                 (значення не перевірені; перевіряє build_report).
    Для Rejected і відсутнього статусу оцінки не аналізуються (поля None, metrics = {}).
    Піднімає ValueError за порушення структури. payload не змінюється.
    """
    if not isinstance(payload, dict):
        raise _invalid("відповідь має бути JSON-об'єктом")
    vulnerabilities = payload.get("vulnerabilities")
    if not isinstance(vulnerabilities, list):
        raise _invalid("vulnerabilities має бути списком")
    if len(vulnerabilities) > 1:
        raise _invalid("очікується не більше одного елемента vulnerabilities")
    if not vulnerabilities:
        return None

    item = vulnerabilities[0]
    if not isinstance(item, dict) or not isinstance(item.get("cve"), dict):
        raise _invalid("елемент vulnerabilities має містити об'єкт cve")
    cve = item["cve"]
    if cve.get("id") != cve_id:
        raise _invalid("cve.id не збігається із запитаним ідентифікатором")

    status = _optional_str(cve, "vulnStatus", "vulnStatus")
    description = _english_description(cve)
    record: dict[str, Any] = {
        "cve_id": cve_id,
        "status": status,
        "description": description,
        "score": None,
        "source": None,
        "version": None,
        "vector": None,
        "metrics": {},
    }
    if status is None or status == "Rejected":
        return record

    metric = _select_metric(cve)
    if metric is None:
        return record

    cvss_data = metric.get("cvssData")
    if not isinstance(cvss_data, dict):
        raise _invalid("cvssData має бути об'єктом")
    score = _validated_score(cvss_data.get("baseScore"))
    source = _optional_str(metric, "source", "source")
    version = _optional_str(cvss_data, "version", "version")
    if version is not None and version != SUPPORTED_VERSION:
        raise _invalid(f"version має дорівнювати {SUPPORTED_VERSION!r}")
    vector = _optional_str(cvss_data, "vectorString", "vectorString")

    record.update(
        score=score,
        source=source,
        version=version,
        vector=vector,
        metrics={
            name: copy.deepcopy(cvss_data[name])
            for name in ALLOWED_VALUES
            if name in cvss_data
        },
    )
    return record


def build_report(
    record: dict[str, Any] | None, cve_id: str, variant: int
) -> dict[str, Any]:
    """Застосовує правило варіанта до запису й повертає словник звіту."""
    if not is_valid_variant(variant):
        raise _invalid("variant має бути цілим числом від 1 до 15")
    threshold, field, expected = VARIANT_RULES[variant]
    report: dict[str, Any] = {
        "cve_id": cve_id,
        "variant": variant,
        "description": None,
        "vuln_status": None,
        "cvss_version": None,
        "score": None,
        "score_source": None,
        "vector": None,
        "rule": {"threshold": threshold, "field": field, "expected": expected},
        "observed": None,
        "decision": "not_found",
    }
    if record is None:
        return report

    report["description"] = record["description"]
    report["vuln_status"] = record["status"]
    if record["status"] == "Rejected":
        report["decision"] = "rejected"
        return report
    if record["status"] is None:
        report["decision"] = "insufficient_data"
        return report

    report.update(
        cvss_version=record["version"],
        score=record["score"],
        score_source=record["source"],
        vector=record["vector"],
    )
    metrics = record["metrics"]
    if record["score"] is None or field not in metrics:
        report["decision"] = "insufficient_data"
        return report

    observed = metrics[field]
    if not isinstance(observed, str) or observed not in ALLOWED_VALUES[field]:
        raise _invalid(f"{field} має недопустиме значення")
    report["observed"] = observed
    matches = record["score"] >= threshold and observed == expected
    report["decision"] = "review" if matches else "other"
    return report
