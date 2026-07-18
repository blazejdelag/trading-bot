"""Testy data/repair.py: naprawa high<low w granicach tolerancji + drop non-session.

3 realne przypadki z cache (Etap 1, 2013) - wartości przepisane wprost z
data/cache/{SYMBOL}_1d.parquet (patrz status.md, blocker high<low).

drop_nonsession_bars: 37 realnych barów IBTM.L/IMEU.L (Etap 1 kontynuacja,
blocker open=0/volume=0) - liczone bezpośrednio z cache.
"""

from pathlib import Path

import pandas as pd
import pytest

from data.repair import RepairRecord, drop_nonsession_bars, repair_ohlcv

_CACHE_DIR = Path(__file__).resolve().parent.parent / "data" / "cache"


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


# --- drop_nonsession_bars: realne przypadki z cache (IBTM.L 8, IMEU.L 29) ---


def test_drop_nonsession_bars_ibtm_l_usuwa_dokladnie_8_znanych_barow() -> None:
    df = pd.read_parquet(_CACHE_DIR / "IBTM.L_1d.parquet")

    cleaned, dropped = drop_nonsession_bars(df)

    assert len(dropped) == 8
    assert len(cleaned) == len(df) - 8
    assert not ((cleaned["open"] <= 0) & (cleaned["volume"] == 0)).any()


def test_drop_nonsession_bars_imeu_l_usuwa_dokladnie_29_znanych_barow() -> None:
    df = pd.read_parquet(_CACHE_DIR / "IMEU.L_1d.parquet")

    cleaned, dropped = drop_nonsession_bars(df)

    assert len(dropped) == 29
    assert len(cleaned) == len(df) - 29
    assert not ((cleaned["open"] <= 0) & (cleaned["volume"] == 0)).any()


def test_drop_nonsession_bars_symbol_bez_usterek_nic_nie_usuwa() -> None:
    df = pd.read_parquet(_CACHE_DIR / "CSPX.L_1d.parquet")

    cleaned, dropped = drop_nonsession_bars(df)

    assert dropped == []
    assert len(cleaned) == len(df)


# --- wąski dyskryminator: WYŁĄCZNIE open<=0 AND volume==0 (zakaz szerszej reguły) ---


def test_drop_nonsession_bars_usuwa_open_zero_i_wolumen_zero() -> None:
    df = _bar(open_=0.0, high=100.0, low=95.0, close=98.0, volume=0.0)

    cleaned, dropped = drop_nonsession_bars(df)

    assert dropped == list(df.index)
    assert cleaned.empty


def test_drop_nonsession_bars_zostawia_sam_wolumen_zero_z_poprawnymi_cenami() -> None:
    """Zakaz szerszej reguły: samo volume==0 przy poprawnych cenach to normalny,
    znany rys danych ETF UCITS na LSE (płynność OTC) - NIE jest usuwane."""
    df = _bar(open_=100.0, high=101.0, low=99.0, close=100.5, volume=0.0)

    cleaned, dropped = drop_nonsession_bars(df)

    assert dropped == []
    pd.testing.assert_frame_equal(cleaned, df)


def test_drop_nonsession_bars_zostawia_open_zero_z_wolumenem_dodatnim() -> None:
    """Realne uszkodzenie ceny na barze z faktycznym obrotem - NIE jest usuwane
    tutaj (zostaje, trafia dalej do twardego ValueError w fetch_ohlc)."""
    df = _bar(open_=0.0, high=101.0, low=99.0, close=100.5, volume=1000.0)

    cleaned, dropped = drop_nonsession_bars(df)

    assert dropped == []
    pd.testing.assert_frame_equal(cleaned, df)


def test_drop_nonsession_bars_nie_dotyka_sasiednich_swiec() -> None:
    idx = pd.date_range("2024-01-01", periods=3, freq="D", tz="UTC")
    df = pd.DataFrame(
        {
            "open": [10.0, 0.0, 20.0],
            "high": [10.5, 11.0, 20.5],
            "low": [9.5, 11.0, 19.5],
            "close": [10.2, 11.0, 20.2],
            "volume": [100.0, 0.0, 300.0],
        },
        index=idx,
    )

    cleaned, dropped = drop_nonsession_bars(df)

    assert dropped == [idx[1]]
    pd.testing.assert_series_equal(cleaned.loc[idx[0]], df.loc[idx[0]])
    pd.testing.assert_series_equal(cleaned.loc[idx[2]], df.loc[idx[2]])


def test_drop_nonsession_bars_idempotentna() -> None:
    df = pd.read_parquet(_CACHE_DIR / "IMEU.L_1d.parquet")

    once, _ = drop_nonsession_bars(df)
    twice, dropped_second_pass = drop_nonsession_bars(once)

    pd.testing.assert_frame_equal(once, twice)
    assert dropped_second_pass == []


def test_drop_nonsession_bars_nie_modyfikuje_wejscia() -> None:
    df = _bar(open_=0.0, high=100.0, low=95.0, close=98.0, volume=0.0)
    original = df.copy()

    drop_nonsession_bars(df)

    pd.testing.assert_frame_equal(df, original)
