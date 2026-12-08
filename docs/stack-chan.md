# Stack-chan: Luna on a desk robot

The [M5Stack Stack-chan](https://docs.m5stack.com/en/StackChan/) (the
CoreS3 kit, K151) can be a [relay station](stations.md): a small robot
on a shelf or a desk with Luna's line face on its screen, a mic, a
speaker and a camera. Like a phone, it runs nothing of its own.
Luna does the work on your PC, and the robot shows the face, records what
you say and plays the reply.

The firmware is in the repo, in
[`stack-chan/`](https://github.com/fswolf/luna-local-agent/tree/main/stack-chan).
Flashing it replaces the factory firmware; M5Stack's
[restore instructions](https://docs.m5stack.com/en/StackChan/) put that
back.

## What it does

| Part | What happens |
|---|---|
| Face | The Terminal Luna line face (the same drawing as `portrait/viewer/face.js`), in its lavender colours. It blinks, shows the mood's face, shows feelings that fade back to the mood, and plays the portrait's gestures as expressions: wink, laugh, giggle, happy, pout, surprised, kiss, shy, sad, sleepy. The mouth follows the reply's audio |
| Talk | Tap **TAP TO TALK**, speak, tap **TAP TO SEND** (it sends by itself after eight seconds). The reply plays on the speaker. **TAP TO STOP** stops it |
| Approvals | When a tool asks permission during a turn from the robot (a file write, a calendar change), the request shows on the screen with **ALLOW** and **DENY**. No answer before the approval timeout counts as no |
| Camera | The CoreS3's GC0308, on by default. A picture when you tap TAP TO SEND, matched against the face prints on the PC to tell who's talking (never shown to the model), and a picture when `look_at_camera` asks this device for one. A red **CAM** mark shows while the camera is on |
| Servos | Not used yet. M5Stack's `M5StackChan` library drives them (pan and tilt); that's the next piece |

The aroused flush follows the same rules as the portrait: it shows only
while the mood allows it (`lewd_ok` in the portrait stream) or when a
gesture asks for it by name, and never in tame mode.

## What you need

- An M5Stack Stack-chan with the CoreS3 (K151).
- The Arduino IDE or `arduino-cli`, with Espressif's Arduino-ESP32 3.x
  board package, board **M5Stack-CoreS3**, PSRAM enabled.
- The libraries **M5Unified** (with **M5GFX**) and **ArduinoJson** 7.
- Relay stations switched on, on the PC ([Relay stations](stations.md#turn-stations-on)).

## Flashing and pairing

1. On the PC's settings page, under **Relay stations**, add a device
   (name it after the room) to get a pairing code. The setup page (the
   address in the QR code) has `luna-ca.crt`, the certificate. Save it next to `pair.py`.
2. Trade the code for the device's token:

   ```bash
   cd stack-chan
   python3 pair.py https://192.168.1.20:8793 luna-ca.crt
   ```

   It asks for the code. Use your PC's address and port.
3. Copy `firmware/station_settings.example.h` to
   `firmware/station_settings.h` and fill in the Wi-Fi name and password,
   the origin (`https://<pc>:8793`), the token and the certificate.
4. Build and flash:

   ```bash
   arduino-cli compile --fqbn esp32:esp32:m5stack_cores3 firmware
   ```

   PSRAM has to be on in the board options
   (`arduino-cli board details -b esp32:esp32:m5stack_cores3` lists them).
5. **LIVE** on the screen means it's connected. It shows up in the
   settings page's list of paired devices, with **Unpair**.

Without a `station_settings.h` it builds an offline demo: the face
cycling through its moods and expressions, with no network.

## Settings on the robot

In `station_settings.h`. They belong to the device; nothing on the PC
switches them.

| Setting | What it does |
|---|---|
| `ENABLE_ROBOT_VOICE` | `1`: push-to-talk and replies on the speaker. `0`: the face only |
| `ENABLE_CAMERA` | `1` (default): the camera, for who's talking and `look_at_camera`. `0`: never used; a picture request gets an empty answer and the PC stops asking |
| `NTP_SERVER` | Where the clock comes from (TLS checks certificate dates). `pool.ntp.org` by default, a LAN server, or empty for the board's clock alone |

## Status lines

| Screen | Means |
|---|---|
| LIVE | Connected to the PC |
| PAIR AGAIN | The token was revoked or is wrong: pair it again |
| TLS / SERVER ERROR | The origin, the certificate, or the server on the PC |
| WAITING FOR THE TIME | No clock time yet: the board's clock is unset and NTP hasn't answered |

## Tests

On the PC, no board needed:

```bash
cd stack-chan
for t in sse wav face; do g++ -std=c++17 -Wall -Wextra -Werror tests/test_$t.cpp -o /tmp/t_$t && /tmp/t_$t; done
python3 -B tests/test_pair.py
```

They cover the portrait stream reader, the WAV handling, the face's state
and pairing, not the Arduino build or the board itself.

The protocol it speaks is the one the phone app uses:
[Station API](station-api.md).
