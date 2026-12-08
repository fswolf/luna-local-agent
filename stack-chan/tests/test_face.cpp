#include <cassert>
#include <cmath>
#include <cstring>
#include "../firmware/face.h"
// The face state (firmware/face.h): mood, feelings that fade, gestures as cues.
int main() {
    face::State s;
    s.mood(false, {}, 1.0f, 0.5f, false);               // no face sent: guessed like face.js
    assert(std::fabs(s.at(0).happy - 0.525f) < 1e-6 && s.at(0).sad == 0);
    s.mood(true, face::Weights{0.2f, 0, 0, 0}, 0, 0, false);
    s.feeling(face::Weights{0.9f, 0, 0.8f, 0}, 2, "laughing", "", 1000);
    assert(!std::strcmp(s.cueAt(1100), "laugh"));
    assert(std::fabs(s.at(1000).happy - 0.9f) < 1e-6);
    assert(std::fabs(s.at(2000).blush - 0.4f) < 1e-6);  // half faded
    assert(std::fabs(s.at(3500).happy - 0.2f) < 1e-6);  // gone: the mood again
    assert(!std::strcmp(s.cueAt(5000), ""));
    s.gesture("bounce", 6000);
    assert(!std::strcmp(s.cueAt(6000), "laugh"));
    s.gesture("pout", 9000);                            // a face name as it is
    assert(!std::strcmp(s.cueAt(9000), "pout"));
    s.gesture("no_such_move", 9100);
    assert(!std::strcmp(s.cueAt(9100), "pout"));
    s.mood(true, {}, 0, 0, true);                       // tame: nothing lewd
    s.gesture("pant", 20000);
    assert(!std::strcmp(s.cueAt(20000), ""));
    s.mood(true, {}, 0, 0, true);
    s.gesture("pant", 20500, true);                     // asked for by name: still not while tame
    assert(!std::strcmp(s.cueAt(20500), ""));
    s.mood(true, {}, 0, 0, false, false);               // not aroused: not from her reply...
    s.gesture("pant", 20600);
    assert(!std::strcmp(s.cueAt(20600), ""));
    s.gesture("pant", 20700, true);                     // ...but asked for, yes
    assert(!std::strcmp(s.cueAt(20700), "flushed"));
    s.mood(true, {}, 0, 0, false, true);                // lewd
    s.gesture("pant", 21000);
    assert(!std::strcmp(s.cueAt(21000), "flushed"));
    s.feeling({}, 6, "unknown", "wave", 30000);         // no cue for the feeling: its gesture
    assert(!std::strcmp(s.cueAt(30000), "happy"));
    assert(face::fromGesture("blow_kiss") && !std::strcmp(face::fromGesture("blow_kiss"), "kiss"));
}
