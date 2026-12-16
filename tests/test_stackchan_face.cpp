#include "Battery.hpp"
#include "FaceAnimation.hpp"
#include <cassert>
using namespace stackchan::face;

int main() {
  assert(show_live_icon(true, true, true, false));
  assert(!show_live_icon(false, false, false, false));
  assert(!show_live_icon(false, true, true, false));
  assert(!show_live_icon(true, false, false, false));
  assert(!show_live_icon(true, true, false, false));
  assert(!show_live_icon(true, false, true, false));
  assert(!show_live_icon(true, true, true, true));
  assert(!show_live_icon(false, false, false, true));
  assert(in_stop_target(22, 16) && in_stop_target(39, 33));
  assert(!in_stop_target(40, 16) && !in_stop_target(56, 16));
  assert(!in_stop_target(22, 34));
  assert(eye_icon(false, true) == EyeIcon::Closed);
  assert(eye_icon(true, false) == EyeIcon::Searching);
  assert(eye_icon(true, true) == EyeIcon::Locked);
  assert(agent_icon(false, false, false, false, Mode::Idle, 0) == AgentIcon::Ready);
  assert(agent_icon(false, true, false, false, Mode::Connecting, 0) == AgentIcon::Connecting);
  assert(agent_icon(true, false, false, false, Mode::Listening, 3999) == AgentIcon::Live);
  assert(agent_icon(true, false, false, false, Mode::Listening, 4000) == AgentIcon::Listening);
  assert(agent_icon(true, false, false, false, Mode::Speaking, 100) == AgentIcon::Speaking);
  assert(agent_icon(true, false, false, false, Mode::Thinking, 250) == AgentIcon::Thinking);
  assert(agent_icon(true, false, false, false, Mode::Standby, 5000) == AgentIcon::Live);
  assert(agent_icon(true, false, false, true, Mode::Speaking, 50) == AgentIcon::Muted);
  assert(agent_icon(false, false, true, true, Mode::Idle, 0) == AgentIcon::Lost);
  assert(wifi_levels(-127) == 0 && wifi_levels(-70) == 1);
  assert(wifi_levels(-69) == 2 && wifi_levels(-60) == 2 && wifi_levels(-59) == 3);
  assert(battery_pixels(-1) == 0 && battery_pixels(0) == 0);
  assert(battery_pixels(1) == 1 && battery_pixels(50) == 10 && battery_pixels(100) == 20);
  Drawer drawer;
  drawer.pull_down(123);
  assert(drawer.details && !drawer.open);
  drawer.tick(5123, false);
  assert(!drawer.details);
  drawer.reveal(5200);
  drawer.pull_down(5300);
  assert(!drawer.open && drawer.details);
  drawer.reveal(5400);
  assert(drawer.open && !drawer.details);
  drawer = {};
  assert(!drawer.open && drawer.caption_y() == 210);
  drawer.reveal(0);
  for (int n = 0; n < 8; n++)
    drawer.tick(n * 33, false);
  assert(drawer.offset == 0 && drawer.caption_y() == 151);
  drawer.tick(4999, true);
  drawer.tick(9998, false);
  assert(drawer.open);
  drawer.tick(9999, false);
  assert(!drawer.open && drawer.offset > 0);
  for (int n = 0; n < 8; n++)
    drawer.tick(10000 + n * 33, false);
  assert(drawer.caption_y() == 210);
  drawer.reveal(UINT32_MAX - 100);
  drawer.tick(4898, false);
  assert(drawer.open);
  drawer.tick(4899, false);
  assert(!drawer.open);
  using stackchan::decode_battery;
  assert(decode_battery(0, 0x20, 90).percent == -1);
  assert(decode_battery(0xff, 0xff, 100).percent == -1);
  assert(decode_battery(8, 0, 101).percent == -1);
  assert(decode_battery(8, 0x40, 0).percent == 0);
  assert(!decode_battery(8, 0x40, 10).charging);
  assert(!decode_battery(8, 0, 100).charging);
  assert(decode_battery(8, 0x21, 85).charging);
  assert(decode_battery(8, 0x20, 100).percent == 100);
  Envelope envelope;
  const int16_t loud[] = {-32768, 0, 32767, 0};
  const int16_t quiet[] = {1, -1};
  envelope.push(loud, 4);
  envelope.push(quiet, 2);
  assert(envelope.take() == 16383);
  assert(envelope.take() == 0);
  assert(live_pulse(0).diameter == 26 && live_pulse(0).brightness == 255);
  assert(live_pulse(1000).diameter == 22 && live_pulse(1000).brightness == 155);
  assert(live_pulse(2000).diameter == 18 && live_pulse(2000).brightness == 55);
  for (unsigned ms = 0; ms < 4000; ++ms) {
    const auto p = live_pulse(ms), next = live_pulse(ms + 1), repeat = live_pulse(ms + 4000);
    assert(p.x() * 2 + p.diameter == 44 && p.y() * 2 + p.diameter == 32);
    assert(p.x() >= 8 && p.x() + p.diameter <= 36 && p.y() + p.diameter <= 29);
    assert(p.diameter == repeat.diameter && p.brightness == repeat.brightness);
    if (ms < 2000) {
      assert(p.diameter >= next.diameter && p.brightness >= next.brightness);
    } else {
      assert(p.diameter <= next.diameter && p.brightness <= next.brightness);
    }
  }
  Animation a;
  a.tick(0, 900, false, true, false, false, 1);
  assert(a.mode == Mode::Connecting && !a.mouth);
  a.tick(1500, 0, false, false, false, false, 1);
  a.tick(1590, 0, false, false, false, false, 1);
  assert(a.mode == Mode::Idle && a.openness == 0);
  a.tick(1720, 0, true, false, true, false, 1);
  assert(a.mode == Mode::Standby && a.openness == 100);
  a.user_words(1750);
  a.tick(1800, 12, true, false, false, false, 1);
  assert(a.mode == Mode::Listening && !a.mouth);
  a.tick(2400, 0, true, false, false, false, 1);
  assert(a.mode == Mode::Thinking);
  a.tick(2450, 300, true, false, false, false, 1);
  assert(a.mode == Mode::Speaking && a.mouth == 8);
  a.tick(2480, 32768, true, false, false, false, 1);
  assert(a.mouth == 24);
  for (int i = 1; i <= 9; ++i)
    a.tick(2480 + i * 33, 0, true, false, false, false, 1);
  assert(a.mode == Mode::Listening && !a.mouth);
  a.tick(2800, 0, true, false, false, true, 1);
  assert(a.mode == Mode::Thinking);
  a.tick(2850, 1000, true, false, false, true, 1);
  a.tick(2900, 1000, false, false, false, false, 1);
  assert(a.mode == Mode::Idle && !a.mouth);
  a.react(3000);
  a.tick(3090, 0, false, false, false, false, 1);
  assert(a.openness == 0 && a.smile_until > 3090);
}
