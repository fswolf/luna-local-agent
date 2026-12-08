#pragma once
// The line face's state, without any drawing or hardware: what the event
// stream sets (mood, feeling, gestures) and what a frame shows. Shared with
// the host tests (tests/test_face.cpp). Mirrors portrait/viewer/face.js.
#include <math.h>
#include <stdio.h>
#include <stdint.h>
#include <string.h>

namespace face {

struct Weights { float happy = 0, sad = 0, blush = 0, lids = 0; };

inline float unit(float x) { return isfinite(x) ? fminf(1, fmaxf(0, x)) : 0; }

// The cues the screen can draw, and how long each one shows.
struct Cue { const char* name; uint16_t ms; bool lewd; };
inline const Cue* cue(const char* name) {
    static const Cue cues[] = {
        {"wink", 1200, false}, {"laugh", 1300, false}, {"giggle", 1000, false}, {"happy", 1400, false},
        {"pout", 2200, false}, {"surprised", 1200, false}, {"kiss", 1600, false}, {"shy", 2400, false},
        {"sad", 3500, false}, {"sleepy", 2500, false}, {"flushed", 3000, true},
    };
    for (const Cue& c : cues) if (!strcmp(c.name, name)) return &c;
    return nullptr;
}

// face.js FROM_BODY: the 3D portrait's gesture names, as cues this face has.
inline const char* fromGesture(const char* name) {
    static const char* const map[][2] = {
        {"wink", "wink"}, {"blow_kiss", "kiss"}, {"beckon_kiss", "kiss"}, {"giggle", "giggle"}, {"bounce", "laugh"},
        {"jump", "happy"}, {"dance", "happy"}, {"peace_dance", "happy"}, {"glowstick_dance", "happy"},
        {"wave", "happy"}, {"face_me", "happy"}, {"hug", "happy"}, {"pat_nuzzle", "happy"}, {"pat_lean", "happy"},
        {"plush_squeeze", "happy"}, {"bashful", "shy"}, {"shy", "shy"}, {"tuck_hair", "shy"}, {"sulk", "pout"},
        {"pat_hmph", "pout"}, {"huff", "pout"}, {"cry", "sad"}, {"surprise", "surprised"},
        {"wake_startle", "surprised"}, {"spank_flinch", "surprised"}, {"boop", "surprised"}, {"say_ah", "surprised"},
        {"open_wide", "surprised"}, {"stretch", "sleepy"}, {"sleepy_lean", "sleepy"}, {"sultry_beckon", "wink"},
        {"nose_tease", "giggle"}, {"pant", "flushed"}, {"squirm", "flushed"}, {"cup_breasts", "flushed"},
        {"hands_on_chest", "flushed"}, {"touch_self", "flushed"}, {"masturbate", "flushed"}, {"climax", "flushed"},
    };
    for (auto& m : map) if (!strcmp(m[0], name)) return m[1];
    return cue(name) ? name : nullptr;          // a face name sent as it is (laugh, pout...)
}

// face.js FROM_FEELING: a feeling read off the exchange, as a cue.
inline const char* fromFeeling(const char* name) {
    static const char* const map[][2] = {
        {"laughing", "laugh"}, {"embarrassed", "shy"}, {"playful", "wink"}, {"surprised", "surprised"},
        {"touched", "happy"}, {"annoyed", "pout"}, {"sad", "sad"}, {"curious", "surprised"},
    };
    for (auto& m : map) if (!strcmp(m[0], name)) return m[1];
    return nullptr;
}

class State {
    Weights mood_, feel_;
    uint32_t feelAt_ = 0, feelMs_ = 0, cueUntil_ = 0;
    char cue_[16]{};
    bool tame_ = false, lewdOk_ = true;
public:
    // A mood event: its face weights, or (none sent) the same guess face.js makes from warmth and energy.
    // lewdOk: a lewd cue may show on its own (the event's lewd_ok: aroused into a lewd band, or moods
    // off); never while tame (live with lewd off).
    void mood(bool hasFace, Weights face, float warmth, float energy, bool tame, bool lewdOk = true) {
        tame_ = tame;
        lewdOk_ = lewdOk && !tame;
        if (hasFace) { mood_ = face; return; }
        mood_ = Weights{};
        mood_.happy = fminf(0.55f, unit(warmth * 0.45f + energy * 0.15f));
        mood_.sad = fminf(0.7f, unit(-energy * 0.5f - warmth * 0.15f));
    }
    // A feeling: on top of the mood for `seconds`, fading out, plus its cue.
    void feeling(Weights face, float seconds, const char* name, const char* gesture, uint32_t now) {
        feel_ = face;
        feelAt_ = now;
        feelMs_ = uint32_t(1000 * (seconds > 0 && seconds < 120 ? seconds : 6));
        const char* c = fromFeeling(name ? name : "");
        if (!c && gesture) c = fromGesture(gesture);
        if (c) show(c, now);
    }
    // asked: by name (/portrait pant), not from her reply - a lewd one plays whatever her mood
    void gesture(const char* name, uint32_t now, bool asked = false) {
        const char* c = fromGesture(name ? name : "");
        if (c) show(c, now, asked);
    }
    void show(const char* name, uint32_t now, bool asked = false) {
        const Cue* c = cue(name);
        if (!c || (c->lewd && (tame_ || (!asked && !lewdOk_)))) return;   // the same rule as face.js
        snprintf(cue_, sizeof cue_, "%s", c->name);
        cueUntil_ = now + c->ms;
    }
    void clear() { *this = State(); }
    // The weights showing now: the mood, with a feeling over it while it fades.
    Weights at(uint32_t now) const {
        float f = feelMs_ ? unit(1.0f - float(now - feelAt_) / float(feelMs_)) : 0;
        if (feelMs_ && int32_t(now - feelAt_) < 0) f = 0;
        return Weights{fmaxf(mood_.happy, feel_.happy * f), fmaxf(mood_.sad, feel_.sad * f),
                       fmaxf(mood_.blush, feel_.blush * f), fmaxf(mood_.lids, feel_.lids * f)};
    }
    // The cue showing now, or "".
    const char* cueAt(uint32_t now) const { return int32_t(cueUntil_ - now) > 0 ? cue_ : ""; }
};

} // namespace face
