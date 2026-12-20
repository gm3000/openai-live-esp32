// SPDX-License-Identifier: Apache-2.0
#pragma once
#include <cstddef>
#include <cstdint>

namespace alpha_vision {
// Packed QVGA YUYV or UYVY. The camera owns the MMAP slot again after QBUF.
inline bool copy_luma(const void *src, size_t mapped, size_t used, unsigned width,
                      unsigned height, bool uyvy, uint8_t *out, size_t capacity) {
    constexpr size_t pixels = 320 * 240;
    if (!src || !out || width != 320 || height != 240 || capacity < pixels ||
        used != pixels * 2 || mapped < used) return false;
    const auto *p = static_cast<const uint8_t *>(src) + (uyvy ? 1 : 0);
    for (size_t i = 0; i < pixels; ++i) out[i] = p[i * 2];
    return true;
}
}
