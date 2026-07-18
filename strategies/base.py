"""Bazowy interfejs strategii (docs/interfaces.md - źródło prawdy).

Ten moduł zawiera wyłącznie kontrakt: dataclass Signal oraz abstrakcyjną
BaseStrategy. Konkretne rodziny strategii (np. strategies/trend.py) dziedziczą
po BaseStrategy i implementują logikę sygnałów - tę pisze użytkownik.

KONTRAKT SYGNAŁÓW (CLAUDE.md, powtórzony w interfaces.md): sygnał na świecy N
używa WYŁĄCZNIE danych do świecy N włącznie; wejście najwcześniej na open
świecy N+1. Egzekwowaniem drugiej połowy (N -> open N+1) zajmuje się
backtest/engine.py; pierwsza połowa (brak look-ahead w liczeniu sygnału) to
odpowiedzialność implementacji w strategii i ma testy prefiksowe.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

import pandas as pd


@dataclass
class Signal:
    """Pojedynczy sygnał strategii dla jednego symbolu na jednej świecy.

    Kształt wg docs/interfaces.md (zmiany tylko za zgodą użytkownika). v1 jest
    long-only, więc `direction` to LONG albo FLAT (bez SHORT).
    """

    symbol: str
    direction: Literal["LONG", "FLAT"]  # v1: long-only
    strength: float                     # 0..1
    stop_loss: float | None
    timestamp: datetime
    reason: str                         # do logów "dlaczego"


class BaseStrategy(ABC):
    """Abstrakcyjna strategia - kontrakt generate_signals wg docs/interfaces.md."""

    @abstractmethod
    def generate_signals(self, data: dict[str, pd.DataFrame]) -> list[Signal]:
        """Zwraca sygnały dla NAJNOWSZEJ świecy każdego symbolu (tryb live/point-in-time).

        KONTRAKT: sygnał dla symbolu s wolno policzyć wyłącznie z danych
        data[s] do ostatniej świecy włącznie - żadnego podglądania przyszłości.
        Zwracany jest jeden sygnał na symbol (stan na koniec dostępnej historii);
        egzekucję (wejście na open kolejnej świecy) realizuje warstwa wykonania.

        Parametry:
            data: symbol -> OHLCV (DatetimeIndex, kolumny open/high/low/close/volume).

        Zwraca:
            listę Signal (po jednym na symbol, dla którego jest sygnał).
        """
        ...
