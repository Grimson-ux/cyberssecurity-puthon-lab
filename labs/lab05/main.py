"""Запуск із кореня репозиторію через python -m labs.lab05.main."""

import argparse
import json
import sys
from contextlib import ExitStack
from pathlib import Path

import pandas as pd

from labs.lab05.analysis import analyze, clean_records
from labs.lab05.parsing import parse_page
from shared.student import VARIANT_NUMBER

THRESHOLDS = {6: 20_000}


def read_pages(input_dir: Path) -> pd.DataFrame:
    records = []
    for name in ("page_1.html", "page_2.html"):
        path = input_dir / name
        try:
            html = path.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError(f"{name}: неправильне кодування UTF-8") from exc
        records.extend(parse_page(html, name))
    return pd.DataFrame(records)


def write_outputs(output_dir: Path, contents: dict[str, str]) -> None:
    path = output_dir
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        if any(output_dir.iterdir()):
            raise ValueError(f"{output_dir}: каталог результатів непорожній")

        # Відкриття в режимі x захищає також від одночасного запуску.
        with ExitStack() as rollback:
            for name, text in contents.items():
                path = output_dir / name
                with path.open("x", encoding="utf-8", newline="") as target:
                    rollback.callback(path.unlink, missing_ok=True)
                    target.write(text)
            rollback.pop_all()
    except OSError as exc:
        raise OSError(f"Результат неповний. Помилка запису {path}: {exc}") from exc


def run(input_dir: Path, output_dir: Path) -> None:
    if VARIANT_NUMBER not in THRESHOLDS:
        raise ValueError(f"Для варіанта {VARIANT_NUMBER} поріг не налаштовано")
    threshold = THRESHOLDS[VARIANT_NUMBER]
    try:
        clean, rejected, quality = clean_records(read_pages(input_dir))
        groups, statistics = analyze(clean, threshold)
        summary = {
            "variant": VARIANT_NUMBER,
            "threshold": threshold,
            "quality": quality,
            **statistics,
        }
        contents = {
            "clean.csv": clean.to_csv(index=False, lineterminator="\n"),
            "rejected.csv": rejected.to_csv(index=False, lineterminator="\n"),
            "group_summary.csv": groups.to_csv(index=False, lineterminator="\n"),
            "summary.json": json.dumps(
                summary, ensure_ascii=False, indent=2, allow_nan=False
            )
            + "\n",
        }
    except ValueError as exc:
        raise ValueError(f"{input_dir}: {exc}") from exc
    write_outputs(output_dir, contents)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Аналіз туристичних пропозицій")
    parser.add_argument(
        "--input-dir", type=Path, required=True, help="каталог із двома HTML"
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        required=True,
        help="новий або порожній каталог результатів",
    )
    args = parser.parse_args(argv)
    try:
        run(args.input_dir, args.output_dir)
    except (OSError, ValueError) as exc:
        if isinstance(exc, OSError) and exc.filename is not None and exc.strerror:
            message = f"{exc.strerror}: {exc.filename}"
        else:
            message = str(exc)
        print(f"Помилка: {message}", file=sys.stderr)
        return 1
    print(f"Збережено 4 файли в {args.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
