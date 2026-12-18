// SPDX-License-Identifier: Apache-2.0
#pragma once
#include <atomic>

namespace alpha_motion {
// Keep the source and the switch in one atomic value. Only a physical
// long press grants tracking permission while speech is asleep.
class ActionPermission {
    enum class Source { Off, Voice, Manual };
    std::atomic<Source> source{Source::Off};
public:
    bool load() const { return source.load() != Source::Off; }
    operator bool() const { return load(); }
    bool manual() const { return source.load() == Source::Manual; }
    void enable_manual() { source = Source::Manual; }
    void store(bool on) {
        if (!on) {
            source = Source::Off;
            return;
        }
        auto expected = Source::Off;
        source.compare_exchange_strong(expected, Source::Voice);
    }
    void operator=(bool on) { store(on); }
    bool allows(bool awake, bool follow) const {
        const auto mode = source.load();
        return mode != Source::Off && (awake || (follow && mode == Source::Manual));
    }
};

constexpr bool can_toggle(bool live, bool wifi, bool muted, bool ready) {
    return live && wifi && !muted && ready;
}
}
