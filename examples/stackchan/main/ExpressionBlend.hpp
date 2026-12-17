// SPDX-License-Identifier: Apache-2.0
#pragma once
#include "ExpressionTool.hpp"

namespace stackchan::face {
struct EyeTarget { int x, y; };
constexpr EyeTarget direct(Gaze gaze, EyeTarget natural, EyeTarget focus) {
  switch (gaze) {
  case Gaze::Focus: return focus;
  case Gaze::Center: return {};
  case Gaze::Left: return {16, 0};
  case Gaze::Right: return {-16, 0};
  case Gaze::UpLeft: return {14, -10};
  case Gaze::UpRight: return {-14, -10};
  case Gaze::Down: return {0, 10};
  default: return natural;
  }
}

// User transcript timing gates a single preselected cue, never its content.
struct Listening {
  unsigned value = 0, ticket = 0;
  uint32_t armed = 0, first = 0, last = 0;
  bool hearing = false;

  void queue(unsigned packed, uint32_t now, unsigned id = 0) {
    *this = {};
    const auto g = Gesture((packed >> 4) & 15);
    if (!delayed(g)) return;
    if (g == Gesture::ListenNod) ticket = id;
    value = packed;
    armed = now;
  }
  unsigned update(uint32_t now, bool live, bool user_delta, bool output) {
    if (!value) return 0;
    if (!live || now-armed >= 25000 || (hearing && (output || now-last > 1300))) {
      *this = {};
      return 0;
    }
    if (!user_delta || output) return 0;
    if (!hearing) first = now;
    hearing = true;
    last = now;
    if (now-first < (ticket ? 1500u : 650u)) return 0;
    const unsigned face = value;
    *this = {};
    return face;
  }
};

// LVGL task only. The previous shape recedes before changing discrete features.
struct Blend {
  Mood mood = Mood::Calm;
  unsigned amount = 0;
  uint32_t updated = 0;

  void step(uint32_t now, Mood target, unsigned intensity, bool live) {
    if (!live) {
      *this = {};
      updated = now;
      return;
    }
    const unsigned dt = std::min<uint32_t>(66, now - updated);
    updated = now;
    const unsigned goal = target == mood ? std::min(intensity, 100u) : 0;
    if (goal > amount)
      amount += std::min(goal - amount, (dt + 1) / 2);
    else
      amount -= std::min(amount - goal, (dt + 3) / 4);
    if (!amount) mood = target;
  }

  static int mix(int rest, int goal, unsigned amount) {
    return rest + (goal - rest) * int(amount) / 100;
  }
};

// Speech controls the mouth only. Keep a readable arc even for a gentle smile.
struct SmileEyes {
  int half_angle;
  int stroke;
  int opacity;
};

constexpr SmileEyes smile_eyes(Mood mood, unsigned intensity, int openness) {
  if ((mood != Mood::Happy && mood != Mood::Laugh) || !intensity || openness <= 36)
    return {};
  const int level = int(std::min(100u, intensity));
  return {34 + level * 24 / 100, 5 + level * 3 / 100, std::min(255, level * 12)};
}

inline int lead(Gesture g, unsigned elapsed, unsigned intensity) {
  if (elapsed >= 600) return 0;
  int direction = 0;
  if (g == Gesture::Left || g == Gesture::LookBackLeft || g == Gesture::Ponder)
    direction = 1;
  if (g == Gesture::Right || g == Gesture::LookBackRight) direction = -1;
  return direction * int(std::min(300u,600-elapsed)*intensity/2500);
}
} // namespace stackchan::face
