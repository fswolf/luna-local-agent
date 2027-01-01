# Sysadmin toolkit

Ready-made tools for looking after machines and websites: six helper
scripts Luna runs and reads back, and [Webtriage](webtriage.md), which
looks inside a web app on a server. Each one does a whole check the
same way every time, so the agent only has to run it and explain the
report, instead of writing twenty commands on the spot. Nothing here
changes anything unless the table says so.

| Tool | What it does | Changes anything? | Used as |
|------|--------------|-------------------|---------|
| [vm-health.sh](#vm-healthsh-the-model-machine) | the machine the model runs on: load, memory, disks, the GPU, llama-server, failed services, errors since boot | no | recipe: "check vm health" |
| [web-health.sh](#web-healthsh-a-web-server) | a web server: the basics, Apache and MariaDB, certificate renewal, every site with its certificate's days left | no | recipe |
| [backups-to-nas.sh](#backups-to-nassh-database-backups-to-a-nas) | copies database dumps to a NAS, checks each copy, thins out old ones | writes to the NAS only | scheduled job |
| [cve-check.sh](#cve-checksh-missing-security-fixes) | security fixes each machine is missing, from its own package manager | no | recipe |
| [web-update.sh](#web-updatesh-updating-a-server) | lists waiting updates, then upgrades a Debian or Ubuntu server | yes | you, in a terminal; Luna runs `--check` |
| [site-check.sh](#site-checksh-a-websites-security) | a website's security from outside, with a fix for every finding | no | recipe |
| [Webtriage](#webtriage-inside-a-web-app) | read-only checks inside a web app: indicators from a log, suspicious PHP, upload folders, recent changes | no | plugin: `/webtriage` |

## Setting them up

The scripts ship in
[`examples/jobs/`](https://github.com/fswolf/luna-local-agent/tree/main/examples/jobs)
as starting points, from the setup Luna is built on (a desktop, a VM
with the graphics card, a web server and an Unraid NAS). Copy one into
`agent/jobs/`, change the address line at the top, and it works:

```bash
cp examples/jobs/web-health.sh agent/jobs/
nano agent/jobs/web-health.sh      # WEB=you@192.168.1.10 -> your server
bash agent/jobs/web-health.sh
```

`agent/jobs/` is gitignored, so your host names stay out of the repo,
and it's the only folder a [scheduled job](jobs.md) can run a script
from.

**SSH keys, no passwords.** Every one logs in with `BatchMode=yes`, so
it fails instead of waiting for a password:

```bash
ssh-keygen -t ed25519
ssh-copy-id you@192.168.1.10
ssh -o BatchMode=yes you@192.168.1.10 hostname   # must print a name without asking
```

**Linux only.** They're bash scripts built on Linux's own tools
(systemd, apt or dnf, `/proc`, `dig`, `nmap`), so the computer Luna
runs on and the machines they check need to be Linux (Unraid counts).

Each one marks problems in words the model can find: `FAILED`,
`[HIGH]`, `reboot waiting`.

## Using them

- **As a recipe:** run one by asking once, then tell her to remember it
  as a recipe, and it becomes a one-sentence check ("check vm health").
  The [recipe walkthrough](skills.md#walkthrough-check-vm-health) turns
  `vm-health.sh` into exactly that.
- **On a timer:** a [script job](plugins.md#a-job-that-runs-a-script)
  runs one unattended and tells you what it found. The
  [scheduled jobs walkthrough](jobs.md) sets up `backups-to-nas.sh` for
  Sundays at 4.
- **By hand:** they're plain bash, so `bash agent/jobs/cve-check.sh`
  works in any terminal too.

Upgrading stays a terminal job on purpose: it needs root, and Luna has
no password to give sudo.

## vm-health.sh: the model machine

```bash
bash agent/jobs/vm-health.sh
```

The machine Luna's model runs on (a VM with the graphics card, or any
box running llama-server on port 8080) at a glance: up time and load,
memory, disks, the GPU (busy, VRAM, temperatures, power), llama-server
(up, model, context, busy slots), failed services, the music listener
(`luna-listen`), GPU driver warnings and errors since boot.

Set `VM=` at the top. The GPU part reads AMD cards; for NVIDIA, swap it
for `nvidia-smi`.

## web-health.sh: a web server

```bash
bash agent/jobs/web-health.sh
```

A web server at a glance: up time and load, memory, disks, failed
services, Apache and MariaDB, certbot's renewal timer, every site Apache
serves with its answer and its certificate's days left, Apache's latest
errors and errors since boot.

Set `WEB=` at the top. Reading Apache's error log needs the login user
in the `adm` group; the script says so when it can't.

## backups-to-nas.sh: database backups to a NAS

```bash
bash agent/jobs/backups-to-nas.sh --dry-run    # says what it would do, changes nothing
bash agent/jobs/backups-to-nas.sh
```

Copies a web server's database dumps (`*.sql.gz`) to a share on a NAS.
Files already on the share are skipped. Each copy lands as `.part`, is
checked with `gzip -t`, then renamed, so a cut-off copy never looks
like a backup. Then it thins out old copies on the share, going by the
date in each name: everything from the last 30 days, the first backup
of each month for a year, and always the newest 7 of each database, so
a backup that stopped running is never cleaned away to nothing.

It only reads on the web server, and only writes into the share's
folder on the NAS. Set `WEB=`, `NAS=` and `DEST=` at the top, and
`KEEP_DAYS`, `KEEP_MONTHS` and `KEEP_MIN` if you want different numbers.

## cve-check.sh: missing security fixes

```bash
bash agent/jobs/cve-check.sh                     # the machines in HOSTS
bash agent/jobs/cve-check.sh you@203.0.113.5     # any machine you can SSH into with a key
bash agent/jobs/cve-check.sh local               # this computer
```

Asks each machine's own package manager which security fixes it's
missing. Nothing is installed or changed.

| System | Asks |
|--------|------|
| Debian | debsecan (every CVE with a fix out, by urgency) if it's installed, else apt's waiting security updates |
| Ubuntu | apt's waiting security updates |
| Fedora, RHEL | dnf's security advisories, by severity |
| Arch | arch-audit, if it's installed |
| Unraid | its version, to compare with the latest release (it has no package list) |

On every machine it also says whether a newer kernel is installed than
the one running: an update waiting on a reboot.

## web-update.sh: updating a server

```bash
bash agent/jobs/web-update.sh --check    # list only, change nothing
bash agent/jobs/web-update.sh            # list, then upgrade it all (in a terminal)
```

Lists what's waiting on a Debian or Ubuntu server, security fixes
marked, then upgrades it. Upgrades only: nothing is removed (no
autoremove, no full-upgrade), your config files are kept when a package
ships a new one, and it never reboots. Afterwards Apache and MariaDB are
checked, and it says whether a reboot is waiting.

Upgrading needs root, so run it yourself in a terminal, where sudo asks
for your password on the server. `--check` needs no root, so Luna can
run that part.

## site-check.sh: a website's security

```bash
bash ~/ai-voice/agent/jobs/site-check.sh example.com            # the public face
bash ~/ai-voice/agent/jobs/site-check.sh example.com --active   # plus ports and leaked files
bash ~/ai-voice/agent/jobs/site-check.sh example.com --active --report   # as a report to read
```

| Part | Checks |
|------|--------|
| DNS and email | SPF, DMARC, DKIM (common selectors), CAA, DNSSEC |
| Web | the https redirect, HSTS, CSP, X-Frame-Options or `frame-ancestors`, nosniff, Referrer-Policy, version numbers in `Server`, `X-Powered-By` and the generator tag, cookie flags, `security.txt` |
| Certificate and TLS | days left, TLS 1.0 and 1.1 still on, TLS 1.3 |
| Ports (`--active`) | nmap's top 100 with versions: databases, Webmin, cPanel, Proxmox, Cockpit, FTP, an open DNS resolver |
| Leaked files (`--active`) | `.git`, `.env`, backups, phpinfo, `server-status`, phpMyAdmin; nuclei's non-intrusive templates if nuclei is installed (no brute force, fuzzing, DoS or default-password tries) |

The public face is only what any browser or mail server already sees.
`--active` scans ports and asks for paths that shouldn't exist: your
own sites, or a client's who said yes in writing. Nothing is logged
into, submitted or changed either way. Needs `curl`, `openssl`, `dig`,
and `nmap` for `--active`.

Each finding is one line, `[HIGH]` `[MED]` `[LOW]` `[INFO]` or `[OK]`,
and most have a `fix:` line under it, written for what serves the site
(Apache, nginx, or Plesk, where the fix goes through its panel):

```
[LOW] Server header shows a version: Apache/2.4.62 (Debian)
       fix: in /etc/apache2/conf-available/security.conf: ServerTokens Prod and ServerSignature Off, one per line, then sudo systemctl reload apache2
[HIGH] port 10000 open: almost certainly Webmin, a full server admin panel, open to the whole internet
       fix: allow=<your IP> in /etc/webmin/miniserv.conf, then sudo systemctl restart webmin
```

The fix lines are there because the model made them up without them: a
config file that doesn't exist, nginx on an Apache box, a CAA record as
TXT. `--report` prints the same findings grouped worst first, each a
bullet with a bold title and its fix, in plain text with `**bold**`
(what the chat and Discord both show). The agent passes it on as printed:
asked to tidy a report itself, a small model copies the look of the
last one in the chat, good or bad.

**From inside your own network.** For a site hosted at home, scanned
from home, the domain resolves to your own router, and the router
answers for itself as it does for anything on the LAN (DNS on 53, UPnP
on 1900, its admin page). The script compares the site's address with
your public one (`myip.opendns.com`), says at the top that this is the
inside view, and marks 53, 1900, 5000 and 5351 as INFO instead of
counting them. Forwarded ports are still real. For the outside view,
run it from a phone hotspot.

**As a recipe.** An `--active` scan can take up to about 7 minutes
(nuclei stops itself after 4), longer than `run_command`'s 60 second
default, so the recipe sets `run_command`'s timeout. Run one scan by
asking, then send this as a message of its own:

> Remember this recipe for website security scans: run bash
> ~/ai-voice/agent/jobs/site-check.sh <domain> --active --report with
> run_command's timeout argument set to 420. Reply with the report
> exactly as the script printed it, first line to last: don't reformat
> it, drop lines or add fixes of your own. If its first line says it
> stopped early, say the scan didn't finish. After it, one or two
> sentences of your own on what to fix first. Never say the scan was
> from my network unless the report says so.

"Scan example.com" is the whole request after that. Each scan is
still a popup you allow:

![The approval popup for a scan: the site-check.sh command, the folder, a 60 second timeout and the model's reason, with Allow and Deny](https://raw.githubusercontent.com/fswolf/luna-local-agent/main/assets/approval-site-check.png)

## Webtriage: inside a web app

site-check.sh looks at a website from outside. [Webtriage](webtriage.md)
looks inside it, on the server: for when a site looks clean from outside
but a log shows a payload, and you need to know whether a file was
planted. It's a plugin, off until `/webtriage on`.

Its targets live outside the repo, in `~/.config/ai-voice/webtriage.json`:
each one a web root, on this computer or over SSH with a key, and the
logs to read. Then ask in words, with the log or the identifiers:

> Scan client-site with these logs. Look for q*.php, objattr=, and
> anything changed since 2026-12-25 00:00.

It looks for those file names and strings in the files and logs, files
changed since that time, and, with nothing to go on, does a general
sweep: suspicious PHP, PHP files in upload and cache folders, common
webshell names, world-writable files and changes to a git working tree.
Everything is read-only: find, grep, git status and reading logs.

Everything else (the targets file, what each check means, what it can't
see) is on its own page: [Webtriage](webtriage.md).
