#include <cassert>
#include <string>
#include <vector>
#include "../firmware/portrait_core.h"
int main() {
    SseReader<64> reader;
    std::vector<std::string> found;
    auto feed = [&](const std::string& s) {
        for (char c : s) reader.feed(c, [&](const char* p){ found.emplace_back(p); });
    };
    feed(": ping\n\ndata: {\"t\":");
    assert(found.empty());
    feed("\"stage\"}\r\n\r\n");
    assert(found.size()==1 && found[0]=="{\"t\":\"stage\"}");
    feed("data: one\ndata:two\n\n");
    assert(found.size()==2 && found[1]=="one\ntwo");
    feed("data: "+std::string(70,'a')+"\n\n");
    feed("data: "+std::string(45,'a')+"\ndata: "+std::string(45,'b')+"\n\n");
    assert(found.size()==2);
    feed("data: partial"); reader.reset(); feed("data: reconnect\n\n");
    assert(found.size()==3 && found[2]=="reconnect");
    assert(parseStage("listening")==Stage::Listening);
    assert(parseStage("thinking")==Stage::Thinking);
    assert(parseStage("speaking")==Stage::Speaking);
    assert(parseStage("idle")==Stage::Idle);
}
