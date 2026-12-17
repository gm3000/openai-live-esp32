#pragma once
#include "TrackingPolicy.hpp"
#include "esp_err.h"
#include <atomic>

namespace board {
esp_err_t track_stream(bool (*running)(), void (*consume)(uint8_t *));
}
namespace stackchan::tracking {
inline std::atomic<bool> enabled{false}, locked{false}, available{false};
inline std::atomic<bool> waiting{false}, failed{false};
inline std::atomic<unsigned> pauses{0};
inline std::atomic<uint32_t> epoch{0};
inline std::atomic<unsigned> gaze{0};
struct Pause {
  Pause() { ++pauses; ++epoch; }
  ~Pause() { --pauses; }
};
void init();
void yield_head();
#ifdef STACKCHAN_HYBRID
void listen_nod(unsigned id);
#endif
void enable(bool on);
Offset eyes();
void status();
esp_err_t move(Offset step, bool (*cancelled)(void *), void *context);
} // namespace stackchan::tracking
