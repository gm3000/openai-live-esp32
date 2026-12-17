// SPDX-License-Identifier: Apache-2.0
#pragma once
#include <atomic>
#include <cstdint>
#include <string_view>

namespace hybrid {
// A tool call is mandatory. This second check cannot start a camera or a tool.
inline bool explicit_view(std::string_view text) {
    // Transcription deltas can include padding. Never strip words or questions.
    const auto first = text.find_first_not_of(" \r\n\t");
    if (first == text.npos) return false;
    text = text.substr(first, text.find_last_not_of(" \r\n\t") - first + 1);
    for (auto prefix : {"请帮我", "请你", "帮我", "请", ""}) {
        std::string_view p(prefix);
        if (text.substr(0,p.size()) != p) continue;
        const auto rest = text.substr(p.size());
        for (auto command : {"开启看物", "打开看物", "开启看物模式", "打开看物模式"}) {
            std::string_view c(command);
            if (rest.substr(0,c.size()) != c) continue;
            const auto tail = rest.substr(c.size());
            if (tail.empty() || tail=="。" || tail=="！" || tail=="!" || tail==".") return true;
        }
    }
    return false;
}

struct ViewConsent {
    enum State : unsigned { Off, Preparing, Requested, Visible };
    std::atomic<unsigned> state{Off};
    std::atomic<uint32_t> user_at{0};
    void stop() { state = Off; user_at = 0; }
    const char *begin(uint32_t now, std::string_view text) {
        const uint32_t at = user_at.exchange(0);
        if (!at) return "missing";
        if (now-at > 12000) return "expired";
        if (!explicit_view(text)) return "mismatch";
        unsigned expected = Off;
        return state.compare_exchange_strong(expected, Preparing) ? nullptr : "busy";
    }
    bool ready() {
        unsigned expected = Preparing;
        return state.compare_exchange_strong(expected, Requested);
    }
    bool indicator() const {
        const unsigned current = state.load();
        return current == Requested || current == Visible;
    }
    void shown() {
        unsigned expected = Requested;
        state.compare_exchange_strong(expected,Visible);
    }
    bool permitted() const { return state.load()==Visible; }
};
inline ViewConsent view;
}
