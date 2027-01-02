# Auth watch

Luna can watch the login and account side of your servers and say when
something changes that usually means someone got in, or is trying to: a
new user, a new group, someone added to a privileged group, an extra root
account, a login from a new address, a run of failed logins, a changed
crontab or timer, or a changed sudoers file. It's a plugin, off until you
switch it on:

```
/authwatch on       starts watching, and the authwatch_status tool appears
/authwatch off      stops
/authwatch          every host it watches, as it is now
```

## Hosts

Hosts live outside the repo, in `~/.config/ai-voice/authwatch.json`:

```json
{"hosts": ["local", "you@192.168.0.82"]}
```

`local` (or an empty entry) is this computer. Anything else is an SSH
destination with key login, so it fails instead of asking for a password.
The first look at each host learns its baseline; after that, only changes
are said.

## What it watches

- **New users and groups**, at any user or group id.
- **An extra root account.** Any user with id 0 other than root is said
  straight away, first look included.
- **Membership in the privileged groups** `sudo`, `wheel`, `admin`, `adm`
  and `docker`: a member added is said.
- **A login from a new address.** It keeps every address it has ever seen
  per host, so an address that was seen before is not "new" again.
- **Failed logins** as a burst inside a window (`fail_window` minutes),
  not a lifetime total.
- **A changed crontab** (`/etc/crontab`, `/etc/cron.d`, the daily, hourly,
  weekly and monthly folders, and the login user's crontab) and **a changed
  set of systemd timers**.
- **A changed sudoers file.**

## Where the answers come from

Successful logins are read from `last` when it is there, and from the
journal's "Accepted ... from ..." lines when it is not. Failed logins are
read from the journal's "Failed password" and "Invalid user" lines inside
the window. Reading failed logins and `/etc/sudoers` needs root, so where
the account it runs as cannot read them it says so instead of guessing.

## Timing

In `config.json`, under `plugins.authwatch`:

```
every           300   seconds between looks
fail_threshold  5     failed logins in one window that count as a spike
fail_window     10    minutes a failed-login spike is counted over
max_seen        500   addresses kept per host, so an old one returning is not "new"
```

## What it says

Changes are said in the chat and to Discord's owners; a login from a new
address is spoken too. `authwatch_status` answers from the last saved look
and says how old it is, without pausing to look again or announcing
anything.
