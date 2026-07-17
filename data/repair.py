"""Naprawa drobnych naruszeń OHLC (high < low) w granicach tolerancji.

Wyłącznie zaokrąglenia z matematyki auto_adjust (splity/dywidendy) - nie
uszkodzenia rynkowe. Powyżej progu tolerancji dana pozostaje nietknięta i
nadal trafia do ValidationReport.high_lt_low (patrz data/validation.py).
"""

from __future__ import annotations

from typing import NamedTuple

import pandas as pd

DEFAULT_TOLERANCE = 0.0005


class RepairRecord(NamedTuple):
    """Pojedyncza korekta jednego pola (high albo low) w jednym barze."""

    date: pd.Timestamp
    field: str
    magnitude: float


def repair_ohlcv(
    df: pd.DataFrame, tolerance: float = DEFAULT_TOLERANCE
) -> tuple[pd.DataFrame, list[RepairRecord]]:
    """Naprawia bary z low > high, gdy naruszenie < tolerance * close.

    Wzór: violation = low - high. Gdy 0 < violation < tolerance * close:
    high = max(open, high, low, close); low = min(open, high, low, close)
    (przeliczone WYŁĄCZNIE z wartości tego samego bara - żadnych sąsiednich
    świec). Powyżej progu (albo violation <= 0, czyli brak naruszenia):
    bar zostaje bez zmian.

    Deterministyczna i idempotentna: po naprawie zawsze low <= high (min <=
    max), więc ponowne wywołanie na już naprawionych danych nic nie zmienia.

    Parametry:
        df: OHLCV (kolumny open/high/low/close używane; volume bez zmian).
        tolerance: ułamek ceny zamknięcia - próg dopuszczalnego naruszenia.

    Zwraca:
        (naprawiony DataFrame, lista RepairRecord - po jednym wpisie na
        KAŻDE pole, które faktycznie zmieniło wartość; bar może dać 0, 1
        albo 2 wpisy). DataFrame wejściowy nie jest modyfikowany (kopia).
    """
    violation = df["low"] - df["high"]
    repairable = (violation > 0) & (violation < tolerance * df["close"])

    ohlc = df.loc[repairable, ["open", "high", "low", "close"]]
    new_high = ohlc.max(axis=1)
    new_low = ohlc.min(axis=1)

    old_high = df.loc[repairable, "high"]
    old_low = df.loc[repairable, "low"]
    high_changed = new_high != old_high
    low_changed = new_low != old_low

    records = [
        RepairRecord(ts, "high", abs(new_high.loc[ts] - old_high.loc[ts]))
        for ts in new_high.index[high_changed]
    ] + [
        RepairRecord(ts, "low", abs(new_low.loc[ts] - old_low.loc[ts]))
        for ts in new_low.index[low_changed]
    ]

    repaired = df.copy()
    repaired.loc[repairable, "high"] = new_high
    repaired.loc[repairable, "low"] = new_low
    return repaired, records
