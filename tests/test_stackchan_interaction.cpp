// SPDX-License-Identifier: Apache-2.0
#include "../tools/stackchan_alpha/AudioPriority.hpp"
#include "../tools/stackchan_alpha/AudioTrial.hpp"
#include "Interaction.hpp"
#include "../tools/stackchan_alpha/VisionWindow.hpp"
#include "Countdown.hpp"
#include "../tools/stackchan_alpha/PhotoPixels.hpp"
#include "../tools/stackchan_alpha/GrayPixels.hpp"
#include "ToolReceipts.hpp"
#include "MotionPolicy.hpp"
#include "client_tools.hpp"
#include <cassert>
#include <cstdio>

int main(int argc, char **argv) {
    {
        using T=alpha_vision::AudioTrial;
        T t;
        uint32_t base=UINT32_MAX-5000;
        assert(t.phase(base,true)==T::Normal);
        t.arm(base,true);
        for (unsigned i=0;i<5;++i) {
            assert(t.phase(base+i*T::period,true)==T::Phase(i+1));
            assert(t.phase(base+(i+1)*T::period-1,true)==T::Phase(i+1));
        }
        assert(t.phase(base+5*T::period,true)==T::Normal);
        t.arm(60000,true);
        assert(t.phase(60000,true)==T::Normal);
        T stop;
        stop.arm(0,true);
        assert(stop.phase(5000,false)==T::Normal && stop.phase(20000,true)==T::Normal);
        T off;
        off.arm(0,false);
        assert(off.phase(100,true)==T::Normal);
    }
    {
        using alpha_vision::copy_luma;
        constexpr size_t n=320*240;
        static uint8_t packed[2*n], gray[n+1];
        for (unsigned i=0; i<2*n; ++i) packed[i]=uint8_t(i*17);
        gray[n]=0x5a;
        for (bool uyvy : {false,true}) {
            assert(copy_luma(packed,2*n,2*n,320,240,uyvy,gray,n));
            for (size_t i=0; i<n; ++i) assert(gray[i]==packed[2*i+uyvy]);
            assert(gray[n]==0x5a);
        }
        assert(!copy_luma(packed,2*n-1,2*n,320,240,false,gray,n));
        assert(!copy_luma(packed,2*n,2*n-1,320,240,false,gray,n));
        assert(!copy_luma(packed,2*n,2*n,320,240,false,gray,n-1));
        assert(!copy_luma(packed,2*n,2*n,240,320,false,gray,n));
    }
    {
        using P=alpha_vision::AudioPriority;
        P p;
        assert(p.update(true,0,0,0,0,0)==0);
        assert(p.update(true,250,0,1,0,0)==1);
        assert(p.update(true,500,0,1,1,0)==2 && p.events==1);
        assert(p.update(true,4499,0,1,1,0)==2);
        assert(p.update(true,4500,0,1,1,0)==1);
        assert(p.update(true,8500,0,1,1,0)==0);
        assert(p.update(true,9000,1,1,1,0)==2 && p.events==2);
        assert(p.update(false,9010,1,1,1,0)==0);
        assert(p.update(true,0xfffffff0u,0,0,0,0)==0);
        assert(p.update(true,0xfffffff8u,0,0,0,3)==2);
        assert(p.update(true,4000,0,0,0,3)==1);
        assert(P::interval(false,2)==145 && P::interval(true,0)==245);
        assert(P::interval(true,2)>P::interval(true,1));
    }
    {
        using W=alpha_vision::VisionWindow;
        W w;
        alpha_vision::PendingFrame f{};
        w.frames[w.size++]={1,0,0,10,30};
        w.frames[w.size++]={2,0,400,450,480};
        assert(w.full());
        assert(w.receive(1,678,true,f)==W::Drop && w.slow==1 && !w.broken());
        assert(w.receive(2,700,true,f)==W::Use && f.id==2);
        w.frames[w.size++]={3,0,800,800,830};
        w.expire(2000);
        assert(w.expired==1 && !w.broken());
        w.frames[w.size++]={4,0,2040,2050,2060};
        assert(w.receive(3,2100,true,f)==W::Ignore && w.size==1);
        assert(w.receive(4,2180,true,f)==W::Use && w.strikes==0);
        for(unsigned i=0;i<3;++i) {
            assert(!w.broken());
            w.frames[w.size++]={5+i,0,0,0,0};
            w.expire(1201);
        }
        assert(w.broken());
        W order;
        order.frames[order.size++]={UINT32_MAX,0,0,0,0};
        order.frames[order.size++]={0,0,0,0,0};
        assert(order.receive(0,100,true,f)==W::Use);
        assert(order.receive(UINT32_MAX,110,true,f)==W::Ignore);
    }
    static_assert(!hybrid::motion_allowed(false, true));
    static_assert(!hybrid::motion_allowed(true, false));
    static_assert(!hybrid::motion_allowed(false, false));
    static_assert(hybrid::motion_allowed(true, true));
    using Receipts = hybrid::ToolReceipts;
    Receipts audit;
    Receipts::Entry records[Receipts::Count]{};
    assert(hybrid::tool_tag("call_1") == 0x970624995ebfe0a9ULL);
    audit.add("call_1","set_expression",true,"Expression accepted. Gesture skipped: actions_disabled.",500);
    audit.add("call_2","set_expression",true,"Silent face queued",1000);
    audit.add("call_3","set_view",true,"VIEW requested.",100);
    audit.add("call_4","set_expression",true,"Expression accepted.",20);
    audit.add("call_5","countdown",false,"Invalid.",2);
    audit.copy(records);
    assert(records[0].status == Receipts::Skipped && records[0].elapsed_us == 500);
    assert(records[1].status == Receipts::Queued && records[2].status == Receipts::Requested);
    assert(records[3].status == Receipts::Accepted && records[4].status == Receipts::Failed);
    for (int i=0;i<8;++i) audit.add("call_6","set_tracking",true,"",100);
    audit.copy(records);
    for (auto entry : records) assert(entry.status==Receipts::Ok);
    uint8_t yuyv[] = {16,128,235,128,81,90,81,240};
    uint8_t uyvy[] = {128,16,128,235,90,81,240,81};
    assert(!alpha_vision::photo_pixels(nullptr, 4, false));
    assert(!alpha_vision::photo_pixels(yuyv, 7, false));
    assert(alpha_vision::photo_pixels(yuyv, sizeof yuyv, false));
    assert(alpha_vision::photo_pixels(uyvy, sizeof uyvy, true));
    assert(!memcmp(yuyv, uyvy, sizeof yuyv));
    assert(!yuyv[0] && !yuyv[1] && yuyv[2]==255 && yuyv[3]==255);
    assert(yuyv[4]==0xf8 && !yuyv[5] && yuyv[6]==0xf8 && !yuyv[7]);
    hybrid::Countdown timer;
    char out[128]{};
    using Timer = hybrid::Countdown;
    auto ask = [&](const char *request,int64_t now) {
        return timer.request(request,now,out,sizeof out);
    };
    assert(!ask(R"({"op":"start","seconds":6000})",10));
    assert(!ask(R"({"op":"start","seconds":0.1})",10));
    assert(!ask(R"({"op":"start","seconds":1,"extra":true})",10));
    assert(ask(R"({"op":"start","seconds":65})",100));
    assert(!ask(R"({"op":"start","seconds":6})",500));
    assert(timer.read(1099).seconds==65 && timer.read(1100).seconds==64);
    assert(ask(R"({"op":"pause","seconds":0})",1500));
    assert(timer.read(70000).phase==Timer::Paused && timer.read(70000).seconds==64);
    assert(ask(R"({"op":"resume","seconds":0})",70000));
    assert(timer.read(133599).seconds==1);
    assert(timer.read(133600).phase==Timer::Finished);
    assert(timer.read(138600).phase==Timer::Idle);
    assert(ask(R"({"op":"start","seconds":5999})",5000000000LL));
    assert(ask(R"({"op":"cancel","seconds":0})",5000000001LL));
    assert(!timer.read(5000000001LL).total);
    std::string wire;
    assert(live_tools::configure(stackchan::TOOLS_JSON, true, wire));
    for (const char *name : {"countdown","set_view", "set_actions", "set_tracking", "set_expression",
                             "look_at", "center_head", "get_head_pose"}) {
        assert(hybrid::allowed(name));
        assert(live_tools::declared(wire, name));
    }
    assert(live_tools::declared(wire, "capture_photo"));
    assert(!live_tools::declared(wire, "get_current_view"));
    for (const char *name : {"capture_photo", "web_search", "local_follow", "drive", ""})
        assert(!hybrid::allowed(name));
    assert(!hybrid::allowed(nullptr));

    live_config_t cfg{};
    cfg.model = "gpt-live-1.1";
    cfg.voice = "marin";
    cfg.wake_on_speech = true;
    cfg.idle_timeout_s = 30;
    cfg.instructions = hybrid::instructions;
    cfg.responses_model = "gpt-6-luna";
    cfg.responses_instructions = hybrid::responses;
    cfg.responses_tools_json = wire.c_str();
    cfg.responses_web_search = true;
    cfg.send = [](void *, const char *, size_t) { return 0; };
    live_session_t *session = nullptr;
    assert(live_session_create(&cfg, &session) == LIVE_OK);
    char offer[LIVE_MAX_JSON_BYTES];
    assert(live_session_offer(session, "v=0\r\n", offer, sizeof(offer)) == LIVE_OK);
    assert(strstr(offer, "\"type\":\"web_search\""));
    assert(live_session_destroy(session) == LIVE_OK);
    if (argc == 2 && !strcmp(argv[1], "--offer")) puts(offer);
}
