"""Uruchamia strategię trend na pełnym uniwersum i drukuje metryki vs buy&hold.

Parametry (EMA/ADX, sizing, koszty) wyłącznie z config/settings.yaml - ZERO
optymalizacji. Dane z cache (Etap 1). Wymaga zaimplementowanego
strategies/trend.py::compute_signals (logikę pisze użytkownik) - do tego czasu
kończy się czytelnym NotImplementedError.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import pandas as pd

from backtest.runner import BacktestSummary, run_from_settings
from config.loader import load_settings
from data.cache import ParquetCache
from data.providers import YFinanceProvider

START = date(2005, 1, 1)
INIT_CASH = 100_000.0

_METRIC_ORDER = [
    "total_return", "cagr", "sharpe", "sortino",
    "max_drawdown", "calmar", "profit_factor", "expectancy", "num_trades",
]


def _fmt(value: float) -> str:
    """Formatuje metrykę: NaN/inf czytelnie, reszta z 3 miejscami."""
    if value != value:  # NaN
        return "n/d"
    if value in (float("inf"), float("-inf")):
        return "inf" if value > 0 else "-inf"
    return f"{value:.3f}"


def _print_report(summary: BacktestSummary) -> None:
    headers = ("metryka", "strategia", "buy&hold")
    rows = [
        (name, _fmt(summary.strategy[name]), _fmt(summary.benchmark[name]))
        for name in _METRIC_ORDER
    ]
    widths = [max(len(h), *(len(r[i]) for r in rows)) for i, h in enumerate(headers)]

    def fmt(values: tuple[str, ...]) -> str:
        return " | ".join(v.ljust(w) for v, w in zip(values, widths))

    print(fmt(headers))
    print("-+-".join("-" * w for w in widths))
    for r in rows:
        print(fmt(r))


def _print_trades(summary: BacktestSummary) -> None:
    """Pełna lista transakcji (Open+Closed) + suma PnL zamkniętych i niezrealizowany PnL otwartych."""
    trades = summary.all_trades.sort_values("entry_date")
    closed = trades[trades["status"] == "Closed"]
    open_ = trades[trades["status"] == "Open"]
    print(
        f"\nTransakcje: {len(closed)} zamkniętych (suma PnL: {closed['pnl'].sum():.2f}), "
        f"{len(open_)} otwartych (niezrealizowany PnL: {open_['pnl'].sum():.2f})"
    )
    if trades.empty:
        return

    headers = ("symbol", "status", "wejście", "wyjście", "cena wej.", "cena wyj.", "qty", "pnl")
    rows = [
        (
            str(t.symbol),
            str(t.status),
            pd.Timestamp(t.entry_date).date().isoformat(),
            pd.Timestamp(t.exit_date).date().isoformat() if pd.notna(t.exit_date) else "-",
            f"{t.entry_price:.2f}",
            f"{t.exit_price:.2f}" if pd.notna(t.exit_price) else "-",
            f"{t.qty:.4f}",
            f"{t.pnl:.2f}",
        )
        for t in trades.itertuples()
    ]
    widths = [max(len(h), *(len(r[i]) for r in rows)) for i, h in enumerate(headers)]

    def fmt(values: tuple[str, ...]) -> str:
        return " | ".join(v.ljust(w) for v, w in zip(values, widths))

    print(fmt(headers))
    print("-+-".join("-" * w for w in widths))
    for r in rows:
        print(fmt(r))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--trades", action="store_true", help="wypisz pełną listę transakcji (Open+Closed)"
    )
    args = parser.parse_args()

    settings = load_settings(_PROJECT_ROOT / "config" / "settings.yaml")
    cache = ParquetCache(_PROJECT_ROOT / settings["cache_dir"])
    provider = YFinanceProvider()

    summary = run_from_settings(settings, provider, cache, START, date.today(), init_cash=INIT_CASH)

    print(f"Uniwersum: {len(settings['universe'])} ETF | timeframe: {settings['timeframe']} "
          f"| kapitał: {INIT_CASH:,.0f} | sizing: {settings['sizing']['scheme']} (1/N)")
    print(f"Zakres: {summary.equity.index.min().date()} .. {summary.equity.index.max().date()}\n")
    _print_report(summary)
    if args.trades:
        _print_trades(summary)


if __name__ == "__main__":
    main()
