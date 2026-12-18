// SPDX-License-Identifier: Apache-2.0
#include "Interaction.hpp"
#include "Countdown.hpp"
#include "ToolReceipts.hpp"
#include "MotionPolicy.hpp"
#include "client_tools.hpp"
#include <cassert>
#include <cstdio>

int main(int argc, char **argv) {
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
