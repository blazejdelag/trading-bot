"""Testy backtest/metrics.py: brzegi (definiowalne z góry) + wartości TODO(user).

Cały ten plik jest oczekiwanie CZERWONY (poza testami @pytest.mark.skip), dopóki
backtest/metrics.py ma tylko szkielety (raise NotImplementedError) -
implementacje pisze użytkownik.

Dwie kategorie testów:
- brzegowe (puste transakcje, same straty, stała equity): oczekiwana wartość
  wynika wprost z KONWENCJI opisanej w docstringach metrics.py (NaN/0/inf dla
  przypadków niezdefiniowanych), więc jest wpisana wprost, bez TODO.
- "normalny przypadek": oczekiwana wartość wymaga przeliczenia wzoru na
  konkretnych liczbach - zostawiona jako TODO(user), test @pytest.mark.skip
  do czasu ręcznego przeliczenia.
"""

import math

import pandas as pd
import pytest

from backtest import metrics

_EQUITY_DATES = pd.date_range("2024-01-01", periods=8, freq="D")
_EQUITY = pd.Series([100.0, 105.0, 95.0, 90.0, 100.0, 115.0, 108.0, 120.0], index=_EQUITY_DATES)

_TRADES = pd.DataFrame(
    {
        "symbol": ["A", "A", "B", "B"],
        "entry_date": pd.to_datetime(["2024-01-01", "2024-02-01", "2024-01-15", "2024-02-15"]),
        "exit_date": pd.to_datetime(["2024-01-10", "2024-02-10", "2024-01-20", "2024-02-20"]),
        "entry_price": [100.0, 100.0, 50.0, 50.0],
        "exit_price": [110.0, 95.0, 55.0, 45.0],
        "qty": [10.0, 10.0, 20.0, 20.0],
        "pnl": [100.0, -50.0, 100.0, -100.0],
    }
)

_EMPTY_TRADES = pd.DataFrame(columns=["symbol", "entry_date", "exit_date", "entry_price", "exit_price", "qty", "pnl"])

_ALL_LOSSES_TRADES = pd.DataFrame(
    {
        "symbol": ["A", "A"],
        "entry_date": pd.to_datetime(["2024-01-01", "2024-02-01"]),
        "exit_date": pd.to_datetime(["2024-01-10", "2024-02-10"]),
        "entry_price": [100.0, 100.0],
        "exit_price": [90.0, 80.0],
        "qty": [10.0, 10.0],
        "pnl": [-100.0, -200.0],
    }
)

_ALL_WINS_TRADES = pd.DataFrame(
    {
        "symbol": ["A", "A"],
        "entry_date": pd.to_datetime(["2024-01-01", "2024-02-01"]),
        "exit_date": pd.to_datetime(["2024-01-10", "2024-02-10"]),
        "entry_price": [100.0, 100.0],
        "exit_price": [110.0, 120.0],
        "qty": [10.0, 10.0],
        "pnl": [100.0, 200.0],
    }
)

_CONST_EQUITY = pd.Series([100.0] * 6, index=pd.date_range("2024-01-01", periods=6, freq="D"))


# --- brzegi: puste transakcje ---


def test_profit_factor_puste_transakcje_daje_nan() -> None:
    assert math.isnan(metrics.profit_factor(_EMPTY_TRADES))


def test_expectancy_puste_transakcje_daje_nan() -> None:
    assert math.isnan(metrics.expectancy(_EMPTY_TRADES))


def test_num_trades_puste_transakcje_daje_zero() -> None:
    assert metrics.num_trades(_EMPTY_TRADES) == 0


# --- brzegi: same straty / same zyski ---


def test_profit_factor_same_straty_daje_zero() -> None:
    assert metrics.profit_factor(_ALL_LOSSES_TRADES) == pytest.approx(0.0)


def test_profit_factor_same_zyski_daje_inf() -> None:
    assert metrics.profit_factor(_ALL_WINS_TRADES) == float("inf")


def test_expectancy_same_straty_jest_ujemna() -> None:
    # (-100 + -200) / 2 = -150.0
    assert metrics.expectancy(_ALL_LOSSES_TRADES) == pytest.approx(-150.0)


def test_num_trades_liczy_wiersze() -> None:
    assert metrics.num_trades(_TRADES) == 4


# --- brzegi: stała equity (zerowa wariancja) ---


def test_sharpe_stala_equity_daje_nan() -> None:
    assert math.isnan(metrics.sharpe(_CONST_EQUITY))


def test_sortino_stala_equity_daje_nan() -> None:
    assert math.isnan(metrics.sortino(_CONST_EQUITY))


def test_max_drawdown_stala_equity_wartosc_zero() -> None:
    result = metrics.max_drawdown(_CONST_EQUITY)
    assert result.value == pytest.approx(0.0)


def test_calmar_stala_equity_daje_nan() -> None:
    assert math.isnan(metrics.calmar(_CONST_EQUITY))


def test_total_return_zbyt_krotka_equity_daje_nan() -> None:
    assert math.isnan(metrics.total_return(_CONST_EQUITY.iloc[:1]))


def test_cagr_zbyt_krotka_equity_daje_nan() -> None:
    assert math.isnan(metrics.cagr(_CONST_EQUITY.iloc[:1]))


# --- brzegi: pusta equity - ValueError, nie NaN (patrz kontrakt modułu:
# silnik zawsze startuje z init_cash, pusta equity to błąd wyżej) ---

_EMPTY_EQUITY = pd.Series([], index=pd.DatetimeIndex([]), dtype=float)


def test_sharpe_pusta_equity_podnosi_value_error() -> None:
    with pytest.raises(ValueError):
        metrics.sharpe(_EMPTY_EQUITY)


def test_sortino_pusta_equity_podnosi_value_error() -> None:
    with pytest.raises(ValueError):
        metrics.sortino(_EMPTY_EQUITY)


def test_max_drawdown_pusta_equity_podnosi_value_error() -> None:
    with pytest.raises(ValueError):
        metrics.max_drawdown(_EMPTY_EQUITY)


def test_calmar_pusta_equity_propaguje_value_error_z_max_drawdown() -> None:
    with pytest.raises(ValueError):
        metrics.calmar(_EMPTY_EQUITY)


def test_total_return_pusta_equity_podnosi_value_error() -> None:
    with pytest.raises(ValueError):
        metrics.total_return(_EMPTY_EQUITY)


def test_cagr_pusta_equity_podnosi_value_error() -> None:
    with pytest.raises(ValueError):
        metrics.cagr(_EMPTY_EQUITY)


# --- max_drawdown: kształt (bez TODO - geometria jest jednoznaczna z danych) ---


def test_max_drawdown_lokalizuje_szczyt_i_dolek() -> None:
    result = metrics.max_drawdown(_EQUITY)

    assert result.peak_date == _EQUITY_DATES[1]  # 105.0, 2024-01-02
    assert result.trough_date == _EQUITY_DATES[3]  # 90.0, 2024-01-04
    assert result.value < 0


# --- buy_and_hold_equity: arytmetyka bezpośrednia, bez TODO ---


def test_buy_and_hold_equity_wartosci_dokladne() -> None:
    df = pd.DataFrame(
        {"close": [100.0, 110.0, 90.0, 120.0]},
        index=pd.date_range("2024-01-01", periods=4, freq="D"),
    )

    result = metrics.buy_and_hold_equity(df, capital=10_000.0)

    expected = pd.Series([10_000.0, 11_000.0, 9_000.0, 12_000.0], index=df.index)
    pd.testing.assert_series_equal(result, expected, check_names=False)


def test_buy_and_hold_equity_pierwsza_wartosc_rowna_kapitalowi() -> None:
    df = pd.DataFrame(
        {"close": [253.7, 260.1, 248.9]},
        index=pd.date_range("2024-01-01", periods=3, freq="D"),
    )

    result = metrics.buy_and_hold_equity(df, capital=50_000.0)

    assert result.iloc[0] == pytest.approx(50_000.0)


# --- TODO(user): wartości do ręcznego przeliczenia ---
# Dane wejściowe: _EQUITY (sharpe/sortino/calmar/total_return/cagr) i _TRADES
# (profit_factor/expectancy) zdefiniowane na górze pliku.


@pytest.mark.skip(reason="czeka na ręczne wartości użytkownika")
def test_sharpe_wartosc_oczekiwana() -> None:
    expected = None  # TODO(user): policz ręcznie z _EQUITY, periods_per_year=252, rf=0.0
    assert metrics.sharpe(_EQUITY, periods_per_year=252, rf=0.0) == pytest.approx(expected)


@pytest.mark.skip(reason="czeka na ręczne wartości użytkownika")
def test_sortino_wartosc_oczekiwana() -> None:
    expected = None  # TODO(user): policz ręcznie z _EQUITY, periods_per_year=252, rf=0.0
    assert metrics.sortino(_EQUITY, periods_per_year=252, rf=0.0) == pytest.approx(expected)


@pytest.mark.skip(reason="czeka na ręczne wartości użytkownika")
def test_max_drawdown_wartosc_oczekiwana() -> None:
    expected_value = None  # TODO(user): policz ręcznie z _EQUITY (peak=105 @ 01-02, trough=90 @ 01-04)
    result = metrics.max_drawdown(_EQUITY)
    assert result.value == pytest.approx(expected_value)


@pytest.mark.skip(reason="czeka na ręczne wartości użytkownika")
def test_calmar_wartosc_oczekiwana() -> None:
    expected = None  # TODO(user): policz ręcznie z _EQUITY, periods_per_year=252
    assert metrics.calmar(_EQUITY, periods_per_year=252) == pytest.approx(expected)


@pytest.mark.skip(reason="czeka na ręczne wartości użytkownika")
def test_total_return_wartosc_oczekiwana() -> None:
    expected = None  # TODO(user): policz ręcznie z _EQUITY (120.0/100.0 - 1)
    assert metrics.total_return(_EQUITY) == pytest.approx(expected)


@pytest.mark.skip(reason="czeka na ręczne wartości użytkownika")
def test_cagr_wartosc_oczekiwana() -> None:
    expected = None  # TODO(user): policz ręcznie z _EQUITY, periods_per_year=252
    assert metrics.cagr(_EQUITY, periods_per_year=252) == pytest.approx(expected)


@pytest.mark.skip(reason="czeka na ręczne wartości użytkownika")
def test_profit_factor_wartosc_oczekiwana() -> None:
    expected = None  # TODO(user): policz ręcznie z _TRADES (gross_profit=200, gross_loss=150)
    assert metrics.profit_factor(_TRADES) == pytest.approx(expected)


@pytest.mark.skip(reason="czeka na ręczne wartości użytkownika")
def test_expectancy_wartosc_oczekiwana() -> None:
    expected = None  # TODO(user): policz ręcznie z _TRADES (suma pnl / 4)
    assert metrics.expectancy(_TRADES) == pytest.approx(expected)
