"""Pobiera i cache'uje historię OHLCV całego uniwersum z config/settings.yaml."""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import pandas as pd

from config.loader import load_settings
from data.cache import ParquetCache, fetch_with_cache
from data.providers import YFinanceProvider
from data.validation import ValidationReport, validate_ohlcv

START = date(2005, 1, 1)

Row = tuple[str, str, str, int, str, str]


def _gap_percentage(df: pd.DataFrame, report: ValidationReport) -> float:
    """Procent dni kalendarzowych w zakresie danych przypadający na wykryte luki."""
    total_days = (df.index.max() - df.index.min()).days
    if total_days <= 0:
        return 0.0
    missing_days = sum((after - before).days - 1 for before, after in report.gaps)
    return missing_days / total_days * 100


def _notes(report: ValidationReport) -> str:
    parts = []
    if report.duplicate_dates:
        parts.append(f"{len(report.duplicate_dates)} duplikatów")
    if report.non_positive_values:
        parts.append(f"{len(report.non_positive_values)} wartości <=0")
    if report.high_lt_low:
        parts.append(f"{len(report.high_lt_low)} high<low")
    return "; ".join(parts) if parts else "OK"


def _fetch_row(
    provider: YFinanceProvider, cache: ParquetCache, symbol: str, timeframe: str, end: date
) -> Row:
    try:
        df = fetch_with_cache(provider, cache, symbol, timeframe, START, end)
    except Exception as exc:  # nieudany fetch nie może wywalić skryptu
        return (symbol, "-", "-", 0, "-", f"błąd pobierania: {exc}")

    if df.empty:
        return (symbol, "-", "-", 0, "-", "brak danych")

    report = validate_ohlcv(df, symbol=symbol)
    return (
        symbol,
        df.index.min().date().isoformat(),
        df.index.max().date().isoformat(),
        len(df),
        f"{_gap_percentage(df, report):.1f}%",
        _notes(report),
    )


def _print_table(rows: list[Row]) -> None:
    headers = ("ticker", "pierwsza data", "ostatnia data", "liczba świec", "% luk", "uwagi")
    str_rows = [tuple(str(v) for v in row) for row in rows]
    widths = [
        max(len(headers[i]), *(len(r[i]) for r in str_rows)) if str_rows else len(headers[i])
        for i in range(len(headers))
    ]

    def fmt(values: tuple[str, ...]) -> str:
        return " | ".join(v.ljust(w) for v, w in zip(values, widths))

    print(fmt(headers))
    print("-+-".join("-" * w for w in widths))
    for r in str_rows:
        print(fmt(r))


def main() -> None:
    settings = load_settings(_PROJECT_ROOT / "config" / "settings.yaml")
    timeframe = settings["timeframe"]
    cache = ParquetCache(_PROJECT_ROOT / settings["cache_dir"])
    provider = YFinanceProvider()
    end = date.today()

    rows = [_fetch_row(provider, cache, symbol, timeframe, end) for symbol in settings["universe"]]
    _print_table(rows)


if __name__ == "__main__":
    main()
