# Лабораторна робота №5 — парсинг HTML та аналіз даних (варіант 9)

**Варіант 9.** Погода: добове спостереження станції.
x — кількість опадів, мм; y — швидкість вітру, м/с; відбір за правилом `y >= 15` (T = 15).

Програма читає `page_1.html` і `page_2.html`, виділяє картки `main#measurements article.measurement`
(Beautiful Soup, `html.parser`), очищає дані (pandas), рахує зведення (groupby/agg), середнє та
стандартне відхилення (NumPy, `ddof=0`) і кореляцію Пірсона (SciPy) за повними парами.

## Встановлення

Python 3.12+, з кореня репозиторію в активованому віртуальному середовищі:

```bash
pip install beautifulsoup4 "numpy>=2,<3" "pandas>=2.2.2,<4" "scipy>=1.13,<2"
pip freeze | grep -iE "^(beautifulsoup4|numpy|pandas|scipy)=="   # додайте версії до requirements.txt
```

Перевірено з: beautifulsoup4 4.15.0, numpy 2.5.4, pandas 3.0.6, scipy 1.18.1, Python 3.12.

## Запуск

```bash
python -m labs.lab05.main --input-dir labs/lab05/data/variant_09 --output-dir labs/lab05/results/run_01
```

Каталог результатів має бути новим або порожнім; непорожній каталог не перезаписується.
Для наступного запуску вкажіть інший каталог (наприклад, `run_02`).
Номер варіанта береться з `shared.student.VARIANT_NUMBER` (реалізовано лише 9).

## Вихідні файли

| Файл | Зміст |
|---|---|
| `clean.csv` | чисті записи (`source_file, card_index, record_id, observed_at, group, x, y`); пропущений y — порожня комірка |
| `rejected.csv` | відхилені рядки з первинними полями та колонкою `reason` |
| `group_summary.csv` | `group, rows, known_y, missing_y, mean_y, median_y, above_count` |
| `summary.json` | варіант, поріг, показники якості, NumPy-результати, кореляції (загальна та за групами) |

Коди завершення: `0` — успіх; `1` — відсутній файл, неправильний UTF-8, структура сторінки,
порожній результат очищення, помилка обчислення, непорожній каталог результатів чи помилка запису;
`2` — непідтримуваний варіант або неправильні аргументи.

## Перевірка

```bash
python -m pytest labs/lab05/tests -q
ruff check labs/lab05
ruff format --check labs/lab05
```

Очікувані кількості для даних варіанта: 40 карток → 4 відхилено, 2 дублікати, 34 чистих, 2 пропуски y;
32 повні пари (x, y); у групах 1–4 — 9, 9, 8, 8 рядків; у `group-4` кореляція має статус `constant_input`.
