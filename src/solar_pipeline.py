"""Solar Pipeline - Solar Radiation Scraper & Battery Prognosis Calculator"""

import requests
from bs4 import BeautifulSoup
from datetime import datetime, timedelta
import calendar
import re
import logging
import pandas as pd
import time
import hashlib
import json
from .config import DEFAULT_CONFIG, PROJECT_DIR, load_config
from .home_energy import calculate_home_energy, summarize_home_energy
from .open_meteo import fetch_open_meteo
from .report import generate_html_report
from .storage import write_snapshot_csv, upsert_history_csv

logger = logging.getLogger(__name__)

DATA_DIR = PROJECT_DIR / "data"
# Separate folders so it's obvious what's extracted vs calculated.
EXTRACTED_DIR = DATA_DIR / "extracted"   # parsed/cleaned data extracted from the website
PROGNOSIS_DIR = DATA_DIR / "prognosis"   # calculated battery prognosis output
HISTORY_DIR = DATA_DIR / "history"
HISTORY_EXTRACTED_DIR = HISTORY_DIR / "extracted"
HISTORY_PROGNOSIS_DIR = HISTORY_DIR / "prognosis"
REPORT_FILE = DATA_DIR / "solar_report.html"


def _setup_logging():
    """Log to screen and file (overwritten each run - history is in CSV files)."""
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(message)s',
        handlers=[
            logging.FileHandler(PROJECT_DIR / 'solar_pipeline.log', mode='w', encoding='utf-8'),
            logging.StreamHandler()
        ]
    )


def _config_hash(config: dict) -> str:
    """Stable hash for the parts of config that affect prognosis calculations."""
    relevant = {
        "location": config.get("location"),
        "solar_panel": config.get("solar_panel", {}),
        # Home energy settings do not change the prognosis, so they stay out of the hash.
        "battery": {k: v for k, v in config.get("battery", {}).items() if not k.endswith("_soc")},
        "system": config.get("system", {}),
    }
    payload = json.dumps(relevant, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha1(payload).hexdigest()[:12]


def fetch_html(url, max_retries, retry_delay, timeout):
    """Fetch HTML with retry logic"""
    for attempt in range(1, max_retries + 1):
        try:
            response = requests.get(url, headers={'User-Agent': 'Mozilla/5.0'}, timeout=timeout)
            response.raise_for_status()
            return response.text
        except requests.RequestException as e:
            if attempt < max_retries:
                time.sleep(retry_delay * attempt)
            else:
                logger.error(f"Failed to fetch data after {max_retries} attempts: {e}")
    return None


def find_url(location, base_url, fallback_url):
    """Find solar radiation URL for location"""
    location_lower = str(location).lower().replace(' ', '-')
    urls = [
        f"{base_url}/solar-radiation/{location_lower}.html",
        f"{base_url}/solar-radiation/{location_lower.replace('-', '_')}.html",
        f"{base_url}/solar-radiation/{location_lower.replace('-', '')}.html",
    ]
    
    for url in urls:
        html = fetch_html(url, 1, 1, 10)
        if html and ('solar' in html.lower() or 'radiation' in html.lower()):
            logger.info(f"Found: {url}")
            return url
    
    if fallback_url == DEFAULT_CONFIG['fallback_url'] and location_lower != 'deinze':
        # The default fallback page is Deinze: wrong numbers for any other town.
        logger.error(f"Tutiempo has no page for '{location}', or it cannot be reached.")
        return None
    
    logger.warning(f"WARNING: no forecast page found for '{location}'.")
    logger.warning(f"The numbers below are for the fallback page: {fallback_url}")
    return fallback_url


def parse_date(text, today, index, seen_dates):
    """Parse date from text with improved logic"""
    text_lower = text.lower()
    
    # Check for "today" or "tomorrow" first
    if 'today' in text_lower:
        date = today
        if date not in seen_dates:
            seen_dates.add(date)
            return date
    elif 'tomorrow' in text_lower:
        date = today + timedelta(days=1)
        if date not in seen_dates:
            seen_dates.add(date)
            return date
    
    # Look for month names and dates
    months = {
        'january': 1, 'february': 2, 'march': 3, 'april': 4, 'may': 5, 'june': 6,
        'july': 7, 'august': 8, 'september': 9, 'october': 10, 'november': 11, 'december': 12,
        'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'jun': 6,
        'jul': 7, 'aug': 8, 'sep': 9, 'oct': 10, 'nov': 11, 'dec': 12
    }
    
    # Try to find date patterns like "January 19" or "Feb 2"
    for month_name, month_num in months.items():
        if month_name in text_lower:
            # Look for day number near the month name
            # Pattern: month name followed by optional comma/space and 1-2 digit day
            pattern = rf'{re.escape(month_name)}\s*,?\s*(\d{{1,2}})'
            match = re.search(pattern, text_lower)
            if match:
                day = int(match.group(1))
                try:
                    # The page shows no year: pick the one closest to today. (The page can
                    # be a day behind this computer because of time zones.)
                    date = min((datetime(year, month_num, day)
                                for year in (today.year - 1, today.year, today.year + 1)
                                if (month_num, day) != (2, 29) or calendar.isleap(year)),
                               key=lambda d: abs(d - today))
                    if date not in seen_dates:
                        seen_dates.add(date)
                        return date
                except ValueError:
                    pass
    
    # Try to find date patterns like "2026-01-19" or "19/01/2026"
    date_patterns = [
        (r'(\d{4})-(\d{1,2})-(\d{1,2})', lambda m: datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)))),
        (r'(\d{1,2})/(\d{1,2})/(\d{4})', lambda m: datetime(int(m.group(3)), int(m.group(2)), int(m.group(1)))),
        (r'(\d{1,2})-(\d{1,2})-(\d{4})', lambda m: datetime(int(m.group(3)), int(m.group(2)), int(m.group(1)))),
    ]
    
    for pattern, parser in date_patterns:
        match = re.search(pattern, text)
        if match:
            try:
                date = parser(match)
                if date >= today:  # Only future dates
                    if date not in seen_dates:
                        seen_dates.add(date)
                        return date
            except (ValueError, IndexError):
                pass
    
    # Fallback: use index but ensure uniqueness
    fallback_date = today + timedelta(days=index)
    while fallback_date in seen_dates:
        index += 1
        fallback_date = today + timedelta(days=index)
    seen_dates.add(fallback_date)
    return fallback_date


def extract_forecast(html):
    """Extract daily and hourly forecast data with improved date parsing"""
    soup = BeautifulSoup(html, 'html.parser')
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    all_text = soup.get_text()
    
    daily_data = []
    hourly_data = []
    seen_dates = set()  # Track dates to avoid duplicates
    
    # Find all solar radiation totals - look for daily totals specifically
    # Pattern: "Total solar radiation:" followed by value and unit
    total_matches = list(re.finditer(
        r'Total\s+solar\s+radiation\s*:?\s*(\d+(?:\.\d+)?)\s*(wh|kwh|mj)\s*/?\s*m[²2]',
        all_text, re.IGNORECASE
    ))
    
    logger.info(f"Found {len(total_matches)} potential daily totals")
    
    # Also look for date headers in the HTML structure
    date_elements = soup.find_all(['h2', 'h3', 'h4', 'div', 'span'], 
                                  string=re.compile(r'(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|January|February|March|April|May|June|July|August|September|October|November|December|\d{1,2}[/-]\d{1,2})', re.IGNORECASE))
    
    # Create a mapping of positions to dates
    date_map = {}
    temp_seen = set()
    for elem in date_elements:
        text = elem.get_text()
        pos = all_text.find(text)
        if pos >= 0:
            parsed = parse_date(text, today, len(date_map), temp_seen)
            date_map[pos] = parsed
            seen_dates.add(parsed)
    
    # Track the last successfully parsed date for sequential fallback
    last_parsed_date = today - timedelta(days=1)  # Start one day before today
    
    for i, match in enumerate(total_matches):
        value = float(match.group(1))
        unit = match.group(2).lower()
        
        # Convert to kWh/m2
        if unit == 'kwh':
            value_kwh = value
        elif unit == 'mj':
            value_kwh = (value * 277.778) / 1000
        else:  # wh
            value_kwh = value / 1000
        
        # Get context for date parsing - look further back for date information
        # but never into the previous day's section.
        previous_end = total_matches[i - 1].end() if i > 0 else 0
        context_start = max(previous_end, match.start() - 3000)
        context = all_text[context_start:match.start()]
        
        # Try to find the closest date in the context
        parsed_date = None
        
        # First, check if there's a date element nearby
        match_pos = match.start()
        closest_date_pos = None
        closest_date = None
        for pos, date in date_map.items():
            if pos < match_pos and (closest_date_pos is None or pos > closest_date_pos):
                closest_date_pos = pos
                closest_date = date
        
        if closest_date:
            parsed_date = closest_date
        else:
            # Parse from context text - use last_parsed_date + 1 as fallback base
            fallback_index = max(0, (last_parsed_date - today).days + 1)
            parsed_date = parse_date(context, today, fallback_index, seen_dates)
        
        # Update last parsed date if this date is later
        if parsed_date > last_parsed_date:
            last_parsed_date = parsed_date
        
        # Always calculate day name from the parsed date (not from context)
        # This ensures accuracy - the date is the source of truth
        day_name = parsed_date.strftime('%A')
        
        # Only add if we haven't seen this date yet (or update existing)
        date_str = parsed_date.strftime('%Y-%m-%d')
        existing_idx = None
        for idx, record in enumerate(daily_data):
            if record['Date'] == date_str:
                existing_idx = idx
                break
        
        record = {
            'Date': date_str,
            'DayName': day_name,
            'SolarRadiation_kWh_m2': round(value_kwh, 6),
            'SolarRadiation_Wh_m2': round(value_kwh * 1000, 2),
            'Source': 'tutiempo.net',
            'FetchedAt': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        }
        
        if existing_idx is not None:
            # Update existing record (keep the one with higher radiation value)
            if value_kwh > daily_data[existing_idx]['SolarRadiation_kWh_m2']:
                daily_data[existing_idx] = record
        else:
            daily_data.append(record)
        
        # Extract hourly data for this date
        hourly_section = context[-2000:] if len(context) > 2000 else context
        hourly_matches = re.finditer(r'(\d{1,2}):(\d{2})\s*(\d+(?:\.\d+)?)\s*w/m[²2]', hourly_section, re.IGNORECASE)
        
        for h_match in hourly_matches:
            hour_value = float(h_match.group(3))
            hourly_data.append({
                'Date': date_str,
                'Time': f"{int(h_match.group(1)):02d}:{h_match.group(2)}",
                'SolarRadiation_W_m2': round(hour_value, 2),
                'SolarRadiation_Wh_m2': round(hour_value, 2),
                'Source': 'tutiempo.net',
                'FetchedAt': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            })
    
    # Sort by date and remove any duplicates
    daily_data.sort(key=lambda x: x['Date'])
    seen = set()
    unique_daily_data = []
    for record in daily_data:
        if record['Date'] not in seen:
            seen.add(record['Date'])
            unique_daily_data.append(record)
    
    # Verify dates are sequential and fix day names if needed
    if unique_daily_data:
        for i, record in enumerate(unique_daily_data):
            try:
                date_obj = datetime.strptime(record['Date'], '%Y-%m-%d')
                # Recalculate day name from date to ensure accuracy
                record['DayName'] = date_obj.strftime('%A')
                
            except ValueError:
                pass
    
    return unique_daily_data, hourly_data


def calculate_battery_prognosis(daily_data, config):
    """Calculate battery charge prognosis using user-friendly config values."""
    panel_cfg = config.get('solar_panel', {})
    battery_cfg = config.get('battery', {})
    system_eff = config.get('system', {}).get('efficiency', 0.85)
    
    panel_count = panel_cfg.get('count', 1)
    per_panel_area = panel_cfg.get('area_per_panel_m2', panel_cfg.get('area_m2', 1.0))
    # Efficiency should come from the manufacturer's datasheet.
    # Accept either fraction (0.20) or percent-like input (20 -> 0.20).
    panel_eff_raw = panel_cfg.get('efficiency', 0.20)
    try:
        panel_eff = float(panel_eff_raw)
    except (TypeError, ValueError):
        panel_eff = 0.20
    if panel_eff > 1.0 and panel_eff <= 100.0:
        panel_eff = panel_eff / 100.0
    total_panel_area = per_panel_area * panel_count
    per_panel_yield_factor = per_panel_area * panel_eff * system_eff
    
    battery_count = battery_cfg.get('count', 1)
    cap_per_batt = battery_cfg.get('capacity_kwh_per_battery', battery_cfg.get('capacity_kwh', 10.0))
    max_rate_per_batt = battery_cfg.get('max_charge_rate_kw_per_battery', battery_cfg.get('max_charge_rate_kw', 5.0))
    total_battery_capacity = cap_per_batt * battery_count
    total_charge_rate_kw = max_rate_per_batt * battery_count
    
    prognosis = []
    
    for record in daily_data:
        solar_rad = record['SolarRadiation_kWh_m2']
        
        # Per-panel yield for the day
        per_panel_yield = solar_rad * per_panel_yield_factor
        # Fleet-wide yield = per-panel yield * number of panels
        total_yield = per_panel_yield * panel_count
        
        # Battery chargeable energy capped by capacity and charge rate (assume ~8h effective charging)
        chargeable = min(total_battery_capacity, total_charge_rate_kw * 8, total_yield)
        charge_pct = (chargeable / total_battery_capacity * 100) if total_battery_capacity > 0 else 0
        
        prognosis.append({
            **record,
            'PanelCount': panel_count,
            'TotalPanelArea_m2': round(total_panel_area, 3),
            'PerPanelYield_kWh': round(per_panel_yield, 6),
            'TotalYield_kWh': round(total_yield, 6),
            'BatteryCount': battery_count,
            'BatteryCapacityTotal_kWh': round(total_battery_capacity, 6),
            'TotalChargeRate_kW': round(total_charge_rate_kw, 3),
            'Chargeable_kWh': round(chargeable, 6),
            'ChargePercentage': round(charge_pct, 2),
            'Production_kWh': round(total_yield, 2),
        })
    
    return prognosis


def _log_home_energy(home_data, config):
    """Show the home energy table and the short answer."""
    battery = config['battery']
    logger.info("")
    logger.info(f"HOME ENERGY: {config['home']['daily_use_kwh']:g} kWh per day | "
                f"battery between {battery['min_soc']:g}% and {battery['max_soc']:g}%")
    logger.info("-" * 62)
    logger.info(f"{'Date':<12} {'Day':<10} {'Solar':>8} {'Battery':>9} {'To grid':>9} {'From grid':>10}")
    logger.info(f"{'':<12} {'':<10} {'kWh':>8} {'end %':>9} {'kWh':>9} {'kWh':>10}")
    logger.info("-" * 62)
    for r in home_data:
        logger.info(f"{r['Date']:<12} {r['DayName']:<10} {r['Production_kWh']:>8.2f} "
                    f"{r['BatteryEnd_SOC']:>8.1f}% {r['ToGrid_kWh']:>9.2f} {r['FromGrid_kWh']:>10.2f}")
    logger.info("-" * 62)
    total = summarize_home_energy(home_data)
    logger.info(f"Only solar and battery? {total['Answer']}")
    logger.info(f"Own power: {total['OwnPower_pct']:.0f}% | From grid: {total['FromGrid_kWh']:.1f} kWh | "
                f"To grid: {total['ToGrid_kWh']:.1f} kWh")


def get_forecast(config):
    """Get (daily, hourly) rows from the chosen source. Empty when it fails."""
    def fetch(url):
        return fetch_html(url, config['max_retries'], config['retry_delay'], config['timeout'])

    if config['source'] == 'open-meteo':
        return fetch_open_meteo(config['location'], fetch)
    url = find_url(config['location'], config['base_url'], config['fallback_url'])
    html = fetch(url) if url else None
    return extract_forecast(html) if html else ([], [])


def run_pipeline(config=None):
    """Run complete pipeline: scrape -> calculate -> export"""
    _setup_logging()
    if config is None:
        config = load_config()
    
    location = config['location']
    logger.info(f"")
    logger.info(f"Solar Pipeline - {location}")
    logger.info("=" * 50)
    
    daily_data, hourly_data = get_forecast(config)
    if not daily_data:
        other = 'open-meteo' if config['source'] == 'tutiempo' else 'tutiempo'
        logger.error(f"No forecast data found. You can try the other source: python main.py --source {other}")
        return False
    
    # Calculate prognosis
    prognosis_data = calculate_battery_prognosis(daily_data, config)
    home_data = calculate_home_energy(prognosis_data, config)
    cfg_hash = _config_hash(config)
    for rec in prognosis_data:
        rec["ConfigHash"] = cfg_hash
    
    dates = [datetime.strptime(r['Date'], '%Y-%m-%d') for r in daily_data]
    if (dates[-1] - dates[0]).days + 1 != len(dates):
        logger.warning("WARNING: some days are missing in the forecast, so totals may be off.")

    # Write "latest snapshot" files.
    write_snapshot_csv(daily_data, EXTRACTED_DIR / "daily_forecast.csv")
    write_snapshot_csv(hourly_data, EXTRACTED_DIR / "hourly_detail.csv")
    write_snapshot_csv(prognosis_data, PROGNOSIS_DIR / "battery_prognosis.csv")
    if home_data:
        write_snapshot_csv(home_data, PROGNOSIS_DIR / "home_energy.csv")
    else:
        # Feature is off: do not leave an outdated file behind.
        (PROGNOSIS_DIR / "home_energy.csv").unlink(missing_ok=True)

    # Append to history (no redundant duplicates).
    upsert_history_csv(
        daily_data,
        HISTORY_EXTRACTED_DIR / "daily_forecast.csv",
        dedupe_subset=["Date", "SolarRadiation_kWh_m2", "SolarRadiation_Wh_m2", "Source"],
        sort_by=["Date", "FetchedAt"],
    )
    upsert_history_csv(
        hourly_data,
        HISTORY_EXTRACTED_DIR / "hourly_detail.csv",
        dedupe_subset=["Date", "Time", "SolarRadiation_W_m2", "SolarRadiation_Wh_m2", "Source"],
        sort_by=["Date", "Time", "FetchedAt"],
    )
    # For prognosis we dedupe on all computed fields + config hash (excluding FetchedAt so identical runs don't re-add).
    upsert_history_csv(
        prognosis_data,
        HISTORY_PROGNOSIS_DIR / "battery_prognosis.csv",
        dedupe_subset=[
            "Date",
            "DayName",
            "SolarRadiation_kWh_m2",
            "SolarRadiation_Wh_m2",
            "Source",
            "PanelCount",
            "TotalPanelArea_m2",
            "PerPanelYield_kWh",
            "TotalYield_kWh",
            "BatteryCount",
            "BatteryCapacityTotal_kWh",
            "TotalChargeRate_kW",
            "Chargeable_kWh",
            "ChargePercentage",
            "ConfigHash",
        ],
        sort_by=["Date", "FetchedAt", "ConfigHash"],
    )
    
    if home_data:
        upsert_history_csv(
            home_data,
            HISTORY_PROGNOSIS_DIR / "home_energy.csv",
            dedupe_subset=[k for k in home_data[0] if k != "FetchedAt"],
            sort_by=["Date", "FetchedAt"],
        )
    
    # Show results
    panel_cfg = config.get('solar_panel', {})
    battery_cfg = config.get('battery', {})
    
    logger.info(f"")
    logger.info(f"System: {panel_cfg.get('count', 1)} panels | {battery_cfg.get('count', 1)}x {battery_cfg.get('capacity_kwh_per_battery', 10)} kWh battery")
    logger.info(f"Forecast: {prognosis_data[0]['Date']} to {prognosis_data[-1]['Date']} ({len(prognosis_data)} days)")
    logger.info("-" * 50)
    logger.info(f"{'Date':<12} {'Day':<10} {'Solar':>8} {'Prod':>8} {'Charge':>8}")
    logger.info(f"{'':<12} {'':<10} {'kWh/m²':>8} {'kWh':>8} {'%':>8}")
    logger.info("-" * 50)
    
    total_production = 0
    for record in prognosis_data:
        total_production += record['Production_kWh']
        logger.info(f"{record['Date']:<12} {record['DayName']:<10} {record['SolarRadiation_kWh_m2']:>8.2f} {record['Production_kWh']:>8.2f} {record['ChargePercentage']:>7.1f}%")
    
    logger.info("-" * 50)
    avg_charge = sum(r['ChargePercentage'] for r in prognosis_data) / len(prognosis_data)
    best_day = max(prognosis_data, key=lambda x: x['ChargePercentage'])
    logger.info(f"Total production: {total_production:.1f} kWh | Avg charge: {avg_charge:.1f}%")
    logger.info(f"Best day: {best_day['Date']} ({best_day['DayName']}) - {best_day['ChargePercentage']:.1f}%")
    
    # Generate HTML report
    if home_data:
        _log_home_energy(home_data, config)
    report_path = generate_html_report(prognosis_data, home_data, config, location, REPORT_FILE)
    logger.info(f"Report: {report_path}")
    logger.info("=" * 50)
    
    return True
