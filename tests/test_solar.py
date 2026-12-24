"""Run with: python -m pytest"""

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import config as config_module
from src import solar_pipeline
from src.config import ConfigError, load_config
from src.home_energy import calculate_home_energy, summarize_home_energy
from src.open_meteo import fetch_open_meteo
from src.storage import upsert_history_csv


@pytest.fixture
def write_config(tmp_path, monkeypatch):
    path = tmp_path / "config.yaml"
    monkeypatch.setattr(config_module, "CONFIG_FILE", path)

    def write(text):
        path.write_text(text, encoding="utf-8")
        return load_config()
    return write


def simulate(solar_per_day, need=10, **battery):
    """Panels are set up so that 1 kWh/m2 of sun gives exactly 1 kWh."""
    config = {
        "home": {"daily_use_kwh": need},
        "solar_panel": {"count": 1, "area_per_panel_m2": 1, "efficiency": 1},
        "system": {"efficiency": 1},
        "battery": {"count": 1, "capacity_kwh_per_battery": 10, "min_soc": 20,
                    "max_soc": 90, "start_soc": None, **battery},
    }
    days = [{"Date": f"2026-06-{i:02d}", "DayName": "Day", "SolarRadiation_kWh_m2": s}
            for i, s in enumerate(solar_per_day, 1)]
    return calculate_home_energy(days, config)


# --- Home energy rules -----------------------------------------------------

def test_battery_at_max_sends_rest_to_grid():
    day = simulate([15], start_soc=90)[0]
    assert (day["ToGrid_kWh"], day["FromGrid_kWh"], day["BatteryEnd_SOC"]) == (5, 0, 90)


def test_battery_fills_to_max_first_then_grid():
    day = simulate([15], start_soc=70)[0]
    assert (day["BatteryCharge_kWh"], day["ToGrid_kWh"], day["BatteryEnd_SOC"]) == (2, 3, 90)


def test_battery_covers_shortage():
    day = simulate([6], start_soc=90)[0]
    assert (day["BatteryDischarge_kWh"], day["FromGrid_kWh"], day["BatteryEnd_SOC"]) == (4, 0, 50)
    assert day["GridFree"] == "yes"


def test_battery_stops_at_min_then_grid():
    day = simulate([6], start_soc=40)[0]
    assert (day["BatteryDischarge_kWh"], day["FromGrid_kWh"], day["BatteryEnd_SOC"]) == (2, 2, 20)
    assert day["GridFree"] == "no"


def test_battery_at_min_takes_shortage_from_grid():
    day = simulate([6])[0]
    assert (day["BatteryStart_SOC"], day["FromGrid_kWh"], day["BatteryEnd_SOC"]) == (20, 4, 20)


def test_level_carries_over_and_energy_adds_up():
    rows = simulate([14, 3, 25, 0, 0, 10], start_soc=50)
    for before, after in zip(rows, rows[1:]):
        assert before["BatteryEnd_SOC"] == after["BatteryStart_SOC"]
    for r in rows:
        assert 20 <= r["BatteryEnd_SOC"] <= 90
        energy_in = r["Production_kWh"] + r["BatteryDischarge_kWh"] + r["FromGrid_kWh"]
        energy_out = r["HomeUse_kWh"] + r["BatteryCharge_kWh"] + r["ToGrid_kWh"]
        assert energy_in == pytest.approx(energy_out)


def test_start_outside_the_limits():
    below = simulate([6], start_soc=5)[0]
    assert (below["BatteryDischarge_kWh"], below["FromGrid_kWh"]) == (0, 4)
    above = simulate([15], start_soc=100)[0]
    assert (above["BatteryCharge_kWh"], above["ToGrid_kWh"]) == (0, 5)


def test_no_battery():
    rows = simulate([15, 6], count=0)
    assert [(r["ToGrid_kWh"], r["FromGrid_kWh"]) for r in rows] == [(5, 0), (0, 4)]


def test_answer():
    assert summarize_home_energy(simulate([12, 12]))["Answer"].startswith("YES")
    no = summarize_home_energy(simulate([12, 0]))
    assert no["Answer"].startswith("NO") and "1 of 2" in no["Answer"]
    assert no["OwnPower_pct"] == pytest.approx(60)


# --- Settings --------------------------------------------------------------

def test_old_config_still_works(write_config):
    config = write_config("solar_panel:\n  count: 7\nbattery:\n  count: 1\n")
    assert config["solar_panel"]["count"] == 7
    assert calculate_home_energy([], config) == []


def test_efficiency_as_percent(write_config):
    config = write_config("solar_panel:\n  efficiency: 20\nsystem:\n  efficiency: 85\n")
    assert config["solar_panel"]["efficiency"] == 0.2
    assert config["system"]["efficiency"] == 0.85


@pytest.mark.parametrize("text, message", [
    ("home:\n  daily_use_kwh: 8,5\n", "home.daily_use_kwh"),
    ("home:\n  daily_use_kwh: -1\n", "0 or more"),
    ("battery:\n  min_soc: 90\n  max_soc: 20\n", "lower than"),
    ("battery:\n  max_soc: 120\n", "between 0 and 100"),
    ("battery:\n  min_soc: 0.2\n", "Write 20"),
    ("battery: 10\n", "section"),
    ("source: google\n", "tutiempo or open-meteo"),
    ("battery:\n count: 1\n   min_soc: 3\n", "could not be read"),
])
def test_wrong_settings_give_clear_message(write_config, text, message):
    with pytest.raises(ConfigError, match=message):
        write_config(text)


def test_shipped_config_is_valid():
    assert load_config()["home"]["daily_use_kwh"] > 0


# --- Forecast page and files -----------------------------------------------

def fake_page(first_day, days=3):
    html = "<h2>Solar radiation</h2>"
    for i in range(days):
        date = first_day + timedelta(days=i)
        name = ["Today", "Tomorrow"][i] if i < 2 else date.strftime("%A")
        hours = "".join(f"<div><span>{h}:00</span><span><strong>{100 + i}</strong> w/m<sup>2</sup></span></div>"
                        for h in (11, 12, 13))
        html += (f"<div><div>{name} <span>{date:%B} {date.day}</span></div></div><div>{hours}"
                 f"<div>Total solar radiation: <strong>{3 * (100 + i)} wh/m<sup>2</sup></strong>.</div></div>")
    return html


@pytest.mark.parametrize("offset", [0, -1])  # -1: the website is still on yesterday
def test_each_day_gets_only_its_own_hours(offset):
    first = datetime.now() + timedelta(days=offset)
    daily, hourly = solar_pipeline.extract_forecast(fake_page(first))
    assert [d["Date"] for d in daily] == [f"{first + timedelta(days=i):%Y-%m-%d}" for i in range(3)]
    for day in daily:
        hours = [h["SolarRadiation_Wh_m2"] for h in hourly if h["Date"] == day["Date"]]
        assert len(hours) == 3
        assert sum(hours) == pytest.approx(day["SolarRadiation_Wh_m2"])


def test_unknown_town_never_shows_deinze(monkeypatch):
    monkeypatch.setattr(solar_pipeline, "fetch_html", lambda *a: None)
    default = config_module.DEFAULT_CONFIG
    args = default["base_url"], default["fallback_url"]
    assert solar_pipeline.find_url("Nowhere", *args) is None
    assert solar_pipeline.find_url("Deinze", *args) == default["fallback_url"]


def fake_open_meteo(url):
    """Two complete days, and a third one that has no numbers yet at the end."""
    if "geocoding" in url:
        known = "name=New+York" in url
        return json.dumps({"results": [{"name": "New York", "latitude": 1, "longitude": 2}]} if known else {})
    times = [f"2026-06-{day:02d}T{hour:02d}:00" for day in (1, 2, 3) for hour in range(24)]
    watts = [500 if t.endswith(("T12:00", "T13:00")) else 0 for t in times]
    watts[-3:] = [None] * 3
    return json.dumps({"hourly": {"time": times, "shortwave_radiation": watts}})


def test_open_meteo_uses_only_complete_days():
    daily, hourly = fetch_open_meteo("New-York", fake_open_meteo)
    assert [d["Date"] for d in daily] == ["2026-06-01", "2026-06-02"]
    assert [d["SolarRadiation_kWh_m2"] for d in daily] == [1, 1]
    assert len(hourly) == 4
    assert set(daily[0]) == set(solar_pipeline.extract_forecast(fake_page(datetime.now()))[0][0])


def test_open_meteo_problems_give_no_data():
    assert fetch_open_meteo("Nowhere", fake_open_meteo) == ([], [])
    assert fetch_open_meteo("Deinze", lambda url: None) == ([], [])


def test_damaged_history_is_kept(tmp_path):
    path = tmp_path / "history.csv"
    path.write_text('a,b\n1,2\n1,2,3,4\n')
    upsert_history_csv([{"a": 5, "b": 6}], path, dedupe_subset=["a"])
    assert "1,2,3,4" in (tmp_path / "history.csv.damaged").read_text()
    assert len(pd.read_csv(path)) == 1


@pytest.fixture
def offline(tmp_path, monkeypatch):
    """Run the whole pipeline without internet, writing to a temporary folder."""
    monkeypatch.setattr(solar_pipeline, "_setup_logging", lambda: None)
    monkeypatch.setattr(solar_pipeline, "fetch_html", lambda *a: fake_page(datetime.now()))
    for name in ("EXTRACTED_DIR", "PROGNOSIS_DIR", "HISTORY_EXTRACTED_DIR", "HISTORY_PROGNOSIS_DIR"):
        monkeypatch.setattr(solar_pipeline, name, tmp_path / name)
    monkeypatch.setattr(solar_pipeline, "REPORT_FILE", tmp_path / "report.html")
    return tmp_path


def test_full_run_twice(offline, write_config):
    config = write_config("home:\n  daily_use_kwh: 5\n")
    assert solar_pipeline.run_pipeline(config) and solar_pipeline.run_pipeline(config)
    assert len(pd.read_csv(offline / "PROGNOSIS_DIR" / "home_energy.csv")) == 3
    assert len(pd.read_csv(offline / "HISTORY_PROGNOSIS_DIR" / "home_energy.csv")) == 3
    assert "What powers your home" in (offline / "report.html").read_text(encoding="utf-8")


def test_full_run_without_home_use(offline, write_config):
    assert solar_pipeline.run_pipeline(write_config("location: Deinze\n"))
    assert not (offline / "PROGNOSIS_DIR" / "home_energy.csv").exists()
    assert "What powers your home" not in (offline / "report.html").read_text(encoding="utf-8")
