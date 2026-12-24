# Solar Pipeline

Solar forecast for the next 15 days, and a check if your home can run on solar and battery alone.

## Installation
```bash
pip install -r requirements.txt
```

## Usage
```bash
python main.py
```

Then open `data/solar_report.html` in your browser. It has a dark mode button.

Optional:
- `python main.py --open` opens the report for you
- `python main.py --source open-meteo` tries the other forecast source
- `python main.py --soc 65` starts with the battery at 65%

## Configuration
Edit `config.yaml`:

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
| `solar_panel.count` | Number of panels |
| `solar_panel.efficiency` | Panel efficiency (0.20 = 20%) |
| `solar_panel.area_per_panel_m2` | Size of one panel (m²) |
| `system.efficiency` | Inverter/wiring efficiency |

An old `config.yaml` still works. Add the new settings to see the home energy part.

## Forecast source
You can choose where the forecast comes from, with `source` in `config.yaml`:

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
| `data/solar_report.html` | **Visual report** - open in browser |
| `data/prognosis/home_energy.csv` | **New:** battery level, to grid and from grid per day |
| `data/prognosis/battery_prognosis.csv` | Solar production and charge % per day |
| `data/extracted/` | Solar radiation per day and per hour |
| `data/history/` | Results from earlier runs |

**Updating?** Older versions mixed up days in the hourly file. Delete `data/history/extracted/hourly_detail.csv` once to start clean.

## Versions
- `main`: this version, without a window. Good for automatic runs.
- [`GuiVersion`](https://github.com/Snowyxa/Solar/tree/GuiVersion): the same, with a window and buttons.
