# Wake-on-LAN

Luna can switch on a computer on your network: "wake the unraid box",
"wake 192.168.0.20". It sends the standard wake-up (a "magic packet"),
then watches for the machine to answer, so she can say whether it came on.
It's a plugin, off until you switch it on:

```
/wol on           her wake_device tool appears
/wol off          it goes
/wol              what she can wake
```

```json
"wol": {
    "enabled": false,
    "devices": {"nas": "00:11:22:33:44:55"}
}
```

## What she can wake

She needs the machine's MAC address. She looks in this order:

1. A MAC in what you asked.
2. `devices` above: your own names for machines.
3. The [network map](sysadmin.md#the-network-map), if it's on. It keeps the MAC of every
   machine it has seen while it was switched on, so anything the map knows
   needs no setup.
4. Something she remembers that has a MAC in it ("the NAS has MAC ...").

A name that fits more than one machine gets a question back, not a guess.

## Who can use it

Waking a machine changes nothing on it, so nothing asks first: your own
conversation, a station, Discord and scheduled jobs all just send it.
"Wake the NAS at 2 a.m." as a scheduled job works: `wake_device` is in the
scheduler's default `job_tools` (if you've set your own, add it there).
Stream chat can't reach it.

## Setting up the machine

- **Plugged in by cable.** Almost nothing wakes over Wi-Fi. A phone's or
  laptop's private Wi-Fi address gets a warning.
- **Wake-on-LAN on** in its BIOS or firmware, and on its network card.
  On Linux: `ethtool -s <card> wol g`. It often resets on reboot unless
  your distribution keeps it.
- **Shut down or asleep,** with power still at the wall.

The wake-up is sent to your whole network and to the machine's own subnet,
on UDP port 9. It never goes anywhere outside your own network.
