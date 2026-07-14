"""Testy kontraktu DataProvider / YFinanceProvider (bez sieci, yf.download zamockowany)."""

from datetime import date, timedelta

import pandas as pd
import pytest

from data import providers


def _raw_yf_frame(multi_index: bool, symbol: str = "CSPX.L") -> pd.DataFrame:
    idx = pd.date_range("2024-01-01", periods=3, freq="D")
    columns = ["Open", "High", "Low", "Close", "Volume"]
    data = {
        "Open": [1.0, 2.0, 3.0],
        "High": [1.5, 2.5, 3.5],
        "Low": [0.5, 1.5, 2.5],
        "Close": [1.2, 2.2, 3.2],
        "Volume": [100, 200, 300],
    }
    df = pd.DataFrame(data, index=idx, columns=columns)
    if multi_index:
        df.columns = pd.MultiIndex.from_product([columns, [symbol]])
    return df


class _FakeDownload:
    def __init__(self, frame: pd.DataFrame) -> None:
        self._frame = frame
        self.calls: list[dict] = []

    def __call__(self, **kwargs: object) -> pd.DataFrame:
        self.calls.append(kwargs)
        return self._frame


class _RealisticFakeDownload:
    """Emuluje realną semantykę yfinance: parametr end jest wyłączający."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def __call__(self, **kwargs: object) -> pd.DataFrame:
        self.calls.append(kwargs)
        idx = pd.date_range(kwargs["start"], kwargs["end"], freq="D", inclusive="left")
        n = len(idx)
        return pd.DataFrame(
            {
                "Open": range(n),
                "High": range(n),
                "Low": range(n),
                "Close": range(n),
                "Volume": range(n),
            },
            index=idx,
        )


def test_yfinance_provider_zwraca_kontrakt_ohlcv(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeDownload(_raw_yf_frame(multi_index=True))
    monkeypatch.setattr(providers.yf, "download", fake)

    provider = providers.YFinanceProvider()
    df = provider.get_ohlcv("CSPX.L", "1d", date(2024, 1, 1), date(2024, 1, 4))

    assert list(df.columns) == ["open", "high", "low", "close", "volume"]
    assert isinstance(df.index, pd.DatetimeIndex)
    assert df.index.tz is not None
    assert str(df.index.tz) == "UTC"
    assert len(df) == 3
    assert fake.calls[0]["interval"] == "1d"
    assert fake.calls[0]["auto_adjust"] is True


def test_yfinance_provider_sploszcza_multiindex_kolumn(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeDownload(_raw_yf_frame(multi_index=False))
    monkeypatch.setattr(providers.yf, "download", fake)

    provider = providers.YFinanceProvider()
    df = provider.get_ohlcv("CSPX.L", "1d", date(2024, 1, 1), date(2024, 1, 4))

    assert list(df.columns) == ["open", "high", "low", "close", "volume"]


def test_yfinance_provider_pusty_wynik_zwraca_kontrakt_pustego_df(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _FakeDownload(pd.DataFrame())
    monkeypatch.setattr(providers.yf, "download", fake)

    provider = providers.YFinanceProvider()
    df = provider.get_ohlcv("NIEISTNIEJACY", "1d", date(2024, 1, 1), date(2024, 1, 4))

    assert df.empty
    assert list(df.columns) == ["open", "high", "low", "close", "volume"]
    assert isinstance(df.index, pd.DatetimeIndex)


def test_yfinance_provider_end_inclusive_mimo_wylaczajacego_end_w_yfinance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regresja: yf.download ma end wyłączający, get_ohlcv ma zwracać świecę z dnia end."""
    fake = _RealisticFakeDownload()
    monkeypatch.setattr(providers.yf, "download", fake)

    provider = providers.YFinanceProvider()
    end = date(2024, 1, 10)
    df = provider.get_ohlcv("CSPX.L", "1d", date(2024, 1, 1), end)

    assert df.index.max().date() == end
    assert fake.calls[0]["end"] == end + timedelta(days=1)


def test_map_timeframe_nieobslugiwany_podnosi_value_error() -> None:
    provider = providers.YFinanceProvider()
    with pytest.raises(ValueError, match="timeframe"):
        provider.get_ohlcv("CSPX.L", "5m", date(2024, 1, 1), date(2024, 1, 2))
