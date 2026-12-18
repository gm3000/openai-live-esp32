#include "FaceView.hpp"
#ifdef STACKCHAN_HYBRID
#include "HybridPolicy.hpp"
#include "Countdown.hpp"
#include "ViewConsent.hpp"
#endif
#include "Tracking.hpp"
#include "StandaloneWifi.hpp"
#include "Battery.hpp"
#include <cstdio>
#include "StatusIcons.hpp"
#include "ExpressionBlend.hpp"
#include "LiveFonts.h"
#include "esp_log.h"
#include "esp_random.h"
#include "esp_timer.h"
#include <cmath>
#include <cstring>

namespace stackchan::face {
namespace {
constexpr unsigned warm_white = 0xffe5ca;
constexpr unsigned wifi_green = 0x29d9b5;
constexpr int cheek_opacity = 220;
lv_obj_t *panel, *touch, *eyes[2], *cheeks[2], *mouth, *tongue, *smile;
#ifdef STACKCHAN_HYBRID
lv_obj_t *view_indicator, *clock_panel, *features;
hybrid::Countdown::Display timer_state{};
bool flashing;

void draw_clock(lv_event_t *event) {
  lv_area_t a;
  lv_obj_get_coords(clock_panel,&a);
  auto *layer = lv_event_get_layer(event);
  const auto state = timer_state;
  if (!state.total) return;
  using T = hybrid::Countdown;
  const unsigned color = state.phase==T::Finished ? (flashing ? 0xffb348 : 0xff774e) :
                         state.phase==T::Paused ? 0xffc270 : 0x62dfbd;
  StatusPen pen{layer,a.x1+160,a.y1+44,lv_color_hex(color)};
  const unsigned digits[] = {state.seconds/600, state.seconds/60%10,
                             state.seconds%60/10,state.seconds%10};
  constexpr unsigned masks[] = {63,6,91,79,102,109,125,7,127,111};
  constexpr int centers[] = {-92,-36,36,92};
  for (int i=0;i<4;++i) {
    const auto m = masks[digits[i]];
    const int x = centers[i];
    if (m&1) pen.line(x-13,-35,x+13,-35,8);
    if (m&2) pen.line(x+19,-28,x+19,-7,8);
    if (m&4) pen.line(x+19,7,x+19,28,8);
    if (m&8) pen.line(x-13,35,x+13,35,8);
    if (m&16) pen.line(x-19,7,x-19,28,8);
    if (m&32) pen.line(x-19,-28,x-19,-7,8);
    if (m&64) pen.line(x-13,0,x+13,0,8);
  }
  if (state.phase==T::Paused) {
    for (int x : {-5,5}) pen.line(x,-10,x,10,4);
  } else {
    for (int y : {-13,13}) pen.line(0,y,0,y+1,8);
  }
  StatusPen rail{layer,pen.x,pen.y,lv_color_hex(0x253b38)};
  rail.line(-110,53,110,53,5);
  if (state.seconds) pen.line(-110,53,-110+int(220*state.seconds/state.total),53,5);
}

#endif
lv_obj_t *subtitle, *badge, *session_icon, *tracking_icon, *dots[3];
uint32_t live_since;
bool live_visible, starting_live, lost_live;
AgentIcon session_state = AgentIcon::Ready;
EyeIcon eye_state = EyeIcon::Closed;
Animation anim;
Override model;
Listening listening;
lv_obj_t *gesture_text, *camera_button, *camera_text;
lv_obj_t *charge_text, *meter, *fill, *toggle, *network, *indicators, *handle;
lv_obj_t *bolt, *wifi_bands[3], *wifi_dot, *wifi_state;
Drawer drawer;
bool camera_was_on, muted;
#ifdef STACKCHAN_ZH_CAPTIONS
constexpr bool chinese = true;
#else
constexpr bool chinese = false;
#endif

const char *motion_name(bool on) {
  if (chinese)
    return on ? "动作开" : "动作关";
  return on ? "ACT ON" : "ACT OFF";
}

void update_battery() {
  static Battery last{-2, false};
  const auto b = battery();
  if (b.percent == last.percent && b.charging == last.charging)
    return;
  last = b;
  char value[16] = "--%";
  if (b.percent >= 0)
    snprintf(value, sizeof(value), "%d%%", b.percent);
  lv_label_set_text(charge_text, value);
  lv_obj_set_hidden(bolt, !b.charging);
  const auto ink = lv_color_hex(b.percent < 0 ? 0x82949b : b.charging ? 0x62dfad :
                                b.percent <= 20 ? 0xff887a : 0xc2d3d9);
  lv_obj_set_style_text_color(charge_text, ink, 0);
  lv_obj_set_style_border_color(meter, ink, 0);
  lv_obj_set_style_bg_color(fill, ink, 0);
  lv_obj_set_width(fill, std::max(1, battery_pixels(b.percent)));
  lv_obj_set_hidden(fill, b.percent <= 0);
}
bool turning_off;
lv_obj_t *arches[2], *tear, *mark, *round_lip;
bool preview, busy, held, resting;
uint32_t preview_start, rest_start;
Mood shown = Mood::Calm;
bool active, connecting, standby, tool, full, visible, was_final;
uint32_t ended_at, last_revision;
bool ended_notice;
lv_point_t down;
uint32_t ms() { return uint32_t(esp_timer_get_time() / 1000); }

void show(lv_obj_t *obj, bool on) {
  lv_obj_set_hidden(obj, !on);
}
lv_obj_t *box(lv_obj_t *parent, int w, int h, unsigned color, bool opaque = true) {
  auto *obj = lv_obj_create(parent);
  lv_obj_remove_style_all(obj);
  lv_obj_set_scrollable(obj, false);
  lv_obj_set_clickable(obj, false);
  lv_obj_set_size(obj, w, h);
  if (opaque) {
    lv_obj_set_style_bg_color(obj, lv_color_hex(color), 0);
    lv_obj_set_style_bg_opa(obj, LV_OPA_COVER, 0);
    lv_obj_set_style_radius(obj, LV_RADIUS_CIRCLE, 0);
  }
  return obj;
}
lv_obj_t *label(int y, const lv_font_t *font) {
  auto *obj = lv_label_create(panel);
  lv_label_set_text(obj, "");
  lv_label_set_long_mode(obj, LV_LABEL_LONG_CLIP);
  lv_obj_set_size(obj, 312, font->line_height);
  lv_obj_set_pos(obj, 4, y);
  lv_obj_set_style_text_align(obj, LV_TEXT_ALIGN_CENTER, 0);
  lv_obj_set_style_text_font(obj, font, 0);
  return obj;
}
void camera_switch(lv_event_t *event) {
  if (lv_event_get_code(event) == LV_EVENT_PRESSED) {
    camera_was_on = tracking::enabled.load();
    if (camera_was_on)
      tracking::enable(false);
  } else if (!camera_was_on && !preview) {
    rest_start = ms();
#ifdef STACKCHAN_HYBRID
    if (!busy && tracking::available) hybrid::local_camera = true;
#endif
    tracking::enable(true);
  }
}

void gesture_switch(lv_event_t *event) {
  const bool pressed = lv_event_get_code(event) == LV_EVENT_PRESSED;
  if (pressed) {
    turning_off = gestures_enabled.exchange(false);
    nod_ticket.cancel();
  }
  if (pressed && !turning_off)
    return;
  if (!pressed && turning_off)
    return;
  const bool enable = !pressed;
  gestures_enabled.store(enable);
  ESP_LOGI("Face", "gestures=%d", enable);
}

void gesture(lv_event_t *e) {
  auto *input = lv_event_get_indev(e);
  if (!input)
    return;
  if (lv_event_get_code(e) == LV_EVENT_PRESSED) {
    held = false;
    lv_indev_get_point(input, &down);
#ifdef STACKCHAN_TERMINAL
    if (!full && busy && in_stop_target(down.x, down.y)) {
      held = true;
      live_esp32_stop();
      ESP_LOGI("Face", "stop source=agent_press");
    }
#endif
    return;
  }
  if (held) return;
  if (lv_event_get_code(e) == LV_EVENT_LONG_PRESSED) {
    lv_point_t point;
    lv_indev_get_point(input, &point);
    if (std::abs(point.y - down.y) > 12 || std::abs(point.x - down.x) > 12)
      return;
    if (!full && down.y < 34 && down.x >= 215 && down.x <= 260) {
      board::wifi_rescan();
      drawer.pull_down(ms());
      held = true;
      return;
    }
#ifdef STACKCHAN_HYBRID
    if (!full && down.y>=56 && down.y<150 && timer_state.total) {
      held = true;
      hybrid::countdown.cancel();
      return;
    }
#endif
    if (!busy) {
      held = true;
      preview = !preview;
      if (preview)
        tracking::enable(false);
      preview_start = ms();
      lv_label_set_text(badge, "");
    }
    return;
  }
  if (held)
    return;
  lv_point_t up;
  lv_indev_get_point(input, &up);
  const int dx = std::abs(up.x - down.x), dy = std::abs(up.y - down.y);
  if (dy >= 32 && dy > dx && !full) {
    if (up.y < down.y)
      drawer.reveal(ms());
    else
      drawer.pull_down(ms());
    return;
  }
  if (active && dx >= 42 && dx > dy) {
    full = !full;
    if (full)
      tracking::enable(false);
    ESP_LOGI("Face", "full captions=%d", full);
    return;
  }
  if (dx < 14 && dy < 14) {
#ifdef STACKCHAN_HYBRID
    if (!full && tracking::enabled && down.y < 34 && down.x >= 42 && down.x < 74) {
      tracking::enable(false);
      return;
    }
#endif
    if (!full && busy && in_stop_target(down.x, down.y) && in_stop_target(up.x, up.y)) {
      tracking::enable(false);
      live_esp32_stop();
      return;
    }
    if (preview) {
      preview = false;
      lv_label_set_text(badge, "");
    } else if (!busy)
      anim.react(ms());
    rest_start = ms();
  }
}
lv_obj_t *arc(int size, int width, int start, int end) {
  auto *obj = lv_arc_create(panel);
  lv_obj_remove_style_all(obj);
  lv_obj_set_clickable(obj, false);
  lv_obj_set_size(obj, size, size);
  lv_arc_set_bg_angles(obj, start, end);
  lv_obj_set_style_arc_width(obj, width, LV_PART_MAIN);
  lv_obj_set_style_arc_rounded(obj, true, LV_PART_MAIN);
  lv_obj_set_style_arc_color(obj, lv_color_hex(warm_white), LV_PART_MAIN);
  lv_obj_set_style_arc_opa(obj, LV_OPA_TRANSP, LV_PART_INDICATOR);
  return obj;
}

Mood expression(uint32_t now) {
  if (preview) {
    const unsigned index = (now - preview_start) / 2000;
    if (index < mood_count)
      return Mood(index);
    preview = false;
    lv_label_set_text(badge, "");
  }
  if (active && !standby)
    return model.valid(now) ? model.phase(now) : Mood::Calm;
  if (now < anim.smile_until)
    return Mood::Happy;
  if (tracking::enabled && tracking::locked)
    return Mood::Calm;
  if (resting && now - rest_start >= 90000)
    return Mood::Sleep;
  if (resting && now - rest_start >= 45000)
    return Mood::Sleepy;
  return Mood::Calm;
}

void draw_status(lv_event_t *event) {
  auto *obj = static_cast<lv_obj_t *>(lv_event_get_target(event));
  lv_area_t bounds;
  lv_obj_get_coords(obj, &bounds);
  const auto eye_color = eye_state == EyeIcon::Closed ? grey :
                         eye_state == EyeIcon::Locked ? live_green : amber;
  StatusPen pen{lv_event_get_layer(event), bounds.x1 + 14, bounds.y1 + 14,
                lv_color_hex(obj == session_icon ? agent_color(session_state) : eye_color)};
  if (obj == session_icon)
    pen.agent(session_state, ms() - live_since);
  else
    pen.eye(eye_state);
}

void update_agent(uint32_t now) {
  const auto next = agent_icon(live_visible, starting_live, lost_live, muted,
                               anim.mode, now - live_since);
  static constexpr const char *zh[] = {"就绪", "连接中", "已连接", "聆听中",
                                       "思考中", "说话中", "已静音", "已断开"};
  static constexpr const char *en[] = {"READY", "LINK", "LIVE", "LISTEN",
                                       "THINK", "TALK", "MUTED", "LOST"};
  if (next != session_state) {
    session_state = next;
    ESP_LOGI("Face", "Agent=%s", en[unsigned(next)]);
    lv_obj_invalidate(session_icon);
  } else if (next == AgentIcon::Connecting || next == AgentIcon::Live ||
             next == AgentIcon::Thinking) {
    lv_obj_invalidate(session_icon);
  }
  if (drawer.details && !preview) {
    const auto *name = (chinese ? zh : en)[unsigned(next)];
    if (strcmp(lv_label_get_text(badge), name)) {
      lv_label_set_text(badge, name);
      lv_obj_set_style_text_color(badge, lv_color_hex(agent_color(next)), 0);
    }
  }
}

void frame(lv_timer_t *) {
  const auto energy = speaker.take();
  const auto now = ms();
  anim.tick(now, energy, active, connecting, standby, tool, esp_random());
#ifdef STACKCHAN_HYBRID
  hybrid::speaking.store(anim.mode == Mode::Speaking);
#endif
  const auto ticket = armed_nod.load();
  const auto incoming = pending.exchange(0);
  if (!chat_active.load()) {
    model = {};
    listening = {};
  } else if (incoming) {
    listening.queue(incoming, now, ticket == armed_nod.load() ? ticket : 0);
    if (!listening.value) model.accept(incoming, now);
  }
  if (delayed(model.gesture) && anim.mode == Mode::Speaking)
    model = {};
  const Mood target = expression(now);
  const bool directed = chat_active.load() && model.valid(now);
  static Blend blend;
  const bool live_face = chat_active.load() && !preview;
  blend.step(now, target, directed ? model.strength(now) : 0, live_face);
  const Mood mood = live_face ? (blend.amount ? blend.mood : Mood::Calm) : target;
  const unsigned strength = live_face ? blend.amount : 100;
  const auto mix = [strength](int rest, int goal) { return Blend::mix(rest, goal, strength); };
  lighting.store(unsigned(mood) | (preview ? preview_bit : 0) |
                     (live_face && strength ? (strength + 1) << 9 : 0),
                 std::memory_order_relaxed);
  if (!visible)
    return;
  update_agent(now);
  drawer.tick(now, lv_obj_has_state(touch, LV_STATE_PRESSED));
#ifdef STACKCHAN_HYBRID
  const auto clock = hybrid::countdown.read(esp_timer_get_time()/1000);
  const bool flash = clock.phase==hybrid::Countdown::Finished && (now/650)%2;
  if (clock.seconds!=timer_state.seconds || clock.phase!=timer_state.phase ||
      clock.total!=timer_state.total || flash!=flashing) {
    timer_state = clock;
    flashing = flash;
    show(features,!clock.total);
    show(clock_panel,clock.total);
    lv_obj_invalidate(clock_panel);
  }
  if (clock.total) {
    lv_obj_set_y(clock_panel,43 + drawer.offset*21/64);
    return;
  }
#endif
  const bool thinking = mood == Mood::Thinking || connecting;
  const bool joy = mood == Mood::Happy || mood == Mood::Laugh;
  const bool shy = mood == Mood::Shy, sad = mood == Mood::Sad;
  const bool curious = mood == Mood::Curious, confused = mood == Mood::Confused;
  const bool asleep = mood == Mood::Sleep, sleepy = mood == Mood::Sleepy;
  const bool surprise = mood == Mood::Surprise;
  static unsigned last_strength = 100;
  const bool changed = shown != mood;
  if (changed || strength != last_strength) {
    last_strength = strength;
    for (auto *cheek : cheeks) {
      const int opacity = shy || joy ? 255 : sad || asleep ? 65 : cheek_opacity;
      lv_obj_set_style_bg_opa(cheek, mix(cheek_opacity, opacity), 0);
      lv_obj_set_width(cheek, mix(32, shy ? 44 : 32));
    }
    lv_obj_set_style_text_opa(mark, strength * 255 / 100, 0);
    lv_obj_set_style_bg_opa(tear, strength * 255 / 100, 0);
    const int arc = mix(35, sad ? 35 : joy ? 17 : 35);
    lv_arc_set_bg_angles(smile, sad ? 215 : arc, sad ? 325 : 180 - arc);
  }
  if (changed) {
    shown = mood;
    ESP_LOGI("Face", "expression=%s preview=%d", palette[unsigned(mood)].name, preview);
    lv_label_set_text(mark, confused ? "?" : surprise ? "!" : asleep ? "z Z" :
                            sleepy ? "z" : curious ? "?" : "");
    lv_obj_set_style_text_color(mark, lv_color_hex(asleep ? 0xbba5ff : palette[unsigned(mood)].rgb), 0);
  }
  const int extra = drawer.offset * 27 / 64;
  lv_obj_set_y(mark, 27 + extra);
  const int bob = extra + int(std::lround(2 * std::sin((now % 4200) * 0.001496)));
  const bool following = tracking::enabled && tracking::locked && !preview;
  const auto gaze = tracking::eyes();
  static int dx = 0, dy = 0;
  const int speed = following ? 4 : 2;
  const int glance = directed ? lead(model.gesture, now-model.start, model.intensity) : 0;
  const Gaze direction = directed ? model.direction(now) : Gaze::Auto;
  const EyeTarget focus = following ? EyeTarget{gaze.x, gaze.y} : EyeTarget{};
  const auto aim = direct(direction, {glance ? glance : following ? gaze.x : anim.gaze,
                                      following ? gaze.y : anim.lift}, focus);
  dx += std::clamp(aim.x - dx, -speed, speed);
  dy += std::clamp(aim.y - dy, -speed, speed);
  const int lift = direction == Gaze::Auto ? mix(dy, thinking ? -8 : shy || sad ? 6 : dy) : dy;
  const auto arch = smile_eyes(mood, strength, anim.openness);
  static SmileEyes previous_arch{};
  for (int i = 0; i < 2; ++i) {
    const int x = (i ? 223 : 97) + dx + mix(0, shy ? -7 : 0);
    const int y = 72 + bob + lift + mix(0, confused ? (i ? -9 : 6) : 0);
    const int span = asleep ? 0 : sleepy ? 7 : shy ? 12 : sad ? 18 :
                     surprise ? 47 : curious ? (i ? 43 : 22) :
                     confused ? (i ? 16 : 32) : standby ? 27 : 37;
    const int height = 4 + mix(37, joy ? 10 : span) * anim.openness / 100;
    const int width = mix(26, surprise ? 39 : asleep || sleepy ? 34 : 26);
    if (arch.opacity != previous_arch.opacity) {
      lv_obj_set_style_bg_opa(eyes[i], 255 - arch.opacity, 0);
      lv_obj_set_style_arc_opa(arches[i], arch.opacity, LV_PART_MAIN);
    }
    if (arch.opacity && arch.half_angle != previous_arch.half_angle)
      lv_arc_set_bg_angles(arches[i], 270 - arch.half_angle, 270 + arch.half_angle);
    if (arch.opacity && arch.stroke != previous_arch.stroke)
      lv_obj_set_style_arc_width(arches[i], arch.stroke, LV_PART_MAIN);
    show(eyes[i], arch.opacity < 255);
    show(arches[i], arch.opacity > 0);
    lv_obj_set_pos(arches[i], x - 21, y - 10);
    lv_obj_set_size(eyes[i], width, height);
    lv_obj_set_pos(eyes[i], x - width / 2, y - height / 2);
    lv_obj_set_pos(cheeks[i], x - mix(16, shy ? 22 : 16) + (i ? 14 : -14), 103 + bob);
  }
  previous_arch = arch;
  show(tear, sad && strength > 35);
  if (sad)
    lv_obj_set_pos(tear, 229 + dx, 88 + bob + (now % 1300) / 100);
  const int gap = anim.mouth;
  // A static open mouth must not mask pauses in the speech animation.
  static bool spoke = false;
  if (changed || preview)
    spoke = false;
  if (gap || anim.mode == Mode::Speaking)
    spoke = true;
  const bool round = !spoke && strength >= 30 && (surprise || curious || confused || mood == Mood::Laugh);
  show(round_lip, round);
  if (round) {
    const int size = mix(6, surprise ? 23 : mood == Mood::Laugh ? 29 : 12);
    lv_obj_set_size(round_lip, mood == Mood::Laugh ? 46 : size, size);
    lv_obj_set_pos(round_lip, mood == Mood::Laugh ? 137 : 160 - size / 2,
                   112 + bob - size / 2);
  }
  show(smile, !gap && !round);
  show(mouth, gap);
  if (gap) {
    const int widen = joy ? mix(0, 10) : 0;
    lv_obj_set_size(mouth, 30 + gap / 2 + widen, 7 + gap);
    lv_obj_set_pos(mouth, 145 - gap / 4 - widen / 2, 106 + bob - gap / 3);
    lv_obj_set_pos(tongue, 6 + gap / 4 + widen / 2, gap);
  } else {
    lv_obj_set_pos(smile, 137, (sad ? 106 : 75) + bob);
  }
  for (int i = 0; i < 3; ++i) {
    show(dots[i], thinking && strength >= 30);
    if (thinking)
      lv_obj_set_pos(dots[i], 253 + 11 * i, 38 + extra - ((now / 200) % 3 == unsigned(i) ? 5 : 0));
  }
  if (preview) {
    if (changed || !*lv_label_get_text(badge)) {
      lv_label_set_text(badge, palette[unsigned(mood)].name);
      lv_obj_set_style_text_color(badge, lv_color_hex(0x98ddd8), 0);
    }
  }
}
} // namespace

int drawer_offset() { return visible ? drawer.offset : 0; }

void init(lv_obj_t *screen, const lv_font_t *font) {
  panel = box(screen, 320, 240, 0, false);
  const auto *ui = chinese ? font : &live_font_16;
  badge = label(29, ui);
  lv_obj_set_width(badge, 64);
  lv_obj_set_style_text_align(badge, LV_TEXT_ALIGN_LEFT, 0);
  session_icon = box(panel, 28, 28, 0, false);
  tracking_icon = box(panel, 28, 28, 0, false);
  lv_obj_set_pos(session_icon, 8, 2);
  lv_obj_set_pos(tracking_icon, 42, 2);
  for (auto *obj : {session_icon, tracking_icon})
    lv_obj_add_event_cb(obj, draw_status, LV_EVENT_DRAW_MAIN, nullptr);
  auto icon = [](int x, int w, const char *symbol) {
    auto *obj = label(6, &lv_font_montserrat_18);
    lv_obj_set_x(obj, x);
    lv_obj_set_width(obj, w);
    lv_label_set_text(obj, symbol);
    return obj;
  };
#ifdef STACKCHAN_HYBRID
  view_indicator = icon(112,96,"VIEW");
  lv_obj_set_style_text_color(view_indicator,lv_color_hex(0xff9955),0);
  show(view_indicator,false);
#endif
  wifi_state = icon(221, 34, "");
  for (int i = 0; i < 3; ++i) {
    const int radius = 6 + i * 5;
    wifi_bands[i] = arc(radius * 2, 3, 222, 318);
    lv_obj_set_pos(wifi_bands[i], 238 - radius, 23 - radius);
  }
  wifi_dot = box(panel, 4, 4, wifi_green);
  lv_obj_set_pos(wifi_dot, 236, 21);
  bolt = icon(258, 20, LV_SYMBOL_CHARGE);
  lv_obj_set_style_text_color(bolt, lv_color_hex(0x62dfad), 0);
  indicators = label(29, ui);
  lv_obj_set_pos(indicators, 68, 29);
  lv_obj_set_width(indicators, 128);
  network = label(33, &live_font_16);
  lv_obj_set_pos(network, 196, 33);
  lv_obj_set_width(network, 72);
  handle = box(panel, 34, 3, 0x46575c);
  lv_obj_set_pos(handle, 143, 236);
  charge_text = label(33, &live_font_16);
  lv_obj_set_size(charge_text, 48, live_font_16.line_height);
  lv_obj_set_x(charge_text, 268);
  lv_obj_set_style_text_align(charge_text, LV_TEXT_ALIGN_RIGHT, 0);
  meter = box(panel, 26, 14, 0, false);
  lv_obj_set_pos(meter, 280, 9);
  lv_obj_set_style_border_width(meter, 1, 0);
  lv_obj_set_style_radius(meter, 3, 0);
  auto *tip = box(panel, 2, 6, 0x82949b);
  lv_obj_set_pos(tip, 307, 13);
  fill = box(meter, 20, 8, 0xc2d3d9);
  lv_obj_set_pos(fill, 2, 2);
  lv_obj_set_style_radius(fill, 1, 0);
  update_battery();
  subtitle = label(151, font);
  for (auto &eye : eyes)
    eye = box(panel, 26, 41, warm_white);
  for (auto &cheek : cheeks) {
    cheek = box(panel, 32, 9, 0xff426e);
    lv_obj_set_style_bg_opa(cheek, cheek_opacity, 0);
  }
  for (auto &dot : dots)
    dot = box(panel, 6, 6, 0xc2adff);
  mouth = box(panel, 32, 16, 0xff92a3);
  lv_obj_set_style_clip_corner(mouth, true, 0);
  tongue = box(mouth, 18, 10, 0xffced2);
  smile = arc(46, 5, 35, 145);
  for (auto &eye : arches)
    eye = arc(42, 7, 212, 328);
  tear = box(panel, 7, 13, 0x75beff);
  round_lip = box(panel, 20, 20, 0xff92a3);
  mark = lv_label_create(panel);
  lv_obj_set_style_text_font(mark, &live_font_22, 0);
  lv_obj_set_pos(mark, 265, 27);
  lv_label_set_text(mark, "");
#ifdef STACKCHAN_HYBRID
  features = box(panel,320,240,0,false);
  for (auto *part : {eyes[0],eyes[1],cheeks[0],cheeks[1],dots[0],dots[1],dots[2],
                     mouth,smile,arches[0],arches[1],tear,round_lip,mark})
    lv_obj_set_parent(part,features);
  clock_panel = box(panel,320,104,0,false);
  lv_obj_add_event_cb(clock_panel, draw_clock, LV_EVENT_DRAW_MAIN, nullptr);
  show(clock_panel,false);
#endif
  toggle = box(screen, 86, 44, 0, false);
  lv_obj_set_pos(toggle, 2, 191);
  lv_obj_set_clickable(toggle, true);
  gesture_text = lv_label_create(toggle);
  lv_obj_set_style_text_font(gesture_text, ui, 0);
  lv_obj_set_style_text_color(gesture_text, lv_color_hex(0x82949b), 0);
  lv_label_set_text(gesture_text, motion_name(false));
  lv_obj_center(gesture_text);
  lv_obj_add_event_cb(toggle, gesture_switch, LV_EVENT_PRESSED, nullptr);
  lv_obj_add_event_cb(toggle, gesture_switch, LV_EVENT_LONG_PRESSED, nullptr);
  touch = box(screen, 320, 181, 0, false);
  lv_obj_set_clickable(touch, true);
  lv_obj_add_event_cb(touch, gesture, LV_EVENT_PRESSED, nullptr);
  lv_obj_add_event_cb(touch, gesture, LV_EVENT_LONG_PRESSED, nullptr);
  lv_obj_add_event_cb(touch, gesture, LV_EVENT_RELEASED, nullptr);
  camera_button = box(screen, 86, 44, 0, false);
  lv_obj_set_pos(camera_button, 232, 191);
  lv_obj_set_clickable(camera_button, true);
  camera_text = lv_label_create(camera_button);
  lv_obj_set_style_text_font(camera_text, ui, 0);
  lv_label_set_text(camera_text, "CAM OFF");
  lv_obj_center(camera_text);
  lv_obj_add_event_cb(camera_button, camera_switch, LV_EVENT_PRESSED, nullptr);
  lv_obj_add_event_cb(camera_button, camera_switch, LV_EVENT_LONG_PRESSED, nullptr);
  show(panel, false);
  ESP_ERROR_CHECK(lv_timer_create(frame, 33, nullptr) ? ESP_OK : ESP_ERR_NO_MEM);
}

void caption(const char *line, lv_color_t color) {
  if (strcmp(line, lv_label_get_text(subtitle)))
    lv_label_set_text(subtitle, line);
  if (!lv_color_eq(lv_obj_get_style_text_color(subtitle, LV_PART_MAIN), color))
    lv_obj_set_style_text_color(subtitle, color, 0);
}

bool update(const live_esp32_status_t &s, bool online, bool covered) {
  const auto now = ms();
  const bool live = show_live_icon(s.network_required, s.webrtc_connected,
                                   s.active, s.webrtc_lost);
  starting_live = s.network_required && !s.active;
  lost_live = s.webrtc_lost;
  if (live_visible != live) {
    live_visible = live;
    live_since = now;
    ESP_LOGI("Face", "Live=%d peer=%d active=%d", live, s.webrtc_connected, s.active);
  }
  const bool final = !s.busy && s.usage.started;
  if (final && !was_final) {
    ended_at = now;
    ended_notice = true;
    drawer.reveal(now);
    ESP_LOGI("Face", "Session finished online=%d webrtc_lost=%d", online,
             s.webrtc_lost);
  }
  if (!final || now - ended_at > 6000)
    ended_notice = false;
  was_final = final;
  // A voice request can start tracking while the transcript is open.
  // Return to the face so the camera indicator and off control are visible.
  if (!s.active || !active || tracking::enabled.load())
    full = false;
#ifdef STACKCHAN_HYBRID
  if (hybrid::countdown.read(esp_timer_get_time()/1000).total) full = false;
  if (s.busy && hybrid::local_camera) tracking::enable(false);
#endif
  busy = s.busy;
  if (busy && preview) {
    preview = false;
    lv_label_set_text(badge, "");
  }
  if (muted != s.muted || active != s.active)
    lv_label_set_text(badge, "");
  muted = s.muted;
  update_battery();
  if (active && !s.active) {
    tracking::enable(false);
  }
  chat_active.store(can_react(live, s.standby, s.muted));
  if (!chat_active.load()) {
    model = {};
    pending.store(0);
    listening = {};
    if (armed_nod.exchange(0)) nod_ticket.cancel();
  }
  const bool quiet = (!busy && online) || s.standby;
  if (quiet && (!resting || (tracking::enabled && tracking::locked)))
    rest_start = now;
  resting = quiet;
  active = s.active;
  connecting = !online || (s.busy && !active);
  standby = s.standby;
  tool = s.tool_busy || s.photo_busy;
  const bool delta = active && last_revision != s.transcript_revision && s.transcript_has_text;
  const bool user = delta && s.transcript_speaker == LIVE_SPEAKER_USER;
  if (user) anim.user_words(now);
#ifdef STACKCHAN_HYBRID
  if (!chat_active.load()) hybrid::view.stop();
  else if (user) hybrid::view.user_at = now;
#endif
  const bool output = (delta && !user) || anim.mode == Mode::Speaking;
  static uint32_t last_user = 0;
  if (user) last_user = now;
  if (output && nod_ticket.queued.load()) nod_ticket.cancel();
  if (delayed(model.gesture) && (output || now - last_user > 1300))
    model = {};
  const auto ticket = listening.ticket;
  const auto feedback = listening.update(now, chat_active.load(), user, output);
  if (feedback && !tool && !pending.load()) {
    model.accept(feedback, now);
    if (ticket && gestures_enabled.load()) nod_ticket.signal(ticket, now);
    ++displayed;
    ESP_LOGI("Face", "Silent listening expression=%s", palette[unsigned(model.mood)].name);
  }
  last_revision = s.transcript_revision;
  if (ended_notice && online)
    caption(s.webrtc_lost ?
            (chinese ? "通话断开，点开始重连" : "Disconnected") :
            (chinese ? "通话已结束" : "Session ended"), lv_color_hex(0x94adb8));
  else if (preview)
    caption(chinese ? "轻点退出" : "Tap to exit", lv_color_hex(0x94adb8));
  else if (!active)
    caption(!online ? (chinese ? "正在联网" : "Connecting Wi-Fi...") :
            final || !strcmp(s.status, "Ready - tap Start") ? "" : s.status,
            lv_color_hex(0x94adb8));
  else if (!s.transcript_has_text)
    caption("", lv_color_white());
  const bool available = !covered;
  const int rssi = board::wifi_rssi();
  const bool scanning = board::wifi_scanning();
  const int levels = online ? wifi_levels(rssi) : 0;
  const auto signal = lv_color_hex(scanning ? amber : !online ? 0xff887a :
                                   !levels ? 0x82949b : levels == 1 ? amber : wifi_green);
  const int state = scanning ? 5 : !online ? 4 : levels;
  static int last_state = -1;
  if (state != last_state) {
    last_state = state;
    show(wifi_state, scanning || !online);
    lv_label_set_text(wifi_state, scanning ? LV_SYMBOL_REFRESH : LV_SYMBOL_CLOSE);
    lv_obj_set_style_text_color(wifi_state, signal, 0);
    show(wifi_dot, online && !scanning);
    lv_obj_set_style_bg_color(wifi_dot, signal, 0);
    for (int i = 0; i < 3; ++i) {
      show(wifi_bands[i], online && !scanning);
      lv_obj_set_style_arc_color(wifi_bands[i], i < levels ? signal : lv_color_hex(0x435057), 0);
    }
  }
  char wifi[24] = "--dBm";
  if (scanning)
    strcpy(wifi, busy ? "Queued" : "Scan...");
  else if (!online)
    strcpy(wifi, "Offline");
  else if (levels)
    snprintf(wifi, sizeof(wifi), "%ddBm", rssi);
  if (strcmp(lv_label_get_text(network), wifi)) {
    lv_label_set_text(network, wifi);
    lv_obj_set_style_text_color(network, signal, 0);
  }
  show(touch, available);
#ifdef STACKCHAN_TERMINAL
  show(toggle, available && !full && busy);
#ifdef STACKCHAN_HYBRID
  show(camera_button, available && !full && (live || (!busy && !preview && online)));
  show(tracking_icon, live || tracking::enabled.load());
#else
  show(camera_button, available && !full && live);
  show(tracking_icon, live);
#endif
#else
  show(camera_button, available && !full && !s.photo_busy);
#endif
  const bool actions = gestures_enabled.load();
  if (strcmp(lv_label_get_text(gesture_text), motion_name(actions))) {
    lv_label_set_text(gesture_text, motion_name(actions));
    lv_obj_set_style_text_color(gesture_text,
                               lv_color_hex(actions ? amber : 0x82949b), 0);
  }
  const bool camera = tracking::enabled.load();
  static bool prev_camera, prev_actions, prev_wait;
  const bool waiting = camera && tracking::waiting.load();
  if (camera != prev_camera || actions != prev_actions || waiting != prev_wait) {
    drawer.reveal(now);
    prev_camera = camera;
    prev_actions = actions;
    prev_wait = waiting;
  }
  if (lv_obj_has_state(toggle, LV_STATE_PRESSED) ||
      lv_obj_has_state(camera_button, LV_STATE_PRESSED))
    drawer.reveal(now);
  const int offset = full || covered ? 0 : drawer.offset;
  lv_obj_set_y(toggle, 191 + offset);
  lv_obj_set_y(camera_button, 191 + offset);
  lv_obj_set_height(touch, 181 + std::min(offset, 59));
  lv_obj_set_y(subtitle, drawer.caption_y());
  show(handle, offset == 64);
  const auto eye = eye_icon(camera, tracking::locked.load() && !waiting);
  if (eye != eye_state) {
    eye_state = eye;
    lv_obj_invalidate(tracking_icon);
  }
  const bool details = drawer.details && offset == 64;
  if (details) {
    const char *tracking_name = chinese ?
        (waiting ? "等待中" : !camera ? "追踪关" : eye == EyeIcon::Locked ? "已锁定" : "寻找中") :
        (waiting ? "WAIT" : !camera ? "OFF" : eye == EyeIcon::Locked ? "LOCK" : "FIND");
    char flags[40];
    snprintf(flags, sizeof(flags), "%s %s", tracking_name, motion_name(actions));
    if (strcmp(lv_label_get_text(indicators), flags))
      lv_label_set_text(indicators, flags);
    lv_obj_set_style_text_color(indicators, lv_color_hex(actions ? amber : grey), 0);
  }
  show(badge, details || preview);
  lv_obj_set_width(badge, preview ? 120 : 64);
  lv_obj_set_y(badge, preview ? 2 : 29);
  lv_obj_set_x(badge, preview ? 84 : 4);
  show(indicators, details);
  show(network, details);
  show(charge_text, details);
  const char *hint;
  if (chinese)
    hint = !tracking::available ? "不可用" : !camera ? "追踪关" :
           actions ? "跟随" : "眼神";
  else
    hint = !tracking::available ? "NO CAM" : !camera ? "CAM OFF" :
           actions ? "FOLLOW" : "EYES";
  if (!camera && tracking::failed)
    hint = chinese ? "重试" : "RETRY";
  if (waiting)
    hint = chinese ? "等待中" : "WAIT";
  if (strcmp(lv_label_get_text(camera_text), hint))
    lv_label_set_text(camera_text, hint);
  const auto ink = lv_color_hex(!camera ? 0x82949b : tracking::locked ? live_green : amber);
  if (!lv_color_eq(lv_obj_get_style_text_color(camera_text, LV_PART_MAIN), ink))
    lv_obj_set_style_text_color(camera_text, ink, 0);
  const bool next = available && !full;
  if (next && !visible)
    lv_label_set_text(badge, "");
  visible = next;
  show(panel, visible);
#ifdef STACKCHAN_HYBRID
  if (!visible || (hybrid::view.indicator() && !tracking::enabled.load())) {
    if (hybrid::view.state.load()) hybrid::view.stop();
  }
  const bool watching = hybrid::view.indicator();
  show(view_indicator,watching);
  if (watching) hybrid::view.shown();
#endif
  return visible;
}
} // namespace stackchan::face
