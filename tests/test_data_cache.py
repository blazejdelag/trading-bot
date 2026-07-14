"""Testy cache Parquet: zapis/odczyt oraz dociąganie tylko brakującego zakresu (bez sieci)."""

from datetime import date

import pandas as pd
import pytest

from data.cache import ParquetCache, fetch_with_cache


def _make_frame(start: date, end: date) -> pd.DataFrame:
    idx = pd.date_range(start, end, freq="D", tz="UTC")
    n = len(idx)
    return pd.DataFrame(
        {
            "open": range(n),
            "high": range(n),
            "low": range(n),
            "close": range(n),
            "volume": range(n),
        },
        index=idx,
    )


class _CountingProvider:
    """Fałszywy DataProvider zliczający wywołania, zero sieci."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, date, date]] = []

    def get_ohlcv(self, symbol: str, timeframe: str, start: date, end: date) -> pd.DataFrame:
        self.calls.append((symbol, timeframe, start, end))
        return _make_frame(start, end)


class _InceptionAwareProvider:
    """Fałszywy DataProvider: pusty wynik dla zakresu całkowicie przed inception tickera."""

    def __init__(self, inception: date) -> None:
        self.inception = inception
        self.calls: list[tuple[str, str, date, date]] = []

    def get_ohlcv(self, symbol: str, timeframe: str, start: date, end: date) -> pd.DataFrame:
        self.calls.append((symbol, timeframe, start, end))
        if end < self.inception:
            return pd.DataFrame(
                columns=["open", "high", "low", "close", "volume"],
                index=pd.DatetimeIndex([], tz="UTC"),
            )
        return _make_frame(max(start, self.inception), end)


def test_cache_save_load_parquet_roundtrip(tmp_path) -> None:
    cache = ParquetCache(tmp_path)
    df = _make_frame(date(2024, 1, 1), date(2024, 1, 5))

    cache.save("CSPX.L", "1d", df)
    loaded = cache.load("CSPX.L", "1d")

    # parquet zapisuje znaczniki czasu z precyzją ms, pandas domyślnie używa s -> dtype indeksu się różni
    pd.testing.assert_frame_equal(loaded, df, check_index_type=False, check_freq=False)
    assert (tmp_path / "CSPX.L_1d.parquet").exists()


def test_cache_load_bez_zapisu_zwraca_none(tmp_path) -> None:
    cache = ParquetCache(tmp_path)
    assert cache.load("CSPX.L", "1d") is None


def test_fetch_with_cache_miss_potem_hit_bez_ponownego_pobrania(tmp_path) -> None:
    cache = ParquetCache(tmp_path)
    provider = _CountingProvider()

    df1 = fetch_with_cache(provider, cache, "CSPX.L", "1d", date(2024, 1, 1), date(2024, 1, 10))
    assert len(provider.calls) == 1
    assert not df1.empty

    df2 = fetch_with_cache(provider, cache, "CSPX.L", "1d", date(2024, 1, 1), date(2024, 1, 10))
    assert len(provider.calls) == 1
    pd.testing.assert_frame_equal(df1, df2, check_index_type=False, check_freq=False)


def test_fetch_with_cache_dociaga_tylko_brakujacy_koniec_zakresu(tmp_path) -> None:
    cache = ParquetCache(tmp_path)
    provider = _CountingProvider()

    fetch_with_cache(provider, cache, "CSPX.L", "1d", date(2024, 1, 1), date(2024, 1, 10))
    assert len(provider.calls) == 1

    df = fetch_with_cache(provider, cache, "CSPX.L", "1d", date(2024, 1, 1), date(2024, 1, 20))

    assert len(provider.calls) == 2
    _, _, missing_start, missing_end = provider.calls[1]
    assert missing_start > date(2024, 1, 10)
    assert missing_end == date(2024, 1, 20)
    assert df.index.min().date() == date(2024, 1, 1)
    assert df.index.max().date() == date(2024, 1, 20)


def test_fetch_with_cache_kompletny_cache_zero_wywolan_providera(tmp_path) -> None:
    """Regresja: ponowne wywołanie z tym samym end przy kompletnym cache nie woła providera."""
    cache = ParquetCache(tmp_path)
    provider = _CountingProvider()

    fetch_with_cache(provider, cache, "CSPX.L", "1d", date(2024, 1, 1), date(2024, 1, 10))
    assert len(provider.calls) == 1

    provider.calls.clear()
    fetch_with_cache(provider, cache, "CSPX.L", "1d", date(2024, 1, 1), date(2024, 1, 10))

    assert len(provider.calls) == 0


def test_fetch_with_cache_pierwszy_fetch_ujawnia_first_available(tmp_path) -> None:
    """Pierwszy fetch na pusty cache: gdy provider zwraca dane później niż żądany start,
    to ujawnia faktyczny początek historii (first_available)."""
    cache = ParquetCache(tmp_path)
    provider = _InceptionAwareProvider(inception=date(2010, 1, 1))

    fetch_with_cache(provider, cache, "CSPX.L", "1d", date(2005, 1, 1), date(2010, 1, 10))

    meta = cache.load_meta("CSPX.L", "1d")
    assert meta.first_available == date(2010, 1, 1)


def test_fetch_with_cache_zero_wywolan_gdy_first_available_juz_potwierdzony(tmp_path) -> None:
    """Regresja: cache z danymi od 2010, żądanie od 2005 - drugie wywołanie nie woła providera."""
    cache = ParquetCache(tmp_path)
    cache.save("CSPX.L", "1d", _make_frame(date(2010, 1, 1), date(2010, 1, 10)))
    provider = _InceptionAwareProvider(inception=date(2010, 1, 1))

    fetch_with_cache(provider, cache, "CSPX.L", "1d", date(2005, 1, 1), date(2010, 1, 10))
    assert len(provider.calls) == 1  # próba dociągnięcia zakresu przed inception (pusty wynik)
    meta = cache.load_meta("CSPX.L", "1d")
    assert meta.first_available == date(2010, 1, 1)

    provider.calls.clear()
    fetch_with_cache(provider, cache, "CSPX.L", "1d", date(2005, 1, 1), date(2010, 1, 10))

    assert len(provider.calls) == 0


def test_fetch_with_cache_dociaga_tylko_brakujacy_poczatek_zakresu(tmp_path) -> None:
    cache = ParquetCache(tmp_path)
    provider = _CountingProvider()

    fetch_with_cache(provider, cache, "CSPX.L", "1d", date(2024, 1, 10), date(2024, 1, 20))
    assert len(provider.calls) == 1

    df = fetch_with_cache(provider, cache, "CSPX.L", "1d", date(2024, 1, 1), date(2024, 1, 20))

    assert len(provider.calls) == 2
    _, _, missing_start, missing_end = provider.calls[1]
    assert missing_start == date(2024, 1, 1)
    assert missing_end < date(2024, 1, 10)
    assert df.index.min().date() == date(2024, 1, 1)
    assert df.index.max().date() == date(2024, 1, 20)
