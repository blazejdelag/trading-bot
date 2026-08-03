"""Testy runnera: pipeline sygnały -> silnik -> metryki + benchmark.

Strategia jest atrapą (syntetyczne entries/exits) - sprawdzamy PLUMBING
(sizing 1/N, wyrównanie, mapowanie transakcji, benchmark, komplet metryk),
niezależnie od logiki sygnałów TrendStrategy (tę pisze użytkownik).
"""

import pandas as pd
import pytest

from backtest.engine import CostConfig, OHLCBundle, run_backtest
from backtest.runner import (
    BacktestSummary,
    all_trades_for_report,
    bundle_to_data,
    buy_and_hold_equity,
    equal_weight_value_size,
    periods_per_year,
    run_strategy_backtest,
    trades_for_metrics,
)
from strategies.trend import TrendSignals

_ZERO_COSTS = CostConfig(min_commission_gbp=0.0, spread_pct=0.0, slippage_pct=0.0)


def _bundle(prices: dict[str, list[float]], periods: int) -> OHLCBundle:
    idx = pd.date_range("2024-01-01", periods=periods, freq="B", tz="UTC")
    o = pd.DataFrame(prices, index=idx)
    high, low, close = o + 1.0, o - 1.0, o + 0.5
    per_symbol = {
        s: pd.DataFrame(
            {"open": o[s], "high": high[s], "low": low[s], "close": close[s], "volume": 1000.0}
        )
        for s in o.columns
    }
    return OHLCBundle(open=o, high=high, low=low, close=close, timeframe="1d", per_symbol=per_symbol)


def _sig(columns: list[str], idx: pd.DatetimeIndex, true_at: dict[str, list[int]]) -> pd.DataFrame:
    df = pd.DataFrame(False, index=idx, columns=columns)
    for col, rows in true_at.items():
        for r in rows:
            df.iloc[r, df.columns.get_loc(col)] = True
    return df


class _FakeStrategy:
    """Zwraca z góry ustalone entries/exits (bool) - atrapa compute_signals."""

    def __init__(self, entries: pd.DataFrame, exits: pd.DataFrame) -> None:
        self._entries = entries
        self._exits = exits

    def compute_signals(self, data: dict[str, pd.DataFrame]) -> TrendSignals:
        return TrendSignals(entries=self._entries, exits=self._exits)


# --- helpery ---


def test_periods_per_year_1d_to_252() -> None:
    assert periods_per_year("1d") == 252


def test_bundle_to_data_odtwarza_per_symbol_ohlcv() -> None:
    bundle = _bundle({"A": [100.0] * 5, "B": [50.0] * 5}, periods=5)
    data = bundle_to_data(bundle)

    assert set(data) == {"A", "B"}
    assert set(data["A"].columns) >= {"open", "high", "low", "close"}
    assert (data["A"]["high"] > data["A"]["open"]).all()
    assert data["B"]["open"].iloc[0] == 50.0


def test_bundle_to_data_zwraca_per_symbol_bez_przeciecia_kolumn() -> None:
    """bundle_to_data musi brać bundle.per_symbol (pełna historia), NIE
    bundle.close/open/... (przecięte do wspólnych dat) - inaczej wskaźniki w
    strategii liczyłyby się na okrojonym oknie zamiast pełnej historii symbolu."""
    bundle = _bundle({"A": [100.0] * 5, "B": [50.0] * 5}, periods=5)

    data = bundle_to_data(bundle)

    assert data is bundle.per_symbol


def test_equal_weight_value_size_to_1_na_n() -> None:
    assert equal_weight_value_size(100_000.0, 11) == pytest.approx(100_000.0 / 11)
    with pytest.raises(ValueError):
        equal_weight_value_size(100_000.0, 0)


def test_buy_and_hold_equity_rowne_wagi_startuje_od_kapitalu() -> None:
    close = pd.DataFrame(
        {"A": [100.0, 110.0], "B": [50.0, 50.0]},
        index=pd.date_range("2024-01-01", periods=2, freq="B", tz="UTC"),
    )
    eq = buy_and_hold_equity(close, 100_000.0)

    assert eq.iloc[0] == pytest.approx(100_000.0)  # init/N w każdy symbol, suma == init
    # A +10% na połowie portfela, B bez zmian -> +5% łącznie
    assert eq.iloc[1] == pytest.approx(105_000.0)


def test_buy_and_hold_equity_symbol_wchodzi_na_wlasnym_debiucie_wczesniej_gotowka() -> None:
    """Symbol B debiutuje później (unia grid, NaN przed debiutem) - jego 1/N
    kapitału leży jako PŁASKA gotówka do debiutu, dopiero wtedy kupuje po
    cenie swojej pierwszej świecy (bez skoku equity w momencie debiutu)."""
    idx = pd.date_range("2024-01-01", periods=4, freq="B", tz="UTC")
    close = pd.DataFrame(
        {
            "A": [100.0, 100.0, 100.0, 100.0],  # A: bez zmian ceny (izoluje wkład B)
            "B": [float("nan"), float("nan"), 50.0, 55.0],  # B: debiutuje na barze 2
        },
        index=idx,
    )

    eq = buy_and_hold_equity(close, 100_000.0)

    assert eq.iloc[0] == pytest.approx(100_000.0)  # 50k w A + 50k gotówki za B (przed debiutem)
    assert eq.iloc[1] == pytest.approx(100_000.0)  # nadal przed debiutem B
    assert eq.iloc[2] == pytest.approx(100_000.0)  # B kupione dokładnie po cenie debiutu - bez skoku
    assert eq.iloc[3] == pytest.approx(105_000.0)  # B +10% na połowie portfela -> +5k


def test_all_trades_for_report_zawiera_open_i_closed() -> None:
    """all_trades_for_report (do CLI --trades, nie do metryk) musi pokazać
    OBIE grupy - zamknięte i wciąż otwarte na koniec backtestu - z kolumną
    status, w przeciwieństwie do trades_for_metrics (wyłącznie Closed)."""
    bundle = _bundle({"A": [100.0] * 6, "B": [100.0] * 6}, periods=6)
    idx = bundle.close.index
    entries = _sig(["A", "B"], idx, {"A": [0], "B": [0]})
    exits = _sig(["A", "B"], idx, {"A": [3]})  # A zamyka, B zostaje otwarte do końca
    # size/size_type jawnie - inaczej domyślny size=inf finansuje TYLKO pierwszą
    # kolumnę (A), a B nigdy nie otworzy pozycji (patrz sizing 1/N w run_backtest).
    pf = run_backtest(
        bundle, entries, exits, _ZERO_COSTS, init_cash=100_000.0,
        size=50_000.0, size_type="Value", call_seq="auto",
    )

    trades = all_trades_for_report(pf)

    assert set(trades["status"]) == {"Closed", "Open"}
    assert (trades.loc[trades["status"] == "Open", "symbol"] == "B").all()
    assert (trades.loc[trades["status"] == "Closed", "symbol"] == "A").all()


def test_trades_for_metrics_tylko_zamkniete_z_kolumna_pnl() -> None:
    bundle = _bundle({"A": [100.0] * 6}, periods=6)
    idx = bundle.close.index
    entries = _sig(["A"], idx, {"A": [0]})
    exits = _sig(["A"], idx, {"A": [3]})
    pf = run_backtest(bundle, entries, exits, _ZERO_COSTS, init_cash=100_000.0)

    trades = trades_for_metrics(pf)
    assert "pnl" in trades.columns
    assert len(trades) == 1
    assert set(trades.columns) >= {"symbol", "entry_date", "exit_date", "pnl"}


# --- pełny pipeline z atrapą strategii ---


def test_run_strategy_backtest_zwraca_komplet_metryk_i_benchmark() -> None:
    bundle = _bundle({"A": [100.0] * 8, "B": [100.0] * 8, "C": [100.0] * 8}, periods=8)
    idx = bundle.close.index
    entries = _sig(["A", "B", "C"], idx, {"A": [0], "B": [0], "C": [0]})
    exits = _sig(["A", "B", "C"], idx, {})
    strat = _FakeStrategy(entries, exits)

    summary = run_strategy_backtest(strat, bundle, _ZERO_COSTS, init_cash=100_000.0)

    assert isinstance(summary, BacktestSummary)
    expected_keys = {
        "total_return", "cagr", "sharpe", "sortino",
        "max_drawdown", "calmar", "profit_factor", "expectancy", "num_trades",
    }
    assert set(summary.strategy) == expected_keys
    assert set(summary.benchmark) == expected_keys
    assert summary.benchmark["num_trades"] == 0  # buy&hold nie ma transakcji
    # equity startuje od kapitału (sygnał na barze 0 -> wejście dopiero na barze 1)
    assert summary.equity.iloc[0] == pytest.approx(100_000.0)
    assert "status" in summary.all_trades.columns
    assert len(summary.all_trades) >= len(summary.trades)  # trades to podzbiór (wyłącznie Closed)


def test_run_strategy_backtest_stosuje_sizing_1_na_n() -> None:
    """3 symbole wchodzą w tym samym barze; równe wagi 1/N -> każdy dostaje ~init/3,
    razem ~cały kapitał (nie tylko pierwsza kolumna)."""
    bundle = _bundle({"A": [100.0] * 8, "B": [100.0] * 8, "C": [100.0] * 8}, periods=8)
    idx = bundle.close.index
    entries = _sig(["A", "B", "C"], idx, {"A": [0], "B": [0], "C": [0]})
    exits = _sig(["A", "B", "C"], idx, {})
    strat = _FakeStrategy(entries, exits)

    summary = run_strategy_backtest(strat, bundle, _ZERO_COSTS, init_cash=99_000.0)

    # gotówka niemal w całości zainwestowana równo -> equity blisko kapitału,
    # a nie ~1/3 (co byłoby objawem sfinansowania tylko jednej kolumny).
    invested_ratio = (summary.equity.iloc[-1]) / 99_000.0
    assert invested_ratio > 0.95


def test_run_strategy_backtest_sygnaly_z_wezszym_indeksem_wyrownuja_sie_do_false_bez_nan() -> None:
    """Warunek akceptacji blockera (status.md): gdy strategia (licząc wskaźniki na
    WŁASNEJ historii symbolu, per_symbol) zwróci entries/exits z indeksem WĘŻSZYM
    niż wspólna siatka run_backtest (np. symbol z barem non-session usuniętym w
    środku), brakujące dni muszą wyrównać się do False - NIGDY do NaN (bool
    wyciekający do object -> TypingError w numbie, patrz kontrakt run_backtest)."""
    bundle = _bundle({"A": [100.0] * 8, "B": [100.0] * 8}, periods=8)
    common_idx = bundle.close.index
    narrower_idx = common_idx.delete(3)  # symbol "A" (w strategii) "brakuje" bara 3

    entries = pd.DataFrame(False, index=narrower_idx, columns=["A", "B"])
    entries.iloc[0, entries.columns.get_loc("A")] = True
    exits = pd.DataFrame(False, index=narrower_idx, columns=["A", "B"])
    strat = _FakeStrategy(entries, exits)

    summary = run_strategy_backtest(strat, bundle, _ZERO_COSTS, init_cash=100_000.0)

    assert isinstance(summary, BacktestSummary)  # bez wyjątku (TypingError/ValueError)
    assert not summary.equity.isna().any()
