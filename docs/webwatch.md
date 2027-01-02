# Web watch

Luna can watch a small list of websites on a timer and say when one stops
answering the way it should, when it comes back, and when a certificate is
about to run out. It's a plugin, off until you switch it on:

```
/webwatch on       starts watching, and the webwatch_status tool appears
/webwatch off      stops
/webwatch          every site it watches, as it is now
```

## Sites

Sites live outside the repo, in `~/.config/ai-voice/webwatch.json`:

```json
{"targets": [
  {"name": "store", "url": "https://store.example.com/", "expect": 200},
  {"name": "api", "url": "https://api.example.com/health", "expect": 200, "contains": "ok"},
  {"name": "home", "url": "https://www.example.com/", "expect": 200,
   "not_contains": "error", "max_ms": 3000}
]}
```

Each site:

- **name:** what it is called, unique.
- **url:** the http(s) address it GETs.
- **expect:** the HTTP status it should answer; 200 when left out.
- **contains:** text the answer must contain.
- **not_contains:** text the answer must not contain.
- **max_ms:** the slowest acceptable answer. A slower answer is noted, not
  a failure.

The file is outside the repo because client domains are private.

## Timing

In `config.json`, under `plugins.webwatch`:

```
every      3600  seconds between looks
cert_days  14    warn this many days before a certificate runs out
timeout    10    seconds for one request
```

## What it says

Down, back up, the wrong status, missing or unexpected text, and a
certificate about to expire are said in the chat and to Discord's owners;
down and back up are spoken too. While a site is down there is a line in
the situation, so the agent knows mid-conversation. `webwatch_status`
answers "is my site up?" with the status, how long it took, and the
certificate days left.

## What it is not

- **One GET per look**, the same as a browser, plus a look at the
  certificate. Nothing is logged into or written.
- It checks whether a site answers as expected from outside, not what is
  inside the app. For a deeper outside-in scan see `site-check.sh` in
  [Sysadmin](sysadmin.md); for the files and logs inside an app see
  [Webtriage](webtriage.md).
