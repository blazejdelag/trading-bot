"""Dostawcy danych OHLCV."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Protocol

import pandas as pd
import yfinance as yf

OHLCV_COLUMNS = ["open", "high", "low", "close", "volume"]

_TIMEFRAME_TO_YF_INTERVAL: dict[str, str] = {
    "1d": "1d",
    "1h": "60m",
    "1wk": "1wk",
    "1mo": "1mo",
}


class DataProvider(Protocol):
    """Interfejs dostawcy danych OHLCV (docs/interfaces.md)."""

    def get_ohlcv(self, symbol: str, timeframe: str, start: date, end: date) -> pd.DataFrame: ...


def _map_timeframe(timeframe: str) -> str:
    """Mapuje timeframe z configu na interwał akceptowany przez yfinance."""
    try:
        return _TIMEFRAME_TO_YF_INTERVAL[timeframe]
    except KeyError:
        raise ValueError(f"Nieobsługiwany timeframe: {timeframe!r}") from None


def _empty_ohlcv() -> pd.DataFrame:
    index = pd.DatetimeIndex([], tz="UTC")
    return pd.DataFrame(columns=OHLCV_COLUMNS, index=index, dtype="float64")


class YFinanceProvider:
    """Provider OHLCV z Yahoo Finance, ceny skorygowane (auto_adjust=True)."""

    def get_ohlcv(self, symbol: str, timeframe: str, start: date, end: date) -> pd.DataFrame:
        """Zwraca OHLCV dla symbolu w zadanym zakresie dat wg kontraktu z docs/interfaces.md.

        Pusty DataFrame oznacza brak danych z nieznanego powodu - może to być
        brak historii przed inception tickera, ale równie dobrze błąd sieci
        albo rate-limit Yahoo. To NIE jest potwierdzenie, że historia nie istnieje.
        """
        interval = _map_timeframe(timeframe)
        raw = yf.download(
            tickers=symbol,
            start=start,
            end=end + timedelta(days=1),  # yfinance ma end wyłączający, nasz kontrakt jest inclusive
            interval=interval,
            auto_adjust=True,
            progress=False,
        )

        if raw is None or raw.empty:
            return _empty_ohlcv()

        if isinstance(raw.columns, pd.MultiIndex):
            raw = raw.copy()
            raw.columns = raw.columns.get_level_values(0)

        df = raw.rename(columns=str.lower)[OHLCV_COLUMNS].copy()
        df.index = pd.to_datetime(df.index, utc=True)
        df.index.name = None
        return df
