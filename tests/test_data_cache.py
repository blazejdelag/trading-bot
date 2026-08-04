"""Testy cache Parquet: zapis/odczyt oraz dociąganie tylko brakującego zakresu (bez sieci)."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from data.cache import (
    CacheMeta,
    ParquetCache,
    _drop_bars_with_nan_prices,
    _drop_todays_incomplete_session,
    fetch_with_cache,
)


def _make_frame(start: date, end: date) -> pd.DataFrame:
    idx = pd.date_range(start, end, freq="D", tz="UTC")
    n = len(idx)
    # range(1, n+1), nie range(n): open/volume=0 na pierwszym wierszu wyglądałoby
    # jak bar non-session (patrz data/repair.py::drop_nonsession_bars) i zostałoby
    # ciche usunięte - te testy sprawdzają co innego (dociąganie zakresów).
    return pd.DataFrame(
        {
            "open": range(1, n + 1),
            "high": range(1, n + 1),
            "low": range(1, n + 1),
            "close": range(1, n + 1),
            "volume": range(1, n + 1),
        },
        index=idx,
    )


def _empty_frame() -> pd.DataFrame:
    return pd.DataFrame(
        columns=["open", "high", "low", "close", "volume"],
        index=pd.DatetimeIndex([], tz="UTC"),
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
            return _empty_frame()
        return _make_frame(max(start, self.inception), end)


class _EmptyProvider:
    """Fałszywy DataProvider zawsze zwracający pusty wynik (symulacja błędu sieci/rate-limitu)."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, date, date]] = []

    def get_ohlcv(self, symbol: str, timeframe: str, start: date, end: date) -> pd.DataFrame:
        self.calls.append((symbol, timeframe, start, end))
        return _empty_frame()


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


def test_fetch_with_cache_gdy_first_available_nieznany_pyta_o_pelny_zakres(tmp_path) -> None:
    """Regresja: cache już ma dane, ale first_available jest nieznany - żądanie o wcześniejszy
    start pyta providera o CAŁY zakres [start, end] (nie tylko o lukę sprzed cache), a niepusta
    odpowiedź zaczynająca się później niż start zapisuje first_available."""
    cache = ParquetCache(tmp_path)
    cache.save("CSPX.L", "1d", _make_frame(date(2010, 1, 1), date(2010, 1, 20)))
    provider = _InceptionAwareProvider(inception=date(2010, 1, 1))

    fetch_with_cache(provider, cache, "CSPX.L", "1d", date(2005, 1, 1), date(2010, 1, 20))

    assert len(provider.calls) == 1
    _, _, requested_start, requested_end = provider.calls[0]
    assert requested_start == date(2005, 1, 1)
    assert requested_end == date(2010, 1, 20)  # pełny zakres, nie tylko luka sprzed cache

    meta = cache.load_meta("CSPX.L", "1d")
    assert meta.first_available == date(2010, 1, 1)


def test_fetch_with_cache_pusty_wynik_nie_zapisuje_first_available_i_ponawia(tmp_path) -> None:
    """Regresja: pusty wynik (symulacja błędu sieci) NIE jest dowodem - first_available
    zostaje nieznany, a kolejne wywołanie ponawia próbę."""
    cache = ParquetCache(tmp_path)
    cache.save("CSPX.L", "1d", _make_frame(date(2010, 1, 1), date(2010, 1, 10)))
    provider = _EmptyProvider()

    fetch_with_cache(provider, cache, "CSPX.L", "1d", date(2005, 1, 1), date(2010, 1, 10))
    assert len(provider.calls) == 1
    assert cache.load_meta("CSPX.L", "1d").first_available is None

    fetch_with_cache(provider, cache, "CSPX.L", "1d", date(2005, 1, 1), date(2010, 1, 10))

    assert len(provider.calls) == 2  # ponowiono próbę, bo first_available wciąż nieznany


def test_fetch_with_cache_first_available_znany_zero_wywolan_przed_nim(tmp_path) -> None:
    """Gdy first_available jest już znany, żądanie zakresu sprzed niego nie woła providera."""
    cache = ParquetCache(tmp_path)
    cache.save("CSPX.L", "1d", _make_frame(date(2010, 1, 1), date(2010, 1, 10)))
    cache.save_meta("CSPX.L", "1d", CacheMeta(first_available=date(2010, 1, 1)))
    provider = _CountingProvider()

    fetch_with_cache(provider, cache, "CSPX.L", "1d", date(2005, 1, 1), date(2010, 1, 10))

    assert len(provider.calls) == 0


def test_fetch_with_cache_first_available_nieznany_dociaga_pelny_zakres(tmp_path) -> None:
    """Gdy first_available jest nieznany, dociąganie wcześniejszego startu pyta o cały
    zakres [start, end], a nie tylko o wąską lukę sprzed cache."""
    cache = ParquetCache(tmp_path)
    provider = _CountingProvider()

    fetch_with_cache(provider, cache, "CSPX.L", "1d", date(2024, 1, 10), date(2024, 1, 20))
    assert len(provider.calls) == 1

    df = fetch_with_cache(provider, cache, "CSPX.L", "1d", date(2024, 1, 1), date(2024, 1, 20))

    assert len(provider.calls) == 2
    _, _, missing_start, missing_end = provider.calls[1]
    assert missing_start == date(2024, 1, 1)
    assert missing_end == date(2024, 1, 20)  # pełny zakres, nie tylko luka sprzed cache
    assert df.index.min().date() == date(2024, 1, 1)
    assert df.index.max().date() == date(2024, 1, 20)


# --- blocker: świeca z niedomkniętej sesji nie trafia do cache na stałe ---


def test_drop_todays_incomplete_session_odrzuca_tylko_dzisiejszy_bar_wg_europe_london() -> None:
    idx = pd.DatetimeIndex(["2024-06-10", "2024-06-11", "2024-06-12"], tz="UTC")
    df = pd.DataFrame(
        {"open": [1.0, 2.0, 3.0], "high": [1.0, 2.0, 3.0], "low": [1.0, 2.0, 3.0],
         "close": [1.0, 2.0, 3.0], "volume": [10, 20, 30]},
        index=idx,
    )
    now = datetime(2024, 6, 12, 10, 0, tzinfo=ZoneInfo("Europe/London"))  # "dziś" = 2024-06-12

    result = _drop_todays_incomplete_session(df, now=now)

    assert list(result.index.date) == [date(2024, 6, 10), date(2024, 6, 11)]


def test_fetch_with_cache_odrzuca_swiece_z_dzisiejsza_data_lse(tmp_path) -> None:
    """Zasada dowodu pozytywnego: sesja LSE mogła jeszcze trwać w momencie fetcha -
    dzisiejszy bar nie trafia ani do cache, ani do zwróconego wyniku."""
    cache = ParquetCache(tmp_path)
    today_london = datetime.now(ZoneInfo("Europe/London")).date()
    yesterday = today_london - timedelta(days=1)

    class _TodayIncludingProvider:
        def get_ohlcv(self, symbol: str, timeframe: str, start: date, end: date) -> pd.DataFrame:
            idx = pd.DatetimeIndex(
                [pd.Timestamp(yesterday, tz="UTC"), pd.Timestamp(today_london, tz="UTC")]
            )
            return pd.DataFrame(
                {"open": [1.0, 2.0], "high": [1.0, 2.0], "low": [1.0, 2.0],
                 "close": [1.0, 2.0], "volume": [10, 20]},
                index=idx,
            )

    df = fetch_with_cache(_TodayIncludingProvider(), cache, "X", "1d", yesterday, today_london)

    assert today_london not in df.index.date
    assert yesterday in df.index.date

    cached = cache.load("X", "1d")
    assert today_london not in cached.index.date
    assert yesterday in cached.index.date


# --- guard zapisu: bar z NaN w cenie nigdy nie trafia do cache (dowód negatywny) ---


def test_drop_bars_with_nan_prices_usuwa_bar_z_nan_w_ktorejkolwiek_cenie() -> None:
    idx = pd.DatetimeIndex(["2024-06-10", "2024-06-11", "2024-06-12"], tz="UTC")
    df = pd.DataFrame(
        {"open": [1.0, float("nan"), 3.0], "high": [1.0, 2.0, 3.0], "low": [1.0, 2.0, 3.0],
         "close": [1.0, 2.0, 3.0], "volume": [10, 20, 30]},
        index=idx,
    )

    result = _drop_bars_with_nan_prices(df)

    assert list(result.index.date) == [date(2024, 6, 10), date(2024, 6, 12)]


def test_drop_bars_with_nan_prices_nie_rusza_zdrowego_bara_z_volume_zero() -> None:
    """Regresja obowiązkowa: volume==0 przy poprawnych cenach (normalny rys danych
    ETF UCITS na LSE, obrót OTC) to inna, znana kategoria - guard go nie dotyka."""
    idx = pd.DatetimeIndex(["2024-06-10"], tz="UTC")
    df = pd.DataFrame(
        {"open": [1.0], "high": [1.1], "low": [0.9], "close": [1.0], "volume": [0]}, index=idx
    )

    result = _drop_bars_with_nan_prices(df)

    assert len(result) == 1


def test_fetch_with_cache_bar_z_nan_w_cenie_nie_trafia_do_cache_ani_do_wyniku(tmp_path) -> None:
    """Dowód negatywny, komplementarny do guarda daty: bar z NaN open/high/low/close
    i REALNYM wolumenem (zaobserwowane: 2026-08-03, nie 'dziś') nigdy nie trafia
    ani do pliku cache, ani do zwróconego wyniku - niezależnie od jego daty."""
    cache = ParquetCache(tmp_path)

    class _NanPriceProvider:
        def get_ohlcv(self, symbol: str, timeframe: str, start: date, end: date) -> pd.DataFrame:
            idx = pd.DatetimeIndex(["2024-01-04", "2024-01-05", "2024-01-08"], tz="UTC")
            return pd.DataFrame(
                {
                    "open": [10.0, float("nan"), 12.0],
                    "high": [10.5, float("nan"), 12.5],
                    "low": [9.5, float("nan"), 11.5],
                    "close": [10.2, float("nan"), 12.2],
                    "volume": [100, 500, 300],  # wolumen REALNY na złym barze - to nie non-session
                },
                index=idx,
            )

    df = fetch_with_cache(_NanPriceProvider(), cache, "X", "1d", date(2024, 1, 4), date(2024, 1, 8))

    assert date(2024, 1, 5) not in df.index.date  # bar z NaN zniknął ze zwróconego wyniku
    assert len(df) == 2

    cached = cache.load("X", "1d")
    assert date(2024, 1, 5) not in cached.index.date  # ...i nigdy nie trafił do pliku cache
    assert len(cached) == 2


# --- wpięcie repair_ohlcv: wynik naprawiony, plik cache zostaje surowy ---


def test_fetch_with_cache_zwraca_naprawione_dane_ale_nie_modyfikuje_pliku_cache(tmp_path) -> None:
    cache = ParquetCache(tmp_path)

    class _HighLtLowProvider:
        def get_ohlcv(self, symbol: str, timeframe: str, start: date, end: date) -> pd.DataFrame:
            idx = pd.DatetimeIndex(["2024-01-05"], tz="UTC")
            return pd.DataFrame(
                {"open": [1.0], "high": [1.0], "low": [1.0001], "close": [1.0], "volume": [10]},
                index=idx,
            )

    df = fetch_with_cache(_HighLtLowProvider(), cache, "X", "1d", date(2024, 1, 5), date(2024, 1, 5))

    ts = df.index[0]
    assert df.loc[ts, "high"] >= df.loc[ts, "low"]  # zwrócony wynik naprawiony

    raw_cached = cache.load("X", "1d")
    assert raw_cached.loc[ts, "low"] == pytest.approx(1.0001)  # plik cache nietknięty, surowy


# --- wpięcie drop_nonsession_bars: bar non-session znika z wyniku, cache zostaje surowy ---


def test_fetch_with_cache_usuwa_bar_non_session_ale_nie_modyfikuje_pliku_cache(tmp_path) -> None:
    cache = ParquetCache(tmp_path)

    class _NonSessionProvider:
        def get_ohlcv(self, symbol: str, timeframe: str, start: date, end: date) -> pd.DataFrame:
            idx = pd.DatetimeIndex(["2024-01-04", "2024-01-05", "2024-01-08"], tz="UTC")
            return pd.DataFrame(
                {
                    "open": [10.0, 0.0, 12.0],
                    "high": [10.5, 11.0, 12.5],
                    "low": [9.5, 11.0, 11.5],
                    "close": [10.2, 11.0, 12.2],
                    "volume": [100, 0, 300],
                },
                index=idx,
            )

    df = fetch_with_cache(_NonSessionProvider(), cache, "X", "1d", date(2024, 1, 4), date(2024, 1, 8))

    assert date(2024, 1, 5) not in df.index.date  # bar non-session zniknął ze zwróconego wyniku
    assert len(df) == 2

    raw_cached = cache.load("X", "1d")
    assert date(2024, 1, 5) in raw_cached.index.date  # plik cache nietknięty, surowy (3 bary)
    assert len(raw_cached) == 3


def test_fetch_with_cache_drop_nonsession_idempotentny_na_kolejnym_wywolaniu(tmp_path) -> None:
    """Drugie wywołanie (cache już kompletny, zero zapytań do providera) zwraca
    ten sam wynik bez bara non-session - drop działa spójnie także z samego cache."""
    cache = ParquetCache(tmp_path)

    class _NonSessionProvider:
        def get_ohlcv(self, symbol: str, timeframe: str, start: date, end: date) -> pd.DataFrame:
            idx = pd.DatetimeIndex(["2024-01-04", "2024-01-05"], tz="UTC")
            return pd.DataFrame(
                {"open": [10.0, 0.0], "high": [10.5, 11.0], "low": [9.5, 11.0],
                 "close": [10.2, 11.0], "volume": [100, 0]},
                index=idx,
            )

    df1 = fetch_with_cache(_NonSessionProvider(), cache, "X", "1d", date(2024, 1, 4), date(2024, 1, 5))
    df2 = fetch_with_cache(_NonSessionProvider(), cache, "X", "1d", date(2024, 1, 4), date(2024, 1, 5))

    pd.testing.assert_frame_equal(df1, df2, check_index_type=False, check_freq=False)
    assert len(df2) == 1
