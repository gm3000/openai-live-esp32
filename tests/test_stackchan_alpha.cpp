// SPDX-License-Identifier: Apache-2.0
#include "ExpressionTool.hpp"
#include "TrackingPolicy.hpp"
#include "LiveFeedback.hpp"
#include "VolumeTool.hpp"
#include "client_tools.hpp"
#include <cassert>

using namespace stackchan;
using namespace stackchan::face;

static void volume_tests() {
    alpha_voice::Volume level;
    int output = 76, writes = 0;
    char reply[128]{};
    auto apply = [&](int next) {
        ++writes;
        output = next;
        return true;
    };
    auto run = [&](const char *args) { return level.run(args, reply, sizeof(reply), apply); };
    assert(!run(R"({"op":"up","value":0})"));
    assert(level.open(70) == 76);
    assert(run(R"({"op":"get","value":0})") && !writes && strstr(reply, "\"volume\":76"));
    assert(run(R"({"op":"down","value":0})") && output == 71);
    assert(run(R"({"op":"up","value":9})") && output == 80);
    assert(run(R"({"op":"up","value":50})") && output == 100);
    assert(run(R"({"op":"set","value":0})") && output == 0);
    assert(level.open(70) == 0 && writes == 4);
    assert(run(R"({"op":"up","value":0})") && output == 5);
    assert(run(R"({"op":"down","value":8})") && output == 0);
    assert(run(R"({"op":"set","value":60})") && output == 60);
    assert(run(R"({"value":60,"op":"set"})") && writes == 7);
    assert(!level.run(R"({"op":"up","value":5})", reply, sizeof(reply), [](int){return false;}));
    assert(level.open(70) == 60 && output == 60);
    for (auto bad : {"", "null", "{}", "[]", R"({"op":"up"})", R"({"op":"get","value":3})",
                     R"({"op":"set","value":false})", R"({"op":"set","value":-1})",
                     R"({"op":"set","value":101})", R"({"op":"set","value":42.3})",
                     R"({"op":"set","value":"60"})", R"({"op":"set","op":"set","value":80})",
                     R"({"op":"set","value":60,"extra":0})", R"({"op":"mute","value":0})",
                     R"({"op":"set\u0000bad","value":60})", R"({"op":"up","value":5}x)"})
        assert(!run(bad));
    assert(writes == 7 && level.level == 60);
    alpha_voice::Volume restart;
    assert(restart.open(70) == 76);

    std::string wire, tools = "[";
    for (int i = 0; i < 10; ++i) {
        if (i) tools += ",";
        tools += R"({"type":"function","name":"tool)" + std::to_string(i) + R"(","parameters":{}})";
        if (i == 8) assert(live_tools::configure((tools + "]").c_str(), true, wire));
    }
    assert(!live_tools::configure((tools + "]").c_str(), true, wire));
}

static void behavior_tests() {
    constexpr int low[]={20,20},high[]={1000,1000};
    std::string answer=R"({"beats":{)";
    for (auto name:behavior::names) {
        if(answer.back()!='{') answer+=',';
        answer+='"'+std::string(name)+R"(":[100,50,[32,12,50],[-20,9,0]])";
    }
    answer+="}}";
    assert(behavior::install(answer.data(),answer.size()));
    Expression e{};
    assert(parse_expression(R"({"gesture":"cheer","intensity":0.8,"duration_ms":4000,"emotion":"Surprise","then_emotion":"Happy","gaze":"auto","then_gaze":"center","carry_s":0})",e));
    assert(e.slot==behavior::index("cheer") && e.gesture==Gesture::Sequence);
    Override show{};
    show.accept(pack(e),100);
    assert(show.gesture==Gesture::Sequence && show.phase(100)==e.mood && show.phase(2100)==e.next);
    assert(!parse_expression(R"({"gesture":"cheer","intensity":1,"duration_ms":4000,"emotion":"Happy"})",e));
    for (int y=300;y<=570;++y) for(int p=688;p<=860;p+=2) {
        auto path=sequence_path(0,{y,p},435,661,low,high,100);
        if(!path.count) continue;
        assert(path.count==3 && path.delay==50 && path.hold[0]==50);
        for(unsigned n=0;n<path.count;++n) {
            assert(path.points[n].yaw>=307 && path.points[n].yaw<=563);
            assert(path.points[n].pitch>=693 && path.points[n].pitch<=853);
        }
        assert(path.points[2].yaw==y && path.points[2].pitch==p);
    }
    assert(sequence_path(0,{435,709},435,661,low,high,100).points[0].yaw==467);
    assert(sequence_path(0,{435,709},435,661,low,high,50).points[0].yaw==451);
    assert(!sequence_path(0,{435,692},435,661,low,high,100).count);
    assert(!sequence_path(0,{563,709},435,661,low,high,100).count);
    auto bad=answer;
    bad.replace(bad.find("[32"),3,"[42");
    assert(!behavior::install(bad.data(),bad.size()));
    assert(!sequence_path(0,{435,709},435,661,low,high,100).count);
    assert(!behavior::reached(435,450,436));
    assert(behavior::reached(435,450,446));
    assert(!behavior::reached(709,696,710));
    assert(behavior::reached(709,696,699));
    behavior::Rhythm rhythm{};
    assert(rhythm.update(1000,0,1,1000,"庆祝"));
    assert(!rhythm.update(1900,0,1,1200,"庆祝一下"));
    assert(!rhythm.update(2900,0,1,2200,"庆祝一下。"));
    assert(!rhythm.update(3900,0,2,2400,"… !"));
    assert(rhythm.update(3950,0,2,2600,"… !停"));
    assert(rhythm.update(4000,1));
    assert(!rhythm.update(4200,1));
    assert(!rhythm.update(5000,1,2,2700,"… !停下"));
    assert(rhythm.update(6100,1,3,0,"等一下"));
    assert(rhythm.update(6200,2,3,0,"等一下。"));
}

int main() {
    behavior_tests();
    volume_tests();
    constexpr int low[] = {20, 20}, high[] = {1000, 1000};
    const auto shake = [&](int y, int p, unsigned power = 80) {
        return gesture_path(Gesture::Shake, {y, p}, 435, 661, low, high, power);
    };
    // The same loaded resting pose can prevent both following and gestures.
    int y, p;
    assert(!tracking::bounded_step(degrees(457,435), degrees(692,661), {5,0}, y,p));
    assert(!shake(457,692).count);
    assert(shake(457,693).count == 3);
    assert(shake(457,709).points[0].yaw == 474);
    assert(!shake(563,709).count);
    assert(!shake(435,709,0).count);
    assert(shake(550,709).count == 3);
    for (int start=305; start<=565; ++start) {
        const int room=std::min(start-307,563-start);
        for (unsigned power : {1u,40u,80u,100u}) {
            const auto path=shake(start,709,power);
            if (room<8) {
                assert(!path.count);
                continue;
            }
            const auto nominal=shake(435,709,power).points[0].yaw-435;
            const int step=std::min(nominal,room);
            assert(path.count==3 && step>=8 && step<=19);
            assert(path.points[0].yaw==start+step && path.points[1].yaw==start-step);
            assert(path.points[2].yaw==start);
            for (unsigned i=0;i<path.count;++i) {
                const auto point=path.points[i];
                assert(point.pitch==709 && point.yaw>=307 && point.yaw<=563);
            }
        }
    }
    // A tighter factory limit always wins.
    const int factory_high[] = {445,850};
    auto limited=gesture_path(Gesture::Shake,{435,709},435,661,low,factory_high);
    assert(limited.count==3 && limited.points[0].yaw==445 && limited.points[1].yaw==425);
    assert(!gesture_path(Gesture::Shake,{438,709},435,661,low,factory_high).count);
    // A small shake can pass all three generic arrival checks without moving.
    assert(arrived(435,448,0) && arrived(435,422,0) && arrived(435,435,0));
    assert(!shake_complete(435,435,435,435));
    assert(!shake_complete(435,448,435,435));
    assert(!shake_complete(435,448,422,424));
    assert(!shake_complete(435,448,422,449));
    assert(shake_complete(435,448,422,436));
    assert(shake_complete(435,439,431,435));

    using namespace alpha_voice;
    static_assert(speaker_level(0)==0 && speaker_level(70)==76);
    static_assert(speaker_level(78)==80 && speaker_level(93)==93);
    for (int volume=0; volume<=100; ++volume) {
        const int boosted=speaker_level(volume);
        assert(boosted>=volume && boosted-volume<=6);
        assert(boosted<=80 || boosted==volume);
    }
    assert(!motion_hint("Expression accepted. No gesture requested."));
    assert(!motion_hint("Expression accepted. Gesture sequence completed, torque released."));
    assert(strstr(motion_hint("Face only. Gesture skipped: travel limit."),"回正"));
    assert(strstr(motion_hint("Expression accepted. Gesture skipped: gesture_rate_limit retry_after_s=5"),"间隔"));
    assert(strstr(motion_hint("Shake incomplete. Torque released."),"摇头"));
    assert(strstr(motion_hint("Expression accepted. Gesture skipped: actions_disabled."),"动作"));
    assert(!motion_hint(nullptr));
}
