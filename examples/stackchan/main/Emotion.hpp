#pragma once
#include <atomic>
#include <cstdint>
#include <string_view>

namespace stackchan::face {
enum class Mood : uint8_t {
  Calm, Happy, Laugh, Curious, Thinking, Surprise, Sad, Shy, Confused, Sleepy, Sleep
};
struct Palette {
  const char *name;
  uint32_t rgb;
};
inline constexpr Palette palette[] = {
    {"Calm", 0x98ddd8}, {"Happy", 0xff982e}, {"Laugh", 0xffcf30},
    {"Curious", 0x25efac}, {"Thinking", 0x9770ff}, {"Surprise", 0xffef6a},
    {"Sad", 0x428dff}, {"Shy", 0xff5ba6}, {"Confused", 0xff6025},
    {"Sleepy", 0x9a68d8}, {"Sleep", 0x482466}};
constexpr unsigned mood_count = sizeof(palette) / sizeof(*palette);
static_assert(mood_count == unsigned(Mood::Sleep) + 1);

// A single snapshot for the light task. The GUI owns all other state.
constexpr unsigned preview_bit = 0x100;
inline std::atomic<unsigned> lighting{0};
} // namespace stackchan::face
