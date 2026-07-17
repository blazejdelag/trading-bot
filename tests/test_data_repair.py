"""Testy data/repair.py: naprawa high<low w granicach tolerancji.

3 realne przypadki z cache (Etap 1, 2013) - wartości przepisane wprost z
data/cache/{SYMBOL}_1d.parquet (patrz status.md, blocker high<low).
"""

import pandas as pd
import pytest

from data.repair import RepairRecord, repair_ohlcv


def _bar(open_: float, high: float, low: float, close: float, volume: float = 1000.0) -> pd.DataFrame:
    idx = pd.DatetimeIndex(["2024-01-01"], tz="UTC")
    return pd.DataFrame(
        {"open": [open_], "high": [high], "low": [low], "close": [close], "volume": [volume]},
        index=idx,
    )


# --- 3 realne przypadki (CSPX.L, IBTM.L, IBTS.L, 2013) ---


def test_repair_cspx_l_2013_05_24_naprawiony() -> None:
    df = _bar(146.286758, 146.286758, 146.287003, 146.115005, 24521.0)

    repaired, records = repair_ohlcv(df)

    ts = df.index[0]
    assert repaired.loc[ts, "high"] == pytest.approx(146.287003)  # max(o,h,l,c) = l
    assert repaired.loc[ts, "low"] == pytest.approx(146.115005)  # min(o,h,l,c) = c
    assert repaired.loc[ts, "high"] >= repaired.loc[ts, "low"]
    assert records == [
        RepairRecord(ts, "high", pytest.approx(0.000245)),
        RepairRecord(ts, "low", pytest.approx(0.171998)),
    ]


def test_repair_ibtm_l_2013_05_28_naprawiony() -> None:
    df = _bar(95.485887, 95.485887, 95.486256, 95.395363, 30.0)

    repaired, records = repair_ohlcv(df)

    ts = df.index[0]
    assert repaired.loc[ts, "high"] == pytest.approx(95.486256)  # max = l
    assert repaired.loc[ts, "low"] == pytest.approx(95.395363)  # min = c
    assert repaired.loc[ts, "high"] >= repaired.loc[ts, "low"]
    assert len(records) == 2
    assert {r.field for r in records} == {"high", "low"}


def test_repair_ibts_l_2013_02_06_naprawiony() -> None:
    df = _bar(67.146026, 67.146026, 67.146421, 67.201347, 37.0)

    repaired, records = repair_ohlcv(df)

    ts = df.index[0]
    assert repaired.loc[ts, "high"] == pytest.approx(67.201347)  # max = c
    assert repaired.loc[ts, "low"] == pytest.approx(67.146026)  # min = o (== h)
    assert repaired.loc[ts, "high"] >= repaired.loc[ts, "low"]
    assert len(records) == 2
    assert {r.field for r in records} == {"high", "low"}


# --- idempotencja: druga naprawa na już naprawionych danych nic nie zmienia ---


@pytest.mark.parametrize(
    "raw",
    [
        (146.286758, 146.286758, 146.287003, 146.115005),
        (95.485887, 95.485887, 95.486256, 95.395363),
        (67.146026, 67.146026, 67.146421, 67.201347),
    ],
)
def test_repair_idempotentna(raw: tuple[float, float, float, float]) -> None:
    df = _bar(*raw)

    once, _ = repair_ohlcv(df)
    twice, records_second_pass = repair_ohlcv(once)

    pd.testing.assert_frame_equal(once, twice)
    assert records_second_pass == []


# --- powyżej progu: bez zmian, nadal flagowane ---


def test_repair_powyzej_progu_bez_zmian() -> None:
    # low przekracza high o 5% ceny - daleko powyżej domyślnej tolerancji 0.05%
    df = _bar(open_=100.0, high=100.0, low=105.0, close=100.0)

    repaired, records = repair_ohlcv(df)

    pd.testing.assert_frame_equal(repaired, df)
    assert records == []


# --- przyczynowość: naprawa jednego bara nie rusza sąsiednich świec ---


def test_repair_nie_dotyka_sasiednich_swiec() -> None:
    idx = pd.date_range("2024-01-01", periods=3, freq="D", tz="UTC")
    df = pd.DataFrame(
        {
            "open": [10.0, 146.286758, 20.0],
            "high": [10.5, 146.286758, 20.5],
            "low": [9.5, 146.287003, 19.5],
            "close": [10.2, 146.115005, 20.2],
            "volume": [100.0, 200.0, 300.0],
        },
        index=idx,
    )

    repaired, records = repair_ohlcv(df)

    pd.testing.assert_series_equal(repaired.loc[idx[0]], df.loc[idx[0]])
    pd.testing.assert_series_equal(repaired.loc[idx[2]], df.loc[idx[2]])
    assert {r.date for r in records} == {idx[1]}


def test_repair_brak_naruszen_nie_zmienia_niczego() -> None:
    df = _bar(open_=100.0, high=101.0, low=99.0, close=100.5)

    repaired, records = repair_ohlcv(df)

    pd.testing.assert_frame_equal(repaired, df)
    assert records == []
