"""Wrapper na vectorbt Portfolio.from_signals - jedyna droga do uruchomienia backtestu.

Publiczne API celowo nie ma ścieżki "podaj samo close": jedynym sposobem na
zbudowanie danych wejściowych jest fetch_ohlc(), który zawsze zwraca pełny
OHLC (open/high/low/close). Lekcja ze spike'u: bez open/high/low wykrywanie
sl_stop cichnie do close-only i potrafi w ogóle nie wyzwolić stopu.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

import pandas as pd
import vectorbt as vbt

from data.cache import ParquetCache, fetch_with_cache
from data.providers import DataProvider
from data.validation import validate_ohlcv

_TIMEFRAME_TO_PANDAS_FREQ: dict[str, str] = {
    "1d": "1D",
    "1h": "1h",
    "1wk": "1W",
    "1mo": "1M",
}


def _to_pandas_freq(timeframe: str) -> str:
    """Mapuje timeframe z configu na częstotliwość pandas (dla adnotacji Portfolio)."""
    try:
        return _TIMEFRAME_TO_PANDAS_FREQ[timeframe]
    except KeyError:
        raise ValueError(f"Nieobsługiwany timeframe: {timeframe!r}") from None


@dataclass
class OHLCBundle:
    """Pełny OHLC wielu symboli - dwie różne siatki dat, do dwóch różnych celów.

    Jedyny sposób na zbudowanie tego obiektu to fetch_ohlc() - gwarantuje to,
    że open/high/low/close zawsze idą razem, nigdy samo close.

    `open`/`high`/`low`/`close`: wyrównane do UNII dat wszystkich symboli
    (nie przecięcia) - WYŁĄCZNIE do run_backtest (vectorbt z cash_sharing/
    group_by wymaga jednej siatki dat dla całej grupy). Młodszy symbol (późny
    debiut) ma wiodące NaN przed swoją pierwszą świecą; wewnętrzna dziura
    (bar non-session usunięty) też zostaje NaN - ZERO ffillowania cen tutaj.
    run_backtest wykonuje zlecenia na WŁASNYM kalendarzu symbolu
    (patrz _shift_own_calendar), więc nigdy nie złoży zlecenia na NaN barze.

    `per_symbol`: PEŁNA, NIEPRZYCIĘTA historia OHLCV każdego symbolu osobno -
    dokładnie to, co fetch_with_cache() zwraca po drop_nonsession_bars/
    repair_ohlcv, bez przecięcia z innymi symbolami. Do liczenia wskaźników w
    strategii (patrz strategies/trend.py). KRYTYCZNE: scattered braki jednego
    symbolu (np. bary non-session IBTM.L/IMEU.L, albo zwyczajnie młodszy
    ticker w uniwersum) NIE mogą dziurawić kalendarz pozostałych, czystych
    symboli - EMA/ADX liczone na indeksie z dziurami po cudzych brakach
    cicho zniekształcałyby wygładzanie (ewm nie zna odstępów kalendarzowych,
    tylko kolejność wierszy). Używać per_symbol do wskaźników, open/high/
    low/close wyłącznie do run_backtest.
    """

    open: pd.DataFrame
    high: pd.DataFrame
    low: pd.DataFrame
    close: pd.DataFrame
    timeframe: str
    per_symbol: dict[str, pd.DataFrame]


@dataclass
class CostConfig:
    """Model kosztów transakcyjnych - wyłącznie z config/settings.yaml, nigdy hardcode."""

    min_commission_gbp: float
    spread_pct: float
    slippage_pct: float

    @classmethod
    def from_settings(cls, settings: dict[str, Any]) -> "CostConfig":
        """Buduje CostConfig z wczytanego settings.yaml (klucz 'costs')."""
        costs = settings["costs"]
        return cls(
            min_commission_gbp=costs["min_commission_gbp"],
            spread_pct=costs["spread_pct"],
            slippage_pct=costs["slippage_pct"],
        )


def fetch_ohlc(
    provider: DataProvider,
    cache: ParquetCache,
    symbols: Sequence[str],
    timeframe: str,
    start: date,
    end: date,
) -> OHLCBundle:
    """Pobiera pełny OHLC dla symboli przez cache - dwie siatki dat (patrz OHLCBundle).

    `open`/`high`/`low`/`close` (zwracane): UNIA indeksów wszystkich symboli
    (nie przecięcie) - WYŁĄCZNIE do run_backtest. Młodszy symbol ma wiodące
    NaN przed swoim debiutem, wewnętrzna dziura też zostaje NaN - zero
    ffillowania cen na tym etapie. `per_symbol` (też zwracane): ta sama
    pobrana historia, ale KAŻDY symbol ZE SWOIM WŁASNYM, nieprzyciętym
    indeksem - do wskaźników w strategii, patrz docstring OHLCBundle. Zgłasza
    ValueError, gdy którykolwiek symbol nie ma żadnych danych w [start, end].
    """
    per_symbol: dict[str, pd.DataFrame] = {}
    for symbol in symbols:
        df = fetch_with_cache(provider, cache, symbol, timeframe, start, end)
        if df.empty:
            raise ValueError(f"Brak danych OHLCV dla {symbol!r} w zakresie [{start}, {end}]")

        # Zaobserwowane w praktyce: świeca z dnia dociągniętego w trakcie
        # trwającej jeszcze sesji potrafi trafić do cache z open/high/low=0
        # (close/volume już częściowo obecne) - silnik nigdy nie może cicho
        # tego przepuścić do vectorbt (numba tam kończy kryptycznym
        # "order.price must be finite and greater than 0"). Sprawdzamy
        # WYŁĄCZNIE kolumny cenowe - wolumen=0 to znany, zaakceptowany
        # rys danych (płynność tuż po debiucie ETF-u, patrz notatki Etapu 2),
        # nie błąd. Celowo NIE sprawdzamy tu high_lt_low - to osobna, znana
        # usterka z Etapu 1, czeka na decyzję użytkownika (patrz status.md).
        report = validate_ohlcv(df, symbol=symbol)
        price_issues = [(ts, col) for ts, col in report.non_positive_values if col != "volume"]
        if price_issues:
            raise ValueError(
                f"{symbol!r}: niedodatnie wartości w kolumnach cenowych "
                f"(prawdopodobnie świeca z niedomkniętej sesji w cache) - {price_issues}"
            )
        per_symbol[symbol] = df

    union_index = per_symbol[symbols[0]].index
    for symbol in symbols[1:]:
        union_index = union_index.union(per_symbol[symbol].index)
    union_index = union_index.sort_values()

    aligned = {s: df.reindex(union_index) for s, df in per_symbol.items()}

    def _column(field: str) -> pd.DataFrame:
        return pd.concat({s: aligned[s][field] for s in symbols}, axis=1)

    return OHLCBundle(
        open=_column("open"),
        high=_column("high"),
        low=_column("low"),
        close=_column("close"),
        timeframe=timeframe,
        per_symbol=per_symbol,
    )


def _shift_own_calendar(signals: pd.DataFrame, per_symbol: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Przesuwa sygnały o 1 bar na WŁASNYM kalendarzu KAŻDEGO symbolu osobno.

    `signals` (entries/exits) jest już wyrównane do unii dat (ohlc.close.index) -
    ale "1 wiersz dalej" na unii to NIE to samo, co "następna świeca, którą ten
    symbol faktycznie ma" (unia zawiera dni, w które dany symbol nie handluje:
    przed debiutem, w wewnętrznej dziurze). Dla każdego symbolu: redukujemy do
    jego WŁASNEGO indeksu (per_symbol[symbol].index - podzbiór unii z
    konstrukcji fetch_ohlc), shiftujemy TAM (pomijając cudze dni), dopiero
    potem wracamy do pełnej unii (brakujące dni = False).

    Efekt: sygnał z bara N wykonuje się na open NASTĘPNEJ ISTNIEJĄCEJ świecy
    tego symbolu - nigdy nie znika w wewnętrznej dziurze i nigdy nie ląduje na
    dniu, którego symbol nie ma (pilnuje tego osobno
    _guard_no_orders_on_missing_bars). Dla symbolu bez żadnych braków (własny
    indeks == unia) wynik jest bit-w-bit identyczny z naiwnym `.shift(1)`.
    """
    union_index = signals.index
    shifted: dict[str, pd.Series] = {}
    for symbol in signals.columns:
        own_index = per_symbol[symbol].index
        own_signal = signals[symbol].reindex(own_index)
        own_shifted = own_signal.shift(1, fill_value=False)
        shifted[symbol] = own_shifted.reindex(union_index, fill_value=False)
    return pd.DataFrame(shifted, index=union_index)[signals.columns].astype(bool)


def _guard_no_orders_on_missing_bars(signals: pd.DataFrame, open_: pd.DataFrame, kind: str) -> None:
    """Podnosi ValueError, gdy przesunięty sygnał wypada na barze bez danych (open=NaN).

    vectorbt cicho POMIJA zlecenie ze zleceniem na NaN cenie zamiast rzucić
    błąd - taki cichy drop nie może pozostać niezauważony (fałszywe wrażenie,
    że strategia "nie handlowała" danym symbolem w tym miejscu, zamiast
    realnie zgubionej transakcji). Wywoływana PO _shift_own_calendar - w
    normalnym działaniu nigdy nie powinna się wyzwolić, to siatka
    bezpieczeństwa na wypadek błędu gdzie indziej w pipeline.
    """
    missing = signals & open_.isna()
    if not missing.to_numpy().any():
        return
    symbol = missing.any(axis=0).idxmax()
    ts = missing.index[missing[symbol]][0]
    raise ValueError(f"{kind}: sygnał na {symbol!r} w {ts} wypada na barze bez danych (open=NaN)")


def run_backtest(
    ohlc: OHLCBundle,
    entries: pd.DataFrame,
    exits: pd.DataFrame,
    costs: CostConfig,
    sl_stop: pd.DataFrame | pd.Series | float | None = None,
    init_cash: float = 100_000.0,
    size: float | None = None,
    size_type: str | None = None,
    call_seq: str | None = None,
) -> vbt.Portfolio:
    """Uruchamia backtest wielu instrumentów naraz ze wspólnym kapitałem.

    KONTRAKT SYGNAŁÓW (CLAUDE.md): `entries`/`exits` muszą być zdecydowane
    wyłącznie na danych do bara N włącznie (odpowiedzialność wywołującego -
    np. przecięcia SMA liczone na rolling window już to spełniają). Silnik
    dokłada drugą połowę kontraktu: przesuwa sygnały o 1 bar NA WŁASNYM
    KALENDARZU KAŻDEGO SYMBOLU (patrz _shift_own_calendar - `ohlc.close` to
    unia dat, "1 wiersz dalej" na unii to nie to samo co "następna świeca tego
    symbolu") i wykonuje zlecenia po open bara N+1 (`price=open`), nigdy po
    close bara N. `sl_stop`, jeśli tablicowy, jest przesuwany tym samym 1
    barem - inaczej próg stopu dla wejścia z bara N byłby czytany z bara N+1
    (dane nieznane w momencie składania zlecenia na open N+1).

    ZERO FFILLOWANIA CEN DO EGZEKUCJI: `ohlc.open`/`high`/`low`/`close` mają
    prawdziwe NaN tam, gdzie dany symbol nie ma świecy (przed debiutem, w
    dziurze) - nigdy nie podstawiamy tam wcześniejszej ceny. To inna sprawa
    niż wewnętrzny ffill WYCENY w vectorbt (mark-to-market pozycji między
    barami, do policzenia equity) - ten zostaje, bo dotyczy tylko wyceny
    już otwartej pozycji, nie ceny, po której cokolwiek się faktycznie
    wykonuje.

    Koszty: `fixed_fees` = `costs.min_commission_gbp` (floor per zlecenie, nie
    procent - patrz status.md, warunek rewizji przy zleceniach ~2000 GBP).
    `spread_pct`+`slippage_pct` łączone w jeden parametr `slippage` vectorbt
    (silnik ma tylko jedną dźwignię na to, nie osobno spread i slippage).

    Multi-asset: zawsze `group_by=True, cash_sharing=True` - jeden wspólny
    portfel, jedna krzywa equity, niezależnie od liczby symboli w `ohlc`.

    Sizing (`size`/`size_type`) i `call_seq` są opcjonalne - domyślnie (None)
    nie są przekazywane do vectorbt, więc zachowanie jest identyczne jak
    dotychczas (size=inf: pierwsza kolumna zjada całą gotówkę). Zbadane w
    Etapie 4 (patrz status.md): przy cash_sharing i wielu sygnałach w jednym
    barze `call_seq='auto'` jest konieczne, by (a) sprzedaże w barze zwalniały
    gotówkę PRZED kupnami, (b) nie faworyzować kolumn z początku listy
    uniwersum. Placeholder równych wag 1/N: `size_type='Value'`,
    `size=init_cash/N` (from_signals w vbt 1.1.0 NIE wspiera TargetPercent,
    a 'Percent' liczy % z gotówki DOSTĘPNEJ, więc kolejne kupna w barze maleją
    - nierówne wagi). Runner ustawia to z config/settings.yaml.
    """
    shifted_entries = _shift_own_calendar(entries, ohlc.per_symbol)
    shifted_exits = _shift_own_calendar(exits, ohlc.per_symbol)
    _guard_no_orders_on_missing_bars(shifted_entries, ohlc.open, kind="entry")
    _guard_no_orders_on_missing_bars(shifted_exits, ohlc.open, kind="exit")
    # .shift(1) wprowadza NaN w pierwszym wierszu (również gdy sl_stop nie miał
    # go wcześniej) - vectorbt waliduje cały szereg jako "finite" niezależnie
    # od tego, czy w tym wierszu w ogóle pada zlecenie; pierwszy wiersz nigdy
    # nie może być realnym wejściem (brak historii na sygnał), więc bfill()
    # jest neutralny, tylko zatyka strukturalny NaN z przesunięcia.
    shifted_sl_stop = (
        sl_stop.shift(1).bfill() if isinstance(sl_stop, (pd.Series, pd.DataFrame)) else sl_stop
    )

    # Przekazujemy sizing/call_seq tylko gdy jawnie podane - inaczej zachowanie
    # jak dotychczas (istniejące testy silnika bez zmian).
    optional: dict[str, Any] = {}
    if size is not None:
        optional["size"] = size
    if size_type is not None:
        optional["size_type"] = size_type
    if call_seq is not None:
        optional["call_seq"] = call_seq

    return vbt.Portfolio.from_signals(
        ohlc.close,
        shifted_entries,
        shifted_exits,
        open=ohlc.open,
        high=ohlc.high,
        low=ohlc.low,
        price=ohlc.open,
        sl_stop=shifted_sl_stop,
        stop_entry_price="fillprice",
        stop_exit_price="stopmarket",
        fixed_fees=costs.min_commission_gbp,
        slippage=costs.spread_pct + costs.slippage_pct,
        init_cash=init_cash,
        group_by=True,
        cash_sharing=True,
        freq=_to_pandas_freq(ohlc.timeframe),
        **optional,
    )
