"""Testy wczytywania i walidacji konfiguracji."""

from pathlib import Path

import pytest

from config.loader import ConfigError, load_settings

SETTINGS_PATH = Path(__file__).resolve().parent.parent / "config" / "settings.yaml"


def test_load_settings_wczytuje_poprawny_plik() -> None:
    settings = load_settings(SETTINGS_PATH)

    assert settings["timeframe"] == "1d"
    assert isinstance(settings["universe"], list)
    assert len(settings["universe"]) == 11
    assert settings["cache_dir"] == "data/cache"
    assert settings["risk"]["max_position_pct"] == 10
    assert settings["risk"]["max_open_positions"] == 8
    assert settings["risk"]["daily_loss_limit_pct"] == 2.0
    assert settings["risk"]["kill_switch_drawdown_pct"] == 15.0
    assert settings["costs"]["min_commission_gbp"] == 1.00
    assert settings["costs"]["spread_pct"] == 0.0005
    assert settings["costs"]["slippage_pct"] == 0.0005
    assert settings["strategy"]["trend"]["ema_fast"] == 50
    assert settings["strategy"]["trend"]["ema_slow"] == 200
    assert settings["strategy"]["trend"]["adx_period"] == 14
    assert settings["strategy"]["trend"]["adx_threshold"] == 25
    assert settings["sizing"]["scheme"] == "equal_weight"


def test_load_settings_brakujacy_klucz_podnosi_config_error(tmp_path: Path) -> None:
    incomplete = tmp_path / "settings.yaml"
    incomplete.write_text(
        "timeframe: \"1d\"\nuniverse: []\ncache_dir: \"data/cache\"\n",
        encoding="utf-8",
    )

    with pytest.raises(ConfigError, match="risk"):
        load_settings(incomplete)


def test_load_settings_brakujacy_klucz_costs_podnosi_config_error(tmp_path: Path) -> None:
    incomplete = tmp_path / "settings.yaml"
    incomplete.write_text(
        "timeframe: \"1d\"\nuniverse: []\ncache_dir: \"data/cache\"\n"
        "risk:\n  max_position_pct: 10\n  max_open_positions: 8\n"
        "  daily_loss_limit_pct: 2.0\n  kill_switch_drawdown_pct: 15.0\n",
        encoding="utf-8",
    )

    with pytest.raises(ConfigError, match="costs"):
        load_settings(incomplete)


_RISK_COSTS_BLOCK = (
    "risk:\n  max_position_pct: 10\n  max_open_positions: 8\n"
    "  daily_loss_limit_pct: 2.0\n  kill_switch_drawdown_pct: 15.0\n"
    "costs:\n  min_commission_gbp: 1.0\n  spread_pct: 0.0005\n  slippage_pct: 0.0005\n"
)


def test_load_settings_brak_sekcji_strategy_podnosi_config_error(tmp_path: Path) -> None:
    incomplete = tmp_path / "settings.yaml"
    incomplete.write_text(
        "timeframe: \"1d\"\nuniverse: []\ncache_dir: \"data/cache\"\n" + _RISK_COSTS_BLOCK,
        encoding="utf-8",
    )

    with pytest.raises(ConfigError, match="strategy"):
        load_settings(incomplete)


def test_load_settings_zla_wartosc_sizing_scheme_podnosi_config_error(tmp_path: Path) -> None:
    incomplete = tmp_path / "settings.yaml"
    incomplete.write_text(
        "timeframe: \"1d\"\nuniverse: []\ncache_dir: \"data/cache\"\n" + _RISK_COSTS_BLOCK
        + "strategy:\n  trend:\n    ema_fast: 50\n    ema_slow: 200\n"
        "    adx_period: 14\n    adx_threshold: 25\n"
        "sizing:\n  scheme: nieznany_schemat\n",
        encoding="utf-8",
    )

    with pytest.raises(ConfigError, match="sizing.scheme"):
        load_settings(incomplete)


def test_load_settings_brak_pliku_podnosi_config_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="nie istnieje"):
        load_settings(tmp_path / "brak.yaml")
