#include "Emotion.hpp"
#include "LightsPolicy.hpp"
#include <cassert>
using namespace stackchan::face;

int main() {
  static_assert(mood_count == 11);
  for (const auto &rule : rules) {
    Emotion e;
    e.observe(100, true, 1, rule.phrase);
    assert(e.get(100) == rule.mood);
  }
  Emotion e;
  e.observe(50, true, 1, "我一点也不");
  e.observe(100, true, 1, "我一点也不开心");
  assert(e.get(101) == Mood::Sad);
  e.observe(200, false, 2, "哈哈");
  assert(e.get(201) == Mood::Sad);
  e.observe(4000, true, 1, "我一点也不开心。");
  e.observe(4800, false, 2, "哈哈");
  assert(e.get(4800) == Mood::Calm);
  e.observe(4900, false, 2, "哈哈，恭喜你！");
  assert(e.get(4901) == Mood::Happy);
  e.observe(5000, true, 3, "刚才很开心，现在有点难过");
  assert(e.get(5000) == Mood::Sad);
  e.observe(5100, true, 4, "我不难过");
  assert(e.get(5100) == Mood::Calm);
  e.observe(UINT32_MAX - 500, true, 5, "你真聪明");
  assert(e.get(100) == Mood::Shy && e.get(5000) == Mood::Calm);

  using namespace stackchan::lights;
  Animation flow;
  Frame frame{};
  for (int i = 0; i < 60; ++i)
    assert(flow.step(i * 50000, Mode::active, frame, palette[unsigned(Mood::Sad)].rgb));
  for (const auto &led : frame)
    assert(led.b > led.r && led.b > led.g);
  assert(!flow.step(2950001, Mode::active, frame, 0xffffff));
  for (int i = 60; i < 160; ++i)
    flow.step(i * 50000, Mode::muted, frame, 0x0000ff);
  for (const auto &led : frame)
    assert(led.r > led.b);
  for (int i = 160; i < 260; ++i)
    flow.step(i * 50000, Mode::off, frame, 0xffffff);
  assert(encode(frame) == encode(Frame{}));
}
