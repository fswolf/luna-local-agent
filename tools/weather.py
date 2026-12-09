"""The weather (senses/weather.py, from Open-Meteo)."""
from . import tool


@tool(
    "weather",
    "The weather and forecast for a place: now, today, tomorrow or the week. Use it for any question "
    "about weather, temperature, rain, snow or wind. Without a place it's the user's own "
    "(weather.location). Never guess the weather.",
    {
        "place": {"type": "string", "description": "A town ('Lacombe, Alberta') or 'lat,lon'. Leave out for the "
                                                  "user's own place."},
        "when": {"type": "string", "enum": ["now", "today", "tonight", "tomorrow", "week", "weekend"],
                 "description": "now or today (default, with the next hours), tomorrow, or the week."},
    },
    plans=r"\b(check|look up|get)\b.{0,20}\b(weather|forecast)\b",
)
def _weather(place=None, when="today"):
    from senses import weather

    try:
        return weather.report(place, when)
    except weather.NoPlace as e:
        if "isn't set" in str(e):
            return ("No place: ask the user where they are, and suggest setting weather.location in settings "
                    "so you know next time.")
        return f"{e}. Ask the user for a nearby town or the region too."
    except Exception as e:
        return f"Couldn't get the weather from Open-Meteo ({e}). Tell the user; don't guess it."
