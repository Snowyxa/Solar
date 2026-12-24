"""Optional forecast source: open-meteo.com (free, no account needed)."""

import json
import logging
from datetime import datetime
from urllib.parse import urlencode

logger = logging.getLogger(__name__)

SEARCH_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
SOURCE_NAME = "open-meteo.com"


def fetch_open_meteo(location, fetch):
    """Return (daily, hourly) rows, in the same layout as the tutiempo source.

    `fetch` takes a URL and returns the text, or None when it fails.
    """
    place = _find_place(str(location), fetch)
    if place is None:
        return [], []
    logger.info(f"Found: {', '.join(filter(None, (place['name'], place.get('admin1'), place.get('country'))))}")

    text = fetch(FORECAST_URL + "?" + urlencode({
        'latitude': place['latitude'],
        'longitude': place['longitude'],
        'hourly': 'shortwave_radiation',
        'timezone': 'auto',
        'forecast_days': 16,
    }))
    if text is None:
        return [], []
    return _parse_forecast(json.loads(text)['hourly'])


def _find_place(location, fetch):
    # "new-york" is how tutiempo writes it; this service wants "new york".
    for name in dict.fromkeys((location, location.replace('-', ' '))):
        text = fetch(SEARCH_URL + "?" + urlencode({'name': name, 'count': 1, 'language': 'en'}))
        if text is None:
            return None
        results = json.loads(text).get('results')
        if results:
            return results[0]
    logger.error(f"open-meteo.com does not know the place '{location}'. Check 'location' in config.yaml.")
    return None


def _parse_forecast(hours):
    fetched_at = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    by_day = {}
    for stamp, watt in zip(hours['time'], hours['shortwave_radiation']):
        date, clock = stamp.split('T')
        by_day.setdefault(date, []).append((clock, watt))

    daily, hourly = [], []
    for date, values in sorted(by_day.items()):
        if any(watt is None for _, watt in values):
            break  # the last days are not complete yet
        total = sum(watt for _, watt in values)  # W/m2 during one hour = Wh/m2
        daily.append({
            'Date': date,
            'DayName': datetime.strptime(date, '%Y-%m-%d').strftime('%A'),
            'SolarRadiation_kWh_m2': round(total / 1000, 6),
            'SolarRadiation_Wh_m2': round(total, 2),
            'Source': SOURCE_NAME,
            'FetchedAt': fetched_at,
        })
        hourly.extend({
            'Date': date,
            'Time': clock,
            'SolarRadiation_W_m2': round(watt, 2),
            'SolarRadiation_Wh_m2': round(watt, 2),
            'Source': SOURCE_NAME,
            'FetchedAt': fetched_at,
        } for clock, watt in values if watt > 0)
    return daily, hourly
