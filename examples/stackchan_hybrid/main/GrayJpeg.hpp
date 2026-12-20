// SPDX-License-Identifier: Apache-2.0
#pragma once
#include "CameraEncoding.hpp"
#include "esp_heap_caps.h"
#include "esp_jpeg_enc.h"
#include "esp_timer.h"
#include "HybridPolicy.hpp"

namespace stackchan::vision {
// Owned only by the capture task. Keep the large output buffer off internal RAM.
class GrayJpeg {
    static constexpr unsigned pixels = 320*240;
    static constexpr unsigned capacity = m5_camera::JPEG_WORKSPACE_BYTES;
    uint8_t *storage = nullptr;
    jpeg_enc_handle_t encoder = nullptr;
public:
    void release() {
        if (encoder) jpeg_enc_close(encoder);
        if (storage) {
            memset(storage,0,pixels+capacity+64);
            heap_caps_free(storage);
        }
        encoder = nullptr;
        storage = nullptr;
    }
    uint8_t *input() {
        if (!encoder) {
            auto cfg = gray_config();
            if (jpeg_enc_open(&cfg,&encoder) != JPEG_ERR_OK) return nullptr;
            storage = static_cast<uint8_t *>(heap_caps_aligned_alloc(
                16,pixels+capacity+64,MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT));
            if (!storage) { release(); return nullptr; }
        }
        return storage;
    }
    unsigned encode(const uint8_t *rgb, uint8_t *out, unsigned limit, int luma_offset = -1) {
        if (!input()) return 0;
        const auto start = esp_timer_get_time();
        for (unsigned i=0; i<pixels; ++i) {
            if (luma_offset >= 0) { storage[i] = rgb[2*i+luma_offset]; continue; }
            unsigned p = (rgb[2*i]<<8) | rgb[2*i+1];
            storage[i] = ((p>>11)*77 + ((p>>5)&63)*75 + (p&31)*29)>>5;
        }
        return encode_gray(out,limit,start);
    }
    unsigned encode_gray(uint8_t *out, unsigned limit, int64_t start) {
        if (!storage || !encoder || !out) return 0;
        auto dst = storage+pixels;
        memset(dst+capacity,0xa5,64);
        int n = 0;
        auto rc = jpeg_enc_process(encoder,storage,pixels,dst,capacity,&n);
        hybrid::encode_ms = (esp_timer_get_time()-start)/1000;
        for (unsigned i=0;i<64;i++)
            if (dst[capacity+i]!=0xa5) { release(); return 0; }
        if (rc!=JPEG_ERR_OK || n<4 || unsigned(n)>limit || dst[0]!=255 ||
            dst[1]!=216 || dst[n-2]!=255 || dst[n-1]!=217) return 0;
        memcpy(out,dst,n);
        return n;
    }
private:
    static jpeg_enc_config_t gray_config() {
        jpeg_enc_config_t cfg = DEFAULT_JPEG_ENC_CONFIG();
        cfg.width=320;
        cfg.height=240;
        cfg.src_type=JPEG_PIXEL_FORMAT_GRAY;
        cfg.subsampling=JPEG_SUBSAMPLE_GRAY;
        cfg.quality=60;
        cfg.task_enable=false;
        return cfg;
    }
};
}
