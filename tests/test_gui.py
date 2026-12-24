"""Run with: python -m pytest"""

import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gui.settings_file import save_settings, update_config_text
from gui.viewer import parse_fields
from src.config import ConfigError, load_config

SHIPPED = (Path(__file__).resolve().parent.parent / "config.yaml").read_text(encoding="utf-8")


def test_saving_keeps_the_notes():
    new = update_config_text(SHIPPED, {"location": "Gent", "battery": {"min_soc": 15, "start_soc": 60},
                                       "home": {"daily_use_kwh": 8.5}})
    data = yaml.safe_load(new)
    assert (data["location"], data["home"]["daily_use_kwh"]) == ("Gent", 8.5)
    assert (data["battery"]["min_soc"], data["battery"]["start_soc"], data["battery"]["max_soc"]) == (15, 60, 90)
    assert new.count("#") == SHIPPED.count("#")


def test_saving_adds_new_settings_to_an_old_file():
    old = "location: Deinze\nbattery:\n  count: 1\nsystem:\n  efficiency: 0.85\n"
    data = yaml.safe_load(update_config_text(old, {"battery": {"min_soc": 10}, "home": {"daily_use_kwh": 9},
                                                   "source": "open-meteo"}))
    assert data == {"location": "Deinze", "battery": {"count": 1, "min_soc": 10},
                    "system": {"efficiency": 0.85}, "home": {"daily_use_kwh": 9}, "source": "open-meteo"}


@pytest.mark.parametrize("town", ["Sint-Niklaas", "Liège", "No", "A: b # c"])
def test_saving_any_town(tmp_path, town):
    path = tmp_path / "config.yaml"
    path.write_text(SHIPPED, encoding="utf-8")
    save_settings(path, {"location": town})
    save_settings(path, {"location": town})
    assert yaml.safe_load(path.read_text(encoding="utf-8"))["location"] == town


def test_saving_unusual_layout():
    data = yaml.safe_load(update_config_text("battery: {count: 2}\n", {"battery": {"min_soc": 5}}))
    assert data == {"battery": {"count": 2, "min_soc": 5}}


def test_form():
    fields = {("home", "daily_use_kwh"): "8,5", ("battery", "count"): "2", ("battery", "start_soc"): "",
              ("solar_panel", "efficiency"): "22", (None, "location"): " Gent "}
    values, full = parse_fields(fields, load_config())
    assert values["home"]["daily_use_kwh"] == 8.5
    assert values["battery"] == {"count": 2, "start_soc": None}
    assert full["solar_panel"]["efficiency"] == 0.22
    assert full["location"] == "Gent"
    assert full["battery"]["max_soc"] == 90


def test_form_keeps_numbers_as_written():
    values, _ = parse_fields({("battery", "count"): "1", ("battery", "capacity_kwh_per_battery"): "10.0"},
                             load_config())
    assert repr(values) == "{'battery': {'count': 1, 'capacity_kwh_per_battery': 10.0}}"


@pytest.mark.parametrize("field, text", [(("battery", "count"), "two"), ((None, "location"), " "),
                                         (("battery", "min_soc"), "95")])
def test_form_mistakes(field, text):
    with pytest.raises(ConfigError):
        parse_fields({field: text}, load_config())
