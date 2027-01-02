# Webtriage

Luna can look inside a web app on a server, read-only: the files, the
logs, what changed, and the identifiers taken from an incident. It is
for the question an outside scan cannot answer: a website looks clean
from outside, or a log shows a payload, and you need to know whether a
file was planted on the server.

It is a plugin, off until you switch it on:

```
/webtriage on        the webtriage_scan tool appears
/webtriage off       it goes
/webtriage           the configured targets
```

## Targets

Targets live outside the repo, in `~/.config/luna/webtriage.json`:

```json
{"targets": {
  "client-site": {
    "host": "you@server.example",
    "root": "/var/www/site",
    "logs": ["/var/log/apache2/access.log", "/var/log/apache2/error.log"]
  },
  "local-site": {"root": "~/public_html"}
}}
```

`root` is the app's web root. `host` is optional; without it the root is
on this computer. SSH uses key login with `BatchMode=yes`, so it fails
instead of asking for a password, the same as the helper scripts. `logs`
is optional. `port` sets the SSH port when it is not 22. Put the file
outside the repo because host names and paths are private.

## Using it

Ask in words, with the log or the identifiers:

> Scan client-site with these logs. Look for q*.php, objattr=, and
> anything changed since 2026-12-25 00:00.

The agent takes the file names and text from the log and calls
`webtriage_scan` with:

- **names:** file name globs like `q*.php`, or exact names from a log.
- **terms:** short literal strings to find in files and logs, like
  `objattr=` or `ModelMeta`.
- **since:** a time for `find -newermt`, like `2026-12-25 00:00` or
  `24 hours ago`.

Calling it without a target lists the configured targets.

## What it checks

- **Indicators:** files whose name matches the given names, and files or
  log lines containing the given terms. A file found under the root is
  also matched by its name in the logs.
- **Short webshells** (HIGH): `<?=$_POST[0];`, `<?php system($_POST...)`
  and the like.
- **Suspicious PHP constructs** (MED): `eval`, `base64_decode`,
  `gzinflate`, `assert`, `system`, `shell_exec`, `popen`, `proc_open`
  and similar calls.
- **PHP in upload and temporary directories:** PHP-capable files under
  `upload`, `uploads`, `cache`, `tmp`, `temp`, `files`, `media`,
  `storage`, `attachments`, `avatars` or `images`.
- **Common webshell file names:** `shell.php`, `cmd.php`, `c99.php`,
  `r57.php`, `wso.php`, `phpspy.php`, `b374k.php` and `webshell.php`.
- **Recent files**, when `since` is given.
- **Logs:** readable log files, with lines matching the indicators (the
  last 60 per log) and their line numbers. Missing or unreadable logs are
  said plainly.
- **A change list:** `git status` and the last commit when the root is
  in a git working tree.
- **World-writable files.**

The report marks each finding `[HIGH]`, `[MED]`, `[LOW]`, `[INFO]` or
`[OK]`, with the path, line, size and time where there is one. It ends
with counts and what could not be checked.

## What it is not

- **Read-only.** `find`, `grep`, `git status` and reading logs only.
  Nothing on the server is written, restarted or changed.
- **A quick read, not a forensic examination.** It finds what is still
  there and readable. A deleted webshell, a rotated log or an unreadable
  path is missed, so a clean result is not proof the app is clean. The
  report says what it could not check.
- **No root or sudo.** It checks what the SSH user can read. A log it
  cannot read is reported as not readable.
- **Linux hosts.** The file list and the "since" window use GNU find's
  `-printf` and `-newermt`; on another system they come back empty and the
  report says so.
- **No database or baseline yet.** Ticket rows still need a manual
  query, and there is no saved baseline or patch history. The
  `git status` list shows working-tree changes when the app has a git
  repository.

For the outside view, the DNS, headers, TLS, ports and leaked-file
checks of [Sysadmin](sysadmin.md) still apply. Webtriage is for the inside,
once you can reach the server.
