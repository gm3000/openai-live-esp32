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

struct Rule {
  std::string_view phrase;
  Mood mood;
};
inline constexpr Rule rules[] = {
    {"不开心", Mood::Sad}, {"不高兴", Mood::Sad}, {"不快乐", Mood::Sad},
    {"不太开心", Mood::Sad}, {"不太高兴", Mood::Sad}, {"没那么开心", Mood::Sad},
    {"不难过", Mood::Calm}, {"别难过", Mood::Calm}, {"不伤心", Mood::Calm},
    {"不生气", Mood::Calm}, {"不想睡", Mood::Calm}, {"不想睡觉了", Mood::Calm},
    {"并没有很开心", Mood::Sad}, {"不是很开心", Mood::Sad},
    {"不怎么开心", Mood::Sad}, {"不觉得开心", Mood::Sad},
    {"不困了", Mood::Calm}, {"不困", Mood::Calm}, {"不惊讶", Mood::Calm},
    {"开心", Mood::Happy}, {"高兴", Mood::Happy}, {"快乐", Mood::Happy},
    {"升职", Mood::Happy}, {"好消息", Mood::Happy}, {"太好了", Mood::Happy},
    {"恭喜", Mood::Happy}, {"成功了", Mood::Happy}, {"好棒", Mood::Happy},
    {"哈哈", Mood::Laugh}, {"笑死", Mood::Laugh}, {"太好笑", Mood::Laugh},
    {"好奇", Mood::Curious}, {"为什么", Mood::Curious}, {"猜猜", Mood::Curious},
    {"讲个笑话", Mood::Curious}, {"想一想", Mood::Thinking},
    {"不可思议", Mood::Surprise}, {"没想到", Mood::Surprise},
    {"惊讶", Mood::Surprise}, {"居然", Mood::Surprise}, {"哇", Mood::Surprise},
    {"难过", Mood::Sad}, {"伤心", Mood::Sad}, {"好累", Mood::Sad},
    {"很累", Mood::Sad}, {"特别累", Mood::Sad}, {"失落", Mood::Sad},
    {"你真聪明", Mood::Shy}, {"你真棒", Mood::Shy}, {"你真可爱", Mood::Shy},
    {"你好可爱", Mood::Shy}, {"喜欢你", Mood::Shy}, {"害羞", Mood::Shy},
    {"没听清", Mood::Confused}, {"听不懂", Mood::Confused},
    {"不明白", Mood::Confused}, {"疑惑", Mood::Confused},
    {"晚安", Mood::Sleepy}, {"困了", Mood::Sleepy}, {"想睡", Mood::Sleepy},
    {"睡觉了", Mood::Sleep}, {"平静", Mood::Calm}};

class Emotion {
  Mood current = Mood::Calm;
  uint32_t since = 0;
  bool from_user = false;
  struct Cursor {
    uint32_t id = 0;
    size_t bytes = 0;
  } cursor[2]{};

public:
  Mood get(uint32_t now) const {
    return now - since < 4600 ? current : Mood::Calm;
  }
  void observe(uint32_t now, bool user, uint32_t id, std::string_view text) {
    auto &c = cursor[user ? 0 : 1];
    const size_t old = c.id == id && c.bytes <= text.size() ? c.bytes : 0;
    c = {id, text.size()};
    if (old == text.size() || (!user && from_user && now - since < 4600))
      return;
    // Only matches crossing into newly appended text may trigger. Prefer
    // the longest phrase ending at the same byte, e.g. 不开心 over 开心.
    size_t end = old, length = 0;
    Mood result = Mood::Calm;
    for (auto rule : rules) {
      const auto pos = text.rfind(rule.phrase);
      if (pos == text.npos)
        continue;
      const size_t next = pos + rule.phrase.size();
      if (next <= old || next < end || (next == end && rule.phrase.size() <= length))
        continue;
      end = next;
      length = rule.phrase.size();
      result = rule.mood;
    }
    if (length) {
      current = result;
      since = now;
      from_user = user;
    }
  }
};
} // namespace stackchan::face
