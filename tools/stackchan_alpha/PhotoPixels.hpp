// SPDX-License-Identifier: Apache-2.0
#pragma once
#include <algorithm>
#include <cstddef>
#include <cstdint>

namespace alpha_vision {
// Convert pairs in place to the big-endian RGB565 used by the SDK JPEG encoder.
inline bool photo_pixels(uint8_t *p, size_t bytes, bool uyvy) {
    if (!p || !bytes || bytes % 4) return false;
    auto clip = [](int x) { return std::clamp((x + 128) >> 8, 0, 255); };
    while (bytes) {
        const int cb = p[uyvy ? 0 : 1] - 128;
        const int cr = p[uyvy ? 2 : 3] - 128;
        for (int i : {0, 2}) {
            const int y = 298 * (int(p[i + int(uyvy)]) - 16);
            const int r = clip(y + 409*cr);
            const int g = clip(y - 100*cb - 208*cr);
            const int b = clip(y + 516*cb);
            p[i] = (r & 248) | (g >> 5);
            p[i+1] = ((g & 28) << 3) | (b >> 3);
        }
        p += 4;
        bytes -= 4;
    }
    return true;
}
}
