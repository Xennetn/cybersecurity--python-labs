import json
import shutil
from pathlib import Path

import pytest

from labs.lab05 import main
from labs.lab05.analysis import AnalysisError

DATA = Path(__file__).resolve().parents[1] / "data" / "variant_09"
OUTPUT_NAMES = {"clean.csv", "rejected.csv", "group_summary.csv", "summary.json"}


def run(capsys, input_dir, output_dir):
    code = main.main(["--input-dir", str(input_dir), "--output-dir", str(output_dir)])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def card(record_id="T-1", group="group-1", x="1", y="2"):
    return (
        f'<article class="measurement" data-id="{record_id}">'
        '<time datetime="2026-10-19">d</time>'
        f'<span class="group">{group}</span><span class="x">{x}</span>'
        f'<span class="y">{y}</span></article>'
    )


def make_input(tmp_path, page_1=None, page_2=None):
    folder = tmp_path / "in"
    folder.mkdir()
    pages = {
        "page_1.html": page_1 or f'<main id="measurements">{card("A")}</main>',
        "page_2.html": page_2 or f'<main id="measurements">{card("B", x="2")}</main>',
    }
    for name, html in pages.items():
        (folder / name).write_text(html, encoding="utf-8")
    return folder


def test_successful_run_writes_four_files(capsys, tmp_path):
    out = tmp_path / "out"
    code, stdout, stderr = run(capsys, DATA, out)
    assert code == 0
    assert stderr == ""
    assert {p.name for p in out.iterdir()} == OUTPUT_NAMES
    assert "Готово" in stdout
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert summary["variant"] == 9
    assert summary["threshold"] == 15
    assert summary["quality"]["clean_count"] == 34
    assert summary["correlation"]["by_group"]["group-4"]["status"] == "constant_input"


def test_output_files_format(capsys, tmp_path):
    out = tmp_path / "out"
    run(capsys, DATA, out)
    clean_lines = (out / "clean.csv").read_text(encoding="utf-8").splitlines()
    assert clean_lines[0] == "source_file,card_index,record_id,observed_at,group,x,y"
    assert clean_lines[1] == "page_1.html,1,V09-001,2026-10-19,group-1,0,26.25"
    assert len(clean_lines) == 35
    assert any(line.endswith(",339,") for line in clean_lines)  # порожня комірка y
    summary_lines = (out / "group_summary.csv").read_text(encoding="utf-8").splitlines()
    assert (
        summary_lines[0] == "group,rows,known_y,missing_y,mean_y,median_y,above_count"
    )
    assert summary_lines[1] == "group-1,9,8,1,15.75,15.75,4"
    rejected = (out / "rejected.csv").read_text(encoding="utf-8").splitlines()
    assert rejected[0].endswith(",reason")
    assert len(rejected) == 5
    assert "\r" not in (out / "clean.csv").read_text(encoding="utf-8")


def test_output_directory_is_created_recursively(capsys, tmp_path):
    out = tmp_path / "a" / "b" / "run"
    assert run(capsys, DATA, out)[0] == 0
    assert out.is_dir()


def test_existing_empty_directory_is_allowed(capsys, tmp_path):
    out = tmp_path / "empty"
    out.mkdir()
    assert run(capsys, DATA, out)[0] == 0


def test_non_empty_output_directory_is_not_overwritten(capsys, tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    keep = out / "clean.csv"
    keep.write_text("OLD", encoding="utf-8")
    code, stdout, stderr = run(capsys, DATA, out)
    assert code == 1
    assert stdout == ""
    assert "непорожній" in stderr
    assert keep.read_text(encoding="utf-8") == "OLD"
    assert {p.name for p in out.iterdir()} == {"clean.csv"}


def test_output_path_that_is_a_file_fails(capsys, tmp_path):
    target = tmp_path / "file.txt"
    target.write_text("x", encoding="utf-8")
    code, _, stderr = run(capsys, DATA, target)
    assert code == 1
    assert "Traceback" not in stderr


def test_missing_input_file(capsys, tmp_path):
    folder = make_input(tmp_path)
    (folder / "page_2.html").unlink()
    out = tmp_path / "out"
    code, stdout, stderr = run(capsys, folder, out)
    assert code == 1
    assert stdout == ""
    assert "page_2.html" in stderr
    assert not out.exists()


def test_invalid_utf8(capsys, tmp_path):
    folder = make_input(tmp_path)
    (folder / "page_1.html").write_bytes(b"\xff\xfe\xfa")
    out = tmp_path / "out"
    code, _, stderr = run(capsys, folder, out)
    assert code == 1
    assert "UTF-8" in stderr
    assert not out.exists()


def test_bad_page_structure(capsys, tmp_path):
    folder = make_input(tmp_path, page_1="<html><body>нічого</body></html>")
    out = tmp_path / "out"
    code, stdout, stderr = run(capsys, folder, out)
    assert (code, stdout) == (1, "")
    assert "структури" in stderr
    assert not out.exists()


def test_no_clean_rows_after_cleaning(capsys, tmp_path):
    bad = f'<main id="measurements">{card("A", y="abc")}</main>'
    folder = make_input(tmp_path, page_1=bad, page_2=bad)
    out = tmp_path / "out"
    code, _, stderr = run(capsys, folder, out)
    assert code == 1
    assert "придатних" in stderr
    assert not out.exists()


def test_computation_error_prevents_any_output(capsys, tmp_path):
    big = "1" + "0" * 308
    page_1 = f'<main id="measurements">{card("A", y=big)}</main>'
    page_2 = f'<main id="measurements">{card("B", x="2", y=big)}</main>'
    folder = make_input(tmp_path, page_1, page_2)
    out = tmp_path / "out"
    code, stdout, stderr = run(capsys, folder, out)
    assert (code, stdout) == (1, "")
    assert "Помилка аналізу" in stderr
    assert not out.exists()


def test_analysis_error_is_reported_without_traceback(capsys, tmp_path, monkeypatch):
    def boom(*args, **kwargs):
        raise AnalysisError("тест")

    monkeypatch.setattr(main.analysis, "run_analysis", boom)
    out = tmp_path / "out"
    code, _, stderr = run(capsys, DATA, out)
    assert code == 1
    assert "Traceback" not in stderr
    assert not out.exists()


def test_write_failure_reports_incomplete_result(capsys, tmp_path, monkeypatch):
    def fail(self, *args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(Path, "write_text", fail)
    out = tmp_path / "out"
    code, stdout, stderr = run(capsys, DATA, out)
    assert code == 1
    assert "Готово" not in stdout
    assert "неповний" in stderr
    assert "disk full" not in stderr


def test_success_message_only_after_all_files_written(capsys, tmp_path, monkeypatch):
    original = Path.write_text
    calls = []

    def fail_on_third(self, *args, **kwargs):
        calls.append(self.name)
        if len(calls) == 3:
            raise OSError("boom")
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", fail_on_third)
    code, stdout, _ = run(capsys, DATA, tmp_path / "out")
    assert code == 1
    assert stdout == ""


@pytest.mark.parametrize("variant", [1, 0, 16, True, "9", None])
def test_unsupported_variant_returns_two(capsys, tmp_path, monkeypatch, variant):
    monkeypatch.setattr(main, "VARIANT_NUMBER", variant)
    out = tmp_path / "out"
    code, stdout, stderr = run(capsys, DATA, out)
    assert (code, stdout) == (2, "")
    assert "варіант" in stderr
    assert not out.exists()


def test_missing_arguments_exit_two(capsys):
    with pytest.raises(SystemExit) as info:
        main.main([])
    assert info.value.code == 2


def test_input_directory_files_are_read_in_fixed_order(capsys, tmp_path):
    folder = tmp_path / "copy"
    shutil.copytree(DATA, folder)
    out = tmp_path / "out"
    run(capsys, folder, out)
    first_line = (out / "clean.csv").read_text(encoding="utf-8").splitlines()[1]
    assert first_line.startswith("page_1.html,1,")
