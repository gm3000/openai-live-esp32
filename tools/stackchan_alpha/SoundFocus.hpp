// SPDX-License-Identifier: Apache-2.0
#pragma once
#include "MicProbe.hpp"
#include <atomic>

namespace alpha_mic {
// A new boot has no calibrated GCC-PHAT bias.
constexpr float default_center=0.f;
// Camera spacing reaches 640 ms under audio pressure. Bridge one interval,
// while the motion path still requires a new <400 ms empty detection.
constexpr bool recent_empty(uint32_t now,uint32_t stamp) {
    return stamp && now-stamp<1100;
}

// Display persistence must never extend the lifetime of a motor command.
struct Look {
    int side{};
    uint32_t at{};
    int update(uint32_t now,int level,bool allowed) {
        if (!allowed) { side=0; return 0; }
        if (level) { side=level<0 ? -1 : 1; at=now; }
        if (now-at>=1500) side=0;
        return side;
    }
};

// Compare only fresh votes. A held display level must not count as evidence.
struct DirectionLock {
    int side{};
    uint32_t confirmed{}, first{}, last{};
    unsigned opposing{};
    bool suppressed{}, switched{};

    int update(uint32_t now,int vote,unsigned support,unsigned total) {
        suppressed=switched=false;
        if (side && now-confirmed>=1500) { side=0; opposing=0; }
        if (opposing && now-last>100) opposing=0;
        if (!vote) return 0;
        if (!side || side==vote) {
            side=vote;
            confirmed=now;
            opposing=0;
            return side;
        }
        // A reversal requires at least 75% support and eight distinct
        // measurements spanning 400 ms, including small gaps between words.
        if (support*4>=total*3) {
            if (!opposing) first=now;
            last=now;
            ++opposing;
            if (opposing>=8 && now-first>=400) {
                side=vote;
                confirmed=now;
                opposing=0;
                switched=true;
                return side;
            }
        } else opposing=0;
        suppressed=true;
        return 0;
    }
};

// Motion needs a stable eye direction AND fresh microphone measurements.
// Each entry is one 20 ms frame, never a rendered or held eye position.
struct SoundStep {
    int8_t history[50]{};
    unsigned index{}, used{};
    uint32_t since{}, last_support{};
    int side{};

    bool update(uint32_t now,int accepted,int vote,bool suppressed) {
        if (suppressed || (side && (now-last_support>260 || (accepted && accepted!=side))))
            *this={};
        if (!side && accepted) {
            side=accepted;
            since=now;
            last_support=now;
        }
        if (!side) return false;
        history[index]=vote;
        index=(index+1)%50;
        if (used<50) ++used;
        if (vote==side) last_support=now;
        if (used<50 || now-since<1000 || now-last_support>120 || vote==-side)
            return false;
        unsigned same=0,total=0,covered=0;
        for (unsigned block=0;block<5;++block) {
            unsigned hits=0;
            for (unsigned i=0;i<10;++i) {
                int v=history[(index+10*block+i)%50];
                total+=v!=0;
                hits+=v==side;
            }
            same+=hits;
            covered+=hits>=3;
        }
        return covered>=4 && same>=18 && same*3>=total*2;
    }
};

struct Focus {
    SoundStep step{};
    DirectionLock lock{};
    // Eye-only rolling evidence. Ignore brief unvoiced gaps in speech.
    int8_t votes[20]{};
    unsigned index{}, used{}, minus{}, plus{}, middle{};
    int glance{};
    uint32_t glanced{};
    bool qualified{};
    int eye_vote{};
    uint32_t last{};
    int feed(uint32_t now, const Sample &s, float center=default_center) {
        if (now-last>70) *this={};
        last=now;
        qualified=s.valid && s.corr>=.35f && std::min(s.rms[0],s.rms[1])>=120 &&
            std::max(s.rms[0],s.rms[1])<=2*std::min(s.rms[0],s.rms[1]) &&
            !s.clipped[0] && !s.clipped[1] && std::abs(s.lag)<=2.5f;
        int vote=0;
        if (qualified) {
            const float offset=s.lag-center;
            const float distance=std::abs(offset);
            vote=distance<.18f ? 2 : offset>0 ? -1 : 1;
        }
        eye_vote=vote;
        int old=votes[index];
        votes[index]=vote;
        index=(index+1)%20;
        used=std::min(used+1,20u);
        minus+=(vote==-1)-(old==-1);
        plus+=(vote==1)-(old==1);
        middle+=(vote==2)-(old==2);
        const unsigned total=minus+plus+middle;
        const unsigned support=vote<0 ? minus : plus;
        const bool strong=used>=15 && total>=5 && (vote==1 || vote==-1) &&
                          support*3>=total*2;
        const int accepted=lock.update(now,strong ? vote : 0,support,total);
        if (accepted) {
            glance=accepted;
            glanced=now;
        }
        if (lock.suppressed || now-glanced>260 || (middle>=4 && middle*2>=total)) glance=0;
        // A calibration offset alone cannot supply a lateral motor vote.
        const int fresh=(vote==-1 || vote==1) && -s.lag*vote<.12f ? 2 : vote;
        const bool stable=step.update(now,accepted,fresh,lock.suppressed);
        return stable && glance==step.side ? glance*3 : glance*2;
    }
};

constexpr bool can_seek(uint32_t now, int level, uint32_t speech, uint32_t last,
                        bool fresh_empty, bool locked, bool blocked) {
    return fresh_empty && !locked && !blocked && (level==3 || level==-3) &&
           speech && now-speech<1600 && (!last || now-last>=8000);
}

// Only direction and timing cross tasks, never audio.
struct SoundFocus {
    std::atomic<unsigned> suppressed{}, switches{}, stable_frames{};
    std::atomic<unsigned> gate{}, cue{}, echo{}, speech{}, vacant{}, cost{}, measured{}, accepted{}, eligible{}, minus{}, plus{}, resets{}, peak{};
    Focus filter{};
    float center=default_center;
    unsigned previous{};
    void allow(bool on,bool motion=false) {
        // A permission change invalidates all audio evidence from the old mode.
        const unsigned mode=on ? (motion ? 3u : 1u) : 0u;
        unsigned g=gate.load();
        while ((g&3u)!=mode && !gate.compare_exchange_weak(g,((g+4u)&~3u)|mode)) {}
    }
    void playback(uint32_t now,const int16_t *pcm,size_t n) {
        for (size_t i=0;i<n;++i) if (std::abs(int(pcm[i]))>=96) {
            echo=now+500;
            break;
        }
    }
    bool quiet(uint32_t now) const {
        unsigned until=echo.load();
        return !until || int32_t(now-until)>=0;
    }
    // The capture task alone owns filter and previous.
    bool ready(uint32_t now) {
        unsigned g=gate.load();
        if (!(g&1) || !quiet(now)) {
            if (previous) ++resets;
            previous=0;
            cue=0;
            return false;
        }
        if (previous!=g) { filter={}; previous=g; cue=0; }
        return true;
    }
    void publish(uint32_t now,const Sample &s,unsigned us) {
        int level=filter.feed(now,s,center);
        if (std::abs(level)==3) {
            ++stable_frames;
            if (!(previous&2)) level=level<0 ? -2 : 2;
        }
        if (filter.lock.suppressed) ++suppressed;
        if (filter.lock.switched) ++switches;
        cost+=us;
        ++measured;
        if (us>peak) peak=us;
        if (s.valid) ++accepted;
        if (filter.qualified) {
            ++eligible;
            if (filter.eye_vote==-1) ++minus;
            if (filter.eye_vote==1) ++plus;
        }
        // 8 bits of gate generation, 21 bits of milliseconds, 3 bits of level.
        cue=level ? (previous<<24)|((now&0x1fffff)<<3)|unsigned(level+3) : 0;
    }
    int direction(uint32_t now) const {
        unsigned v=cue.load(),g=gate.load();
        if (!v || !(g&1) || (v>>24)!=(g&255) || !quiet(now) ||
            ((now-(v>>3))&0x1fffff)>100) return 0;
        return int(v&7)-3;
    }
};
inline SoundFocus sound;
}
