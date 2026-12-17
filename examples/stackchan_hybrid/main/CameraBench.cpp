// SPDX-License-Identifier: Apache-2.0
#include "CameraBench.hpp"
#include "CameraEncoding.hpp"
#include "ExpressionTool.hpp"
#include "HybridPolicy.hpp"
#include "Tracking.hpp"
#include "esp_heap_caps.h"
#include "esp_jpeg_enc.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/idf_additions.h"
#include "live_esp32.h"
#include <algorithm>
#include <atomic>
#include <cstdlib>
#include <cstring>

namespace hybrid::bench {
namespace {
using namespace m5_camera;
using stackchan::tracking::Memory;
constexpr char tag[] = "CamBench";
constexpr unsigned capacity = 192;
constexpr unsigned guard = 64;
std::atomic<bool> busy{false}, cancel{false};

Memory memory() {
    return {heap_caps_get_free_size(MALLOC_CAP_SPIRAM),
            heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
            heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL | MALLOC_CAP_DMA)};
}

struct Window {
    int64_t start;
    uint32_t idle[2];
    live_esp32_status_t initial;
    Memory low;
    unsigned frames, voiced, samples;
    void begin() {
        frames = voiced = samples = 0;
        low = memory();
        live_esp32_status(&initial);
        for (int i=0; i<2; ++i) idle[i] = ulTaskGetIdleRunTimeCounterForCore(i);
        start = esp_timer_get_time();
    }
    void sample() {
        const auto m = memory();
        low.psram = std::min(low.psram,m.psram);
        low.internal = std::min(low.internal,m.internal);
        low.dma_block = std::min(low.dma_block,m.dma_block);
        ++samples;
        voiced += speaking.load();
    }
    void report(const char *phase) {
        const unsigned us = unsigned(esp_timer_get_time()-start);
        unsigned cpu[2];
        for (int i=0; i<2; ++i) {
            uint32_t delta = ulTaskGetIdleRunTimeCounterForCore(i)-idle[i];
            cpu[i] = 1000-unsigned(1000ULL*std::min(unsigned(delta),us)/std::max(1u,us));
        }
        live_esp32_status_t s{};
        live_esp32_status(&s);
        ESP_LOGI(tag,"phase=%s us=%u frames=%u cpu0_pm=%u cpu1_pm=%u speaking_pm=%u",
                 phase,us,frames,cpu[0],cpu[1],1000*voiced/std::max(1u,samples));
        ESP_LOGI(tag,"phase=%s internal_min=%u dma_block_min=%u psram_min=%u",
                 phase,unsigned(low.internal),unsigned(low.dma_block),unsigned(low.psram));
        ESP_LOGI(tag,"phase=%s rx=%u tx=%u drops=%u waits=%u rebuffer=%u dma_empty=%u",
                 phase,unsigned(s.received_packets-initial.received_packets),
                 unsigned(s.sent_packets-initial.sent_packets),unsigned(s.dropped_packets-initial.dropped_packets),
                 unsigned(s.playback_wait_timeouts-initial.playback_wait_timeouts),
                 unsigned(s.playout_rebuffers-initial.playout_rebuffers),
                 unsigned(s.speaker_dma_empty_events-initial.speaker_dma_empty_events));
    }
};

struct Run {
    Mode mode;
    const char *error = nullptr;
    int64_t limit = 0;
    Window window{};
    unsigned times[capacity]{}, sizes[capacity]{};
    uint8_t *work = nullptr;
    jpeg_enc_handle_t encoder = nullptr;
    bool complete = false;
    explicit Run(Mode m): mode(m) {}
    ~Run() {
        if (encoder) jpeg_enc_close(encoder);
        free(work);
    }
    bool fail(const char *why) {
        error = why;
        return false;
    }
    bool running() {
        if (complete || error) return false;
        if (cancel || esp_timer_get_time() >= limit) return fail("cancel_or_timeout");
        if (stackchan::tracking::enabled || stackchan::face::gestures_enabled)
            return fail("disable_tracking_and_actions");
        live_esp32_status_t s{};
        live_esp32_status(&s);
        if (s.photo_busy || s.tool_busy) return fail("camera_or_tool_busy");
        if (mode == Mode::Idle ? s.busy : (!s.active || !s.webrtc_connected || s.standby || s.muted))
            return fail("session_state");
        if (memory().critical()) return fail("memory");
        return true;
    }
    bool prepare() {
        if (!memory().can_stream()) return fail("headroom");
        work = static_cast<uint8_t *>(heap_caps_aligned_alloc(
            16,JPEG_WORKSPACE_BYTES+guard,MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT));
        if (!work) return fail("workspace");
        memset(work+JPEG_WORKSPACE_BYTES,0xa5,guard);
        jpeg_enc_config_t cfg = DEFAULT_JPEG_ENC_CONFIG();
        cfg.width = WIDTH;
        cfg.height = HEIGHT;
        cfg.src_type = JPEG_PIXEL_FORMAT_RGB565_BE;
        cfg.subsampling = JPEG_SUBSAMPLE_420;
        cfg.quality = 60;
        cfg.task_enable = false;
        if (jpeg_enc_open(&cfg,&encoder) != JPEG_ERR_OK) return fail("encoder");
        return running();
    }
    void consume(uint8_t *raw) {
        if (!encoder) {
            if (!window.frames) window.begin();
            window.sample();
            ++window.frames;
            if (esp_timer_get_time()-window.start < 3000000) return;
            --window.frames; // elapsed time between first and last dequeue
            window.report("raw");
            if (prepare()) window.begin();
            return;
        }
        if (reinterpret_cast<uintptr_t>(raw)%16) {
            fail("alignment");
            return;
        }
        int bytes = 0;
        const auto start = esp_timer_get_time();
        auto rc = jpeg_enc_process(encoder, raw, FRAME_BYTES, work, JPEG_WORKSPACE_BYTES, &bytes);
        const unsigned elapsed = unsigned(esp_timer_get_time()-start);
        for (unsigned i=0; i<guard; ++i) {
            if (work[JPEG_WORKSPACE_BYTES+i] != 0xa5) {
                fail("guard");
                return;
            }
        }
        if (rc != JPEG_ERR_OK || bytes < 4 || unsigned(bytes)>JPEG_WORKSPACE_BYTES ||
            work[0]!=0xff || work[1]!=0xd8 || work[bytes-2]!=0xff || work[bytes-1]!=0xd9) {
            fail("invalid_jpeg");
            return;
        }
        times[window.frames] = elapsed;
        sizes[window.frames++] = unsigned(bytes);
        window.sample();
        complete = window.frames >= capacity || esp_timer_get_time()-window.start >= 6000000;
        if (complete) window.report("jpeg");
        else vTaskDelay(1);
    }
    void distribution(const char *name, unsigned *values) {
        const auto n = window.frames;
        std::sort(values,values+n);
        uint64_t total = 0;
        for (unsigned i=0; i<n; ++i) total += values[i];
        ESP_LOGI(tag,"%s mean=%u p50=%u p95=%u max=%u",name,unsigned(total/n),
                 values[(n-1)/2],values[(95*n-1)/100],values[n-1]);
    }
    void execute();
};
Run *current; // Single benchmark worker, synchronous board callbacks.
void Run::execute() {
    limit = esp_timer_get_time()+30000000;
    if (!running()) return;
    if (mode == Mode::Speech) {
        ESP_LOGI(tag,"waiting_for_speech");
        while (!speaking.load()) {
            if (!running()) return;
            vTaskDelay(pdMS_TO_TICKS(25));
        }
    }
    limit = esp_timer_get_time()+18000000;
    window.begin();
    do {
        if (!running()) return;
        window.sample();
        vTaskDelay(pdMS_TO_TICKS(50));
    } while (esp_timer_get_time()-window.start < 2000000);
    window.report("base");
    if (!memory().can_stream()) { fail("camera_headroom"); return; }
    if (!running()) return;
    window.frames = 0;
    current = this;
    const auto rc = board::bench_stream([] {return current->running();},
                                        [](uint8_t *frame) {current->consume(frame);});
    current = nullptr;
    if (rc != ESP_OK) {
        ESP_LOGW(tag,"camera=%s",esp_err_to_name(rc));
        fail("camera");
    }
    if (complete && !error) {
        window.report("jpeg");
        distribution("encode_us",times);
        distribution("jpeg_bytes",sizes);
    }
}

void worker(void *arg) {
    const Mode mode = *static_cast<Mode *>(arg);
    ESP_LOGI(tag,"begin mode=%s q=60 local_only=1",mode==Mode::Idle?"idle":mode==Mode::Live?"live":"speech");
    const char *error;
    {
        Run run(mode);
        run.execute();
        error = run.error;
    }
    const auto m = memory();
    ESP_LOGI(tag,"end result=%s internal=%u psram=%u stack_left=%u",error?error:"ok",
             unsigned(m.internal),unsigned(m.psram),unsigned(uxTaskGetStackHighWaterMark(nullptr)));
    busy = false;
    vTaskDeleteWithCaps(nullptr);
}
} // namespace

void start(Mode mode) {
    static Mode requested;
    if (busy.exchange(true)) { ESP_LOGW(tag,"busy"); return; }
    cancel = false;
    requested = mode;
    TaskHandle_t task = nullptr;
    if (xTaskCreatePinnedToCoreWithCaps(worker,"cam_bench",20480,&requested,2,&task,1,
            MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT) != pdPASS) {
        busy = false;
        ESP_LOGE(tag,"end result=task_memory");
    }
}
void stop() { cancel = true; }
} // namespace hybrid::bench
