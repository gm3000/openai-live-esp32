#include "playout.hpp"
#include <cassert>
#include <climits>
#include <initializer_list>

int main() {
  using Policy = live_audio::AdaptiveAudio;
  {
    live_audio::Prebuffer restarting(160);
    int16_t pcm[480]{};
    // Both after an underrun and after an interruption, the first decoded
    // packet can already be in hand when the prebuffer becomes active.
    for (unsigned target : {280u, 240u, 160u}) {
      assert(restarting.prime(pcm, 480, 400, target));
      assert(restarting.delay_ms() == target);
      assert(restarting.prime(pcm, 480, 420, target == 160 ? 280 : 160));
      assert(restarting.size == 960 && restarting.delay_ms() == target);
      assert(!restarting.ready(400 + target - 1, true));
      assert(restarting.ready(400 + target, true));
      restarting.clear();
    }
    using live_audio::SupplyGap;
    assert(SupplyGap::measure(0, 10, 90000).us == 0);
    assert(SupplyGap::measure(50000, 45000, 110001).queued);
    assert(!SupplyGap::measure(50000, 96000, 110001).queued);
    assert(SupplyGap::measure(50000, 96000, 110001).us == 60001);
  }
  Policy policy;
  policy.poll(25000, 0);
  assert(policy.wait == 120 && Policy::reserve(policy.wait) == 280);
  for (int i = 0; i < 16; ++i) policy.poll(2000, 0);
  assert(policy.wait == 80 && Policy::reserve(policy.wait) == 240);
  for (int i = 0; i < 16; ++i) policy.poll(2000, 0);
  assert(policy.wait == 40 && Policy::reserve(policy.wait) == 160);
  policy.poll(0, 1);
  assert(policy.wait == 120);
  assert(Policy::conceal(1,480,0) == 1 && Policy::conceal(2,480,11) == 2);
  assert(!Policy::conceal(101,480,0) && !Policy::conceal(1,240,0));
  assert(!Policy::conceal(2,480,12));
  live_audio::Prebuffer reserve;
  int16_t sample = 0;
  reserve.retarget(160);
  assert(reserve.append(&sample, 1, 0));
  reserve.retarget(280);
  assert(reserve.delay_ms() == 160);
  reserve.clear();
  reserve.retarget(280);
  assert(reserve.delay_ms() == 280);
  live_audio::Prebuffer b;
  int16_t frame[live_audio::Prebuffer::MAX_PACKET];
  for (size_t i = 0; i < sizeof(frame) / sizeof(frame[0]); ++i)
    frame[i] = int16_t(i);
  assert(!b.ready(0, true));
  assert(!b.append(nullptr, 480, 0));
  assert(!b.append(frame, 0, 0));
  assert(!b.append(frame, sizeof(frame) / sizeof(frame[0]) + 1, 0));
  for (unsigned i = 0; i < 6; ++i) {
    for (unsigned j = 0; j < 480; ++j)
      frame[j] = int16_t(i * 480 + j);
    assert(b.append(frame, 480, i * 20));
    assert(b.ready(i * 20, true) == (i == 5));
    assert(b.ready(i * 20, false));
  }
  assert(b.size == 2880);
  for (size_t i = 0; i < b.size; ++i)
    assert(b.pcm[i] == int16_t(i));
  b.clear();
  // Short final packets cannot wait forever for a larger buffer. Millisecond
  // wrap must not release early or turn the bounded wait into a huge delay.
  assert(b.append(frame, 60, UINT32_MAX - 30));
  assert(!b.ready(88, true));
  assert(b.ready(89, true));
  assert(b.size == 60);
  b.clear();
  // Accept the largest legal packet just below the target without overrun.
  assert(b.append(frame, 2879, 0));
  assert(b.append(frame, 2880, 20));
  assert(b.size == 5759 && b.ready(20, true));
  assert(!b.append(frame, 2, 20));
  assert(b.size == 5759);
  b.clear();
  // Priming is based on decoded duration, not a fixed number of packets.
  assert(b.append(frame, 960, 0));
  assert(!b.ready(10, true));
  assert(b.append(frame, 960, 40));
  assert(!b.ready(40, true));
  assert(b.append(frame, 960, 80));
  assert(b.ready(80, true));

  // Cinema can absorb longer bursts while other apps keep the 120 ms default.
  live_audio::Prebuffer cinema(240);
  assert(b.delay_ms() == 120 && cinema.delay_ms() == 240);
  for (unsigned i = 0; i < 12; ++i) {
    assert(cinema.append(frame, 480, i * 10));
    assert(cinema.ready(i * 10, true) == (i == 11));
  }
  cinema.clear();
  assert(cinema.append(frame, 60, UINT32_MAX - 30));
  assert(!cinema.ready(208, true));
  assert(cinema.ready(209, true));
  cinema.clear();
  assert(cinema.append(frame, 2880, 0));
  assert(cinema.append(frame, 2879, 1));
  assert(!cinema.ready(1, true));
  assert(cinema.append(frame, 2880, 2));
  assert(cinema.ready(2, true));
  assert(!cinema.append(frame, 2, 3));
  for (unsigned delay : {20u, 300u}) {
    live_audio::Prebuffer bounded(delay);
    assert(bounded.append(frame, 1, 100));
    assert(!bounded.ready(100 + delay - 1, true));
    assert(bounded.ready(100 + delay, true));
  }
  for (unsigned invalid : {0u, 19u, 301u, UINT_MAX}) {
    assert(!live_audio::Prebuffer::valid_delay(invalid));
    assert(live_audio::Prebuffer(invalid).delay_ms() == 120);
  }
}
