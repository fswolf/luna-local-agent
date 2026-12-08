#pragma once
#include <stddef.h>
#include <stdint.h>
#include <string.h>

enum class Stage { Idle, Listening, Thinking, Speaking };

inline Stage parseStage(const char* s) {
    if (strstr(s, "listen") || strstr(s, "hear") || strstr(s, "record")) return Stage::Listening;
    if (strstr(s, "chat") || strstr(s, "speak") || strstr(s, "talk")) return Stage::Speaking;
    if (strstr(s, "transcrib") || strstr(s, "reflect") || strstr(s, "reminder") || strstr(s, "think") || strstr(s, "tool") || strstr(s, "generat") || strstr(s, "work")) return Stage::Thinking;
    return Stage::Idle;
}

// Luna writes each event as a single JSON data line, followed by a blank line.
// Discard over-limit events whole rather than attempting to parse partial data.
template<size_t Limit> class SseReader {
    char line[Limit]{};
    char data[Limit]{};
    size_t n = 0, used = 0;
    bool invalid = false;
public:
    void reset() { n = used = 0; invalid = false; }
    template<class Receiver> void feed(char c, Receiver receive) {
        if (c == '\r') return;
        if (c != '\n') {
            if (n < Limit - 1) line[n++] = c;
            else invalid = true;
            return;
        }
        if (n == 0) {
            if (used && !invalid) { data[used] = 0; receive(data); }
            reset();
            return;
        }
        line[n] = 0;
        if (!invalid && n >= 5 && !memcmp(line, "data:", 5)) {
            size_t from = (n > 5 && line[5] == ' ') ? 6 : 5;
            size_t len = n - from;
            if (used + len + (used != 0) >= Limit) invalid = true;
            else {
                if (used) data[used++] = '\n';
                memcpy(data + used, line + from, len);
                used += len;
            }
        }
        n = 0;
    }
};
