// SPDX-License-Identifier: Apache-2.0
#pragma once
#include "Countdown.hpp"
#include "StatusIcons.hpp"

namespace stackchan::face {
inline void draw_countdown(lv_event_t *event, const lv_area_t &a,
                           hybrid::Countdown::Display state, bool flashing) {
  auto *layer = lv_event_get_layer(event);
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
}
