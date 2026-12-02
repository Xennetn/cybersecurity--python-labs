# Лабораторна робота №4 — NVD API та тестування (варіант 9)

Консольна утиліта шукає запис CVE в NVD CVE API 2.0 (або читає локальний JSON),
застосовує правило варіанта й виводить JSON-звіт.

**Варіант 9:** `score >= 5.0` і `attackVector == LOCAL` у тій самій вибраній оцінці CVSS v3.1.
Стан `review` — лише відповідність навчальному правилу, а не пріоритет усунення в реальній системі.

## Встановлення

Python 3.12+, з кореня репозиторію в активованому віртуальному середовищі:

```bash
pip install requests pytest ruff
pip freeze | grep -iE "^(requests|pytest|ruff)=="   # зафіксуйте версії в requirements.txt
```

Ключ `NVD_API_KEY` необов'язковий; якщо заданий, передається в заголовку `apiKey`.

## Запуск

Локальний режим (без мережі):

```bash
python -m labs.lab04.main --cve CVE-2099-10001 --input labs/lab04/data/nvd_sample.json
```

Один ручний запит до NVD:

```bash
python -m labs.lab04.main --cve CVE-2021-44228
```

Коди завершення: `0` — звіт сформовано (зокрема `not_found`, `insufficient_data`),
`1` — помилка отримання, читання чи перевірки даних, `2` — неправильні аргументи або номер варіанта.
Звіт — у stdout, помилки — у stderr.

## Формат звіту

`cve_id`, `variant`, `description`, `vuln_status`, `cvss_version`, `score`, `score_source`,
`vector`, `rule` (`threshold`, `field`, `expected`), `observed`, `decision`
(`not_found` | `rejected` | `insufficient_data` | `review` | `other`). Відсутні значення — `null`.

## Перевірка

```bash
python -m pytest labs/lab04/tests -q
ruff check labs/lab04
ruff format --check labs/lab04
```
