#include "TrackingPolicy.hpp"
#include "../tools/stackchan_alpha/follow.hpp"
#include "../tools/stackchan_alpha/ActionPermission.hpp"
#include <cassert>
#include <limits>
using namespace stackchan::tracking;

int main() {
  static_assert(alpha_motion::can_toggle(true, true, false, true));
  static_assert(!alpha_motion::can_toggle(false, true, false, true));
  static_assert(!alpha_motion::can_toggle(true, false, false, true));
  static_assert(!alpha_motion::can_toggle(true, true, true, true));
  static_assert(!alpha_motion::can_toggle(true, true, false, false));
  alpha_motion::ActionPermission actions;
  assert(!actions && !actions.allows(true, true));
  actions.store(true);
  assert(actions.allows(true, false) && actions.allows(true, true));
  assert(!actions.manual() && !actions.allows(false, true));
  actions.enable_manual();
  assert(actions.manual() && actions.allows(false, true));
  assert(!actions.allows(false, false)); // No model gesture during standby.
  actions.store(true);
  assert(actions.manual()); // Repeated voice ON cannot revoke a manual grant.
  actions = false;
  assert(!actions.manual() && !actions.allows(false, true));
  actions.enable_manual();
  actions.store(false);
  assert(!actions && !actions.allows(true, true));
  Memory ram{2 * 1024 * 1024, 40 * 1024, 6144};
  assert(ram.can_load(524288));
  assert(!ram.can_load(524287));
  ram.dma_block = 6143;
  assert(!ram.can_load(524288));
  ram = {7184872, 38703, 7936};
  assert(!ram.can_load(524288) && ram.can_stream());
  ram = {2097152, 28672, 4096};
  assert(ram.can_stream());
  --ram.psram;
  assert(!ram.can_stream() && !ram.can_load(524288));
  ram = {7184872, 28671, 4096};
  assert(!ram.can_stream());
  ram = {7184872, 38703, 4095};
  assert(!ram.can_stream());
  ram = {7184872, 12288, 2048};
  assert(!ram.critical());
  --ram.internal;
  assert(ram.critical());
  ram = {7184872, 38703, 2047};
  assert(ram.critical());

  struct Detector {
    int &released;
    explicit Detector(int &count) : released(count) {}
    ~Detector() { ++released; }
  };
  int releases = 0;
  ModelCache<Detector> cache;
  assert(!cache.model && !cache.expire(0, false));
  cache.model.emplace(releases);
  assert(!cache.expire(0, false));
  assert(!cache.expire(29999, false));
  assert(!cache.expire(29999, true));
  assert(!cache.expire(60000, true) && releases == 0);
  assert(!cache.expire(60001, false));
  assert(!cache.expire(90000, false));
  assert(cache.expire(90001, false) && !cache.model && releases == 1);
  assert(!cache.expire(130000, false) && releases == 1);
  cache.model.emplace(releases);
  assert(!cache.expire(UINT32_MAX - 999, false));
  assert(!cache.expire(28999, false));
  assert(cache.expire(29000, false) && releases == 2);

  AudioPacing adaptive;
  assert(adaptive.sample(0, true, 0, 320));
  assert(!adaptive.sample(319, true, 0, 320));
  assert(adaptive.sample(320, true, 0, 320));
  assert(!adaptive.sample(640, true, 0, 500));
  assert(adaptive.sample(820, true, 0, 500));
  assert(adaptive.sample(900, true, 0, 0));
  assert(!adaptive.sample(1220, true, 1, 320));
  assert(adaptive.sample(1400, true, 1, 320));
  assert(!adaptive.sample(1720, true, 1, 320));
  assert(adaptive.sample(4220, true, 1, 320));

  AudioPacing pacing;
  assert(pacing.sample(0, true, 4));
  assert(pacing.sample(200, true, 4));
  assert(!pacing.sample(400, true, 5));
  assert(!pacing.sample(699, true, 5));
  assert(pacing.sample(700, true, 5));
  assert(!pacing.sample(800, true, 6));
  assert(pacing.sample(3600, true, 6));
  assert(!pacing.sample(3799, true, 6));
  assert(pacing.sample(3800, true, 6));
  assert(!pacing.sample(3900, true, 7));
  assert(pacing.sample(3901, false, 7));
  assert(pacing.sample(UINT32_MAX - 300, true, 0));
  assert(!pacing.sample(UINT32_MAX - 100, true, 1));
  assert(!pacing.sample(198, true, 1));
  assert(pacing.sample(199, true, 1));

  Filter f;
  assert(!f.update(0, 80, 60, true).found);
  auto target = f.update(200, 82, 62, true);
  assert(target.found && target.eyes.x > 0 && target.eyes.y < 0);
  assert(!target.step.moving());
  target = f.update(400, 80, 60, true);
  assert(target.step.x == 5 && target.step.y == 4);
  auto head = alpha_vision::head_step(target.step);
  assert(head.x == -5 && head.y == 4 && target.eyes.x > 0);
  assert(!f.update(600, 80, 60, false).found);
  assert(!f.update(800, 240, 185, true).found);
  f.update(1000, 239, 186, true);
  target = f.update(1200, 240, 185, true);
  assert(target.eyes.x < 0 && target.eyes.y > 0);
  assert(target.step.x == -5 && target.step.y == -4);
  head = alpha_vision::head_step(target.step);
  assert(head.x == 5 && head.y == -4 && target.eyes.x < 0);
  assert(!alpha_vision::head_step({}).moving());
  assert(alpha_vision::head_step({0, 4}).x == 0);
  assert(!f.update(1400, 30, 60, true).found);
  assert(!f.update(2400, 30, 60, true).found);
  assert(!f.update(2450, 320, 12, true).found);
  for (int i = 0; i < 100; ++i)
    assert(!f.update(2500 + i * 140, 160 + i % 22, 103, true).step.moving());

  Filter gaze;
  gaze.update(0, 160, 120, true);
  gaze.update(133, 166, 124, true);
  target = gaze.update(266, 198, 148, true);
  assert(target.eyes.x == -8 && target.eyes.y == 5);
  assert(!target.step.moving()); // Eye prediction cannot trigger motion.
  target = gaze.update(600, 190, 141, true);
  assert(target.eyes.x == -5 && target.eyes.y == 3);
  assert(!gaze.update(733, 0, 0, false).found);
  assert(!gaze.update(866, 0, 0, true).found);
  target = gaze.update(999, 0, 0, true);
  assert(target.eyes.x == 16 && target.eyes.y == -10);
  assert(!target.step.moving());

  int y = 0, p = 0;
  assert(!bounded_step(0, 9.9, {5, 4}, y, p));
  assert(!bounded_step(26, 15, {-5, 0}, y, p));
  assert(!bounded_step(0, 15, {6, 0}, y, p));
  assert(!bounded_step(0, 15, {0, 5}, y, p));
  assert(!bounded_step(std::numeric_limits<double>::quiet_NaN(), 15, {5, 0}, y, p));
  assert(!bounded_step(24, 33, {5, 4}, y, p));
  assert(bounded_step(-0.62, 14.69, {-5, 4}, y, p) && y == -6 && p == 19);
  for (int x = -400; x <= 400; ++x)
    for (int z = 100; z <= 600; ++z)
      for (auto step : {Offset{5, 4}, Offset{-5, -4}, Offset{0, 4}}) {
        if (!bounded_step(x / 10., z / 10., step, y, p))
          continue;
        assert(y >= -25 && y <= 25 && p >= 10 && p <= 34);
        assert(std::abs(y * 10 - x) <= 55 && std::abs(p * 10 - z) <= 45);
      }
}
