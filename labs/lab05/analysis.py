"""Очищення даних, групові зведення та числові характеристики."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import date
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

from labs.lab05.parsing import RAW_COLUMNS

VALID_GROUPS = frozenset({"group-1", "group-2", "group-3", "group-4"})
MISSING_Y_MARKERS = frozenset({"", "—"})
MIN_PAIRS = 3
CLEAN_COLUMNS = [*RAW_COLUMNS]
REJECTED_COLUMNS = [*RAW_COLUMNS, "reason"]
SUMMARY_COLUMNS = [
    "group",
    "rows",
    "known_y",
    "missing_y",
    "mean_y",
    "median_y",
    "above_count",
]

_DATE_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_NUMBER_PATTERN = re.compile(r"[+-]?[0-9]+(?:\.[0-9]+)?")


class AnalysisError(Exception):
    """Помилка аналізу або обчислення, після якої результат не записується."""


class NoCleanRowsError(AnalysisError):
    """Після очищення не лишилося жодного придатного рядка."""


@dataclass
class AnalysisResult:
    """Підсумок аналізу: таблиці та словник для summary.json."""

    clean: pd.DataFrame
    rejected: pd.DataFrame
    group_summary: pd.DataFrame
    summary: dict[str, Any]


# ---------- очищення ----------


def _text(value: Any) -> str:
    return "" if pd.isna(value) else str(value)


def _parse_number(text: str, label: str) -> float:
    """Перетворює текст на скінченне невід'ємне число; інакше ValueError."""
    candidate = text.strip().replace(",", ".")
    if _NUMBER_PATTERN.fullmatch(candidate) is None:
        raise ValueError(f"{label}: некоректний числовий текст {text!r}")
    value = float(candidate)
    if not math.isfinite(value):
        raise ValueError(f"{label}: нескінченне значення {text!r}")
    if value < 0:
        raise ValueError(f"{label}: від'ємне значення {text!r}")
    return value + 0.0  # -0.0 -> 0.0


def _validate_row(row: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    """Повертає (придатний рядок, None) або (None, причина відхилення)."""
    record_id = _text(row["record_id"]).strip()
    if not record_id:
        return None, "порожній record_id"

    observed_at = _text(row["observed_at"]).strip()
    try:
        if _DATE_PATTERN.fullmatch(observed_at) is None:
            raise ValueError
        date.fromisoformat(observed_at)
    except ValueError:
        return None, f"некоректна дата observed_at {observed_at!r}"

    group = _text(row["group"]).strip()
    if group not in VALID_GROUPS:
        return None, f"невідома група {group!r}"

    x_text = _text(row["x"]).strip()
    if not x_text:
        return None, "x: значення відсутнє"
    try:
        x_value = _parse_number(x_text, "x")
        y_text = _text(row["y"]).strip()
        y_value = (
            math.nan if y_text in MISSING_Y_MARKERS else _parse_number(y_text, "y")
        )
    except ValueError as error:
        return None, str(error)

    return {
        "source_file": _text(row["source_file"]),
        "card_index": int(row["card_index"]),
        "record_id": record_id,
        "observed_at": observed_at,
        "group": group,
        "x": x_value,
        "y": y_value,
    }, None


def clean_data(
    raw: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, int]]:
    """Очищає первинну таблицю за правилами розділу 3.3.

    Повертає (clean, rejected, quality). Порядок: перевірка обов'язкових полів,
    перетворення x і y, відхилення, видалення дублікатів за record_id (перша поява).
    """
    valid_rows: list[dict[str, Any]] = []
    rejected_rows: list[dict[str, Any]] = []
    for row in raw.to_dict("records"):
        parsed, reason = _validate_row(row)
        if parsed is None:
            primary = {c: _text(row.get(c)) for c in RAW_COLUMNS}
            primary["card_index"] = int(row["card_index"])
            rejected_rows.append({**primary, "reason": reason})
        else:
            valid_rows.append(parsed)

    valid = pd.DataFrame(valid_rows, columns=CLEAN_COLUMNS)
    valid["card_index"] = valid["card_index"].astype("int64")
    valid["x"] = valid["x"].astype("float64")
    valid["y"] = valid["y"].astype("float64")
    valid["observed_at"] = pd.to_datetime(valid["observed_at"], format="%Y-%m-%d")

    clean = valid.drop_duplicates(subset="record_id", keep="first").reset_index(
        drop=True
    )
    rejected = pd.DataFrame(rejected_rows, columns=REJECTED_COLUMNS)

    quality = {
        "raw_count": len(raw),
        "rejected_count": len(rejected),
        "duplicate_count": len(valid) - len(clean),
        "clean_count": len(clean),
        "missing_y_count": int(clean["y"].isna().sum()),
    }
    if quality["raw_count"] != (
        quality["rejected_count"] + quality["duplicate_count"] + quality["clean_count"]
    ):
        raise AnalysisError("порушено рівність raw = rejected + duplicate + clean")
    return clean, rejected, quality


# ---------- зведення та NumPy ----------


def group_summary(clean: pd.DataFrame, threshold: float) -> pd.DataFrame:
    """Зведення за групами (groupby + agg); відсортоване за group."""
    grouped = clean.groupby("group", sort=True)["y"]
    summary = grouped.agg(
        rows="size", known_y="count", mean_y="mean", median_y="median"
    )
    summary["missing_y"] = summary["rows"] - summary["known_y"]
    above = (clean["y"] >= threshold).groupby(clean["group"]).sum()
    summary["above_count"] = above.reindex(summary.index).fillna(0).astype("int64")
    summary = summary.reset_index()[SUMMARY_COLUMNS]
    for column in ("rows", "known_y", "missing_y"):
        summary[column] = summary[column].astype("int64")
    for column in ("mean_y", "median_y"):
        if not np.isfinite(summary[column].dropna().to_numpy(dtype=float)).all():
            raise AnalysisError(f"групове {column} не є скінченним числом")
    return summary


def numpy_summary(clean: pd.DataFrame) -> dict[str, float | None]:
    """Середнє та стандартне відхилення (ddof=0) усіх відомих y."""
    values = clean["y"].dropna().to_numpy(dtype=float)
    if values.size == 0:
        return {"mean_y": None, "std_y": None}
    with np.errstate(all="ignore"):
        mean = float(np.mean(values))
        std = float(np.std(values, ddof=0))
    if not (math.isfinite(mean) and math.isfinite(std)):
        raise AnalysisError("середнє або стандартне відхилення y не є скінченним")
    return {"mean_y": mean, "std_y": std}


# ---------- кореляція ----------


def pearson_result(x: Any, y: Any) -> dict[str, Any]:
    """Пірсон за повними парами (одна маска); статуси ok / insufficient_data / constant_input."""
    xs = np.asarray(x, dtype=float)
    ys = np.asarray(y, dtype=float)
    mask = ~(np.isnan(xs) | np.isnan(ys))
    xs, ys = xs[mask], ys[mask]
    pairs = int(xs.size)
    if pairs < MIN_PAIRS:
        return {"pairs": pairs, "r": None, "status": "insufficient_data"}
    if np.all(xs == xs[0]) or np.all(ys == ys[0]):
        return {"pairs": pairs, "r": None, "status": "constant_input"}
    with np.errstate(all="ignore"):
        r = float(stats.pearsonr(xs, ys).statistic)
    if not math.isfinite(r):
        raise AnalysisError("коефіцієнт кореляції не є скінченним числом")
    return {"pairs": pairs, "r": r, "status": "ok"}


def correlation_summary(clean: pd.DataFrame) -> dict[str, Any]:
    """Кореляція для всього набору та для кожної групи."""
    by_group = {
        str(name): pearson_result(part["x"], part["y"])
        for name, part in clean.groupby("group", sort=True)
    }
    return {"overall": pearson_result(clean["x"], clean["y"]), "by_group": by_group}


# ---------- повний аналіз ----------


def run_analysis(raw: pd.DataFrame, variant: int, threshold: float) -> AnalysisResult:
    """Очищення, зведення, NumPy і кореляції; нічого не читає й не записує."""
    clean, rejected, quality = clean_data(raw)
    if quality["clean_count"] == 0:
        raise NoCleanRowsError("після очищення не лишилося придатних рядків")
    numpy_part = numpy_summary(clean)
    summary_table = group_summary(clean, threshold)
    summary = {
        "variant": variant,
        "threshold": threshold,
        "quality": quality,
        "numpy_summary": numpy_part,
        "correlation": correlation_summary(clean),
    }
    return AnalysisResult(clean, rejected, summary_table, summary)
