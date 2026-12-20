// SPDX-License-Identifier: Apache-2.0
#pragma once
#include "PhotoPixels.hpp"
#include "CameraEncoding.hpp"
#include "esp_jpeg_enc.h"
#include <mutex>

namespace alpha_vision {
namespace photo {
using namespace m5_camera;
inline std::mutex lock;
inline unsigned sequence, pending;
inline uint8_t *result;
inline std::atomic<uint8_t *> preview{nullptr};

inline void dispose(uint8_t *data) {
    if (data) {
        memset(data, 0, FRAME_BYTES);
        heap_caps_free(data);
    }
}

inline unsigned request() {
    std::lock_guard<std::mutex> guard(lock);
    return pending;
}

// The camera worker alone touches the sensor. Late frames cannot outlive
// a cancelled request or be returned to another tool invocation.
inline void shoot(unsigned ticket, StackChanCamera *camera, bool cold) {
    uint8_t *pixels = nullptr;
    if (camera && stackchan::face::chat_active && (!cold || camera->ReadVisionFrame()) &&
        request()==ticket && camera->ReadVisionFrame() &&
        camera->GetFrameWidth()==WIDTH && camera->GetFrameHeight()==HEIGHT &&
        camera->GetFrameSize()==FRAME_BYTES && camera->GetFrameData()) {
        const auto fmt = camera->GetFrameFormat();
        if (fmt==V4L2_PIX_FMT_YUYV || fmt==V4L2_PIX_FMT_UYVY) {
            pixels = static_cast<uint8_t *>(heap_caps_aligned_alloc(
                16, FRAME_BYTES, MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT));
            if (pixels) {
                memcpy(pixels,camera->GetFrameData(),FRAME_BYTES);
                photo_pixels(pixels,FRAME_BYTES,fmt==V4L2_PIX_FMT_UYVY);
            }
        }
    }
    std::lock_guard<std::mutex> guard(lock);
    if (ticket != pending) { dispose(pixels); return; }
    result = pixels;
    pending = 0;
}

inline bool encode(uint8_t *pixels, uint8_t *out, size_t cap, size_t &length) {
    auto *scratch = static_cast<uint8_t *>(heap_caps_aligned_alloc(
        16,JPEG_WORKSPACE_BYTES+64,MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT));
    if (!scratch) return false;
    uint8_t quality = 0;
    memset(scratch+JPEG_WORKSPACE_BYTES,0xa5,64);
    bool ok = encode_to_budget(out,cap,length,scratch,JPEG_WORKSPACE_BYTES,quality,
        [&](uint8_t q, uint8_t *dst, size_t size) -> int {
            jpeg_enc_config_t cfg = DEFAULT_JPEG_ENC_CONFIG();
            cfg.width=WIDTH;
            cfg.height=HEIGHT;
            cfg.src_type=JPEG_PIXEL_FORMAT_RGB565_BE;
            cfg.quality=q;
            cfg.task_enable=false;
            jpeg_enc_handle_t enc=nullptr;
            if (jpeg_enc_open(&cfg,&enc)!=JPEG_ERR_OK) return -1;
            int n=0;
            auto rc=jpeg_enc_process(enc,pixels,FRAME_BYTES,dst,int(size),&n);
            jpeg_enc_close(enc);
            for (unsigned i=0; i<64; ++i)
                if (scratch[size+i]!=0xa5) return -1;
            return rc==JPEG_ERR_OK ? n : -1;
        });
    memset(scratch,0,JPEG_WORKSPACE_BYTES);
    heap_caps_free(scratch);
    return ok;
}
}
}
