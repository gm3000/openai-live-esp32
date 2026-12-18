// SPDX-License-Identifier: Apache-2.0
#include "vision.hpp"
#include "follow.hpp"
#include "Relay.hpp"
#include "GrayJpeg.hpp"
#include "hal/board/stackchan_camera.h"
#include "live_esp32.h"
#include "esp_wifi.h"
#include "freertos/idf_additions.h"
#include "../../examples/stackchan/main/Tracking.hpp"
#include "../../examples/stackchan/main/ExpressionTool.hpp"
#include <memory>

StackChanCamera *alpha_open_camera();

namespace stackchan::tracking {
static std::atomic<uint32_t> hold_until{};
void yield_head() { hold_until = uint32_t(esp_timer_get_time()/1000) + 8000; }
void enable(bool on) { alpha_vision::enable(on); }
}

namespace alpha_vision {
namespace face = stackchan::face;
namespace {
using namespace hybrid;
namespace tracking = stackchan::tracking;
constexpr char tag[] = "AlphaVision";
constexpr unsigned Limit = 19199, Chunk = lan::Frame - 8;
enum Mode : unsigned { Off, Local, Chat };
std::atomic<unsigned> state{}, gaze{}, seen{}, mood{}, throttle{};
std::atomic<bool> connected{}, busy{}, live{}, speaking_now{}, available{};
unsigned epoch, serial;
bool cancelled() {
    return state.load() != epoch || !connected || ((epoch & 3) == Chat ? !live : busy.load());
}

bool report(Exchange &e) {
    live_esp32_status_t s{};
    live_esp32_status(&s);
    wifi_ap_record_t ap{};
    if (esp_wifi_sta_get_ap_info(&ap) != ESP_OK) return false;
    const uint32_t fields[] = {
        uint32_t(ms()), uint32_t(-int(ap.rssi)), ap.primary, 0,
        s.busy, s.webrtc_connected, s.standby, speaking_now.load(),
        s.sent_packets, s.received_packets, s.dropped_packets, s.playback_wait_timeouts,
        s.playout_rebuffers, s.speaker_dma_empty_events, 0, 0,
        uint32_t(heap_caps_get_free_size(MALLOC_CAP_INTERNAL|MALLOC_CAP_8BIT)),
        uint32_t(heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL|MALLOC_CAP_8BIT)),
        uint32_t(heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL|MALLOC_CAP_DMA)),
        uint32_t(heap_caps_get_free_size(MALLOC_CAP_SPIRAM)),
        1, eyes(ms()).locked, vision_frames.load(), vision_bytes.load(), vision_ms.load(),
        encode_ms.load(), vision_misses.load(), 0, 0, 0,0,0,0,0,0,0,0,0,0,
        face::gestures_enabled.load(), mood.load(), face::planned.load(), face::displayed.load(), face::movements.load()
    };
    static_assert(sizeof fields == 44 * 4);
    memset(e.plain,0,lan::Frame);
    memcpy(e.plain,"T093",4);
    memcpy(e.plain+4,fields,sizeof fields);
    e.deadline = ms()+500;
    return sc_seal(e.channel,lan::Event,e.plain,lan::Frame,e.wire)==lan::Max &&
           e.transfer(true,lan::Max);
}

bool interrupt_follow(void *ctx) {
    live_esp32_status_t audio{};
    live_esp32_status(&audio);
    return cancelled() || (epoch&3)!=Chat ||
           !face::gestures_enabled.allows(face::chat_active && !audio.standby, true) ||
           tracking::pauses || tracking::epoch.load()!=*static_cast<unsigned *>(ctx) ||
           !audio.busy || !audio.active || !audio.webrtc_connected || audio.muted ||
           audio.tool_busy || audio.photo_busy || audio.webrtc_lost;
}

bool send_frame(Exchange &e, const uint8_t *data, unsigned size, tracking::Filter &filter, unsigned generation) {
    const int64_t start = ms();
    e.deadline = start+520;
    const uint32_t id = ++serial;
    uint8_t batch[3*lan::Max];
    unsigned used = 0;
    for (unsigned offset=0; offset<size; offset+=Chunk) {
        if (cancelled()) return false;
        auto *p = e.plain;
        memset(p,0,lan::Frame);
        p[0]='J'; // Local grayscale JPEG. Never grant cloud image access.
        memcpy(p+1,&id,4);
        p[5]=offset/Chunk;
        p[6]=size>>8;
        p[7]=size;
        memcpy(p+8,data+offset,std::min(Chunk,size-offset));
        if (sc_seal(e.channel,lan::Event,p,lan::Frame,batch+used)!=lan::Max) return false;
        used+=lan::Max;
        if (used==sizeof batch || offset+Chunk>=size) {
            if (!e.transfer(true,used,batch)) return false;
            vision_bytes+=used;
            used=0;
            if (live && offset+Chunk<size) vTaskDelay(pdMS_TO_TICKS(3));
        }
    }
    auto *p = e.plain;
    if (!e.transfer(false,lan::Max) || sc_open_packet(e.channel,e.wire,lan::Max,p)!=lan::Event ||
        p[0]!='G' || memcmp(p+1,&id,4) || cancelled()) return false;
    const auto now = ms();
    auto t=filter.update(now,(p[6]<<8)|p[7],(p[8]<<8)|p[9],p[5]==1);
    if (t.found) {
        gaze = unsigned(t.eyes.x+32) | (unsigned(t.eyes.y+32)<<8);
        seen = uint32_t(now);
    } else if (p[5]>1) gaze=0;
    vision_ms=now-start;
    static uint32_t last_step;
    auto hold = tracking::hold_until.load();
    if (hold && int32_t(now-hold)>=0) tracking::hold_until.compare_exchange_strong(hold,0);
    if (t.found && t.step.moving() && now-start<500 && !tracking::hold_until &&
        uint32_t(now)-last_step>=2000 && !interrupt_follow(&generation)) {
        last_step=uint32_t(now);
        const auto step=head_step(t.step);
        auto result=tracking::move(step,interrupt_follow,&generation);
        filter={};
        ESP_LOGI(tag,"follow step=%d,%d result=%s", step.x,step.y,esp_err_to_name(result));
        if (result==ESP_FAIL) {
            face::gestures_enabled=false;
            enable(false);
            return false;
        }
    }
    if (++vision_frames%30==1)
        ESP_LOGI(tag,"frames=%u bytes=%u roundtrip=%u locked=%d",vision_frames.load(),size,vision_ms.load(),t.found);
    return true;
}

struct Stream {
    std::unique_ptr<StackChanCamera> camera;
    stackchan::vision::GrayJpeg jpeg;
    uint8_t *out = nullptr;
    ~Stream() {
        camera.reset();
        jpeg.release();
        if (out) { memset(out,0,Limit); heap_caps_free(out); }
    }
    bool frame(Exchange &e, tracking::Filter &filter) {
        const auto generation = tracking::epoch.load();
        if (!camera->ReadVisionFrame() || cancelled()) return false;
        int fmt=camera->GetFrameFormat();
        if (camera->GetFrameWidth()!=320 || camera->GetFrameHeight()!=240 ||
            camera->GetFrameSize()!=320*240*2 || !camera->GetFrameData() ||
            (fmt!=V4L2_PIX_FMT_YUYV && fmt!=V4L2_PIX_FMT_UYVY)) {
            ESP_LOGW(tag,"Unexpected frame format=%x bytes=%u",fmt,unsigned(camera->GetFrameSize()));
            return false;
        }
        unsigned size=jpeg.encode(camera->GetFrameData(),out,Limit,fmt==V4L2_PIX_FMT_UYVY ? 1 : 0);
        return size && send_frame(e,out,size,filter,generation);
    }
    void run() {
        if (heap_caps_get_free_size(MALLOC_CAP_SPIRAM)<2*1024*1024 ||
            heap_caps_get_free_size(MALLOC_CAP_INTERNAL|MALLOC_CAP_8BIT)<48*1024) return;
        out=static_cast<uint8_t *>(heap_caps_malloc(Limit,MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT));
        if (!out || cancelled()) return;
        camera.reset(alpha_open_camera());
        if (!camera || cancelled()) return;
        tracking::Filter filter;
        unsigned failures=0;
        while (!cancelled() && failures<4) {
            Exchange e{cancelled};
            e.deadline=ms()+1500;
            if (e.authenticate((epoch&3)==Local ? lan::LocalVision : lan::Vision)) {
                int64_t next=0;
                while (!cancelled()) {
                    if (auto id=face::nod_ticket.take(ms())) tracking::listen_nod(id);
                    auto start=ms();
                    if (start>=next) {
                        if (!report(e)) break;
                        next=start+1500;
                    }
                    if (!frame(e,filter)) break;
                    failures=0;
                    auto interval = !live ? 145 : int32_t(throttle.load()-uint32_t(start))>0 ? 480 : 245;
                    while (!cancelled() && ms()-start<interval) vTaskDelay(pdMS_TO_TICKS(10));
                }
            }
            if (!cancelled()) {
                ++vision_misses;
                ++failures;
                vTaskDelay(pdMS_TO_TICKS(150));
            }
        }
    }
};

void worker(void *) {
    for (;;) {
        if (auto id=face::nod_ticket.take(ms())) tracking::listen_nod(id);
        epoch=state.load();
        if ((epoch&3)!=Off && !cancelled()) {
            ESP_LOGI(tag,"opening local=%d",(epoch&3)==Local);
            Stream().run();
            unsigned expected=epoch;
            if (state.compare_exchange_strong(expected,(epoch&~3u)+4)) {
                tracking::enabled=false;
                ++tracking::epoch;
                ESP_LOGW(tag,"Vision stopped after capture or relay failure");
            }
            gaze=0;
            ESP_LOGI(tag,"closed stack_free=%u",unsigned(uxTaskGetStackHighWaterMark(nullptr)));
        }
        vTaskDelay(pdMS_TO_TICKS(40));
    }
}
}

void init() {
    TaskHandle_t task;
    available=xTaskCreatePinnedToCoreWithCaps(worker,"alpha_vision",24576,nullptr,2,&task,1,
        MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT)==pdPASS;
    tracking::available=available.load();
}

bool enabled() { return (state.load()&3)!=Off; }

bool enable(bool on, bool local) {
    unsigned current=state.load();
    const unsigned mode=on ? (local ? Local : Chat) : Off;
    if (on && (!available || !connected || (local ? busy.load() : !live.load()))) return false;
    if ((current&3)==mode) return true;
    if (!state.compare_exchange_strong(current,((current&~3u)+4)|mode)) return false;
    ++tracking::epoch;
    tracking::enabled=on;
    gaze=0;
    return true;
}

void update(bool wifi, bool calling, bool active, bool speaking, unsigned shown, unsigned rebuffers) {
    connected=wifi;
    busy=calling;
    live=active;
    speaking_now=speaking;
    mood=shown;
    static unsigned previous;
    if (rebuffers>previous) throttle=uint32_t(ms())+3000;
    previous=rebuffers;
    const unsigned mode=state.load()&3;
    if (!wifi || (mode==Local && calling) || (mode==Chat && !active)) enable(false);
}

Eyes eyes(uint32_t now) {
    const unsigned value=gaze.load();
    bool on=enabled();
    if (!on || !value || now-seen.load()>650) return {on,false,0,0};
    return {true,true,int(value&255)-32,int(value>>8)-32};
}
}
