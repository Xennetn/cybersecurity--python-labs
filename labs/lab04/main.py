"""CLI: перегляд запису про вразливість у NVD за правилом варіанта."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

import requests

from labs.lab04 import analysis, api_client
from shared.student import VARIANT_NUMBER

CVE_PATTERN = re.compile(r"CVE-[0-9]{4}-[0-9]{4,}")


def _cve_id(value: str) -> str:
    if CVE_PATTERN.fullmatch(value) is None:
        raise argparse.ArgumentTypeError(
            "очікується формат CVE-YYYY-NNNN (регістр має значення)"
        )
    return value


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m labs.lab04.main",
        description="Перегляд запису CVE в NVD та застосування правила варіанта.",
    )
    parser.add_argument("--cve", required=True, type=_cve_id, help="ідентифікатор CVE")
    parser.add_argument(
        "--input",
        type=Path,
        default=None,
        help="локальний JSON-файл відповіді NVD (без мережевих запитів)",
    )
    return parser.parse_args(argv)


def _error(message: str) -> None:
    print(message, file=sys.stderr)


def load_response(path: Path | str) -> Any:
    """Читає UTF-8 JSON-файл із відповіддю NVD."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    """Точка входу; повертає код завершення (0, 1 або 2)."""
    if not analysis.is_valid_variant(VARIANT_NUMBER):
        _error("Помилка: VARIANT_NUMBER має бути цілим числом від 1 до 15.")
        return 2
    args = _parse_args(argv)

    try:
        if args.input is None:
            payload = api_client.fetch_response(args.cve)
        else:
            payload = load_response(args.input)
    except requests.exceptions.Timeout:
        _error("Помилка: перевищено час очікування відповіді NVD.")
        return 1
    except requests.exceptions.ConnectionError:
        _error("Помилка: не вдалося з'єднатися з NVD.")
        return 1
    except requests.exceptions.HTTPError as error:
        status = getattr(error.response, "status_code", None)
        _error(f"Помилка: NVD повернув HTTP-статус {status}.")
        return 1
    except requests.exceptions.JSONDecodeError:
        _error("Помилка: відповідь NVD не є коректним JSON.")
        return 1
    except api_client.UnexpectedStatusError as error:
        _error(f"Помилка: неочікуваний HTTP-статус {error.status_code}.")
        return 1
    except requests.exceptions.RequestException:
        _error("Помилка: не вдалося виконати запит до NVD.")
        return 1
    except (json.JSONDecodeError, UnicodeDecodeError):
        _error("Помилка: файл не є коректним UTF-8 JSON.")
        return 1
    except OSError:
        _error("Помилка: не вдалося прочитати вхідний файл.")
        return 1

    try:
        record = analysis.extract_record(payload, args.cve)
        report = analysis.build_report(record, args.cve, VARIANT_NUMBER)
    except ValueError as error:
        _error(f"Помилка даних: {error}.")
        return 1

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
