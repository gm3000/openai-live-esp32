// SPDX-License-Identifier: Apache-2.0
#include "RemoteVision.hpp"
#include "Tracking.hpp"
#ifdef STACKCHAN_HYBRID
#include "GrayJpeg.hpp"
#include "ViewConsent.hpp"
#endif
#include "lan.hpp"
#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include <algorithm>
#include <cstring>

namespace stackchan::vision {
namespace {
uint8_t *gray;
unsigned bytes = Pixels;
#ifdef STACKCHAN_HYBRID
GrayJpeg jpeg;
#endif
SemaphoreHandle_t mutex, done;
uint32_t serial, generation;
unsigned offset;
bool pending;
#ifdef STACKCHAN_HYBRID
bool share;
#endif
uint8_t result[5];

uint8_t luma(const uint8_t *src) {
    unsigned pixel = (src[0] << 8) | src[1];
    return ((pixel >> 11) * 77 + ((pixel >> 5) & 63) * 75 + (pixel & 31) * 29) >> 5;
}
}

#ifdef STACKCHAN_HYBRID
void release_encoder() { jpeg.release(); }
#endif
bool init() {
    gray = static_cast<uint8_t *>(heap_caps_malloc(Pixels, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    mutex = xSemaphoreCreateMutex();
    done = xSemaphoreCreateBinary();
    return gray && mutex && done;
}

// Camera task owns the buffer except while a single request is pending.
bool detect(const uint8_t *rgb, bool (*running)(), uint32_t epoch,
            int &x, int &y, unsigned &count) {
    const auto start = esp_timer_get_time();
    unsigned length = Pixels;
#ifdef STACKCHAN_HYBRID
    const bool authorized = hybrid::view.permitted();
    const unsigned encoded = jpeg.encode(rgb,gray,Pixels-1);
    if (encoded) length = encoded;
    else ++hybrid::fallback_frames;
    if (!encoded)
#endif
    for (unsigned i = 0; i < Pixels; ++i) {
        auto p = rgb + (i / 160) * 1280 + (i % 160) * 4;
        gray[i] = (luma(p) + luma(p+2) + luma(p+640) + luma(p+642)) / 4;
    }
    xSemaphoreTake(mutex, portMAX_DELAY);
    xSemaphoreTake(done, 0);
    bytes = length;
#ifdef STACKCHAN_HYBRID
    share = authorized && hybrid::view.permitted();
#endif
    ++serial;
    generation = epoch;
    offset = 0;
    pending = true;
    xSemaphoreGive(mutex);
    bool ok = false;
    while (running() && esp_timer_get_time() - start < 480000) {
        if (xSemaphoreTake(done, pdMS_TO_TICKS(20))) {
            ok = true;
            break;
        }
    }
    xSemaphoreTake(mutex, portMAX_DELAY);
    pending = false;
    if (ok) {
        count = result[0];
        if (count == 1) {
            x = (result[1] << 8) | result[2];
            y = (result[3] << 8) | result[4];
        }
    }
    xSemaphoreGive(mutex);
    memset(gray, 0, Pixels);
    return ok && count <= 2;
}

// Network task never waits on capture, detection or motion.
bool next(uint8_t *packet) {
    if (!tracking::enabled || !mutex || !xSemaphoreTake(mutex, 0)) return false;
    bool send = pending && offset < bytes && generation == tracking::epoch && !tracking::pauses;
    if (send) {
        packet[0] = bytes == Pixels ? 'V' : 'J';
#ifdef STACKCHAN_HYBRID
        if (bytes != Pixels && share && hybrid::view.permitted()) packet[0] = 'K';
#endif
        memcpy(packet+1, &serial, 4);
        packet[5] = offset / (bytes == Pixels ? Chunk : Chunk-2);
        const unsigned header = bytes == Pixels ? 6 : 8;
        if (header == 8) {
            packet[6] = bytes >> 8;
            packet[7] = bytes & 255;
        }
        const unsigned n = std::min(lan::Frame-header,bytes-offset);
        memcpy(packet+header, gray+offset, n);
        memset(packet+header+n,0,lan::Frame-header-n);
        offset += n;
    }
    xSemaphoreGive(mutex);
    return send;
}

void retry(const uint8_t *packet) {
    if (!xSemaphoreTake(mutex, 0)) return;
    if (pending && !memcmp(packet+1, &serial, 4))
        offset = packet[5] * (bytes == Pixels ? Chunk : Chunk-2);
    xSemaphoreGive(mutex);
}

void receive(const uint8_t *packet) {
    if (!mutex || !xSemaphoreTake(mutex, 0)) return;
    if (pending && offset == bytes && generation == tracking::epoch &&
        tracking::enabled && !memcmp(packet+1, &serial, 4)) {
        memcpy(result, packet+5, sizeof result);
        pending = false;
        xSemaphoreGive(done);
    }
    xSemaphoreGive(mutex);
}
}
