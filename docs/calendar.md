# Calendar

Luna reads your calendars: Google Calendar, CalDAV (Nextcloud, Radicale,
iCloud, Fastmail and others), calcurse on your PC, and anything else that
publishes iCal. The ones connected for writing can also have events added,
changed and deleted.

```
> what's on tomorrow?
Tomorrow you've got the dentist at 15:00 on Main St, and the stream at 19:00.

> am I free friday afternoon?
Friday's clear after the 11:00 call.

> move the dentist to 4:30
Changed: Friday 16:30-17:30: dentist (Main St)
```

## Setting it up

**Google Calendar.** In Google Calendar on the web: Settings, then your
calendar under "Settings for my calendars", then **Integrate calendar**,
and copy the **Secret address in iCal format**. Paste it into
`calendar.google` on the settings page (Calendar). That link is a
password to your calendar: anyone who has it can read it, so it's kept
masked on the settings page, lives in your `config.json` (never in git),
and never appears in the logs or status lines. If it ever leaks, Google's
**Reset** button next to it makes a new one.

**calcurse.** Set `calendar.calcurse` to `true`. Luna reads it with
`calcurse --read-only --export=ical`, so whatever you add in calcurse shows up
on the next read.

**Anything else.** `calendar.ics` takes a list of iCal links or `.ics`
files: a holidays feed, a shared family calendar, a work calendar's
published link.

Those are read-only. To add, change and delete events, connect a
calendar for writing (below).

Then switch `calendar.enabled` on. It needs two Python packages,
`icalendar` and `recurring-ical-events`; `./update.sh` installs them.

```json
"calendar": {
    "enabled": true,
    "google": "https://calendar.google.com/calendar/ical/.../basic.ics",
    "ics": [],
    "calcurse": true,
    "refresh_minutes": 30
}
```

## What the harness does with it

- **Answers about it.** The `calendar` tool reads a day ("tomorrow",
  "friday", "december 3"), a stretch of days ("this week", "next week",
  "the weekend"), or finds an event by name over the next year ("the
  dentist"). A weekday that's today means today.
- **Today in the prompt.** What's still on today (or the next thing, when
  today's done) is one of the few live lines added to every prompt
  (`situation.calendar`), so "you've got the call at 3" comes without
  asking. The greeting when you come back gets it too.
- **Offers a reminder.** A timed event in the next two days with no
  reminder of yours before it gets offered one, once or twice, through
  [offers](offers.md). One with an alarm of its own (Google's, your
  phone's) is left alone, since you'll hear about it anyway, and so is an
  all-day event. "Don't bring that up again" mutes a repeating event for
  every time it comes round. `offers.calendar` switches this off.

Repeating events are expanded properly, every time comes out in your
local time, an all-day event counts as a date, and a cancelled one is
left out. The same event in two calendars shows once.

## Adding, changing and deleting events

The `calendar_change` tool adds an event (title, day, time or all day,
length, place, repeat, alert), changes one (a new title, day, time,
length, place or alert), or deletes one. A change or delete finds the
event by words from its title, and its day when given; when several
match, the tool lists them and asks which.

A repeating event: a change or delete applies to the one time found,
unless `all_repeats` is set, which applies it to every time. One time is
left out of the series and, for a change, added back as an event of its
own. Changing the time of every repeat keeps the series' first date.

`calendar.write` decides whether a change asks first:

| Value | What happens |
|---|---|
| `ask` (default) | The approval window shows the event before and after |
| `allow` | The change is made straight away |
| `off` | No `calendar_change` tool |

It's also in the tools pane and on the settings page, under Permissions.
`calendar.write_to` picks the calendar new events go in when several can
be written (`google`, `caldav` or `calcurse`); empty means the first
connected, in that order.

### Writing: Google Calendar

Google's secret iCal link can only be read, so writing uses Google's
Calendar API, through an OAuth client of your own:

1. In the Google Cloud console, create a project (any name).
2. APIs and services, Library: enable the **Google Calendar API**.
3. OAuth consent screen: External, add yourself as a test user.
4. Credentials, Create credentials, OAuth client ID, type **Desktop app**.
5. Put its client ID and secret in `calendar.google_api.client_id` and
   `calendar.google_api.client_secret` (settings page, Calendar).
6. Run `/calendar connect`. The browser opens Google's sign-in; after you
   allow it, the refresh token is saved in `calendar.google_api.refresh_token`.

Once connected, the calendar is read through the API too, and the secret
iCal link is no longer read: the API has the same events without the
link's delay of up to several hours. `calendar.google_api.calendar_id`
picks a calendar other than your main one (its ID is under Integrate
calendar in Google Calendar's settings).

### Writing: CalDAV

Put the calendar's own URL in `calendar.caldav.url` (the calendar, not
the server's address), with `calendar.caldav.username` and
`calendar.caldav.password`. For services with two-factor sign-in
(iCloud, Fastmail), the password is an app password made in the
service's account settings. A CalDAV calendar is read through the same
connection.

### Writing: calcurse

With `calendar.calcurse` on, calcurse is written to as well: events are
added with `calcurse --import` and deleted with `calcurse --purge`. A
change imports the changed event and purges the old one.

```json
"calendar": {
    "enabled": true,
    "write": "ask",
    "write_to": "",
    "google_api": {
        "client_id": "....apps.googleusercontent.com",
        "client_secret": "...",
        "refresh_token": "",
        "calendar_id": ""
    },
    "caldav": {
        "url": "https://cloud.example.com/remote.php/dav/calendars/ryan/personal/",
        "username": "ryan",
        "password": "..."
    }
}
```

The client secret, refresh token and CalDAV password are kept masked on
the settings page and live only in `config.json`.

## Reading, and when it fails

Each calendar is read at most every `calendar.refresh_minutes` (30) in
the background and kept in memory, so a turn never waits on Google. Only
while Luna is in use: a read is started by a turn or the tool, so a
Luna nobody's talking to doesn't poll Google all night, and the first
turn after a quiet spell reads again. Only the
tool, asked outright before anything's been read, waits for a first
read. A calendar that fails (no network, a wrong link, calcurse not
installed) keeps its last good copy, and the reply says it couldn't be
read, so a server that's down for a minute doesn't read as an empty week.

```
/calendar           the next seven days, and how each calendar stands
/calendar refresh   read them all again now
/calendar connect   sign in to Google's Calendar API, for writing
```

## Whose calendar

Yours alone. On someone else's turn, a guest's, in stream chat, Discord
or a scheduled job, the tool says no and the live line isn't there.

Event titles are whoever made the event's words, and Google adds
invitations from anyone to your calendar unless you've turned that off.
So what the tool returns counts as outside content, like a web page:
after reading it, a turn asks before reading your files.
