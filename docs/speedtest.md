# Speed test

Luna can test your internet connection: "how fast is the internet right
now?" It's a plugin, off until you switch it on:

```
/speedtest on      her speed_test tool appears
/speedtest off     it goes
/speedtest         the last few results
```

```json
"speedtest": {
    "enabled": false
}
```

## What it measures

About 20 seconds in all:

- **Ping and jitter:** a few tiny requests, timed. Jitter is how much the
  ping wobbles, which matters for calls and games.
- **Download, then upload:** 8 seconds each, over four connections at once,
  the way a browser speed test does it.

It uses Cloudflare's public speed endpoints (the ones behind
speed.cloudflare.com), at the nearest of its servers, which is named in the
answer. Nothing to install.

**It uses real data:** 250 MB each way at most (a fast line just finishes
sooner), less on a slower one. That's nothing on home internet; on a
metered or mobile connection, keep it in mind.

## Against your usual speed

The last 50 results are kept in `agent/speedtests.json`. Once there are
three, a result is said against the usual one: "(usually about 300 down:
this is well below it)". A scheduled job that tests every night is how she
notices a connection going bad: `speed_test` is in the scheduler's default
`job_tools`.

## Who can use it

A test changes nothing, so nothing asks first: your own conversation, a
station, Discord and scheduled jobs. Stream chat can't reach it.
