// SPDX-License-Identifier: Apache-2.0
#include "AppSupport.hpp"
#include "Battery.hpp"
#include "Board.hpp"
#include "Tracking.hpp"
#include "ExpressionTool.hpp"
#include "Lights.hpp"
#include "Motion.hpp"
#include "../../../components/live_esp32/transcript.hpp"
#include "driver/usb_serial_jtag.h"
#include "esp_log.h"
#include "esp_random.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/semphr.h"
#include "lan.hpp"
#include "live_voice_secrets.h"
#include "lwip/sockets.h"
#include "nvs_flash.h"
#include <atomic>
#include <cerrno>
#include <fcntl.h>
#include <netinet/tcp.h>
#include <cstring>
#include <unistd.h>

#include "RemoteVision.hpp"

namespace {
constexpr char TAG[] = "Terminal";
constexpr size_t Samples = lan::Frame / sizeof(int16_t);
constexpr unsigned Preload = 12;
QueueHandle_t playback;
SemaphoreHandle_t drained;
TaskHandle_t speaker;
std::atomic<bool> busy{}, active{}, stop{}, lost{}, audio_error{};
std::atomic<unsigned> tx{}, rx{}, drops{}, underruns{};
int64_t ms() { return esp_timer_get_time() / 1000; }

SemaphoreHandle_t caption_lock, finished;
live_transcript_t captions{};

TaskHandle_t actor;
// One outstanding expression. The network task owns the slot until it
// notifies the actor. The actor returns ownership via finished.
struct Event {
    char type;
    char id[4];
    char body[lan::Frame-5];
};
static_assert(sizeof(Event) == lan::Frame);
Event job{};
bool running = false;

void act(void *) {
    for (;;) {
        ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
        char result[512]{};
        const bool tracking = job.type == 'T';
        bool enable = false;
        if (tracking && stackchan::face::parse_enabled(job.body, enable) && enable)
            stackchan::face::gestures_enabled = false;
        stackchan::execute_tool(nullptr, tracking ? "set_tracking" : "set_expression",
            job.body, result, sizeof result,
            [](void *) { return stop.load() || !active.load(); }, nullptr);
        job.type = 'R';
        memset(job.body, 0, sizeof job.body);
        snprintf(job.body, sizeof job.body, "%s", result);
        xSemaphoreGive(finished);
    }
}

void handle_event(const Event &event) {
    if (stop) return;
    if (event.type == 'G') {
        stackchan::vision::receive(reinterpret_cast<const uint8_t *>(&event));
        return;
    }
    if (event.body[sizeof event.body-1]) return;
    if ((event.type == 'E' || event.type == 'T') && !running) {
        job = event;
        running = true;
        xTaskNotifyGive(actor);
    } else if (event.type == 'U' || event.type == 'A') {
        uint32_t stamp;
        memcpy(&stamp, event.id, sizeof stamp);
        stamp = ntohl(stamp);
        xSemaphoreTake(caption_lock, portMAX_DELAY);
        live_captions::append(captions, event.type == 'U' ? LIVE_SPEAKER_USER :
                              LIVE_SPEAKER_ASSISTANT, event.body, stamp, stamp);
        xSemaphoreGive(caption_lock);
    }
}

void request_stop(const char *source) {
    if (!busy || stop.exchange(true)) return;
    stackchan::cancel_motion();
    ESP_LOGI(TAG, "stop source=%s tx=%u rx=%u", source, tx.load(), rx.load());
}

void play(void *) {
    int16_t pcm[Samples];
    for (;;) {
        ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
        bool priming = true;
        while (!stop) {
            if (priming && uxQueueMessagesWaiting(playback) < Preload) {
                vTaskDelay(pdMS_TO_TICKS(5));
                continue;
            }
            priming = false;
            if (!xQueueReceive(playback, pcm, pdMS_TO_TICKS(80))) {
                ++underruns;
                priming = true;
                continue;
            }
            if (!stop && stackchan::write_audio(nullptr, pcm, Samples) != ESP_OK) {
                audio_error = true;
                break;
            }
        }
        xSemaphoreGive(drained);
    }
}

struct Link {
    int fd = -1;
    lan::Channel *ch = nullptr;
    uint8_t packet[lan::Max]{}, incoming[lan::Max]{};
    size_t used = 0;
    uint8_t hello[49]{};
    int16_t frame[Samples]{};
    bool opened = false;

    ~Link() {
        stop = true;
        stackchan::cancel_motion();
        stackchan::face::gestures_enabled = false;
        if (ch) {
            send_frame(lan::Stop);
            sc_release(ch);
        }
        if (opened) {
            xSemaphoreTake(drained, portMAX_DELAY);
            board::audio_close(nullptr);
            xQueueReset(playback);
            ESP_LOGI(TAG, "audio closed tx=%u rx=%u", tx.load(), rx.load());
        }
        if (fd >= 0) close(fd);
        if (running) {
            xSemaphoreTake(finished, portMAX_DELAY);
            running = false;
        }
    }
    bool write_all(const uint8_t *data, size_t bytes) {
        const auto deadline = ms()+200;
        while (bytes && ms() < deadline) {
            int n = send(fd, data, bytes, MSG_DONTWAIT);
            if (n > 0) {
                bytes -= n;
                data += n;
            } else if (n < 0 && (errno == EAGAIN || errno == EWOULDBLOCK)) {
                vTaskDelay(pdMS_TO_TICKS(2));
            } else return false;
        }
        return !bytes;
    }
    // Use a separate receive buffer so a partial record survives mic writes.
    int receive(bool challenge) {
        for (;;) {
            size_t goal = challenge ? 65 : !used ? 1 :
                (incoming[0] == lan::PCM || incoming[0] == lan::Event) ? lan::Max : lan::Header + lan::Tag;
            if (used == goal) {
                used = 0;
                return int(goal);
            }
            int n = recv(fd, incoming+used, goal-used, MSG_DONTWAIT);
            if (n > 0) used += n;
            else if (n < 0 && (errno == EAGAIN || errno == EWOULDBLOCK)) return 0;
            else return -1;
        }
    }
    bool send_frame(int kind) {
        int n = sc_seal(ch, kind, reinterpret_cast<uint8_t *>(frame),
                        kind == lan::PCM ? lan::Frame : 0, packet);
        return n > 0 && write_all(packet, n);
    }
    bool authenticate() {
        fd = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
        sockaddr_in addr{};
        addr.sin_family = AF_INET;
        addr.sin_port = htons(45151);
        int one = 1;
        if (fd < 0 || inet_pton(AF_INET, TERMINAL_HOST, &addr.sin_addr) != 1 ||
            fcntl(fd, F_SETFL, O_NONBLOCK) < 0 ||
            setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one)) return false;
        const auto deadline = ms()+6000;
        if (connect(fd, reinterpret_cast<sockaddr *>(&addr), sizeof addr)) {
            if (errno != EINPROGRESS) return false;
            while (!stop && ms() < deadline) {
                fd_set pending;
                FD_ZERO(&pending);
                FD_SET(fd, &pending);
                timeval wait{0, 50000};
                int ready = select(fd+1, nullptr, &pending, nullptr, &wait);
                if (ready < 0) return false;
                if (ready) {
                    int error = 0;
                    socklen_t len = sizeof error;
                    if (getsockopt(fd, SOL_SOCKET, SO_ERROR, &error, &len) || error) return false;
                    break;
                }
            }
        }
        hello[0] = 'H';
        esp_fill_random(hello+1, 16);
        if (stop || ms() >= deadline || sc_mac(PAIR_KEY, hello, 17, hello+17) ||
            !write_all(hello, sizeof hello)) return false;
        while (!stop && ms() < deadline) {
            int n = receive(true);
            if (!n) {
                vTaskDelay(pdMS_TO_TICKS(5));
                continue;
            }
            if (n != 65 || incoming[0] != 'A' || memcmp(incoming+1, hello+1, 16)) return false;
            uint8_t digest[32];
            if (sc_mac(PAIR_KEY, incoming, 33, digest)) return false;
            unsigned diff = 0;
            for (int i = 0; i < 32; ++i) diff |= digest[i] ^ incoming[33+i];
            if (diff) return false;
            ch = sc_channel(PAIR_KEY, incoming+1, 0);
            return ch != nullptr;
        }
        return false;
    }
    void run() {
        if (!authenticate()) return;
        ESP_LOGI(TAG, "Mac authenticated");
        int64_t last = ms(), deadline = last + 35000, retry = 0;
        while (!stop && !audio_error && ms()-last < 3500) {
            if (!opened && ms() >= deadline) return;
            if (!opened && ms() >= retry) {
                if (!send_frame(lan::JoinV2)) return;
                retry = ms()+250;
            }
            for (int i = 0; i < 24 && !stop; ++i) {
                int n = receive(false);
                if (n < 0) return;
                if (!n) break;
                int kind = sc_open_packet(ch, incoming, n, reinterpret_cast<uint8_t *>(frame));
                if (kind < 0) return;
                last = ms();
                if (kind == lan::Stop) return;
                if (!opened && kind == lan::Ready && !stop) {
                    if (board::audio_open(nullptr) != ESP_OK) return;
                    opened = true;
                    active = true;
                    xTaskNotifyGive(speaker);
                    ESP_LOGI(TAG, "Live ready");
                }
                if (opened && kind == lan::Event) {
                    Event event;
                    memcpy(&event, frame, sizeof event);
                    handle_event(event);
                }
                if (opened && kind == lan::PCM) {
                    ++rx;
                    if (!xQueueSend(playback, frame, 0)) ++drops;
                }
            }
            if (!opened) {
                vTaskDelay(pdMS_TO_TICKS(10));
                continue;
            }
            if (!stop && running && xSemaphoreTake(finished, 0)) {
                running = false;
                int n = sc_seal(ch, lan::Event, reinterpret_cast<uint8_t *>(&job), sizeof job, packet);
                if (n <= 0 || !write_all(packet, n)) return;
            }
            if (stop || stackchan::read_audio(nullptr, frame, Samples) != ESP_OK) return;
            if (stop || !send_frame(lan::PCM)) return;
            ++tx;
            // Audio and tool replies go first. Limit camera traffic per audio tick.
            auto *chunk = reinterpret_cast<uint8_t *>(frame);
            for (int i = 0; i < 5 && !stop && stackchan::vision::next(chunk); ++i) {
                int n = sc_seal(ch, lan::Event, chunk, lan::Frame, packet);
                if (n <= 0) return;
                int sent = send(fd, packet, n, MSG_DONTWAIT);
                if (sent < 0 && (errno == EAGAIN || errno == EWOULDBLOCK)) {
                    stackchan::vision::retry(chunk);
                    break;
                }
                if (sent <= 0 || (sent < n && !write_all(packet+sent, n-sent))) return;
            }
        }
    }
};

void report() {
    ESP_LOGI(TAG, "busy=%d active=%d tx=%u rx=%u drops=%u rebuffer=%u queue=%u internal=%u",
             int(busy.load()), int(active.load()), tx.load(), rx.load(), drops.load(),
             underruns.load(), unsigned(uxQueueMessagesWaiting(playback)),
             unsigned(heap_caps_get_free_size(MALLOC_CAP_INTERNAL)));
}
void session(void *) {
    {
        Link link;
        link.run();
        lost = !stop.load();
        active = false;
    }
    report();
    busy = false;
    vTaskDelete(nullptr);
}
}

esp_err_t live_esp32_start() {
    if (!board::wifi_ready() || busy.exchange(true)) return ESP_ERR_INVALID_STATE;
    stop = lost = audio_error = false;
    stackchan::face::gestures_enabled = false;
    xSemaphoreTake(caption_lock, portMAX_DELAY);
    live_captions::clear(captions);
    xSemaphoreGive(caption_lock);
    tx = rx = drops = underruns = 0;
    if (xTaskCreate(session, "terminal", 12288, nullptr, 8, nullptr) != pdPASS) {
        busy = false;
        return ESP_ERR_NO_MEM;
    }
    return ESP_OK;
}
void live_esp32_stop() { request_stop("touch"); }
void live_esp32_network_changed(bool online) { if (!online) request_stop("wifi"); }
void live_esp32_transcripts(live_transcript_t *out) {
    xSemaphoreTake(caption_lock, portMAX_DELAY);
    *out = captions;
    xSemaphoreGive(caption_lock);
}
void live_esp32_status(live_esp32_status_t *out) {
    *out = {};
    xSemaphoreTake(caption_lock, portMAX_DELAY);
    out->playout_rebuffers = underruns.load();
    out->transcript_revision = captions.revision;
    out->transcript_has_text = captions.count != 0;
    out->transcript_speaker = captions.last_speaker;
    xSemaphoreGive(caption_lock);
    out->busy = out->network_required = busy.load();
    out->active = out->webrtc_connected = active.load() && !stop;
    out->webrtc_lost = lost.load();
    out->usage.started = !out->busy && lost;
    snprintf(out->status, sizeof out->status, "%s", out->busy ? "Mac mini..." : "Ready - tap Start");
}
extern "C" void app_main() {
    ESP_ERROR_CHECK(nvs_flash_init());
    board::audio_init();
    stackchan::init();
    finished = xSemaphoreCreateBinary();
    caption_lock = xSemaphoreCreateMutex();
    playback = xQueueCreate(32, lan::Frame);
    drained = xSemaphoreCreateBinary();
    ESP_ERROR_CHECK(playback && drained && finished && caption_lock &&
        xTaskCreate(act, "expression", 6144, nullptr, 3, &actor) == pdPASS &&
        xTaskCreate(play, "speaker", 6144, nullptr, 9, &speaker) == pdPASS ? ESP_OK : ESP_ERR_NO_MEM);
    if (stackchan::vision::init()) stackchan::tracking::init();
    board::view_init("StackChan");
    board::wifi_init();
    ESP_ERROR_CHECK(stackchan::init_console());
    ESP_LOGI(TAG, "StackChan terminal V0.5.4");
    char line[80];
    size_t used = 0;
    int64_t next = 0;
    for (;;) {
        char buf[64];
        int n = usb_serial_jtag_read_bytes(buf, sizeof buf, pdMS_TO_TICKS(50));
        for (int i = 0; i < n; ++i) {
            if (buf[i] == '\r') continue;
            if (buf[i] != '\n') {
                if (used < sizeof line - 1) line[used++] = buf[i];
                continue;
            }
            line[used] = 0;
            used = 0;
            if (!strcmp(line, "live start")) live_esp32_start();
            else if (!strcmp(line, "live stop")) request_stop("usb");
            else if (!strcmp(line, "live status")) { report(); board::wifi_status(); }
        }
        if (ms() >= next) { report(); next = ms()+5000; }
        stackchan::lights_poll();
        stackchan::battery_poll();
        board::view_update();
    }
}
