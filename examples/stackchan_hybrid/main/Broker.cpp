// SPDX-License-Identifier: Apache-2.0
#include "Broker.hpp"
#include "StandaloneWifi.hpp"
#include "esp_wifi.h"
#include "live_esp32.h"
#include "HybridPolicy.hpp"
#include "RemoteVision.hpp"
#include "Tracking.hpp"
#include "ExpressionTool.hpp"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_heap_caps.h"
#include "lan.hpp"
#include "live_voice_secrets.h"
#include "esp_log.h"
#include "esp_random.h"
#include "esp_timer.h"
#include "lwip/sockets.h"
#include <fcntl.h>
#include <netinet/tcp.h>
#include <unistd.h>
#include <algorithm>
#include <cerrno>
#include <cstring>

namespace hybrid {
namespace {
int64_t ms() { return esp_timer_get_time()/1000; }

struct Exchange {
    bool (*cancelled)();
    Stage stage = Stage::Setup;
    int fd = -1;
    lan::Channel *channel = nullptr;
    int64_t deadline = ms()+5000;
    uint8_t wire[lan::Max]{}, plain[lan::Frame]{};

    ~Exchange() {
        if (channel) sc_release(channel);
        if (fd >= 0) close(fd);
    }

    bool wait(bool write) {
        while (!cancelled() && ms() < deadline) {
            fd_set set;
            FD_ZERO(&set);
            FD_SET(fd, &set);
            timeval timeout{0, 40000};
            int n = select(fd+1, write ? nullptr : &set, write ? &set : nullptr, nullptr, &timeout);
            if (n > 0) return !cancelled();
            if (n < 0 && errno != EINTR) return false;
        }
        return false;
    }

    bool transfer(bool write, size_t length, uint8_t *buffer = nullptr) {
        if (!buffer) buffer = wire;
        size_t pos = 0;
        while (pos < length && wait(write)) {
            int n = write ? send(fd, buffer+pos, length-pos, 0) : recv(fd, buffer+pos, length-pos, 0);
            if (n > 0) pos += n;
            else if (!n || (errno != EAGAIN && errno != EWOULDBLOCK && errno != EINTR)) return false;
        }
        return pos == length;
    }

    bool authenticate(lan::Kind purpose = lan::Signal) {
        fd = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
        sockaddr_in addr{};
        addr.sin_family = AF_INET;
        addr.sin_port = htons(45151);
        int one = 1;
        if (fd < 0 || inet_pton(AF_INET, TERMINAL_HOST, &addr.sin_addr) != 1 ||
            fcntl(fd, F_SETFL, O_NONBLOCK) < 0 ||
            setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one)) return false;
        stage = Stage::Connect;
        if (connect(fd, reinterpret_cast<sockaddr *>(&addr), sizeof addr)) {
            if (errno != EINPROGRESS || !wait(true)) return false;
            int error = 0;
            socklen_t n = sizeof error;
            if (getsockopt(fd, SOL_SOCKET, SO_ERROR, &error, &n) || error) return false;
        }
        uint8_t nonce[16], digest[32];
        esp_fill_random(nonce, sizeof nonce);
        wire[0] = 'H';
        memcpy(wire+1, nonce, sizeof nonce);
        stage = Stage::Setup;
        if (sc_mac(PAIR_KEY, wire, 17, wire+17)) return false;
        stage = Stage::Challenge;
        if (!transfer(true,49) || !transfer(false,65)) return false;
        stage = Stage::Verify;
        if (wire[0] != 'A' || memcmp(wire+1,nonce,16) ||
            sc_mac(PAIR_KEY,wire,33,digest)) return false;
        unsigned diff = 0;
        for (int i=0; i<32; ++i) diff |= digest[i] ^ wire[33+i];
        if (diff) return false;
        channel = sc_channel(PAIR_KEY,wire+1,0);
        if (!channel) return false;
        stage = Stage::Join;
        int n = sc_seal(channel,purpose,nullptr,0,wire);
        return n > 0 && transfer(true,n);
    }

    // Authenticated records: tag, 16-bit total, 8-bit fragment ordinal, JSON.
    static constexpr size_t payload = lan::Frame-4;
    bool offer(const char *data, size_t length) {
        for (size_t i=0; i<length; i+=payload) {
            memset(plain,0,sizeof plain);
            plain[0]='O'; plain[1]=length>>8; plain[2]=length; plain[3]=i/payload;
            memcpy(plain+4,data+i,std::min(length-i,payload));
            if (sc_seal(channel,lan::Event,plain,sizeof plain,wire) != lan::Max ||
                !transfer(true,lan::Max)) return false;
        }
        return true;
    }

    bool answer(char *data, size_t capacity, size_t *size) {
        deadline = ms()+25000;
        size_t total = 0, i = 0;
        do {
            if (!transfer(false,lan::Max) ||
                sc_open_packet(channel,wire,lan::Max,plain) != lan::Event ||
                plain[0] != 'A' || plain[3] != i/payload) return false;
            size_t bytes = (plain[1]<<8) | plain[2];
            if (!bytes || bytes > capacity || (total && total != bytes)) return false;
            total = bytes;
            size_t n = std::min(total-i,payload);
            memcpy(data+i,plain+4,n);
            i += n;
        } while (i < total);
        *size = total;
        return true;
    }
};

// Only the vision task accesses this snapshot. A new epoch invalidates the socket.
uint32_t vision_epoch;
bool local_stream;
bool vision_cancelled() {
    using namespace stackchan;
    if (!tracking::enabled || tracking::pauses || tracking::epoch != vision_epoch ||
        local_stream != local_camera.load()) return true;
    if (!local_stream) return !face::chat_active;
    live_esp32_status_t status{};
    live_esp32_status(&status);
    return !camera_allowed(true, status.busy, false);
}

// Only the existing vision worker samples counters and transmits metrics.
int64_t next_report;
std::atomic<bool> urgent{};
bool signal_busy() {
    live_esp32_status_t s{};
    live_esp32_status(&s);
    return s.busy && !s.webrtc_connected;
}

bool report(Exchange &e) {
    live_esp32_status_t s{};
    live_esp32_status(&s);
    wifi_ap_record_t ap{};
    if (esp_wifi_sta_get_ap_info(&ap) != ESP_OK) return false;
    uint8_t digest[32];
    if (sc_mac(PAIR_KEY,ap.bssid,6,digest)) return false;
    const uint32_t node = (unsigned(digest[0])<<16) | (digest[1]<<8) | digest[2];
    static uint32_t previous[2], then;
    uint32_t cpu[2], now = esp_timer_get_time();
    for (int i=0;i<2;++i) {
        uint32_t idle = ulTaskGetIdleRunTimeCounterForCore(i);
        unsigned elapsed = std::max(1u,unsigned(now-then));
        cpu[i] = 1000-1000ULL*std::min(unsigned(idle-previous[i]),elapsed)/elapsed;
        previous[i] = idle;
    }
    then = now;
    const uint32_t fields[] = {
        uint32_t(ms()),uint32_t(-int(ap.rssi)),ap.primary,node,
        s.busy,s.webrtc_connected,s.standby,speaking.load(),
        uint32_t(s.sent_packets),uint32_t(s.received_packets),uint32_t(s.dropped_packets),
        uint32_t(s.playback_wait_timeouts),uint32_t(s.playout_rebuffers),
        uint32_t(s.speaker_dma_empty_events),cpu[0],cpu[1],
        uint32_t(heap_caps_get_free_size(MALLOC_CAP_INTERNAL|MALLOC_CAP_8BIT)),
        uint32_t(heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL|MALLOC_CAP_8BIT)),
        uint32_t(heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL|MALLOC_CAP_DMA)),
        uint32_t(heap_caps_get_free_size(MALLOC_CAP_SPIRAM)),
        stackchan::tracking::enabled.load(),stackchan::tracking::locked.load(),
        vision_frames.load(),vision_bytes.load(),vision_ms.load(),encode_ms.load(),
        vision_misses.load(),fallback_frames.load(),unsigned(voice_load.load()),
        pairing_ms.load(),failures.load(),last_failure.load(),last_failure_ms.load(),
        failed_attenuation.load(),last_attempt_ms.load(),pressure_events.load(),
        worst_gap.load(),wifi_losses.load(),wifi_reason.load(),
        stackchan::face::gestures_enabled.load(),stackchan::face::lighting.load() & 255u,
        stackchan::face::planned.load(),stackchan::face::displayed.load(),
        stackchan::face::movements.load()
    };
    static_assert(sizeof fields == 44 * 4 && sizeof fields+4<=lan::Frame);
    memset(e.plain,0,sizeof e.plain);
    memcpy(e.plain,"T093",4);
    memcpy(e.plain+4,fields,sizeof fields); // ESP32-S3 little endian
    e.deadline = ms()+250;
    return sc_seal(e.channel,lan::Event,e.plain,lan::Frame,e.wire)==lan::Max &&
           e.transfer(true,lan::Max);
}

void sample_link() {
    const int rssi = board::wifi_rssi();
    weak_link = weak_signal(rssi,weak_link);
}

void standalone_report() {
    if ((ms()<next_report && !urgent) || !board::wifi_ready() || signal_busy()) return;
    live_esp32_status_t status{};
    live_esp32_status(&status);
    urgent = false;
    next_report = ms()+(status.busy ? 3000 : 15000);
    Exchange e{signal_busy};
    e.deadline = ms()+900;
    if (e.authenticate(lan::Metrics)) report(e);
}

void stream_vision() {
    using namespace stackchan;
    Exchange e{vision_cancelled};
    e.deadline = ms()+1800;
    if (!e.authenticate(local_stream ? lan::LocalVision : lan::Vision)) return;
    // This buffer lives on the vision task's PSRAM stack, never the audio stack.
    uint8_t batch[Batch * lan::Max];
    unsigned samples = 0;
    next_report = 0;
    while (!vision_cancelled()) {
        if (ms()>=next_report) {
            sample_link();
            next_report = ms()+2000;
            if (!report(e)) return;
        }
        if (!vision::next(e.plain)) {
            vTaskDelay(pdMS_TO_TICKS(2));
            continue;
        }
        const int64_t start = ms();
        e.deadline = start+395;
        size_t used = 0;
        uint8_t id[4];
        memcpy(id,e.plain+1,sizeof id);
        const unsigned length = (e.plain[6]<<8) | e.plain[7];
        const unsigned last = (e.plain[0]=='J' || e.plain[0]=='K') ? (length-1)/(vision::Chunk-2) : vision::LastChunk;
        if (last>vision::LastChunk) return;
        for (unsigned i=0; i<=last; ++i) {
            if (vision_cancelled() || (i && !vision::next(e.plain)) ||
                e.plain[5] != i || memcmp(id,e.plain+1,sizeof id)) return;
            if (sc_seal(e.channel,lan::Event,e.plain,lan::Frame,batch+used) != lan::Max)
                return;
            used += lan::Max;
            if (!flush_batch(i,last)) continue;
            if (!e.transfer(true,used,batch)) return;
            used = 0;
            if (i != last && (!local_stream || weak_link))
                vTaskDelay(pdMS_TO_TICKS(batch_gap_ms(voice_load.load())));
        }
        const int64_t sent = ms();
        if (!e.transfer(false,lan::Max) ||
            sc_open_packet(e.channel,e.wire,lan::Max,e.plain) != lan::Event ||
            e.plain[0] != 'G' || memcmp(id,e.plain+1,sizeof id) || vision_cancelled()) return;
        vision::receive(e.plain);
        vision_ms = ms()-start;
        ++vision_frames;
        vision_bytes += (last+1)*lan::Max;
        if (++samples == 1 || samples % 40 == 0)
            ESP_LOGI("Hybrid","vision frames=%u send_ms=%u reply_ms=%u stack_min=%u",
                     samples,unsigned(sent-start),unsigned(ms()-sent),
                     unsigned(uxTaskGetStackHighWaterMark(nullptr)));
    }
}

void vision_worker(void *) {
    for (;;) {
        vision_epoch = stackchan::tracking::epoch.load();
        local_stream = local_camera.load();
        if (!vision_cancelled()) {
            sample_link();
            const auto before = vision_frames.load();
            stream_vision();
            // Re-pair promptly after a transient failure. Back off on repeated failures.
            if (!local_stream || vision_frames.load() == before)
                vTaskDelay(pdMS_TO_TICKS(150));
        } else standalone_report();
        vTaskDelay(pdMS_TO_TICKS(40));
    }
}
}

void init_vision() {
    TaskHandle_t task;
    if (stackchan::vision::init() && xTaskCreatePinnedToCoreWithCaps(
            vision_worker,"vision_link",12288,nullptr,2,&task,1,
            MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT) == pdPASS)
        stackchan::tracking::init();
    else
        ESP_LOGW("Hybrid", "Vision unavailable");
}

esp_err_t create_session(void *, const char *offer, size_t length, char *answer,
                         size_t capacity, size_t *received, bool (*cancelled)()) {
    if (!length || length > 16384) return ESP_ERR_INVALID_SIZE;
    const auto began = ms();
    auto fail = [&](unsigned stage) {
        if (!cancelled()) {
            ++failures;
            failed_attenuation = unsigned(-board::wifi_rssi());
            last_attempt_ms = ms()-began;
            last_failure = stage;
            last_failure_ms = ms();
            urgent = true;
            static int64_t next_scan = 0;
            if ((stage==1 || stage==2) && ms()>=next_scan && board::wifi_rssi()<=-65) {
                next_scan = ms()+30000;
                board::wifi_rescan(); // Wi-Fi worker waits for idle before scanning.
            }
        }
        return ESP_FAIL;
    };
    for (unsigned attempt=0; attempt<2 && !cancelled(); ++attempt) {
        if (attempt) {
            for (int i=0; i<10 && !cancelled(); ++i) vTaskDelay(pdMS_TO_TICKS(20));
            if (cancelled()) break;
        }
        Exchange e{cancelled};
        e.deadline = ms() + (attempt ? 6000 : 4000);
        if (!e.authenticate()) {
            const bool retry = retry_pairing(e.stage,attempt,cancelled());
            ESP_LOGW("Hybrid","Pairing attempt=%u stage=%u elapsed_ms=%u retry=%d",
                     attempt+1,unsigned(e.stage),unsigned(ms()-began),retry);
            if (retry) continue;
            return fail(unsigned(e.stage));
        }
        pairing_ms = ms()-began;
        ESP_LOGI("Hybrid","Paired attempt=%u elapsed_ms=%u",attempt+1,unsigned(ms()-began));
        // After authentication the offer is sent at most once, even if the answer is lost.
        e.deadline = ms()+5000;
        if (!e.offer(offer,length)) return fail(5);
        if (!e.answer(answer,capacity,received)) return fail(6);
        urgent = true;
        ESP_LOGI("Hybrid", "Answer authenticated, closing LAN connection");
        return ESP_OK;
    }
    return ESP_FAIL;
}
}
