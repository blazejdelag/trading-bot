"""Cache OHLCV w formacie Parquet, klucz: symbol + timeframe."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from data.providers import DataProvider, OHLCV_COLUMNS
from data.repair import drop_nonsession_bars, repair_ohlcv

_LSE_TZ = ZoneInfo("Europe/London")


@dataclass
class CacheMeta:
    """Metadane cache dla pary (symbol, timeframe)."""

    first_available: date | None = None


class ParquetCache:
    """Trzyma po jednym pliku Parquet + sidecar JSON (metadane) na parę (symbol, timeframe)."""

    def __init__(self, cache_dir: str | Path) -> None:
        self._cache_dir = Path(cache_dir)
        self._cache_dir.mkdir(parents=True, exist_ok=True)

    def _key(self, symbol: str, timeframe: str) -> str:
        return f"{symbol.replace('/', '_')}_{timeframe}"

    def _data_path(self, symbol: str, timeframe: str) -> Path:
        return self._cache_dir / f"{self._key(symbol, timeframe)}.parquet"

    def _meta_path(self, symbol: str, timeframe: str) -> Path:
        return self._cache_dir / f"{self._key(symbol, timeframe)}.meta.json"

    def load(self, symbol: str, timeframe: str) -> pd.DataFrame | None:
        """Zwraca dane z cache albo None, gdy nic jeszcze nie zapisano."""
        path = self._data_path(symbol, timeframe)
        if not path.exists():
            return None
        return pd.read_parquet(path)

    def save(self, symbol: str, timeframe: str, df: pd.DataFrame) -> None:
        """Nadpisuje plik cache danymi df."""
        path = self._data_path(symbol, timeframe)
        df.to_parquet(path)

    def load_meta(self, symbol: str, timeframe: str) -> CacheMeta:
        """Zwraca metadane cache (np. first_available) albo puste, gdy brak pliku."""
        path = self._meta_path(symbol, timeframe)
        if not path.exists():
            return CacheMeta()
        raw = json.loads(path.read_text(encoding="utf-8"))
        first_available = raw.get("first_available")
        return CacheMeta(
            first_available=date.fromisoformat(first_available) if first_available else None
        )

    def save_meta(self, symbol: str, timeframe: str, meta: CacheMeta) -> None:
        """Zapisuje metadane cache (sidecar JSON obok parquetu)."""
        path = self._meta_path(symbol, timeframe)
        payload = {
            "first_available": meta.first_available.isoformat() if meta.first_available else None,
        }
        path.write_text(json.dumps(payload), encoding="utf-8")


def _missing_ranges(
    cached_start: date | None,
    cached_end: date | None,
    first_available: date | None,
    start: date,
    end: date,
) -> list[tuple[str, date, date]]:
    """Wyznacza brakujące zakresy jako (kierunek, start, end); kierunek: 'probe' albo 'after'.

    'probe' to zapytanie o CAŁY żądany zakres [start, end], używane gdy first_available
    jest nieznany - tylko niepusta odpowiedź zaczynająca się później niż start jest
    dowodem na faktyczny początek historii (pusty wynik nigdy nie jest takim dowodem,
    bo jest nieodróżnialny od błędu sieci/rate-limitu). Gdy first_available jest już
    znany, dociągamy tylko brakujący koniec ('after') - nie ma sensu dopytywać wcześniej.
    """
    if cached_start is None or cached_end is None:
        return [("probe", start, end)]

    if first_available is None and start < cached_start:
        return [("probe", start, end)]

    if end > cached_end:
        return [("after", cached_end + timedelta(days=1), end)]

    return []


def _drop_todays_incomplete_session(df: pd.DataFrame, now: datetime | None = None) -> pd.DataFrame:
    """Odrzuca bar z dzisiejszą datą wg kalendarza Europe/London (LSE).

    Zasada dowodu pozytywnego (jak first_available): sesja mogła jeszcze
    trwać w momencie fetcha, więc dzień jest "zakończony" (bezpieczny do
    utrwalenia na stałe) dopiero gdy przestaje być "dziś" wg tego kalendarza -
    to pomija założenia o dokładnej godzinie zamknięcia/DST/opóźnieniu
    dostawcy danych. Bar dociągany jest ponownie i utrwalany przy pierwszym
    fetchu następnego dnia (Europe/London), gdy nie jest już "dziś".
    """
    today_london = (now or datetime.now(_LSE_TZ)).date()
    return df[df.index.date < today_london]


def fetch_with_cache(
    provider: DataProvider,
    cache: ParquetCache,
    symbol: str,
    timeframe: str,
    start: date,
    end: date,
) -> pd.DataFrame:
    """Zwraca OHLCV dla [start, end], pobierając z providera tylko brakujący zakres."""
    cached = cache.load(symbol, timeframe)
    meta = cache.load_meta(symbol, timeframe)

    has_cache = cached is not None and not cached.empty
    cached_start = cached.index.min().date() if has_cache else None
    cached_end = cached.index.max().date() if has_cache else None

    missing = _missing_ranges(cached_start, cached_end, meta.first_available, start, end)

    fetched_parts: list[pd.DataFrame] = []
    for direction, s, e in missing:
        df = provider.get_ohlcv(symbol, timeframe, s, e)
        fetched_parts.append(df)

        is_proof = direction == "probe" and not df.empty and df.index.min().date() > s
        if is_proof and meta.first_available is None:
            meta.first_available = df.index.min().date()

    existing = [cached] if has_cache else []
    parts = [p for p in existing + fetched_parts if not p.empty]

    if not parts:
        combined = pd.DataFrame(columns=OHLCV_COLUMNS, index=pd.DatetimeIndex([], tz="UTC"))
    else:
        combined = pd.concat(parts)
        combined = combined[~combined.index.duplicated(keep="last")].sort_index()

    combined = _drop_todays_incomplete_session(combined)

    if fetched_parts:
        cache.save(symbol, timeframe, combined)
        cache.save_meta(symbol, timeframe, meta)

    if combined.empty:
        return combined
    result = combined.loc[start.isoformat() : end.isoformat()]
    # Kolejność jak przy repair_ohlcv: transformacje WYŁĄCZNIE na zwracanym
    # wyniku, PO cache.save() powyżej - plik parquet zostaje surowy. Drop
    # przed repair (mniej wierszy do naprawy, i usunięty bar nie ma już
    # szans trafić do high_lt_low).
    without_nonsessions, _dropped = drop_nonsession_bars(result)
    repaired, _repairs = repair_ohlcv(without_nonsessions)
    return repaired
