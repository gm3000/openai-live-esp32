// SPDX-License-Identifier: Apache-2.0
#pragma once
#include "cJSON.h"
#include <cstdint>
#include <cstring>
#include <cstdio>
#include <mutex>

namespace hybrid {
struct Countdown {
    enum Phase { Idle, Running, Paused, Finished };
    struct Display { Phase phase; unsigned seconds, total; };
    static constexpr unsigned Limit = 5999;
    std::mutex lock;
    int64_t deadline = 0, remaining = 0;
    unsigned total = 0;

    Display current(int64_t now) {
#ifdef STACKCHAN_MOON13
        if (!total) return {Idle,0,0};
        const auto left = deadline ? deadline-now : remaining;
        const auto seconds = sc_seconds(left < -5000 ? -5000 : int(left));
        if (seconds < 0) { deadline=total=0; return {Idle,0,0}; }
        if (!seconds) return {Finished,0,total};
        return {deadline ? Running : Paused, unsigned(seconds),total};
#else
        if (deadline && now >= deadline + 5000) deadline = total = 0;
        if (!total) return {Idle,0,0};
        const auto left = deadline ? deadline-now : remaining;
        if (left <= 0) return {Finished,0,total};
        return {deadline ? Running : Paused, unsigned((left+999)/1000),total};
#endif
    }
    Display read(int64_t now) {
        std::lock_guard<std::mutex> guard(lock);
        return current(now);
    }
    void cancel() {
        std::lock_guard<std::mutex> guard(lock);
        total = remaining = deadline = 0;
    }
    bool request(const char *args, int64_t now, char *out, size_t cap) {
        if (!args || !out || cap < 96 || strlen(args)>512 || strstr(args,"\\u0000")) return false;
        auto *doc = cJSON_ParseWithOpts(args,nullptr,true);
        const auto *op = cJSON_GetObjectItemCaseSensitive(doc,"op");
        const auto *value = cJSON_GetObjectItemCaseSensitive(doc,"seconds");
        bool ok = cJSON_IsObject(doc) && cJSON_GetArraySize(doc)==2 && cJSON_IsString(op)
            && cJSON_IsNumber(value) && value->valuedouble==value->valueint
            && value->valueint>=0 && value->valueint<=int(Limit);
        if (ok) {
            std::lock_guard<std::mutex> guard(lock);
            auto phase = current(now).phase;
            const char *action = op->valuestring;
            if (!strcmp(action,"start") && value->valueint>0 && (phase==Idle || phase==Finished)) {
                total = value->valueint;
                deadline = now + total*1000;
            } else if (value->valueint) ok = false;
            else if (!strcmp(action,"pause") && phase==Running) {
                remaining = deadline-now;
                deadline = 0;
            } else if (!strcmp(action,"resume") && phase==Paused) deadline = now+remaining;
            else if (!strcmp(action,"cancel")) total = remaining = deadline = 0;
            else if (strcmp(action,"status")) ok = false;
            const auto state = current(now);
            constexpr const char *names[] = {"idle","running","paused","finished"};
            snprintf(out, cap, "ok=%d timer=%s remaining_seconds=%u. Do not retry.",
                     int(ok), names[state.phase], state.seconds);
        } else snprintf(out,cap,"Invalid timer request. Start accepts 1..5999 seconds.");
        cJSON_Delete(doc);
        return ok;
    }
};
inline Countdown countdown;
}
