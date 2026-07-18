"""Testy strategii trend (EMA cross + filtr ADX).

Cały plik jest oczekiwanie CZERWONY, dopóki compute_signals() ma tylko
szkielet (raise NotImplementedError) - logikę sygnałów pisze użytkownik.
Testy zweryfikowano end-to-end tymczasową implementacją referencyjną
(podmienioną i wycofaną) - patrz status.md.

Obowiązkowe testy z zadania:
- prefiksowy look-ahead: sygnały na prefiksie danych == sygnały na pełnej
  historii we wspólnym zakresie (sygnał na N liczony wyłącznie z danych <= N);
- pułapka .shift() na boolach: entries/exits muszą mieć dtype bool (nie object -
  inaczej numba w silniku wywala TypingError).

Dane: CSPX.L / IWDA.L z cache (Etap 1), od świecy 600 (~2013) - jak w
tests/test_indicators.py, gdzie płynny handel zaczyna się dopiero po debiucie.
"""

from pathlib import Path

import pandas as pd
import pytest

from indicators import core
from strategies.trend import TrendSignals, TrendStrategy

_CACHE_DIR = Path(__file__).resolve().parent.parent / "data" / "cache"
_WARMUP_ROWS = 600


def _load(symbol: str) -> pd.DataFrame:
    return pd.read_parquet(_CACHE_DIR / f"{symbol}_1d.parquet").iloc[_WARMUP_ROWS:]


_CSPX = _load("CSPX.L")
_IWDA = _load("IWDA.L")

# Parametry podręcznikowe (jak w runnerze); niżej celowo zmieniane, by złapać hardcode.
_FAST, _SLOW, _ADX_P, _ADX_T = 50, 200, 14, 25.0


def _strategy(fast: int = _FAST, slow: int = _SLOW, adx_p: int = _ADX_P, adx_t: float = _ADX_T) -> TrendStrategy:
    return TrendStrategy(ema_fast=fast, ema_slow=slow, adx_period=adx_p, adx_threshold=adx_t)


# --- kształt wyniku ---


def test_compute_signals_zwraca_bool_dataframe_o_kolumnach_symboli() -> None:
    data = {"CSPX.L": _CSPX, "IWDA.L": _IWDA}
    sig = _strategy().compute_signals(data)

    assert isinstance(sig, TrendSignals)
    assert list(sig.entries.columns) == ["CSPX.L", "IWDA.L"]
    assert list(sig.exits.columns) == ["CSPX.L", "IWDA.L"]
    assert sig.entries.index.equals(sig.exits.index)
    assert len(sig.entries) == len(sig.entries.index)


# --- OBOWIĄZKOWE: pułapka .shift() na boolach (dtype ucieka do object) ---


def test_compute_signals_entries_exits_maja_dtype_bool_nie_object() -> None:
    """Gdyby przecięcie liczono przez .shift() na serii bool (NaN -> dtype object),
    silnik (numba) padłby na TypingError. Wynik strategii musi być czysty bool."""
    data = {"CSPX.L": _CSPX, "IWDA.L": _IWDA}
    sig = _strategy().compute_signals(data)

    assert (sig.entries.dtypes == bool).all()
    assert (sig.exits.dtypes == bool).all()


# --- OBOWIĄZKOWE: prefiksowy look-ahead ---


def test_compute_signals_brak_look_ahead_na_prefiksie() -> None:
    """Sygnały policzone na prefiksie [0:k] == sygnały z pełnej historii w tym
    samym zakresie. Chroni przed podglądaniem przyszłości (sygnał na N musi
    zależeć wyłącznie od danych do N włącznie)."""
    data_full = {"CSPX.L": _CSPX}
    k = len(_CSPX) - 300
    data_prefix = {"CSPX.L": _CSPX.iloc[:k]}

    full = _strategy().compute_signals(data_full)
    prefix = _strategy().compute_signals(data_prefix)

    assert full.entries.iloc[:k].equals(prefix.entries)
    assert full.exits.iloc[:k].equals(prefix.exits)


# --- OBOWIĄZKOWE (blocker status.md): wskaźniki liczone per symbol, PRZED wyrównaniem kolumn ---


def test_compute_signals_symbol_niezalezny_od_indeksu_innego_symbolu() -> None:
    """Warunek akceptacji blockera (status.md): dodanie DRUGIEGO symbolu z INNYM
    (częściowo nakładającym się) indeksem NIE MOŻE zmienić sygnału PIERWSZEGO
    symbolu na JEGO WŁASNYCH datach. IWDA.L ma 247 dat, których CSPX.L nie ma
    (dłuższa historia) - implementacja, która najpierw przecina indeksy symboli,
    a dopiero potem liczy ema()/adx(), przesunęłaby seed rekurencji Wildera dla
    IWDA.L i dałaby TU inny wynik niż liczony samodzielnie. To jedyny sposób,
    żeby scattered braki jednego symbolu (np. bary non-session) nie dziurawiły
    kalendarza reszty i nie zniekształcały ich EMA/ADX."""
    alone = _strategy().compute_signals({"IWDA.L": _IWDA})
    together = _strategy().compute_signals({"IWDA.L": _IWDA, "CSPX.L": _CSPX})

    own_dates = alone.entries.index
    pd.testing.assert_series_equal(
        alone.entries["IWDA.L"], together.entries["IWDA.L"].reindex(own_dates), check_names=False
    )
    pd.testing.assert_series_equal(
        alone.exits["IWDA.L"], together.exits["IWDA.L"].reindex(own_dates), check_names=False
    )


# --- właściwość: filtr ADX faktycznie działa (entry => ADX > próg) ---


def test_compute_signals_wejscie_wymaga_adx_powyzej_progu() -> None:
    data = {"CSPX.L": _CSPX}
    sig = _strategy().compute_signals(data)

    adx_line = core.adx(_CSPX, period=_ADX_P).reindex(sig.entries.index)
    entry_bars = sig.entries["CSPX.L"]
    # Na każdym barze z wejściem ADX musi przekraczać próg (filtr siły trendu).
    assert (adx_line[entry_bars] > _ADX_T).all()


# --- brak hardcode: parametry z configu realnie zmieniają wynik ---


def test_compute_signals_prog_adx_nie_jest_zahardcodowany() -> None:
    """Wyższy próg ADX = podzbiór wejść niższego progu (i zwykle mniej wejść).
    Gdyby próg był zahardcodowany, zmiana adx_threshold nie zmieniłaby wyniku."""
    data = {"CSPX.L": _CSPX}
    low = _strategy(adx_t=0.0).compute_signals(data).entries["CSPX.L"]
    high = _strategy(adx_t=95.0).compute_signals(data).entries["CSPX.L"]

    assert (high & ~low).sum() == 0          # high jest podzbiorem low
    assert high.sum() < low.sum()            # i realnie węższym


def test_compute_signals_okresy_ema_nie_sa_zahardcodowane() -> None:
    data = {"CSPX.L": _CSPX}
    a = _strategy(fast=10, slow=30).compute_signals(data).entries["CSPX.L"]
    b = _strategy(fast=50, slow=200).compute_signals(data).entries["CSPX.L"]

    assert not a.equals(b)


# --- brzeg: za mało historii na wolną EMA -> brak sygnałów, bez wyjątku ---


def test_compute_signals_krotka_historia_daje_same_false_bez_wyjatku() -> None:
    short = _CSPX.iloc[: _SLOW - 1]
    sig = _strategy().compute_signals({"CSPX.L": short})

    assert not sig.entries["CSPX.L"].any()
    assert not sig.exits["CSPX.L"].any()


# --- from_settings: parametry z realnej struktury configu ---


def test_from_settings_czyta_sekcje_strategy_trend() -> None:
    settings = {
        "strategy": {"trend": {"ema_fast": 50, "ema_slow": 200, "adx_period": 14, "adx_threshold": 25}}
    }
    strat = TrendStrategy.from_settings(settings)

    assert strat.ema_fast == 50
    assert strat.ema_slow == 200
    assert strat.adx_period == 14
    assert strat.adx_threshold == 25
