// SPDX-License-Identifier: Apache-2.0
#pragma once
#include <cstdint>
#include <cstring>
#include <mutex>

namespace hybrid {
// FNV-1a is only a correlation tag inside the existing paired channel.
// Never serialize the original call ID, arguments, output or photo.
inline uint64_t tool_tag(const char *id) {
    uint64_t tag = 14695981039346656037ULL;
    while (*id) tag = (tag ^ static_cast<unsigned char>(*id++)) * 1099511628211ULL;
    return tag;
}

struct ToolReceipts {
    enum Status : uint32_t { Ok=1, Failed, Skipped, Queued, Accepted, Requested, Cancelled };
    struct Entry { uint64_t tag; uint32_t status, elapsed_us; };
    static_assert(sizeof(Entry)==16);
    static constexpr unsigned Count=8;
    Entry entries[Count]{};
    unsigned next=0;
    std::mutex lock;

    void add(const char *id, const char *name, bool ok, const char *detail, uint32_t us) {
        if (!id || !*id || !name || !detail) return;
        Status state = ok ? Ok : Failed;
        if (!ok && strstr(detail,"cancelled")) state = Cancelled;
        if (ok && !strcmp(name,"set_expression")) {
            if (strstr(detail,"Gesture skipped")) state = Skipped;
            else if (strstr(detail,"queued")) state = Queued;
            else if (!strstr(detail,"sequence completed")) state = Accepted;
        }
        if (ok && !strcmp(name,"stage")) state = strstr(detail,"Queued") ? Queued : Accepted;
        if (ok && !strcmp(name,"set_view") && strstr(detail,"VIEW requested")) state = Requested;
        std::lock_guard<std::mutex> guard(lock);
        entries[next++ % Count] = {tool_tag(id),state,us};
    }
    void copy(void *dst) {
        std::lock_guard<std::mutex> guard(lock);
        memcpy(dst,entries,sizeof entries);
    }
};
inline ToolReceipts receipts;
}
