"""Testy wskaźników: zgodność z pandas-ta, właściwości, brak look-ahead, brzegi.

Cały ten plik jest oczekiwanie CZERWONY, dopóki indicators/core.py ma tylko
szkielety (raise NotImplementedError) - implementacje pisze użytkownik.

Dane: CSPX.L z cache (Etap 1), od świecy 600 (~2013-01), bo wcześniejsza
historia to okres tuż po debiucie ETF-u z wieloma dniami zero-volume/bez
zmiany ceny (patrz też data/validation.py i notatki z Etapu 1) - to psuje
zbieżność rekurencji Wildera (avg_gain+avg_loss bliskie 0 -> RSI szarpie,
SMA-seed ATR liczona z samych zer) i test zgodności byłby fałszywie czerwony
nawet dla poprawnej implementacji. Od świecy 600 handel jest już płynny.
"""

from pathlib import Path

import pandas as pd
import pandas_ta as ta
import pytest

from indicators import core

_CACHE_PATH = Path(__file__).resolve().parent.parent / "data" / "cache" / "CSPX.L_1d.parquet"
_WARMUP_ROWS = 600

_OHLCV = pd.read_parquet(_CACHE_PATH).iloc[_WARMUP_ROWS:]
_CLOSE = _OHLCV["close"]

_TOL = 1e-6
_PREFIX_ROW = 250


def _tail_diff(ours: pd.Series, expected: pd.Series, from_row: int) -> pd.Series:
    """Różnica bezwzględna dwóch serii od pozycji `from_row` do końca."""
    return (ours.iloc[from_row:] - expected.iloc[from_row:]).abs()


# --- a) zgodność z pandas-ta (|diff| < 1e-6, od świecy 5*period) ---


def test_sma_zgodnosc_z_pandas_ta() -> None:
    period = 20
    ours = core.sma(_CLOSE, period)
    expected = ta.sma(_CLOSE, length=period)

    assert (_tail_diff(ours, expected, 5 * period) < _TOL).all()


def test_ema_zgodnosc_z_pandas_ta() -> None:
    period = 20
    ours = core.ema(_CLOSE, period)
    # presma=False: pandas-ta domyślnie seeduje EMA SMA-ą (jak TA-Lib), co
    # nie jest tym samym co "czysty" ewm(adjust=False) z naszego kontraktu -
    # obie wersje zbiegają do siebie, ale wolniej niż w oknie 5*period.
    # presma=False wymusza dokładnie ewm(span=period, adjust=False).
    expected = ta.ema(_CLOSE, length=period, presma=False)

    assert (_tail_diff(ours, expected, 5 * period) < _TOL).all()


def test_rsi_zgodnosc_z_pandas_ta() -> None:
    period = 14
    ours = core.rsi(_CLOSE, period=period)
    # mamode="rma" to Wilder w pandas-ta (już domyślne dla rsi, ustawione
    # jawnie zgodnie z konwencją projektu); talib=False wymusza implementację
    # pandas-ta niezależnie od tego, czy pakiet TA-Lib jest zainstalowany.
    expected = ta.rsi(_CLOSE, length=period, mamode="rma", talib=False)

    assert (_tail_diff(ours, expected, 5 * period) < _TOL).all()


def test_macd_zgodnosc_z_pandas_ta() -> None:
    fast, slow, signal = 12, 26, 9
    ours = core.macd(_CLOSE, fast=fast, slow=slow, signal=signal)

    # ta.macd() zawsze seeduje wewnętrzne EMA SMA-ą (presma) i nie da się
    # tego wyłączyć przez publiczne API - budujemy oczekiwany wynik ręcznie
    # z ta.ema(presma=False), żeby porównanie było spójne z konwencją ema().
    fast_ema = ta.ema(_CLOSE, length=fast, presma=False)
    slow_ema = ta.ema(_CLOSE, length=slow, presma=False)
    macd_line = fast_ema - slow_ema
    signal_line = ta.ema(macd_line, length=signal, presma=False)
    hist_line = macd_line - signal_line

    row = 5 * slow
    assert (_tail_diff(ours["macd"], macd_line, row) < _TOL).all()
    assert (_tail_diff(ours["signal"], signal_line, row) < _TOL).all()
    assert (_tail_diff(ours["hist"], hist_line, row) < _TOL).all()


def test_atr_zgodnosc_z_pandas_ta() -> None:
    period = 14
    ours = core.atr(_OHLCV, period=period)
    expected = ta.atr(
        _OHLCV["high"], _OHLCV["low"], _OHLCV["close"],
        length=period, mamode="rma", talib=False,
    )

    assert (_tail_diff(ours, expected, 5 * period) < _TOL).all()


def test_adx_zgodnosc_z_pandas_ta() -> None:
    period = 14
    ours = core.adx(_OHLCV, period=period)
    expected = ta.adx(
        _OHLCV["high"], _OHLCV["low"], _OHLCV["close"],
        length=period, mamode="rma", talib=False,
    )[f"ADX_{period}"]

    # ta.adx() wewnętrznie liczy pomocnicze ATR z prenan=True (inaczej niż
    # samodzielne ta.atr(), które ma prenan=False domyślnie) - to przesuwa
    # seed rekurencji o jeden wiersz i różnica dogania się do <1e-6 dopiero
    # dużo później niż przy pozostałych wskaźnikach (zweryfikowane: rząd
    # 20*period, nie 5*period). Zgodna z docstringiem implementacja (własne
    # atr(), bez odtwarzania tego wewnętrznego niuansu pandas-ta) i tak
    # zbiega - potrzebuje tylko szerszego okna.
    assert (_tail_diff(ours, expected, 25 * period) < _TOL).all()


def test_bollinger_zgodnosc_z_pandas_ta() -> None:
    period = 20
    k = 2.0
    ours = core.bollinger(_CLOSE, period=period, k=k)
    # ddof nieustawiony jawnie: pandas-ta wtedy też używa ddof=1 (tak jak
    # domyślne close.rolling(period).std() w pandas) - zgodne bez zmian.
    expected = ta.bbands(_CLOSE, length=period, lower_std=k, upper_std=k)
    suffix = f"_{period}_{k}_{k}"

    row = 5 * period
    assert (_tail_diff(ours["lower"], expected[f"BBL{suffix}"], row) < _TOL).all()
    assert (_tail_diff(ours["mid"], expected[f"BBM{suffix}"], row) < _TOL).all()
    assert (_tail_diff(ours["upper"], expected[f"BBU{suffix}"], row) < _TOL).all()


# --- b) właściwości ---


def test_rsi_wartosci_w_zakresie_0_100() -> None:
    valid = core.rsi(_CLOSE, period=14).dropna()
    # tolerancja na szum zmiennoprzecinkowy dokładnie na granicy (100.0)
    assert valid.between(-1e-9, 100 + 1e-9).all()


def test_adx_wartosci_w_zakresie_0_100() -> None:
    valid = core.adx(_OHLCV, period=14).dropna()
    assert valid.between(-1e-9, 100 + 1e-9).all()


def test_atr_wartosci_nieujemne() -> None:
    valid = core.atr(_OHLCV, period=14).dropna()
    assert (valid >= 0).all()


def test_bollinger_kolejnosc_pasm_lower_mid_upper() -> None:
    bb = core.bollinger(_CLOSE, period=20, k=2.0).dropna()
    assert (bb["lower"] <= bb["mid"]).all()
    assert (bb["mid"] <= bb["upper"]).all()


def test_macd_histogram_rowny_macd_minus_signal() -> None:
    m = core.macd(_CLOSE, fast=12, slow=26, signal=9).dropna()
    assert ((m["hist"] - (m["macd"] - m["signal"])).abs() < 1e-9).all()


# --- c) test prefiksowy (look-ahead): wartość na świecy N liczona na
# danych do N włącznie == wartość w pozycji N na pełnym df (atol 1e-9) ---


def test_sma_brak_look_ahead() -> None:
    period = 20
    full = core.sma(_CLOSE, period)
    prefix = core.sma(_CLOSE.iloc[: _PREFIX_ROW + 1], period)

    assert prefix.iloc[-1] == pytest.approx(full.iloc[_PREFIX_ROW], abs=1e-9)


def test_ema_brak_look_ahead() -> None:
    period = 20
    full = core.ema(_CLOSE, period)
    prefix = core.ema(_CLOSE.iloc[: _PREFIX_ROW + 1], period)

    assert prefix.iloc[-1] == pytest.approx(full.iloc[_PREFIX_ROW], abs=1e-9)


def test_rsi_brak_look_ahead() -> None:
    period = 14
    full = core.rsi(_CLOSE, period=period)
    prefix = core.rsi(_CLOSE.iloc[: _PREFIX_ROW + 1], period=period)

    assert prefix.iloc[-1] == pytest.approx(full.iloc[_PREFIX_ROW], abs=1e-9)


def test_macd_brak_look_ahead() -> None:
    fast, slow, signal = 12, 26, 9
    full = core.macd(_CLOSE, fast=fast, slow=slow, signal=signal)
    prefix = core.macd(_CLOSE.iloc[: _PREFIX_ROW + 1], fast=fast, slow=slow, signal=signal)

    for col in ("macd", "signal", "hist"):
        assert prefix[col].iloc[-1] == pytest.approx(full[col].iloc[_PREFIX_ROW], abs=1e-9)


def test_atr_brak_look_ahead() -> None:
    period = 14
    full = core.atr(_OHLCV, period=period)
    prefix = core.atr(_OHLCV.iloc[: _PREFIX_ROW + 1], period=period)

    assert prefix.iloc[-1] == pytest.approx(full.iloc[_PREFIX_ROW], abs=1e-9)


def test_adx_brak_look_ahead() -> None:
    period = 14
    full = core.adx(_OHLCV, period=period)
    prefix = core.adx(_OHLCV.iloc[: _PREFIX_ROW + 1], period=period)

    assert prefix.iloc[-1] == pytest.approx(full.iloc[_PREFIX_ROW], abs=1e-9)


def test_bollinger_brak_look_ahead() -> None:
    period, k = 20, 2.0
    full = core.bollinger(_CLOSE, period=period, k=k)
    prefix = core.bollinger(_CLOSE.iloc[: _PREFIX_ROW + 1], period=period, k=k)

    for col in ("lower", "mid", "upper"):
        assert prefix[col].iloc[-1] == pytest.approx(full[col].iloc[_PREFIX_ROW], abs=1e-9)


# --- d) brzegi: seria krótsza niż period -> same NaN, bez wyjątków ---


def test_sma_krotsza_seria_niz_period_daje_same_nan() -> None:
    period = 20
    short_close = _CLOSE.iloc[: period - 1]
    result = core.sma(short_close, period)

    assert len(result) == len(short_close)
    assert result.isna().all()


def test_ema_krotsza_seria_niz_period_daje_same_nan() -> None:
    period = 20
    short_close = _CLOSE.iloc[: period - 1]
    result = core.ema(short_close, period)

    assert len(result) == len(short_close)
    assert result.isna().all()


def test_rsi_krotsza_seria_niz_period_daje_same_nan() -> None:
    period = 14
    short_close = _CLOSE.iloc[: period - 1]
    result = core.rsi(short_close, period=period)

    assert len(result) == len(short_close)
    assert result.isna().all()


def test_macd_krotsza_seria_niz_slow_daje_same_nan() -> None:
    fast, slow, signal = 12, 26, 9
    short_close = _CLOSE.iloc[: slow - 1]
    result = core.macd(short_close, fast=fast, slow=slow, signal=signal)

    assert len(result) == len(short_close)
    assert result.isna().all().all()


def test_atr_krotsza_seria_niz_period_daje_same_nan() -> None:
    period = 14
    short_df = _OHLCV.iloc[: period - 1]
    result = core.atr(short_df, period=period)

    assert len(result) == len(short_df)
    assert result.isna().all()


def test_adx_krotsza_seria_niz_period_daje_same_nan() -> None:
    period = 14
    short_df = _OHLCV.iloc[: period - 1]
    result = core.adx(short_df, period=period)

    assert len(result) == len(short_df)
    assert result.isna().all()


def test_bollinger_krotsza_seria_niz_period_daje_same_nan() -> None:
    period = 20
    short_close = _CLOSE.iloc[: period - 1]
    result = core.bollinger(short_close, period=period, k=2.0)

    assert len(result) == len(short_close)
    assert result.isna().all().all()


# --- regresja: skrajne parametry macd() (fast=slow=1) ---


def test_macd_skrajne_parametry_fast_slow_1_nie_zeruje_calej_serii() -> None:
    """Regresja: gdy macd_line jest zdefiniowana od pierwszej świecy (offset=0,
    np. fast=slow=1), maskowanie warm-upu nie może zjechać w ujemne indeksowanie
    (iloc[:-1] zamiast iloc[:0]) i skasować prawie całego wyniku do NaN."""
    fast = slow = signal = 1
    result = core.macd(_CLOSE.iloc[:100], fast=fast, slow=slow, signal=signal)

    assert result.isna().sum().sum() == 0
    assert (result.abs() < 1e-9).all().all()
