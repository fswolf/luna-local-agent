#pragma once
// Copy to station_settings.h for live mode (no station_settings.h: the offline demo).
// 1: touch push-to-talk and replies on the speaker. 0: the face only.
#define ENABLE_ROBOT_VOICE 1
// 1: the camera, for pictures the PC switches on per device (Relay stations). 0: never used.
#define ENABLE_CAMERA 1
#define WIFI_SSID "your-wifi"
#define WIFI_PASSWORD "your-wifi-password"
// The HTTPS origin from Luna's pairing QR, no trailing slash:
#define LUNA_ORIGIN "https://192.168.1.20:8793"
// From pair.py:
#define LUNA_TOKEN "replace-with-this-device-pairing-token"
// Where the clock comes from (certificates need it). Empty: the board's RTC only.
#define NTP_SERVER "pool.ntp.org"
// Luna's station certificate authority (luna-ca.crt from the station setup page):
static constexpr char LUNA_CA[] = R"PEM(-----BEGIN CERTIFICATE-----
paste luna-ca.crt here
-----END CERTIFICATE-----
)PEM";
