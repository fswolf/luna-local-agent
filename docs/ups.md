# UPS

Luna can watch your UPS (battery backup): she says when the power goes out
and comes back, when the battery runs low, and answers "how's the UPS?".
It's a plugin, off until you switch it on:

```
/ups on       starts watching, and her ups_status tool appears
/ups off      stops
/ups          every UPS she watches, as it is now
```

```json
"ups": {
    "enabled": false,
    "servers": [],
    "every": 10
}
```

## Which UPSes can be watched

Only one with a data cable (USB or serial) into a machine that shares it
on the network. A UPS with no data cable protects what's plugged into it,
but nothing can ask it anything: not Luna, not any software.

The machine with the cable runs one of two things:

- **apcupsd** (port 3551). Unraid's own UPS settings use it, and APC units
  on Linux usually do. Unraid shares it on the network already.
- **NUT** (port 3493). Synology, QNAP, TrueNAS, Proxmox, Home Assistant
  and Linux boxes. One NUT server can report several UPSes. Its `upsd`
  has to listen on the network (`LISTEN 0.0.0.0` in upsd.conf), not only on
  the machine itself.

A UPS plugged into Luna's own computer works the same way, through
apcupsd or NUT on that computer.

## Finding them

With `servers` empty, she looks on this computer and on the machines on
the [network map](sysadmin.md#the-network-map) for either one, and checks
each answers like a UPS monitor. To fix the list, set `servers`:

| Entry | Means |
|---|---|
| `"192.168.0.98"` | whichever of the two answers there |
| `"apcupsd://nas.local"` | apcupsd, on 3551 unless a port is given |
| `"nut://192.168.0.5"` | NUT: every UPS on that server |
| `"nut://192.168.0.5:3493/rack"` | NUT: only the UPS called rack |

## What she says

Said in the chat and to Discord's owners as it happens; the ones marked
spoken are said aloud too:

- **Power cut** (spoken): the UPS is on battery, with its charge and
  minutes left. While it lasts, it's in what she knows mid-conversation.
- **Power's back** (spoken), with how long it was out.
- **Battery low** (spoken): its machines will shut down soon.
- **Shutdown started** (spoken): the UPS software is shutting its
  machines down.
- **Battery needs replacing**, **overloaded**, **the monitor lost its
  connection to the UPS** (often a loose USB cable), and losing touch with
  the monitor itself (after three looks in a row; if it was on battery,
  she says it has probably shut down).

`ups_status` gives each UPS's charge, load (in watts when the UPS says its
size), minutes left, and whether it's on mains. It also warns when the
shutdown point is set higher than the battery holds at the current load,
so that any power cut would start a shutdown straight away.

## The shutdown stays the UPS software's

Luna never powers anything off. apcupsd and NUT's upsmon are built for
that moment, and work when Luna isn't running: set their shutdown points
in their own settings (Unraid: Settings, UPS Settings). She warns and
reports.
