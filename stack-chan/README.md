# Terminal Luna on a Stack-chan (M5Stack CoreS3)

The user guide is [docs/stack-chan.md](../docs/stack-chan.md); this page is the build notes.

Firmware for the M5Stack Stack-chan (CoreS3, K151) that makes it a relay
station: the Terminal Luna line face on its screen, driven by the
station's portrait stream, and push-to-talk through its mic and speaker.
It talks to Luna's station server (`web/station.py`) the same way the
phone and tablet stations do. Flashing it replaces the factory firmware;
M5Stack's [restore instructions](https://docs.m5stack.com/en/StackChan/)
put that back.

What it does:

- **Face:** the line face from `portrait/viewer/face.js`, in its
  lavender colours: blinking, the mood's face (or the guess face.js
  makes from warmth and energy), feelings that fade back to the mood,
  and the portrait's gestures as expressions (wink, laugh, giggle, happy,
  pout, surprised, kiss, shy, sad, sleepy, and the lewd flush, which
  shows only while Luna says lewd is allowed, or when asked for by name,
  and never while tame). The mouth follows the reply's audio.
- **Talk:** tap TAP TO TALK, speak, tap TAP TO SEND (it sends by itself
  after eight seconds). The reply plays on the speaker. Tap TAP TO STOP
  to stop it.
- **Approvals:** when a tool asks permission during a turn (a file write,
  a calendar change), the request's title and details show on the
  screen with ALLOW and DENY buttons. No answer before the server's
  approval timeout counts as no.

- **Camera:** the CoreS3's GC0308, on by default, for two uses: a picture
  of who's talking, taken when TAP TO SEND is tapped and matched on the PC (never
  shown to the model), and a picture when `look_at_camera` asks this
  device for one. A red CAM mark shows on the screen while the camera is
  on. `ENABLE_CAMERA 0` in `station_settings.h` leaves it off entirely; a
  picture request then gets an empty answer, so the PC stops asking.

Not used yet: the servos. M5Stack's `M5StackChan` library drives them
(pan -128 to 128 degrees, tilt 5 to 85); that's the next piece.

## Build

- Arduino IDE or arduino-cli with Espressif's Arduino-ESP32 3.x, board
  **M5Stack-CoreS3**, PSRAM enabled.
- Libraries: **M5Unified** (with **M5GFX**) and **ArduinoJson** 7.

```
arduino-cli compile --fqbn esp32:esp32:m5stack_cores3 firmware
```

(with PSRAM on in the board options: `arduino-cli board details -b esp32:esp32:m5stack_cores3` lists them)

Without a `station_settings.h` it builds the offline demo: the face cycling
through its stages and expressions, with no network.

## Live

1. On the PC: settings page, Relay stations on, then add a device to get
   a pairing code. The station setup page (the QR's address) has
   `luna-ca.crt`.
2. Get the device token: `python3 pair.py https://192.168.1.20:8793 luna-ca.crt`
   (it asks for the code).
3. Copy `firmware/station_settings.example.h` to `firmware/station_settings.h` and fill in
   the Wi-Fi, the origin, the token and the certificate.
4. Build and flash. LIVE on the screen means it's connected.

The clock: TLS checks certificate dates, so the firmware waits for the
time before connecting. It takes it from the board's RTC, and from
`NTP_SERVER` (pool.ntp.org by default; a LAN server, or empty for the
RTC alone). Once NTP has the time it's written to the RTC.

Status lines: PAIR AGAIN means the token was revoked or is wrong.
TLS / SERVER ERROR means the origin, the certificate, or the station
server. WAITING FOR THE TIME means no RTC time and no NTP answer yet.

## Files

- `firmware/firmware.ino`: screen, touch, the portrait stream, the clock.
- `firmware/face.h`: the face's state (mood, feelings, gestures to
  expressions), no hardware, so the host tests use it.
- `firmware/robot_voice.h`, `robot_voice.cpp`: recording, the station's
  turn API, playback, approval requests.
- `firmware/station_camera.h`, `station_camera.cpp`: one JPEG from the
  camera (M5Stack's pins and settings), switched on per picture because it
  shares the internal I2C bus with touch and the RTC.
- `firmware/portrait_core.h`, `firmware/wav_codec.h`: the SSE reader and
  WAV handling.
- `pair.py`: trades a pairing code for a device token.

## Tests

On the PC, no board needed:

```
for t in sse wav face; do g++ -std=c++17 -Wall -Wextra -Werror tests/test_$t.cpp -o /tmp/t_$t && /tmp/t_$t; done
python3 -B tests/test_pair.py
```

They cover the SSE reader, the WAV header and parser, the face state and
pairing. They don't cover the Arduino build or the board.
