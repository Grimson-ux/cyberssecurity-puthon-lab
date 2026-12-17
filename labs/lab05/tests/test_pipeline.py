import csv
import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from labs.lab05 import analysis
from labs.lab05.analysis import analyze, clean_records, correlation
from labs.lab05.main import main, read_pages
from labs.lab05.parsing import parse_page

DATA = Path(__file__).resolve().parents[1] / "data" / "variant_06"
PAGE = '<main id="measurements">{}</main>'


def row(record_id, x="1", y="10", **changes):
    return {
        "source_file": "page_1.html",
        "card_index": 1,
        "record_id": record_id,
        "observed_at": "2024-02-29",
        "group": "group-1",
        "x": x,
        "y": y,
        **changes,
    }


def card(record_id, y):
    return (
        f'<article class="measurement featured" data-id="{record_id}">'
        '<h2>Тур <span>1</span></h2><time datetime="2024-02-29">інший підпис</time>'
        f'<span class="group"> group-1 </span><span class="x">1</span>{y}</article>'
    )


def csv_rows(path):
    with path.open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


def cli(input_dir, output_dir):
    return main(["--input-dir", str(input_dir), "--output-dir", str(output_dir)])


def test_parsing_uses_container_and_fields_of_each_card():
    inside = card("A", '<span class="y"> 12,5 </span>')
    empty = '<article class="measurement"><time>підпис</time></article>'
    html = card("OUTSIDE", "") + PAGE.format(inside + "<article></article>" + empty)
    assert parse_page(html, "page_1.html") == [
        row("A", y="12,5"),
        row("", x="", y="", card_index=2, observed_at="", group=""),
    ]


@pytest.mark.parametrize("html", [card("OUT", ""), PAGE.format("<article></article>")])
def test_wrong_structure_is_an_error(html):
    with pytest.raises(ValueError, match="page_1.html"):
        parse_page(html, "page_1.html")


def test_cleaning_keeps_zero_dates_and_missing_prices():
    raw = pd.DataFrame(
        [
            row(" A ", " 0 ", " 12,50 "),
            row("B", "2,5", " — "),
            row("C", "1.5", ""),
            row("D", y="0"),
            row("E", y="abc"),
        ]
    )
    clean, rejected, quality = clean_records(raw)
    assert clean["record_id"].tolist() == ["A", "B", "C", "D"]
    assert clean["x"].tolist() == pytest.approx([0, 2.5, 1.5, 1])
    assert clean["y"].iloc[[0, 3]].tolist() == pytest.approx([12.5, 0])
    assert clean["y"].isna().tolist() == [False, True, True, False]
    assert clean.iloc[0]["observed_at"] == date(2024, 2, 29)
    assert rejected["y"].tolist() == ["abc"]
    assert rejected.iloc[0]["reason"].startswith("y:")
    assert quality == {
        "raw_count": 5,
        "rejected_count": 1,
        "duplicate_count": 0,
        "clean_count": 4,
        "missing_y_count": 2,
    }


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("record_id", "  "),
        ("observed_at", "2026-02-30"),
        ("observed_at", "2026-2-01"),
        ("observed_at", "2026-W01-1"),
        ("observed_at", ""),
        ("group", "group-5"),
        ("x", ""),
        ("x", "NaN"),
        ("x", "-1"),
        ("x", "inf"),
        ("x", "abc"),
        ("y", "-1"),
        ("y", "NaN"),
        ("y", "+inf"),
        ("y", "-inf"),
    ],
)
def test_invalid_fields_keep_raw_values_and_reason(field, value):
    bad = row("B")
    bad[field] = value
    clean, rejected, _ = clean_records(pd.DataFrame([row("A"), bad]))
    assert clean["record_id"].tolist() == ["A"]
    assert rejected.iloc[0][field] == value
    assert rejected.iloc[0]["reason"].startswith(field + ":")


def test_first_valid_duplicate_retains_its_source():
    raw = pd.DataFrame(
        [
            row("A", y="abc"),
            row(" A ", y="0", card_index=2),
            row("A", y="77", source_file="page_2.html"),
        ]
    )
    clean, rejected, quality = clean_records(raw)
    assert clean[["source_file", "card_index", "y"]].values.tolist() == [
        ["page_1.html", 2, 0.0]
    ]
    assert rejected["card_index"].tolist() == [1]
    assert quality == {
        "raw_count": 3,
        "rejected_count": 1,
        "duplicate_count": 1,
        "clean_count": 1,
        "missing_y_count": 0,
    }


def test_reference_example():
    sample = pd.DataFrame(
        {"group": ["group-1"] * 3, "x": [1, 2, 3], "y": [10, None, 30]}
    )
    groups, stats = analyze(sample, threshold=30)
    assert groups.to_dict("records") == [
        {
            "group": "group-1",
            "rows": 3,
            "known_y": 2,
            "missing_y": 1,
            "mean_y": 20,
            "median_y": 20,
            "above_count": 1,
        }
    ]
    assert stats["numpy_summary"] == pytest.approx({"mean_y": 20, "std_y": 10})
    expected = {"pairs": 2, "r": None, "status": "insufficient_data"}
    assert stats["correlation"] == {
        "overall": expected,
        "by_group": {"group-1": expected},
    }


@pytest.mark.parametrize(
    ("xs", "ys", "pairs"),
    [
        ([1, 2, 3], [3, 2, 1], 3),
        ([1, None, 2, 99, 3], [3, 17, 2, None, 1], 3),
    ],
)
def test_negative_correlation_preserves_pairs(xs, ys, pairs):
    result = correlation(pd.DataFrame({"x": xs, "y": ys}))
    assert result == {"pairs": pairs, "r": pytest.approx(-1.0), "status": "ok"}


@pytest.mark.parametrize(
    ("xs", "ys", "status"),
    [
        ([7, 7], [3, 4], "insufficient_data"),
        ([7, 7, 7], [3, 4, 5], "constant_input"),
        ([1, 2, 3], [7, 7, 7], "constant_input"),
    ],
)
def test_correlation_status_order(xs, ys, status):
    assert correlation(pd.DataFrame({"x": xs, "y": ys})) == {
        "pairs": len(xs),
        "r": None,
        "status": status,
    }


def test_nonfinite_pearson_result_is_an_error(monkeypatch):
    monkeypatch.setattr(
        analysis, "pearsonr", lambda x, y: SimpleNamespace(statistic=float("nan"))
    )
    with pytest.raises(ValueError, match="Пірсона"):
        correlation(pd.DataFrame({"x": [1, 2, 3], "y": [3, 2, 1]}))


def test_all_prices_missing_still_writes_four_files(tmp_path):
    for n, y in enumerate(["", '<span class="y">—</span>'], 1):
        (tmp_path / f"page_{n}.html").write_text(
            PAGE.format(card(f"A{n}", y)), encoding="utf-8"
        )
    output = tmp_path / "result"
    assert cli(tmp_path, output) == 0
    assert sorted(p.name for p in output.iterdir()) == [
        "clean.csv",
        "group_summary.csv",
        "rejected.csv",
        "summary.json",
    ]
    assert [r["y"] for r in csv_rows(output / "clean.csv")] == ["", ""]
    assert (output / "rejected.csv").read_text(encoding="utf-8").splitlines() == [
        "source_file,card_index,record_id,observed_at,group,x,y,reason"
    ]
    assert csv_rows(output / "group_summary.csv") == [
        {
            "group": "group-1",
            "rows": "2",
            "known_y": "0",
            "missing_y": "2",
            "mean_y": "",
            "median_y": "",
            "above_count": "0",
        }
    ]
    report = json.loads((output / "summary.json").read_text(encoding="utf-8"))
    assert report["numpy_summary"] == {"mean_y": None, "std_y": None}
    assert report["correlation"]["overall"] == {
        "pairs": 0,
        "r": None,
        "status": "insufficient_data",
    }


def test_full_run_on_variant_06(tmp_path):
    assert read_pages(DATA).groupby("source_file").size().to_dict() == {
        "page_1.html": 20,
        "page_2.html": 20,
    }
    assert cli(DATA, tmp_path) == 0
    report = json.loads((tmp_path / "summary.json").read_text(encoding="utf-8"))
    assert (report["variant"], report["threshold"]) == (6, 20000)
    assert report["quality"] == {
        "raw_count": 40,
        "rejected_count": 4,
        "duplicate_count": 2,
        "clean_count": 34,
        "missing_y_count": 2,
    }
    assert report["numpy_summary"] == pytest.approx(
        {"mean_y": 19625.0, "std_y": 9211.914838946352}
    )
    assert report["correlation"]["overall"] == {
        "pairs": 32,
        "r": pytest.approx(0.04800679004553947),
        "status": "ok",
    }
    assert report["correlation"]["by_group"]["group-4"] == {
        "pairs": 8,
        "r": None,
        "status": "constant_input",
    }
    groups = csv_rows(tmp_path / "group_summary.csv")
    assert [r["group"] for r in groups] == ["group-1", "group-2", "group-3", "group-4"]
    assert [int(r["rows"]) for r in groups] == [9, 9, 8, 8]
    assert [int(r["known_y"]) for r in groups] == [8, 8, 8, 8]
    assert [int(r["above_count"]) for r in groups] == [4, 4, 4, 5]
    assert [float(r["mean_y"]) for r in groups] == pytest.approx(
        [21000, 20000, 19000, 18500]
    )
    assert [float(r["median_y"]) for r in groups] == pytest.approx(
        [21000, 20000, 19000, 20000]
    )
    assert [r["card_index"] for r in csv_rows(tmp_path / "rejected.csv")] == [
        "17",
        "18",
        "19",
        "20",
    ]


@pytest.mark.parametrize(
    ("problem", "message"),
    [
        ("missing", "page_2.html"),
        ("utf8", "UTF-8"),
        ("structure", "контейнер"),
        ("all_invalid", "придатних"),
        ("overflow", "скінченним"),
    ],
)
def test_failed_input_creates_no_outputs(tmp_path, capsys, problem, message):
    for n in (1, 2):
        y = {"all_invalid": "abc", "overflow": "1e308"}.get(problem, "100")
        page = PAGE.format(card(f"A{n}", f'<span class="y">{y}</span>'))
        (tmp_path / f"page_{n}.html").write_text(page, encoding="utf-8")
    second = tmp_path / "page_2.html"
    if problem == "missing":
        second.unlink()
    elif problem == "utf8":
        second.write_bytes(b"\xff")
    elif problem == "structure":
        second.write_text("<main></main>", encoding="utf-8")
    output = tmp_path / "new"
    assert cli(tmp_path, output) == 1
    captured = capsys.readouterr()
    assert message in captured.err and str(tmp_path) in captured.err
    assert captured.out == "" and "Traceback" not in captured.err
    assert not output.exists()


def test_nonempty_directory_is_preserved(tmp_path, capsys):
    old = tmp_path / "clean.csv"
    old.write_bytes(b"previous")
    assert cli(DATA, tmp_path) == 1
    assert str(tmp_path) in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == [old]
    assert old.read_bytes() == b"previous"


def test_partial_write_is_reported_and_rolled_back(tmp_path, monkeypatch, capsys):
    original_open = Path.open

    def fail_on_third_file(path, *args, **kwargs):
        if path == tmp_path / "group_summary.csv":
            raise OSError("write failed")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", fail_on_third_file)
    assert cli(DATA, tmp_path) == 1
    captured = capsys.readouterr()
    assert (
        "неповний" in captured.err
        and str(tmp_path / "group_summary.csv") in captured.err
    )
    assert captured.out == "" and list(tmp_path.iterdir()) == []
