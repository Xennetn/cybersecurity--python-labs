"""Розбір HTML-сторінок спостережень у первинні записи."""

from __future__ import annotations

from typing import Any

from bs4 import BeautifulSoup, Tag

CONTAINER_SELECTOR = "main#measurements"
CARD_SELECTOR = "article.measurement"
RAW_COLUMNS = [
    "source_file",
    "card_index",
    "record_id",
    "observed_at",
    "group",
    "x",
    "y",
]


class PageStructureError(ValueError):
    """Структура сторінки не відповідає очікуваній (немає контейнера чи карток)."""


def _field_text(card: Tag, selector: str) -> str:
    """Текст першого елемента за селектором у межах картки або порожній рядок."""
    element = card.select_one(selector)
    return "" if element is None else element.get_text(" ", strip=True)


def _attribute(element: Tag | None, name: str) -> str:
    """Значення атрибута без крайніх пробілів або порожній рядок."""
    if element is None:
        return ""
    value: Any = element.get(name)
    return value.strip() if isinstance(value, str) else ""


def parse_page(html: str, source_file: str) -> list[dict[str, Any]]:
    """Повертає первинні записи сторінки (x і y залишаються рядками).

    Картки шукаються лише всередині ``main#measurements``; службовий текст і числа
    поза контейнером ігноруються. Відсутні поля дають порожній рядок.
    Піднімає PageStructureError, якщо немає контейнера або жодної картки.
    """
    soup = BeautifulSoup(html, "html.parser")
    container = soup.select_one(CONTAINER_SELECTOR)
    if container is None:
        raise PageStructureError(
            f"{source_file}: не знайдено контейнер {CONTAINER_SELECTOR}"
        )
    cards = container.select(CARD_SELECTOR)
    if not cards:
        raise PageStructureError(
            f"{source_file}: у контейнері немає карток {CARD_SELECTOR}"
        )

    records: list[dict[str, Any]] = []
    for index, card in enumerate(cards, start=1):
        records.append(
            {
                "source_file": source_file,
                "card_index": index,
                "record_id": _attribute(card, "data-id"),
                "observed_at": _attribute(card.select_one("time"), "datetime"),
                "group": _field_text(card, ".group"),
                "x": _field_text(card, ".x"),
                "y": _field_text(card, ".y"),
            }
        )
    return records
