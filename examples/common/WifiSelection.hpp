#pragma once
#include <cstddef>
#include <cstdint>

namespace live_wifi {
struct Roam {
  unsigned weak = 0;
  int64_t next_scan = 0;

  bool due(int rssi, int64_t now, bool manual) {
    if (rssi <= -70 && rssi > -127)
      weak = weak < 3 ? weak + 1 : 3;
    else
      weak = 0;
    if (!manual && (weak < 3 || now < next_scan))
      return false;
    weak = 0;
    next_scan = now + 30000;
    return true;
  }
  static bool better(int current, int candidate, bool manual) {
    return candidate >= current + (manual ? 4 : 10);
  }
};

constexpr size_t MAX_PROFILES = 8;
constexpr uint32_t DHCP_GRACE_MS = 20000;
// Association can complete near the end of a reconnect/scan deadline. Give
// DHCP its own window, including across the 32-bit millisecond wraparound.
inline bool waiting_for_dhcp(uint32_t now, uint32_t associated_at) {
  return associated_at && uint32_t(now - associated_at) < DHCP_GRACE_MS;
}
// Missing APs use -127. Prefer the strongest eligible saved network, with
// configuration order breaking ties. A failed network cannot starve another.
inline int select(const int *rssi, const int64_t *retry_after, size_t count,
                  int64_t now) {
  int best = -1;
  for (size_t i = 0; i < count && i < MAX_PROFILES; ++i)
    if (rssi[i] > -127 && retry_after[i] <= now &&
        (best < 0 || rssi[i] > rssi[best]))
      best = static_cast<int>(i);
  return best;
}
} // namespace live_wifi
