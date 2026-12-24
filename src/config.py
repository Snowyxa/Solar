"""Configuration management for Solar Pipeline."""

import copy
import math
from pathlib import Path
from typing import Any, Dict

import yaml

# Always use the project folder, so the program also works from a scheduled task.
PROJECT_DIR = Path(__file__).resolve().parent.parent
CONFIG_FILE = PROJECT_DIR / "config.yaml"

SOURCES = ('tutiempo', 'open-meteo')

DEFAULT_CONFIG = {
    'source': 'tutiempo',
    'location': 'Deinze',
    'base_url': 'https://en.tutiempo.net',
    'fallback_url': 'https://en.tutiempo.net/solar-radiation/deinze.html',
    'max_retries': 3,
    'retry_delay': 2,
    'timeout': 10,
    'home': {
        'daily_use_kwh': 0,  # 0 = home energy part is off (config files from older versions)
    },
    'solar_panel': {
        'count': 8,
        'efficiency': 0.20,
        'area_per_panel_m2': 1.8,
    },
    'system': {
        'efficiency': 0.85,
    },
    'battery': {
        'count': 1,
        'capacity_kwh_per_battery': 10.0,
        'max_charge_rate_kw_per_battery': 5.0,
        'min_soc': 0,
        'max_soc': 100,
        'start_soc': None,  # None = start at min_soc
    }
}


class ConfigError(Exception):
    """A setting in config.yaml is wrong. The message is meant for the user."""


def _deep_merge(base: Dict[str, Any], updates: Dict[str, Any]) -> Dict[str, Any]:
    """Recursively merge two dicts so nested config keys override cleanly."""
    merged = copy.deepcopy(base)
    for key, value in updates.items():
        if isinstance(merged.get(key), dict):
            if value is None:  # section header with nothing under it
                continue
            if not isinstance(value, dict):
                raise ConfigError(f"'{key}' must be a section with indented settings under it.")
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def _number(config: dict, section: str, key: str, low: float, high: float = math.inf) -> float:
    value = config[section][key]
    name = f"{section}.{key}"
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ConfigError(f"{name} must be a number, but it is '{value}'. "
                          "Use a dot for decimals (1.8) and leave out units like % or kWh.")
    if not low <= value <= high:
        limit = f"{low:g} or more" if high == math.inf else f"between {low:g} and {high:g}"
        raise ConfigError(f"{name} must be {limit}, but it is {value}.")
    return value


def validate_config(config: Dict[str, Any]) -> Dict[str, Any]:
    """Check the numbers, so a typo gives a clear message and not a wrong forecast."""
    if config['source'] not in SOURCES:
        raise ConfigError(f"source must be {' or '.join(SOURCES)}, but it is '{config['source']}'.")
    _number(config, 'home', 'daily_use_kwh', 0)
    for key in ('count', 'area_per_panel_m2'):
        _number(config, 'solar_panel', key, 0)
    for key in ('count', 'capacity_kwh_per_battery', 'max_charge_rate_kw_per_battery'):
        _number(config, 'battery', key, 0)

    # Efficiency may be written as 0.20 or as 20 (percent).
    for section in ('solar_panel', 'system'):
        value = _number(config, section, 'efficiency', 0, 100)
        if value > 1:
            config[section]['efficiency'] = value / 100

    battery = config['battery']
    soc_keys = ['min_soc', 'max_soc']
    if battery['start_soc'] is not None:
        soc_keys.append('start_soc')
    for key in soc_keys:
        value = _number(config, 'battery', key, 0, 100)
        if 0 < value < 1:
            raise ConfigError(f"battery.{key} is a percentage. Write {value * 100:g}, not {value}.")
    if battery['min_soc'] >= battery['max_soc']:
        raise ConfigError(f"battery.min_soc ({battery['min_soc']}) must be lower than "
                          f"battery.max_soc ({battery['max_soc']}).")
    return config


def load_config() -> Dict[str, Any]:
    """Load config.yaml on top of the defaults. Raises ConfigError if it is wrong."""
    if not CONFIG_FILE.exists():
        print(f"Warning: {CONFIG_FILE} not found, using default settings")
        return validate_config(copy.deepcopy(DEFAULT_CONFIG))
    try:
        user_config = yaml.safe_load(CONFIG_FILE.read_text(encoding='utf-8-sig')) or {}
    except (yaml.YAMLError, UnicodeDecodeError) as e:
        raise ConfigError(f"config.yaml could not be read. Check the spaces and colons.\n{e}") from e
    if not isinstance(user_config, dict):
        raise ConfigError("config.yaml must contain lines like 'location: Deinze'.")
    return validate_config(_deep_merge(DEFAULT_CONFIG, user_config))
