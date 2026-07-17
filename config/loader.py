"""Wczytywanie i walidacja konfiguracji projektu."""

from pathlib import Path
from typing import Any

import yaml

_REQUIRED_RISK_KEYS: dict[str, type | tuple[type, ...]] = {
    "max_position_pct": (int, float),
    "max_open_positions": int,
    "daily_loss_limit_pct": (int, float),
    "kill_switch_drawdown_pct": (int, float),
}

_REQUIRED_COSTS_KEYS: dict[str, type | tuple[type, ...]] = {
    "min_commission_gbp": (int, float),
    "spread_pct": (int, float),
    "slippage_pct": (int, float),
}


class ConfigError(Exception):
    """Błąd wczytania lub walidacji konfiguracji."""


def load_settings(path: str | Path) -> dict[str, Any]:
    """Wczytuje settings.yaml i waliduje wymagane klucze oraz typy.

    Zgłasza ConfigError z czytelnym komunikatem, gdy plik nie istnieje,
    brakuje wymaganego klucza lub typ wartości jest niepoprawny.
    """
    path = Path(path)
    if not path.exists():
        raise ConfigError(f"Plik konfiguracyjny nie istnieje: {path}")

    with path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    if not isinstance(data, dict):
        raise ConfigError(f"Konfiguracja w {path} musi być mapą klucz-wartość (YAML dict)")

    if "timeframe" not in data:
        raise ConfigError("Brak wymaganego klucza 'timeframe' w konfiguracji")
    if not isinstance(data["timeframe"], str):
        raise ConfigError("Klucz 'timeframe' musi być typu str")

    if "universe" not in data:
        raise ConfigError("Brak wymaganego klucza 'universe' w konfiguracji")
    if not isinstance(data["universe"], list):
        raise ConfigError("Klucz 'universe' musi być typu list")

    if "risk" not in data:
        raise ConfigError("Brak wymaganego klucza 'risk' w konfiguracji")
    if not isinstance(data["risk"], dict):
        raise ConfigError("Klucz 'risk' musi być mapą klucz-wartość (dict)")

    risk = data["risk"]
    for key, expected_type in _REQUIRED_RISK_KEYS.items():
        if key not in risk:
            raise ConfigError(f"Brak wymaganego klucza 'risk.{key}' w konfiguracji")
        if not isinstance(risk[key], expected_type):
            raise ConfigError(f"Klucz 'risk.{key}' ma niepoprawny typ")

    if "costs" not in data:
        raise ConfigError("Brak wymaganego klucza 'costs' w konfiguracji")
    if not isinstance(data["costs"], dict):
        raise ConfigError("Klucz 'costs' musi być mapą klucz-wartość (dict)")

    costs = data["costs"]
    for key, expected_type in _REQUIRED_COSTS_KEYS.items():
        if key not in costs:
            raise ConfigError(f"Brak wymaganego klucza 'costs.{key}' w konfiguracji")
        if not isinstance(costs[key], expected_type):
            raise ConfigError(f"Klucz 'costs.{key}' ma niepoprawny typ")

    if "cache_dir" not in data:
        raise ConfigError("Brak wymaganego klucza 'cache_dir' w konfiguracji")
    if not isinstance(data["cache_dir"], str):
        raise ConfigError("Klucz 'cache_dir' musi być typu str")

    return data
