#pragma once
#include <stddef.h>
#include <stdint.h>

namespace robot_voice {
enum Mode { Ready, Listening, Waiting, Speaking, Asking };

struct Config {
    const char* origin;
    const char* caCertificate;
    const char* stationToken;
};

// Strings must outlive the worker (normally strings from station_settings.h).
void start(const Config& config);
void tap();                    // the talk / send / stop button
void answer(bool allow);       // the ALLOW / DENY buttons while a request is shown
Mode currentMode();
unsigned mouthLevel();
const char* statusText();
// Camera pictures (JPEG, malloc'd), handed to the worker to send: it frees them.
// presence: who's here, sent just before the recording (POST /look).
// requested: the answer to a {"t":"camera"} event (POST /look?for=id).
void presencePicture(uint8_t* jpeg, size_t length);
void requestedPicture(const char* id, uint8_t* jpeg, size_t length);
bool presenceWanted();         // false for a while after the PC said presence is off
// The approval request being shown (Asking): its title and the start of its
// details, copied into the caller's buffers. False when there's none.
bool request(char* title, size_t titleSize, char* body, size_t bodySize);
} // namespace robot_voice
