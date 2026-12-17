"""Очищення таблиці, групові показники та парна кореляція."""

import re
from datetime import date

import numpy as np
import pandas as pd
from scipy.stats import pearsonr

GROUPS = ("group-1", "group-2", "group-3", "group-4")


def calendar_date(text: str) -> date | None:
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def numeric(text: pd.Series) -> pd.Series:
    normalized = text.str.replace(",", ".", regex=False)
    return pd.to_numeric(normalized, errors="coerce").astype("float64")


def clean_records(raw: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    raw = raw.reset_index(drop=True)
    ids = raw["record_id"].fillna("").str.strip()
    dates = raw["observed_at"].fillna("").map(calendar_date)
    groups = raw["group"].fillna("").str.strip()
    x_text = raw["x"].fillna("").str.strip()
    y_text = raw["y"].fillna("").str.strip()
    missing_y = y_text.isin(["", "—"])
    x, y = numeric(x_text), numeric(y_text)

    # Перша істинна умова визначає причину у вказаному в методичці порядку.
    reasons = np.select(
        [
            ids.eq(""),
            dates.isna(),
            ~groups.isin(GROUPS),
            ~np.isfinite(x) | x.lt(0),
            ~missing_y & (~np.isfinite(y) | y.lt(0)),
        ],
        [
            "record_id: порожній ідентифікатор",
            "observed_at: потрібна реальна дата у форматі YYYY-MM-DD",
            "group: очікується group-1, group-2, group-3 або group-4",
            "x: потрібне скінченне невід’ємне число",
            "y: потрібне скінченне невід’ємне число або дозволений пропуск",
        ],
        default="",
    )
    valid = reasons == ""
    rejected = raw.loc[~valid].assign(reason=reasons[~valid]).reset_index(drop=True)
    usable = raw.assign(record_id=ids, observed_at=dates, group=groups, x=x, y=y)
    usable = usable.loc[valid]
    if usable.empty:
        raise ValueError("після перевірки не залишилося придатних записів")

    clean = usable.drop_duplicates("record_id", keep="first", ignore_index=True)
    quality = {
        "raw_count": len(raw),
        "rejected_count": len(rejected),
        "duplicate_count": len(usable) - len(clean),
        "clean_count": len(clean),
        "missing_y_count": int(clean["y"].isna().sum()),
    }
    if len(raw) != len(rejected) + quality["duplicate_count"] + len(clean):
        raise ValueError("порушено баланс кількості записів")
    return clean, rejected, quality


def numpy_summary(y: pd.Series) -> dict:
    known = y.dropna().to_numpy(dtype=float)
    if not known.size:
        return {"mean_y": None, "std_y": None}
    if not np.isfinite(known).all():
        raise ValueError("NumPy: серед відомих y є нескінченне значення")
    with np.errstate(over="ignore", invalid="ignore"):
        mean = float(np.mean(known))
        std = float(np.std(known, ddof=0))
    if not np.isfinite([mean, std]).all():
        raise ValueError("NumPy: середнє або стандартне відхилення не є скінченним")
    return {"mean_y": mean, "std_y": std}


def correlation(frame: pd.DataFrame) -> dict:
    complete = frame[["x", "y"]].dropna()
    count = len(complete)
    if count < 3:
        return {"pairs": count, "r": None, "status": "insufficient_data"}
    if complete["x"].nunique() == 1 or complete["y"].nunique() == 1:
        return {"pairs": count, "r": None, "status": "constant_input"}
    r = float(pearsonr(complete["x"], complete["y"]).statistic)
    if not np.isfinite(r):
        raise ValueError("SciPy: коефіцієнт Пірсона не є скінченним")
    return {"pairs": count, "r": r, "status": "ok"}


def analyze(clean: pd.DataFrame, threshold: float) -> tuple[pd.DataFrame, dict]:
    stats = numpy_summary(clean["y"])
    grouped = clean.assign(above=clean["y"].ge(threshold)).groupby("group", sort=True)
    summary = grouped.agg(
        rows=("y", "size"),
        known_y=("y", "count"),
        mean_y=("y", "mean"),
        median_y=("y", "median"),
        above_count=("above", "sum"),
    )
    summary.insert(2, "missing_y", summary["rows"] - summary["known_y"])
    known_stats = summary.loc[summary["known_y"].gt(0), ["mean_y", "median_y"]]
    if not np.isfinite(known_stats.to_numpy()).all():
        raise ValueError("pandas: групове середнє або медіана не є скінченними")
    return summary.reset_index(), {
        "numpy_summary": stats,
        "correlation": {
            "overall": correlation(clean),
            "by_group": {name: correlation(group) for name, group in grouped},
        },
    }
