"""Rodzina strategii trend: przecięcie EMA szybka/wolna + filtr siły trendu ADX.

Szkielet (sygnatury, kontrakt w docstringach, parametry z configu). Logikę
sygnałów - ciała compute_signals()/generate_signals() - pisze użytkownik; tu
są tylko `raise NotImplementedError`. Wskaźniki (ema, adx) są gotowe w
indicators/core.py; ta warstwa je tylko składa w sygnały wejścia/wyjścia.

Parametry (okresy EMA, okres i próg ADX) pochodzą wyłącznie z config/settings.yaml
(sekcja `strategy.trend`) - nigdy nie hardcoduj ich w logice.
"""

from __future__ import annotations

from typing import Any, NamedTuple

import pandas as pd

from indicators.core import adx, ema
from strategies.base import BaseStrategy, Signal


class TrendSignals(NamedTuple):
    """Zwektoryzowany wynik strategii na PEŁNEJ historii - wejście do backtest/engine.py.

    entries/exits: bool DataFrame, jedna kolumna na symbol, wspólny DatetimeIndex.
    To dokładnie kształt, którego oczekuje run_backtest() (entries, exits).
    """

    entries: pd.DataFrame
    exits: pd.DataFrame


class TrendStrategy(BaseStrategy):
    """EMA(fast) x EMA(slow) z filtrem ADX > próg. Parametry z config/settings.yaml.

    v1 long-only: wejście LONG przy potwierdzonym trendzie wzrostowym, wyjście
    do FLAT. Konkretne reguły (definicja "przecięcia", warunek wyjścia) to
    część implementowana przez użytkownika w compute_signals().
    """

    def __init__(
        self,
        ema_fast: int,
        ema_slow: int,
        adx_period: int,
        adx_threshold: float,
    ) -> None:
        """Zapamiętuje parametry strategii (bez logiki - sama konfiguracja).

        Parametry:
            ema_fast: okres szybkiej EMA (podręcznikowo 50).
            ema_slow: okres wolnej EMA (podręcznikowo 200); ema_fast < ema_slow.
            adx_period: okno ADX (podręcznikowo 14).
            adx_threshold: minimalny ADX dopuszczający wejście (podręcznikowo 25).
        """
        self.ema_fast = ema_fast
        self.ema_slow = ema_slow
        self.adx_period = adx_period
        self.adx_threshold = adx_threshold

    @classmethod
    def from_settings(cls, settings: dict[str, Any]) -> "TrendStrategy":
        """Buduje TrendStrategy z wczytanego settings.yaml (klucz 'strategy.trend')."""
        trend = settings["strategy"]["trend"]
        return cls(
            ema_fast=trend["ema_fast"],
            ema_slow=trend["ema_slow"],
            adx_period=trend["adx_period"],
            adx_threshold=trend["adx_threshold"],
        )

    def compute_signals(self, data: dict[str, pd.DataFrame]) -> TrendSignals:
        """Liczy zwektoryzowane entries/exits na PEŁNEJ historii wszystkich symboli.

        To główne wejście do backtestu (runner podaje wynik prosto do
        run_backtest). Implementuje UŻYTKOWNIK. Kontrakt, którego trzeba
        dotrzymać:

        WEJŚCIE `data`: symbol -> OHLCV (DatetimeIndex, kolumny open/high/low/
        close/volume). KAŻDY symbol ma SWÓJ WŁASNY, pełny indeks - różne daty
        debiutu, czasem sporadyczne braki (np. bary non-session usunięte na
        wcześniejszym etapie, patrz status.md) - to NIE jest wspólna, przycięta
        siatka. Wskaźniki bierz z indicators/core.py: ema(close, period) oraz
        adx(df, period).

        KOLEJNOŚĆ OBLICZEŃ (WAŻNE, łatwo to spsuć): licz ema()/adx() dla
        KAŻDEGO symbolu na JEGO WŁASNYM data[symbol] (własny indeks) - DOPIERO
        POTEM łącz wyniki symboli w jeden DataFrame (pd.concat({s: ... for s in
        symbols}, axis=1) naturalnie robi UNIĘ indeksów, to co chcesz). NIGDY
        nie przycinaj (.intersection()) indeksów symboli PRZED policzeniem
        wskaźnika. Powód: ema()/adx() to rekurencja po KOLEJNOŚCI wierszy (ewm
        nie zna odstępów kalendarzowych) - przycięcie kalendarza jednego
        symbolu do braków INNEGO symbolu cicho zniekształciłoby wygładzanie
        WSZYSTKICH, mimo że problem dotyczył tylko jednego z nich. Dni, których
        dany symbol nie ma względem unii, wypełnij po połączeniu jako False w
        entries/exits DLA TEGO symbolu (nigdy NaN - patrz pułapka dtype niżej).

        SYGNAŁ (spec z zadania): dla każdego symbolu wejście LONG na świecy N,
        gdy EMA(fast) przecina EMA(slow) od dołu (trend wzrostowy) ORAZ
        adx(N) > adx_threshold (filtr siły trendu). Dokładna definicja
        "przecięcia" oraz reguła wyjścia (exits) należą do Ciebie.

        KONTRAKT LOOK-AHEAD: wartość w wierszu N liczona wyłącznie z danych do
        N włącznie. ema()/adx() już to spełniają; przy detekcji przecięcia
        uważaj na .shift() (patrz niżej) - żadnego .shift(-1) ani centrowanych
        okien.

        PUŁAPKA DTYPE: entries/exits MUSZĄ mieć dtype bool. .shift(1) na serii
        bool wprowadza NaN w pierwszym wierszu i pandas podbija dtype do object
        -> numba w silniku wywala TypingError na "non-precise type
        array(pyobject)". Zabezpieczenie: shiftuj przed porównaniem serie
        liczbowe (EMA), albo domykaj bool przez .shift(1, fill_value=False) /
        .fillna(False).astype(bool).

        WYJŚCIE `TrendSignals(entries, exits)`: oba to bool DataFrame o
        kolumnach = symbole z `data`. Indeks: UNIA (NIE przecięcie) indeksów
        wszystkich symboli, rosnąco - naturalny efekt liczenia wskaźników per
        symbol i łączenia dopiero na końcu (patrz KOLEJNOŚĆ OBLICZEŃ wyżej).
        Runner (backtest/runner.py) wyrównuje ten wynik do wspólnej siatki
        run_backtest, wypełniając braki jako False - Twoja odpowiedzialność to
        upewnić się, że braki per symbol w TWOIM wyniku są tam, gdzie dany
        symbol FAKTYCZNIE nie ma danych, a nie efektem ubocznym przycięcia do
        innego symbolu.
        """
        entries_per_symbol = {}
        exits_per_symbol = {}
        for s, df in data.items():
            close = df["close"]

            fast = ema(close, self.ema_fast)
            slow = ema(close, self.ema_slow)
            adx_line = adx(df, self.adx_period)

            above = fast > slow

            above_shifted = above.shift(1, fill_value=False)

            entries_per_symbol[s] = ~above_shifted & above & (adx_line > self.adx_threshold)
            exits_per_symbol[s] = above_shifted & ~above

        entries = pd.concat(entries_per_symbol, axis=1, sort=True)
        exits = pd.concat(exits_per_symbol, axis=1, sort=True)

        entries = entries.fillna(False).astype(bool)
        exits = exits.fillna(False).astype(bool)
        return TrendSignals(entries, exits)

    def generate_signals(self, data: dict[str, pd.DataFrame]) -> list[Signal]:
        """Sygnały dla NAJNOWSZEJ świecy każdego symbolu (tryb live) - patrz BaseStrategy.

        Implementuje UŻYTKOWNIK. Naturalne wyprowadzenie: policz compute_signals()
        i zbuduj po jednym Signal z ostatniego wiersza entries/exits (direction
        LONG/FLAT, timestamp = ostatnia świeca, reason do logów "dlaczego").
        Do backtestu na pełnej historii runner używa compute_signals(), nie tej
        metody - dlatego może zostać dopięta później, na potrzeby Etapu 6.
        """
        raise NotImplementedError
