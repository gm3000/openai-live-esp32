// SPDX-License-Identifier: Apache-2.0
#include "vision.hpp"
#include "Stage.hpp"
#include "DynamicUI.hpp"
#include "VisionWindow.hpp"
#include "AudioPriority.hpp"
#include "AudioTrial.hpp"
#include "follow.hpp"
#include "SoundFocus.hpp"
#include "Relay.hpp"
#include "GrayJpeg.hpp"
#include "hal/board/stackchan_camera.h"
#include "live_esp32.h"
#include "esp_wifi.h"
#include "freertos/idf_additions.h"
#include "../../examples/stackchan/main/Tracking.hpp"
#include "../../examples/stackchan/main/ExpressionTool.hpp"
#include <memory>
#include "Snapshot.hpp"
#include "ToolReceipts.hpp"
#include "ViewConsent.hpp"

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
std::atomic<unsigned> state{}, gaze{}, seen{}, mood{}, throttle{}, pressure_events{};
std::atomic<bool> connected{}, busy{}, live{}, speaking_now{}, available{};
unsigned epoch, serial;
std::atomic<bool> urgent{};
bool cancelled() {
    return state.load() != epoch || !connected || ((epoch & 3) == Chat ? !live : busy.load());
}

struct Timing {
    uint32_t capture, encode, send, wait, slow, expired, late, rejected, partial, reason;
} timing{};
static_assert(sizeof(Timing)==40);
// Worker-owned cumulative wall times. Compute interval means by differencing
// reports, not by sampling the last frame. Only image traffic is counted.
struct ImageCounters {
    uint64_t frames, bytes, records, capture_us, jpeg_us, seal_us, tcp_us, send_us;
    uint64_t replies, wait_us, open_us;
} image_totals{};
static_assert(sizeof(ImageCounters)==88);

bool sharing() {
    return (epoch&3)==Chat && live && face::chat_active && view.permitted() && !cancelled();
}

bool report(Exchange &e, AudioTrial::Phase trial=AudioTrial::Normal, uint32_t steps=0,
            bool shared=false) {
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
        enabled(), eyes(ms()).locked, vision_frames.load(), vision_bytes.load(), vision_ms.load(),
        encode_ms.load(), vision_misses.load(), 0, 0, 0,0,0,0,0,0,
        pressure_events.load(), s.rtp_max_gap_ms, 0, 0,
        face::gestures_enabled.load(), mood.load(), face::planned.load(), face::displayed.load(), face::movements.load()
    };
    static_assert(sizeof fields == 44 * 4);
    memset(e.plain,0,lan::Frame);
    const uint32_t follow[] = {
        stackchan::tracking::follow_attempts.load(), stackchan::tracking::follow_steps.load(),
        unsigned(stackchan::tracking::follow_result.load()), stackchan::tracking::follow_last_ms.load()
    };
    constexpr auto offset = 4 + sizeof fields + sizeof receipts.entries;
    const uint32_t audio[] = {
        s.rtp_sequence_gaps, s.rtp_reordered, s.rtp_late_dropped, s.rtp_buffer_dropped,
        s.rtp_playout_gaps, s.rtp_jitter_us, s.rtp_stalls, s.control_cycle_over_20ms,
        s.rx_queue_drops, throttle.load()
    };
    constexpr auto audio_offset=offset+sizeof follow+sizeof timing+sizeof image_totals;
    const uint32_t recovery[] = {
        s.udp_packets, s.udp_max_gap_ms, s.udp_stalls, s.rtp_rejected,
        s.reorder_wait_ms, s.playout_target_ms, s.plc_frames, s.plc_errors,
        s.interruption_cuts, s.cut_packets, s.control_cycle_max_us
    };
    const uint32_t supply[] = {
        s.rtp_expired_gaps, s.rtp_pressure_gaps, s.rtp_duplicates, s.udp_burst_packets,
        s.supply_over_20ms, s.supply_over_60ms, s.supply_queued, s.supply_max_us,
        s.decode_over_20ms, s.write_over_30ms, s.last_prime_ms, s.short_primes,
        s.mic_samples, s.mic_near_full_scale_samples, s.voiced_samples,
        s.decode_max_us, s.speaker_write_max_us, s.rx_queue_age_max_us,
        s.decoded_near_full_scale_samples, trial, steps
    };
    constexpr auto supply_offset=audio_offset+sizeof audio+sizeof recovery;
    static_assert(sizeof supply==21*4 && supply_offset+sizeof supply+4<=lan::Frame);
    memcpy(e.plain,"T211",4);
    e.plain[supply_offset+sizeof supply]=shared;
    memcpy(e.plain+supply_offset,supply,sizeof supply);
    memcpy(e.plain+audio_offset+sizeof audio,recovery,sizeof recovery);
    memcpy(e.plain+audio_offset,audio,sizeof audio);
    memcpy(e.plain+offset+sizeof follow+sizeof timing,&image_totals,sizeof image_totals);
    memcpy(e.plain+offset+sizeof follow,&timing,sizeof timing);
    memcpy(e.plain+offset,follow,sizeof follow);
    receipts.copy(e.plain+4+sizeof fields);
    memcpy(e.plain+4,fields,sizeof fields); // ESP32-S3 little endian
    e.deadline = ms()+VisionWindow::deadline;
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

bool send_frame(Exchange &e, const uint8_t *data, unsigned size, PendingFrame &frame, bool shared=false) {
    const auto start_us=esp_timer_get_time();
    uint32_t seal_us=0, tcp_us=0;
    frame.started=start_us/1000;
    e.deadline=frame.started+VisionWindow::deadline;
    frame.id=++serial;
    uint8_t batch[3*lan::Max];
    const unsigned batch_limit = live ? 2*lan::Max : sizeof batch;
    unsigned used = 0;
    for (unsigned offset=0; offset<size; offset+=Chunk) {
        if (cancelled() || (shared && !sharing())) return false;
        auto *p = e.plain;
        memset(p,0,lan::Frame);
        if (data) {
            p[0]=shared ? 'K' : 'J';
            memcpy(p+1,&frame.id,4);
            p[5]=offset/Chunk;
            p[6]=size>>8;
            p[7]=size;
            memcpy(p+8,data+offset,std::min(Chunk,size-offset));
        } else {
            memcpy(p,"D770",4); // Authenticated padding only, never a frame.
        }
        const auto sealing=esp_timer_get_time();
        if (sc_seal(e.channel,lan::Event,p,lan::Frame,batch+used)!=lan::Max) return false;
        seal_us+=esp_timer_get_time()-sealing;
        used+=lan::Max;
        if (used==batch_limit || offset+Chunk>=size) {
            if (shared && !sharing()) return false;
            const auto writing=esp_timer_get_time();
            if (!e.transfer(true,used,batch)) return false;
            tcp_us+=esp_timer_get_time()-writing;
            if (data) vision_bytes+=used;
            used=0;
            if (live && offset+Chunk<size) vTaskDelay(pdMS_TO_TICKS(3));
        }
    }
    if (!data) return true;
    frame.sent_us=esp_timer_get_time();
    frame.sent=frame.sent_us/1000;
    ++image_totals.frames;
    image_totals.bytes+=size;
    image_totals.records+=(size+Chunk-1)/Chunk;
    image_totals.seal_us+=seal_us;
    image_totals.tcp_us+=tcp_us;
    image_totals.send_us+=frame.sent_us-start_us;
    if (image_totals.frames%30==1)
        ESP_LOGI(tag,"jpeg=%u seal_us=%u tcp_us=%u send_us=%u",size,unsigned(seal_us),
                 unsigned(tcp_us),unsigned(frame.sent_us-start_us));
    timing.send=frame.sent-frame.started;
    return true;
}

bool apply_gaze(const uint8_t *p, tracking::Filter &filter, const PendingFrame &frame) {
    const auto now=ms();
    auto generation=frame.generation;
    if (cancelled() || generation!=tracking::epoch.load() ||
        now-frame.captured>=VisionWindow::fresh) return true;
    // Keep the gaze live, but discard samples captured during a performance
    // before letting the follow controller take the head back.
    auto hold=tracking::hold_until.load();
    const bool waiting=hold && int32_t(frame.captured-hold)<0;
    if (hold && !waiting && tracking::hold_until.compare_exchange_strong(hold,0))
        filter={};
    auto t=filter.update(now,(p[6]<<8)|p[7],(p[8]<<8)|p[9],p[5]==1);
    if (t.found) {
        gaze = unsigned(t.eyes.x+32) | (unsigned(t.eyes.y+32)<<8);
        seen = uint32_t(now);
    } else if (p[5]>1) gaze=0;
    vision_ms=now-frame.started;
    static uint32_t last_step, last_sound;
    auto &sound=alpha_mic::sound;
    const uint32_t tick=now;
    const bool empty=p[5]==0 && now-frame.captured<400 && (epoch&3)==Chat;
    sound.vacant=empty ? uint32_t(frame.captured) : 0;
    const int level=sound.direction(tick);
    unsigned speech=sound.speech.load();
    const bool locked=eyes(tick).locked;
    const bool blocked=waiting || tracking::hold_until || view.indicator() || speaking_now || !face::chat_active;
    const bool seek=alpha_mic::can_seek(tick,level,speech,last_sound,empty,locked,blocked);
    if (std::abs(level)==3 && !seek)
        ESP_LOGI(tag,"SoundFocus wait empty=%d locked=%d blocked=%d speech=%d cooldown=%d",
                 int(empty),int(locked),int(blocked),int(speech && tick-speech<1600),
                 int(last_sound && tick-last_sound<8000));
    if ((seek || (!waiting && t.found && t.step.moving() && now-frame.captured<500 && !tracking::hold_until)) &&
        uint32_t(now)-last_step>=2000 && !interrupt_follow(&generation)) {
        if (seek) {
            if (sound.direction(uint32_t(ms()))!=level || !sound.speech.compare_exchange_strong(speech,0))
                return true;
            last_sound=tick;
            ESP_LOGI(tag,"SoundFocus seek=%d",level);
        }
        last_step=tick;
        const auto step=head_step(seek ? tracking::Offset{level<0 ? -5 : 5,0} : t.step);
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
        ESP_LOGI(tag,"frames=%u roundtrip=%u locked=%d send=%u wait=%u",vision_frames.load(),vision_ms.load(),t.found,unsigned(timing.send),unsigned(timing.wait));
    return true;
}

// Keep partial TCP reads across camera captures. Only this worker consumes
// authenticated records, in wire order, including replies to expired frames.
struct Pipeline {
    AudioTrial trial;
    VisionWindow window;
    uint8_t incoming[lan::Max]{};
    size_t used=0;
    tracking::Filter filter{};
    unsigned captures_failed=0;
    bool received=false;
    uint32_t reason=0;

    bool drain(Exchange &e) {
        const auto expired=window.expired;
        window.expire(ms());
        timing.expired+=window.expired-expired;
        if (window.expired!=expired) filter={};
        if (window.broken()) { reason=4; return false; }
        for (int i=0; i<6 && !cancelled(); ++i) {
            int n=recv(e.fd,incoming+used,sizeof incoming-used,0);
            if (n<0 && (errno==EAGAIN || errno==EWOULDBLOCK || errno==EINTR)) return true;
            if (n<=0) { reason=3; return false; }
            used+=n;
            if (used<sizeof incoming) { ++timing.partial; continue; }
            used=0;
            auto *p=e.plain;
            const auto opening=esp_timer_get_time();
            if (sc_open_packet(e.channel,incoming,sizeof incoming,p)!=lan::Event) {
                reason=5;
                return false;
            }
            if (!memcmp(p,"V150",4) || !memcmp(p,"E150",4)) {
                dynamic_ui::bus.accept(p,ms());
                continue;
            }
            if (!memcmp(p,"B770",4) && !received && !trial.consumed) {
                trial.arm(uint32_t(ms()), (epoch&3)==Chat && live && !face::gestures_enabled);
                continue;
            }
            if (p[0]!='G') { reason=5; return false; }
            const auto open_us=esp_timer_get_time()-opening;
            uint32_t id;
            memcpy(&id,p+1,4);
            const auto now=ms();
            PendingFrame frame{};
            const auto before=window.expired;
            auto result=window.receive(id,now,p[5]<=2,frame);
            timing.expired+=window.expired-before;
            if (window.broken()) { reason=4; return false; }
            if (result==VisionWindow::Ignore) continue;
            ++image_totals.replies;
            image_totals.wait_us+=opening-frame.sent_us;
            image_totals.open_us+=open_us;
            timing.wait=now-frame.sent;
            if (result==VisionWindow::Drop) { filter={}; continue; }
            received=true;
            if (!apply_gaze(p,filter,frame)) return false;
        }
        return !cancelled();
    }
    void flush_counts() {
        timing.slow+=window.slow;
        timing.rejected+=window.rejected;
        timing.late+=window.late;
        window.slow=window.rejected=window.late=0;
    }
};

struct Stream {
    std::unique_ptr<StackChanCamera> camera;
    stackchan::vision::GrayJpeg jpeg;
    uint8_t *out = nullptr;
    ~Stream() {
        camera.reset();
        jpeg.release();
        if (out) { memset(out,0,Limit); heap_caps_free(out); }
    }
    bool frame(Exchange &e, Pipeline &pipe, AudioTrial::Phase phase, bool shared) {
        PendingFrame frame{};
        if (phase==AudioTrial::Wire) {
            if (!send_frame(e,nullptr,6*Chunk,frame)) { pipe.reason=2; return false; }
            return true;
        }
        // A local capture can never be promoted to a shared one mid-frame.
        if (shared && !sharing()) return true;
        frame.generation=tracking::epoch.load();
        const auto capture_start=esp_timer_get_time();
        auto *gray = jpeg.input();
        if (!gray || !camera->ReadGrayFrame(gray,320*240) || cancelled()) return false;
        const auto captured=esp_timer_get_time();
        frame.captured=captured/1000;
        timing.capture=(captured-capture_start)/1000;
        if (phase==AudioTrial::Capture) return true;
        const auto encoding=esp_timer_get_time();
        unsigned size=jpeg.encode_gray(out,Limit,encoding);
        const auto jpeg_us=esp_timer_get_time()-encoding;
        timing.encode=jpeg_us/1000;
        if (!size) return false;
        if (phase==AudioTrial::Encode) return true;
        if (!pipe.drain(e)) return false;
        if (phase==AudioTrial::Normal && pipe.trial.running) return true;
        if (ms()-frame.captured>=VisionWindow::fresh) { ++timing.slow; return true; }
        if (shared && !sharing()) return true;
        if (!send_frame(e,out,size,frame,shared)) {
            timing.send=ms()-frame.started;
            pipe.reason=2; // A partial encrypted write cannot be skipped on TCP.
            return false;
        }
        image_totals.capture_us+=captured-capture_start;
        image_totals.jpeg_us+=jpeg_us;
        pipe.window.frames[pipe.window.size++]=frame;
        return true;
    }
    void run() {
        if (heap_caps_get_free_size(MALLOC_CAP_SPIRAM)<2*1024*1024 ||
            heap_caps_get_free_size(MALLOC_CAP_INTERNAL|MALLOC_CAP_8BIT)<48*1024) return;
        out=static_cast<uint8_t *>(heap_caps_malloc(Limit,MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT));
        if (!out || cancelled()) return;
        unsigned failures=0;
        while (!cancelled() && failures<4) {
            Exchange e{cancelled};
            Pipeline pipe;
            e.deadline=ms()+1500;
            if (e.authenticate((epoch&3)==Local ? lan::LocalVision : lan::Vision)) {
                int64_t next=0, next_frame=0;
                AudioTrial::Phase phase=AudioTrial::Normal;
                bool reported_view=false;
                uint32_t steps=0;
                while (!cancelled()) {
                    if (!pipe.drain(e)) break;
                    if (dynamic_ui::bus.take(e.plain,ms())) {
                        e.deadline=ms()+VisionWindow::deadline;
                        if (sc_seal(e.channel,lan::Event,e.plain,lan::Frame,e.wire)!=lan::Max ||
                            !e.transfer(true,lan::Max)) break;
                    }
                    const auto ticket=photo::request();
                    const auto current=pipe.trial.phase(uint32_t(ms()),!face::gestures_enabled && !ticket && !view.state);
                    if (current!=phase) {
                        phase=current;
                        steps=0;
                        next=next_frame=0;
                        if (phase==AudioTrial::Voice) {
                            gaze=0;
                            camera.reset();
                            jpeg.release();
                        }
                    }
                    const bool shared=phase==AudioTrial::Normal && sharing();
                    if (urgent.exchange(false) || shared!=reported_view || ms()>=next) {
                        pipe.flush_counts();
                        if (!report(e,phase,steps,shared)) { pipe.reason=6; break; }
                        if (reported_view!=shared) ESP_LOGI(tag,"VIEW sharing=%d",shared);
                        reported_view=shared;
                        next=ms()+1500;
                    }
                    if (phase==AudioTrial::Voice) {
                        vTaskDelay(pdMS_TO_TICKS(20));
                        continue;
                    }
                    const bool cold=!camera;
                    if (cold && phase!=AudioTrial::Wire) {
                        if (cancelled()) break;
                        camera.reset(alpha_open_camera());
                        if (!camera) return;
                    }
                    if (cancelled()) break;
                    if (ticket) photo::shoot(ticket,camera.get(),cold);
                    const auto start=ms();
                    unsigned pressure=live ? throttle.load() : 0;
                    if (start<next_frame || pipe.window.full() || (pressure && pipe.window.size)) {
                        vTaskDelay(std::max<TickType_t>(1,pdMS_TO_TICKS(10)));
                        continue;
                    }
                    next_frame=start+(phase ? AudioTrial::spacing : AudioPriority::interval(live,pressure));
                    if (!frame(e,pipe,phase,shared)) {
                        if (cancelled() || pipe.reason) break;
                        ++timing.rejected;
                        if (++pipe.captures_failed<3) continue;
                        pipe.reason=7;
                        break;
                    }
                    if (phase) ++steps;
                    pipe.captures_failed=0;
                }
            } else pipe.reason=1;
            pipe.flush_counts();
            if (!cancelled()) {
                view.stop(); // A reconnected socket always resumes local-only.
                timing.reason=pipe.reason;
                ESP_LOGW(tag,"reconnect reason=%u send=%u wait=%u expired=%u late=%u",
                    unsigned(timing.reason),unsigned(timing.send),unsigned(timing.wait),
                    unsigned(timing.expired),unsigned(timing.late));
                gaze=0;
                if (pipe.received) failures=0;
                ++vision_misses;
                ++failures;
                vTaskDelay(pdMS_TO_TICKS(150));
            }
        }
    }
};

bool cancel_metrics() {
    return !connected || enabled() || (busy && !live) || photo::request();
}

bool idle_ui() {
    if (cancel_metrics()) return false;
    Exchange e{cancel_metrics};
    if (!dynamic_ui::bus.take(e.plain,ms())) return false;
    e.deadline=ms()+800;
    if (e.authenticate(lan::Metrics) &&
        sc_seal(e.channel,lan::Event,e.plain,lan::Frame,e.wire)==lan::Max &&
        e.transfer(true,lan::Max) && e.transfer(false,lan::Max) &&
        sc_open_packet(e.channel,e.wire,lan::Max,e.plain)==lan::Event)
        dynamic_ui::bus.accept(e.plain,ms());
    return true;
}

void idle_metrics() {
    static int64_t next;
    static bool was_live;
    const bool active=live.load();
    if (cancel_metrics() || (active==was_live && !urgent && ms()<next)) return;
    urgent=false;
    was_live=active;
    next=ms()+(active ? 2000 : 15000);
    Exchange e{cancel_metrics};
    e.deadline=ms()+900;
    if (e.authenticate(lan::Metrics)) report(e);
}

TaskHandle_t listener{};
void listen_worker(void *) {
    for (;;) {
        ulTaskNotifyTake(pdTRUE,portMAX_DELAY);
        if (auto job=stackchan::stage::ticket.exchange(0)) stackchan::stage::move(job);
        if (auto id=face::nod_ticket.take(ms())) tracking::listen_nod(id);
    }
}

void worker(void *) {
    for (;;) {
        if (auto ticket=photo::request()) {
            std::unique_ptr<StackChanCamera> cam;
            if (live && face::chat_active && heap_caps_get_free_size(MALLOC_CAP_SPIRAM)>2*1024*1024)
                cam.reset(alpha_open_camera());
            photo::shoot(ticket,cam.get(),true);
        }
        epoch=state.load();
        if ((epoch&3)!=Off && !cancelled()) {
            ESP_LOGI(tag,"opening local=%d",(epoch&3)==Local);
            Stream().run();
            unsigned expected=epoch;
            if (state.compare_exchange_strong(expected,(epoch&~3u)+4)) {
                view.stop();
                tracking::enabled=false;
                ++tracking::epoch;
                ESP_LOGW(tag,"Vision stopped after capture or relay failure");
            }
            gaze=0;
            ESP_LOGI(tag,"closed stack_free=%u",unsigned(uxTaskGetStackHighWaterMark(nullptr)));
        } else if (!idle_ui()) idle_metrics();
        vTaskDelay(pdMS_TO_TICKS(40));
    }
}
}

void notify_nod() {
    if (stackchan::behavior::listener_ready.load()) xTaskNotifyGive(listener);
}

void notify_receipt() { urgent=true; }
uint8_t *take_preview() { return photo::preview.exchange(nullptr); }
void release_preview(uint8_t *pixels) { photo::dispose(pixels); }

esp_err_t snapshot(void *, uint8_t *jpeg, size_t cap, size_t *length) {
    if (!jpeg || !length || !available || !live || !face::chat_active || view.state) return ESP_ERR_INVALID_STATE;
    *length=0;
    tracking::Pause pause;
    {
        std::lock_guard<std::mutex> guard(photo::lock);
        if (photo::pending || photo::result) return ESP_ERR_INVALID_STATE;
        if (!++photo::sequence) ++photo::sequence;
        photo::pending=photo::sequence;
    }
    const auto deadline=ms()+3000;
    while (photo::request() && ms()<deadline && face::chat_active && live)
        vTaskDelay(pdMS_TO_TICKS(10));
    uint8_t *pixels;
    {
        std::lock_guard<std::mutex> guard(photo::lock);
        photo::pending=0;
        pixels=photo::result;
        photo::result=nullptr;
    }
    if (!pixels) return ESP_FAIL;
    if (!face::chat_active || !photo::encode(pixels,jpeg,cap,*length) || !live || !face::chat_active || view.state) {
        photo::dispose(pixels);
        *length=0;
        return ESP_FAIL;
    }
    m5_camera::rgb565_to_native(pixels,m5_camera::FRAME_BYTES);
    photo::dispose(photo::preview.exchange(pixels));
    ESP_LOGI(tag,"Snapshot encoded bytes=%u",unsigned(*length));
    return ESP_OK;
}

void init() {
    TaskHandle_t task;
    available=xTaskCreatePinnedToCoreWithCaps(worker,"alpha_vision",24576,nullptr,2,&task,1,
        MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT)==pdPASS;
    tracking::available=available.load();
    stackchan::behavior::listener_ready=available && xTaskCreatePinnedToCoreWithCaps(
        listen_worker,"alpha_listen",8192,nullptr,2,&listener,1,
        MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT)==pdPASS;
    ESP_LOGI(tag,"Listening worker ready=%d",stackchan::behavior::listener_ready.load());
}

bool enabled() { return (state.load()&3)!=Off; }

bool enable(bool on, bool local) {
    if (!on || local) hybrid::view.stop();
    unsigned current=state.load();
    const unsigned mode=on ? (local ? Local : Chat) : Off;
    if (on && (!available || !connected || (local ? busy.load() : !live.load()))) return false;
    if ((current&3)==mode) return true;
    if (!state.compare_exchange_strong(current,((current&~3u)+4)|mode)) return false;
    ++tracking::epoch;
    tracking::enabled=on;
    alpha_mic::sound.vacant=0;
    alpha_mic::sound.speech=0;
    gaze=0;
    return true;
}

void update(bool wifi, bool calling, bool active, bool speaking, unsigned shown, unsigned rebuffers, unsigned lost, unsigned stalls, unsigned cycles) {
    connected=wifi;
    busy=calling;
    live=active;
    speaking_now=speaking;
    mood=shown;
    static AudioPriority policy;
    throttle=policy.update(active, uint32_t(ms()), rebuffers, lost, stalls, cycles);
    pressure_events=policy.events;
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
