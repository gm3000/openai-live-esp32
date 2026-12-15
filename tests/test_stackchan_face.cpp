#include "FaceAnimation.hpp"
#include <cassert>
using namespace stackchan::face;

int main() {
  Envelope envelope;
  const int16_t loud[] = {-32768, 0, 32767, 0};
  const int16_t quiet[] = {1, -1};
  envelope.push(loud, 4);
  envelope.push(quiet, 2);
  assert(envelope.take() == 16383);
  assert(envelope.take() == 0);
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
