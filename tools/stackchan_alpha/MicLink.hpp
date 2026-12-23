// SPDX-License-Identifier: Apache-2.0
#pragma once
#include "Relay.hpp"
#include "MicProbe.hpp"

namespace alpha_mic { namespace {
// Manual diagnostics only. Event records use the existing paired channel.
// The header and two planes are little-endian on ESP32-S3.
class MicLink {
    hybrid::Exchange link;
    static_assert(lan::Frame==frames*sizeof(int16_t));
    bool send_record() {
        bool ok=sc_seal(link.channel,lan::Event,link.plain,lan::Frame,link.wire)==lan::Max &&
                link.transfer(true,lan::Max);
        memset(link.plain,0,sizeof link.plain);
        return ok;
    }
    bool exchange(const char *request,const char *reply) {
        memset(link.plain,0,sizeof link.plain);
        memcpy(link.plain,request,strlen(request));
        return send_record() && link.transfer(false,lan::Max) &&
               sc_open_packet(link.channel,link.wire,lan::Max,link.plain)==lan::Event &&
               !memcmp(link.plain,reply,strlen(reply)+1);
    }
public:
    explicit MicLink(bool (*cancel)()) : link{cancel} {}
    bool start() {
        return link.authenticate(lan::Metrics) && exchange("M105START","M105READY");
    }
    bool send_frame(unsigned seq,int ms,const Sample &s,unsigned us,const int16_t *pcm) {
        if (seq>=1150 || ms<0 || ms>=23000 || link.cancelled()) return false;
        link.deadline=hybrid::ms()+150;
        memset(link.plain,0,sizeof link.plain);
        memcpy(link.plain,"M105",4);
        const int16_t lag=s.valid ? int16_t(std::lround(s.lag*1000)) : 32767;
        const uint16_t meta[]={uint16_t(seq),uint16_t(ms),uint16_t(lag),uint16_t(std::min(us,65535u))};
        memcpy(link.plain+4,meta,sizeof meta);
        if (!send_record()) return false;
        for (int slot : {0,2}) {
            for (int i=0;i<frames;++i) memcpy(link.plain+i*2,pcm+4*i+slot,2);
            if (!send_record()) return false;
        }
        return true;
    }
    bool finish() {
        link.deadline=hybrid::ms()+1500;
        return exchange("M105DONE","M105ACK");
    }
};
} }
