"""The weather (senses/weather.py, tools/weather.py) against stand-in
Open-Meteo answers.

    python -m unittest discover tests        (from the repo folder)
"""
import os
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: E402,F401  (first: no real servers)

import config  # noqa: E402
from senses import weather  # noqa: E402
from tools import weather as weather_tool  # noqa: E402

PLACES = {"results": [
    {"name": "Lacombe", "latitude": 30.31, "longitude": -89.94, "admin1": "Louisiana", "country": "United States",
     "country_code": "US"},
    {"name": "Lacombe", "latitude": 52.47, "longitude": -113.73, "admin1": "Alberta", "country": "Canada",
     "country_code": "CA"}]}
FORECAST = {
    "current": {"time": "2026-12-09T07:00", "temperature_2m": -12.4, "apparent_temperature": -19.1, "weather_code": 71,
                "wind_speed_10m": 18.0, "wind_gusts_10m": 35.0, "relative_humidity_2m": 80},
    "hourly": {"time": [f"2026-12-09T{h:02d}:00" for h in range(24)], "temperature_2m": [-12 + h * 0.3 for h in range(24)],
               "precipitation_probability": [60] * 24, "weather_code": [71] * 24},
    "daily": {"time": ["2026-12-09", "2026-12-10", "2026-12-11"], "weather_code": [73, 3, 0],
              "temperature_2m_max": [-8.2, -5.0, -2.0], "temperature_2m_min": [-15.6, -12.0, -10.0],
              "precipitation_probability_max": [70, 10, 0], "precipitation_sum": [4.0, 0, 0],
              "snowfall_sum": [4.2, 0, 0], "wind_speed_10m_max": [25, 10, 8], "wind_gusts_10m_max": [55, 20, 15],
              "sunrise": ["2026-12-09T08:41"] * 3, "sunset": ["2026-12-09T16:20"] * 3, "uv_index_max": [0.5] * 3},
}


class Weather(unittest.TestCase):
    def setUp(self):
        weather._places.clear()
        weather._cache.clear()
        self.calls = []

        def get(url, params):
            self.calls.append((url, dict(params)))
            return PLACES if "geocoding" in url else FORECAST
        self.patches = [mock.patch.object(weather, "_get", get),
                        mock.patch.object(config, "WEATHER_LOCATION", "Lacombe, Alberta", create=True),
                        mock.patch.object(config, "WEATHER_UNITS", "metric", create=True)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def test_place_picks_the_region_asked_for(self):
        self.assertEqual(weather.place()["lat"], 52.47)
        self.assertEqual(weather.place("Lacombe")["lat"], 30.31)            # no region: the first one
        self.assertEqual(weather.place("52.5, -113.7"), {"name": "52.5, -113.7", "lat": 52.5, "lon": -113.7})

    def test_today(self):
        out = weather_tool._weather()
        self.assertIn("Weather for Lacombe, Alberta, Canada", out)
        self.assertIn("Now: -12°C, feels like -19°C, light snow, wind 18 km/h, gusts 35, humidity 80%", out)
        self.assertIn("Today: snow, -8°C / -16°C, 70% chance of precipitation, snow 4.2 cm, gusts to 55 km/h", out)
        self.assertIn("Sunrise 08:41, sunset 16:20", out)
        self.assertIn("Next hours: 07:00 -10°C light snow (60%); 10:00 -9°C", out)

    def test_week_and_tomorrow(self):
        week = weather_tool._weather(when="week")
        self.assertIn("Tomorrow: overcast", week)
        self.assertIn("Fri Dec 11: clear", week)
        self.assertEqual(weather_tool._weather(when="tomorrow").splitlines()[1], "Tomorrow: overcast, -5°C / -12°C, 10% chance of precipitation")

    def test_imperial_asks_for_imperial(self):
        with mock.patch.object(config, "WEATHER_UNITS", "imperial", create=True):
            out = weather_tool._weather()
        self.assertEqual(self.calls[-1][1]["temperature_unit"], "fahrenheit")
        self.assertIn("°F", out)
        self.assertIn("mph", out)

    def test_cached_for_half_an_hour(self):
        weather_tool._weather()
        weather_tool._weather()
        self.assertEqual(sum(1 for url, _ in self.calls if "forecast" in url), 1)

    def test_no_place_and_no_setting(self):
        with mock.patch.object(config, "WEATHER_LOCATION", "", create=True):
            self.assertIn("ask the user where they are", weather_tool._weather())
            self.assertEqual(weather.situation(), "")

    def test_unreachable_says_so(self):
        def boom(url, params):
            raise OSError("no route")
        with mock.patch.object(weather, "_get", boom):
            self.assertIn("Couldn't get the weather", weather_tool._weather("52,-113"))

    def test_situation_never_waits_on_the_network(self):
        self.assertEqual(weather.situation(), "")          # nothing cached yet: refreshes in the background
        for _ in range(50):
            if not weather._refreshing.is_set():
                break
            time.sleep(0.02)
        line = weather.situation()
        self.assertTrue(line.startswith("Weather in Lacombe: -12°C"), line)
        self.assertIn("today: snow", line)


if __name__ == "__main__":
    unittest.main()
