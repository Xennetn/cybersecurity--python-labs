from __future__ import annotations

import os
from typing import Any

import requests

NVD_URL = "https://services.nvd.nist.gov/rest/json/cves/2.0"
TIMEOUT = (3.05, 10)


class UnexpectedStatusError(Exception):
    """Сервер повернув успішний, але неочікуваний HTTP-статус (не 200)."""

    def __init__(self, status_code: int) -> None:
        super().__init__(f"Unexpected HTTP status: {status_code}")
        self.status_code = status_code


def build_headers() -> dict[str, str]:
    """Повертає заголовки запиту; apiKey додається лише для непорожнього NVD_API_KEY."""
    headers = {"Accept": "application/json"}
    key = os.getenv("NVD_API_KEY")
    if key is not None and key.strip():
        headers["apiKey"] = key.strip()
    return headers


def fetch_response(cve_id: str) -> Any:
    """Виконує один GET до NVD і повертає декодований JSON-об'єкт.

    Піднімає винятки Requests (з'єднання, таймаут, HTTPError, JSONDecodeError)
    та UnexpectedStatusError, якщо статус відрізняється від 200.
    """
    response = requests.get(
        NVD_URL,
        params={"cveId": cve_id},
        headers=build_headers(),
        timeout=TIMEOUT,
        allow_redirects=False,
    )
    response.raise_for_status()
    if response.status_code != 200:
        raise UnexpectedStatusError(response.status_code)
    return response.json()
