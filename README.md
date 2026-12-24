# Solar Pipeline (GUI Version)

Solar forecast for the next 15 days, and a check if your home can run on solar and battery alone.

## Installation
You need Python 3.8 or newer.

```bash
pip install -r requirements.txt
```

## Usage
```bash
python main.py
```

A window opens and gets the forecast.

1. Fill in your numbers on the left.
2. Click **Save and update**.
3. Read the answer at the top.

| Button | What it does |
|--------|--------------|
| **Save and update** | Saves your numbers and gets a new forecast |
| **Try without saving** | Shows the result, but does not save your numbers |
| **Open report** | Opens the result in your browser |
| **Dark mode / Light mode** | Changes the look. It remembers your choice |

Optional:
- `python main.py --no-gui` runs without the window (for Task Scheduler)
- `python main.py --source open-meteo` tries the other forecast source
- `python main.py --soc 65` starts with the battery at 65%

## Configuration
You can change these in the window, or in `config.yaml`:

| Setting | Description |
|---------|-------------|
| `source` | **New:** where the forecast comes from (see below) |
| `location` | Your town |
| `home.daily_use_kwh` | **New:** kWh your home uses per day (0 = off) |
| `battery.min_soc` | **New:** lowest battery level (%) |
| `battery.max_soc` | **New:** highest battery level (%) |
| `battery.start_soc` | **New, optional:** battery level at the start of the first day (%). Default: `min_soc` |
| `battery.count` | Number of batteries |
| `battery.capacity_kwh_per_battery` | Storage per battery (kWh) |
| `battery.max_charge_rate_kw_per_battery` | Charge speed per battery (kW). Only used for "Battery charge" |
| `solar_panel.count` | Number of panels |
| `solar_panel.efficiency` | Panel efficiency (0.20 = 20%) |
| `solar_panel.area_per_panel_m2` | Size of one panel (m²) |
| `system.efficiency` | Inverter/wiring efficiency (only in `config.yaml`) |

An old `config.yaml` still works.

## Forecast source

| Source | Good to know |
|--------|--------------|
| `tutiempo` | The default, same as before |
| `open-meteo` | Free weather service, no account needed. Shows about 14 days |

The two can give different numbers. Try both, and keep the one closest to what your panels really make.

## How it works
Each day:
1. Solar goes to your home first.
2. Solar left over charges the battery up to `max_soc`. The rest goes to the grid.
3. Not enough solar? The battery helps down to `min_soc`. The rest comes from the grid.

It counts per day, not per hour, so you may still use a little grid power at night.

## Outputs

| File | Description |
|------|-------------|
| `data/solar_report.html` | **New:** visual report - open in browser |
| `data/prognosis/home_energy.csv` | **New:** battery level, to grid and from grid per day |
| `data/prognosis/battery_prognosis.csv` | Solar production and charge % per day |
| `data/extracted/` | Solar radiation per day and per hour |
| `data/history/` | Results from earlier runs |

**Updating?** Older versions mixed up days in the hourly file. Delete `data/history/extracted/hourly_detail.csv` once to start clean.

## Versions
- `GuiVersion`: this version, with a window and buttons.
- [`main`](https://github.com/Snowyxa/Solar/tree/main): the same, without a window. Good for automatic runs.
