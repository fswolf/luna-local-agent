#include <M5Unified.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>
#include <time.h>
#include <sys/time.h>
#include <math.h>
#include "portrait_core.h"
#include "face.h"
// station_settings.h, not settings.h: ESP-IDF has a settings.h of its own on the include path
#if __has_include("station_settings.h")
#include "station_settings.h"
#define LIVE_PORTRAIT 1
#else
#define LIVE_PORTRAIT 0
#endif
#if LIVE_PORTRAIT
#ifndef ENABLE_ROBOT_VOICE
#define ENABLE_ROBOT_VOICE 1
#endif
#ifndef ENABLE_CAMERA
#define ENABLE_CAMERA ENABLE_ROBOT_VOICE      // pictures are sent by the voice worker
#endif
#ifndef NTP_SERVER
#define NTP_SERVER "pool.ntp.org"
#endif
#if ENABLE_ROBOT_VOICE
#include "robot_voice.h"
#endif
#if ENABLE_CAMERA && ENABLE_ROBOT_VOICE
#include "station_camera.h"
#define CAMERA_ON 1
#endif
#endif
#ifndef CAMERA_ON
#define CAMERA_ON 0
#endif

M5Canvas lcd(&M5.Display);
// C_ names: M5GFX's colour constants (PINK...) are in scope too
constexpr uint16_t C_BG = 0x0842;    // #0d0817 in RGB565
constexpr uint16_t C_INK = 0xe67f;   // #e2ccff
constexpr uint16_t C_GLOW = 0x41ab;  // dim purple approximation of #9b5cff
constexpr uint16_t C_PINK = 0xf9ed;  // #ff3d6e
constexpr uint16_t C_DENY = 0x6008;  // dark red, the DENY button
Stage stage = Stage::Idle;
face::State mind;
uint32_t nextBlink = 2000, blinkStart = 0;
const char* status = "DEMO";
constexpr size_t VoiceMax = 1500;
struct Voice {
    uint8_t env[VoiceMax], zcr[VoiceMax];
    size_t n = 0;
    unsigned fps = 30;
};
Voice voice[2];
unsigned vi = 0, nv = 0;
uint32_t voiceAt = 0;
char pictureFor[32]{};     // a {"t":"camera"} request from the PC, waiting for the loop to take it

void clearVoice() { nv = vi = 0; }
face::Weights weights(JsonObjectConst f) {
    return face::Weights{face::unit(f["happy"] | 0.f), face::unit(f["sad"] | 0.f),
                         face::unit(f["blush"] | 0.f), face::unit(f["lids"] | 0.f)};
}
void event(const char* payload) {
    JsonDocument doc;
    if (deserializeJson(doc, payload, DeserializationOption::NestingLimit(8))) return;
    const char* kind = doc["t"] | "";
    uint32_t now = millis();
    if (!strcmp(kind, "stage")) stage = parseStage(doc["status"] | "");
    else if (!strcmp(kind, "done")) stage = Stage::Idle;
    else if (!strcmp(kind, "mood")) {
        JsonObjectConst f = doc["face"].as<JsonObjectConst>();
        bool tame = doc["tame"] | false;
        // lewd_ok: lewd cues may show on their own (an older Luna didn't send it: allowed unless tame)
        mind.mood(!f.isNull(), weights(f), doc["warmth"] | 0.f, doc["energy"] | 0.f, tame, doc["lewd_ok"] | !tame);
    } else if (!strcmp(kind, "feeling")) {
        mind.feeling(weights(doc["face"].as<JsonObjectConst>()), doc["seconds"] | 6.f,
                     doc["name"] | "", doc["gesture"] | "", now);
    } else if (!strcmp(kind, "gesture")) {
        mind.gesture(doc["name"] | "", now, !doc["src"].is<const char*>());   // no src: asked for by name
    } else if (!strcmp(kind, "camera")) {
        snprintf(pictureFor, sizeof pictureFor, "%s", doc["id"] | "");
    } else if (!strcmp(kind,"voice")) {
        if (doc["stop"] | false) { clearVoice(); return; }
        if (nv == 2) return;
        Voice& v = voice[(vi + nv) % 2];
        v.n = 0;
        int fps = doc["fps"] | 30;
        v.fps = fps >= 5 && fps <= 120 ? fps : 30;
        JsonArrayConst z = doc["zcr"].as<JsonArrayConst>();
        for (JsonVariantConst level : doc["env"].as<JsonArrayConst>()) {
            if (v.n >= VoiceMax) break;
            v.env[v.n] = uint8_t(face::unit(level.as<float>()) * 255);
            v.zcr[v.n] = uint8_t(face::unit(z[v.n] | .1f) * 255);
            ++v.n;
        }
        if (v.n) { if (!nv) voiceAt = now; ++nv; }
    }
}
void sampleVoice(uint32_t now, float& open, float& tone) {
    while (nv) {
        Voice& v = voice[vi];
        size_t i = (now - voiceAt) * v.fps / 1000;
        if (i < v.n) { open = v.env[i] / 255.f; tone = v.zcr[i] / 255.f; return; }
        voiceAt += (v.n * 1000 + v.fps - 1) / v.fps;
        if (static_cast<int32_t>(now - voiceAt) < 0) voiceAt = now;
        vi = (vi + 1) % 2; --nv;
    }
}

void stroke(float x, float y, float cx, float cy, float ex, float ey, uint16_t core = C_INK) {
    for (int pass = 0; pass < 2; ++pass) for (int i = 0; i <= 28; ++i) {
        const float t = i / 28.f, u = 1 - t;
        lcd.fillCircle(lroundf(x*u*u + 2*cx*u*t + ex*t*t),
                       lroundf(y*u*u + 2*cy*u*t + ey*t*t), pass ? 2 : 4, pass ? core : C_GLOW);
    }
}
void mouthO(int y, int w, int h) {
    lcd.fillEllipse(160, y, w + 3, h + 3, C_GLOW);
    lcd.fillEllipse(160, y, w, h, C_INK);
    if (h >= 7) lcd.fillEllipse(160, y, w - 3, h - 3, C_BG);
}
bool is(const char* cue, const char* name) { return !strcmp(cue, name); }

#if LIVE_PORTRAIT && ENABLE_ROBOT_VOICE
// A tool asking permission: its title and details over the face, ALLOW and DENY under them.
constexpr int AskTop = 132, ButtonY = 200, ButtonH = 36;
void askPanel() {
    static char title[160], body[480];
    if (!robot_voice::request(title, sizeof title, body, sizeof body)) return;
    lcd.fillRoundRect(6, AskTop, 308, ButtonY - AskTop - 4, 6, C_BG);
    lcd.drawRoundRect(6, AskTop, 308, ButtonY - AskTop - 4, 6, C_GLOW);
    lcd.setTextColor(C_INK, C_BG);
    lcd.setTextWrap(false);
    // the title on one line, then as many lines of the details as fit, 50 characters each
    lcd.setCursor(12, AskTop + 6);
    lcd.printf("%.50s", title);
    const char* p = body;
    for (int line = 0; line < 5 && *p; ++line) {
        const char* nl = strchr(p, '\n');
        int len = nl ? int(nl - p) : int(strlen(p));
        lcd.setCursor(12, AskTop + 18 + line * 9);
        lcd.printf("%.*s", len < 50 ? len : 50, p);
        p = nl ? nl + 1 : p + len;
    }
    lcd.fillRoundRect(12, ButtonY, 140, ButtonH, 8, C_GLOW);
    lcd.fillRoundRect(168, ButtonY, 140, ButtonH, 8, C_DENY);
    lcd.setTextColor(C_INK, C_GLOW);
    lcd.setCursor(67, ButtonY + 14);
    lcd.print("ALLOW");
    lcd.setTextColor(C_INK, C_DENY);
    lcd.setCursor(226, ButtonY + 14);
    lcd.print("DENY");
}
#endif

void draw(uint32_t now) {
    lcd.fillScreen(C_BG);
    if (static_cast<int32_t>(now - nextBlink) >= 0) { blinkStart = now; nextBlink = now + random(2500, 6200); }
    bool blink = blinkStart && now - blinkStart < 145;
    const char* cue = mind.cueAt(now);
    face::Weights w = mind.at(now);
    if (is(cue, "sleepy")) w.lids = fmaxf(w.lids, .75f);
    if (is(cue, "flushed")) { w.lids = fmaxf(w.lids, .5f); w.blush = 1; }
    if (is(cue, "shy") || is(cue, "kiss") || is(cue, "pout")) w.blush = fmaxf(w.blush, .5f);
    if (is(cue, "sad")) w.sad = 1;
    float open = 0, tone = 0;
    Stage faceStage = stage;
#if LIVE_PORTRAIT && ENABLE_ROBOT_VOICE
    const auto localMode=robot_voice::currentMode();
    if (localMode!=robot_voice::Ready) clearVoice();   // the server's mouth data is for its own speakers
    if (localMode==robot_voice::Listening) faceStage=Stage::Listening;
    else if (localMode==robot_voice::Waiting || localMode==robot_voice::Asking) faceStage=Stage::Thinking;
    else if (localMode==robot_voice::Speaking) {
        faceStage=Stage::Speaking;
        open=robot_voice::mouthLevel()/255.f;
        tone=.24f;
    } else sampleVoice(now, open, tone);
#else
    sampleVoice(now, open, tone);
#endif
    int y = 98 + lroundf(sinf(now / 850.f) * 1.5f) + (is(cue, "shy") ? 4 : 0);
    const bool arcs = w.happy > .62f || is(cue, "laugh") || is(cue, "giggle") || is(cue, "happy") || is(cue, "kiss");
    for (int x : {112, 208}) {
        const int side = x < 160 ? 1 : -1;
        if (blink || (is(cue, "wink") && x == 112))
            stroke(x-9,y,x,y+3,x+9,y);
        else if (arcs)
            stroke(x-10,y+3,x,y-12,x+10,y+3);
        else if (is(cue, "surprised")) {
            lcd.fillEllipse(x,y,10,13,C_GLOW);
            lcd.fillEllipse(x,y,7,10,C_INK);
        } else {
            lcd.fillEllipse(x,y,8,11-lroundf(w.lids*6),C_GLOW);
            lcd.fillEllipse(x,y,5,8-lroundf(w.lids*4),C_INK);
        }
        if (is(cue, "pout"))                                    // brows down at the middle
            stroke(x-12,y-24-side*4,x,y-25,x+12,y-24+side*4);
        else if (faceStage == Stage::Thinking || w.sad > .18f || *cue)
            stroke(x-12,y-21+side*w.sad*5,x,y-26,x+12,y-21-side*w.sad*5);
        if (w.blush > .22f) for (int i=-1;i<=1;++i) {
            int bx = x + (x<160 ? -12 : 12) + 8*i;
            lcd.drawLine(bx-2,y+22,bx+2,y+15,C_PINK);
            if (w.blush > .8f) lcd.drawLine(bx-1,y+22,bx+3,y+15,C_PINK);
        }
    }
    if (open > .07f) {
        mouthO(y+38, 9 + lroundf(tone*22), 4 + lroundf(face::unit(open*1.5f)*14));
    } else if (is(cue, "surprised")) {
        mouthO(y+38, 8, 8);
    } else if (is(cue, "laugh")) {
        mouthO(y+36, 16, 10);
    } else if (is(cue, "kiss")) {
        mouthO(y+38, 4, 4);
    } else if (is(cue, "flushed")) {
        mouthO(y+38, 7, 6);
    } else if (is(cue, "giggle")) {                              // a cat mouth
        stroke(144,y+34,152,y+42,160,y+34);
        stroke(160,y+34,168,y+42,176,y+34);
    } else if (is(cue, "pout")) {
        stroke(148,y+38,160,y+27,172,y+38);
    } else if (is(cue, "shy")) {
        stroke(150,y+38,160,y+40,170,y+38);
    } else {
        stroke(143,y+36,160,y+36+12*w.happy-12*w.sad,177,y+36);
    }
    if (faceStage == Stage::Thinking) for (int i=0;i<3;++i)
        lcd.fillCircle(147+13*i,y+74,3, i == (now/200)%3 ? C_INK : C_GLOW);
    lcd.setTextColor(C_INK, C_BG);
    lcd.setCursor(8, 222);
    lcd.print(status);
    if (!strcmp(status,"LIVE") || !strcmp(status,"DEMO")) {
        lcd.setCursor(230,222);
        lcd.print(faceStage==Stage::Listening ? "LISTENING" : faceStage==Stage::Thinking ? "THINKING" : faceStage==Stage::Speaking ? "SPEAKING" : "IDLE");
    }
#if LIVE_PORTRAIT && ENABLE_ROBOT_VOICE
    if (localMode==robot_voice::Asking) {
        askPanel();
    } else {
        const char* caption=robot_voice::statusText();
        if (caption && (localMode!=robot_voice::Ready || !strcmp(status,"LIVE"))) {
            lcd.fillRoundRect(70,185,180,31,8,C_GLOW);
            lcd.setTextColor(C_INK,C_GLOW);
            lcd.setCursor(160-static_cast<int>(strlen(caption))*3,197);
            lcd.print(caption);
        }
    }
#endif
    lcd.pushSprite(0,0);
}

#if LIVE_PORTRAIT
WiFiClientSecure tls;
HTTPClient http;
SseReader<12288> sse;
bool online = false;
uint32_t retryAt = 0, lastByte = 0;
unsigned retryMs = 1000;
bool refused = false, rtcSaved = false;
bool validClock() { return time(nullptr) >= 1735689600; }
// The clock certificates are checked against: the board's RTC (UTC) when it's
// set, and NTP (NTP_SERVER, pool.ntp.org unless station_settings.h names another).
void prepareClock() {
    setenv("TZ","UTC0",1); tzset();
    if (*NTP_SERVER) configTime(0, 0, NTP_SERVER);
    if (!M5.Rtc.isEnabled()) return;
    auto dt = M5.Rtc.getDateTime();
    if (dt.date.year < 2025 || dt.date.year > 2099) return;
    tm t{};
    t.tm_year=dt.date.year-1900; t.tm_mon=dt.date.month-1; t.tm_mday=dt.date.date;
    t.tm_hour=dt.time.hours; t.tm_min=dt.time.minutes; t.tm_sec=dt.time.seconds;
    timeval v{}; v.tv_sec=mktime(&t); settimeofday(&v,nullptr);
}
// Once NTP has the time, it goes into the RTC, so the next start without a network still has it.
void saveClock() {
    if (rtcSaved || !validClock() || !M5.Rtc.isEnabled()) return;
    time_t now = time(nullptr);
    tm t{};
    gmtime_r(&now, &t);
    M5.Rtc.setDateTime(&t);
    rtcSaved = true;
}
void disconnect(uint32_t now) {
    http.end(); tls.stop(); sse.reset(); online=false; clearVoice(); stage=Stage::Idle;
    retryAt=now+retryMs; retryMs = retryMs >= 15000 ? 30000 : retryMs*2;
}
void network(uint32_t now) {
    if (refused) return;
    if (WiFi.status()!=WL_CONNECTED) {
        if (online) disconnect(now);
        status="WI-FI OFFLINE"; return;
    }
    if (!validClock()) { status="WAITING FOR THE TIME"; return; }
    saveClock();
    if (!online) {
#if ENABLE_ROBOT_VOICE
        // A TLS reconnect can block; leave the screen and Stop touch responsive
        // while the independent voice worker is handling a turn.
        if (robot_voice::currentMode()!=robot_voice::Ready) return;
#endif
        if (static_cast<int32_t>(now-retryAt)<0) return;
        status="CONNECTING";
        tls.setCACert(LUNA_CA);
        tls.setHandshakeTimeout(3);
        http.useHTTP10(true);
        http.setConnectTimeout(3000);
        http.setTimeout(3000);
        const char* keys[]={"Content-Type"};
        if (!String(LUNA_ORIGIN).startsWith("https://")) { status="HTTPS REQUIRED"; refused=true; return; }
        if (!http.begin(tls, String(LUNA_ORIGIN)+"/portrait/events")) {
            disconnect(millis()); status="CHECK HTTPS ORIGIN"; return;
        }
        http.collectHeaders(keys, 1);
        http.addHeader("Cookie", String("luna_station=")+LUNA_TOKEN);
        http.addHeader("Accept", "text/event-stream");
        int rc=http.GET();
        if (rc!=200 || !http.header("Content-Type").startsWith("text/event-stream")) {
            disconnect(millis());
            refused=(rc==401 || rc==403);
            status=refused ? "PAIR AGAIN" : "TLS / SERVER ERROR";
            return;
        }
        online=true; lastByte=millis(); retryMs=1000; status="LIVE";
        return;
    }
    auto* stream=http.getStreamPtr();
    if (!stream) { disconnect(now); status="RECONNECTING"; return; }
    for (int i=0;i<2048 && stream->available()>0;++i) {
        int byte=stream->read();
        if (byte<0) break;
        sse.feed(char(byte),event);
        lastByte=now;
    }
    if (!http.connected() || now-lastByte>25000) { disconnect(now); status="RECONNECTING"; }
}
#endif

void setup() {
    auto cfg=M5.config();
#if LIVE_PORTRAIT && ENABLE_ROBOT_VOICE
    cfg.internal_mic=true; cfg.internal_spk=true;
#else
    cfg.internal_mic=false; cfg.internal_spk=false;
#endif
    M5.begin(cfg);
#if LIVE_PORTRAIT && ENABLE_ROBOT_VOICE
    M5.Mic.end(); M5.Speaker.end();
#endif
    M5.Display.setRotation(1);
    lcd.setColorDepth(16);
    if (!lcd.createSprite(320,240)) {
        M5.Display.println("Display buffer unavailable");
        while(true) delay(1000);
    }
#if LIVE_PORTRAIT
    WiFi.mode(WIFI_STA);
    WiFi.setAutoReconnect(true);
    WiFi.begin(WIFI_SSID,WIFI_PASSWORD);
    prepareClock();
#if ENABLE_ROBOT_VOICE
    robot_voice::start({LUNA_ORIGIN, LUNA_CA, LUNA_TOKEN});
#endif
#endif
}

#if CAMERA_ON
// One picture: a red CAM mark on the screen while the camera is on, the JPEG or nullptr.
uint8_t* picture(size_t& length) {
    lcd.fillRoundRect(266, 4, 50, 18, 6, C_DENY);
    lcd.setTextColor(C_INK, C_DENY);
    lcd.setCursor(279, 9);
    lcd.print("CAM");
    lcd.pushSprite(0, 0);
    return station_camera::snap(length);
}
#endif

#if LIVE_PORTRAIT && ENABLE_ROBOT_VOICE
// A picture the PC asked for (look_at_camera), sent by the voice worker. No
// camera (built without ENABLE_CAMERA, or the shot failed): an empty answer,
// so the PC isn't left waiting and stops asking this device.
void pictureRequests() {
    if (!*pictureFor) return;
    char id[sizeof pictureFor];
    memcpy(id, pictureFor, sizeof id);
    *pictureFor = 0;
    size_t length = 0;
#if CAMERA_ON
    uint8_t* jpeg = picture(length);
#else
    uint8_t* jpeg = nullptr;
#endif
    robot_voice::requestedPicture(id, jpeg, jpeg ? length : 0);
}
#endif

#if LIVE_PORTRAIT && ENABLE_ROBOT_VOICE
void touch() {
    M5.update();
    if (!M5.Touch.getCount()) return;
    const auto point=M5.Touch.getDetail(0);
    if (!point.wasClicked()) return;
    const auto mode=robot_voice::currentMode();
    if (mode==robot_voice::Asking) {
        if (point.y>=ButtonY && point.y<ButtonY+ButtonH)
            robot_voice::answer(point.x<160);              // left half ALLOW, right half DENY
        return;
    }
    if (point.x>=70 && point.x<=250 && point.y>=185 && point.y<=216 &&
        (mode!=robot_voice::Ready || !strcmp(status,"LIVE"))) {
#if CAMERA_ON
        // TAP TO SEND: one picture of who's talking, sent ahead of the recording (presence)
        if (mode==robot_voice::Listening && robot_voice::presenceWanted()) {
            size_t length = 0;
            if (uint8_t* jpeg = picture(length)) robot_voice::presencePicture(jpeg, length);
        }
#endif
        robot_voice::tap();
    }
}
#endif

void loop() {
    uint32_t now=millis();
#if LIVE_PORTRAIT
    network(now);
#if ENABLE_ROBOT_VOICE
    touch();
#endif
#if ENABLE_ROBOT_VOICE
    pictureRequests();
#endif
    now=millis();
#else
    // demo: the stages in turn, and the cues one after another during the first
    static uint32_t nextCue = 0;
    static unsigned which = 0;
    static const char* const cues[] = {"happy","wink","laugh","giggle","surprised","pout","shy","kiss","sad","sleepy"};
    int phase=(now/2800)%4;
    stage=static_cast<Stage>(phase);
    mind.mood(true, face::Weights{phase==3 ? .9f : .2f, 0, phase==3 ? .4f : 0, 0}, 0, 0, true);
    if (phase==3 && !nv) event(R"({"t":"voice","env":[0,0.44,0.67,0.5,0.25,0,0.5,0.8,0.5,0.3,0],"zcr":[0,0.1,0.1,0.1,0.1,0,0.3,0.3,0.3,0.3,0],"fps":8})");
    if (phase==0 && static_cast<int32_t>(now-nextCue)>=0) {
        mind.show(cues[which++ % (sizeof cues / sizeof *cues)], now);
        nextCue=now+1400;
    }
#endif
    static uint32_t last=0;
    if (now-last>=50) { last=now; draw(now); }
    delay(2);
}
