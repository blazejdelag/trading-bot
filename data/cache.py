"""Cache OHLCV w formacie Parquet, klucz: symbol + timeframe."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from data.providers import DataProvider, OHLCV_COLUMNS


class ParquetCache:
    """Trzyma po jednym pliku Parquet na parę (symbol, timeframe) w cache_dir."""

    def __init__(self, cache_dir: str | Path) -> None:
        self._cache_dir = Path(cache_dir)
        self._cache_dir.mkdir(parents=True, exist_ok=True)

    def _path_for(self, symbol: str, timeframe: str) -> Path:
        safe_symbol = symbol.replace("/", "_")
        return self._cache_dir / f"{safe_symbol}_{timeframe}.parquet"

    def load(self, symbol: str, timeframe: str) -> pd.DataFrame | None:
        """Zwraca dane z cache albo None, gdy nic jeszcze nie zapisano."""
        path = self._path_for(symbol, timeframe)
        if not path.exists():
            return None
        return pd.read_parquet(path)

    def save(self, symbol: str, timeframe: str, df: pd.DataFrame) -> None:
        """Nadpisuje plik cache danymi df."""
        path = self._path_for(symbol, timeframe)
        df.to_parquet(path)


def _missing_ranges(
    cached: pd.DataFrame | None, start: date, end: date
) -> list[tuple[date, date]]:
    """Wyznacza zakresy dat, których brakuje w cache względem [start, end]."""
    if cached is None or cached.empty:
        return [(start, end)]

    cached_start = cached.index.min().date()
    cached_end = cached.index.max().date()

    ranges: list[tuple[date, date]] = []
    if start < cached_start:
        ranges.append((start, cached_start - timedelta(days=1)))
    if end > cached_end:
        ranges.append((cached_end + timedelta(days=1), end))
    return ranges


def fetch_with_cache(
    provider: DataProvider,
    cache: ParquetCache,
    symbol: str,
    timeframe: str,
    start: date,
    end: date,
) -> pd.DataFrame:
    """Zwraca OHLCV dla [start, end], pobierając z providera tylko brakujący zakres."""
    cached = cache.load(symbol, timeframe)
    missing = _missing_ranges(cached, start, end)

    fetched_parts = [provider.get_ohlcv(symbol, timeframe, s, e) for s, e in missing]
    existing = [cached] if cached is not None and not cached.empty else []
    parts = [p for p in existing + fetched_parts if not p.empty]

    if not parts:
        combined = pd.DataFrame(columns=OHLCV_COLUMNS, index=pd.DatetimeIndex([], tz="UTC"))
    else:
        combined = pd.concat(parts)
        combined = combined[~combined.index.duplicated(keep="last")].sort_index()

    if fetched_parts:
        cache.save(symbol, timeframe, combined)

    if combined.empty:
        return combined
    return combined.loc[start.isoformat() : end.isoformat()]
