"""Wskaźniki techniczne: czyste, zwektoryzowane funkcje na danych OHLCV.

Kontrakt wspólny dla wszystkich funkcji w tym module:
- wejście wg formatu OHLCV (docs/interfaces.md): close jako pd.Series albo
  pełny df z kolumnami open/high/low/close/volume, DatetimeIndex;
- wyjście indeksowane identycznie jak wejście;
- warm-up (za mało historii na policzenie wartości) = NaN, nigdy wyjątek;
- gdy len(wejście) < period: cały wynik NaN, bez wyjątku.

Implementacje (ciała funkcji) pisze użytkownik - ten moduł zawiera
wyłącznie sygnatury, docstringi i szkielety (raise NotImplementedError).
"""

from __future__ import annotations

import pandas as pd
import numpy as np


def sma(close: pd.Series, period: int) -> pd.Series:
    """Prosta średnia krocząca (Simple Moving Average).

    Wzór: średnia arytmetyczna z ostatnich `period` wartości `close`
    (rolling window).

    Parametry:
        close: seria cen zamknięcia.
        period: długość okna w świecach.

    Zwraca:
        Series indeksowany jak `close`. Pierwsze `period - 1` wartości NaN.
    """
    return close.rolling(period).mean()


def ema(close: pd.Series, period: int) -> pd.Series:
    """Wykładnicza średnia krocząca (Exponential Moving Average).

    Wzór: close.ewm(span=period, adjust=False).mean().

    Parametry:
        close: seria cen zamknięcia.
        period: długość okna; przekłada się na współczynnik wygładzania
            alpha = 2 / (period + 1).

    Zwraca:
        Series indeksowany jak `close`. Pierwsze `period - 1` wartości NaN
        (konwencja warm-up spójna z resztą modułu), dalej wynik ewm.
    """
    result = close.ewm(span=period, adjust=False).mean()
    result.iloc[:period - 1] = np.nan
    return result


def rsi(close: pd.Series, period: int = 14) -> pd.Series:
    """Relative Strength Index, wygładzanie Wildera.

    Wzór: delta = close.diff(); gain = delta tam gdzie dodatnia (reszta 0),
    loss = -delta tam gdzie delta ujemna (reszta 0); avg_gain i avg_loss
    liczone wygładzaniem Wildera bezpośrednio na gain/loss - bez osobnego
    seedowania SMA, czyli gain.ewm(alpha=1/period, adjust=False).mean()
    (analogicznie loss); RSI = 100 * avg_gain / (avg_gain + avg_loss).

    Parametry:
        close: seria cen zamknięcia.
        period: długość okna wygładzania.

    Zwraca:
        Series indeksowany jak `close`, wartości w [0, 100]. Pierwsze
        `period` wartości NaN (potrzeba `period` różnic cen, czyli
        `period + 1` świec).
    """
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1/period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1/period, adjust=False).mean()
    rsi_line = 100 * avg_gain / (avg_gain + avg_loss)
    rsi_line.iloc[:period] = np.nan
    return rsi_line


def macd(
    close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9
) -> pd.DataFrame:
    """Moving Average Convergence Divergence.

    Wzór: macd = ema(close, fast) - ema(close, slow); signal =
    ema(macd, signal) (ta sama konwencja ewm co ema(), liczona na linii
    macd); hist = macd - signal.

    Parametry:
        close: seria cen zamknięcia.
        fast: okres szybkiej EMA.
        slow: okres wolnej EMA.
        signal: okres EMA sygnału.

    Zwraca:
        DataFrame indeksowany jak `close`, kolumny: macd, signal, hist.
        Kolumna macd: NaN przez pierwsze `slow - 1` świec. Kolumny signal
        i hist: dodatkowo NaN przez pierwsze `signal - 1` świec liczone
        od momentu, gdy macd zaczyna być zdefiniowane.
    """
    macd_line = ema(close, fast) - ema(close, slow)
    label = macd_line.first_valid_index()
    if label is not None:
        offset = macd_line.index.get_loc(label)
        bound = max(offset - 1, 0)
        macd_line.iloc[:bound] = np.nan
        signal_line = ema(macd_line, signal)
        signal_line.iloc[offset:offset + signal - 1] = np.nan
        hist_line = macd_line - signal_line
        hist_line.iloc[offset:offset + signal - 1] = np.nan
        return pd.DataFrame({"macd": macd_line, "signal": signal_line, "hist": hist_line})
    else:
        return pd.DataFrame({"macd": macd_line, "signal": macd_line, "hist": macd_line})


def atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Average True Range, wygładzanie Wildera.

    Wzór: true_range = max(high - low, |high - prev_close|,
    |low - prev_close|); dla pierwszej świecy (brak prev_close):
    true_range = high - low. Pierwsza wartość ATR = SMA(true_range,
    period). Kolejne: wygładzanie Wildera, czyli
    atr[i] = (atr[i-1] * (period - 1) + true_range[i]) / period
    (równoważnie: seria true_range z zamaskowanym pierwszym seedem i
    ewm(alpha=1/period, adjust=False) kontynuującym rekurencję od niego).

    Parametry:
        df: DataFrame OHLCV (używane kolumny: high, low, close).
        period: długość okna wygładzania.

    Zwraca:
        Series indeksowany jak `df`, wartości >= 0. Pierwsze `period - 1`
        wartości NaN. Uwaga: len(df) < period musi też zwrócić samo NaN,
        bez wyjątku (żadnego indeksowania poza zakres serii).
    """
    true_range = pd.concat(
        [
            df["high"] - df["low"],
            abs(df["high"] - df["close"].shift(1)),
            abs(df["low"] - df["close"].shift(1)),
        ],
        axis=1,
    ).max(axis=1)
    if len(df) < period:
        return pd.Series(np.nan, index=df.index)

    rolling_means = true_range.rolling(period).mean()
    true_range.iloc[period - 1] = rolling_means.iloc[period - 1]
    true_range.iloc[:period - 1] = np.nan
    return true_range.ewm(alpha=1/period, adjust=False).mean()


def adx(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Average Directional Index, wygładzanie Wildera.

    Wzór: +DM = high - high.shift(1) tam gdzie to dodatnie i większe niż
    -DM, inaczej 0; -DM = low.shift(1) - low tam gdzie to dodatnie i
    większe niż +DM, inaczej 0. +DM i -DM wygładzone Wilderem bezpośrednio
    (ewm(alpha=1/period, adjust=False), bez seedowania SMA - ta sama
    konwencja co w rsi()). +DI = 100 * wygładzone(+DM) / atr(df, period);
    -DI analogicznie (atr() jak wyżej, z seedowaniem SMA). DX =
    100 * |+DI - -DI| / (+DI + -DI). ADX = DX wygładzone Wilderem
    (ewm(alpha=1/period, adjust=False), bez seedowania SMA).

    Parametry:
        df: DataFrame OHLCV (używane kolumny: high, low, close).
        period: długość okna wygładzania.

    Zwraca:
        Series indeksowany jak `df`, wartości w [0, 100]. Warm-up (NaN)
        obejmuje w przybliżeniu pierwsze `period` świec (złożenie atr()
        i podwójnego wygładzania Wildera). Dla len(df) < period: cała
        seria NaN, bez wyjątku.
    """
    up_move = df["high"] - df["high"].shift(1)
    down_move = df["low"].shift(1) - df["low"]

    DM_plus = up_move.where((up_move > down_move) & (up_move > 0), 0)
    DM_minus = down_move.where((down_move > up_move) & (down_move > 0), 0)

    smoothed_DMplus = DM_plus.ewm(alpha=1/period, adjust=False).mean()
    smoothed_DMminus = DM_minus.ewm(alpha=1/period, adjust=False).mean()

    atr_line = atr(df, period)
    DI_plus = 100 * smoothed_DMplus / atr_line
    DI_minus = 100 * smoothed_DMminus / atr_line

    DX = 100 * abs(DI_plus - DI_minus) / (DI_plus + DI_minus)

    return DX.ewm(alpha=1/period, adjust=False).mean()


def bollinger(close: pd.Series, period: int = 20, k: float = 2.0) -> pd.DataFrame:
    """Wstęgi Bollingera.

    Wzór: mid = SMA(close, period); std = close.rolling(period).std()
    (odchylenie próbkowe, ddof=1 - domyślne w pandas, nie population);
    lower = mid - k * std; upper = mid + k * std.

    Parametry:
        close: seria cen zamknięcia.
        period: długość okna SMA/odchylenia.
        k: mnożnik odchylenia standardowego (symetryczny dla obu pasm).

    Zwraca:
        DataFrame indeksowany jak `close`, kolumny: lower, mid, upper
        (lower <= mid <= upper wszędzie poza NaN). Pierwsze `period - 1`
        wartości NaN.
    """
    mid = sma(close, period)
    std = close.rolling(period).std()
    lower = mid - k*std
    upper = mid + k*std
    return pd.DataFrame({"lower": lower, "mid": mid, "upper": upper})
