// SPDX-License-Identifier: Apache-2.0
#pragma once
#include "FaceAnimation.hpp"
#include "ExpressionBlend.hpp"
#include "esp_log.h"
#include "lvgl.h"

namespace stackchan::face {
struct FaceDrawing {
  static constexpr unsigned warm_white = 0xffe5ca;
  static constexpr int cheek_opacity = 220;
  lv_obj_t *panel, *eyes[2], *cheeks[2], *mouth, *tongue, *smile, *dots[3];
  lv_obj_t *arches[2], *tear, *mark, *round_lip;
  Mood shown = Mood::Calm;
  unsigned last_strength = 100;
  SmileEyes previous_arch{};
  bool spoke = false;

  static void show(lv_obj_t *obj, bool on) { lv_obj_set_flag(obj, LV_OBJ_FLAG_HIDDEN, !on); }
static lv_obj_t *box(lv_obj_t *parent, int w, int h, unsigned color, bool opaque = true) {
  auto *obj = lv_obj_create(parent);
  lv_obj_remove_style_all(obj);
  lv_obj_remove_flag(obj, LV_OBJ_FLAG_SCROLLABLE);
  lv_obj_remove_flag(obj, LV_OBJ_FLAG_CLICKABLE);
  lv_obj_set_size(obj, w, h);
  if (opaque) {
    lv_obj_set_style_bg_color(obj, lv_color_hex(color), 0);
    lv_obj_set_style_bg_opa(obj, LV_OPA_COVER, 0);
    lv_obj_set_style_radius(obj, LV_RADIUS_CIRCLE, 0);
  }
  return obj;
}
lv_obj_t *arc(int size, int width, int start, int end) {
  auto *obj = lv_arc_create(panel);
  lv_obj_remove_style_all(obj);
  lv_obj_remove_flag(obj, LV_OBJ_FLAG_CLICKABLE);
  lv_obj_set_size(obj, size, size);
  lv_arc_set_bg_angles(obj, start, end);
  lv_obj_set_style_arc_width(obj, width, LV_PART_MAIN);
  lv_obj_set_style_arc_rounded(obj, true, LV_PART_MAIN);
  lv_obj_set_style_arc_color(obj, lv_color_hex(warm_white), LV_PART_MAIN);
  lv_obj_set_style_arc_opa(obj, LV_OPA_TRANSP, LV_PART_INDICATOR);
  return obj;
}

  void init(lv_obj_t *parent, const lv_font_t *font) {
  panel = parent;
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
  lv_obj_set_style_text_font(mark, font, 0);
  lv_obj_set_pos(mark, 265, 27);
  lv_label_set_text(mark, "");
  }
  void group(lv_obj_t *features) {
  for (auto *part : {eyes[0],eyes[1],cheeks[0],cheeks[1],dots[0],dots[1],dots[2],
                     mouth,smile,arches[0],arches[1],tear,round_lip,mark})
    lv_obj_set_parent(part,features);
  }
  bool draw(const Animation &anim, Mood mood, unsigned strength, uint32_t now,
            int dx, int dy, Gaze direction, int extra, bool connecting, bool standby, bool preview) {
  const auto mix = [strength](int rest, int goal) { return Blend::mix(rest, goal, strength); };
  const bool thinking = mood == Mood::Thinking || connecting;
  const bool joy = mood == Mood::Happy || mood == Mood::Laugh;
  const bool shy = mood == Mood::Shy, sad = mood == Mood::Sad;
  const bool curious = mood == Mood::Curious, confused = mood == Mood::Confused;
  const bool asleep = mood == Mood::Sleep, sleepy = mood == Mood::Sleepy;
  const bool surprise = mood == Mood::Surprise;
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
  lv_obj_set_y(mark, 27 + extra);
  const int bob = extra + int(std::lround(2 * std::sin((now % 4200) * 0.001496)));
  const int lift = direction == Gaze::Auto ? mix(dy, thinking ? -8 : shy || sad ? 6 : dy) : dy;
  const auto arch = smile_eyes(mood, strength, anim.openness);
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
  return changed;
  }
};
} // namespace stackchan::face
