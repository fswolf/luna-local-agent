# 3D printers

Luna can watch your 3D printers: she says when a print finishes, fails or
pauses, with a picture from the printer's camera, and answers "how long is
left on the print?" or "how's the print looking?". It's a plugin, off until
you switch it on:

```
/printer3d on     starts watching, and her printer3d_status tool appears
/printer3d off    stops
/printer3d        every printer she watches, as it is now
```

```json
"printer3d": {
    "enabled": false,
    "printers": {},
    "every": 30
}
```

She only watches. She never starts, pauses or stops a print.

## Which printers

She talks to the software that runs the printer, over your network:

- **Klipper**, through Moonraker (what Mainsail and Fluidd use): Voron,
  Sovol, Qidi, Elegoo Neptune 4, rooted or newer Creality K1 printers, and
  most self-built ones. From your own network it usually needs no key.
- **OctoPrint** (OctoPi), which runs almost any USB printer. It needs an
  API key: OctoPrint's settings, under API, or your user's own key.
- **PrusaLink**, built into the MK4, MK3.9, MINI, XL and CORE One, and
  run on a Raspberry Pi for the MK3. It needs its API key (PrusaLink's
  settings) or its username and password (shown on the printer's screen;
  the username is often `maker`).

Bambu Lab printers, stock Creality firmware and Elegoo Centauri printers
each speak their own protocol, and aren't covered yet.

## Setting them up

With `printers` empty, she looks for Klipper on the machines on the
[network map](sysadmin.md#the-network-map), and again every 10 minutes for
printers switched on since. OctoPrint and PrusaLink won't say anything
without their key, so they always need an entry. Each entry
is the name she'll use for that printer:

```json
"printers": {
    "voron": "http://192.168.0.40",
    "ender": {"url": "http://octopi.local", "key": "the OctoPrint API key"},
    "mk4":   {"url": "http://192.168.0.41", "key": "the PrusaLink API key"},
    "mk3":   {"url": "http://192.168.0.42", "user": "maker", "password": "from its screen"}
}
```

Which software it runs is worked out by asking it. `"kind"` (`klipper`,
`octoprint` or `prusalink`) skips that.

Keys and passwords sit in `config.json` as you type them.

### Cameras

A picture comes from the camera the printer's software already knows: the
webcam set up in Mainsail or Fluidd, OctoPrint's snapshot address, or
PrusaLink's camera. For any other camera, add `"camera"` with an address
that returns one picture:

```json
"voron": {"url": "http://192.168.0.40", "camera": "http://192.168.0.43/snapshot.jpg"}
```

The printer's key is only ever sent to the printer's own address: not to a
camera somewhere else, and not along a redirect to another machine.

Use the printer's `http://` address. One behind HTTPS with its own
certificate is refused.

## What she says

Said in the chat and to Discord's owners as it happens, with the camera's
picture where there is one. The ones marked spoken are said aloud too:

- **Finished** (spoken), with how long it took.
- **Failed** (spoken), with the printer's own error message.
- **Paused** (spoken): a filament run-out, or someone pressed pause.
- **Needs attention** (spoken): PrusaLink's own call for a person.
- **Lost touch mid-print** (spoken): it stopped answering for three looks
  in a row while printing. It may have lost power or its network. A printer
  switched off while idle isn't mentioned.
- **Stopped**: a print cancelled part way. Not spoken, since it's usually
  you who stopped it.

The latest picture from each printer is kept in `printer3d/` in her folder,
and the chat message says where.

While something prints, it's in what she knows mid-conversation, so "is
the print done yet?" doesn't need a tool.

## Asking her

`printer3d_status` gives each printer's state, how far along it is, time
left and its temperatures. With `look`, she also sees a picture from its
camera, for "how's the print looking?". A scheduled job can use it too, for
something like "at 11 tonight, tell me if the print failed".

Time left comes from the printer's software. For Klipper it's worked out
the way Mainsail does: from the slicer's estimate early on, then from how
far through the file it is.
