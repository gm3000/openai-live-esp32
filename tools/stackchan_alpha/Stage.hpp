// SPDX-License-Identifier: Apache-2.0
#pragma once
#include "../../examples/stackchan/main/ExpressionTool.hpp"
#include <mutex>
#include <cstdio>
#include <cstring>
#include <memory>

namespace stackchan::stage {
using face::Mood;
enum Kind { Face, Story, Number, Quiz, Choices, Score, Progress, Card, Math, Answer, Guess, Try, Reset, WatchStart, WatchStop, WatchStatus };
inline constexpr const char *ops[]={"face","story","number","quiz","choices","score","progress","card","math","answer","guess","try","reset","watch_start","watch_stop","watch_status"};

struct Stopwatch {
    bool running=false, recorded=false;
    int64_t start=0, elapsed=0, until=0;
    int64_t read(int64_t now) const { return running ? now-start : elapsed; }
    bool visible(int64_t now) const { return running || now<until; }
    void apply(Kind op,int64_t now) {
        if (op==WatchStart && !running) {
            start=now;
            running=true;
            recorded=true;
            until=0;
        } else if (op==WatchStop && running) {
            elapsed=now-start;
            running=false;
            until=now+5000;
        }
    }
};
#ifdef STACKCHAN_MOON13
static_assert(Quiz==3 && Choices==4 && Progress==6);

#endif
struct Scene {
    Kind kind=Face;
    char title[45]{}, text[89]{};
    int value=0;
    Mood beats[6]{};
    unsigned count=0, slot=behavior::slots, later=behavior::slots;
    bool panel() const { return kind>Story; }
};
inline bool copy(char *out,const cJSON *v,unsigned limit) {
    if (!cJSON_IsString(v)) return false;
    unsigned count=0;
    for (auto p=(const unsigned char*)v->valuestring; *p; ++p)
        if (*p<32 || ((*p&192)!=128 && ++count>limit)) return false;
    if (strlen(v->valuestring)>4*limit) return false;
    strcpy(out,v->valuestring);
    return true;
}
inline bool parse(const char *args, Scene &s) {
    if (!args || strstr(args,"\\u0000")) return false;
    std::unique_ptr<cJSON,decltype(&cJSON_Delete)> root(cJSON_ParseWithOpts(args,nullptr,true),cJSON_Delete);
    if (!cJSON_IsObject(root.get()) || cJSON_GetArraySize(root.get())!=4) return false;
    auto field=[&](const char *name){return cJSON_GetObjectItemCaseSensitive(root.get(),name);};
    auto op=field("op"), v=field("value");
    if (!cJSON_IsString(op)||!cJSON_IsNumber(v)||v->valuedouble!=v->valueint||
        v->valueint < -9999 || v->valueint>99999) return false;
    unsigned k=0;
    while (k<=WatchStatus && strcmp(op->valuestring,ops[k])) ++k;
    if (k>WatchStatus) return false;
    s={};
    s.kind=Kind(k);
    s.value=v->valueint;
    if (!copy(s.text,field("text"),22)) return false;
    if (s.kind!=Story) {
        if (!copy(s.title,field("title"),11)) return false;
        if (k==Progress && (s.value<0 || s.value>100)) return false;
        return (k!=Quiz && k!=Choices && k!=Card) || *s.title || *s.text;
    }
    if (s.value<4 || s.value>24 || !cJSON_IsString(field("title"))) return false;
    if (strcmp(s.text,"none") && *s.text) {
        std::string_view actions(s.text);
        auto sep=actions.find(',');
        s.slot=behavior::index(actions.substr(0,sep));
        if (sep!=actions.npos) {
            auto tail=actions.substr(sep+1);
            while (!tail.empty() && tail.front()==' ') tail.remove_prefix(1);
            s.later=behavior::index(tail);
            if (s.value<16 || s.later>=behavior::slots) return false;
        }
        if (s.slot>=behavior::slots) return false;
    }
    std::string_view list(field("title")->valuestring);
    for (;;) {
        auto pos=list.find(',');
        auto name=list.substr(0,pos);
        while (!name.empty() && name.front()==' ') name.remove_prefix(1);
        unsigned i=0;
        while (i<face::mood_count && name!=face::palette[i].name) ++i;
        if (i==face::mood_count || s.count>=6) return false;
        s.beats[s.count++]=Mood(i);
        if (pos==list.npos) return s.count>=2;
        list.remove_prefix(pos+1);
    }
}

struct Game {
    int points=0, rounds=0, expected=0;
    bool waiting=false, guessing=false;
    unsigned attempts=0;
    bool apply(Scene &s,unsigned random) {
        if (s.kind==Guess) {
            waiting=false;
            guessing=true;
            expected=1+int(random%100);
            attempts=0;
            strcpy(s.title,"猜数字");
            strcpy(s.text,"从 1 到 100");
            return true;
        }
        if (s.kind==Try) {
            if (!guessing || s.value<1 || s.value>100) return false;
            ++attempts;
#ifdef STACKCHAN_MOON13
            const int cmp=sc_compare(s.value,expected);
            guessing=cmp!=0;
            strcpy(s.title,cmp<0?"小了":cmp>0?"大了":"猜对了");
#else
            guessing=expected!=s.value;
            strcpy(s.title,s.value<expected?"小了":s.value>expected?"大了":"猜对了");
#endif
            snprintf(s.text,sizeof s.text,"第 %u 次    %d",attempts,s.value);
            return true;
        }
        if (s.kind==Math) {
            const char *p=s.title;
            auto number=[&](int &n) {
                while (*p==' ') ++p;
                if (*p<'0'||*p>'9') return false;
                n=*p++-'0';
                if (*p>='0'&&*p<='9') n=n*10+*p++-'0';
                while (*p==' ') ++p;
                return true;
            };
            int a,b;
            if (!number(a)||(*p!='+'&&*p!='-')) return false;
            const char sign=*p++;
            if (!number(b)||*p) return false;
#ifdef STACKCHAN_MOON13
            expected=sc_math(a,b,sign=='-');
#else
            expected=sign=='+' ? a+b : a-b;
#endif
            waiting=true;
            snprintf(s.title,sizeof s.title,"%d %c %d = ?",a,sign,b);
            snprintf(s.text,sizeof s.text,"第 %d 题",rounds+1);
        } else if (s.kind==Answer) {
            if (!waiting) return false;
            waiting=false;
            ++rounds;
#ifdef STACKCHAN_MOON13
            points=sc_points(points,s.value,expected);
#else
            points+=expected==s.value;
#endif
            snprintf(s.title,sizeof s.title,"%s",expected==s.value?"答对了":"再接再厉");
            snprintf(s.text,sizeof s.text,"答案 %d    得分 %d/%d",expected,points,rounds);
        } else if (s.kind==Reset) {
            *this={};
            s={};
        } else waiting=false;
        guessing=false;
        return true;
    }
};

// GUI publishes a single expiring ticket to the existing motion worker.
inline std::atomic<unsigned> epoch{}, ticket{};
void move(unsigned id);
struct Player {
    Scene scene{};
    Game game{};
    uint32_t since=0,last=0,elapsed=0;
    bool started=false,paused=false;
    const char *ended=nullptr;
    unsigned phase=0;
    unsigned revision=0;
    void clear(const char *reason="replaced") {
        ended=reason;
        ++epoch;
        ticket=0;
        scene={};
        ++revision;
    }
    bool submit(Scene s,uint32_t now,bool enabled,unsigned random=0) {
        if (!game.apply(s,random)) return false;
        clear();
        if (!enabled) s.later=s.slot=behavior::slots;
        scene=s;
        since=last=now;
        elapsed=0;
        started=paused=false;
        phase=0;
        ended=nullptr;
        return true;
    }
    uint32_t panel_ms() const {
        const auto k=scene.kind;
#ifdef STACKCHAN_MOON13
        // Only scalar functions without MoonBit heap objects or global state.
        static const bool ready=sc_probe()==13;
        if (ready) return sc_panel_ms(k,scene.value,game.waiting || game.guessing);
#endif
        const bool waiting=game.waiting || game.guessing || k==Quiz || k==Choices ||
                           (k==Progress && scene.value<100);
        return waiting ? 45000u : 5000u;
    }
    void dismiss_panel(const char *reason) {
        if (!scene.panel()) return;
        game.guessing=game.waiting=false;
        clear(reason);
    }
    int tick(uint32_t now,bool live,bool active,bool interrupted,bool speaking,bool blocked,bool enabled) {
        if (!live) game={};
        if (scene.kind==Face) return -1;
        if (!live || blocked || (scene.panel() && now-since>=panel_ms())) {
            game.guessing=game.waiting=false;
            clear(!live?"disconnected":blocked?"overlay":"expired");
            return -1;
        }
        if (scene.kind!=Story) return -1;
        const auto gap=now-last;
#ifdef STACKCHAN_MOON13
        const int state=sc_state(now-since,scene.value*1000,gap,started);
        const char *stop=!active?"inactive":interrupted?"interrupted":
            state==1?"deadline":state==2?"silence":nullptr;
#else
        const char *stop=!active?"inactive":interrupted?"interrupted":
            now-since>=uint32_t(scene.value+12)*1000?"deadline":
            gap>uint32_t(started?8500:5000)?"silence":nullptr;
#endif
        if (stop) {
            clear(stop);
            return -1;
        }
        // A long break relaxes the face without losing the remaining beats.
        // Never replay motor cues after a gap, even if speech resumes.
#ifdef STACKCHAN_MOON13
        if (state==3 && !paused) {
#else
        if (started && gap>1800 && !paused) {
#endif
            paused=true;
            ++epoch;
            ticket=0;
            scene.later=behavior::slots;
        }
        if (paused && !speaking) return -1;
        if (speaking) paused=false;
        if (!enabled && scene.slot<behavior::slots) {
            ++epoch;
            ticket=0;
            scene.later=scene.slot=behavior::slots;
        }
        if (!started && !speaking) return -1;
        if (!started) {
            started=true;
#ifdef STACKCHAN_MOON13
            if (sc_cue(elapsed,speaking,true,enabled)==1 && scene.slot<behavior::slots)
#else
            if (scene.slot<behavior::slots)
#endif
                ticket=(epoch.load()<<8)|(scene.slot+1);
        } else if (speaking) elapsed+=std::min<uint32_t>(100,now-last);
        if (speaking) last=now;
#ifdef STACKCHAN_MOON13
        if (sc_cue(elapsed,speaking,false,enabled)==2 && scene.later<behavior::slots) {
#else
        if (speaking && elapsed>=12000 && scene.later<behavior::slots) {
#endif
            ticket=(epoch.load()<<8)|(scene.later+1);
            scene.later=behavior::slots;
        }
#ifdef STACKCHAN_MOON13
        const int next=sc_beat(elapsed,scene.value*1000,scene.count);
        if (next<0) { clear("complete"); return -1; }
        phase=unsigned(next);
#else
        if (elapsed>=unsigned(scene.value)*1000) { clear("complete"); return -1; }
        // The requested duration includes narration pauses. Bound the time
        // spent waiting for each transition, then hold the final expression.
        const unsigned interval=std::min(3500u,unsigned(scene.value)*1000/scene.count);
        phase=std::min(scene.count-1,unsigned(elapsed)/interval);
#endif
        return int(scene.beats[phase]);
    }
};
} // namespace stackchan::stage
