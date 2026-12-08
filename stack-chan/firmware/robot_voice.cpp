#include "robot_voice.h"

#include <Arduino.h>
#include <ArduinoJson.h>
#include <HTTPClient.h>
#include <M5Unified.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <atomic>
#include <esp_heap_caps.h>
#include <mutex>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "wav_codec.h"

// Only the worker touches the mic, speaker and its HTTPS connection.
namespace robot_voice {
namespace {
constexpr size_t sampleRate=16000, block=320, maxSamples=8*sampleRate;
constexpr size_t clipCap=2*1024*1024, jsonCap=48*1024;
Config connection{};
static std::atomic<Mode> mode{Ready};
static std::atomic<unsigned> taps{0}, mouth{0};
static std::atomic<int> answered{0};          // 1 allow, 2 deny, from the touch screen
static std::mutex askLock;
static char askTitle[160]{}, askBody[480]{};
struct Picture { uint8_t* data=nullptr; size_t length=0; char id[32]{}; };
static std::mutex pictureLock;
static Picture presence, requested;                 // waiting to be sent
static std::atomic<uint32_t> presenceOffUntil{0};
static std::atomic<const char*> caption{nullptr};
static std::atomic<bool> started{false};
static constexpr unsigned channel=0;
static bool online() { return WiFi.status()==WL_CONNECTED && time(nullptr)>=1735689600; }
static bool takeTap() { return taps.exchange(0)!=0; }
static void sleepMs(unsigned ms) { vTaskDelay(pdMS_TO_TICKS(ms)); }
static uint8_t* alloc(size_t bytes) {
    return static_cast<uint8_t*>(heap_caps_malloc(bytes,MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT));
}
class Bounded : public Stream {
    uint8_t* p;
    size_t cap;
    uint32_t began=millis();
public:
    size_t n=0;
    bool failed=false;
    Bounded(uint8_t* p,size_t cap):p(p),cap(cap){}
    int available() override { return 0; }
    int read() override { return -1; }
    int peek() override { return -1; }
    void flush() override {}
    size_t write(uint8_t c) override { return write(&c,1); }
    size_t write(const uint8_t* b,size_t count) override {
        if (count>cap-n || millis()-began>12000) { failed=true; return 0; }
        if (count) { memcpy(p+n,b,count); n+=count; }
        return count;
    }
};
static int request(const String& path,const char* verb, const char* mime,
                   uint8_t* body,size_t length,uint8_t* out,size_t cap,size_t& count) {
    count=0;
    const String origin=connection.origin;
    if (!origin.startsWith("https://") || !online()) return -1;
    WiFiClientSecure tls;
    tls.setCACert(connection.caCertificate);
    tls.setHandshakeTimeout(4);
    HTTPClient http;
    http.useHTTP10(true);
    http.setConnectTimeout(3000);
    http.setTimeout(3500);
    if (!http.begin(tls,origin+path)) return -1;
    http.addHeader("Cookie",String("luna_station=")+connection.stationToken);
    if (mime) http.addHeader("Content-Type",mime);
    const int rc=http.sendRequest(verb,body,length);
    if (rc!=200 || !out) { http.end(); return rc; }
    if (http.getSize()>=0 && size_t(http.getSize())>cap) { http.end(); return -1; }
    Bounded sink(out,cap);
    int transferred=http.writeToStream(&sink);
    if (transferred<0 || sink.failed || size_t(transferred)!=sink.n) { http.end(); return -1; }
    count=sink.n;
    http.end();
    return rc;
}
static bool post(const String& route,const char* json=nullptr) {
    size_t ignored=0;
    return request(route,"POST",json?"application/json":nullptr,
                   reinterpret_cast<uint8_t*>(const_cast<char*>(json)),json?strlen(json):0,
                   nullptr,0,ignored)==200;
}
// Stop on a chunk boundary so the microphone has released the recording buffer.
static size_t record(uint8_t* audio) {
    auto* pcm=reinterpret_cast<int16_t*>(audio+wav::headerSize);
    M5.Speaker.end();
    if (!M5.Mic.begin()) { caption.store("MIC UNAVAILABLE"); return 0; }
    size_t n=0;
    bool ok=true;
    mode.store(Listening);
    caption.store("TAP TO SEND");
    // Keep both queue slots fed so FreeRTOS scheduling does not leave gaps
    // between the 20 ms capture blocks. Drain at most two blocks on Send.
    size_t completed=0;
    uint32_t progress=millis();
    while (n+block<=maxSamples && online() && !takeTap()) {
        const size_t pending=M5.Mic.isRecording();
        const size_t captured=n/block>=pending ? n/block-pending : 0;
        if (captured>completed) { completed=captured; progress=millis(); }
        if (pending<2) {
            if (!M5.Mic.record(pcm+n,block,sampleRate,false)) { ok=false; break; }
            n+=block;
        } else {
            if (millis()-progress>=400) { ok=false; break; }
            sleepMs(5);
        }
    }
    const uint32_t drainStart=millis();
    while (ok && online() && M5.Mic.isRecording() && millis()-drainStart<400) sleepMs(5);
    if (M5.Mic.isRecording()) ok=false;
    M5.Mic.end();
    if (!online()) { caption.store("WI-FI LOST"); return 0; }
    if (!ok) { caption.store("MIC ERROR"); return 0; }
    if (n<sampleRate/4) { caption.store("TOO SHORT"); return 0; }
    wav::header(audio,n,sampleRate);
    return n*2+wav::headerSize;
}
struct SpeakerSession {
    bool running=false;
    bool ensure() {
        if (running) return true;
        running=M5.Speaker.begin();
        if (running) M5.Speaker.setVolume(120);
        return running;
    }
    void close() {
        if (running) M5.Speaker.end();
        running=false;
    }
    ~SpeakerSession() { close(); }
};
static bool play(SpeakerSession& speaker,uint8_t* data,const wav::Clip& clip,bool& cancelled) {
    const auto* pcm=reinterpret_cast<int16_t*>(data+clip.offset); // RIFF chunks are even-aligned.
    if (!speaker.ensure()) return false;
    if (!M5.Speaker.playRaw(pcm,clip.samples,clip.rate,false,1,channel)) return false;
    mode.store(Speaking);
    caption.store("TAP TO STOP");
    const uint32_t start=millis();
    const uint32_t limit=uint32_t(uint64_t(clip.samples)*1000/clip.rate)+2000;
    bool timeout=false;
    while (M5.Speaker.isPlaying(channel)) {
        if (takeTap() || !online()) { cancelled=true; break; }
        uint32_t t=millis()-start;
        if (t>limit) { timeout=true; break; }
        size_t offset=size_t(uint64_t(t)*clip.rate/1000);
        if (offset<clip.samples) {
            size_t remaining=clip.samples-offset, count=remaining<192?remaining:192;
            unsigned sum=0;
            for (size_t i=0;i<count;++i) sum+=abs(int(pcm[offset+i]));
            unsigned level=sum/count/32;
            mouth.store(level>255?255:level);
        } else mouth.store(0);
        sleepMs(10);
    }
    mouth.store(0);
    if (cancelled || timeout) {
        M5.Speaker.stop(channel);
        speaker.close(); // Silence locally before making the Stop request.
    } // On success the queue has used the buffer; keep the amp open between clips.
    mode.store(Waiting);
    return !timeout;
}
static Picture takePicture(Picture& slot) {
    std::lock_guard<std::mutex> hold(pictureLock);
    Picture p=slot;
    slot=Picture{};
    return p;
}
// A requested picture goes out as soon as the worker gets to it, in or out of a turn.
// No data: the camera is off, and an empty POST says so (the PC stops waiting).
static void sendRequested() {
    Picture p=takePicture(requested);
    if (!*p.id) return;
    size_t ignored=0;
    request(String("/look?for=")+p.id,"POST","image/jpeg",p.data,p.length,nullptr,0,ignored);
    free(p.data);
}
// Who's here: sent just before the recording, so the match is ready for the turn.
static void sendPresence() {
    Picture p=takePicture(presence);
    if (!p.data) return;
    size_t ignored=0;
    if (request("/look","POST","image/jpeg",p.data,p.length,nullptr,0,ignored)==403)
        presenceOffUntil.store(millis()+300000);     // an older Luna with it switched off on the PC: again in five minutes
    free(p.data);
}
static void converse(uint8_t* audio,size_t length,uint8_t* json,uint8_t* clipBytes) {
    sendPresence();
    caption.store("TAP TO STOP");
    mode.store(Waiting);
    size_t n=0;
    int rc=request("/talk","POST","audio/wav",audio,length,json,jsonCap,n);
    if (rc!=200) {
        caption.store(rc==409?"STILL ANSWERING":rc==401?"PAIR AGAIN":"VOICE SEND FAILED");
        return; // Never re-POST: the server may have accepted the turn.
    }
    JsonDocument doc;
    if (deserializeJson(doc,reinterpret_cast<const char*>(json),n)) { caption.store("BAD TURN RESPONSE"); return; }
    const char* id=doc["turn"]|"";
    if (!wav::turnId(id)) { caption.store("BAD TURN ID"); return; }
    String turn(id);
    const uint32_t began=millis();
    unsigned next=0, pollRetries=0, clipRetries=0;
    bool asking=false;
    SpeakerSession speaker;
    const char* endStatus="VOICE TIMEOUT";

    JsonDocument filter;
    filter["state"]=true; filter["clips"]=true; filter["stopped"]=true;
    filter["ask"]["title"]=true; filter["ask"]["body"]=true; filter["error"]=true;
    while (millis()-began<180000) {
        sendRequested();
        if (takeTap()) { endStatus="STOPPED"; break; }
        if (!online()) { endStatus="WI-FI LOST"; break; }
        rc=request("/turn/"+turn,"GET",nullptr,nullptr,0,json,jsonCap,n);
        if (rc==401 || rc==404) { endStatus=rc==401?"PAIR AGAIN":"TURN GONE"; break; }
        if (rc!=200 || deserializeJson(doc,reinterpret_cast<const char*>(json),n,
              DeserializationOption::Filter(filter),DeserializationOption::NestingLimit(8))) {
            if (++pollRetries==3) { endStatus="TURN CONNECTION LOST"; break; }
            sleepMs(300); continue;
        }
        pollRetries=0;
        if (doc["stopped"]|false) { caption.store("STOPPED"); return; }
        if (!doc["ask"].isNull()) {
            // a tool asking permission: shown on screen until ALLOW or DENY is tapped,
            // or the server stops waiting (its approval timeout)
            {
                // a new request (a second tool right after the first) replaces the one shown
                char title[sizeof askTitle], body[sizeof askBody];
                snprintf(title,sizeof title,"%s",doc["ask"]["title"]|"");
                snprintf(body,sizeof body,"%s",doc["ask"]["body"]|"");
                std::lock_guard<std::mutex> hold(askLock);
                if (!asking || strcmp(title,askTitle) || strcmp(body,askBody)) {
                    memcpy(askTitle,title,sizeof askTitle);
                    memcpy(askBody,body,sizeof askBody);
                    answered.store(0);
                }
                asking=true;
            }
            mode.store(Asking);              // again each round: a clip played in between sets Waiting
            caption.store("ALLOW OR DENY");
            const int choice=answered.exchange(0);
            if (choice && !post("/answer/"+turn,choice==1?"{\"allow\":true}":"{\"allow\":false}"))
                answered.store(choice);                       // not delivered: send it again next round
        } else if (asking) {
            asking=false;
            mode.store(Waiting);
            caption.store("TAP TO STOP");
        }
        unsigned clips=doc["clips"]|0U;
        bool done=!strcmp(doc["state"]|"","done");
        if (next<clips) {
            rc=request("/clip/"+turn+"/"+String(next),"GET",nullptr,nullptr,0,clipBytes,clipCap,n);
            if (takeTap()) { endStatus="STOPPED"; break; }
            if (rc!=200) {
                if (rc==401 || ++clipRetries>=3) {
                    endStatus=rc==401 ? "PAIR AGAIN" : "REPLY DOWNLOAD FAILED"; break;
                }
                sleepMs(250); continue; // Retry the same idempotent clip GET, never /talk.
            }
            wav::Clip clip;
            if (!wav::parse(clipBytes,n,clip)) { endStatus="BAD REPLY AUDIO"; break; }
            bool cancelled=false;
            if (!play(speaker,clipBytes,clip,cancelled)) { endStatus="SPEAKER ERROR"; break; }
            if (cancelled) { endStatus=online() ? "STOPPED" : "WI-FI LOST"; break; }
            ++next; clipRetries=0;
            continue;
        }
        if (done) {
            caption.store(doc["error"].isNull() ? "TAP TO TALK" : "VOICE ERROR");
            return;
        }
        for (int i=0;i<14 && taps.load()==0 && answered.load()==0;++i) sleepMs(20);
    }
    speaker.close();
    if (online()) post("/stop/"+turn);
    caption.store(endStatus);
}
static void worker(void*) {
    for (;;) {
        if (online()) sendRequested();
        if (!takeTap() || !online()) { sleepMs(15); continue; }
        uint8_t* audio=alloc(wav::headerSize+maxSamples*2);
        uint8_t* json=alloc(jsonCap);
        uint8_t* clips=alloc(clipCap);
        if (audio && json && clips) {
            const size_t n=record(audio);
            if (n) converse(audio,n,json,clips);
        } else caption.store("ENABLE PSRAM");
        free(audio); free(json); free(clips);
        mouth.store(0); taps.store(0); answered.store(0); mode.store(Ready);
    }
}
} // namespace

void tap() {
    if (started.load()) taps.store(1);
}
void presencePicture(uint8_t* jpeg,size_t length) {
    std::lock_guard<std::mutex> hold(pictureLock);
    free(presence.data);
    presence=Picture{jpeg,length,{}};
}
void requestedPicture(const char* id,uint8_t* jpeg,size_t length) {
    std::lock_guard<std::mutex> hold(pictureLock);
    free(requested.data);
    requested=Picture{jpeg,length,{}};
    snprintf(requested.id,sizeof requested.id,"%s",id);
}
bool presenceWanted() { return int32_t(millis()-presenceOffUntil.load())>=0; }
void answer(bool allow) {
    if (mode.load()==Asking) answered.store(allow ? 1 : 2);
}
bool request(char* title,size_t titleSize,char* body,size_t bodySize) {
    if (mode.load()!=Asking) return false;
    std::lock_guard<std::mutex> hold(askLock);
    snprintf(title,titleSize,"%s",askTitle);
    snprintf(body,bodySize,"%s",askBody);
    return true;
}
Mode currentMode() { return mode.load(); }
unsigned mouthLevel() { return mouth.load(); }
const char* statusText() { return caption.load(); }

void start(const Config& config) {
    if (started.load()) return;
    connection=config;
    if (xTaskCreate(worker,"luna_voice",12288,nullptr,1,nullptr)==pdPASS) {
        caption.store("TAP TO TALK"); started.store(true);
    } else caption.store("VOICE TASK FAILED");
}
} // namespace robot_voice
