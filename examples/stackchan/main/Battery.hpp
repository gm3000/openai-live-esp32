#pragma once
#include <cstdint>

namespace stackchan {
struct Battery {
  int percent = -1;
  bool charging = false;
};

constexpr Battery decode_battery(uint8_t status, uint8_t current, uint8_t level) {
  if (!(status & 0x08) || status == 0xff || level > 100)
    return {};
  return {level, (current & 0x60) == 0x20};
}

// Called on the main task, outside the LVGL lock.
void battery_poll();
Battery battery();
} // namespace stackchan
