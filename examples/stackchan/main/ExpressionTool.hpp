#pragma once
#include "Emotion.hpp"
#include "MotionPolicy.hpp"
#ifdef STACKCHAN_ALPHA
#include "ActionPermission.hpp"
#include "Behaviors.hpp"
#endif

namespace stackchan::face {
enum class Gesture { None, Nod, Shake, Bow, Left, Right, Ponder, Lift, MicroNod, LookBackLeft, LookBackRight, ListenNext, ListenNod
#ifdef STACKCHAN_ALPHA
, Sequence
#endif
};
constexpr bool delayed(Gesture g) {
  return g == Gesture::ListenNext || g == Gesture::ListenNod;
}
enum class Gaze { Auto, Focus, Center, Left, Right, UpLeft, UpRight, Down };
constexpr unsigned tails[] = {0, 15, 30, 60};
struct Expression {
  Mood mood = Mood::Calm;
  Gesture gesture = Gesture::None;
  unsigned duration = 0, intensity = 0;
  Gaze gaze = Gaze::Auto, next_gaze = Gaze::Auto;
  Mood next = Mood::Calm;
  unsigned tail = 0;
#ifdef STACKCHAN_ALPHA
  unsigned slot = behavior::slots;
#endif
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
  const int fields = cJSON_GetArraySize(root);
  bool extended = false;
#ifdef STACKCHAN_HYBRID
  extended = fields == 8;
#endif
  bool ok = cJSON_IsObject(root) && (fields == 4 || extended) &&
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
    else if (extended && action == "listen_nod")
      request.gesture = Gesture::ListenNod;
#ifdef STACKCHAN_ALPHA
    else if (extended && behavior::index(action)<behavior::slots) {
      request.slot=behavior::index(action);
      request.gesture=Gesture::Sequence;
    }
#endif
    else if (action != "none")
      ok = false;
  }
  request.next = request.mood;
  if (ok && extended) {
    auto parse_gaze = [&](const char *key, Gaze &target) {
      const auto *v = cJSON_GetObjectItemCaseSensitive(root, key);
      if (!cJSON_IsString(v)) return false;
      constexpr const char *names[] = {"auto","focus","center","left","right","up_left","up_right","down"};
      for (unsigned n = 0; n < 8; ++n)
        if (!strcmp(v->valuestring, names[n])) { target = Gaze(n); return true; }
      return false;
    };
    const auto *next = cJSON_GetObjectItemCaseSensitive(root, "then_emotion");
    const auto *carry = cJSON_GetObjectItemCaseSensitive(root, "carry_s");
    unsigned n = 0, t = 0;
    if (cJSON_IsString(next))
      while (n < mood_count && strcmp(next->valuestring, palette[n].name)) ++n;
    if (cJSON_IsNumber(carry))
      while (t < 4 && carry->valuedouble != tails[t]) ++t;
    ok = cJSON_IsString(next) && n < mood_count && cJSON_IsNumber(carry) && t < 4 &&
         parse_gaze("gaze", request.gaze) && parse_gaze("then_gaze", request.next_gaze);
    if (ok) {
      request.next = Mood(n);
      request.tail = delayed(request.gesture) ? 0 : t;
    }
  }
  cJSON_Delete(root);
  if (ok)
    out = request;
  return ok;
}

// Single-producer mailbox. Keep LVGL calls on the display task.
inline std::atomic<unsigned> pending{0};
inline std::atomic<unsigned> planned{0}, displayed{0}, movements{0};
#ifdef STACKCHAN_ALPHA
inline alpha_motion::ActionPermission gestures_enabled;
#else
inline std::atomic<bool> gestures_enabled{false};
#endif
// A scheduled nod must have uninterrupted permission from planning to execution.
// The GUI signals a worker; it never operates a servo.
struct NodTicket {
  std::atomic<unsigned> generation{0}, queued{0}, issued{0};
  void cancel() { ++generation; queued = 0; }
  unsigned arm(bool enabled) {
    const unsigned id = generation.fetch_add(1) + 1;
    queued = 0;
    return enabled ? id : 0;
  }
  void signal(unsigned id, unsigned now) {
    if (!id || generation.load() != id) return;
    issued = now;
    queued = id;
  }
  unsigned take(unsigned now) {
    const unsigned id = queued.exchange(0);
    return generation.load() == id && now - issued.load() < 500 ? id : 0;
  }
};
inline NodTicket nod_ticket;
inline std::atomic<unsigned> armed_nod{0};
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
#ifdef STACKCHAN_HYBRID
  // One atomic word: mood 4, gesture 4, strength 7, quarter seconds minus one 5,
  // gaze 3, second mood 4, second gaze 3, fade preset 2.
  return unsigned(e.mood) | (unsigned(e.gesture) << 4) | (e.intensity << 8) |
         (((e.duration + 125) / 250 - 1) << 15) | (unsigned(e.gaze) << 20) |
         (unsigned(e.next) << 23) | (unsigned(e.next_gaze) << 27) | (e.tail << 30);
#else
  return (e.duration << 16) | (e.intensity << 8) | (unsigned(e.gesture) << 4) | unsigned(e.mood);
#endif
}
struct Override {
  Gaze gaze = Gaze::Auto, next_gaze = Gaze::Auto;
  Mood next = Mood::Calm;
  unsigned fade = 0;
  unsigned start = 0, duration = 0, intensity = 0;
  Mood mood = Mood::Calm;
  Gesture gesture = Gesture::None;
  void accept(unsigned value, unsigned now) {
    if (!value)
      return;
    start = now;
#ifdef STACKCHAN_HYBRID
    duration = (((value >> 15) & 31) + 1) * 250;
    intensity = (value >> 8) & 127;
    gaze = Gaze((value >> 20) & 7);
    next = Mood((value >> 23) & 15);
    next_gaze = Gaze((value >> 27) & 7);
    fade = tails[value >> 30] * 1000;
#else
    duration = value >> 16;
    intensity = (value >> 8) & 255;
    next = Mood(value & 15);
#endif
    mood = Mood(value & 15);
    gesture = Gesture((value >> 4) & 15);
  }
  bool valid(unsigned now) const { return now - start < duration + fade; }
#ifdef STACKCHAN_MOON13
  Mood phase(unsigned now) const { return sc_second(now-start,duration) ? next : mood; }
#else
  Mood phase(unsigned now) const { return now - start < duration / 2 ? mood : next; }
#endif
  Gaze direction(unsigned now) const {
    if (now - start >= duration) return Gaze::Auto;
    return now - start < duration / 2 ? gaze : next_gaze;
  }
  unsigned strength(unsigned now) const {
    const unsigned elapsed = now - start;
#ifdef STACKCHAN_MOON13
    return valid(now) ? sc_strength(elapsed,duration,fade,intensity) : 0;
#else
    if (elapsed < duration) return intensity;
    if (!valid(now) || !fade) return 0;
    return std::min(30u, intensity / 2) * (duration + fade - elapsed) / fade;
#endif
  }
};

// Raw servo units, relative to measured feedback. Never clamp an unsafe
// starting position into the valid area or implicitly home a resting head.
struct Point { int yaw, pitch; };
struct Path {
#ifdef STACKCHAN_ALPHA
  Point points[5]{};
  unsigned hold[5]{}, delay{};
#else
  Point points[3]{};
#endif
  unsigned count = 0;
};
#ifdef STACKCHAN_ALPHA
// Fit all beats together, retaining direction and the measured centre.
// Never recover an out-of-range pose implicitly.
inline Path sequence_path(unsigned slot, Point start, int y0, int p0,
                          const int *low, const int *high, unsigned strength) {
  if (slot>=behavior::slots || !strength || strength>100) return {};
  const auto &s=behavior::library.scores[slot];
  if (!s.count || s.count>4) return {};
  const int yl=std::max(low[0],raw(YAW_MIN,y0)), yh=std::min(high[0],raw(YAW_MAX,y0));
  const int pl=std::max(low[1],raw(PITCH_MIN,p0)), ph=std::min(high[1],raw(PITCH_MAX,p0));
  if (start.yaw<yl || start.yaw>yh || start.pitch<pl || start.pitch>ph) return {};
  int scale=int(strength)*s.gain;
  auto fit=[&](int delta,int lower,int upper) {
    if (delta) scale=std::min(scale,10000*(delta>0 ? upper : lower)/std::abs(delta));
  };
  for (unsigned i=0;i<s.count;++i) {
    fit(s.frames[i].yaw,start.yaw-yl,yh-start.yaw);
    fit(s.frames[i].pitch,start.pitch-pl,ph-start.pitch);
  }
  Path path;
  path.delay=s.delay;
  const auto scaled=[scale](int v){return int(std::lround(v*scale/10000.0));};
  int travel=0;
  for (unsigned i=0;i<s.count;++i) {
    const auto b=s.frames[i];
    int y=scaled(b.yaw),p=scaled(b.pitch);
    travel=std::max({travel,std::abs(y),std::abs(p)});
    path.hold[i]=b.hold;
    path.points[path.count++]={start.yaw+y,start.pitch+p};
  }
  if (travel<8) return {};
  path.points[path.count++]=start;
  return path;
}
#endif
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
#ifdef STACKCHAN_ALPHA
// The generic position tolerance can exceed a small shake's entire excursion.
// Require measured motion to both sides and back towards the original centre.
inline bool shake_complete(int origin, int left, int right, int returned) {
  return left - origin >= 3 && origin - right >= 3 &&
         returned - right >= 3 && std::abs(returned - origin) <= 8;
}
#endif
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
  if (unsigned(g)>unsigned(Gesture::ListenNod) || g == Gesture::None || delayed(g) || !strength || strength > 100 || !inside(start))
    return {};
  const int y = start.yaw, p = start.pitch;
  const auto amplitude = [strength](int max) {
    return 8 + int((max - 8) * strength + 50) / 100;
  };
  if (g == Gesture::Shake) {
#ifdef STACKCHAN_ALPHA
    // Preserve the measured centre and the minimum intentional excursion.
    // The starting pose has already passed both axes' travel checks.
    const int left = std::min(high[0], raw(YAW_MAX, y0)) - y;
    const int right = y - std::max(low[0], raw(YAW_MIN, y0));
    const int step = std::min({amplitude(19), left, right});
    if (step < 8)
      return {};
#else
    const int step = amplitude(19);
#endif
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
