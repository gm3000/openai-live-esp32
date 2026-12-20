// SPDX-License-Identifier: Apache-2.0
#pragma once
#include <cstdint>

namespace alpha_vision {
struct PendingFrame {
    uint32_t id, generation;
    int64_t captured, started, sent;
    int64_t sent_us = 0;
};

// Two metadata slots only. JPEG memory is reusable once send() completes.
struct VisionWindow {
    static constexpr int64_t deadline = 1200;
    static constexpr int64_t fresh = 500;
    static constexpr unsigned limit = 3;
    PendingFrame frames[2]{};
    unsigned size{}, strikes{}, expired{}, late{}, slow{}, rejected{};
    enum Result { Ignore, Drop, Use };
    bool full() const { return size==2; }
    bool broken() const { return strikes>=limit; }
    void pop() { frames[0]=frames[1]; --size; }
    void expire(int64_t now) {
        while (size && now-frames[0].started>=deadline) {
            pop();
            ++expired;
            ++strikes;
        }
    }
    Result receive(uint32_t id, int64_t now, bool valid, PendingFrame &out) {
        expire(now);
        if (!size || (id!=frames[0].id && (size<2 || frames[1].id!=id))) {
            ++late;
            return Ignore;
        }
        if (id!=frames[0].id) { pop(); ++late; }
        out=frames[0];
        pop();
        if (!valid) { ++rejected; ++strikes; return Drop; }
        strikes=0;
        if (now-out.captured>=fresh) { ++slow; return Drop; }
        return Use;
    }
};
}
