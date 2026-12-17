#pragma once
#include "Emotion.hpp"
#include "MotionPolicy.hpp"

namespace stackchan::face {
enum class Gesture { None, Nod, Shake, Bow, Left, Right, Ponder, Lift, MicroNod, LookBackLeft, LookBackRight, ListenNext };
struct Expression {
  Mood mood = Mood::Calm;
  Gesture gesture = Gesture::None;
  unsigned duration = 0, intensity = 0;
};

inline std::atomic<bool> chat_active{false};
constexpr bool can_react(bool live, bool standby, bool muted) {
  return live && !standby && !muted;
}

inline bool parse_expression(const char *json, Expression &out) {
  if (!json || strlen(json) > 512 || strstr(json, "\\u0000"))
    return false;
  cJSON *root = cJSON_ParseWithOpts(json, nullptr, true);
  const auto *m = cJSON_GetObjectItemCaseSensitive(root, "emotion");
  const auto *g = cJSON_GetObjectItemCaseSensitive(root, "gesture");
  const auto *d = cJSON_GetObjectItemCaseSensitive(root, "duration_ms");
  const auto *i = cJSON_GetObjectItemCaseSensitive(root, "intensity");
  bool ok = cJSON_IsObject(root) && cJSON_GetArraySize(root) == 4 &&
            cJSON_IsString(m) && cJSON_IsString(g) &&
            cJSON_IsNumber(d) && d->valuedouble >= 1000 &&
            d->valuedouble <= 8000 && d->valuedouble == d->valueint &&
            cJSON_IsNumber(i) && i->valuedouble >= 0 && i->valuedouble <= 1;
  Expression request;
  if (ok) {
    unsigned index = 0;
    while (index < mood_count && strcmp(m->valuestring, palette[index].name))
      ++index;
    ok = index < mood_count;
    request.mood = Mood(index);
    request.duration = unsigned(d->valueint);
    request.intensity = unsigned(std::lround(i->valuedouble * 100));
    const std::string_view action(g->valuestring);
    if (action == "bow")
      request.gesture = Gesture::Bow;
    else if (action == "glance_left")
      request.gesture = Gesture::Left;
    else if (action == "glance_right")
      request.gesture = Gesture::Right;
    else if (action == "ponder")
      request.gesture = Gesture::Ponder;
    else if (action == "lift")
      request.gesture = Gesture::Lift;
    else if (action == "nod")
      request.gesture = Gesture::Nod;
    else if (action == "shake")
      request.gesture = Gesture::Shake;
    else if (action == "micro_nod")
      request.gesture = Gesture::MicroNod;
    else if (action == "look_back_left")
      request.gesture = Gesture::LookBackLeft;
    else if (action == "look_back_right")
      request.gesture = Gesture::LookBackRight;
    else if (action == "listen_next")
      request.gesture = Gesture::ListenNext;
    else if (action != "none")
      ok = false;
  }
  cJSON_Delete(root);
  if (ok)
    out = request;
  return ok;
}

// Single-producer mailbox. Keep LVGL calls on the display task.
inline std::atomic<unsigned> pending{0};
inline std::atomic<unsigned> planned{0}, displayed{0}, movements{0};
inline std::atomic<bool> gestures_enabled{false};
enum class Control { Neither, Actions, Tracking };
inline Control control_request(const char *name) {
  if (name && !strcmp(name, "set_actions"))
    return Control::Actions;
  if (name && !strcmp(name, "set_tracking"))
    return Control::Tracking;
  return Control::Neither;
}

inline bool parse_enabled(const char *json, bool &enabled) {
  if (!json || strlen(json) > 512 || strstr(json, "\\u0000"))
    return false;
  cJSON *args = cJSON_ParseWithOpts(json, nullptr, true);
  const auto *value = cJSON_GetObjectItemCaseSensitive(args, "enabled");
  const bool valid = cJSON_IsObject(args) && cJSON_GetArraySize(args) == 1 &&
                     cJSON_IsBool(value);
  if (valid)
    enabled = cJSON_IsTrue(value);
  cJSON_Delete(args);
  return valid;
}

inline unsigned pack(const Expression &e) {
  return (e.duration << 16) | (e.intensity << 8) | (unsigned(e.gesture) << 4) | unsigned(e.mood);
}
struct Override {
  unsigned start = 0, duration = 0, intensity = 0;
  Mood mood = Mood::Calm;
  Gesture gesture = Gesture::None;
  void accept(unsigned value, unsigned now) {
    if (!value)
      return;
    start = now;
    duration = value >> 16;
    intensity = (value >> 8) & 255;
    mood = Mood(value & 15);
    gesture = Gesture((value >> 4) & 15);
  }
  bool valid(unsigned now) const { return now - start < duration; }
};

// Raw servo units, relative to measured feedback. Never clamp an unsafe
// starting position into the valid area or implicitly home a resting head.
struct Point { int yaw, pitch; };
struct Path {
  Point points[3]{};
  unsigned count = 0;
};
constexpr bool is_nod(Gesture g) {
  return g == Gesture::Nod || g == Gesture::MicroNod;
}
// Directional feedback matters even when the entire nod fits inside the
// generic 16-tick arrival tolerance. One tick is 0.3125 degrees.
inline bool nod_complete(int origin, int bottom, int raised, int released) {
  return origin - bottom >= 5 && raised - bottom >= 5 &&
         std::abs(raised - origin) <= 8 && std::abs(released - origin) <= 4 &&
         released - bottom >= 4;
}
inline Path gesture_path(Gesture g, Point start, int y0, int p0,
                         const int *low, const int *high, unsigned strength = 100,
                         bool compensate_nod = false) {
  Path path;
  const auto inside = [&](Point p) {
    return p.yaw >= raw(YAW_MIN, y0) && p.yaw <= raw(YAW_MAX, y0) &&
           p.pitch >= raw(PITCH_MIN, p0) && p.pitch <= raw(PITCH_MAX, p0) &&
           p.yaw >= low[0] && p.yaw <= high[0] &&
           p.pitch >= low[1] && p.pitch <= high[1];
  };
  if (g == Gesture::None || g == Gesture::ListenNext || !strength || strength > 100 || !inside(start))
    return {};
  const int y = start.yaw, p = start.pitch;
  const auto amplitude = [strength](int max) {
    return 8 + int((max - 8) * strength + 50) / 100;
  };
  if (g == Gesture::Shake) {
    const int step = amplitude(19);
    path.points[path.count++] = {y + step, p};
    path.points[path.count++] = {y - step, p};
  } else if (g == Gesture::Left || g == Gesture::Right) {
    path.points[path.count++] = {y + (g == Gesture::Left ? 1 : -1) * amplitude(22), p};
  } else if (g == Gesture::LookBackLeft || g == Gesture::LookBackRight) {
    const int step = (g == Gesture::LookBackLeft ? 1 : -1) * amplitude(20);
    path.points[path.count++] = {y + step, p};
    path.points[path.count++] = {y + step/2, p + amplitude(12)};
  } else if (g == Gesture::Ponder) {
    path.points[path.count++] = {y + amplitude(16), p + amplitude(10)};
  } else if (g == Gesture::Lift) {
    path.points[path.count++] = {y, p + amplitude(15)};
  } else {
    const int down = std::min(amplitude(g == Gesture::Bow ? 16 : g == Gesture::MicroNod ? 9 : 13),
                              p - std::max(low[1], raw(PITCH_MIN, p0)));
    if (down < 8)
      return {};
    path.points[path.count++] = {y, p - down};
    if (compensate_nod && is_nod(g)) {
      // Measured upward lag was six ticks. Leave room for the lift or
      // reject the whole path before torque is enabled.
      path.points[path.count++] = {y, p + 6};
    }
  }
  path.points[path.count++] = start;
  for (unsigned n = 0; n < path.count; ++n)
    if (!inside(path.points[n]))
      return {};
  return path;
}
// Never shorten the existing speed-limited smoothstep segments.
inline unsigned gesture_duration(int dyaw, int dpitch, unsigned strength, unsigned hold_ms) {
  const unsigned slowdown = (100 - std::min(100u, strength)) * 2 +
                            std::min(120u, hold_ms / 60);
  return duration_ms(dyaw, dpitch) + slowdown;
}
struct Cooldown {
  int64_t next_us = 0;
  unsigned remaining_seconds(int64_t now) const {
    return now < next_us ? unsigned((next_us - now + 999999) / 1000000) : 0;
  }
  bool reserve(int64_t now) {
    if (now < next_us)
      return false;
    next_us = now + 8000000;
    return true;
  }
};
} // namespace stackchan::face
