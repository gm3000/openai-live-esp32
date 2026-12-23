// SPDX-License-Identifier: Apache-2.0
#pragma once
#include <cstdint>
#include <cstring>
#include <mutex>
#include <cstdio>

namespace dynamic_ui {
struct Graphic {
    uint16_t rows[16]{};
    uint8_t bars[7]{};
};
struct View {
    Graphic graphic{};
    uint32_t rev{};
    int64_t at{}, ms{};
    uint32_t ttl{};
    int progress=-1;
    uint8_t mode{};
    char title[48]{}, body[96]{}, buttons[3][20]{};
    int64_t left(int64_t now) const {
        return mode==1 ? ms+now-at : mode==2 ? ms-(now-at) : ms;
    }
    bool visible(int64_t now) const {
        return title[0] && (mode==2 ? left(now)>-5000 : mode || now-at<ttl);
    }
};
struct Bus {
    std::mutex lock;
    uint32_t boot{}, id{}, pending{}, completed{};
    unsigned tries{}, poll_seconds=30;
    int64_t sent{}, queued{}, retry{}, synced{};
    char request[540]{}, result[128]{};
    View view;
    bool error=false, end_call=false;

    uint32_t enqueue(const char *json,int64_t now) {
        if (strlen(json)>=sizeof request) return 0;
        // User actions take priority over replaceable refreshes.
        if (pending && (strncmp(request,R"({"op":"sync")",12) || !strcmp(request,json))) return 0;
        strcpy(request,json);
        tries=0;
        queued=now;
        sent=0;
        retry=now;
        pending=++id;
        return pending;
    }
    bool take(uint8_t *p,int64_t now) {
        std::lock_guard<std::mutex> guard(lock);
        if (!pending || now<retry || tries>=2 || now-queued>=2200) return false;
        ++tries;
        sent=now;
        retry=now+900;
        memset(p,0,960);
        memcpy(p,"U150",4);
        memcpy(p+4,&boot,4);
        memcpy(p+8,&pending,4);
        memcpy(p+12,request,strlen(request));
        return true;
    }
    void accept(const uint8_t *p,int64_t now) {
        std::lock_guard<std::mutex> guard(lock);
        if (!pending || memcmp(p,"V150",4) || memcmp(p+4,&pending,4) ||
            p[12]>3 || p[76] || p[172] || p[300] || p[320] || p[340] || p[360]) return;
        memcpy(&view.rev,p+8,4);
        view.mode=p[12];
        memcpy(&view.ms,p+13,8);
        memcpy(&view.ttl,p+21,4);
        memcpy(&view.progress,p+25,4);
        view.at=now;
        memcpy(view.title,p+29,48);
        memcpy(view.body,p+77,96);
        memcpy(result,p+173,128);
        memcpy(view.buttons,p+301,60);
        view.graphic={};
        if (!memcmp(p+361,"A160",4)) {
            memcpy(view.graphic.rows,p+365,32);
            memcpy(view.graphic.bars,p+397,7);
            poll_seconds=p[404]>=1 && p[404]<=30 ? p[404] : 30;
        }
        error=false;
        synced=now;
        completed=pending;
        pending=0;
    }
    void poll(int64_t now) {
        if (view.mode==2 && view.left(now)<=-5000) view={};
        if (pending && now-queued>=2200) {
            pending=0;
            error=true;
            synced=now;
        }
        if (pending) return;
        if (end_call) {
            if (!view.mode) view={};
            enqueue(R"({"op":"hangup"})",now);
            end_call=false;
        } else if (boot && !id) {
            enqueue(R"({"op":"sync","v":1,"caps":7})",now);
        } else if (boot && now-synced>=(view.visible(now)||error ? 15000 : poll_seconds*1000))
            enqueue(R"({"op":"sync"})",now);
    }
};
inline Bus bus;
}
