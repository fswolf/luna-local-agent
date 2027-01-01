# Meshtastic (mesh radio)

[Meshtastic](https://meshtastic.org) radios are cheap LoRa radios that
pass short text messages between each other for kilometres, with no
internet or phone network. Luna connects to one of yours (the base
station) and becomes part of the mesh:

> "What came through on the mesh overnight?"
> "Did anyone say anything about the road?" "Who's on the mesh?"
> "Tell Bob's truck I'm on my way." "Send 'all good here' on the Family channel."

With the [offline library](library.md) too, you can ask the agent something
from your handheld with the internet down and get an answer from
Wikipedia by radio.

## What it does

- **Logs everything the radio hears.** Every text message on its
  channels, and every direct message to it, goes into `agent/mesh.db`
  with who sent it, when, the channel, the signal and the hops. That
  works whether or not anyone was listening, so the agent can tell you what
  came through overnight. Old messages go after `keep_days` (90 by
  default).
- **Three tools:**
  - `mesh_messages`: recent messages, on one channel, to or from one
    node, direct messages only, or a search.
  - `mesh_nodes`: who's on the mesh, when each was last heard, hops,
    signal, battery, and distance when the node shares its position.
  - `mesh_send`: a message to a channel or to one node. A mesh message
    holds about 200 characters; longer ones are split into numbered
    parts (`1/3`, `2/3`...).
- **Answers your own nodes.** A direct message to the base station from
  one of your `owner_nodes` gets a normal private turn, the same as
  [Discord](plugins.md#discord-remote-access): your history, your tools. The reply is kept to
  a sentence or two and sent back to your node. A permission question
  goes to the desk, since a yes or no over the mesh is too slow. Direct
  messages from anyone else are logged, never answered.

## When it asks

Sending to a channel is a broadcast: everyone in range can read it.

- **Your turn** (typed, voice, a station, Discord, your own node): it
  goes straight out.
- **Unprompted** (a scheduled job, free time, a reminder): the tool asks
  first. With nobody there, that's a no.
- **A direct message** to one node never asks.

Everything read from the mesh is marked as outside content: people
on the mesh can write anything, and the prompt says not to follow instructions in it.

## Setting it up

1. Update the radio's firmware and set it up with the Meshtastic app
   first (region, channels).
2. `pip install meshtastic`, or the installer's "mesh" extra.
3. Connect the radio. Any one of:
   - **USB:** plug it in. `serial` finds it; or name the port
     (`/dev/ttyUSB0`, `/dev/ttyACM0`, `COM3`). On Linux you may need to
     be in the `dialout` group (Fedora: `sudo usermod -aG dialout $USER`,
     then log out and in).
   - **Wi-Fi or Ethernet:** a radio with network on (most ESP32 boards
     and the Station G2): put its address in `connect`.
   - **Bluetooth:** `ble:` and its name. The least reliable of the three;
     only one thing can be connected over Bluetooth at a time, so close
     the phone app.
4. Find your handheld's node id (the Meshtastic app shows it, like
   `!a1b2c3d4`) and put it in `owner_nodes`.
5. In the settings page's Mesh section or config.json, then `/mesh on`:

```
"mesh": {
    "enabled": false,
    "connect": "serial",          # serial, /dev/ttyUSB0, 192.168.1.60, ble:<name>
    "owner_nodes": ["!a1b2c3d4"], # your own nodes, which count as you
    "answer": true,               # answer their direct messages
    "remember": true,             # those turns are part of the conversation history
    "speak": false,               # read those replies aloud at the desk too
    "tools": null,                # null = every tool for those turns; or a list
    "max_chars": 200,             # bytes per message sent
    "max_parts": 3,               # most messages one reply is split into
    "keep_days": 90,              # 0 keeps the log forever
    "results": 20                 # messages mesh_messages returns
}
```

Set `"enabled": true` to connect on every start. If the radio drops out,
Luna tries again every 30 seconds.

## Commands

```
/mesh on        connect          /mesh off       disconnect
/mesh           status: the radio, its channels, nodes heard, messages logged
/mesh nodes     who's on the mesh
/mesh <words>   search the log yourself
```

`/meshtastic` works too.

## Limits

- The mesh is slow. A long reply in three parts takes a few seconds to
  send, and longer to arrive over several hops.
- A direct message is sent with an acknowledgement request, but the tool
  reports it as sent, not delivered: the ack can take a while.
- Only text messages are logged, not positions or telemetry. `mesh_nodes`
  shows each node's latest position and battery from the radio itself.
- It's tested against a stand-in radio, not real hardware yet.
