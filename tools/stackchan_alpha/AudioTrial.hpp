// SPDX-License-Identifier: Apache-2.0
#pragma once
#include <cstdint>

namespace alpha_vision {
// Runs only inside a user-enabled Live vision stream. Never touches the
// tracking switch, microphone, session or motion permissions.
struct AudioTrial {
    enum Phase : uint32_t { Normal, Voice, Wire, Capture, Encode, Full };
    static constexpr uint32_t period = 10000;
    static constexpr unsigned spacing = 440;
    uint32_t start{};
    bool running{}, consumed{};

    void arm(uint32_t now, bool eligible) {
        if (consumed) return;
        consumed = true;
        running = eligible;
        start = now;
    }
    Phase phase(uint32_t now, bool eligible) {
        const uint32_t slot = (now - start) / period;
        if (!eligible || slot >= 5) running = false;
        return running ? Phase(slot + 1) : Normal;
    }
};
}
