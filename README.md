# Solar Pipeline (GUI Version)

Solar forecast for the next 15 days, and a check if your home can run on solar and battery alone.

You get a window with your settings, the answer, a chart and tables.

## Start
1. Install [Python](https://www.python.org/downloads/) 3.10 or newer.
2. [Download the ZIP](https://github.com/Snowyxa/Solar/archive/refs/heads/GuiVersion.zip) and unzip it.
3. Open a terminal in that folder and run:
   ```bash
   pip install -r requirements.txt
   ```

## Usage
```bash
python main.py
```

A window opens and gets the forecast. Change your numbers on the left, then click a button:

| Button | What it does |
|--------|--------------|
| **Save and update** | Saves your numbers and gets a new forecast |
| **Try without saving** | Shows the result, but does not save your numbers |
| **Open report** | Opens the result in your browser |
| **Dark mode / Light mode** | Changes the look |

`python main.py --no-gui` runs without the window (for Task Scheduler).

## Settings
Change these in the window or in `config.yaml`. In the file, use a dot for decimals: `1.8`.

| Setting | Description |
|---------|-------------|
| `home.daily_use_kwh` | kWh your home uses per day (0 = off) |
| `battery.min_soc` | Lowest battery level (%) |
| `battery.max_soc` | Highest battery level (%) |
| `battery.start_soc` | Optional: battery level at the start of the first day (%). Default: `min_soc` |
| `battery.count` | Number of batteries |
| `battery.capacity_kwh_per_battery` | Storage per battery (kWh) |
| `battery.max_charge_rate_kw_per_battery` | Charge speed per battery (kW). Only used for "Battery charge" |
| `solar_panel.count` | Number of panels |
| `solar_panel.efficiency` | Panel efficiency (0.20 = 20%) |
| `solar_panel.area_per_panel_m2` | Size of one panel (m²) |
| `system.efficiency` | What is left after inverter and cable losses (0.85 = 85%). Only in `config.yaml` |
| `location` | Your town |
| `source` | Where the forecast comes from: `tutiempo` (default) or `open-meteo` |

The two sources can give different numbers. Try both, and keep the one closest to what your panels really make.

To try something for one run only:
- `python main.py --soc 65` starts with the battery at 65%
- `python main.py --source open-meteo` uses the other source

## How it works
Each day:
1. Solar goes to your home first.
2. Solar left over charges the battery up to `max_soc`. The rest goes to the grid.
3. Not enough solar? The battery helps down to `min_soc`. The rest comes from the grid.

The battery level at the end of a day is the start of the next day.

It counts per day, not per hour, so you may still use a little grid power at night.

## Results
Everything is saved in the `data` folder. You can open the CSV files in Excel.

| File | What is in it |
|------|---------------|
| `solar_report.html` | The report |
| `prognosis/home_energy.csv` | Battery level, to grid and from grid per day |
| `prognosis/battery_prognosis.csv` | Solar production and battery charge per day |
| `extracted/` | Solar radiation per day and per hour |
| `history/` | Results from earlier runs |

## Updating from an older version
1. Save a copy of your `config.yaml` and your `data` folder.
2. Download the new version and fill in your numbers again.
3. Want to keep your history? Copy your `data` folder back, but delete `data/history/extracted/hourly_detail.csv`. Older versions mixed up days in that file.

Do not need a window? See the [no GUI version](https://github.com/Snowyxa/Solar/tree/main).
