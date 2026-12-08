#include <cassert>
#include <vector>
#include "../firmware/wav_codec.h"

int main() {
    std::vector<uint8_t> b(52,0);
    wav::Clip clip;
    wav::header(b.data(),4,16000);
    assert(wav::parse(b.data(),b.size(),clip) && clip.offset==44 && clip.samples==4 && clip.rate==16000);
    assert(wav::le32(b.data()+28)==32000 && wav::le32(b.data()+40)==8);
    assert(!wav::parse(b.data(),b.size()-1,clip));
    assert(!wav::parse(b.data(),11,clip));
    wav::wr16(b.data()+22,2);
    assert(!wav::parse(b.data(),b.size(),clip));
    wav::header(b.data(),4,24000);
    assert(wav::parse(b.data(),b.size(),clip) && clip.rate==24000);

    // RIFF metadata with an odd payload requires a pad byte.
    uint8_t junk[]{'J','U','N','K',1,0,0,0,99,0};
    b.insert(b.begin()+12,junk,junk+sizeof junk);
    wav::wr32(b.data()+4,b.size()-8);
    assert(wav::parse(b.data(),b.size(),clip) && clip.offset==54 && clip.rate==24000);
    wav::wr32(b.data()+16,0xffffffffU);
    assert(!wav::parse(b.data(),b.size(),clip));
    assert(wav::turnId("ABcd_12-xy"));
    assert(!wav::turnId("../unexpected") && !wav::turnId("a?b") && !wav::turnId(""));
}
