// SPDX-License-Identifier: Apache-2.0
#pragma once
#include <atomic>
#include <cstdint>

namespace hybrid {
enum class Stage { Setup, Connect, Challenge, Verify, Join };

constexpr bool retry_pairing(Stage stage, unsigned attempt, bool cancelled) {
    return !cancelled && attempt == 0 &&
           (stage == Stage::Connect || stage == Stage::Challenge);
}

struct VisionRecovery {
    unsigned misses = 0;
    uint32_t resume = 0;
    bool waiting(uint32_t now) const {
        return misses && int32_t(resume - now) > 0;
    }
    bool retry(uint32_t now) {
        ++misses;
        resume = now + (misses == 4 ? 600 : misses == 8 ? 1200 : 0);
        return misses < 12;
    }
};

constexpr unsigned Batch = 3;
constexpr bool flush_batch(unsigned ordinal, unsigned last) {
    return (ordinal + 1) % Batch == 0 || ordinal == last;
}

// The UI already derives speaking from the speaker envelope. Only the main
// task samples receive counters. No locks or new work in the audio callback.
enum class Load : unsigned { Normal, Speaking, Recovering };
inline std::atomic<unsigned> encode_ms{}, vision_frames{}, vision_bytes{}, vision_ms{},
    vision_misses{}, fallback_frames{}, last_failure{}, failures{}, pairing_ms{}, last_failure_ms{};
inline std::atomic<unsigned> pressure_events{}, failed_attenuation{}, last_attempt_ms{},
    worst_gap{}, wifi_losses{}, wifi_reason{};
inline std::atomic<bool> weak_link{};

constexpr bool weak_signal(int rssi, bool previous) {
    return rssi <= -70 || (previous && rssi < -65);
}
inline std::atomic<bool> speaking{false};
inline std::atomic<Load> voice_load{Load::Normal};

constexpr unsigned interval_ms(Load load) {
    return load == Load::Recovering ? 500 : load == Load::Speaking ? 250 : 167;
}
constexpr unsigned batch_gap_ms(Load load) {
    return load == Load::Recovering ? 8 : load == Load::Speaking ? 5 : 2;
}

struct VoiceMonitor {
    uint32_t received = 0, waits = 0, rebuffers = 0, progress = 0, pressure = 0;
    bool initialized = false, recovering = false;

    Load update(uint32_t now, bool active, bool talking, uint32_t rx,
                uint32_t wait_count, uint32_t rebuffer_count) {
        if (!active) {
            *this = {};
            return Load::Normal;
        }
        if (!initialized || rx != received) progress = now;
        // At 20 ms per packet, 100 ms without progress can consume much of
        // the 240 ms reserve. Never stop tracking or discard partial frames.
        if (initialized && ((rx && now-progress >= 100) ||
                            wait_count != waits || rebuffer_count != rebuffers)) {
            pressure = now;
            recovering = true;
        }
        initialized = true;
        received = rx;
        waits = wait_count;
        rebuffers = rebuffer_count;
        if (recovering && now-pressure >= 1500) recovering = false;
        if (recovering) return Load::Recovering;
        return talking ? Load::Speaking : Load::Normal;
    }
};
} // namespace hybrid
