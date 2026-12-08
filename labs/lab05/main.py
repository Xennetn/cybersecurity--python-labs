"""Аналіз погодних спостережень з HTML-сторінок (ЛР №5, варіант 9)."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from labs.lab05 import analysis
from labs.lab05.parsing import PageStructureError, parse_page
from shared.student import VARIANT_NUMBER

PAGE_FILES = ("page_1.html", "page_2.html")
OUTPUT_FILES = ("clean.csv", "rejected.csv", "group_summary.csv", "summary.json")


@dataclass(frozen=True)
class VariantSettings:
    """Налаштування варіанта: предметна сфера, одиниці та поріг для y."""

    number: int
    domain: str
    x_label: str
    y_label: str
    threshold: float


VARIANT_SETTINGS = {
    9: VariantSettings(
        number=9,
        domain="Погода: добове спостереження станції",
        x_label="Кількість опадів, мм",
        y_label="Швидкість вітру, м/с",
        threshold=15,
    )
}


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m labs.lab05.main",
        description="Парсинг двох HTML-сторінок і формування аналітичного звіту.",
    )
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    return parser.parse_args(argv)


def _error(message: str) -> None:
    print(message, file=sys.stderr)


def _float_text(value: float) -> str:
    text = repr(float(value))
    return text.removesuffix(".0")


def _csv(table: pd.DataFrame) -> str:
    return table.to_csv(
        index=False, na_rep="", float_format=_float_text, lineterminator="\n"
    )


def _render_outputs(result: analysis.AnalysisResult) -> dict[str, str]:
    """Готує вміст усіх вихідних файлів у пам'яті (до будь-якого запису)."""
    clean = result.clean.assign(
        observed_at=result.clean["observed_at"].dt.strftime("%Y-%m-%d")
    )
    summary_text = json.dumps(
        result.summary, ensure_ascii=False, indent=2, allow_nan=False
    )
    return {
        "clean.csv": _csv(clean),
        "rejected.csv": _csv(result.rejected),
        "group_summary.csv": _csv(result.group_summary),
        "summary.json": summary_text + "\n",
    }


def _output_dir_is_usable(path: Path) -> bool:
    return not path.exists() or (path.is_dir() and not any(path.iterdir()))


def main(argv: list[str] | None = None) -> int:
    """Точка входу; повертає код завершення (0 — успіх, 1 — помилка, 2 — налаштування)."""
    settings = VARIANT_SETTINGS.get(VARIANT_NUMBER)
    if (
        isinstance(VARIANT_NUMBER, bool)
        or not isinstance(VARIANT_NUMBER, int)
        or settings is None
    ):
        _error(
            "Помилка: у цій роботі реалізовано лише варіант 9; "
            f"VARIANT_NUMBER = {VARIANT_NUMBER!r}."
        )
        return 2
    args = _parse_args(argv)
    input_dir: Path = args.input_dir
    output_dir: Path = args.output_dir

    try:
        usable = _output_dir_is_usable(output_dir)
    except OSError:
        _error(f"Помилка: не вдалося перевірити каталог результатів {output_dir}.")
        return 1
    if not usable:
        _error(
            f"Помилка: каталог результатів {output_dir} непорожній; "
            "оберіть новий або порожній каталог (файли не перезаписано)."
        )
        return 1

    records: list[dict] = []
    for name in PAGE_FILES:
        path = input_dir / name
        try:
            html = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            _error(f"Помилка: файл не знайдено: {path}")
            return 1
        except UnicodeDecodeError:
            _error(f"Помилка: файл не є коректним UTF-8: {path}")
            return 1
        except OSError:
            _error(f"Помилка: не вдалося прочитати файл: {path}")
            return 1
        try:
            records.extend(parse_page(html, name))
        except PageStructureError as error:
            _error(f"Помилка структури сторінки: {error}")
            return 1

    raw = pd.DataFrame(records)
    try:
        result = analysis.run_analysis(raw, settings.number, settings.threshold)
        outputs = _render_outputs(result)
    except analysis.AnalysisError as error:
        _error(f"Помилка аналізу: {error}.")
        return 1
    except ValueError:
        _error("Помилка обчислення: результат містить NaN або нескінченність.")
        return 1

    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        for name, content in outputs.items():
            (output_dir / name).write_text(content, encoding="utf-8", newline="")
    except OSError:
        _error(f"Помилка запису у {output_dir}: результат неповний.")
        return 1

    quality = result.summary["quality"]
    print(
        f"Готово. Результати збережено в {output_dir}: {', '.join(OUTPUT_FILES)}.\n"
        f"Записів: {quality['raw_count']} -> чистих {quality['clean_count']} "
        f"(відхилено {quality['rejected_count']}, "
        f"дублікатів {quality['duplicate_count']}, "
        f"пропусків y {quality['missing_y_count']})."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
