#pragma once
#include <cstddef>
#include <cstdint>
#include <cstring>

namespace live_audio {
// A bounded PCM reserve before starting/restarting hardware playback. Measure
// actual decoded samples: Opus packets need not all contain 20 ms of audio.
class Prebuffer {
public:
  static constexpr size_t RATE = 24000;
  static constexpr unsigned DELAY_MS = 120;
  static constexpr unsigned MAX_DELAY_MS = 300;
  static constexpr size_t TARGET = RATE * DELAY_MS / 1000;
  static constexpr size_t MAX_PACKET = RATE * 120 / 1000;
  static constexpr size_t CAPACITY = TARGET + MAX_PACKET;
  int16_t pcm[RATE * MAX_DELAY_MS / 1000 + MAX_PACKET];
  size_t size = 0;

  explicit Prebuffer(unsigned delay_ms = DELAY_MS)
      : delay_ms_(valid_delay(delay_ms) ? delay_ms : DELAY_MS) {}
  static constexpr bool valid_delay(unsigned ms) {
    return ms >= 20 && ms <= MAX_DELAY_MS;
  }
  unsigned delay_ms() const { return delay_ms_; }
  size_t target() const { return RATE * delay_ms_ / 1000; }
  size_t capacity() const { return target() + MAX_PACKET; }

  bool append(const int16_t *input, size_t samples, uint32_t now_ms) {
    if (!input || !samples || samples > MAX_PACKET || size > capacity() ||
        samples > capacity() - size)
      return false;
    if (!size)
      started_ = now_ms;
    std::memcpy(pcm + size, input, samples * sizeof(int16_t));
    size += samples;
    return true;
  }
  bool ready(uint32_t now_ms, bool enabled) const {
    return size && (!enabled || size >= target() ||
                    uint32_t(now_ms - started_) >= delay_ms_);
  }
  void clear() { size = 0; }
  void retarget(unsigned ms) {
    if (!size && valid_delay(ms))
      delay_ms_ = ms;
  }
  // Every restart, including one detected after decoding, passes through here.
  // Latch the new target before appending the first samples. Once filling,
  // later jitter polls must not move the goalpost for this batch.
  bool prime(const int16_t *input, size_t samples, uint32_t now_ms, unsigned ms) {
    if (!size)
      retarget(ms);
    return append(input, samples, now_ms);
  }

private:
  uint32_t started_ = 0;
  unsigned delay_ms_;
};
// Increase quickly on jitter, decay one step after 4 s of quiet polls.
// The PCM target changes at priming boundaries, never by dropping live speech.
struct AdaptiveAudio {
  unsigned wait = 40, quiet = 0;
  uint32_t late = 0;
  void poll(uint32_t jitter_us, uint32_t late_count) {
    unsigned target = late_count != late || jitter_us >= 24000 ? 120 :
                      jitter_us >= 10000 ? 80 : 40;
    late = late_count;
    if (target >= wait) {
      wait = target;
      quiet = 0;
    } else if (++quiet >= 16) {
      wait -= 40;
      quiet = 0;
    }
  }
  static unsigned reserve(unsigned wait_ms) {
    return wait_ms >= 120 ? 280 : wait_ms >= 80 ? 240 : 160;
  }
  static unsigned conceal(uint32_t gap, size_t previous, unsigned queued) {
    return gap <= 2 && previous == 480 && queued < 12 ? gap : 0;
  }
};

// Time from completion of the last write to availability of the next PCM.
// Excludes the expected blocking duration of the I2S write itself.
struct SupplyGap {
  uint32_t us;
  bool queued;
  static SupplyGap measure(int64_t written, int64_t received, int64_t ready) {
    if (!written || ready <= written)
      return {};
    const auto elapsed = uint64_t(ready - written);
    return {uint32_t(elapsed > UINT32_MAX ? UINT32_MAX : elapsed),
            received <= written};
  }
};
} // namespace live_audio
