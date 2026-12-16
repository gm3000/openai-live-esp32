#pragma once
#include <algorithm>
#include <atomic>
#include <cstddef>
#include <cstdint>

namespace stackchan::face {
constexpr int wifi_levels(int rssi) {
  return rssi <= -127 ? 0 : rssi <= -70 ? 1 : rssi <= -60 ? 2 : 3;
}
constexpr int battery_pixels(int percent) {
  return percent <= 0 ? 0 : std::clamp((20 * percent + 50) / 100, 1, 20);
}
constexpr bool show_live_icon(bool network_session, bool peer, bool active, bool lost) {
  return network_session && peer && active && !lost;
}

struct LivePulse {
  int diameter;
  uint8_t brightness;
  constexpr int x() const { return 22 - diameter / 2; }
  constexpr int y() const { return 16 - diameter / 2; }
};

// Two seconds to contract and dim, two seconds to expand and brighten.
constexpr LivePulse live_pulse(uint32_t elapsed_ms) {
  const unsigned phase = elapsed_ms % 4000;
  const unsigned t = std::min(phase, 4000u - phase) / 10;
  const unsigned smooth = t * t * (600 - 2 * t); // 0..200^3
  return {26 - 2 * int((4 * smooth + 4000000) / 8000000),
          uint8_t(255 - (200 * smooth + 4000000) / 8000000)};
}

struct Drawer {
  uint32_t last = 0;
  bool open = false, details = false;
  int offset = 64;
  void reveal(uint32_t now) {
    details = false;
    open = true;
    last = now;
  }
  void pull_down(uint32_t now) {
    open = false;
    details = true;
    last = now;
  }
  void tick(uint32_t now, bool pressed) {
    if ((open || details) && pressed)
      last = now;
    if (now - last >= 5000)
      open = details = false;
    offset = std::clamp(offset + (open ? -10 : 8), 0, 64);
  }
  int caption_y() const { return 151 + offset * 59 / 64; }
};
// One writer (speaker), one reader (LVGL). No audio buffers cross tasks.
class Envelope {
  std::atomic<unsigned> peak{0};

public:
  void push(const int16_t *pcm, size_t n) {
    unsigned sum = 0;
    for (size_t i = 0; i < n; ++i) {
      const int v = pcm[i];
      sum += unsigned(v < 0 ? -v : v);
    }
    const unsigned level = n ? unsigned(sum / n) : 0;
    unsigned seen = peak.load(std::memory_order_relaxed);
    if (level > seen)
      peak.store(level, std::memory_order_relaxed);
  }
  unsigned take() { return peak.exchange(0, std::memory_order_relaxed); }
};
inline Envelope speaker;

enum class Mode { Idle, Connecting, Standby, Listening, Thinking, Speaking };

enum class AgentIcon { Ready, Connecting, Live, Listening, Thinking, Speaking, Muted, Lost };
enum class EyeIcon { Closed, Searching, Locked };

constexpr EyeIcon eye_icon(bool enabled, bool locked) {
  return !enabled ? EyeIcon::Closed : locked ? EyeIcon::Locked : EyeIcon::Searching;
}

constexpr AgentIcon agent_icon(bool live, bool starting, bool lost, bool muted,
                               Mode mode, uint32_t elapsed) {
  if (lost)
    return AgentIcon::Lost;
  if (!live)
    return starting ? AgentIcon::Connecting : AgentIcon::Ready;
  if (muted)
    return AgentIcon::Muted;
  if (mode == Mode::Speaking)
    return AgentIcon::Speaking;
  if (mode == Mode::Thinking)
    return AgentIcon::Thinking;
  if (mode == Mode::Standby || elapsed < 4000)
    return AgentIcon::Live;
  return AgentIcon::Listening;
}

constexpr bool in_stop_target(int x, int y) {
  return x >= 0 && x < 40 && y >= 0 && y < 34;
}

struct Animation {
  uint32_t blink_at = 1500, glance_at = 900, smile_until = 0;
  uint32_t voice_until = 0, think_from = 0, think_until = 0;
  int mouth = 0, gaze = 0, target = 0, lift = 0, openness = 100;
  bool second = false;
  Mode mode = Mode::Idle;

  void react(uint32_t now) {
    blink_at = now;
    smile_until = now + 950;
  }
  void user_words(uint32_t now) {
    think_from = now + 550;
    think_until = now + 3700;
  }
  void tick(uint32_t now, unsigned amplitude, bool active, bool connecting,
            bool standby, bool tool, uint32_t random) {
    if (!active || standby) {
      mouth = 0;
      voice_until = think_until = 0;
    } else {
      const int level = amplitude <= 40 ? 0 : std::min(24, 3 + int(amplitude / 55));
      if (level) {
        voice_until = now + 160;
        think_until = 0;
      }
      mouth = level >= mouth ? level : std::max(level, mouth * 2 / 3);
    }
    mode = !active ? (connecting ? Mode::Connecting : Mode::Idle)
           : standby ? Mode::Standby
           : now < voice_until ? Mode::Speaking
           : tool || (now >= think_from && now < think_until) ? Mode::Thinking
           : Mode::Listening;
    if (now >= blink_at) {
      const auto elapsed = now - blink_at;
      if (elapsed < 200)
        openness = elapsed < 90 ? 100 - int(elapsed * 100 / 90)
                                 : int((elapsed - 90) * 100 / 110);
      else {
        openness = 100;
        second = !second && (random % 7 == 0);
        blink_at = now + (second ? 105 : 2500 + random % 3501);
      }
    }
    if (now >= glance_at) {
      target = int(random % 19) - 9;
      glance_at = now + 1100 + random % 2300;
    }
    const bool thinking = mode == Mode::Thinking || mode == Mode::Connecting;
    const int x = thinking ? 8 : active && !standby ? 0 : target;
    gaze += std::clamp(x - gaze, -2, 2);
    lift += std::clamp((thinking ? -8 : 0) - lift, -2, 2);
  }
};
} // namespace stackchan::face
