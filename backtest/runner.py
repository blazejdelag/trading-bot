"""Runner backtestu: strategia -> backtest/engine.py -> metryki, na pełnym uniwersum.

Spina gotowe klocki (fetch_ohlc, TrendStrategy, run_backtest, metrics) w jeden
przebieg. Parametry podręcznikowe z config/settings.yaml, ZERO optymalizacji.

Sizing placeholder (Etap 4, rewizja w Etapie 5): równe wagi 1/N kapitału
początkowego na pozycję - w silniku size_type='Value', size=init_cash/N,
call_seq='auto'; N = liczba symboli w uniwersum (patrz status.md, badanie
cash_sharing). Benchmark: równoważony kup-i-trzymaj bez kosztów.

Strategia jest wstrzykiwana (dowolny obiekt z compute_signals) - dzięki temu
pipeline (engine -> metryki -> raport) jest testowalny niezależnie od logiki
sygnałów, którą pisze użytkownik.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Protocol

import pandas as pd

from backtest import metrics
from backtest.engine import CostConfig, OHLCBundle, fetch_ohlc, run_backtest
from data.cache import ParquetCache
from data.providers import DataProvider
from strategies.trend import TrendSignals, TrendStrategy

# Liczba okresów/rok wg timeframe (do annualizacji metryk). 1d = 252 sesje.
_PERIODS_PER_YEAR: dict[str, int] = {"1d": 252, "1wk": 52, "1mo": 12}


class _SignalSource(Protocol):
    """Cokolwiek liczącego zwektoryzowane sygnały (TrendStrategy i atrapy w testach)."""

    def compute_signals(self, data: dict[str, pd.DataFrame]) -> TrendSignals: ...


def periods_per_year(timeframe: str) -> int:
    """Liczba okresów/rok dla timeframe (annualizacja Sharpe/Sortino/CAGR)."""
    try:
        return _PERIODS_PER_YEAR[timeframe]
    except KeyError:
        raise ValueError(f"Nieobsługiwany timeframe dla annualizacji: {timeframe!r}") from None


def bundle_to_data(bundle: OHLCBundle) -> dict[str, pd.DataFrame]:
    """OHLCBundle -> dict symbol -> OHLCV df (format strategii, interfaces.md).

    Celowo `bundle.per_symbol` (pełna, nieprzycięta historia KAŻDEGO symbolu
    osobno), NIE `bundle.close`/`open`/... (te są przecięte do wspólnych dat
    na potrzeby run_backtest - patrz docstring OHLCBundle). Wskaźniki w
    strategii muszą liczyć się na WŁASNEJ historii symbolu, inaczej scattered
    braki jednego symbolu (np. bary non-session) dziurawiłyby kalendarz reszty.
    """
    return bundle.per_symbol


def equal_weight_value_size(init_cash: float, n_symbols: int) -> float:
    """Rozmiar zlecenia dla równych wag 1/N: kwota kapitału początkowego na pozycję."""
    if n_symbols <= 0:
        raise ValueError("n_symbols musi być dodatnie")
    return init_cash / n_symbols


def buy_and_hold_equity(close: pd.DataFrame, init_cash: float) -> pd.Series:
    """Benchmark: równoważony kup-i-trzymaj bez kosztów, każdy symbol na WŁASNYM debiucie.

    `close` to unia dat (patrz OHLCBundle) - młodszy symbol ma NaN przed swoją
    pierwszą świecą. init_cash/N na symbol: PRZED jego debiutem ta kwota leży
    jako płaska gotówka (nie NaN, nie inwestowana), OD debiutu kupiona po
    cenie jego pierwszej dostępnej świecy i trzymana - wycena mark-to-market
    po close, z ffill przez ewentualne wewnętrzne dziury (to wycena, nie
    egzekucja - patrz run_backtest). equity to suma po symbolach. Bez
    prowizji/spreadu - czysty punkt odniesienia (jak metrics.buy_and_hold_equity,
    ale dla całego koszyka i ze świadomością różnych dat debiutu).
    """
    n = close.shape[1]
    per_symbol_cash = init_cash / n
    contributions = []
    for symbol in close.columns:
        prices = close[symbol]
        first_valid = prices.first_valid_index()
        shares = per_symbol_cash / prices.loc[first_valid]
        valued = prices.ffill() * shares
        before_debut = prices.index < first_valid
        contributions.append(valued.where(~before_debut, per_symbol_cash))
    return pd.concat(contributions, axis=1).sum(axis=1)


def trades_for_metrics(pf: Any) -> pd.DataFrame:
    """Zamknięte transakcje z vectorbt -> kontrakt backtest/metrics.py (kolumna pnl itd.)."""
    rec = pf.trades.records_readable
    closed = rec[rec["Status"] == "Closed"]
    return pd.DataFrame(
        {
            "symbol": closed["Column"].to_numpy(),
            "entry_date": closed["Entry Timestamp"].to_numpy(),
            "exit_date": closed["Exit Timestamp"].to_numpy(),
            "entry_price": closed["Avg Entry Price"].to_numpy(),
            "exit_price": closed["Avg Exit Price"].to_numpy(),
            "qty": closed["Size"].to_numpy(),
            "pnl": closed["PnL"].to_numpy(),
        }
    )


def all_trades_for_report(pf: Any) -> pd.DataFrame:
    """Wszystkie transakcje (Open+Closed) z vectorbt - do raportu/CLI, nie do metryk
    (metryki liczą się wyłącznie na trades_for_metrics, zamkniętych).

    `status`: "Open"/"Closed" wprost z vectorbt. Dla "Open": exit_date/exit_price
    to NaT/NaN (pozycja wciąż otwarta), `pnl` to wycena niezrealizowana
    (mark-to-market po ostatnim close - liczy to już vectorbt).
    """
    rec = pf.trades.records_readable
    return pd.DataFrame(
        {
            "symbol": rec["Column"].to_numpy(),
            "status": rec["Status"].to_numpy(),
            "entry_date": rec["Entry Timestamp"].to_numpy(),
            "exit_date": rec["Exit Timestamp"].to_numpy(),
            "entry_price": rec["Avg Entry Price"].to_numpy(),
            "exit_price": rec["Avg Exit Price"].to_numpy(),
            "qty": rec["Size"].to_numpy(),
            "pnl": rec["PnL"].to_numpy(),
        }
    )


def _equity_metrics(equity: pd.Series, trades: pd.DataFrame, ppy: int) -> dict[str, float]:
    """Komplet metryk dla jednej krzywej equity + jej transakcji."""
    return {
        "total_return": metrics.total_return(equity),
        "cagr": metrics.cagr(equity, ppy),
        "sharpe": metrics.sharpe(equity, ppy),
        "sortino": metrics.sortino(equity, ppy),
        "max_drawdown": metrics.max_drawdown(equity).value,
        "calmar": metrics.calmar(equity, ppy),
        "profit_factor": metrics.profit_factor(trades),
        "expectancy": metrics.expectancy(trades),
        "num_trades": float(metrics.num_trades(trades)),
    }


@dataclass
class BacktestSummary:
    """Wynik przebiegu: metryki strategii vs benchmark (buy&hold) + krzywe equity.

    `trades`: zamknięte transakcje strategii (kontrakt backtest/metrics.py -
    symbol, entry_date, exit_date, entry_price, exit_price, qty, pnl), po
    jednym wierszu na transakcję; może być pusty, nigdy None. Wejście do metryk.

    `all_trades`: WSZYSTKIE transakcje (Open+Closed), z dodatkową kolumną
    `status` - do raportu/CLI (flaga --trades w scripts/run_strategy.py), nie
    do metryk. `trades` to jej podzbiór (wyłącznie Closed, bez `status`).
    """

    strategy: dict[str, float]
    benchmark: dict[str, float]
    equity: pd.Series
    benchmark_equity: pd.Series
    trades: pd.DataFrame
    all_trades: pd.DataFrame


def run_strategy_backtest(
    strategy: _SignalSource,
    ohlc: OHLCBundle,
    costs: CostConfig,
    init_cash: float = 100_000.0,
) -> BacktestSummary:
    """Pełny przebieg na już pobranych danych: sygnały -> silnik -> metryki + benchmark.

    Sizing: równe wagi 1/N (size_type='Value', call_seq='auto'), N = liczba
    symboli w `ohlc`. entries/exits ze strategii są wyrównywane do siatki
    `ohlc.close` (fill_value=False), więc kontrakt kształtu jest wymuszony tu,
    nie u strategii.
    """
    data = bundle_to_data(ohlc)
    signals = strategy.compute_signals(data)

    entries = signals.entries.reindex(
        index=ohlc.close.index, columns=ohlc.close.columns, fill_value=False
    ).astype(bool)
    exits = signals.exits.reindex(
        index=ohlc.close.index, columns=ohlc.close.columns, fill_value=False
    ).astype(bool)

    n_symbols = ohlc.close.shape[1]
    pf = run_backtest(
        ohlc,
        entries,
        exits,
        costs,
        init_cash=init_cash,
        size=equal_weight_value_size(init_cash, n_symbols),
        size_type="Value",
        call_seq="auto",
    )

    ppy = periods_per_year(ohlc.timeframe)
    equity = pf.value()
    strat_trades = trades_for_metrics(pf)
    strat_all_trades = all_trades_for_report(pf)
    bench_equity = buy_and_hold_equity(ohlc.close, init_cash)
    no_trades = pd.DataFrame(columns=["symbol", "pnl"])

    return BacktestSummary(
        strategy=_equity_metrics(equity, strat_trades, ppy),
        benchmark=_equity_metrics(bench_equity, no_trades, ppy),
        equity=equity,
        benchmark_equity=bench_equity,
        trades=strat_trades,
        all_trades=strat_all_trades,
    )


def run_from_settings(
    settings: dict[str, Any],
    provider: DataProvider,
    cache: ParquetCache,
    start: date,
    end: date,
    init_cash: float = 100_000.0,
) -> BacktestSummary:
    """Wygodne wejście z config: pobiera dane, buduje TrendStrategy, uruchamia przebieg."""
    universe = settings["universe"]
    timeframe = settings["timeframe"]
    ohlc = fetch_ohlc(provider, cache, universe, timeframe, start, end)
    strategy = TrendStrategy.from_settings(settings)
    costs = CostConfig.from_settings(settings)
    return run_strategy_backtest(strategy, ohlc, costs, init_cash=init_cash)
