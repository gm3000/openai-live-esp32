#pragma once
#include "FaceAnimation.hpp"
#include "lvgl.h"

namespace stackchan::face {
constexpr unsigned live_green = 0x00f58a;
constexpr unsigned amber = 0xff9500;
constexpr unsigned grey = 0xadc1cc;

constexpr unsigned agent_color(AgentIcon state) {
  switch (state) {
  case AgentIcon::Ready: return grey;
  case AgentIcon::Connecting: return amber;
  case AgentIcon::Lost: return 0xff887a;
  default: return live_green;
  }
}

// All drawing uses coordinates relative to the centre of a 28 px icon.
struct StatusPen {
  lv_layer_t *layer;
  int x, y;
  lv_color_t ink;

  void line(int x1, int y1, int x2, int y2, int width = 2) const {
    lv_draw_line_dsc_t d;
    lv_draw_line_dsc_init(&d);
    d.p1.x = x + x1;
    d.p1.y = y + y1;
    d.p2.x = x + x2;
    d.p2.y = y + y2;
    d.width = width;
    d.round_start = d.round_end = true;
    d.color = ink;
    lv_draw_line(layer, &d);
  }
  void arc(int radius, int start, int end, int dy = 0, int width = 2) const {
    lv_draw_arc_dsc_t d;
    lv_draw_arc_dsc_init(&d);
    d.center = {x, y + dy};
    d.radius = radius;
    d.width = width;
    d.start_angle = start;
    d.end_angle = end;
    d.rounded = end - start < 360;
    d.color = ink;
    lv_draw_arc(layer, &d);
  }
  void dot(int dx, int radius, unsigned brightness = 255) const {
    lv_draw_rect_dsc_t d;
    lv_draw_rect_dsc_init(&d);
    d.radius = LV_RADIUS_CIRCLE;
    d.bg_color = lv_color_mix(ink, lv_color_black(), brightness);
    d.bg_opa = LV_OPA_COVER;
    lv_area_t area{x + dx - radius, y - radius, x + dx + radius - 1, y + radius - 1};
    lv_draw_rect(layer, &d, &area);
  }

  void eye(EyeIcon state) const {
    if (state == EyeIcon::Closed) {
      arc(14, 42, 138, -10);
      line(-7, 1, -9, 4);
      line(0, 3, 0, 6);
      line(7, 1, 9, 4);
    } else {
      arc(14, 214, 326, 6);
      arc(14, 34, 146, -6);
      dot(0, state == EyeIcon::Locked ? 4 : 2);
    }
  }

  void agent(AgentIcon state, uint32_t time) {
    switch (state) {
    case AgentIcon::Ready:
      arc(11, 0, 360);
      line(-5, 0, -1, 4);
      line(-1, 4, 5, -4);
      break;
    case AgentIcon::Connecting: {
      const int angle = (time % 1400) * 360 / 1400;
      arc(11, angle, (angle + 270) % 360, 0, 3);
      break;
    }
    case AgentIcon::Live: {
      const auto pulse = live_pulse(time);
      dot(0, 4);
      ink = lv_color_mix(ink, lv_color_black(), pulse.brightness);
      arc(pulse.diameter / 2, 0, 360, 0, 3);
      break;
    }
    case AgentIcon::Listening:
    case AgentIcon::Muted:
      arc(5, 180, 360, -7);
      line(-4, -7, -4, -1);
      line(4, -7, 4, -1);
      arc(5, 0, 180, -1);
      arc(9, 0, 180, -1);
      line(0, 7, 0, 11);
      line(-4, 11, 4, 11);
      if (state == AgentIcon::Muted) {
        ink = lv_color_black();
        line(-10, -10, 10, 10, 5);
        ink = lv_color_hex(live_green);
        line(-10, -10, 10, 10);
      }
      break;
    case AgentIcon::Thinking:
      for (unsigned i = 0; i < 3; ++i)
        dot(int(i) * 8 - 8, 3, (time / 220) % 3 == i ? 255 : 100);
      break;
    case AgentIcon::Speaking:
      line(-10, -3, -10, 3, 3);
      line(-9, -3, -6, -3);
      line(-9, 3, -6, 3);
      line(-6, -3, 0, -8);
      line(-6, 3, 0, 8);
      line(0, -8, 0, 8);
      arc(7, 320, 40);
      arc(12, 320, 40);
      break;
    case AgentIcon::Lost:
      arc(11, 0, 360);
      line(-4, -4, 4, 4);
      line(-4, 4, 4, -4);
      break;
    }
  }
};
} // namespace stackchan::face
