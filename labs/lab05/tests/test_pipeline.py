import math
import statistics

import numpy as np
import pandas as pd
import pytest

from labs.lab05 import analysis
from labs.lab05.parsing import RAW_COLUMNS, PageStructureError, parse_page

HTML = """<!doctype html><html><body>
<p>Службовий текст</p>
<aside><span class="y">999999</span>Це не запис.</aside>
<main id="measurements">
<article class="measurement featured" data-id="T-001">
  <h2>Спостереження <span>1</span></h2>
  <time datetime="2026-10-19">Дата: 2026-10-19</time>
  <span class="group"> group-1 </span>
  <span class="x"> 5 </span>
  <span class="y"> 12,5 </span>
</article>
<article class="measurement" data-id="T-002">
  <time datetime="2026-10-20">Дата: 2026-10-20</time>
  <span class="group">group-2</span>
  <span class="x">7</span>
</article>
</main></body></html>"""


def make_raw(rows):
    """rows: (record_id, observed_at, group, x, y) -> первинна таблиця."""
    records = [
        {
            "source_file": "page_1.html",
            "card_index": index,
            "record_id": rid,
            "observed_at": date,
            "group": group,
            "x": x,
            "y": y,
        }
        for index, (rid, date, group, x, y) in enumerate(rows, start=1)
    ]
    return pd.DataFrame(records, columns=RAW_COLUMNS)


def row(rid="A", date="2026-10-19", group="group-1", x="1", y="1"):
    return (rid, date, group, x, y)


# ---------- парсинг ----------


def test_parse_page_reads_cards_inside_container_only():
    records = parse_page(HTML, "page_1.html")
    assert records == [
        {
            "source_file": "page_1.html",
            "card_index": 1,
            "record_id": "T-001",
            "observed_at": "2026-10-19",
            "group": "group-1",
            "x": "5",
            "y": "12,5",
        },
        {
            "source_file": "page_1.html",
            "card_index": 2,
            "record_id": "T-002",
            "observed_at": "2026-10-20",
            "group": "group-2",
            "x": "7",
            "y": "",
        },
    ]
    assert all("999999" not in str(r.values()) for r in records)


def test_parse_page_missing_container_raises():
    with pytest.raises(PageStructureError):
        parse_page(
            "<html><body><article class='measurement'></article></body></html>", "p"
        )


def test_parse_page_no_cards_raises():
    with pytest.raises(PageStructureError):
        parse_page('<main id="measurements"><p>порожньо</p></main>', "p")


def test_parse_page_missing_attributes_give_empty_strings():
    html = '<main id="measurements"><article class="measurement"></article></main>'
    (record,) = parse_page(html, "p")
    assert record["record_id"] == ""
    assert record["observed_at"] == ""
    assert record["x"] == record["y"] == record["group"] == ""


# ---------- очищення ----------


def test_decimal_comma_and_dot_are_converted():
    clean, rejected, _ = analysis.clean_data(
        make_raw([row("A", x="1,5", y=" 2,25 "), row("B", x="3.5", y="4.75")])
    )
    assert clean["x"].tolist() == [1.5, 3.5]
    assert clean["y"].tolist() == [2.25, 4.75]
    assert len(rejected) == 0


@pytest.mark.parametrize("missing", ["", "—", "   "])
def test_missing_y_is_kept(missing):
    clean, rejected, quality = analysis.clean_data(make_raw([row("A", y=missing)]))
    assert len(rejected) == 0
    assert quality["missing_y_count"] == 1
    assert math.isnan(clean["y"].iloc[0])


def test_zero_is_known_value_not_missing():
    clean, _, quality = analysis.clean_data(make_raw([row("A", x="0", y="0")]))
    assert clean["y"].iloc[0] == 0
    assert quality["missing_y_count"] == 0


@pytest.mark.parametrize(
    ("bad_row", "reason_part"),
    [
        (row("A", y="abc"), "y"),
        (row("A", y="помилка"), "y"),
        (row("A", y="-0,75"), "від'ємне"),
        (row("A", x="-1"), "від'ємне"),
        (row("A", x=""), "x"),
        (row("A", x="—"), "x"),
        (row("A", x="nan"), "x"),
        (row("A", y="inf"), "y"),
        (row("A", y="1e3"), "y"),
        (row("A", y="1_0"), "y"),
        (row("A", y="٣"), "y"),  # арабсько-індійська цифра
        (row("A", y="1" * 400), "нескінченне"),
        (row("", y="1"), "record_id"),
        (row("   "), "record_id"),
        (row("A", date="2026-02-30"), "дата"),
        (row("A", date="2026-1-5"), "дата"),
        (row("A", date="20261019"), "дата"),
        (row("A", date="19.10.2026"), "дата"),
        (row("A", date=""), "дата"),
        (row("A", group="group-5"), "груп"),
        (row("A", group="Group-1"), "груп"),
        (row("A", group=""), "груп"),
    ],
)
def test_invalid_rows_are_rejected_with_reason(bad_row, reason_part):
    clean, rejected, quality = analysis.clean_data(make_raw([bad_row]))
    assert len(clean) == 0
    assert len(rejected) == 1
    reason = rejected["reason"].iloc[0]
    assert reason
    assert reason_part in reason
    assert quality["rejected_count"] == 1
    assert quality["raw_count"] == 1


def test_rejected_frame_has_headers_even_when_empty():
    _, rejected, _ = analysis.clean_data(make_raw([row("A")]))
    assert list(rejected.columns) == [*RAW_COLUMNS, "reason"]
    assert len(rejected) == 0


def test_duplicates_keep_first_and_are_counted_separately():
    raw = make_raw(
        [
            row("A", x="1", y="10"),
            row("B", x="2", y="20"),
            row("A", x="9", y="90"),
            row("A", x="8", y="80"),
        ]
    )
    clean, rejected, quality = analysis.clean_data(raw)
    assert clean["record_id"].tolist() == ["A", "B"]
    assert clean["x"].tolist() == [1.0, 2.0]
    assert clean["card_index"].tolist() == [1, 2]
    assert quality == {
        "raw_count": 4,
        "rejected_count": 0,
        "duplicate_count": 2,
        "clean_count": 2,
        "missing_y_count": 0,
    }
    assert len(rejected) == 0


def test_invalid_first_occurrence_does_not_block_valid_second():
    raw = make_raw([row("A", y="abc"), row("A", y="5")])
    clean, rejected, quality = analysis.clean_data(raw)
    assert clean["y"].tolist() == [5.0]
    assert quality["rejected_count"] == 1
    assert quality["duplicate_count"] == 0
    assert len(rejected) == 1


def test_duplicate_key_ignores_source_file():
    raw = make_raw([row("A"), row("A")])
    raw.loc[1, "source_file"] = "page_2.html"
    clean, _, quality = analysis.clean_data(raw)
    assert clean["source_file"].tolist() == ["page_1.html"]
    assert quality["duplicate_count"] == 1


def test_quality_identity_and_dtypes():
    raw = make_raw(
        [
            row("A", y="1"),
            row("B", y=""),
            row("A", y="3"),
            row("C", y="oops"),
        ]
    )
    clean, _, q = analysis.clean_data(raw)
    assert (
        q["raw_count"] == q["rejected_count"] + q["duplicate_count"] + q["clean_count"]
    )
    assert q["missing_y_count"] == 1
    assert pd.api.types.is_float_dtype(clean["x"])
    assert pd.api.types.is_float_dtype(clean["y"])
    assert pd.api.types.is_datetime64_any_dtype(clean["observed_at"])


# ---------- контрольний приклад 6.2 ----------


def control_raw():
    return make_raw(
        [
            row("A", x="1", y="10"),
            row("B", x="2", y=""),
            row("C", x="3", y="30"),
        ]
    )


def test_control_example_summary_json_matches_spec():
    result = analysis.run_analysis(control_raw(), variant=1, threshold=30)
    assert result.summary == {
        "variant": 1,
        "threshold": 30,
        "quality": {
            "raw_count": 3,
            "rejected_count": 0,
            "duplicate_count": 0,
            "clean_count": 3,
            "missing_y_count": 1,
        },
        "numpy_summary": {"mean_y": 20.0, "std_y": 10.0},
        "correlation": {
            "overall": {"pairs": 2, "r": None, "status": "insufficient_data"},
            "by_group": {
                "group-1": {"pairs": 2, "r": None, "status": "insufficient_data"}
            },
        },
    }


def test_control_example_group_summary():
    table = analysis.run_analysis(control_raw(), 1, 30).group_summary
    assert table.to_dict("records") == [
        {
            "group": "group-1",
            "rows": 3,
            "known_y": 2,
            "missing_y": 1,
            "mean_y": 20.0,
            "median_y": 20.0,
            "above_count": 1,
        }
    ]


def test_threshold_boundary_is_inclusive():
    raw = make_raw([row("A", y="14.99"), row("B", y="15"), row("C", y="15.01")])
    table = analysis.group_summary(analysis.clean_data(raw)[0], 15)
    assert table["above_count"].tolist() == [2]


def test_group_with_only_missing_y():
    raw = make_raw([row("A", group="group-2", y=""), row("B", group="group-1", y="4")])
    table = analysis.group_summary(analysis.clean_data(raw)[0], 1)
    first, second = table.to_dict("records")
    assert first["group"] == "group-1"  # сортування за group
    assert second["group"] == "group-2"
    assert second["rows"] == 1
    assert second["known_y"] == 0
    assert second["missing_y"] == 1
    assert second["above_count"] == 0
    assert math.isnan(second["mean_y"])
    assert math.isnan(second["median_y"])


def test_all_y_missing_gives_null_numpy_and_insufficient_corr():
    raw = make_raw([row("A", y=""), row("B", x="2", y="—"), row("C", x="3", y="")])
    summary = analysis.run_analysis(raw, 9, 15).summary
    assert summary["numpy_summary"] == {"mean_y": None, "std_y": None}
    assert summary["correlation"]["overall"] == {
        "pairs": 0,
        "r": None,
        "status": "insufficient_data",
    }


def test_no_clean_rows_raises():
    with pytest.raises(analysis.NoCleanRowsError):
        analysis.run_analysis(make_raw([row("A", y="abc")]), 9, 15)


def test_numpy_overflow_is_reported_as_error():
    big = "1" + "0" * 308
    raw = make_raw([row("A", y=big), row("B", x="2", y=big)])
    with pytest.raises(analysis.AnalysisError):
        analysis.run_analysis(raw, 9, 15)


# ---------- кореляція ----------


def test_perfect_negative_correlation():
    result = analysis.pearson_result([1, 2, 3], [3, 2, 1])
    assert result["status"] == "ok"
    assert result["pairs"] == 3
    assert result["r"] == pytest.approx(-1.0)


def test_perfect_positive_correlation():
    assert analysis.pearson_result([1, 2, 3, 4], [2, 4, 6, 8])["r"] == pytest.approx(
        1.0
    )


@pytest.mark.parametrize(
    ("x", "y"),
    [([1, 1, 1], [1, 2, 3]), ([1, 2, 3], [5, 5, 5])],
)
def test_constant_input(x, y):
    assert analysis.pearson_result(x, y) == {
        "pairs": 3,
        "r": None,
        "status": "constant_input",
    }


@pytest.mark.parametrize("n", [0, 1, 2])
def test_insufficient_pairs(n):
    result = analysis.pearson_result(list(range(n)), list(range(n)))
    assert result == {"pairs": n, "r": None, "status": "insufficient_data"}


def test_pairs_are_selected_with_one_mask():
    # Після відкидання пари з NaN залишаються (1,1), (3,3), (4,4) -> r = 1.
    result = analysis.pearson_result([1, 2, 3, 4], [1, np.nan, 3, 4])
    assert result["pairs"] == 3
    assert result["r"] == pytest.approx(1.0)


def test_insufficient_checked_before_constant():
    assert analysis.pearson_result([1, 1], [2, 2])["status"] == "insufficient_data"


# ---------- повний набір варіанта 9 ----------

Y_KNOWN = [
    26.25, 25.5, 24.75, 24, 23.25, 22.5, 21.75, 21, 20.25, 19.5,
    18.75, 18, 17.25, 16.5, 15.75, 15, 14.25, 13.5, 12.75, 15,
    11.25, 10.5, 9.75, 9, 8.25, 7.5, 6.75, 6, 5.25, 4.5, 3.75, 3,
]  # fmt: skip


@pytest.fixture
def variant_9_result():
    from pathlib import Path

    data = Path(__file__).resolve().parents[1] / "data" / "variant_09"
    records = []
    for name in ("page_1.html", "page_2.html"):
        records += parse_page((data / name).read_text(encoding="utf-8"), name)
    return analysis.run_analysis(pd.DataFrame(records), 9, 15)


def test_variant_9_quality_counts(variant_9_result):
    assert variant_9_result.summary["quality"] == {
        "raw_count": 40,
        "rejected_count": 4,
        "duplicate_count": 2,
        "clean_count": 34,
        "missing_y_count": 2,
    }


def test_variant_9_rejected_cards(variant_9_result):
    rejected = variant_9_result.rejected
    assert list(zip(rejected["source_file"], rejected["card_index"], strict=True)) == [
        ("page_2.html", 17),
        ("page_2.html", 18),
        ("page_2.html", 19),
        ("page_2.html", 20),
    ]


def test_variant_9_group_summary(variant_9_result):
    table = variant_9_result.group_summary
    assert table["group"].tolist() == ["group-1", "group-2", "group-3", "group-4"]
    assert table["rows"].tolist() == [9, 9, 8, 8]
    assert table["known_y"].tolist() == [8, 8, 8, 8]
    assert table["missing_y"].tolist() == [1, 1, 0, 0]
    assert table["above_count"].tolist() == [4, 4, 4, 5]


def test_variant_9_numpy_summary(variant_9_result):
    numpy_part = variant_9_result.summary["numpy_summary"]
    assert numpy_part["mean_y"] == pytest.approx(statistics.fmean(Y_KNOWN))
    assert numpy_part["std_y"] == pytest.approx(statistics.pstdev(Y_KNOWN))


def test_variant_9_correlation(variant_9_result):
    correlation = variant_9_result.summary["correlation"]
    assert correlation["overall"]["pairs"] == 32
    assert correlation["overall"]["status"] == "ok"
    assert correlation["overall"]["r"] < -0.5
    assert correlation["by_group"]["group-4"] == {
        "pairs": 8,
        "r": None,
        "status": "constant_input",
    }
    for name in ("group-1", "group-2", "group-3"):
        assert correlation["by_group"][name]["pairs"] == 8
