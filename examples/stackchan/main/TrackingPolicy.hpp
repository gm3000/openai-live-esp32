#pragma once
#include <algorithm>
#include <cstdint>
#include <cstddef>
#include <cstdlib>
#include <optional>

namespace stackchan::tracking {
// Cold loading and camera startup have separate peaks. Re-sample after
// constructing the model. These are admission checks, not memory reservations.
struct Memory {
  size_t psram, internal, dma_block;
  bool can_load(size_t largest_psram) const {
    return psram >= 2 * 1024 * 1024 && largest_psram >= 512 * 1024 &&
           internal >= 40 * 1024 && dma_block >= 6 * 1024;
  }
  bool can_stream() const {
    return psram >= 2 * 1024 * 1024 && internal >= 28 * 1024 && dma_block >= 4096;
  }
  bool critical() const { return internal < 12 * 1024 || dma_block < 2048; }
};

// Only the tracking task owns the model. A temporary pause for a tool or
// session change is not a user request to turn off tracking.
template <class Detector> struct ModelCache {
  std::optional<Detector> model;
  std::optional<uint32_t> off_since;
  bool expire(uint32_t now, bool enabled) {
    if (enabled || !model) {
      off_since.reset();
      return false;
    }
    if (!off_since)
      off_since = now;
    if (now - *off_since < 30000)
      return false;
    model.reset();
    off_since.reset();
    return true;
  }
};

// Throttle inference only, leaving capture, cancellation and pose limits intact.
struct AudioPacing {
  uint32_t previous = 0, pressure_at = 0, started_at = 0;
  bool initialized = false, limited = false;

  bool sample(uint32_t now, bool active, uint32_t rebuffers,
              uint32_t minimum_ms = 0) {
    if (!active) {
      *this = {};
      return true;
    }
    if (initialized && rebuffers > previous) {
      pressure_at = now;
      limited = true;
    }
    previous = rebuffers;
    if (limited && now - pressure_at >= 3000)
      limited = false;
    if (limited && minimum_ms < 500) minimum_ms = 500;
    if (initialized && now - started_at < minimum_ms)
      return false;
    initialized = true;
    started_at = now;
    return true;
  }
};

struct Offset {
  int x = 0, y = 0;
  bool moving() const { return x || y; }
};
struct Target {
  Offset eyes, step;
  bool found = false;
};

// QVGA sensor coordinates. The screen faces the viewer: image right is
// screen left, and positive servo yaw is the robot's left.
struct Filter {
  Offset smooth{}, previous{};
  unsigned samples = 0;
  uint32_t last = 0;

  Target update(uint32_t now, int x, int y, bool single) {
    if (!single || x < 0 || x >= 320 || y < 0 || y >= 240) {
      samples = 0;
      return {};
    }
    const Offset next{x - 160, y - 120};
    if (!samples || now - last > 900 || std::abs(next.x - smooth.x) > 65 ||
        std::abs(next.y - smooth.y) > 50) {
      samples = 1;
      smooth = next;
    } else {
      ++samples;
      smooth = {(smooth.x + next.x) / 2, (smooth.y + next.y) / 2};
    }
    // Lead only the display by at most half a sample. Servo decisions
    // below always use measured positions.
    Offset look = next;
    if (samples >= 2 && now - last <= 250) {
      look.x += std::clamp((next.x - previous.x) / 2, -10, 10);
      look.y += std::clamp((next.y - previous.y) / 2, -8, 8);
    }
    previous = next;
    last = now;
    if (samples < 2)
      return {};
    Target t;
    t.found = true;
    t.eyes = {std::clamp(-look.x / 6, -16, 16),
              std::clamp(look.y / 7, -10, 10)};
    if (samples >= 3) {
      if (std::abs(smooth.x) >= 42 && std::abs(next.x) >= 36)
        t.step.x = smooth.x > 0 ? -5 : 5;
      if (std::abs(smooth.y) >= 36 && std::abs(next.y) >= 30)
        t.step.y = smooth.y > 0 ? -4 : 4;
    }
    return t;
  }
};

// A tracking step cannot pull a head outside the tracking range back in.
// All targets are subsequently checked against the stored servo limits.
inline bool bounded_step(double yaw, double pitch, Offset delta, int &y, int &p) {
  if (!(yaw >= -25 && yaw <= 25 && pitch >= 10 && pitch <= 34) ||
      delta.x < -5 || delta.x > 5 || delta.y < -4 || delta.y > 4)
    return false;
  const int cy = int(yaw + (yaw < 0 ? -0.5 : 0.5)), cp = int(pitch + 0.5);
  y = std::clamp(cy + delta.x, -25, 25);
  p = std::clamp(cp + delta.y, 10, 34);
  return std::abs(y - cy) >= 3 || std::abs(p - cp) >= 3;
}
} // namespace stackchan::tracking
