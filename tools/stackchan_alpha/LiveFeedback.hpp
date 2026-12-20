// SPDX-License-Identifier: Apache-2.0
#pragma once
#include <algorithm>
#include <cstring>

namespace alpha_voice {
// The stock output curve maps six volume points to about 3 dB. Preserve mute
// and don't modify an already high setting or accumulate boosts across calls.
constexpr int speaker_level(int base) {
    return base > 0 && base < 80 ? std::min(80, base + 6) : base;
}

// Only constant labels cross from the tool task to LVGL. Never retain tool text.
inline const char *motion_hint(const char *result) {
    if (!result) return nullptr;
    if (std::strstr(result, "Gesture skipped: travel limit")) return "角度受限，请先说回正";
    if (std::strstr(result, "Gesture skipped: gesture_rate_limit")) return "动作间隔不足，请稍等";
    if (std::strstr(result, "Gesture skipped: actions_disabled")) return "动作已关闭";
    if (std::strstr(result, "controller_busy")) return "头部正在移动，请稍等";
    if (std::strstr(result, "Shake incomplete")) return "摇头未完成";
    return nullptr;
}
} // namespace alpha_voice
