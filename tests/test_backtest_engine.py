"""Testy backtest/engine.py: kontrakt sygnałów (N -> open N+1), sl_stop per-bar,
multi-asset wspólny kapitał, koszty z config, buy&hold co do grosza.

Świadomie NIE asertujemy cen wyjścia co do grosza na transakcjach z gapem
(open bara już poniżej poziomu stopu) - tam fill idzie po open, nie po
teoretycznym poziomie stopu (patrz raport spike'u, CHECK2). Testy poniżej
dobierają dane tak, by uniknąć gapów tam, gdzie liczy się dokładna cena.
"""

from datetime import date

import pandas as pd
import pytest

from backtest.engine import (
    CostConfig,
    OHLCBundle,
    _guard_no_orders_on_missing_bars,
    _shift_own_calendar,
    fetch_ohlc,
    run_backtest,
)
from config.loader import load_settings
from data.cache import CacheMeta, ParquetCache
from data.providers import YFinanceProvider

_ZERO_COSTS = CostConfig(min_commission_gbp=0.0, spread_pct=0.0, slippage_pct=0.0)


def _bundle(
    open_: dict[str, list[float]],
    high: dict[str, list[float]] | None = None,
    low: dict[str, list[float]] | None = None,
    close: dict[str, list[float]] | None = None,
    periods: int = 6,
    timeframe: str = "1d",
) -> OHLCBundle:
    """Buduje OHLCBundle wprost z list (bez fetch_ohlc) - dla testów run_backtest()."""
    idx = pd.date_range("2024-01-01", periods=periods, freq="B", tz="UTC")
    open_df = pd.DataFrame(open_, index=idx)
    high_df = pd.DataFrame(high, index=idx) if high else open_df + 1.0
    low_df = pd.DataFrame(low, index=idx) if low else open_df - 1.0
    close_df = pd.DataFrame(close, index=idx) if close else open_df + 0.5
    # Testy w tym pliku celują w run_backtest() (siatka wspólna) - żaden symbol
    # tu nie ma własnych braków, więc per_symbol to po prostu te same kolumny
    # rozbite per symbol (bez różnicy względem open/high/low/close).
    per_symbol = {
        s: pd.DataFrame(
            {"open": open_df[s], "high": high_df[s], "low": low_df[s], "close": close_df[s]}
        )
        for s in open_df.columns
    }
    return OHLCBundle(
        open=open_df, high=high_df, low=low_df, close=close_df,
        timeframe=timeframe, per_symbol=per_symbol,
    )


def _signals(columns: list[str], periods: int, true_at: dict[str, list[int]]) -> pd.DataFrame:
    """Buduje DataFrame bool (entries/exits): True na wskazanych pozycjach wierszy."""
    idx = pd.date_range("2024-01-01", periods=periods, freq="B", tz="UTC")
    df = pd.DataFrame(False, index=idx, columns=columns)
    for col, rows in true_at.items():
        for r in rows:
            df.iloc[r, df.columns.get_loc(col)] = True
    return df


# --- kontrakt sygnałów: N -> wykonanie na open bara N+1 ---


def test_run_backtest_wejscie_na_open_bara_n_plus_1_nie_na_close_bara_n() -> None:
    ohlc = _bundle({"A": [100.0, 101.0, 102.0, 103.0, 104.0, 105.0]})
    entries = _signals(["A"], 6, {"A": [1]})  # sygnał na barze 1
    exits = _signals(["A"], 6, {})

    pf = run_backtest(ohlc, entries, exits, _ZERO_COSTS, init_cash=100_000.0)

    orders = pf.orders.records_readable
    assert len(orders) == 1
    assert orders.iloc[0]["Timestamp"] == ohlc.close.index[2]  # bar N+1, nie N
    assert orders.iloc[0]["Price"] == pytest.approx(ohlc.open.loc[ohlc.close.index[2], "A"])


def test_run_backtest_cena_wejscia_ignoruje_high_low_close_bara_n_plus_1() -> None:
    """Tylko open bara N+1 może wpływać na fill - reszta tego bara jest jeszcze nieznana."""
    ohlc = _bundle({"A": [100.0, 101.0, 102.0, 103.0, 104.0, 105.0]})
    entry_bar = ohlc.close.index[2]
    ohlc.high.loc[entry_bar, "A"] = 99_999.0
    ohlc.low.loc[entry_bar, "A"] = 0.5
    ohlc.close.loc[entry_bar, "A"] = 50.0

    entries = _signals(["A"], 6, {"A": [1]})
    exits = _signals(["A"], 6, {})

    pf = run_backtest(ohlc, entries, exits, _ZERO_COSTS, init_cash=100_000.0)

    order_price = pf.orders.records_readable.iloc[0]["Price"]
    assert order_price == pytest.approx(ohlc.open.loc[entry_bar, "A"])


# --- egzekucja na własnym kalendarzu symbolu (unia grid, per-symbol shift) ---


def test_run_backtest_dziura_wewnetrzna_sygnal_nie_znika() -> None:
    """Sygnał tuż przed wewnętrzną dziurą symbolu (bar non-session usunięty) NIE
    może zniknąć - musi wykonać się na NASTĘPNEJ ISTNIEJĄCEJ świecy tego symbolu,
    nie na strukturalnie "następnym" wierszu unii (gdzie ten symbol ma NaN)."""
    idx = pd.date_range("2024-01-01", periods=6, freq="B", tz="UTC")
    gap_day = idx[2]  # dziura symbolu A dokładnie tu
    own_idx_a = idx.delete(2)  # własny kalendarz A: bez dnia z dziurą

    open_df = pd.DataFrame({"A": [100.0, 101.0, 102.0, 103.0, 104.0, 105.0]}, index=idx)
    open_df.loc[gap_day, "A"] = float("nan")  # unia: NaN dokładnie na dziurze
    high_df, low_df, close_df = open_df + 1.0, open_df - 1.0, open_df + 0.5

    per_symbol = {
        "A": pd.DataFrame(
            {
                "open": open_df.loc[own_idx_a, "A"],
                "high": high_df.loc[own_idx_a, "A"],
                "low": low_df.loc[own_idx_a, "A"],
                "close": close_df.loc[own_idx_a, "A"],
            }
        )
    }
    ohlc = OHLCBundle(
        open=open_df, high=high_df, low=low_df, close=close_df, timeframe="1d", per_symbol=per_symbol
    )

    entries = _signals(["A"], 6, {"A": [1]})  # sygnał na barze 1 (dzień przed dziurą)
    exits = _signals(["A"], 6, {})

    pf = run_backtest(ohlc, entries, exits, _ZERO_COSTS, init_cash=100_000.0)

    orders = pf.orders.records_readable
    assert len(orders) == 1  # sygnał NIE zniknął
    assert orders.iloc[0]["Timestamp"] == idx[3]  # następna ISTNIEJĄCA świeca A (bar 2 to dziura, pominięta)
    assert orders.iloc[0]["Price"] == pytest.approx(open_df.loc[idx[3], "A"])


def test_run_backtest_mlodszy_symbol_wiodace_nan_entries_exits_bool_bez_awarii() -> None:
    """Symbol B debiutuje później (unia grid: WIODĄCE NaN w open/high/low/close
    przed debiutem, nie wewnętrzna dziura w środku) - entries/exits na tym
    odcinku muszą być czyste bool False (fill_value z reindexu runnera), NIE
    NaN/object (patrz PUŁAPKA DTYPE w strategies/trend.py - inaczej numba w
    vectorbt wywala TypingError). Zero zleceń przed debiutem B, żaden wyjątek."""
    idx = pd.date_range("2024-01-01", periods=6, freq="B", tz="UTC")
    own_idx_b = idx[3:]  # B debiutuje na barze 3 - bary 0..2 to wiodące NaN

    open_df = pd.DataFrame({"A": [100.0] * 6, "B": [float("nan")] * 6}, index=idx)
    open_df.loc[own_idx_b, "B"] = [50.0, 51.0, 52.0]
    high_df, low_df, close_df = open_df + 1.0, open_df - 1.0, open_df + 0.5

    per_symbol = {
        "A": pd.DataFrame(
            {"open": open_df["A"], "high": high_df["A"], "low": low_df["A"], "close": close_df["A"]}
        ),
        "B": pd.DataFrame(
            {
                "open": open_df.loc[own_idx_b, "B"],
                "high": high_df.loc[own_idx_b, "B"],
                "low": low_df.loc[own_idx_b, "B"],
                "close": close_df.loc[own_idx_b, "B"],
            }
        ),
    }
    ohlc = OHLCBundle(
        open=open_df, high=high_df, low=low_df, close=close_df, timeframe="1d", per_symbol=per_symbol
    )

    # Kształt jak z runnera (run_strategy_backtest): sygnał strategii na WŁASNYM
    # indeksie B, reindexowany do unii z fill_value=False na dniach bez danych.
    entries_own = _signals(["B"], 3, {"B": [0]})  # sygnał na własnym barze 0 = idx[3] (debiut B)
    entries_own.index = own_idx_b
    entries = entries_own.reindex(index=idx, columns=["A", "B"], fill_value=False).astype(bool)
    exits = pd.DataFrame(False, index=idx, columns=["A", "B"])

    assert entries["B"].dtype == bool  # nie object - PUŁAPKA DTYPE (strategies/trend.py)
    assert not entries.loc[idx[:3], "B"].any()  # zero sygnałów na wiodących NaN, przed debiutem

    pf = run_backtest(ohlc, entries, exits, _ZERO_COSTS, init_cash=100_000.0)  # bez wyjątku

    b_orders = pf.orders.records_readable
    b_orders = b_orders[b_orders["Column"] == "B"]
    assert len(b_orders) == 1
    assert b_orders.iloc[0]["Timestamp"] == idx[4]  # następna świeca B PO barze debiutu (idx[3])
    assert b_orders.iloc[0]["Price"] == pytest.approx(open_df.loc[idx[4], "B"])


def test_shift_own_calendar_bez_dziur_bit_w_bit_jak_naiwny_shift() -> None:
    """Symbol bez żadnych braków (własny indeks == unia): _shift_own_calendar
    musi dać wynik bit-w-bit identyczny z naiwnym .shift(1).fillna(False) -
    regresja bit-w-bit dla przypadku bez dziur (żadna zmiana zachowania)."""
    idx = pd.date_range("2024-01-01", periods=6, freq="B", tz="UTC")
    per_symbol = {"A": pd.DataFrame({"close": [1.0] * 6}, index=idx)}
    signals = _signals(["A"], 6, {"A": [0, 2, 4]})

    shifted = _shift_own_calendar(signals, per_symbol)
    naive = signals.shift(1).fillna(False).astype(bool)

    pd.testing.assert_frame_equal(shifted, naive)


# --- guard: żaden sygnał nie może cicho zniknąć na barze bez danych ---


def test_guard_no_orders_on_missing_bars_rzuca_na_entry_z_nan_open() -> None:
    idx = pd.date_range("2024-01-01", periods=3, freq="B", tz="UTC")
    open_ = pd.DataFrame({"A": [100.0, float("nan"), 102.0]}, index=idx)
    entries = pd.DataFrame({"A": [False, True, False]}, index=idx)

    with pytest.raises(ValueError, match="entry"):
        _guard_no_orders_on_missing_bars(entries, open_, kind="entry")


def test_guard_no_orders_on_missing_bars_rzuca_na_exit_z_nan_open() -> None:
    idx = pd.date_range("2024-01-01", periods=3, freq="B", tz="UTC")
    open_ = pd.DataFrame({"A": [100.0, float("nan"), 102.0]}, index=idx)
    exits = pd.DataFrame({"A": [False, True, False]}, index=idx)

    with pytest.raises(ValueError, match="exit"):
        _guard_no_orders_on_missing_bars(exits, open_, kind="exit")


def test_guard_no_orders_on_missing_bars_nie_rzuca_gdy_sygnaly_na_realnych_barach() -> None:
    idx = pd.date_range("2024-01-01", periods=3, freq="B", tz="UTC")
    open_ = pd.DataFrame({"A": [100.0, float("nan"), 102.0]}, index=idx)
    entries = pd.DataFrame({"A": [False, False, True]}, index=idx)  # sygnał na realnym barze, nie na NaN

    _guard_no_orders_on_missing_bars(entries, open_, kind="entry")  # nie rzuca - brak assercji na wyjątek


# --- sl_stop tablicowy: wartość z bara SYGNAŁU, nie bara wejścia ---


def test_run_backtest_sl_stop_uzywa_wartosci_z_bara_sygnalu_nie_bara_wejscia() -> None:
    open_ = {"A": [100.0] * 10}
    high = {"A": [101.0] * 10}
    low = {"A": [99.0] * 10}
    close = {"A": [100.0] * 10}
    ohlc = _bundle(open_, high, low, close, periods=10)

    entry_bar_pos = 2  # sygnał na barze 1 -> wejście na barze 2
    idx = ohlc.close.index
    # bar 3: przebicie stopu liczonego z bara SYGNAŁU (1: próg 0.05 -> 95.0);
    # open wciąż nad progiem, więc to czyste przebicie po low, nie gap.
    ohlc.open.loc[idx[3], "A"] = 95.0
    ohlc.high.loc[idx[3], "A"] = 96.0
    ohlc.low.loc[idx[3], "A"] = 94.0
    ohlc.close.loc[idx[3], "A"] = 94.5

    entries = _signals(["A"], 10, {"A": [1]})
    exits = _signals(["A"], 10, {})

    sl_stop = pd.DataFrame(0.20, index=idx, columns=["A"])  # domyślnie "zła" wartość wszędzie
    sl_stop.loc[idx[1], "A"] = 0.05  # bar SYGNAŁU - ta wartość powinna zostać użyta
    sl_stop.loc[idx[2], "A"] = 0.20  # bar WEJŚCIA - ta NIE powinna (dałaby próg 80, bez triggera)

    pf = run_backtest(ohlc, entries, exits, _ZERO_COSTS, sl_stop=sl_stop, init_cash=100_000.0)

    trades = pf.trades.records_readable
    assert len(trades) == 1
    assert trades.iloc[0]["Status"] == "Closed"
    assert trades.iloc[0]["Avg Exit Price"] == pytest.approx(95.0)


# --- multi-asset: wspólny kapitał (group_by + cash_sharing) ---


def test_run_backtest_multi_asset_jedna_wspolna_krzywa_equity() -> None:
    ohlc = _bundle({"A": [100.0] * 6, "B": [50.0] * 6})
    entries = _signals(["A", "B"], 6, {"A": [0], "B": [0]})
    exits = _signals(["A", "B"], 6, {})

    pf = run_backtest(ohlc, entries, exits, _ZERO_COSTS, init_cash=100_000.0)

    equity = pf.value()
    assert isinstance(equity, pd.Series)  # nie DataFrame per-symbol - jedna grupa

    orders = pf.orders.records_readable
    total_spent = (orders["Size"] * orders["Price"]).sum()
    assert total_spent <= 100_000.0 + 1e-6  # wspólna gotówka - nie 100k na KAŻDY symbol


# --- koszty: wyłącznie z CostConfig, nigdy hardcode ---


def test_run_backtest_fixed_fees_pochodzi_z_cost_config() -> None:
    ohlc = _bundle({"A": [100.0] * 6})
    entries = _signals(["A"], 6, {"A": [0]})
    exits = _signals(["A"], 6, {})

    tani = CostConfig(min_commission_gbp=1.0, spread_pct=0.0, slippage_pct=0.0)
    drogi = CostConfig(min_commission_gbp=50.0, spread_pct=0.0, slippage_pct=0.0)

    pf_tani = run_backtest(ohlc, entries, exits, tani, init_cash=100_000.0)
    pf_drogi = run_backtest(ohlc, entries, exits, drogi, init_cash=100_000.0)

    assert pf_tani.orders.records_readable.iloc[0]["Fees"] == pytest.approx(1.0)
    assert pf_drogi.orders.records_readable.iloc[0]["Fees"] == pytest.approx(50.0)
    assert pf_tani.value().iloc[-1] != pf_drogi.value().iloc[-1]


def test_cost_config_from_settings_wczytuje_realny_config() -> None:
    settings = load_settings("config/settings.yaml")
    costs = CostConfig.from_settings(settings)

    assert costs.min_commission_gbp == 1.00
    assert costs.spread_pct == 0.0005
    assert costs.slippage_pct == 0.0005


# --- DoD Etapu 3: buy&hold zgodny z rzeczywistością co do grosza ---


def test_run_backtest_buy_and_hold_zgadza_sie_co_do_grosza() -> None:
    ohlc = _bundle({"A": [100.0, 101.0, 102.0, 103.0, 104.0, 105.0]})
    entries = _signals(["A"], 6, {"A": [0]})  # kup na starcie
    exits = _signals(["A"], 6, {})  # nigdy nie sprzedawaj - czyste buy&hold

    costs = CostConfig(min_commission_gbp=1.0, spread_pct=0.0, slippage_pct=0.001)
    init_cash = 100_000.0

    pf = run_backtest(ohlc, entries, exits, costs, init_cash=init_cash)

    fill_price = ohlc.open.loc[ohlc.close.index[1], "A"] * (1 + costs.slippage_pct)
    shares = (init_cash - costs.min_commission_gbp) / fill_price
    expected_final_equity = shares * ohlc.close.loc[ohlc.close.index[-1], "A"]

    assert pf.value().iloc[-1] == pytest.approx(expected_final_equity, abs=0.01)  # co do grosza


# --- sizing placeholder (Etap 4): równe wagi 1/N + call_seq='auto' ---


def test_run_backtest_value_sizing_daje_rowne_wagi_1_na_n() -> None:
    """size_type='Value', size=init/N -> każdy z N symboli dostaje dokładnie 1/N
    kapitału początkowego (równe wagi), niezależnie od kolejności kolumn."""
    ohlc = _bundle({"A": [100.0] * 6, "B": [100.0] * 6, "C": [100.0] * 6})
    entries = _signals(["A", "B", "C"], 6, {"A": [0], "B": [0], "C": [0]})  # wszystkie ten sam bar
    exits = _signals(["A", "B", "C"], 6, {})
    init_cash, n = 100_000.0, 3

    pf = run_backtest(
        ohlc, entries, exits, _ZERO_COSTS, init_cash=init_cash,
        size=init_cash / n, size_type="Value", call_seq="auto",
    )

    orders = pf.orders.records_readable
    assert orders["Column"].nunique() == 3  # wszystkie sfinansowane, nie tylko pierwsza kolumna
    spent = orders["Size"] * orders["Price"]
    assert (spent - init_cash / n).abs().max() < 1e-6  # każdy dokładnie 1/N


def test_run_backtest_call_seq_auto_sprzedaz_przed_kupnem_w_barze() -> None:
    """call_seq='auto': gdy w jednym barze jeden symbol wychodzi, a drugi wchodzi,
    sprzedaż zwalnia gotówkę PRZED kupnem - nawet gdy wchodzący (B) jest w
    kolumnie PRZED wychodzącym (A). Bez 'auto' (kolejność kolumn) B by nie kupił."""
    # Kolejność kolumn [B, A]: B (wchodzący) przed A (wychodzącym) - najgorszy
    # przypadek dla domyślnego call_seq.
    ohlc = _bundle({"B": [100.0] * 8, "A": [100.0] * 8}, periods=8)
    # A kupuje całą gotówkę (size=inf) na barze 0; A wychodzi i B wchodzi na barze 3.
    entries = _signals(["B", "A"], 8, {"A": [0], "B": [3]})
    exits = _signals(["B", "A"], 8, {"A": [3]})

    pf = run_backtest(ohlc, entries, exits, _ZERO_COSTS, init_cash=100_000.0, call_seq="auto")

    orders = pf.orders.records_readable
    b_buys = orders[(orders["Column"] == "B") & (orders["Side"] == "Buy")]
    assert len(b_buys) == 1
    # A wyjście: sygnał na barze 3 -> wykonanie na open bara 4; B wchodzi tam samo.
    assert b_buys.iloc[0]["Timestamp"] == ohlc.close.index[4]


# --- fetch_ohlc: gwarancja pełnego OHLC, nigdy samo close ---


class _FakeProvider:
    """Zwraca zdeterminowane OHLCV, różne wartości w każdej kolumnie (bez sieci)."""

    def __init__(self, frames: dict[str, pd.DataFrame]) -> None:
        self._frames = frames

    def get_ohlcv(self, symbol: str, timeframe: str, start: date, end: date) -> pd.DataFrame:
        if symbol not in self._frames:
            return pd.DataFrame(
                columns=["open", "high", "low", "close", "volume"],
                index=pd.DatetimeIndex([], tz="UTC"),
            )
        df = self._frames[symbol]
        return df.loc[str(start) : str(end)]


def _ohlcv_frame(start: str, periods: int, base: float) -> pd.DataFrame:
    idx = pd.date_range(start, periods=periods, freq="D", tz="UTC")
    return pd.DataFrame(
        {
            "open": [base + i for i in range(periods)],
            "high": [base + i + 10 for i in range(periods)],
            "low": [base + i - 10 for i in range(periods)],
            "close": [base + i + 1 for i in range(periods)],
            "volume": [1000] * periods,
        },
        index=idx,
    )


def test_fetch_ohlc_zwraca_pelny_ohlc_wszystkie_kolumny_rozne(tmp_path) -> None:
    frames = {"A": _ohlcv_frame("2024-01-01", 10, base=100.0)}
    provider = _FakeProvider(frames)
    cache = ParquetCache(tmp_path)

    bundle = fetch_ohlc(provider, cache, ["A"], "1d", date(2024, 1, 1), date(2024, 1, 10))

    assert not bundle.open.equals(bundle.close)
    assert not bundle.high.equals(bundle.low)
    assert (bundle.high["A"] > bundle.open["A"]).all()
    assert (bundle.low["A"] < bundle.open["A"]).all()


def test_fetch_ohlc_buduje_unie_dat_z_nan_przed_debiutem_mlodszego(tmp_path) -> None:
    """Grid silnika to UNIA (nie przecięcie): młodszy symbol (późniejszy debiut)
    ma NaN przed swoją pierwszą świecą, starszy - NaN po swojej ostatniej. Zero
    ffillowania cen na tym etapie (patrz run_backtest/_shift_own_calendar)."""
    frames = {
        "A": _ohlcv_frame("2024-01-01", 10, base=100.0),  # 01-01..01-10
        "B": _ohlcv_frame("2024-01-05", 10, base=50.0),  # 01-05..01-14, późniejszy debiut
    }
    provider = _FakeProvider(frames)
    cache = ParquetCache(tmp_path)

    bundle = fetch_ohlc(provider, cache, ["A", "B"], "1d", date(2024, 1, 1), date(2024, 1, 14))

    assert bundle.close.index.min() == pd.Timestamp("2024-01-01", tz="UTC")  # unia: od najwcześniejszego
    assert bundle.close.index.max() == pd.Timestamp("2024-01-14", tz="UTC")
    assert bundle.close.loc["2024-01-01":"2024-01-04", "B"].isna().all()  # przed debiutem B
    assert bundle.close.loc["2024-01-11":"2024-01-14", "A"].isna().all()  # po ostatniej świecy A
    assert not bundle.close.loc["2024-01-05":"2024-01-10"].isna().any().any()  # zakres nakładania - kompletny


def test_fetch_ohlc_trzy_symbole_schodkowe_unia_obejmuje_wszystkie_debiuty(tmp_path) -> None:
    """3 symbole o różnych, schodkowych datach debiutu - unia zaczyna się od
    najwcześniejszej, każdy młodszy symbol ma NaN przed swoim własnym startem."""
    frames = {
        "A": _ohlcv_frame("2024-01-01", 5, base=100.0),  # 01-01..01-05
        "B": _ohlcv_frame("2024-01-03", 5, base=50.0),  # 01-03..01-07
        "C": _ohlcv_frame("2024-01-05", 5, base=20.0),  # 01-05..01-09
    }
    provider = _FakeProvider(frames)
    cache = ParquetCache(tmp_path)

    bundle = fetch_ohlc(provider, cache, ["A", "B", "C"], "1d", date(2024, 1, 1), date(2024, 1, 9))

    assert bundle.close.index.min() == pd.Timestamp("2024-01-01", tz="UTC")
    assert bundle.close.index.max() == pd.Timestamp("2024-01-09", tz="UTC")
    assert len(bundle.close) == 9
    assert not pd.isna(bundle.close.loc["2024-01-01", "A"])  # A: dane od samego startu unii
    assert bundle.close.loc["2024-01-01":"2024-01-02", "B"].isna().all()  # przed debiutem B
    assert bundle.close.loc["2024-01-01":"2024-01-04", "C"].isna().all()  # przed debiutem C


def test_fetch_ohlc_brak_danych_dla_symbolu_podnosi_blad(tmp_path) -> None:
    provider = _FakeProvider({"A": _ohlcv_frame("2024-01-01", 10, base=100.0)})
    cache = ParquetCache(tmp_path)

    with pytest.raises(ValueError, match="BRAK"):
        fetch_ohlc(provider, cache, ["A", "BRAK"], "1d", date(2024, 1, 1), date(2024, 1, 10))


def test_fetch_ohlc_odrzuca_niedodatnie_ceny(tmp_path) -> None:
    bad = _ohlcv_frame("2024-01-01", 5, base=100.0)
    bad.iloc[2, bad.columns.get_loc("open")] = 0.0  # np. świeca z niedomkniętej sesji

    provider = _FakeProvider({"A": bad})
    cache = ParquetCache(tmp_path)

    with pytest.raises(ValueError, match="niedodatnie"):
        fetch_ohlc(provider, cache, ["A"], "1d", date(2024, 1, 1), date(2024, 1, 5))


def test_fetch_ohlc_odrzuca_nan_w_cenach_juz_zapisanego_bara(tmp_path) -> None:
    """Guard ODCZYTU, NIEZALEŻNY od guarda zapisu (data/cache.py::_drop_bars_with_nan_prices):
    bar z NaN, który JUŻ jest w pliku cache (dane sprzed poprawki albo z innej
    ścieżki zapisu niż fetch_with_cache), musi głośno wywalić ValueError - nie
    może zniknąć bez śladu. Zakres w całości pokryty przez pre-populated cache
    (provider nigdy nie jest wołany) - symuluje realny scenariusz: legacy dana
    już na dysku (patrz incydent 2026-08-03, status.md)."""
    cache = ParquetCache(tmp_path)
    bad = _ohlcv_frame("2024-01-01", 5, base=100.0)
    for col in ("open", "high", "low", "close"):
        bad.iloc[2, bad.columns.get_loc(col)] = float("nan")  # wolumen realny, nietknięty
    cache.save("A", "1d", bad)
    cache.save_meta("A", "1d", CacheMeta(first_available=date(2024, 1, 1)))

    provider = _FakeProvider({})  # nie powinien być w ogóle wywołany - cache kompletny

    with pytest.raises(ValueError, match="niedodatnie"):
        fetch_ohlc(provider, cache, ["A"], "1d", date(2024, 1, 1), date(2024, 1, 5))


def test_fetch_ohlc_akceptuje_zerowy_wolumen(tmp_path) -> None:
    """Regresja: wolumen=0 to znany, zaakceptowany rys danych (płynność tuż po debiucie
    ETF-u, patrz Etap 2) - nie może być odrzucany jak niedodatnia cena."""
    ok = _ohlcv_frame("2024-01-01", 5, base=100.0)
    ok.iloc[2, ok.columns.get_loc("volume")] = 0

    provider = _FakeProvider({"A": ok})
    cache = ParquetCache(tmp_path)

    bundle = fetch_ohlc(provider, cache, ["A"], "1d", date(2024, 1, 1), date(2024, 1, 5))
    assert len(bundle.close) == 5


# --- blocker: bar non-session (open=0 AND volume=0) usuwany po cichu, nie odrzuca fetch_ohlc ---


def test_fetch_ohlc_usuwa_bar_non_session_zamiast_odrzucac(tmp_path) -> None:
    """Odróżnienie od test_fetch_ohlc_odrzuca_niedodatnie_ceny: TU volume=0 na tym
    samym barze co open=0 - bar non-session, drop_nonsession_bars go usuwa PRZED
    guardem, więc fetch_ohlc NIE podnosi ValueError (dawny blocker, patrz status.md)."""
    bad = _ohlcv_frame("2024-01-01", 5, base=100.0)
    bad_col = bad.columns.get_loc("open")
    vol_col = bad.columns.get_loc("volume")
    bad.iloc[2, bad_col] = 0.0
    bad.iloc[2, vol_col] = 0

    provider = _FakeProvider({"A": bad})
    cache = ParquetCache(tmp_path)

    bundle = fetch_ohlc(provider, cache, ["A"], "1d", date(2024, 1, 1), date(2024, 1, 5))

    assert len(bundle.per_symbol["A"]) == 4  # bar non-session usunięty
    assert pd.Timestamp("2024-01-03", tz="UTC") not in bundle.per_symbol["A"].index


# --- per_symbol: pełna historia, NIE dziurawiona brakami innego symbolu ---


def test_fetch_ohlc_per_symbol_nie_traci_dni_z_powodu_brakow_innego_symbolu(tmp_path) -> None:
    """Symbol A ma dziurę w środku (jeden brakujący dzień) - per_symbol['B'] (czysty)
    MUSI zachować WSZYSTKIE swoje dni. Wspólna siatka (unia, do run_backtest)
    MA obejmować dzień, którego brakuje A (bo ma go B) - z NaN dla A na tym
    dniu, nie z usunięciem dnia dla obu. Gdyby wskaźniki liczyły się na
    wspólnej siatce zamiast per_symbol, brak jednego symbolu cicho
    zniekształcałby EMA/ADX WSZYSTKICH pozostałych (ewm nie zna odstępów
    kalendarzowych)."""
    full_a = _ohlcv_frame("2024-01-01", 10, base=100.0)
    gap_day = full_a.index[5]
    gappy_a = full_a.drop(gap_day)  # A: brakuje jednego dnia w środku
    full_b = _ohlcv_frame("2024-01-01", 10, base=50.0)  # B: kompletne

    provider = _FakeProvider({"A": gappy_a, "B": full_b})
    cache = ParquetCache(tmp_path)

    bundle = fetch_ohlc(provider, cache, ["A", "B"], "1d", date(2024, 1, 1), date(2024, 1, 10))

    assert len(bundle.per_symbol["B"]) == 10  # czysty symbol: zero strat przez A
    assert len(bundle.per_symbol["A"]) == 9  # A: dokładnie swój własny brak
    assert len(bundle.close) == 10  # unia: dzień B nie znika, mimo że brakuje go A
    assert pd.isna(bundle.close.loc[gap_day, "A"])  # A: NaN dokładnie na swojej dziurze
    assert not pd.isna(bundle.close.loc[gap_day, "B"])  # B: nietknięte


# --- integracja: pełne 11 ETF z realnego cache, koniec z blockera (status.md) ---


def test_fetch_ohlc_pelne_11_etf_z_cache_koniec_do_konca_bez_bledu() -> None:
    """Regresja end-to-end blockera: IBTM.L (8 barów) i IMEU.L (29 barów) non-session
    wcześniej wywalały fetch_ohlc na całym uniwersum (ValueError). Zero sieci - w
    całości z cache (Etap 1). Weryfikuje też per_symbol: symbole non-session tracą
    dokładnie swoje znane liczby wierszy, a CZYSTY symbol (CSPX.L) zachowuje
    DOKŁADNIE tyle wierszy, ile ma jego własny surowy plik cache (zero cross-
    -kontaminacji przez braki innych symboli)."""
    settings = load_settings("config/settings.yaml")
    cache = ParquetCache(settings["cache_dir"])
    provider = YFinanceProvider()
    query_end = date(2026, 7, 15)

    def _raw_rows_in_range(symbol: str) -> int:
        df = pd.read_parquet(f"data/cache/{symbol}_1d.parquet")
        return len(df.loc[: query_end.isoformat()])

    bundle = fetch_ohlc(
        provider, cache, settings["universe"], settings["timeframe"],
        date(2005, 1, 1), query_end,
    )

    assert len(bundle.per_symbol["IBTM.L"]) == _raw_rows_in_range("IBTM.L") - 8
    assert len(bundle.per_symbol["IMEU.L"]) == _raw_rows_in_range("IMEU.L") - 29
    assert len(bundle.per_symbol["CSPX.L"]) == _raw_rows_in_range("CSPX.L")  # zero strat przez inne symbole
    assert not bundle.close.empty
