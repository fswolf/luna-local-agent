# Weather

"What's the weather?", "Will it snow tomorrow?", "Do I need a coat?"
Luna gets the weather from [Open-Meteo](https://open-meteo.com): free, no
account and no API key, with forecasts from the national weather services.

## Setting it up

Set where you are, in the settings page's Weather section or in
config.json:

```
"weather": {
    "location": "Lacombe, Alberta",   # a town (with the province, state or country if the name is common), or lat,lon
    "units": "metric"                 # metric (°C, km/h, mm) or imperial (°F, mph, inches)
}
```

With no location the agent asks where you are when you ask about the weather.
Any other place works too: "what's it like in Tokyo?"

## What it provides

- **The `weather` tool:** now (temperature, feels-like, sky, wind and
  gusts, humidity), today with the next few hours, tomorrow, or the week:
  highs and lows, chance of rain or snow, how much, strong gusts,
  sunrise and sunset.
- **Without asking:** with a location set, today's weather is a line in
  [the situation block](controls.md), refreshed every half hour in the
  background, so the agent can bring up the snow in the morning greeting or say "take
  an umbrella" when you mention going out. `situation.weather` switches
  that line off.

Answers are cached for half an hour. The only thing sent to Open-Meteo is
the place's name (to find it) and its coordinates.
