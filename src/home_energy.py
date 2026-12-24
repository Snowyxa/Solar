"""Home energy balance: can the home run on solar and battery alone?

For each day, in this order:
  1. Solar power feeds the home.
  2. Solar left over charges the battery, up to max_soc. The rest goes to the grid.
  3. Solar too low? The battery helps, down to min_soc. The rest comes from the grid.

The battery level at the end of a day is the starting level of the next day.
"""

from __future__ import annotations

# Smaller amounts than this (kWh) are rounding noise, not real grid use.
_TINY = 1e-6


def calculate_home_energy(prognosis_data: list[dict], config: dict) -> list[dict]:
    """Return one row per day. Empty when home.daily_use_kwh is not set or 0."""
    need = config.get('home', {}).get('daily_use_kwh') or 0
    if need <= 0:
        return []

    battery = config['battery']
    capacity = battery['count'] * battery['capacity_kwh_per_battery']
    min_level = capacity * battery['min_soc'] / 100
    max_level = capacity * battery['max_soc'] / 100
    start_soc = battery.get('start_soc')
    if start_soc is None:
        start_soc = battery['min_soc']
    level = capacity * start_soc / 100

    def soc(kwh: float) -> float:
        return round(kwh / capacity * 100, 1) if capacity > 0 else 0.0

    rows = []
    for day in prognosis_data:
        solar = _production(day, config)
        start_level = level

        solar_to_home = min(solar, need)
        surplus = solar - solar_to_home
        shortage = need - solar_to_home

        charge = min(surplus, max(0.0, max_level - level))
        discharge = min(shortage, max(0.0, level - min_level))
        to_grid = surplus - charge
        from_grid = shortage - discharge
        level += charge - discharge

        rows.append({
            'Date': day['Date'],
            'DayName': day['DayName'],
            'Production_kWh': round(solar, 2),
            'HomeUse_kWh': round(need, 2),
            'SolarToHome_kWh': round(solar_to_home, 2),
            'BatteryCharge_kWh': round(charge, 2),
            'BatteryDischarge_kWh': round(discharge, 2),
            'BatteryStart_SOC': soc(start_level),
            'BatteryEnd_SOC': soc(level),
            'ToGrid_kWh': round(to_grid, 2),
            'FromGrid_kWh': round(from_grid, 2),
            'GridFree': 'yes' if from_grid < _TINY else 'no',
            'Source': day.get('Source', ''),
            'FetchedAt': day.get('FetchedAt', ''),
        })
    return rows


def _production(day: dict, config: dict) -> float:
    """Unrounded production, so rounding errors do not add up over the days."""
    panel = config['solar_panel']
    return (day['SolarRadiation_kWh_m2'] * panel['count'] * panel['area_per_panel_m2']
            * panel['efficiency'] * config['system']['efficiency'])


def headline(total: dict) -> tuple[str, str]:
    """The answer in plain words: (title, one sentence)."""
    days = total['Days']
    grid_days = days - total['GridFreeDays']
    if grid_days == 0:
        return "Yes, solar and battery are enough", f"No grid power needed for the next {days} days."
    if grid_days == days:
        return "No, you still need the grid", f"You need some grid power on all {days} days."
    return "No, you still need the grid", f"You need grid power on {grid_days} of the next {days} days."


def summarize_home_energy(rows: list[dict]) -> dict:
    """Totals over all days, plus the short answer to "can I live off-grid?"."""
    days = len(rows)
    grid_free_days = sum(r['GridFree'] == 'yes' for r in rows)
    home_use = sum(r['HomeUse_kWh'] for r in rows)
    from_grid = sum(r['FromGrid_kWh'] for r in rows)
    first_grid_day = next((r for r in rows if r['GridFree'] == 'no'), None)

    if first_grid_day is None:
        answer = f"YES - solar and battery cover all {days} days"
    else:
        answer = (f"NO - grid power is needed on {days - grid_free_days} of {days} days "
                  f"(first: {first_grid_day['DayName']} {first_grid_day['Date']})")
    return {
        'Days': days,
        'GridFreeDays': grid_free_days,
        'HomeUse_kWh': home_use,
        'Production_kWh': sum(r['Production_kWh'] for r in rows),
        'FromGrid_kWh': from_grid,
        'ToGrid_kWh': sum(r['ToGrid_kWh'] for r in rows),
        'OwnPower_pct': (1 - from_grid / home_use) * 100 if home_use else 0.0,
        'Answer': answer,
    }
