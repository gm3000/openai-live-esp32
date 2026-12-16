#include "Emotion.hpp"
#include "LightsPolicy.hpp"
#include <cassert>
using namespace stackchan::face;

int main() {
  static_assert(mood_count == 11);
  for (unsigned i = 0; i < mood_count; ++i) {
    assert(palette[i].name[0] && palette[i].rgb);
    for (unsigned j = 0; j < i; ++j)
      assert(std::string_view(palette[i].name) != palette[j].name);
  }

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
