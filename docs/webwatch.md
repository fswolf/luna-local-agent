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

Sites live outside the repo, in `~/.config/luna/webwatch.json`:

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
- **max_ms:** the slowest acceptable answer. A slower answer is not a
  failure; two slow answers in a row are said once, and it is said again
  when the answer is back to normal speed.

The file is outside the repo because client domains are private.

## Timing

In `config.json`, under `plugins.webwatch`:

```
every      3600  seconds between looks
fail_after  2    failed looks in a row before a site is said "down"
retry       60   seconds to look again after one failure, before "down"
cert_days  14    warn this many days before a certificate runs out
timeout    10    seconds for one request
```

## What it says

Down, back up, the wrong status, missing or unexpected text, and a
certificate about to expire are said in the chat and to Discord's owners;
down and back up are spoken too. A site is "down" only after `fail_after`
failed looks in a row, so one blip says nothing; between the first failure
and the second it looks again after `retry` seconds rather than waiting a
full `every`. The certificate is read without verifying it, so an expired
or self-signed certificate is still named ("expired N days ago"); the GET
itself stays verified, and a bad certificate makes the site down with the
expiry said alongside. While a site is down there is a line in the
situation, so the agent knows mid-conversation. `webwatch_status`
answers "is my site up?" with the status, how long it took, and the
certificate days left, from the last saved look — it does not announce.

## What it is not

- **One GET per look**, the same as a browser, plus a look at the
  certificate. Nothing is logged into or written.
- It checks whether a site answers as expected from outside, not what is
  inside the app. For a deeper outside-in scan see `site-check.sh` in
  [Sysadmin](sysadmin.md); for the files and logs inside an app see
  [Webtriage](webtriage.md).
