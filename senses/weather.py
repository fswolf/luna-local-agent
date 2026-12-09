"""The weather, from Open-Meteo: free, no account, no API key.

    weather.location   "Lacombe, Alberta" or "52.47,-113.73" - where you are
    weather.units      metric (°C, km/h, mm) or imperial (°F, mph, inches)

The weather tool answers for any place; with weather.location set she also
knows today's weather without asking (a line in her situation, refreshed
every half hour), so "should I take an umbrella?" and a mention of the snow
in her good-morning just work.

Open-Meteo (open-meteo.com) is run on donations and forecasts from the
national weather services. Places are found with its geocoding API, and
remembered here for the session.
"""
import re
import threading
import time

import config
from core import logbook

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
TIMEOUT = 8
CACHE_SECONDS = 1800

_lock = threading.Lock()
_places = {}                     # what was asked -> place dict
_cache = {}                      # (lat, lon, units) -> (at, data)

# WMO weather codes (open-meteo.com/en/docs)
CODES = {
    0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "freezing fog",
    51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 56: "light freezing drizzle", 57: "freezing drizzle",
    61: "light rain", 63: "rain", 65: "heavy rain", 66: "light freezing rain", 67: "freezing rain",
    71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains", 80: "light showers", 81: "showers",
    82: "heavy showers", 85: "light snow showers", 86: "heavy snow showers", 95: "thunderstorms",
    96: "thunderstorms with hail", 99: "thunderstorms with heavy hail",
}


def _units():
    imperial = str(getattr(config, "WEATHER_UNITS", "metric")).lower().startswith("imp")
    return ({"temperature_unit": "fahrenheit", "wind_speed_unit": "mph", "precipitation_unit": "inch"}
            if imperial else {}), ("°F", "mph", "in") if imperial else ("°C", "km/h", "mm")


def _get(url, params):
    import requests
    r = requests.get(url, params=params, timeout=TIMEOUT, headers={"User-Agent": "Luna (weather)"})
    r.raise_for_status()
    return r.json()


class NoPlace(ValueError):
    pass


def place(text=None):
    """{"name", "lat", "lon"} for what was asked, or weather.location."""
    text = str(text or getattr(config, "WEATHER_LOCATION", "") or "").strip()
    if not text:
        raise NoPlace("no place given and weather.location isn't set")
    m = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*", text)
    if m:
        return {"name": text, "lat": float(m.group(1)), "lon": float(m.group(2))}
    key = text.lower()
    with _lock:
        if key in _places:
            return _places[key]
    # "Lacombe, Alberta": search the name, then prefer the region/country given
    name, _, rest = text.partition(",")
    results = (_get(GEOCODE_URL, {"name": name.strip(), "count": 10, "language": "en", "format": "json"})
               .get("results") or [])
    if not results:
        raise NoPlace(f"couldn't find a place called {text!r}")
    want = [w.strip().lower() for w in rest.split(",") if w.strip()]

    def fits(r):
        where = " ".join(str(r.get(k) or "") for k in ("admin1", "admin2", "country", "country_code")).lower()
        return all(w in where or (len(w) == 2 and w == str(r.get("country_code", "")).lower()) for w in want)

    best = next((r for r in results if fits(r)), results[0])
    found = {"name": ", ".join(str(best[k]) for k in ("name", "admin1", "country") if best.get(k)),
             "lat": float(best["latitude"]), "lon": float(best["longitude"])}
    with _lock:
        _places[key] = found
    return found


def forecast(where, days=7):
    """Open-Meteo's answer for a place (cached half an hour)."""
    params, _ = _units()
    key = (round(where["lat"], 3), round(where["lon"], 3), tuple(sorted(params.items())), days)
    with _lock:
        hit = _cache.get(key)
        if hit and time.time() - hit[0] < CACHE_SECONDS:
            return hit[1]
    data = _get(FORECAST_URL, {
        "latitude": where["lat"], "longitude": where["lon"], "timezone": "auto", "forecast_days": days,
        "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m,wind_gusts_10m,"
                   "relative_humidity_2m,precipitation,is_day",
        "hourly": "temperature_2m,precipitation_probability,weather_code",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,"
                 "precipitation_sum,snowfall_sum,wind_speed_10m_max,wind_gusts_10m_max,sunrise,sunset,uv_index_max",
        **params})
    with _lock:
        _cache[key] = (time.time(), data)
    return data


# ---------------------------------------------------------------------------
# Words
# ---------------------------------------------------------------------------
def _n(v, digits=0):
    if v is None:
        return "?"
    v = round(float(v), digits)
    return f"{v:.{digits}f}" if digits else str(int(v))


def _word(code):
    return CODES.get(int(code) if code is not None else -1, "unknown")


def _now(data):
    deg, speed, _amount = _units()[1]
    c = data.get("current") or {}
    bits = [f"{_n(c.get('temperature_2m'))}{deg}"]
    feels = c.get("apparent_temperature")
    if feels is not None and abs(float(feels) - float(c.get("temperature_2m") or 0)) >= 2:
        bits.append(f"feels like {_n(feels)}{deg}")
    bits.append(_word(c.get("weather_code")))
    if c.get("wind_speed_10m") is not None:
        wind = f"wind {_n(c['wind_speed_10m'])} {speed}"
        if c.get("wind_gusts_10m") and float(c["wind_gusts_10m"]) >= float(c["wind_speed_10m"]) + 10:
            wind += f", gusts {_n(c['wind_gusts_10m'])}"
        bits.append(wind)
    if c.get("relative_humidity_2m") is not None:
        bits.append(f"humidity {_n(c['relative_humidity_2m'])}%")
    return ", ".join(bits)


def _day(data, i, label=None):
    deg, speed, amount = _units()[1]
    d = data.get("daily") or {}
    get = lambda k: (d.get(k) or [None] * (i + 1))[i] if len(d.get(k) or []) > i else None  # noqa: E731
    day = label or time.strftime("%a %b %d", time.strptime(get("time"), "%Y-%m-%d"))
    bits = [f"{_word(get('weather_code'))}, {_n(get('temperature_2m_max'))}{deg} / {_n(get('temperature_2m_min'))}{deg}"]
    chance = get("precipitation_probability_max")
    if chance:
        bits.append(f"{_n(chance)}% chance of precipitation")
    snow = get("snowfall_sum")
    rain = get("precipitation_sum")
    if snow:
        bits.append(f"snow {_n(snow, 1)} {'in' if amount == 'in' else 'cm'}")
    elif rain:
        bits.append(f"{_n(rain, 1)} {amount}")
    if get("wind_gusts_10m_max") and float(get("wind_gusts_10m_max")) >= (40 if speed == "km/h" else 25):
        bits.append(f"gusts to {_n(get('wind_gusts_10m_max'))} {speed}")
    return f"{day}: " + ", ".join(bits)


def _hours(data, count=12):
    deg = _units()[1][0]
    h = data.get("hourly") or {}
    times = h.get("time") or []
    now = (data.get("current") or {}).get("time") or ""
    start = next((i for i, t in enumerate(times) if t >= now[:13]), 0)
    rows = []
    for i in range(start, min(start + count, len(times)), 3):
        chance = (h.get("precipitation_probability") or [None] * len(times))[i]
        rows.append(f"{times[i][11:16]} {_n((h.get('temperature_2m') or [None] * len(times))[i])}{deg} "
                    f"{_word((h.get('weather_code') or [None] * len(times))[i])}"
                    + (f" ({_n(chance)}%)" if chance else ""))
    return "; ".join(rows)


def report(where_text=None, when="today"):
    """The weather as text for her."""
    where = place(where_text)
    when = str(when or "today").lower()
    days = 7 if when in ("week", "7 days", "weekend") else 3
    data = forecast(where, days)
    d = data.get("daily") or {}
    lines = [f"Weather for {where['name']} (Open-Meteo, local time):"]
    if when in ("now", "today", "hours", "tonight"):
        lines.append("Now: " + _now(data))
        if d.get("time"):
            lines.append(_day(data, 0, "Today"))
        lines.append("Next hours: " + _hours(data))
        if d.get("sunrise") and d.get("sunset"):
            lines.append(f"Sunrise {d['sunrise'][0][11:16]}, sunset {d['sunset'][0][11:16]}")
    elif when == "tomorrow":
        lines.append(_day(data, 1, "Tomorrow"))
    else:
        lines.append("Now: " + _now(data))
        for i in range(len(d.get("time") or [])):
            lines.append(_day(data, i, "Today" if i == 0 else "Tomorrow" if i == 1 else None))
    return "\n".join(lines)


_refreshing = threading.Event()


def _refresh():
    try:
        forecast(place(), 3)
    except Exception as e:
        logbook.debug("weather", "refresh failed: %s", e)
    finally:
        _refreshing.clear()


def situation():
    """One line for her situation, with weather.location set. Never waits on
    the network: it uses what's cached and refreshes in the background."""
    text = str(getattr(config, "WEATHER_LOCATION", "") or "").strip()
    if not text:
        return ""
    params, _ = _units()
    with _lock:
        where = _places.get(text.lower())
        if where is None and re.fullmatch(r"\s*-?[\d.]+\s*,\s*-?[\d.]+\s*", text):
            where = place(text)
        key = where and (round(where["lat"], 3), round(where["lon"], 3), tuple(sorted(params.items())), 3)
        hit = _cache.get(key) if key else None
    if (hit is None or time.time() - hit[0] >= CACHE_SECONDS) and not _refreshing.is_set():
        _refreshing.set()
        threading.Thread(target=_refresh, daemon=True, name="weather").start()
    if hit is None or time.time() - hit[0] > 3 * CACHE_SECONDS:
        return ""
    data = hit[1]
    return f"Weather in {where['name'].split(',')[0]}: {_now(data)}; {_day(data, 0, 'today')}."
