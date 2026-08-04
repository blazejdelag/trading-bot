"""Walidacja OHLCV - zwraca raport, nigdy nie podnosi wyjątku."""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from data.repair import DEFAULT_TOLERANCE, RepairRecord, drop_nonsession_bars, repair_ohlcv

REQUIRED_COLUMNS = ["open", "high", "low", "close", "volume"]
MAX_GAP_DAYS = 5


@dataclass
class ValidationReport:
    """Wynik walidacji jednej serii OHLCV.

    `repairs` to trzeci stan dla high<low: naruszenia W GRANICACH tolerancji
    (patrz data/repair.py) trafiają tutaj, NIE do `high_lt_low`, i NIE
    wpływają na `is_valid`. Tylko naruszenia POWYŻEJ tolerancji zostają w
    `high_lt_low` i nadal ustawiają `is_valid=False`, jak dotychczas.

    `dropped_nonsessions` to bary bez sesji handlowej (open<=0 ORAZ volume==0 -
    patrz data/repair.py::drop_nonsession_bars) - usunięte z danych na ścieżce
    odczytu (cache pozostaje surowy). Podobnie jak `repairs`, NIE wpływają na
    `is_valid` - to znany, obsłużony rys danych, nie defekt. `non_positive_values`
    jest liczone PO usunięciu tych barów, więc nie zawiera ich - bar open<=0 z
    volume>0 (realne uszkodzenie) nadal trafia do non_positive_values jak dotychczas.

    Predykat `non_positive_values` to `<=0` LUB `isna()` (nie samo `<=0`):
    `NaN <= 0` daje w pandas `False`, więc guard oparty wyłącznie na
    porównaniu byłby na NaN strukturalnie ślepy - zaobserwowane realnie
    (2026-08-03, wszystkie symbole uniwersum): dostawca zwrócił NaN
    open/high/low/close przy realnym wolumenie, bar nie był "dziś", więc
    guard daty na ścieżce zapisu (data/cache.py::_drop_todays_incomplete_session)
    też go nie złapał - to on dostał wtedy tę samą łatkę (dowód negatywny
    zamiast/obok dowodu pozytywnego z daty).
    """

    symbol: str
    duplicate_dates: list[pd.Timestamp] = field(default_factory=list)
    gaps: list[tuple[pd.Timestamp, pd.Timestamp]] = field(default_factory=list)
    non_positive_values: list[tuple[pd.Timestamp, str]] = field(default_factory=list)
    high_lt_low: list[pd.Timestamp] = field(default_factory=list)
    missing_columns: list[str] = field(default_factory=list)
    repairs: list[RepairRecord] = field(default_factory=list)
    dropped_nonsessions: list[pd.Timestamp] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        """True, gdy żaden z problemów nie został wykryty (repairs, dropped_nonsessions celowo pominięte)."""
        return not (
            self.duplicate_dates
            or self.gaps
            or self.non_positive_values
            or self.high_lt_low
            or self.missing_columns
        )


def _find_gaps(index: pd.DatetimeIndex) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """Zwraca pary (przed, po) dla luk kalendarzowych > MAX_GAP_DAYS dni."""
    if len(index) < 2:
        return []

    sorted_index = index.sort_values()
    deltas = sorted_index[1:] - sorted_index[:-1]
    gap_mask = deltas > pd.Timedelta(days=MAX_GAP_DAYS)
    return [
        (sorted_index[i], sorted_index[i + 1])
        for i in range(len(deltas))
        if gap_mask[i]
    ]


def validate_ohlcv(
    df: pd.DataFrame, symbol: str = "", tolerance: float = DEFAULT_TOLERANCE
) -> ValidationReport:
    """Waliduje serię OHLCV i zwraca raport wykrytych problemów (nie zgłasza wyjątku).

    `tolerance` (patrz data/repair.py) rozstrzyga, które naruszenia high<low
    trafiają do `repairs` (w granicach, nie psują is_valid) a które zostają
    w `high_lt_low` (powyżej granicy, is_valid=False jak dotychczas).
    """
    missing_columns = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing_columns:
        return ValidationReport(symbol=symbol, missing_columns=missing_columns)

    duplicate_dates = df.index[df.index.duplicated(keep=False)].unique().tolist()
    gaps = _find_gaps(df.index)

    without_nonsessions, dropped_nonsessions = drop_nonsession_bars(df)

    # <=0 LUB isna(): samo <=0 nie złapie NaN (NaN <= 0 to False w pandas) -
    # patrz docstring ValidationReport.non_positive_values.
    non_positive_values = [
        (ts, col)
        for col in REQUIRED_COLUMNS
        for ts in without_nonsessions.index[
            (without_nonsessions[col] <= 0) | without_nonsessions[col].isna()
        ]
    ]

    repaired_df, repairs = repair_ohlcv(without_nonsessions, tolerance=tolerance)
    high_lt_low = repaired_df.index[repaired_df["high"] < repaired_df["low"]].tolist()

    return ValidationReport(
        symbol=symbol,
        duplicate_dates=duplicate_dates,
        gaps=gaps,
        non_positive_values=non_positive_values,
        high_lt_low=high_lt_low,
        repairs=repairs,
        dropped_nonsessions=dropped_nonsessions,
    )
