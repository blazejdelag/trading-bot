"""Testy walidacji OHLCV - po jednym przypadku na każdy typ błędu."""

import pandas as pd

from data.validation import validate_ohlcv


def _valid_frame() -> pd.DataFrame:
    idx = pd.date_range("2024-01-01", periods=5, freq="D", tz="UTC")
    return pd.DataFrame(
        {
            "open": [1.0, 2.0, 3.0, 4.0, 5.0],
            "high": [1.1, 2.1, 3.1, 4.1, 5.1],
            "low": [0.9, 1.9, 2.9, 3.9, 4.9],
            "close": [1.0, 2.0, 3.0, 4.0, 5.0],
            "volume": [100, 200, 300, 400, 500],
        },
        index=idx,
    )


def test_validate_ohlcv_poprawne_dane_brak_bledow() -> None:
    report = validate_ohlcv(_valid_frame())
    assert report.is_valid


def test_validate_ohlcv_wykrywa_duplikaty_indeksu() -> None:
    df = pd.concat([_valid_frame(), _valid_frame().iloc[[0]]])

    report = validate_ohlcv(df)

    assert len(report.duplicate_dates) == 1
    assert not report.is_valid


def test_validate_ohlcv_wykrywa_luke_powyzej_5_dni() -> None:
    df = _valid_frame()
    new_index = df.index.to_list()
    new_index[-1] = new_index[-1] + pd.Timedelta(days=10)
    df.index = pd.DatetimeIndex(new_index)

    report = validate_ohlcv(df)

    assert len(report.gaps) == 1
    assert not report.is_valid


def test_validate_ohlcv_nie_zglasza_luki_ponizej_progu() -> None:
    df = _valid_frame()
    new_index = df.index.to_list()
    new_index[-1] = new_index[-1] + pd.Timedelta(days=2)
    df.index = pd.DatetimeIndex(new_index)

    report = validate_ohlcv(df)

    assert report.gaps == []


def test_validate_ohlcv_wykrywa_wartosci_niedodatnie() -> None:
    df = _valid_frame()
    df.loc[df.index[0], "close"] = -1.0

    report = validate_ohlcv(df)

    assert (df.index[0], "close") in report.non_positive_values
    assert not report.is_valid


def test_validate_ohlcv_wykrywa_high_mniejsze_od_low() -> None:
    df = _valid_frame()
    df.loc[df.index[0], "high"] = 0.1

    report = validate_ohlcv(df)

    assert df.index[0] in report.high_lt_low
    assert not report.is_valid


def test_validate_ohlcv_wykrywa_brakujace_kolumny() -> None:
    df = _valid_frame().drop(columns=["volume"])

    report = validate_ohlcv(df)

    assert report.missing_columns == ["volume"]
    assert not report.is_valid


# --- trzeci stan: naruszenie high<low w granicach tolerancji (data/repair.py) ---


def test_validate_ohlcv_naruszenie_w_tolerancji_trafia_do_repairs_nie_do_high_lt_low() -> None:
    df = _valid_frame()
    ts = df.index[0]
    df.loc[ts, "high"] = 1.0
    df.loc[ts, "low"] = 1.0001  # naruszenie 0.0001, dużo poniżej domyślnej tolerancji 0.05% z ~1.0

    report = validate_ohlcv(df)

    assert ts not in report.high_lt_low
    assert report.is_valid  # naruszenie w tolerancji NIE psuje is_valid
    assert any(r.date == ts for r in report.repairs)


def test_validate_ohlcv_naruszenie_powyzej_tolerancji_zostaje_w_high_lt_low() -> None:
    df = _valid_frame()
    ts = df.index[0]
    df.loc[ts, "high"] = 0.1  # daleko powyżej progu (istniejący scenariusz)

    report = validate_ohlcv(df)

    assert ts in report.high_lt_low
    assert not report.is_valid
    assert report.repairs == []


# --- czwarty stan: bar bez sesji handlowej (open<=0 AND volume==0, data/repair.py) ---


def test_validate_ohlcv_bar_non_session_trafia_do_dropped_nonsessions_nie_do_non_positive() -> None:
    df = _valid_frame()
    ts = df.index[0]
    df.loc[ts, "open"] = 0.0
    df.loc[ts, "volume"] = 0

    report = validate_ohlcv(df)

    assert ts in report.dropped_nonsessions
    assert (ts, "open") not in report.non_positive_values
    assert report.is_valid  # non-session celowo pominięte, jak repairs


def test_validate_ohlcv_nan_w_cenie_trafia_do_non_positive_values() -> None:
    """NaN <= 0 to False w pandas - guard oparty wyłącznie na porównaniu byłby
    ślepy na NaN (zaobserwowane realnie: dostawca zwrócił NaN open/high/low/close
    przy realnym wolumenie - patrz data/cache.py::_drop_bars_with_nan_prices)."""
    df = _valid_frame()
    ts = df.index[0]
    df.loc[ts, "open"] = float("nan")  # volume niezmieniony, dodatni

    report = validate_ohlcv(df)

    assert ts not in report.dropped_nonsessions  # NaN != open<=0 - to nie non-session
    assert (ts, "open") in report.non_positive_values
    assert not report.is_valid


def test_validate_ohlcv_volume_zero_z_poprawnymi_cenami_nie_zmienia_sie() -> None:
    """Regresja obowiązkowa: rozszerzenie predykatu o isna() nie może ruszyć
    istniejącego zachowania dla zdrowego bara z volume==0 (normalny rys danych
    ETF UCITS na LSE, obrót OTC) - ceny zostają poza non_positive_values."""
    df = _valid_frame()
    ts = df.index[0]
    df.loc[ts, "volume"] = 0  # ceny poprawne, tylko brak obrotu

    report = validate_ohlcv(df)

    assert (ts, "volume") in report.non_positive_values  # jak dotychczas (0<=0)
    assert (ts, "open") not in report.non_positive_values
    assert (ts, "high") not in report.non_positive_values
    assert (ts, "low") not in report.non_positive_values
    assert (ts, "close") not in report.non_positive_values


def test_validate_ohlcv_open_zero_z_wolumenem_dodatnim_zostaje_w_non_positive_values() -> None:
    """Realne uszkodzenie ceny na barze z faktycznym obrotem (volume>0) - NIE jest
    non-session, zostaje w non_positive_values jak dotychczas (is_valid=False)."""
    df = _valid_frame()
    ts = df.index[0]
    df.loc[ts, "open"] = 0.0  # volume niezmieniony, dodatni

    report = validate_ohlcv(df)

    assert ts not in report.dropped_nonsessions
    assert (ts, "open") in report.non_positive_values
    assert not report.is_valid
