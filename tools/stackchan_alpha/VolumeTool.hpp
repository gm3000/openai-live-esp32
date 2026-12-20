// SPDX-License-Identifier: Apache-2.0
#pragma once
#include "LiveFeedback.hpp"
#include "cJSON.h"
#include <cstdio>

namespace alpha_voice {
// Owned by the audio lifecycle and the serial tool worker under the same lock.
// A new app launch starts fresh. Reopening a call uses the last applied level.
struct Volume {
    int level = -1;

    int open(int base) {
        if (level < 0) level = speaker_level(base);
        return level;
    }

    bool target(const char *args, int &next) const {
        if (!args || level < 0 || std::strlen(args) > 128 || std::strstr(args, "\\u0000"))
            return false;
        cJSON *root = cJSON_ParseWithOpts(args, nullptr, true);
        const auto *op = cJSON_GetObjectItemCaseSensitive(root, "op");
        const auto *amount = cJSON_GetObjectItemCaseSensitive(root, "value");
        bool ok = cJSON_IsObject(root) && cJSON_GetArraySize(root) == 2 &&
                  cJSON_IsString(op) && cJSON_IsNumber(amount) &&
                  amount->valuedouble == amount->valueint &&
                  amount->valueint >= 0 && amount->valueint <= 100;
        if (ok) {
            const int value = amount->valueint;
            const int step = value ? value : 5;
            if (!std::strcmp(op->valuestring,"get") && !value) next = level;
            else if (!std::strcmp(op->valuestring,"set")) next = value;
            else if (!std::strcmp(op->valuestring,"up")) next = std::min(100, level+step);
            else if (!std::strcmp(op->valuestring,"down")) next = std::max(0, level-step);
            else ok = false;
        }
        cJSON_Delete(root);
        return ok;
    }

    template<class Apply>
    bool run(const char *args, char *out, size_t cap, Apply apply) {
        if (!out || cap < 64) return false;
        int next;
        if (!target(args,next)) {
            std::snprintf(out,cap,"Invalid volume request. Do not retry.");
            return false;
        }
        const bool changed = level != next;
        if (changed && !apply(next)) {
            std::snprintf(out,cap,"Speaker update failed. Do not retry.");
            return false;
        }
        level = next;
        std::snprintf(out,cap,"{\"volume\":%d,\"changed\":%s}", level, changed ? "true" : "false");
        return true;
    }
};
} // namespace alpha_voice
