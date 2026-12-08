#pragma once
#include <stddef.h>
#include <stdint.h>
#include <string.h>
namespace wav {
inline uint16_t le16(const uint8_t* p) { return uint16_t(p[0]) | uint16_t(p[1]) << 8; }
inline uint32_t le32(const uint8_t* p) { return uint32_t(le16(p)) | uint32_t(le16(p+2)) << 16; }
inline void wr16(uint8_t* p, uint16_t n) { p[0]=uint8_t(n); p[1]=uint8_t(n>>8); }
inline void wr32(uint8_t* p, uint32_t n) { wr16(p,uint16_t(n)); wr16(p+2,uint16_t(n>>16)); }
constexpr size_t headerSize=44;
inline void header(uint8_t* p,uint32_t samples,uint32_t rate) {
    memcpy(p,"RIFF",4); wr32(p+4,36+samples*2); memcpy(p+8,"WAVEfmt ",8);
    wr32(p+16,16); wr16(p+20,1); wr16(p+22,1); wr32(p+24,rate); wr32(p+28,rate*2);
    wr16(p+32,2); wr16(p+34,16); memcpy(p+36,"data",4); wr32(p+40,samples*2);
}
struct Clip { size_t offset=0, samples=0; uint32_t rate=0; };
inline bool parse(const uint8_t* p,size_t size,Clip& result) {
    result={};
    if (size<12 || memcmp(p,"RIFF",4) || memcmp(p+8,"WAVE",4)) return false;
    const size_t riff=le32(p+4);
    if (riff>size-8 || riff<4) return false;
    const size_t end=riff+8; uint32_t rate=0;
    for (size_t i=12; end-i>=8;) {
        size_t n=le32(p+i+4), body=i+8;
        if (n>end-body || ((n&1) && n==end-body)) return false;
        if (!memcmp(p+i,"fmt ",4)) {
            if (n<16 || le16(p+body)!=1 || le16(p+body+2)!=1 ||
                le16(p+body+12)!=2 || le16(p+body+14)!=16) return false;
            rate=le32(p+body+4);
            if (rate<8000 || rate>48000 || le32(p+body+8)!=rate*2) return false;
        } else if (!memcmp(p+i,"data",4)) {
            if (!rate || n==0 || (n&1)) return false;
            result.offset=body; result.samples=n/2; result.rate=rate;
            return true;
        }
        i=body+n+(n&1);
    }
    return false;
}
inline bool turnId(const char* s) {
    if (!s) return false;
    size_t n=0;
    for (; *s; ++s) {
        char c=*s;
        if (++n>96 || !((c>='a'&&c<='z')||(c>='A'&&c<='Z')||(c>='0'&&c<='9')||c=='_'||c=='-')) return false;
    }
    return n>0;
}
} // namespace wav
