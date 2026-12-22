# Home and devices

Things in the room the agent can switch: your smart home through Home
Assistant, your TVs through Jellyfin, and a mesh radio. All of it stays
on your own network, and anything physical has limits, a stop that
doesn't go through the model, and never starts from someone else's words.
Adult toys (Lovense, and Buttplug.io through Intiface Central) are on
their own page: [Toys (18+)](toys.md). How plugins work in general is on
[Plugins](plugins.md).

## Your home: Home Assistant

```
/home on        /home off        /home        /home refresh
```

Connects Luna to a [Home Assistant](https://www.home-assistant.io/) on
your own network, so the agent can run your lights, plugs, sensors and
thermostat. Local only, and locks and garage doors always ask first.
Setup, safety and which devices to buy are on their own page:
[Home automation](home.md).

## Your TVs: Jellyfin

```
/jellyfin on    /jellyfin off    /jellyfin    /jellyfin devices
```

Connects Luna to your own [Jellyfin](https://jellyfin.org) media server,
so the agent can play shows, movies and music on the TVs and players watching
it, and pause, seek, change the volume or the subtitles. Setup and how
the player is picked: [Jellyfin (TV remote)](jellyfin.md).

## Mesh radio: Meshtastic

```
/mesh on    /mesh off    /mesh    /mesh nodes
```

Connects Luna to a [Meshtastic](https://meshtastic.org) radio over USB,
Wi-Fi or Bluetooth. It logs every message the radio hears, the agent reads and searches
them, lists the nodes, sends messages, and answers direct messages from
your own handheld, all with no internet: [Meshtastic (mesh radio)](mesh.md).

## Toys

Moved to their own page, on the companion side: [Toys (18+)](toys.md).
