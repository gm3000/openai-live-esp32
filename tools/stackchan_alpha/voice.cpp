// SPDX-License-Identifier: Apache-2.0
#include "hal/hal.h"
#include "audio_codec.h"
#include "lvgl.h"
#include "esp_heap_caps.h"
#include "live_esp32.h"
#include "StandaloneWifi.hpp"
#include "Relay.hpp"
#include "vision.hpp"
#include "../../examples/stackchan/main/Motion.hpp"
#include "../../examples/stackchan/main/Tracking.hpp"
#include "../../examples/stackchan/main/Lights.hpp"
#include <atomic>
#include "../../examples/stackchan/main/FaceDrawing.hpp"
#include "../../examples/stackchan/main/StatusIcons.hpp"
#include "alpha_face.hpp"
LV_FONT_DECLARE(stackchan_zh);

extern "C" esp_err_t __wrap_nvs_flash_erase() { return ESP_ERR_NOT_SUPPORTED; }
extern "C" esp_err_t __wrap_nvs_flash_erase_partition(const char *) { return ESP_ERR_NOT_SUPPORTED; }

namespace {
constexpr char tag[] = "Alpha6";
AudioCodec *codec;
enum Action { None, Start, Stop, Back };
std::atomic<Action> pending{None};
lv_obj_t *start, *stop, *back, *actions, *tracking, *eye;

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
    return ESP_OK;
}

esp_err_t open_audio(void *) {
    if (codec->input_sample_rate() != 24000 || codec->output_sample_rate() != 24000 ||
        codec->input_channels() != 2 || !codec->input_reference()) return ESP_ERR_NOT_SUPPORTED;
    codec->EnableOutput(true);
    codec->EnableInput(true);
    return ESP_OK;
}

void close_audio(void *) {
    codec->EnableInput(false);
    codec->EnableOutput(false);
}

esp_err_t capture(void *, int16_t *pcm, size_t count) {
    int16_t stereo[960];
    if (count > 480 || codec->ReadPCM(stereo, 2 * count) != int(2 * count)) return ESP_FAIL;
    for (size_t i = 0; i < count; ++i) pcm[i] = stereo[i * 2];
    return ESP_OK;
}

esp_err_t play(void *, const int16_t *pcm, size_t count) {
    while (count) {
        const auto n = std::min(count, size_t(480));
        if (codec->WritePCM(pcm, n) != int(n)) return ESP_FAIL;
        stackchan::face::speaker.push(pcm, n);
        pcm += n;
        count -= n;
    }
    return ESP_OK;
}

lv_obj_t *button(lv_obj_t *screen, const char *text, int x, uint32_t color) {
    auto *b = lv_button_create(screen);
    lv_obj_set_size(b, 94, 46);
    lv_obj_align(b, LV_ALIGN_CENTER, x, 0);
    lv_obj_set_style_bg_color(b, lv_color_hex(color), 0);
    auto *label = lv_label_create(b);
    lv_obj_set_style_text_font(label, &stackchan_zh, 0);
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

void screen_init() {
    LvglLockGuard guard;
    auto *screen = lv_obj_create(nullptr);
    lv_obj_remove_flag(screen, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_set_style_bg_color(screen, lv_color_hex(0x090d16), 0);
    features.init(screen, &lv_font_montserrat_24);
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
    wifi_icon = label(screen, &lv_font_montserrat_16, LV_SYMBOL_WIFI, face::grey);
    lv_obj_set_pos(wifi_icon, 208, 9);
    power = label(screen, &lv_font_montserrat_16, "", face::grey);
    lv_obj_align(power, LV_ALIGN_TOP_RIGHT, -10, 9);
    caption = label(screen, &stackchan_zh, "", 0xffe5ca);
    lv_obj_set_width(caption, 304);
    lv_obj_set_style_text_align(caption, LV_TEXT_ALIGN_CENTER, 0);
    lv_label_set_long_mode(caption, LV_LABEL_LONG_CLIP);
    lv_obj_set_height(caption, 26);
    hint = face::FaceDrawing::box(screen, 34, 3, 0x67828b);
    lv_obj_set_pos(hint, 143, 236);
    touch = face::FaceDrawing::box(screen, 320, 240, 0, false);
    lv_obj_add_flag(touch, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_add_event_cb(touch, swipe, LV_EVENT_PRESSED, nullptr);
    lv_obj_add_event_cb(touch, swipe, LV_EVENT_RELEASED, nullptr);
    controls = face::FaceDrawing::box(screen, 320, 58, 0, false);
    back = button(controls, "返回", -104, 0x36465b);
    actions = button(controls, "动作关", -104, 0x36465b);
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
    start = button(controls, "开始", 0, 0x00745d);
    stop = button(controls, "挂断", 0, 0xbb3648);
    tracking = button(controls, "追踪关", 104, 0x36465b);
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
    const bool output = (delta && !user) || anim.mode == face::Mode::Speaking;
    static uint32_t last_user;
    if (user) last_user = now;
    if (output && face::nod_ticket.queued.load()) face::nod_ticket.cancel();
    if (face::delayed(expression.gesture) && (output || now-last_user > 1300)) expression = {};
    const auto ticket = listening.ticket;
    const auto cue = listening.update(now, face::chat_active, user, output);
    if (cue && !s.tool_busy && !s.photo_busy && !face::pending) {
        expression.accept(cue, now);
        if (ticket && face::gestures_enabled) face::nod_ticket.signal(ticket, now);
        ++face::displayed;
    }
    const bool active = expression.valid(now);
    blend.step(now, active ? expression.phase(now) : face::Mood::Calm,
               active ? expression.strength(now) : 0, live);
    auto mood = s.standby && live ? face::Mood::Sleepy :
                blend.amount ? blend.mood : face::Mood::Calm;
    face::lighting = face::chat_active && blend.amount ?
        unsigned(mood) | ((blend.amount+1) << 9) : 0;
    drawer.tick(now, lv_obj_has_state(actions, LV_STATE_PRESSED) || lv_obj_has_state(touch, LV_STATE_PRESSED) || lv_obj_has_state(tracking, LV_STATE_PRESSED));
    alpha_vision::update(wifi, s.busy, live, anim.mode == face::Mode::Speaking,
                         unsigned(mood), s.playout_rebuffers);
    const auto gaze = alpha_vision::eyes(now);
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
    dx += std::clamp((gaze.locked ? gaze.x : anim.gaze)-dx,-4,4);
    dy += std::clamp((gaze.locked ? gaze.y : anim.lift)-dy,-4,4);
    features.draw(anim, mood, live && !s.standby ? blend.amount : 100, now,
                  dx, dy, active ? expression.direction(now) : face::Gaze::Auto, drawer.offset * 27 / 64,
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
}

}

extern "C" void gpt_live_run() {
    screen_init();
    codec = Board::GetInstance().GetAudioCodec();
    ESP_ERROR_CHECK(codec ? ESP_OK : ESP_ERR_NOT_FOUND);
    static live_esp32_config_t cfg{};
    cfg.tools_json = face_tools;
    cfg.execute_tool = stackchan::execute_tool;
    cfg.sideband_tool = [](const char *name) {
        return !strcmp(name, "get_visual_context") && alpha_vision::enabled();
    };
    cfg.model = "gpt-live-1.1";
    cfg.instructions = "StackChan Alpha 6 motion";
    cfg.responses_model = "gpt-6-luna";
    cfg.wake_on_speech = true;
    cfg.idle_timeout_s = 30;
    cfg.playout_buffer_ms = hybrid::ReserveMs;
    cfg.create_session = connect_session;
    cfg.audio_open = open_audio;
    cfg.audio_close = close_audio;
    cfg.read = capture;
    cfg.write = play;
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
        case Start:
            alpha_vision::enable(false);
            if (wifi && !s.busy) ESP_ERROR_CHECK_WITHOUT_ABORT(live_esp32_start());
            break;
        case Stop: actions_off(); stackchan::cancel_motion(); live_esp32_stop(); break;
        case Back: if (!s.busy) esp_restart(); break;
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
            next_log = now + 5000000;
            was_busy = s.busy;
        }
        GetHAL().delay(33);
    }
}
