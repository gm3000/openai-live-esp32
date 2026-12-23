// SPDX-License-Identifier: Apache-2.0
#include "hal/hal.h"
#include "audio_codec.h"
#include "lvgl.h"
#include "esp_heap_caps.h"
#include "live_esp32.h"
#include "StandaloneWifi.hpp"
#include "Relay.hpp"
#include "vision.hpp"
#include "ToolReceipts.hpp"
#include "LiveFeedback.hpp"
#include "VolumeTool.hpp"
#include "SoundFocus.hpp"
#include "GccPhat.hpp"
#include "MicLink.hpp"
#include <memory>
#include <new>
#include "live.h"
#include "ViewConsent.hpp"
#include "../../examples/stackchan/main/ExpressionTool.hpp"
#include "../../examples/stackchan/main/CountdownDrawing.hpp"
#include "../../examples/stackchan/main/Motion.hpp"
#include "../../examples/stackchan/main/Tracking.hpp"
#include "../../examples/stackchan/main/Lights.hpp"
#include <atomic>
#include <mutex>
#include "../../examples/stackchan/main/FaceDrawing.hpp"
#include "../../examples/stackchan/main/StatusIcons.hpp"
#include "alpha_face.hpp"
#include "Stage.hpp"
#include "DynamicUI.hpp"
LV_FONT_DECLARE(stackchan_zh);
LV_FONT_DECLARE(sc_label);
LV_FONT_DECLARE(sc_happy);
LV_FONT_DECLARE(sc_digits);

extern "C" esp_err_t __wrap_nvs_flash_erase() { return ESP_ERR_NOT_SUPPORTED; }
extern "C" esp_err_t __wrap_nvs_flash_erase_partition(const char *) { return ESP_ERR_NOT_SUPPORTED; }

uint32_t alpha_tx_starvations();
namespace {
#ifdef STACKCHAN_MOON13
constexpr char tag[] = "Alpha15.8.1";
#else
constexpr char tag[] = "Alpha15.8.1-cpp";
#endif
static_assert(LIVE_MAX_FUNCTION_TOOLS == 11);
AudioCodec *codec;
std::atomic<bool> dual{};
using alpha_mic::sound;
using alpha_mic::GccPhat;
GccPhat *live_phat{};
GccPhat *new_phat() {
    void *p=heap_caps_malloc(sizeof(GccPhat),MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT);
    return p ? new(p) GccPhat() : nullptr;
}
void free_phat(GccPhat *&p) {
    if (!p) return;
    p->~GccPhat();
    memset(static_cast<void *>(p),0,sizeof(GccPhat));
    heap_caps_free(p);
    p=nullptr;
}
std::mutex volume_lock;
alpha_voice::Volume speaker_volume;
std::atomic<int> show_volume{-1};
enum Action { None, Start, Stop, Back, MicTest };
std::atomic<Action> pending{None};
lv_obj_t *start, *stop, *back, *actions, *tracking, *eye, *view_label;
lv_obj_t *motion_message;
std::atomic<const char *> pending_hint{nullptr};

esp_err_t connect_session(void *, const char *offer, size_t length, char *answer,
                          size_t capacity, size_t *received, bool (*cancelled)()) {
    if (!length || length > 16384) return ESP_ERR_INVALID_SIZE;
    hybrid::Exchange exchange{cancelled};
    if (!exchange.authenticate()) {
        ESP_LOGW(tag, "Relay authentication failed stage=%d", int(exchange.stage));
        return ESP_FAIL;
    }
    if (!exchange.offer(offer, length) || !exchange.answer(answer, capacity, received))
        return ESP_FAIL;
    const bool loaded=stackchan::behavior::install(answer,*received);
    ESP_LOGI(tag,"Behavior library ready=%d",loaded);
    return ESP_OK;
}

esp_err_t open_audio(void *) {
    if (codec->input_sample_rate() != 24000 || codec->output_sample_rate() != 24000 ||
        codec->input_channels() != 2 || !codec->input_reference()) return ESP_ERR_NOT_SUPPORTED;
    std::lock_guard<std::mutex> guard(volume_lock);
    const int base = codec->output_volume();
    const int level = speaker_volume.open(base);
    if (codec->output_enabled() && !codec->SetLiveVolume(level)) return ESP_FAIL;
    codec->EnableLiveOutput(level);
    ESP_LOGI(tag, "Live speaker base=%d level=%d", base, level);
    sound.allow(false);
    sound.speech=0;
    sound.vacant=0;
    live_phat=new_phat();
    dual=live_phat && codec->EnableLivePair();
    ESP_LOGI(tag,"SoundFocus PHAT bias=%d workspace=%u",int(std::lround(1000*sound.center)),unsigned(sizeof(GccPhat)));
    if (!dual) codec->EnableInput(true);
    ESP_LOGI(tag,"SoundFocus dual=%d mask=%d",int(dual.load()),dual ? 5 : 3);
    return ESP_OK;
}

void close_audio(void *) {
    std::lock_guard<std::mutex> guard(volume_lock);
    show_volume = -1;
    codec->EnableInput(false);
    dual=false;
    free_phat(live_phat);
    sound.allow(false);
    codec->EnableOutput(false);
}

esp_err_t set_volume(const char *args, char *out, size_t cap, bool (*cancelled)(void *), void *token) {
    std::lock_guard<std::mutex> guard(volume_lock);
    if (!out || cap < 64) return ESP_ERR_INVALID_ARG;
    if (!cancelled || cancelled(token) || !stackchan::face::chat_active || !codec->output_enabled()) {
        snprintf(out,cap,"Live audio inactive. Do not retry.");
        return ESP_ERR_INVALID_STATE;
    }
    const bool ok = speaker_volume.run(args,out,cap,[&](int level) {
        return !cancelled(token) && codec->SetLiveVolume(level);
    });
    if (ok) show_volume = speaker_volume.level;
    ESP_LOGI(tag,"Volume ok=%d level=%d",ok,speaker_volume.level);
    return ok ? ESP_OK : ESP_FAIL;
}

esp_err_t capture(void *, int16_t *pcm, size_t count) {
    int16_t stereo[960];
    if (count > 480 || codec->ReadPCM(stereo, 2 * count) != int(2 * count)) return ESP_FAIL;
    for (size_t i = 0; i < count; ++i) pcm[i] = stereo[i * 2];
    if (dual && count==alpha_mic::frames) {
        const auto start=esp_timer_get_time();
        const uint32_t now=start/1000;
        if (sound.ready(now)) {
            const auto sample=live_phat->analyze(stereo);
            sound.publish(now,sample,unsigned(esp_timer_get_time()-start));
        }
    }
    return ESP_OK;
}

esp_err_t play(void *, const int16_t *pcm, size_t count) {
    while (count) {
        const auto n = std::min(count, size_t(480));
        sound.playback(esp_timer_get_time()/1000,pcm,n);
        if (codec->WritePCM(pcm, n) != int(n)) return ESP_FAIL;
        stackchan::face::speaker.push(pcm, n);
        pcm += n;
        count -= n;
    }
    return ESP_OK;
}

lv_obj_t *button(lv_obj_t *screen, const char *text, int x, uint32_t color) {
    auto *b = lv_button_create(screen);
    lv_obj_set_size(b, 74, 46);
    lv_obj_align(b, LV_ALIGN_CENTER, x, 0);
    lv_obj_set_style_bg_color(b, lv_color_hex(color), 0);
    auto *label = lv_label_create(b);
    lv_obj_set_style_radius(b, 17, 0);
    lv_obj_set_style_text_font(label, &sc_label, 0);
    lv_label_set_text(label, text);
    lv_obj_center(label);
    lv_obj_add_event_cb(b, [](lv_event_t *e) {
        auto *target = lv_event_get_target(e);
        if (target == tracking || target == actions) return;
        pending = target == start ? Start : target == stop ? Stop : Back;
    }, LV_EVENT_CLICKED, nullptr);
    return b;
}

namespace face = stackchan::face;
face::EyeIcon eye_state = face::EyeIcon::Closed;
face::Animation anim;
face::Blend blend;
face::Override expression;
face::FaceDrawing features;
face::Drawer drawer;
face::AgentIcon icon_state = face::AgentIcon::Ready;
lv_obj_t *touch, *icon, *motion_icon, *caption, *power, *wifi_icon, *controls, *hint;
uint32_t live_since, last_revision;
bool online, in_call;
lv_point_t pressed;

void actions_off() {
    face::gestures_enabled = false;
    face::nod_ticket.cancel();
    ++stackchan::tracking::epoch;
}

esp_err_t set_view(const char *args, char *out, size_t cap, bool (*cancelled)(void *), void *token) {
    bool enable = false;
    if (!out || cap < 128 || !face::parse_enabled(args, enable)) return ESP_ERR_INVALID_ARG;
    auto &view = hybrid::view;
    if (!enable) {
        view.stop();
        alpha_vision::notify_receipt();
        snprintf(out, cap, "VIEW off. Tracking unchanged. Use local get_visual_context if tracking.");
        return ESP_OK;
    }
    // The model must request the switch. The last user utterance can veto it,
    // but a transcript by itself never opens the camera or grants access.
    live_transcript_t captions{};
    live_esp32_transcripts(&captions);
    const char *latest = "";
    for (unsigned i = captions.count; i; --i) {
        if (captions.blocks[i-1].speaker == LIVE_SPEAKER_USER) {
            latest = captions.blocks[i-1].text;
            break;
        }
    }
    const char *reason = !face::chat_active ? "inactive" :
        !stackchan::tracking::available ? "unavailable" :
        !cancelled || cancelled(token) ? "cancelled" :
        view.begin(uint32_t(esp_timer_get_time()/1000), latest);
    if (reason) {
        ESP_LOGI(tag, "VIEW rejected=%s", reason);
        snprintf(out, cap, "VIEW rejected (%s). Do not retry. Ask for 打开看物模式 separately if off.", reason);
        return ESP_ERR_INVALID_STATE;
    }
    actions_off();
    if (!alpha_vision::enable(true) || !face::chat_active || cancelled(token) || !view.ready()) {
        view.stop();
        snprintf(out, cap, "VIEW cancelled. Do not retry.");
        return ESP_ERR_INVALID_STATE;
    }
    snprintf(out, cap, "VIEW requested. Eyes only. Wait for orange VIEW. No photo.");
    return ESP_OK;
}

lv_obj_t *clock_panel, *face_panel, *preview_panel;
hybrid::Countdown::Display timer_state{};
bool flashing;
uint8_t *preview;
uint32_t preview_at;

void show_content(uint32_t now, bool live) {
    using Clock = hybrid::Countdown;
    const auto clock = hybrid::countdown.read(esp_timer_get_time()/1000);
    const bool flash = clock.phase==Clock::Finished && (now/650)%2;
    if (clock.seconds!=timer_state.seconds || clock.phase!=timer_state.phase ||
        clock.total!=timer_state.total || flash!=flashing) {
        timer_state=clock;
        flashing=flash;
        lv_obj_invalidate(clock_panel);
    }
    auto *next=alpha_vision::take_preview();
    if (preview && (next || !live || now-preview_at>=2000)) {
        lv_obj_delete(preview_panel);
        preview_panel=nullptr;
        alpha_vision::release_preview(preview);
        preview=nullptr;
    }
    if (next && live) {
        preview=next;
        preview_at=now;
        preview_panel=lv_canvas_create(lv_obj_get_parent(face_panel));
        lv_canvas_set_buffer(preview_panel,preview,320,240,LV_COLOR_FORMAT_RGB565);
        lv_obj_remove_flag(preview_panel,LV_OBJ_FLAG_CLICKABLE);
        lv_obj_move_to_index(preview_panel,0);
    } else if (next) alpha_vision::release_preview(next);

    lv_obj_set_flag(clock_panel,LV_OBJ_FLAG_HIDDEN,preview || !clock.total);
    if (clock.total) lv_obj_set_y(clock_panel,43+drawer.offset*21/64);
}

void draw_icon(lv_event_t *e) {
    lv_area_t area;
    if (lv_event_get_target(e) == motion_icon) {
        lv_obj_get_coords(motion_icon, &area);
        face::StatusPen pen{lv_event_get_layer(e), area.x1+22, area.y1+18,
                            lv_color_hex(face::amber)};
        // A pivot with two chevrons denotes enabled head motion, even at rest.
        pen.arc(5, 0, 360);
        pen.line(0, 5, 0, 9);
        pen.line(-4, 9, 4, 9);
        for (int side : {-1, 1}) {
            pen.line(side*8, -5, side*13, 0);
            pen.line(side*13, 0, side*8, 5);
        }
        return;
    }
    if (lv_event_get_target(e) == eye) {
        lv_obj_get_coords(eye, &area);
        auto color = eye_state == face::EyeIcon::Closed ? face::grey :
                     eye_state == face::EyeIcon::Locked ? face::live_green : face::amber;
        face::StatusPen pen{lv_event_get_layer(e), area.x1+22, area.y1+18, lv_color_hex(color)};
        pen.eye(eye_state);
        return;
    }
    lv_obj_get_coords(icon, &area);
    face::StatusPen pen{lv_event_get_layer(e), area.x1 + 22, area.y1 + 18,
                        lv_color_hex(face::agent_color(icon_state))};
    pen.agent(icon_state, uint32_t(esp_timer_get_time()/1000) - live_since);
}

void swipe(lv_event_t *e) {
    lv_point_t pos;
    lv_indev_get_point(lv_indev_active(), &pos);
    if (lv_event_get_code(e) == LV_EVENT_PRESSED) {
        pressed = pos;
        return;
    }
    if (lv_event_get_code(e)==LV_EVENT_LONG_PRESSED) {
        if (!in_call && !timer_state.total && !preview && !alpha_vision::enabled() &&
            pressed.x>=240 && pressed.y<40 && pos.x>=240 && pos.y<40) {
            pending=MicTest;
            return;
        }
        if (timer_state.total && !preview && pressed.y>=56 && pressed.y<150 &&
            std::abs(pos.y-pressed.y)<12 && std::abs(pos.x-pressed.x)<12)
            hybrid::countdown.cancel();
        return;
    }
    auto now = uint32_t(esp_timer_get_time()/1000);
    if (pressed.y - pos.y > 28) drawer.reveal(now);
    else if (pos.y - pressed.y > 28) drawer.open = false;
    else if (pressed.x < 46 && pressed.y < 40 && pos.x < 46 && pos.y < 40 && in_call)
        pending = Stop;
    else if (eye_state != face::EyeIcon::Closed &&
             pressed.x >= 46 && pressed.x < 90 && pressed.y < 40 &&
             pos.x >= 46 && pos.x < 90 && pos.y < 40) alpha_vision::enable(false);
}

lv_obj_t *label(lv_obj_t *parent, const lv_font_t *font, const char *text, uint32_t color) {
    auto *l = lv_label_create(parent);
    lv_obj_set_style_text_font(l, font, 0);
    lv_obj_set_style_text_color(l, lv_color_hex(color), 0);
    lv_label_set_text(l, text);
    return l;
}

// Runs on the GPT-LIVE app loop only while idle. LVGL owns the touch callback.
// Showing the prompt does not open either microphone.
std::atomic<bool> mic_tap{false},mic_lan{false};
void mic_probe() {
    using namespace alpha_mic;
    if (alpha_vision::enabled() || face::gestures_enabled ||
        hybrid::countdown.read(esp_timer_get_time()/1000).total ||
        codec->input_sample_rate()!=24000 || codec->input_channels()!=2 ||
        codec->input_enabled()) return;
    lv_obj_t *panel, *title, *stage, *note, *remote;
    {
        LvglLockGuard guard;
        panel=lv_obj_create(lv_screen_active());
        lv_obj_set_size(panel,320,240);
        lv_obj_center(panel);
        lv_obj_remove_flag(panel,LV_OBJ_FLAG_SCROLLABLE);
        lv_obj_add_flag(panel,LV_OBJ_FLAG_CLICKABLE);
        lv_obj_set_style_bg_color(panel,lv_color_hex(0x09151b),0);
        lv_obj_set_style_bg_opa(panel,LV_OPA_COVER,0);
        lv_obj_set_style_border_width(panel,0,0);
        title=label(panel,&lv_font_montserrat_16,"DUAL MIC   /   23 s",0x62e5be);
        lv_obj_align(title,LV_ALIGN_TOP_MID,0,14);
        stage=label(panel,&lv_font_montserrat_24,"Local only",0xffffff);
        lv_obj_align(stage,LV_ALIGN_CENTER,0,-15);
        note=label(panel,&lv_font_montserrat_16,"Tap center for local test",face::grey);
        lv_obj_align(note,LV_ALIGN_CENTER,0,13);
        remote=lv_button_create(panel);
        lv_obj_set_size(remote,254,46);
        lv_obj_align(remote,LV_ALIGN_BOTTOM_MID,0,-2);
        lv_obj_set_style_bg_color(remote,lv_color_hex(0x985100),0);
        lv_obj_remove_flag(remote,LV_OBJ_FLAG_EVENT_BUBBLE);
        lv_obj_center(label(remote,&lv_font_montserrat_16,"Send audio to Mac mini",0xffffff));
        mic_lan=false;
        mic_tap=false;
        lv_obj_add_event_cb(remote,[](lv_event_t*){
            mic_lan=true;
            mic_tap=true;
        },LV_EVENT_SHORT_CLICKED,nullptr);
        lv_obj_add_event_cb(panel,[](lv_event_t*){mic_tap=true;},LV_EVENT_SHORT_CLICKED,nullptr);
    }
    const auto timeout=esp_timer_get_time()+10000000;
    while (!mic_tap && esp_timer_get_time()<timeout) GetHAL().delay(25);
    if(mic_tap.exchange(false) && !alpha_vision::enabled() && !face::gestures_enabled) {
        const bool paired=mic_lan.exchange(false);
        {
            LvglLockGuard guard;
            lv_obj_add_flag(remote,LV_OBJ_FLAG_HIDDEN);
            lv_label_set_text(title,paired ? "DUAL MIC  /  MAC MINI" : "DUAL MIC  /  LOCAL");
            lv_label_set_text(stage,paired ? "Connecting..." : "Quiet");
            lv_obj_align(note,LV_ALIGN_BOTTOM_MID,0,-14);
            lv_label_set_text(note,"Tap anywhere to stop");
        }
        std::unique_ptr<MicLink> link;
        if (paired) link.reset(new(std::nothrow) MicLink([]{return mic_tap.load();}));
        bool ready=!paired || (link && link->start());
        if (ready && !mic_tap) {
            LvglLockGuard guard;
            lv_label_set_text(title,paired ? "MIC ON  /  MAC MINI" : "MIC ON  /  LOCAL");
            lv_label_set_text(stage,"Quiet");
        }
        const auto began=esp_timer_get_time();
        const bool opened=ready && !mic_tap && codec->EnableMicProbe();
        ESP_LOGI(tag,"DualMic begin rate=24000 slots=0,1,2,3 opened=%d",int(opened));
        int16_t *pcm=static_cast<int16_t*>(heap_caps_calloc(4*frames,sizeof(int16_t),MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT));
        Window windows[3]{}, phat_window{};
        Center calibration{};
        auto *probe=new_phat();
        int last=-1;
        unsigned chunks=0;
        bool failed=!opened || !pcm || !probe;
        unsigned sent=0, send_peak=0;
        while(!failed && !mic_tap) {
            const int ms=int((esp_timer_get_time()-began)/1000);
            if(ms>=23000 || chunks>=1150) break;
            const int phase=ms<3000?0:ms<9000?1:ms<16000?2:3;
            constexpr const char *names[]={"Quiet","Center","Your left","Your right"};
            constexpr int ends[]={3000,9000,16000,23000};
            const int second=(ms/1000);
            if(second!=last) {
                last=second;
                LvglLockGuard guard;
                lv_label_set_text_fmt(stage,"%s   %d",names[phase],(ends[phase]-ms+999)/1000);
            }
            if(codec->ReadPCM(pcm,4*frames)!=4*frames) { failed=true; break; }
            ++chunks;
            if (probe) {
                const auto t=esp_timer_get_time();
                const auto direction=probe->analyze(pcm,4);
                auto &w=phat_window;
                const auto elapsed=unsigned(esp_timer_get_time()-t);
                w.add(direction,elapsed);
                if (paired) {
                    const auto before=esp_timer_get_time();
                    if (!link->send_frame(sent,ms,direction,elapsed,pcm)) { failed=true; break; }
                    ++sent;
                    send_peak=std::max(send_peak,unsigned(esp_timer_get_time()-before));
                }
                if (w.count==25) {
                    float lag=w.median();
                    if (phase==1 && ms>=4500 && w.valid>=6) calibration.add(lag);
                    ESP_LOGI(tag,"DualMic PHAT ms=%d phase=%d valid=%u lag=%d us=%u,%u",
                        ms,phase,w.valid,int(std::lround(1000*lag)),w.cost_us/25,w.peak_us);
                    w={};
                }
            }
            for(int slot=1;slot<4;++slot) {
                const auto t=esp_timer_get_time();
                const auto sample=measure(pcm,4,slot);
                auto &w=windows[slot-1];
                w.add(sample,unsigned(esp_timer_get_time()-t));
                if(w.count==25) {
                    ESP_LOGI(tag,"DualMic ms=%d phase=%d rms=%d,%d clip=%u,%u same=%u valid=%u corr=%d lag=%d us=%u,%u pair=0%d",
                        ms,phase,int(std::sqrt(w.power[0]/25)),int(std::sqrt(w.power[1]/25)),
                        w.clip[0],w.clip[1],w.equal,w.valid,w.valid?int(1000*w.corr/w.valid):0,
                        int(std::lround(1000*w.median())),w.cost_us/25,w.peak_us,slot);
                    w={};
                }
            }
        }
        if(opened) codec->EnableInput(false);
        free_phat(probe);
        if (paired) {
            const bool ack=!failed && !mic_tap && link->finish();
            ESP_LOGI(tag,"DualMic MacMini sent=%u ack=%d peak_send_us=%u",sent,int(ack),send_peak);
            failed=!ack && !mic_tap;
        }
        const bool updated=!paired && !failed && !mic_tap && calibration.estimate(sound.center);
        ESP_LOGI(tag,"DualMic PHAT calibrated=%d windows=%u bias=%d kept=%u",
                 int(updated),calibration.n,int(std::lround(1000*sound.center)),calibration.kept);
        if(pcm) {
            memset(pcm,0,4*frames*sizeof(int16_t));
            heap_caps_free(pcm);
        }
        ESP_LOGI(tag,"DualMic end frames=%u ms=%d stopped=%d error=%d input=%d",chunks,
                 int((esp_timer_get_time()-began)/1000),int(mic_tap.load()),int(failed),int(codec->input_enabled()));
        if (paired && !mic_tap) {
            {
                LvglLockGuard guard;
                lv_label_set_text(title,"MIC OFF  /  MAC MINI");
                lv_label_set_text(stage,failed ? "Link failed" : "Test complete");
                lv_label_set_text(note,"No recording saved");
            }
            GetHAL().delay(1200);
        }
    }
    {
        LvglLockGuard guard;
        lv_obj_delete(panel);
        pending=None;
    }
}

#include "StageView.inc"

void screen_init() {
    LvglLockGuard guard;
    auto *screen = lv_obj_create(nullptr);
    lv_obj_remove_flag(screen, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_set_style_bg_color(screen, lv_color_hex(0x090d16), 0);
    face_panel = face::FaceDrawing::box(screen,320,240,0,false);
    features.init(face_panel, &lv_font_montserrat_24);
    clock_panel = face::FaceDrawing::box(screen,320,104,0,false);
    lv_obj_add_flag(clock_panel,LV_OBJ_FLAG_HIDDEN);
    lv_obj_add_event_cb(clock_panel,[](lv_event_t *e) {
        lv_area_t area;
        lv_obj_get_coords(clock_panel,&area);
        face::draw_countdown(e,area,timer_state,flashing);
    },LV_EVENT_DRAW_MAIN,nullptr);
    init_stage(screen);
#ifdef STACKCHAN_MOON13
    const auto before=heap_caps_get_free_size(MALLOC_CAP_INTERNAL);
    const auto started=esp_timer_get_time();
    int sum=0;
    for (int i=0;i<1000;++i) sum+=sc_beat(i*10,12000,3)+sc_seconds(i)+sc_strength(i,400,15000,80);
    const auto elapsed_us=esp_timer_get_time()-started;
    ESP_LOGI(tag,"MoonBit probe=%d sum=%d us=%lld internal_delta=%d",int(sc_probe()),sum,
        (long long)elapsed_us,int(before)-int(heap_caps_get_free_size(MALLOC_CAP_INTERNAL)));
#endif
    icon = face::FaceDrawing::box(screen, 44, 36, 0, false);
    lv_obj_add_event_cb(icon, draw_icon, LV_EVENT_DRAW_MAIN, nullptr);
    eye = face::FaceDrawing::box(screen, 44, 36, 0, false);
    lv_obj_set_x(eye, 46);
    lv_obj_add_flag(eye, LV_OBJ_FLAG_HIDDEN);
    lv_obj_add_event_cb(eye, draw_icon, LV_EVENT_DRAW_MAIN, nullptr);
    motion_icon = face::FaceDrawing::box(screen, 44, 36, 0, false);
    lv_obj_set_x(motion_icon, 92);
    lv_obj_add_flag(motion_icon, LV_OBJ_FLAG_HIDDEN);
    lv_obj_add_event_cb(motion_icon, draw_icon, LV_EVENT_DRAW_MAIN, nullptr);
    view_label = label(screen, &lv_font_montserrat_16, "VIEW", 0xffa538);
    lv_obj_align(view_label, LV_ALIGN_TOP_MID, 0, 9);
    lv_obj_add_flag(view_label, LV_OBJ_FLAG_HIDDEN);
    lv_obj_add_event_cb(view_label, [](lv_event_t *) {
        if (face::chat_active && alpha_vision::enabled()) hybrid::view.shown();
    }, LV_EVENT_DRAW_MAIN_END, nullptr);
    wifi_icon = label(screen, &lv_font_montserrat_16, LV_SYMBOL_WIFI, face::grey);
    lv_obj_set_pos(wifi_icon, 208, 9);
    power = label(screen, &lv_font_montserrat_16, "", face::grey);
    lv_obj_align(power, LV_ALIGN_TOP_RIGHT, -10, 9);
    motion_message = label(screen, &stackchan_zh, "", face::amber);
    lv_obj_align(motion_message, LV_ALIGN_TOP_MID, 0, 37);
    lv_obj_add_flag(motion_message, LV_OBJ_FLAG_HIDDEN);
    caption = label(screen, &stackchan_zh, "", 0xffe5ca);
    lv_obj_set_width(caption, 304);
    lv_obj_set_style_text_align(caption, LV_TEXT_ALIGN_CENTER, 0);
    lv_label_set_long_mode(caption, LV_LABEL_LONG_CLIP);
    lv_obj_set_height(caption, 26);
    hint = face::FaceDrawing::box(screen, 34, 3, 0x67828b);
    lv_obj_set_pos(hint, 143, 236);
    touch = face::FaceDrawing::box(screen, 320, 240, 0, false);
    lv_obj_add_flag(touch, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_add_event_cb(touch, dismiss_card, LV_EVENT_SHORT_CLICKED, nullptr);
    lv_obj_add_event_cb(touch, swipe, LV_EVENT_PRESSED, nullptr);
    lv_obj_add_event_cb(touch, swipe, LV_EVENT_LONG_PRESSED, nullptr);
    lv_obj_add_event_cb(touch, swipe, LV_EVENT_RELEASED, nullptr);
    controls = face::FaceDrawing::box(screen, 320, 58, 0, false);
    init_apps(screen,controls);
    back = button(controls, "返回", -120, 0x36465b);
    actions = button(controls, "动作关", -120, 0x36465b);
    lv_obj_add_flag(actions, LV_OBJ_FLAG_HIDDEN);
    lv_obj_add_event_cb(actions, [](lv_event_t *e) {
        if (lv_event_get_code(e) == LV_EVENT_SHORT_CLICKED) actions_off();
        if (lv_event_get_code(e) == LV_EVENT_LONG_PRESSED) {
            live_esp32_status_t current{};
            live_esp32_status(&current);
            const bool connected = face::show_live_icon(current.busy, current.webrtc_connected,
                                                        current.active, current.webrtc_lost);
            if (alpha_motion::can_toggle(connected, board::wifi_ready(), current.muted,
                                         stackchan::motor_ready())) {
                ++stackchan::tracking::epoch;
                face::gestures_enabled.enable_manual();
            }
        }
    }, LV_EVENT_ALL, nullptr);
    start = button(controls, "开始", -40, 0x00745d);
    stop = button(controls, "挂断", -40, 0xbb3648);
    tracking = button(controls, "追踪关", 40, 0x36465b);
    lv_obj_add_event_cb(tracking, [](lv_event_t *e) {
        if (lv_event_get_code(e) == LV_EVENT_LONG_PRESSED && !alpha_vision::enabled())
            alpha_vision::enable(true, !in_call);
        if (lv_event_get_code(e) == LV_EVENT_SHORT_CLICKED) alpha_vision::enable(false);
    }, LV_EVENT_ALL, nullptr);
    lv_obj_add_flag(stop, LV_OBJ_FLAG_HIDDEN);
    lv_obj_add_state(start, LV_STATE_DISABLED);
    drawer.offset = 0;
    drawer.reveal(esp_timer_get_time()/1000);
    lv_screen_load(screen);
}

void render(const live_esp32_status_t &s, bool wifi) {
    const uint32_t now = esp_timer_get_time()/1000;
    static uint32_t battery_at;
    static live_transcript_t transcript{};
    const bool changed = last_revision != s.transcript_revision;
    if (changed) live_esp32_transcripts(&transcript);
    bool battery_due = !battery_at || now - battery_at >= 10000;
    int percent = battery_due ? GetHAL().getBatteryLevel() : 0;
    bool charging = battery_due && GetHAL().isBatteryCharging();
    LvglLockGuard guard;
    if (battery_due) {
        battery_at = now;
        lv_label_set_text_fmt(power, "%s%d%%", charging ? LV_SYMBOL_CHARGE : "", percent);
    }
    if (online != wifi) {
        online = wifi;
        lv_obj_set_style_text_color(wifi_icon, lv_color_hex(wifi ? 0x29d9b5 : face::grey), 0);
        drawer.reveal(now);
    }
    if (in_call != s.busy) {
        in_call = s.busy;
        drawer.reveal(now);
        lv_label_set_text(caption, "");
        expression = {};
        face::pending = 0;
        face::speaker.take();
    }
    bool live = face::show_live_icon(s.busy, s.webrtc_connected, s.active, s.webrtc_lost);
    if (!live) live_since = now;
    const bool ready = stackchan::motor_ready();
    const bool allowed = alpha_motion::can_toggle(live, wifi, s.muted, ready);
    face::chat_active = face::can_react(live && wifi, s.standby, s.muted);
    static uint32_t message_at;
    const char *notice = pending_hint.exchange(nullptr);
    const int volume = show_volume.exchange(-1);
    if ((notice || volume >= 0) && face::chat_active) {
        if (notice) lv_label_set_text(motion_message, notice);
        else lv_label_set_text_fmt(motion_message, "音量 %d%%", volume);
        lv_obj_remove_flag(motion_message, LV_OBJ_FLAG_HIDDEN);
        message_at = now;
    } else if ((!face::chat_active || now-message_at >= 3500) &&
               !lv_obj_has_flag(motion_message, LV_OBJ_FLAG_HIDDEN)) {
        lv_obj_add_flag(motion_message, LV_OBJ_FLAG_HIDDEN);
    }
    if (face::gestures_enabled && (!allowed || (s.standby && !face::gestures_enabled.manual())))
        actions_off();
    static face::Listening listening;
    const auto armed = face::armed_nod.load();
    auto incoming = face::pending.exchange(0);
    if (!face::chat_active.load()) {
        expression = {};
        listening = {};
        if (face::armed_nod.exchange(0)) face::nod_ticket.cancel();
    } else if (incoming) {
        listening.queue(incoming, now, armed == face::armed_nod.load() ? armed : 0);
        if (!listening.value) expression.accept(incoming, now);
    }
    if (changed) {
        last_revision = transcript.revision;
        const char *text = "";
        if (live && transcript.count) {
            for (unsigned i = transcript.count; i; --i) {
                const auto &block = transcript.blocks[i-1];
                if (block.speaker == transcript.last_speaker) { text = block.text; break; }
            }
            if (transcript.last_speaker == LIVE_SPEAKER_USER) anim.user_words(now);
        }
        // Keep the tail without splitting a UTF-8 character.
        const char *end = text + strlen(text);
        const char *tail = end;
        for (int n = 0; n < 14 && tail > text; ++n) {
            do { --tail; } while (tail > text && (*tail & 0xc0) == 0x80);
        }
        lv_label_set_text(caption, tail);
    }
    bool connecting = s.busy && !live;
    anim.tick(now, face::speaker.take(), live, connecting, s.standby, s.tool_busy, esp_random());
    const bool delta = changed && s.transcript_has_text && live;
    const bool user = delta && s.transcript_speaker == LIVE_SPEAKER_USER;
    if (!face::chat_active) hybrid::view.stop();
    else if (user && transcript.last_speaker == LIVE_SPEAKER_USER) hybrid::view.user_at = now;
    const bool output = (delta && !user) || anim.mode == face::Mode::Speaking;
    static uint32_t last_user;
    static stackchan::behavior::Rhythm rhythm;
    if (!live) rhythm={};
    const live_transcript_block_t *input=nullptr;
    if (user) {
        for (unsigned i=transcript.count;i>0;--i) {
            if (transcript.blocks[i-1].speaker==LIVE_SPEAKER_USER) {
                input=&transcript.blocks[i-1];
                break;
            }
        }
    }
    const bool cut=live && rhythm.cuts!=s.interruption_cuts;
    const bool new_turn=live && (input
        ? rhythm.update(now,s.interruption_cuts,input->id,input->end_ms,input->text)
        : rhythm.update(now,s.interruption_cuts));
    if (new_turn) {
        if (s.tool_busy) ESP_LOGI(tag,"Gesture interrupt source=%s",cut ? "audio_cut" : "user_turn");
        ++stackchan::behavior::turn;
        if (expression.gesture==face::Gesture::Sequence) expression={};
    }
    stackchan::behavior::speaking=anim.mode==face::Mode::Speaking;
    if (stackchan::behavior::peek.exchange(false) && face::chat_active &&
        expression.gesture==face::Gesture::Sequence) anim.blink_at=now;
    if (user) last_user = now;
    if (output && face::nod_ticket.queued.load()) face::nod_ticket.cancel();
    if (face::delayed(expression.gesture) && (output || now-last_user > 1300)) expression = {};
    const auto ticket = listening.ticket;
    const auto cue = listening.update(now, face::chat_active, user, output);
    if (cue && !s.tool_busy && !s.photo_busy && !face::pending) {
        expression.accept(cue, now);
        if (ticket && face::gestures_enabled) {
            face::nod_ticket.signal(ticket, now);
            alpha_vision::notify_nod();
        }
        ++face::displayed;
    }
    show_content(now,live);
    bool panel=false;
    const int beat=render_stage(now,live,s.standby,new_turn || incoming || cue,anim.mode==face::Mode::Speaking,panel);
    const bool active = beat>=0 || expression.valid(now);
    blend.step(now, beat>=0 ? face::Mood(beat) : active ? expression.phase(now) : face::Mood::Calm,
               beat>=0 ? 85 : active ? expression.strength(now) : 0, live);
    auto mood = s.standby && live ? face::Mood::Sleepy :
                blend.amount ? blend.mood : face::Mood::Calm;
    face::lighting = face::chat_active && blend.amount ?
        unsigned(mood) | ((blend.amount+1) << 9) : 0;
    drawer.tick(now, lv_obj_has_state(actions, LV_STATE_PRESSED) || lv_obj_has_state(touch, LV_STATE_PRESSED) || lv_obj_has_state(tracking, LV_STATE_PRESSED));
    alpha_vision::update(wifi, s.busy, live, anim.mode == face::Mode::Speaking,
                         unsigned(mood), s.playout_rebuffers, s.rtp_playout_gaps,
                         s.rtp_stalls, s.control_cycle_over_20ms);
    const auto gaze = alpha_vision::eyes(now);
    const unsigned vacant=sound.vacant.load();
    const uint32_t focus_now=esp_timer_get_time()/1000;
    const bool can_look=dual && face::chat_active && gaze.enabled && !gaze.locked &&
                alpha_mic::recent_empty(focus_now,vacant) && !s.tool_busy && !s.photo_busy &&
                !active && !hybrid::view.indicator() && !stackchan::tracking::pauses;
    sound.allow(can_look && !output,face::gestures_enabled.load());
    if (!face::gestures_enabled || !can_look || output)
        sound.speech=0;
    else if (user && input && *input->text) sound.speech=now;
    const int level=sound.direction(esp_timer_get_time()/1000);
    static alpha_mic::Look look;
    const int side=look.update(focus_now,level,can_look);
    static int shown_side;
    if (side!=shown_side) {
        ESP_LOGI(tag,"SoundFocus eye=%d",side);
        shown_side=side;
    }
    static int shown_level;
    if (level!=shown_level) {
        ESP_LOGI(tag,"SoundFocus level=%d actions=%d",level,int(face::gestures_enabled.load()));
        shown_level=level;
    }
    if (!gaze.enabled && hybrid::view.indicator()) hybrid::view.stop();
    const bool watching = hybrid::view.indicator();
    if (watching == lv_obj_has_flag(view_label, LV_OBJ_FLAG_HIDDEN)) {
        lv_obj_set_flag(view_label, LV_OBJ_FLAG_HIDDEN, !watching);
        ESP_LOGI(tag, "VIEW indicator=%d", watching);
    }
    auto next_eye = face::eye_icon(gaze.enabled, gaze.locked);
    const bool on = allowed && face::gestures_enabled;
    const char *action_text = !ready ? "不可用" : !live || !wifi ? "未接通" :
                              s.muted ? "已静音" :
                              on ? "动作开" : "动作关";
    static const char *last_action_text = nullptr;
    if (action_text != last_action_text || next_eye != eye_state) {
        last_action_text = action_text;
        lv_obj_set_flag(motion_icon, LV_OBJ_FLAG_HIDDEN, !on);
        auto *action_label = lv_obj_get_child(actions, 0);
        lv_label_set_text_static(action_label, action_text);
        lv_obj_set_style_text_color(action_label, lv_color_hex(allowed ? 0xffffff : face::amber), 0);
        lv_obj_set_style_bg_color(actions, lv_color_hex(on ? 0xae5118 : 0x36465b), 0);
        eye_state = next_eye;
        lv_obj_set_flag(eye, LV_OBJ_FLAG_HIDDEN, !gaze.enabled);
        lv_obj_invalidate(eye);
        lv_label_set_text(lv_obj_get_child(tracking, 0), gaze.enabled ? (on ? "跟随" : "眼神") : "追踪关");
        lv_obj_set_style_bg_color(tracking, lv_color_hex(gaze.enabled ? 0x00745d : 0x36465b), 0);
    }
    static int dx, dy;
    dx += std::clamp((gaze.locked ? gaze.x : side ? side*14 : anim.gaze)-dx,-4,4);
    dy += std::clamp((gaze.locked ? gaze.y : anim.lift)-dy,-4,4);
    lv_obj_set_flag(face_panel,LV_OBJ_FLAG_HIDDEN,panel || timer_state.total || preview);
    if (!timer_state.total && !preview && !panel) features.draw(anim, mood, live && !s.standby ? blend.amount : 100, now,
                  dx, dy, beat==int(face::Mood::Thinking) ? face::Gaze::UpLeft : beat>=0 ? face::Gaze::Auto : active ? expression.direction(now) : face::Gaze::Auto, drawer.offset * 27 / 64,
                  connecting, s.standby, false);
    auto next = face::agent_icon(live, connecting, s.webrtc_lost, s.muted, anim.mode, now - live_since);
    if (next != icon_state || next == face::AgentIcon::Connecting || next == face::AgentIcon::Live ||
        next == face::AgentIcon::Thinking) lv_obj_invalidate(icon);
    icon_state = next;
    lv_obj_set_pos(caption, 8, drawer.caption_y());
    lv_obj_set_pos(controls, 0, 180 + drawer.offset);
    lv_obj_set_flag(hint, LV_OBJ_FLAG_HIDDEN, drawer.open);
    lv_obj_set_flag(start, LV_OBJ_FLAG_HIDDEN, s.busy);
    lv_obj_set_flag(stop, LV_OBJ_FLAG_HIDDEN, !s.busy);
    lv_obj_set_flag(back, LV_OBJ_FLAG_HIDDEN, s.busy);
    lv_obj_set_flag(actions, LV_OBJ_FLAG_HIDDEN, !s.busy);
    lv_obj_set_state(actions, LV_STATE_DISABLED, !allowed);
    lv_obj_set_state(start, LV_STATE_DISABLED, !wifi);
    {
        std::lock_guard<std::mutex> lock(ui::bus.lock);
        lv_obj_set_state(back, LV_STATE_DISABLED, ui::bus.view.mode!=0);
    }
}

}

extern "C" void gpt_live_run() {
    screen_init();
    codec = Board::GetInstance().GetAudioCodec();
    ESP_ERROR_CHECK(codec ? ESP_OK : ESP_ERR_NOT_FOUND);
    static live_esp32_config_t cfg{};
    cfg.tools_json = face_tools;
    cfg.responses_web_search = true;
    cfg.capture_photo = alpha_vision::snapshot;
    cfg.tool_finished = [](const char *id,const char *name,bool ok,const char *detail,uint32_t us) {
        hybrid::receipts.add(id,name,ok,detail,us);
        if (name && !strcmp(name,"set_expression"))
            pending_hint.store(alpha_voice::motion_hint(detail));
        alpha_vision::notify_receipt();
    };
    cfg.execute_tool = [](void *ctx,const char *name,const char *args,char *out,size_t cap,
                          bool (*cancelled)(void *),void *token) -> esp_err_t {
        if (!strcmp(name,"stage")) return present(args,out,cap,cancelled,token);
        if (!strcmp(name,"set_view")) return set_view(args,out,cap,cancelled,token);
        if (!strcmp(name,"set_volume")) return set_volume(args,out,cap,cancelled,token);
        if (strcmp(name,"countdown"))
            return stackchan::execute_tool(ctx,name,args,out,cap,cancelled,token);
        if (!face::chat_active || !cancelled || cancelled(token)) return ESP_ERR_INVALID_STATE;
        return app_request(args,out,cap,cancelled,token);
    };
    cfg.sideband_tool = [](const char *name) {
        if (!strcmp(name,"host_home")) return true;
        if (!strcmp(name,"get_current_view"))
            return hybrid::view.permitted() && alpha_vision::enabled() && face::chat_active.load();
        return !strcmp(name, "get_visual_context") && alpha_vision::enabled();
    };
    cfg.model = "gpt-live-1.1";
    cfg.instructions = "StackChan Alpha 15 ui";
    cfg.responses_model = "gpt-6-luna";
    cfg.wake_on_speech = true;
    cfg.idle_timeout_s = 30;
    cfg.playout_buffer_ms = hybrid::ReserveMs;
    cfg.adaptive_audio = true;
    cfg.create_session = connect_session;
    cfg.audio_open = open_audio;
    cfg.audio_close = close_audio;
    cfg.read = capture;
    cfg.write = play;
    cfg.output_starvations = [](void *) { return alpha_tx_starvations(); };
    cfg.starvation_threshold = 2; // Count a single missed 10 ms slice without a full restart.
    cfg.external_audio_metrics = true;
    ESP_ERROR_CHECK(live_esp32_init(&cfg));
    stackchan::init();
    alpha_vision::init();
    board::wifi_init();
    static live_esp32_status_t s{};
    int64_t next_log = 0;
    bool was_busy = false;
    for (;;) {
        live_esp32_status(&s);
        bool wifi = board::wifi_ready();
        switch (pending.exchange(None)) {
        case MicTest:
            if (!s.busy && !s.active && !s.webrtc_connected) mic_probe();
            break;
        case Start:
            alpha_vision::enable(false);
            if (wifi && !s.busy) ESP_ERROR_CHECK_WITHOUT_ABORT(live_esp32_start());
            break;
        case Stop:
            alpha_vision::enable(false);
            actions_off();
            stackchan::cancel_motion();
            live_esp32_stop();
            break;
        case Back: if (!s.busy && !hybrid::countdown.read(esp_timer_get_time()/1000).total) esp_restart(); break;
        default: break;
        }
        if (was_busy && !s.busy) stackchan::cancel_motion();
        render(s, wifi);
        stackchan::lights_poll();
        auto now = esp_timer_get_time();
        if (now >= next_log || was_busy != s.busy) {
            ESP_LOGI(tag, "wifi=%d busy=%d live=%d peer=%d standby=%d muted=%d motor=%d actions=%d mic=%u tx=%u rx=%u played=%u drops=%u/%u rebuffer=%u internal=%u min=%u psram=%u",
                wifi, s.busy, s.active, s.webrtc_connected, s.standby, s.muted,
                stackchan::motor_ready(), face::gestures_enabled.load(), unsigned(s.mic_peak),
                unsigned(s.sent_packets), unsigned(s.received_packets), unsigned(s.played_samples),
                unsigned(s.tx_queue_drops), unsigned(s.rx_queue_drops), unsigned(s.playout_rebuffers),
                unsigned(heap_caps_get_free_size(MALLOC_CAP_INTERNAL|MALLOC_CAP_8BIT)),
                unsigned(heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL|MALLOC_CAP_8BIT)),
                unsigned(heap_caps_get_free_size(MALLOC_CAP_SPIRAM)));
            if (s.busy) ESP_LOGI(tag,"SoundFocus frames=%u valid=%u us=%u peak=%u",
                sound.measured.load(),sound.accepted.load(),sound.cost.load(),sound.peak.load());
            if (s.busy) ESP_LOGI(tag,"SoundFocus eligible=%u left=%u right=%u resets=%u",
                sound.eligible.load(),sound.minus.load(),sound.plus.load(),sound.resets.load());
            if (s.busy) ESP_LOGI(tag,"SoundFocus suppressed_frames=%u switches=%u",
                sound.suppressed.load(),sound.switches.load());
            if (s.busy) ESP_LOGI(tag,"SoundFocus stable_frames=%u",sound.stable_frames.load());
            next_log = now + 5000000;
            was_busy = s.busy;
        }
        GetHAL().delay(33);
    }
}
