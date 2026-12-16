#include "WifiSelection.hpp"
#include <cassert>
#include <cstdio>

int main() {
  live_wifi::Roam roam;
  assert(!roam.due(-75, 0, false));
  assert(!roam.due(-78, 2000, false));
  assert(!roam.due(-52, 4000, false));
  assert(!roam.due(-71, 6000, false));
  assert(!roam.due(-72, 8000, false));
  assert(roam.due(-74, 10000, false));
  assert(!roam.due(-77, 12000, false));
  assert(!roam.due(-77, 14000, false));
  assert(!roam.due(-77, 16000, false));
  assert(roam.due(-73, 40000, false));
  assert(roam.due(-57, 41000, true));
  assert(!roam.better(-70, -61, false));
  assert(roam.better(-70, -60, false));
  assert(!roam.better(-70, -67, true));
  assert(roam.better(-70, -66, true));
  // A connection arriving just before the old scan deadline must receive a
  // full DHCP window; expiry still allows recovery from a stalled DHCP server.
  assert(!live_wifi::waiting_for_dhcp(30000, 0));
  assert(live_wifi::waiting_for_dhcp(30000, 29000));
  assert(live_wifi::waiting_for_dhcp(48999, 29000));
  assert(!live_wifi::waiting_for_dhcp(49000, 29000));
  assert(live_wifi::waiting_for_dhcp(1000, UINT32_MAX - 1000));
  assert(!live_wifi::waiting_for_dhcp(20000, UINT32_MAX - 1000));
  int rssi[] = {-60, -30, -127};
  int64_t retry[] = {0, 0, 0};
  assert(live_wifi::select(rssi, retry, 3, 0) == 1);
  // An authentication/DHCP failure on the strongest AP must allow fallback.
  retry[1] = 30000;
  assert(live_wifi::select(rssi, retry, 3, 15000) == 0);
  rssi[0] = -127;
  assert(live_wifi::select(rssi, retry, 3, 15000) == -1);
  // A temporarily failed network becomes eligible after the bounded backoff.
  assert(live_wifi::select(rssi, retry, 3, 30000) == 1);
  rssi[2] = -20;
  assert(live_wifi::select(rssi, retry, 3, 30000) == 2);
  rssi[0] = rssi[1] = rssi[2] = -127;
  assert(live_wifi::select(rssi, retry, 3, 30000) == -1);
  assert(live_wifi::select(rssi, retry, 0, 30000) == -1);
  puts("Wi-Fi selection and recovery passed");
}
