"""Naprawa/oczyszczanie OHLCV na ścieżce odczytu (cache zawsze zostaje surowy).

Dwa niezależne mechanizmy:
- repair_ohlcv: drobne naruszenia high<low w granicach tolerancji - wyłącznie
  zaokrąglenia z matematyki auto_adjust (splity/dywidendy), nie uszkodzenia
  rynkowe. Powyżej progu tolerancji dana pozostaje nietknięta i nadal trafia
  do ValidationReport.high_lt_low (patrz data/validation.py).
- drop_nonsession_bars: bary bez sesji handlowej (open<=0 ORAZ volume==0) -
  usuwane w całości, nie naprawiane (patrz docstring funkcji).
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


def drop_nonsession_bars(df: pd.DataFrame) -> tuple[pd.DataFrame, list[pd.Timestamp]]:
    """Usuwa bary bez sesji handlowej: open<=0 ORAZ volume==0 jednocześnie.

    Obserwowane realnie (IBTM.L: 8 barów, IMEU.L: 29 barów, rozsiane 2009-2010,
    patrz status.md): dzień bez żadnej transakcji tuż po debiucie ETF-u - brak
    aukcji otwarcia (open=0), ale high/low/close poprawne (ostatnia znana
    wycena). To NIE jest uszkodzenie ceny, tylko brak sesji - bar nie niesie
    żadnej informacji o wykonaniu zlecenia (open jako price=open w silniku
    byłby fikcyjny, więc nie ma czego naprawiać - bar jest usuwany w całości,
    nie naprawiany).

    WĄSKI dyskryminator, CELOWO: wyłącznie koniunkcja open<=0 AND volume==0.
    - Samo volume==0 przy poprawnych cenach to normalny, znany rys danych ETF
      UCITS na LSE (płynność, obrót OTC) - zostaje bez zmian, NIE jest usuwane.
    - Samo open<=0 przy volume>0 to realne uszkodzenie ceny na barze z
      FAKTYCZNYM obrotem - też NIE jest usuwane tutaj (zostaje w danych,
      trafia do ValidationReport.non_positive_values i dalej do twardego
      ValueError w backtest/engine.py::fetch_ohlc - nigdy cicho maskowane).

    Nie dotyka pozostałych kolumn (high/low/close) - w zaobserwowanych
    przypadkach zawsze poprawne; bar zostaje usunięty w całości albo zostaje
    bez żadnej zmiany wartości (żadnej naprawy "częściowej").

    Parametry:
        df: OHLCV (kolumny open/volume decydują; wiersz usuwany w całości,
            gdy spełnia warunek).

    Zwraca:
        (df bez barów non-session, lista dat usuniętych wierszy - rosnąco,
        pusta gdy nic nie usunięto). DataFrame wejściowy nie jest modyfikowany
        (kopia). Deterministyczne i idempotentne - powtórne wywołanie na już
        oczyszczonych danych nic nie usuwa (maska jest wtedy pusta).
    """
    mask = (df["open"] <= 0) & (df["volume"] == 0)
    dropped_dates = df.index[mask].tolist()
    return df.loc[~mask].copy(), dropped_dates
