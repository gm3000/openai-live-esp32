// SPDX-License-Identifier: Apache-2.0
#pragma once
#include "cJSON.h"
#include <cstdint>
#include <atomic>
#include <algorithm>
#include <cmath>
#include <string_view>

namespace stackchan::behavior {
inline constexpr const char *names[] = {"bounce","cheer","puzzle","muse","shy","droop","wow","peek_l","peek_r","sway",
    "arc_l","arc_r","vee","inv_v","soft_no","firm_no","nod_l","nod_r","salute",
    "hello","giggle","agree","listen","wonder","relief","scan"};
constexpr unsigned slots = sizeof(names)/sizeof(*names);
inline unsigned index(std::string_view name) {
    for (unsigned i=0;i<slots;++i) if (name==names[i]) return i;
    return slots;
}
// Smoothstep plus opposed axis phase offsets forms a bounded quadratic arc.
// Each offset is monotone with slope <= 1.4. Reserve that factor in the
// segment time so the fastest axis stays within the existing velocity cap.
inline unsigned curve_ms(int x,int y) {
    const unsigned d=std::max(std::abs(x),std::abs(y));
    return std::max(400u,(175u*d+11u)/12u);
}
inline int curve(int start,int end,unsigned elapsed,unsigned ms,bool pitch) {
    if (elapsed>=ms) return end;
    const double t=double(elapsed)/ms, u=t*t*(3-2*t);
    const double phase=u+(pitch ? .4 : -.4)*u*(1-u);
    return int(std::lround(start+(end-start)*phase));
}
inline unsigned tempo(unsigned duration,unsigned total,unsigned count) {
    if (duration<=4000 || total>=3500 || !count) return 0;
    return std::min({100u,(duration-4000)/20,(3500-total)/count});
}
struct Beat { int yaw{}, pitch{}, hold{}; };
struct Score { int gain{}, delay{}; Beat frames[4]{}; unsigned count{}; };
struct Library { Score scores[slots]{}; };
// The session task installs the snapshot before accepting any tools.
inline Library library;
inline std::atomic<unsigned> turn{};
inline std::atomic<bool> speaking{}, peek{};
struct Rhythm {
    uint32_t last_user{}, cuts{}, block{}, media_end{};
    size_t bytes{};
    static bool words(std::string_view delta) {
        constexpr std::string_view marks[]={"。","，","、","？","！","…","：","；","“","”","　"};
        while (!delta.empty()) {
            if (static_cast<unsigned char>(delta.front())<128) {
                const char ch=delta.front();
                if ((ch>='A' && ch<='Z') || (ch>='a' && ch<='z') || (ch>='0' && ch<='9')) return true;
                delta.remove_prefix(1);
                continue;
            }
            const auto n=delta.size();
            for (auto mark:marks) if (delta.substr(0,mark.size())==mark) {
                delta.remove_prefix(mark.size());
                break;
            }
            if (delta.size()==n) return true;
        }
        return false;
    }
    // Inspect only the suffix appended to this caption. Punctuation can
    // arrive after the tool starts. An actual playout cut always wins.
    bool update(uint32_t now,uint32_t interruptions,uint32_t id=0,
                uint32_t end=0,std::string_view text={}) {
        const bool cut=cuts!=interruptions;
        cuts=interruptions;
        if (!id) return cut;
        auto delta=text.substr(block==id && bytes<=text.size() ? bytes : 0);
        block=id;
        bytes=text.size();
        if (!words(delta)) return cut;
        bool elapsed=!last_user || now-last_user>750;
        if (end && media_end) elapsed=end>media_end && end-media_end>750;
        last_user=now;
        if (!end || end>media_end) media_end=end;
        return cut || elapsed;
    }
};
inline std::atomic<bool> listener_ready{};
// A settled flag alone can report success for an entirely stationary axis.
inline bool reached(int origin,int target,int actual) {
    const int delta=target-origin;
    if (delta>=8) return actual-origin>=delta/2;
    if (delta<=-8) return actual-origin<=delta/2;
    return true;
}
inline bool number(const cJSON *a,int i,int low,int high,int &out) {
    const auto *n=cJSON_GetArrayItem(a,i);
    if (!cJSON_IsNumber(n) || n->valuedouble!=n->valueint ||
        n->valueint<low || n->valueint>high) return false;
    out=n->valueint;
    return true;
}
inline bool decode(const cJSON *root,Library &out) {
    auto *obj=cJSON_GetObjectItemCaseSensitive(root,"beats");
    if (!cJSON_IsObject(obj) || cJSON_GetArraySize(obj)!=int(slots)) return false;
    for (unsigned i=0;i<slots;++i) {
        auto *a=cJSON_GetObjectItemCaseSensitive(obj,names[i]);
        auto &s=out.scores[i];
        if (!cJSON_IsArray(a) || !number(a,0,60,100,s.gain) || !number(a,1,0,200,s.delay)) return false;
        const int n=cJSON_GetArraySize(a)-2;
        if (n<1 || n>4) return false;
        s.count=unsigned(n);
        for (int j=0;j<n;++j) {
            auto *p=cJSON_GetArrayItem(a,j+2);
            auto &b=s.frames[j];
            if (!cJSON_IsArray(p) || cJSON_GetArraySize(p)!=3 ||
                !number(p,0,-36,36,b.yaw) || !number(p,1,-16,26,b.pitch) ||
                !number(p,2,0,400,b.hold) || (!b.yaw && !b.pitch)) return false;
        }
    }
    return true;
}
inline bool install(const char *answer,size_t length) {
    library={};
    cJSON *root=cJSON_ParseWithLength(answer,length);
    const bool valid=decode(root,library);
    cJSON_Delete(root);
    if (!valid) library={};
    return valid;
}
} // namespace stackchan::behavior
