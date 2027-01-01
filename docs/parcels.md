# Parcels

Luna can track parcels from any carrier, anywhere: give her a tracking
number once, and she says when it's out for delivery, delivered, missed,
waiting at a pickup point, or stuck. It's a plugin, off until you switch it
on:

```
/parcels on     starts watching, and her parcel tools appear
/parcels off    stops (the list is kept)
/parcels        every parcel tracked, as it is now
```

```json
"parcels": {
    "enabled": false,
    "service": "",
    "every": 30,
    "quiet_days": 5,
    "keep_days": 3
}
```

## A tracking service

Each carrier has its own system, so she asks a tracking service that
covers thousands of them and works out the carrier from the number. Either
one works, with your own key:

- **Ship24** ([ship24.com](https://www.ship24.com), Tracking API). Its free
  plan tracks 10 parcels a month. Choose a per-shipment plan, not a
  per-call one: she checks every parcel every half hour, and a per-call
  plan counts every check.
- **17TRACK** ([17track.net](https://www.17track.net), Tracking API). Sold as
  a yearly quota of parcels, with a free trial.

The key goes outside the repo, in `~/.config/ai-voice/parcels.json`:

```json
{"ship24": "your key"}
```

or `{"17track": "your key"}`, or both. `SHIP24_API_KEY` and
`SEVENTEENTRACK_API_KEY` in the environment work too. With both keys,
`service` says which one new parcels go to; each parcel stays with the
service it was added on.

Every number you add goes to that service, which then knows the parcel's
route and possibly its address. The label you give it stays on your
machine.

## Adding a parcel

"Track 1Z999AA10123456784, it's the toner for accounting." The label is
optional: it's what she calls the parcel from then on.

Typed, pasted or sent over Discord is best. Speech recognition gets long
numbers wrong, so when one was said aloud she reads it back and waits for
a yes first.

## What she says

Said in the chat and to Discord's owners as it happens; the ones marked
spoken are said aloud too:

- **Out for delivery** (spoken), with the carrier's latest update. Said
  again if it goes out again another day.
- **Delivered** (spoken).
- **Delivery missed** (spoken): nobody was in, or no access.
- **Waiting at a pickup point** (spoken).
- **A problem** (spoken): held at customs, returned, refused, damaged.
- **Possibly stuck**: no news for `quiet_days` (5 by default). Said once,
  until news comes again.
- **No longer tracked**: the carrier stopped updating it.

While a parcel is out for delivery or waiting for pickup, it's in what she
knows mid-conversation (for up to a day and a half, in case the carrier
never marks it delivered).

Delivered parcels drop off the list after `keep_days`.

## Asking her

- `list_parcels`: every parcel and where it is. With many, she sums up
  ("12 parcels: 9 on their way, 1 out for delivery...") and names the ones
  worth a look. Name one for its details: the carrier, the latest update,
  the expected day.
- `stop_tracking_parcel`: takes one off the list.

Scheduled jobs can use `track_parcel` and `list_parcels`, for something
like a morning summary of what's due today.
