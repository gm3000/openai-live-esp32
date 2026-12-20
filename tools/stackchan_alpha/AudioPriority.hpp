// SPDX-License-Identifier: Apache-2.0
#pragma once
#include <cstdint>

namespace alpha_vision {
// UI task owns the history. Only the current level crosses to the camera task.
struct AudioPriority {
    uint32_t last_ms{}, buffers{}, lost{}, stalls{}, cycles{};
    unsigned level{}, events{};
    bool active{};
    unsigned update(bool call, uint32_t now, uint32_t b, uint32_t l, uint32_t s, uint32_t c) {
        if (!call || !active || b<buffers || l<lost || s<stalls || c<cycles) {
            level=0;
            last_ms=now;
        } else {
            const auto age=now-last_ms;
            const bool severe=b>buffers || l-lost>=3 || s-stalls>=2 || c-cycles>=3;
            if (severe || l>lost || s>stalls) {
                if (!level) ++events;
                level=severe || (level && age<2000) ? 2 : 1;
                last_ms=now;
            } else if (level && age>=4000) {
                --level;
                last_ms=now;
            }
        }
        active=call;
        buffers=b; lost=l; stalls=s; cycles=c;
        return level;
    }
    static unsigned interval(bool call, unsigned pressure) {
        return !call ? 145 : pressure>=2 ? 640 : pressure ? 440 : 245;
    }
};
}
