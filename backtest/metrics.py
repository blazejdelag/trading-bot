"""Metryki wydajności backtestu: czyste funkcje, niezależne od silnika.

Kontrakt wspólny dla wszystkich funkcji w tym module:
- `equity`: pd.Series, DatetimeIndex, wartości kapitału (> 0), posortowana rosnąco
  po indeksie.
- `trades`: pd.DataFrame z kolumnami symbol, entry_date, exit_date, entry_price,
  exit_price, qty, pnl - jeden wiersz na ZAMKNIĘTĄ transakcję; może być pusty
  (0 wierszy), nigdy None.
- gdy wynik jest statystycznie niezdefiniowany (pusta lista transakcji, zerowa
  wariancja, dzielenie przez zero straty/drawdown) - zwraca `float("nan")`,
  nigdy wyjątku.
- `periods_per_year`: liczba sesji/rok, PARAMETR (nigdy nie hardcoduj 252) -
  domyślnie 252 (dane dzienne, zgodnie z timeframe="1d" z config/settings.yaml).

Implementacje (ciała funkcji) pisze użytkownik - ten moduł zawiera wyłącznie
sygnatury, docstringi i szkielety (raise NotImplementedError).
"""

from __future__ import annotations

from typing import NamedTuple

import pandas as pd


class MaxDrawdown(NamedTuple):
    """Wynik max_drawdown(): wartość + daty szczytu i dołka."""

    value: float
    peak_date: pd.Timestamp
    trough_date: pd.Timestamp


def sharpe(equity: pd.Series, periods_per_year: int = 252, rf: float = 0.0) -> float:
    """Roczny wskaźnik Sharpe'a liczony ze zwrotów okresowych equity.

    Wzór: returns = equity.pct_change().dropna(); rf_per_period = rf /
    periods_per_year; sharpe = (mean(returns) - rf_per_period) /
    std(returns) * sqrt(periods_per_year). std liczone z ddof=1 (próbkowe,
    domyślne w pandas).

    Parametry:
        equity: krzywa kapitału.
        periods_per_year: liczba sesji/rok (252 dla danych dziennych).
        rf: ROCZNA stopa wolna od ryzyka (np. 0.02 = 2%), domyślnie 0.0.

    Zwraca:
        float. Gdy len(equity) < 2 lub std(returns) == 0 (stała equity):
        NaN, nie wyjątek.
    """
    raise NotImplementedError


def sortino(equity: pd.Series, periods_per_year: int = 252, rf: float = 0.0) -> float:
    """Roczny wskaźnik Sortino - jak sharpe(), ale tylko ryzyko spadków w mianowniku.

    Wzór: returns = equity.pct_change().dropna(); rf_per_period = rf /
    periods_per_year; downside = returns.clip(upper=0) (dodatnie zwroty
    zamienione na 0, ujemne bez zmian); downside_deviation =
    sqrt(mean(downside**2)) (średnia po WSZYSTKICH okresach, nie tylko
    ujemnych); sortino = (mean(returns) - rf_per_period) /
    downside_deviation * sqrt(periods_per_year).

    Parametry:
        equity: krzywa kapitału.
        periods_per_year: liczba sesji/rok (252 dla danych dziennych).
        rf: ROCZNA stopa wolna od ryzyka (np. 0.02 = 2%), domyślnie 0.0.

    Zwraca:
        float. Gdy len(equity) < 2 lub downside_deviation == 0 (brak
        ujemnych zwrotów albo stała equity): NaN, nie wyjątek.
    """
    raise NotImplementedError


def max_drawdown(equity: pd.Series) -> MaxDrawdown:
    """Maksymalne obsunięcie kapitału - wartość oraz daty szczytu i dołka.

    Wzór: running_max = equity.cummax(); drawdown = (equity - running_max)
    / running_max (wartości <= 0); value = drawdown.min(); trough_date =
    indeks wiersza, w którym drawdown osiąga minimum; peak_date = ostatnia
    data PRZED (włącznie) trough_date, w której equity == running_max w tym
    punkcie (czyli szczyt, z którego zaczęło się to konkretne obsunięcie).

    Parametry:
        equity: krzywa kapitału.

    Zwraca:
        MaxDrawdown(value, peak_date, trough_date). value <= 0 zawsze
        (0.0 = equity nigdy nie spadła poniżej dotychczasowego szczytu).
        Gdy len(equity) < 2: value = 0.0, obie daty = equity.index[0]
        (lub jedyny dostępny indeks) - nie wyjątek.
    """
    raise NotImplementedError


def calmar(equity: pd.Series, periods_per_year: int = 252) -> float:
    """Wskaźnik Calmar: CAGR / |maksymalne obsunięcie|.

    Wzór: calmar = cagr(equity, periods_per_year) / abs(max_drawdown(equity).value).

    Parametry:
        equity: krzywa kapitału.
        periods_per_year: liczba sesji/rok (252 dla danych dziennych).

    Zwraca:
        float. Gdy max_drawdown == 0 (equity nigdy nie spadła) lub cagr()
        zwraca NaN: NaN, nie wyjątek (dzielenie przez zero).
    """
    raise NotImplementedError


def profit_factor(trades: pd.DataFrame) -> float:
    """Suma zysków / suma strat (w wartości bezwzględnej).

    Wzór: gross_profit = suma trades['pnl'] tam gdzie pnl > 0; gross_loss =
    |suma trades['pnl'] tam gdzie pnl < 0|; profit_factor = gross_profit /
    gross_loss.

    Parametry:
        trades: lista transakcji (patrz kontrakt modułu), może być pusta.

    Zwraca:
        float. Gdy trades puste lub (gross_profit == 0 i gross_loss == 0):
        NaN. Gdy gross_loss == 0 i gross_profit > 0 (same zyski, zero
        strat): inf. W pozostałych przypadkach zwykły iloraz, nie wyjątek.
    """
    raise NotImplementedError


def expectancy(trades: pd.DataFrame) -> float:
    """Średni zysk/strata na transakcję.

    Wzór: expectancy = mean(trades['pnl']) - średnia arytmetyczna kolumny
    pnl po wszystkich transakcjach (te same jednostki co pnl, zwykle
    waluta konta - NIE procent).

    Parametry:
        trades: lista transakcji (patrz kontrakt modułu), może być pusta.

    Zwraca:
        float. Gdy trades puste: NaN, nie wyjątek.
    """
    raise NotImplementedError


def total_return(equity: pd.Series) -> float:
    """Całkowita stopa zwrotu od pierwszej do ostatniej wartości equity.

    Wzór: total_return = equity.iloc[-1] / equity.iloc[0] - 1.

    Parametry:
        equity: krzywa kapitału.

    Zwraca:
        float (ułamek, np. 0.25 = +25%). Gdy len(equity) < 2: NaN, nie
        wyjątek.
    """
    raise NotImplementedError


def cagr(equity: pd.Series, periods_per_year: int = 252) -> float:
    """Compound Annual Growth Rate - roczna stopa wzrostu equity.

    Wzór: n_periods = len(equity) - 1; years = n_periods / periods_per_year;
    cagr = (equity.iloc[-1] / equity.iloc[0]) ** (1 / years) - 1.

    Parametry:
        equity: krzywa kapitału.
        periods_per_year: liczba sesji/rok (252 dla danych dziennych).

    Zwraca:
        float (ułamek, np. 0.10 = +10%/rok). Gdy len(equity) < 2 (years == 0):
        NaN, nie wyjątek.
    """
    raise NotImplementedError


def num_trades(trades: pd.DataFrame) -> int:
    """Liczba zamkniętych transakcji.

    Wzór: len(trades).

    Parametry:
        trades: lista transakcji (patrz kontrakt modułu), może być pusta.

    Zwraca:
        int >= 0. Dla pustego trades: 0.
    """
    raise NotImplementedError


def buy_and_hold_equity(df: pd.DataFrame, capital: float) -> pd.Series:
    """Krzywa equity strategii kup-i-trzymaj (benchmark), bez kosztów transakcyjnych.

    Wzór: shares = capital / df['close'].iloc[0]; equity = shares * df['close'].
    Celowo bez prowizji/spreadu/poślizgu - to czysty punkt odniesienia do
    porównań, nie symulacja realnego wykonania (tym zajmuje się backtest/engine.py).

    Parametry:
        df: OHLCV (używana wyłącznie kolumna close), DatetimeIndex.
        capital: kapitał startowy.

    Zwraca:
        Series indeksowany jak `df`, equity.iloc[0] == capital dokładnie.
    """
    raise NotImplementedError
