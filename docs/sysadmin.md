# Sysadmin

Luna can look after your machines: check on them at the desk, keep an
eye on them on a schedule, and answer from your phone. Nothing here is
a separate product. It's the existing tools, put together:

| Piece | What it adds | Asks first? |
|-------|-------------------|-------------|
| `system_status` | VRAM, GPU temp and load, RAM, disk, the loaded model | no, it only reads |
| `system_health` | load, RAM and swap, every disk, CPU and GPU temperatures, failed services, errors since boot by program | no, it only reads |
| `last_boot` | how the previous session ended, and why | no, it only reads |
| `find_device` / `scan_network` | the IP of a machine on your network, by name or MAC | no, it only looks |
| `network_map` | what's been on your network: online, offline, new (with the map on) | no, it only reads the map |
| `hunt_device` | machines of one kind across your subnets: phones, cameras, printers, a port | no, it only connects and reads what answers |
| `run_command` | a shell, as you (off on a fresh install: switch it on in the tools pane) | **every command** |
| `read_file` / `list_files` | logs, configs, reports, anywhere under `~` minus the deny list | no (yours to change in the tools pane) |
| `write_file` / `edit_file` | notes and reports | yes, except a job writing inside `job_write_dirs` |
| [Scheduled jobs](plugins.md#scheduled-jobs) | unattended work on a timer | once, when the job is created |
| [Discord](plugins.md#discord-remote-access) | the same Luna from your phone | per the `approval` setting |
| [Home Assistant](home.md) | power, plugs and sensors on your network | locks, doors and alarms always |

Things you can say at the desk:

- "How's the machine doing?"
- "My PC froze last night, what happened?"
- "What's the Unraid server's address?"
- "What's using port 8080?"
- "Is the kokoro service running? Restart it if it isn't."
- "Show me the last 30 lines of the llama log and tell me what went wrong."
- "How much space is left on my home drive, and what's taking it?"
- "Write me a script that backs up ~/notes to the server."

## Health and crashes

`system_health` answers "is anything wrong?" in one call. It starts
with a verdict ("Nothing looks wrong." or "Needs a look: ..."), then
the numbers: uptime and load, RAM and swap, free space on every real
disk, CPU and GPU temperatures, services that failed (system and
user), and the errors logged since boot, one line per program with a
count and the latest message.

`last_boot` is for after a freeze, crash or surprise reboot. It reads
the previous boot from the journal and says whether it ended with a
normal shutdown or just stopped, then the likeliest cause it can find
in the log: the GPU hanging (an amdgpu ring timeout or reset), memory
running out, a kernel panic, a CPU lockup, a hardware error,
overheating or disk errors. It adds programs that crashed near the end
(coredumpctl), the boot's errors by program, and its last fifteen log
lines. A hard freeze often stops the logging before anything is
written, and it says that too instead of guessing. `back: 2` looks one
boot further.

Neither needs root or a new package: just journalctl, systemctl and
coredumpctl, which every systemd Linux has. The journal shows system
messages to members of `wheel` or `systemd-journal` (Fedora's first
user is in `wheel`). Otherwise it only shows your own session, and the
report says how to fix that. Log lines come back as short plain lines
and labelled as outside content, since any program can write anything
to the log. Both tools are in a scheduled job's tools by default.

On Windows and macOS, `system_health` still reports the home disk (and
an NVIDIA GPU on Windows, the load on a Mac) and says services and the
log are Linux-only. `last_boot` isn't offered there at all, since
there's no journal for it to read.

## Running commands

Each command shows up in the popup exactly as it will run, with the
folder and the model's reason. Read it before you press `Y`: the command can
read anything you can. See [Files and commands](files.md#running-commands)
for the details.

## Setting up the scheduler

Three things, once:

```
mkdir -p ~/luna-jobs
/cron on
```

and in `config.json`:

```json
"files": { "job_write_dirs": ["~/luna-jobs"] }
```

- `/cron on` starts the scheduler and saves it.
- `job_write_dirs` is the one folder a job may write to without asking.
  It's how a job at 3am leaves you a report instead of a popup nobody
  answers. Pick a folder that holds nothing else.
- The folder has to exist, and it can't be `~` itself or anything
  overlapping Luna's own folder.

Then ask for a job in plain words, approve the popup, and it's saved
to `agent/cron.json`.

## Jobs worth having

Each of these can be asked for out loud or pasted into
`agent/cron.json`. Anything that fires while you might be asleep gets
`"speak": false`.

**Morning machine check.** Only speaks up when something's wrong.

```json
{"name": "morning-check", "schedule": "0 8 * * *",
 "task": "Check system_health. If it says something needs a look, say what in one sentence and add a dated line to ~/luna-jobs/health.md. Otherwise just say all good.",
 "speak": true}
```

**Weekly log read.** The job reads, you get the summary.

```json
{"name": "log-review", "schedule": "0 9 * * 1",
 "task": "Read the last part of ~/.cache/ai-voice/kokoro.log and ~/luna-jobs/health.md. Write a short summary of errors and warnings from the past week to ~/luna-jobs/weekly.md, newest first.",
 "speak": false}
```

**Release watch.** Uses the web tools already in `job_tools`.

```json
{"name": "llama-release", "schedule": "every 1d",
 "task": "Search for the latest llama.cpp release. If it's newer than the one noted in ~/luna-jobs/versions.md, update that file and tell me what changed in two sentences.",
 "speak": false}
```

`/cron` lists the jobs and the last result of each. Ask "what did
the morning check say?" and the agent can read the report back.

## Finding machines on your network

"Find the Unraid server" or "what's my desktop's IP" gets an answer
without you opening the router page. `find_device` looks, in order:

1. **The stored facts.** A fact like "Ryan's Unraid server has MAC
   aa:bb:cc:dd:ee:ff" finds it wherever DHCP has moved it. MACs don't
   change; IPs do.
2. **Its own name.** `name.local` (mDNS: Unraid answers as
   `tower.local` out of the box, as do Macs, printers and Linux desktops
   running avahi), then your router's DNS.
3. **A look around.** One empty packet to each address on your /24, so
   everything that's on shows up in the neighbor table, even machines
   that ignore ping. Then names: your router's DNS, and each machine
   asked directly over mDNS what it calls itself, since the router rarely
   has the name `UnraidTower.local` for Unraid, and the tower does. Anything
   still unnamed is asked over NetBIOS (Windows machines, Samba and NAS
   boxes give their SMB name) and UPnP (smart TVs, Chromecasts, printers
   and routers give their own friendly name, like "[TV] Samsung 5 Series").
   Phones with a private MAC usually answer none of these. A partial
   name is enough: "unraid" or `unraid.local` finds `UnraidTower.local`.
   About four seconds.

A program isn't a machine: Jellyfin, Plex or Home Assistant runs on one
(often the Unraid server), so ask for the server, or say once
"Jellyfin runs on the Unraid server" and it's stored.

When one is found, the agent offers to remember it, MAC and all, in the
[long-term memory](memory.md). Say yes and next time it's instant.
`scan_network` lists everything that's on, for the "which one is the
printer?" moments; name the unknown ones and they're stored too.

What it doesn't do: no port scans, no root, nothing outside the private
ranges (192.168, 10, 172.16-31), and nothing beyond your own network
(the map and `hunt_device` below reach further).

### The network map

`scan_network` looks once and forgets. Switch on **Network map** in
settings (`network_map.enabled`) and Luna runs the same quiet look in
idle time, about once an hour once nobody has said anything for ten
minutes, and keeps the results in `agent/netmap.db`: each device's IP,
MAC, name, and when it was first and last seen.

<img width="1011" alt="The Network page: the 192.168.0.0/24 subnet in the middle with fifteen devices on a ring around it, the gateway as a square, named devices, offline ones in grey and this computer in pink" src="https://raw.githubusercontent.com/fswolf/luna-local-agent/main/assets/network-map.png" />

- **The Network page** (the menu's **Network**, shown while the map is on) draws
  it: this computer in the middle, a hub for each subnet, a dot for each device
  (green online, grey offline, ringed pink when new today). Under it is a card
  per device with its address, MAC, what answered on it and when it was seen.
  Search, filter by online, offline or new, and **Look now** runs a look straight away.
- **`network_map`** answers from the map at once, with no scan: "what's
  been on the network today?", "what's offline?", "anything new?".
- **`find_device`** finds machines that are off right now too: "the TV
  isn't answering; it was at 192.168.0.248, last seen 3 days ago".
- **New devices:** a MAC that's never been seen gets a line in the
  conversation and in the prompt for a day, so the agent can bring it up
  ("something new joined the Wi-Fi at 192.168.0.77"). Say what it is
  and it's stored by its MAC, which also names it on the map. The
  first look is the baseline: nothing on it counts as new.
- **Watched devices:** "watch the NAS", or **watch** on its card on the
  Network page. Each one is checked every few minutes
  (`network_map.watch_every`, 5 by default) with a ping, then a few common
  ports. Two misses in a row and you're told it went down: a line in the
  chat, and a DM from the Discord bot if that's on. You hear again when
  it's back. A watched device that's down is in the situation block too, so the agent
  can bring it up. On the map it has a dashed ring, red while it's down.
  Servers, the router, the NAS and cameras make good watches; phones
  sleep, so they don't.

```
"network_map": {
    "enabled": false,
    "every": 60,           # minutes between looks
    "idle_minutes": 10,    # quiet this long first (or when four looks are overdue)
    "alert": true,         # say when a never-seen device joins
    "keep_days": 365       # forget a device not seen for this long (0 = never)
}
```

Switching it on or off takes effect without a restart.

**Your own network** is looked at with each interface's real netmask (up
to a /20; container and VM bridges and VPN tunnels are skipped), by ARP,
so every device has its MAC.

**Other subnets** (VLANs, anything behind a router) can't be seen by ARP.
Luna looks at them by what answers instead: a TCP connect to a few common
ports (web UIs, SSH, Windows, SIP phones, cameras, printers, telnet). A
refused connection counts too, since only a machine that's there can
refuse. Each machine that answered is asked what it is: its web page's
title and server, its SSH banner, a SIP phone's User-Agent. Those rows
have no MAC. Which subnets:

- the ones in `network_map.subnets` (private, /16 or narrower), and
- any private subnet your routing table sends through a gateway.

Each look takes `sweep_per_look` addresses (1024) and carries on
from there next time, so a big subnet fills in over a few looks without
flooding anything. A subnet's first full pass is its baseline; after that,
a new machine on it is news like any other. When nearly every address
answers alike, a firewall or proxy is answering for them, and it's ignored
it rather than mapping 254 ghosts.

**A router or switch over SNMP** gives MACs for every VLAN it routes, in
one read. Put it outside the repo, in `~/.config/ai-voice/netmap.json`:

```
{"snmp": [{"host": "10.0.0.1", "community": "public"}]}
```

Read-only SNMP v2c, the ARP table only. A machine only known by IP
gets its MAC from it.

```
"network_map": {
    ...
    "subnets": ["10.0.20.0/24"],   # other subnets to map (routed ones are found by themselves)
    "sweep": true,                 # map other subnets at all
    "sweep_per_look": 1024         # addresses on them per look
}
```

### Hunting for one kind of device

`hunt_device` is the on-demand side, for "find the phone system" when
there's no map yet or no time to wait: it looks for one kind of device
across whole subnets right now, by the port it answers on, many at once.

> "Find the SIP phones on 10.0.20.0/24." "Any cameras on the network?"
> "What's answering on port 4070?"

Kinds: phone or sip (also asked over UDP, where most phones answer),
camera, printer, web, ssh, windows, rdp, router, nas, access control,
mqtt, telnet, database; or any port. Without a subnet it looks in every
one on the map: your own, the listed and routed ones. A /24 takes a few
seconds; a /16 on one port, a minute or two. It's off on a fresh install,
like the other network tools (the tools pane switches it on). With the
map on, what it finds goes on the map too.

Only private addresses are ever touched, and nothing wider than a /16.
What a device says about itself is its own words: it's read, never
follows it.
Phones on Wi-Fi often use a made-up MAC per network; the tool result says so when
it sees one, since remembering it may not stick.

## Checking other machines

A job turn can't run commands: `run_command` asks every time, and a
job firing at night has nobody to ask. So the shell part goes in a
script of yours in `agent/jobs/`, and the job runs that script: you
read and approve the whole text once, the scheduler runs exactly that
text at each firing, and the job turn reads what it printed and tells
you what matters. The model never picks a command, and a script that changes
doesn't run until you've approved the new text
([details](plugins.md#a-job-that-runs-a-script)).

For an Unraid server or any other box you can reach with SSH keys, a
script like `agent/jobs/tower-check.sh`:

```bash
#!/usr/bin/env bash
T=root@tower
ssh -o BatchMode=yes -o ConnectTimeout=5 $T 'docker ps -a --format "{{.Names}}\t{{.Status}}"; df -h /mnt/user /mnt/cache' \
    || echo "FAILED: can't reach the tower"
```

Then: *"every 4 hours, run tower-check.sh. If a container that should
be up has exited, or a share is over 90% full, tell me which.
Otherwise stay quiet."* Approve the popup, script and all.

`BatchMode=yes` makes SSH fail instead of hanging on a password
prompt. Swap in your own host and the containers you care about.

At the desk you don't need any of this. "Is Plex running on the
tower?" becomes `ssh root@tower docker ps` in a popup, and you approve
it. SSH uses your key on its own. The file tools can't read `~/.ssh`,
and doesn't need to.

For a check you ask for often, put the commands in a script of your
own in `agent/jobs/` (gitignored, so your host names stay yours), say
`agent/jobs/vm-health.sh` that SSHes in and prints uptime, memory,
disks, failed services and errors since boot. Ask once to run it
by its full path (`bash ~/ai-voice/agent/jobs/vm-health.sh`, wherever
Luna lives: a command runs from your home folder unless the model picks
another), then ask the agent to remember how it
did it: it saves a recipe, and "check the VM's health" finds it from
then on. Each run is still a `run_command` you approve. The whole
thing, step by step: [Skills (recipes)](skills.md#walkthrough-check-vm-health).

The same script can run on a timer too: name it in a scheduled job
and approve it once, as above.

`agent/jobs/` can't be a `job_write_dirs` folder (nothing inside
Luna's own folder can), and that's deliberate here too: a scheduled job
that reads the web shouldn't be able to rewrite a script you approved.
Reports from scheduled jobs go in a folder of their own outside it.

## Helper scripts

Anything with more than a step or two goes in a script in
`agent/jobs/`: the agent runs it and reads what it printed, instead of
writing twenty commands on the spot. The same check gives the same
answer every time, and a small model only has to explain a report.
These six are from the setup Luna is built on (a desktop, a VM with the
graphics card, a web server and an Unraid NAS), and they ship in
[`examples/jobs/`](https://github.com/fswolf/luna-local-agent/tree/main/examples/jobs) as starting points: copy one into
`agent/jobs/` (gitignored, so your host names stay yours), change the
address line at the top, and it works.

**Linux only.** They're bash scripts built on Linux's own tools
(systemd, apt or dnf, `/proc`, `dig`, `nmap`), so the computer Luna
runs on and the machines they check need to be Linux (Unraid counts).
Of the built-in tools, `last_boot` is Linux only too, and
`system_health` gives its full report there (on Windows and macOS it
reports what it can); `find_device` and `run_command` work everywhere.

| Script | What it does | Changes anything? | Used as |
|--------|--------------|-------------------|---------|
| `vm-health.sh` | the VM the model runs on: up, load, memory, disks, the GPU (busy, VRAM, temperatures, power), llama-server (`/health`, `/props`, `/slots`: model, context, busy slots), failed services, driver warnings, errors since boot | no | recipe: "check vm health" |
| `web-health.sh` | the web server: the basics, Apache and MariaDB, certbot's timer, every site Apache serves with its answer and certificate days left | no | recipe |
| `backups-to-nas.sh` | copies the nightly `*.sql.gz` dumps to the NAS (`.part`, `gzip -t`, rename), then thins the share: 30 days, the first of each month for a year, never under 7 per database. `--dry-run` | writes to the NAS only | job, Sundays 4am ([walkthrough](jobs.md)) |
| `cve-check.sh` | security fixes each machine is missing, from its own package manager: debsecan on Debian (urgency, remotely exploitable), apt on Ubuntu, dnf on Fedora, arch-audit on Arch, the version on Unraid. A kernel waiting on a reboot. `local` checks this computer | no | recipe |
| `web-update.sh` | lists what's waiting (security fixes marked), then `apt-get upgrade`: no removals, configs kept, never reboots. Apache and MariaDB checked after, and whether a reboot is waiting. `--check` lists only | yes | you, in a terminal (sudo asks); Luna runs `--check` |
| `site-check.sh` | a website's security from outside, with the fix for every finding (below) | no | recipe |

Each one uses SSH key login with `BatchMode=yes`, so it fails instead
of waiting for a password, and marks problems in words the model can find:
`FAILED`, `[HIGH]`, `reboot waiting`. Turn one into a one-sentence
check with a [recipe](skills.md#walkthrough-check-vm-health), or run it
on a timer as a [script job](plugins.md#a-job-that-runs-a-script).
Upgrading stays a terminal job on purpose: it needs root, and Luna has
no password to give sudo.

### Website security: site-check.sh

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

### Inside a web app: webtriage

For the inside of a web app on a server you can reach with a key, see
[Webtriage](webtriage.md): read-only checks for the file names and text taken
from a log, suspicious PHP, upload directories, logs and recent changes.

## From your phone

With [Discord](plugins.md#discord-remote-access) on, the same questions
work from a private channel: "how's the machine?", "is the tower
check happy?", "restart kokoro". What happens when the model calls for a
command is the `approval` setting:

| `approval` | A command from Discord... |
|------------|---------------------------|
| `discord` (default) | is shown in the chat, and you reply `y` or `n` |
| `desk` | pops up at the keyboard, which is no use if you're out |
| `auto` | runs without asking. Only for a channel nobody else can post in |

Luna's own folder, `~/.config` and `~/.local` always get a question, even
on `auto`. `!stop` in Discord ends a turn that's going wrong.

## What it won't do

- **Know your password, or answer prompts.** Commands run with nothing
  on their input, so a y/n prompt fails instead of hanging. sudo is off
  unless you turn on `shell.sudo`; then each sudo opens a password box
  on your screen and the password goes straight to sudo, never to the model.
  See [Files and commands](files.md#running-commands).
- **Run a command without you.** Every command asks, and there's no setting
  that saves a yes. At the desk you can say
  [yes to all](files.md#yes-to-all-commands) until you restart, and anything
  that deletes, overwrites, stops something, needs sudo or sends over the network still asks. A
  project's own folder has [its own rules](files.md#yes-to-all-commands). On
  Discord, only `auto` skips the question, and only because you set it.
  A scheduled job's script runs on its own, but it's text you read and
  approved, byte for byte, and the model never chooses it.
- **Touch the deny list.** `~/.ssh`, `~/.gnupg`, keys, shell startup
  files and Luna's own credentials are refused, reading included.
- **Let a job make jobs,** or approve a script: `schedule_job` and
  `approve_job_script` are never in a job's tools.
- **Catch up.** Runs missed while Luna was closed are skipped.

Job reports show in the conversation, the logbook and `/cron`, and are
spoken unless `speak` is off. They aren't posted to Discord on their
own. Ask from Discord and the agent will read the latest one.
