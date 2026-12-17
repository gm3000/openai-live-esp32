// SPDX-License-Identifier: Apache-2.0
#pragma once
#include <atomic>
#include <cstdint>

namespace hybrid {
// Only a physical long press while idle may opt into this session.
inline std::atomic<bool> local_camera{false};
constexpr bool camera_allowed(bool local, bool busy, bool chat) {
    return local ? !busy : chat;
}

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
// task samples receive counters.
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
inline std::atomic<bool> receiving_audio{false};

// Preserve a sparse LAN frame stream during sustained rebuffering, even if
// delayed transcripts miss a question. Zero suspends capture. No motion here.
constexpr unsigned recovery_interval(bool tracking, uint32_t now,
                                     uint32_t last_user, bool receiving) {
    if (!tracking || !receiving) return 0;
    return last_user && now-last_user <= 6000 ? 720 : 1200;
}

constexpr unsigned ReserveMs = 240;

// Main task only. A burst of user transcript deltas can trigger at most
// one attenuation window. Never gate the microphone or stop the decoder.
struct Interruption {
    uint32_t revision = 0, last_input = 0, until = 0;
    bool update(uint32_t now, bool active, bool playing, uint32_t rev, bool user) {
        const bool fresh = revision != rev;
        revision = rev;
        if (!active) {
            last_input = until = 0;
            return false;
        }
        if (until && int32_t(until-now) <= 0) until = 0;
        if (!fresh || !user) return false;
        const bool onset = !last_input || now-last_input > 800;
        last_input = now;
        if (!onset || !playing) return false;
        until = now + ReserveMs;
        return true;
    }
};

// Playback task only. At 24 kHz each gain ramp takes 5 ms.
struct SpeakerGain {
    int gain = 120;
    int16_t apply(int16_t sample, bool quiet) {
        if (quiet && gain > 0) --gain;
        if (!quiet && gain < 120) ++gain;
        return int16_t(int(sample)*gain/120);
    }
};

// Idle preview only. Use the measured capture-to-gaze time, including JPEG encoding.
struct LocalPacing {
    unsigned interval = 110, good = 0;
    void record(bool ok, unsigned elapsed) {
        if (!ok || elapsed >= 250) {
            interval = 240;
            good = 0;
        } else if (elapsed >= 160) {
            if (interval < 167) interval = 167;
            good = 0;
        } else if (++good >= 6) {
            interval = interval > 167 ? 167 : 110;
            good = 0;
        }
    }
};

constexpr unsigned interval_ms(Load load) {
    return load == Load::Recovering ? 500 : load == Load::Speaking ? 250 : 167;
}
constexpr unsigned batch_gap_ms(Load load) {
    return load == Load::Recovering ? 8 : load == Load::Speaking ? 5 : 2;
}

struct VoiceMonitor {
    uint32_t received = 0, waits = 0, rebuffers = 0, progress = 0, pressure = 0;
    bool initialized = false, recovering = false;

    bool flowing(uint32_t now) const {
        return initialized && received && now-progress < 100;
    }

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
