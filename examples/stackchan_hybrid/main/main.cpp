// SPDX-License-Identifier: Apache-2.0
#include "AppSupport.hpp"
#include "Battery.hpp"
#include "Board.hpp"
#include "Broker.hpp"
#include "CameraBench.hpp"
#include "HybridPolicy.hpp"
#include "ViewConsent.hpp"
#include "Interaction.hpp"
#include "ExpressionTool.hpp"
#include "Lights.hpp"
#include "Motion.hpp"
#include "Tracking.hpp"
#include "driver/usb_serial_jtag.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "live_esp32.h"
#include "nvs_flash.h"
#include <cstring>

namespace {
constexpr char TAG[] = "Hybrid";

esp_err_t execute(void *ctx, const char *name, const char *args, char *out, size_t cap,
                  bool (*cancelled)(void *), void *cancel_ctx) {
    if (!hybrid::allowed(name)) return ESP_ERR_NOT_SUPPORTED;
    if (!strcmp(name,"set_view")) {
        using namespace stackchan;
        bool enable = false;
        if (!out || cap < 128 || !face::parse_enabled(args,enable)) return ESP_ERR_INVALID_ARG;
        if (!enable) {
            hybrid::view.stop();
            snprintf(out,cap,"VIEW off. Local tracking unchanged.");
            return ESP_OK;
        }
        live_transcript_t captions{};
        live_esp32_transcripts(&captions);
        const char *latest = "";
        for (unsigned i=captions.count; i; --i) {
            if (captions.blocks[i-1].speaker == LIVE_SPEAKER_USER) {
                latest = captions.blocks[i-1].text;
                break;
            }
        }
        if (!face::chat_active || !tracking::available || !cancelled || cancelled(cancel_ctx) ||
            !hybrid::view.request(esp_timer_get_time()/1000,latest)) {
            snprintf(out,cap,"VIEW not started. Ask user to say 开启看物 as a separate command.");
            return ESP_ERR_INVALID_STATE;
        }
        face::gestures_enabled = false;
        face::nod_ticket.cancel();
        tracking::enable(true);
        if (!tracking::enabled || !face::chat_active || cancelled(cancel_ctx)) {
            hybrid::view.stop();
            snprintf(out,cap,"VIEW cancelled.");
            return ESP_ERR_INVALID_STATE;
        }
        snprintf(out,cap,"VIEW requested. Eyes only. Wait for the VIEW label. No photo needed.");
        return ESP_OK;
    }
    return stackchan::execute_tool(ctx,name,args,out,cap,cancelled,cancel_ctx);
}

esp_err_t snapshot(void *ctx, uint8_t *jpeg, size_t capacity, size_t *length) {
    if (!stackchan::face::chat_active.load() || hybrid::view.state) return ESP_ERR_INVALID_STATE;
    return stackchan::capture_photo(ctx,jpeg,capacity,length);
}

void report(const live_esp32_status_t &s) {
    ESP_LOGI(TAG,"busy=%d active=%d peer=%d tx=%u rx=%u drops=%u rebuffer=%u dma_empty=%u internal=%u min=%u psram=%u",
             s.busy,s.active,s.webrtc_connected,unsigned(s.sent_packets),unsigned(s.received_packets),
             unsigned(s.dropped_packets),unsigned(s.playout_rebuffers),unsigned(s.speaker_dma_empty_events),
             unsigned(heap_caps_get_free_size(MALLOC_CAP_INTERNAL|MALLOC_CAP_8BIT)),
             unsigned(heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL|MALLOC_CAP_8BIT)),
             unsigned(heap_caps_get_free_size(MALLOC_CAP_SPIRAM)));
}
}

extern "C" void app_main() {
    ESP_ERROR_CHECK(nvs_flash_init());
    board::audio_init();
    stackchan::init();
    static live_esp32_config_t cfg{};
    cfg.create_session = hybrid::create_session;
    cfg.model = "gpt-live-1.1";
    cfg.responses_model = "gpt-6-luna";
    cfg.playout_buffer_ms = 240;
    cfg.wake_on_speech = true;
    cfg.idle_timeout_s = 30;
    cfg.instructions = hybrid::instructions;
    cfg.responses_instructions = hybrid::responses;
    cfg.responses_web_search = true;
    cfg.tools_json = stackchan::TOOLS_JSON;
    cfg.capture_photo = snapshot;
    cfg.execute_tool = execute;
    cfg.audio_open = board::audio_open;
    cfg.audio_close = board::audio_close;
    cfg.read = stackchan::read_audio;
    cfg.write = stackchan::write_audio;
    cfg.output_starvations = board::audio_starvations;
    ESP_ERROR_CHECK(live_esp32_init(&cfg));
    hybrid::init_vision();
    board::view_init("StackChan");
    board::wifi_init();
    ESP_ERROR_CHECK(stackchan::init_console());
    ESP_LOGI(TAG,"StackChan V0.12.1 natural interaction ready");
    char line[80];
    size_t used = 0;
    int64_t next = 0;
    bool was_busy = false;
    hybrid::VoiceMonitor monitor;
    unsigned recoveries = 0;
    for (;;) {
        char buf[64];
        int n = usb_serial_jtag_read_bytes(buf,sizeof buf,pdMS_TO_TICKS(50));
        for (int i=0; i<n; ++i) {
            if (buf[i]=='\r') continue;
            if (buf[i]!='\n') {
                if (used < sizeof line-1) line[used++] = buf[i];
                continue;
            }
            line[used]=0;
            used=0;
            if (!strcmp(line,"bench idle")) hybrid::bench::start(hybrid::bench::Mode::Idle);
            else if (!strcmp(line,"bench live")) hybrid::bench::start(hybrid::bench::Mode::Live);
            else if (!strcmp(line,"bench speech")) hybrid::bench::start(hybrid::bench::Mode::Speech);
            else if (!strcmp(line,"bench stop")) hybrid::bench::stop();
            else if (!strcmp(line,"live start") && board::wifi_ready()) live_esp32_start();
            else if (!strcmp(line,"live stop")) {
                stackchan::cancel_motion();
                live_esp32_stop();
            } else if (!strcmp(line,"live track")) stackchan::tracking::status();
            else if (!strcmp(line,"live pose")) stackchan::diagnostic("pose");
            else if (!strcmp(line,"live timing")) live_esp32_log_startup();
            else if (!strcmp(line,"live diagnostics")) live_esp32_log_diagnostics();
            else if (!strcmp(line,"live status") || !strcmp(line,"live memory")) next=0;
        }
        live_esp32_status_t s{};
        live_esp32_status(&s);
        if (s.busy && !was_busy) recoveries = 0;
        const uint32_t now = esp_timer_get_time()/1000;
        if (monitor.initialized && s.active && !s.standby && !s.muted) {
            const unsigned gap = now-monitor.progress;
            if (gap > hybrid::worst_gap.load()) hybrid::worst_gap = gap;
        }
        const auto load = monitor.update(now,
            s.active && s.webrtc_connected && !s.muted && !s.standby,
            hybrid::speaking.load(), s.received_packets, s.playback_wait_timeouts,
            s.playout_rebuffers);
        const auto previous = hybrid::voice_load.exchange(load);
        if (load == hybrid::Load::Recovering && previous != load) {
            ++recoveries;
            ++hybrid::pressure_events;
        }
        if (!s.busy) stackchan::face::gestures_enabled=false;
        if (was_busy && !s.busy) stackchan::cancel_motion();
        if (was_busy!=s.busy || esp_timer_get_time()>=next) {
            report(s);
            if (s.active || was_busy)
                ESP_LOGI(TAG,"voice waits=%u pressure_events=%u vision_interval_ms=%u",
                         unsigned(s.playback_wait_timeouts), recoveries,
                         stackchan::tracking::enabled ? hybrid::interval_ms(load) : 0);
            next=esp_timer_get_time()+5000000;
        }
        was_busy=s.busy;
        stackchan::battery_poll();
        board::view_update();
        stackchan::lights_poll();
    }
}
