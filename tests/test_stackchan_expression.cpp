#include "ExpressionBlend.hpp"
#include "client_tools.hpp"
#include <cassert>
#include <string>
using namespace stackchan;
using namespace stackchan::face;

int main() {
  assert(!gestures_enabled.load());
  assert(!pending.load());
  std::string wire;
  assert(live_tools::configure(TOOLS_JSON, true, wire));
  assert(live_tools::declared(wire, "set_actions"));
  assert(live_tools::declared(wire, "set_tracking"));
  assert(!live_tools::declared(wire, "enable_tracking"));
  assert(!live_tools::declared(wire, "enable_actions"));
  assert(wire.size() < 4096);
  assert(control_request("set_actions") == Control::Actions);
  assert(control_request("set_tracking") == Control::Tracking);
  assert(control_request("disable_tracking") == Control::Neither);
  assert(control_request(nullptr) == Control::Neither);
  bool on = false;
  assert(parse_enabled(R"({"enabled":true})", on) && on);
  assert(parse_enabled(R"({"enabled":true})", on) && on);
  assert(parse_enabled(R"({ "enabled" : false })", on) && !on);
  assert(!parse_enabled(nullptr, on));
  for (auto bad : {"", "null", "[]", "{}", "{}{}", "{", R"({"enabled":1})",
                   R"({"enabled":"true"})", R"({"enabled":null})",
                   R"({"Enabled":true})", R"({"enabled":true,"enabled":false})",
                   R"({"enabled":true,"other":0})", R"({"enabled\u0000":true})"})
    assert(!parse_enabled(bad, on) && !on);
  assert(live_tools::declared(wire, "set_expression"));
  assert(live_tools::declared(wire, "capture_photo"));
  assert(live_tools::declared(wire, "look_at"));
  live_config_t cfg{};
  cfg.model = "gpt-live-1.1";
  cfg.responses_model = "gpt-6-luna";
  cfg.responses_tools_json = wire.c_str();
  cfg.responses_web_search = true;
  cfg.send = [](void *, const char *, size_t) { return 0; };
  live_session_t *session = nullptr;
  assert(live_session_create(&cfg, &session) == LIVE_OK);
  char offer[LIVE_MAX_JSON_BYTES];
  assert(live_session_offer(session, "v=0\r\n", offer, sizeof(offer)) == LIVE_OK);
  assert(strstr(offer, "set_actions") && strstr(offer, "set_tracking"));
  assert(strstr(offer, "set_expression") && strstr(offer, "web_search"));
  assert(live_session_destroy(session) == LIVE_OK);
  Expression e;
  for (unsigned i = 0; i < mood_count; ++i) {
    const std::string json = std::string(R"({"emotion":")") + palette[i].name +
        R"(","gesture":"none","duration_ms":4000,"intensity":0.8})";
    assert(wire.find(palette[i].name) != std::string::npos);
    assert(parse_expression(json.c_str(), e));
    assert(e.mood == Mood(i) && e.intensity == 80 && e.duration == 4000);
    Override state;
    state.accept(pack(e), UINT32_MAX - 100);
    assert(state.valid(3898) && !state.valid(3899));
    assert(state.mood == Mood(i) && state.intensity == 80);
  }
  assert(!chat_active.load());
  assert(can_react(true, false, false));
  assert(!can_react(false, false, false));
  assert(!can_react(true, true, false));
  assert(!can_react(true, false, true));
  struct Choice { const char *name; Gesture gesture; };
  const Choice choices[] = {
      {"nod", Gesture::Nod}, {"shake", Gesture::Shake}, {"bow", Gesture::Bow},
      {"glance_left", Gesture::Left}, {"glance_right", Gesture::Right},
      {"micro_nod", Gesture::MicroNod}, {"look_back_left", Gesture::LookBackLeft},
      {"look_back_right", Gesture::LookBackRight}, {"ponder", Gesture::Ponder}, {"lift", Gesture::Lift}};
  for (auto choice : choices) {
    const std::string json = std::string(R"({"emotion":"Calm","gesture":")") +
        choice.name + R"(","duration_ms":4000,"intensity":0.8})";
    assert(wire.find(choice.name) != std::string::npos);
    assert(parse_expression(json.c_str(), e) && e.gesture == choice.gesture);
    Override decoded;
    decoded.accept(pack(e), 0);
    assert(decoded.gesture == choice.gesture && decoded.mood == Mood::Calm);
  }
  assert(!parse_expression(R"({"emotion":"Happy","gesture":"auto","duration_ms":4000,"intensity":1})", e));
  assert(parse_expression(R"({"emotion":"Calm","gesture":"shake","duration_ms":1000,"intensity":0})", e));
  assert(e.gesture == Gesture::Shake);
  assert(parse_expression(R"({"emotion":"Happy","gesture":"none","duration_ms":8000,"intensity":1})", e));
  assert(e.gesture == Gesture::None);
  for (const char *bad : {
        "{}", "[]", "null", "{",
        R"({"emotion":"Happy","gesture":"spin","duration_ms":4000,"intensity":1})",
        R"({"emotion":"Fake","gesture":"auto","duration_ms":4000,"intensity":1})",
        R"({"emotion":"Happy","gesture":"nod","duration_ms":4000.5,"intensity":1})",
        R"({"emotion":"Happy","gesture":"nod","duration_ms":8001,"intensity":1})",
        R"({"emotion":"Happy","gesture":"nod","duration_ms":999,"intensity":1})",
        R"({"emotion":"Happy","gesture":"nod","duration_ms":4000,"intensity":1.1})",
        R"({"emotion":"Happy","gesture":"nod","duration_ms":4000,"intensity":-1})",
        R"({"emotion":"Happy","gesture":"nod","duration_ms":4000,"intensity":1,"gesture":"none"})",
        R"({"emotion":"Happy","gesture":"nod","duration_ms":4000,"intensity":1,"yaw":20})",
        R"({"emotion":"Happy\u0000","gesture":"nod","duration_ms":4000,"intensity":1})"})
    assert(!parse_expression(bad, e));
  assert(parse_expression(R"({"emotion":"Curious","gesture":"listen_next","duration_ms":2000,"intensity":0.4})", e));
  const unsigned queued = pack(e);
  Listening listen;
  listen.queue(queued,100);
  assert(!listen.update(200,true,false,true));
  assert(!listen.update(400,true,true,false));
  assert(listen.update(1100,true,true,false)==queued);
  assert(!listen.update(1900,true,true,false));
  listen.queue(queued,UINT32_MAX-90);
  assert(!listen.update(26000,true,true,false) && !listen.value);
  listen.queue(queued,100);
  assert(!listen.update(200,false,true,false) && !listen.value);
  listen.queue(queued,100);
  assert(!listen.update(300,true,true,false));
  assert(!listen.update(700,true,false,true) && !listen.value);
#ifdef STACKCHAN_HYBRID
  const std::string plan = R"({"emotion":"Thinking","gesture":"none","intensity":0.8,"duration_ms":4000,"gaze":"up_left","then_emotion":"Happy","then_gaze":"focus","carry_s":30})";
  assert(parse_expression(plan.c_str(), e));
  Override sequence;
  constexpr uint32_t origin = UINT32_MAX - 2200;
  sequence.accept(pack(e),origin);
  assert(sequence.direction(origin+1999)==Gaze::UpLeft);
  assert(sequence.phase(origin+1999)==Mood::Thinking);
  assert(sequence.phase(origin+2000)==Mood::Happy);
  assert(sequence.direction(origin+2000)==Gaze::Focus);
  assert(sequence.direction(origin+4000)==Gaze::Auto);
  assert(sequence.strength(origin+3999)==80);
  assert(sequence.strength(origin+4000)==30);
  assert(sequence.strength(origin+19000)==15);
  assert(!sequence.strength(origin+34000) && !sequence.valid(origin+34000));
  for (auto wrong : {"up_left_extra", "Up_Left", "motor"}) {
    auto invalid = plan;
    invalid.replace(invalid.find("up_left"),7,wrong);
    assert(!parse_expression(invalid.c_str(), e));
  }
  for (auto wrong : {"-1","31","15.5","null","true"}) {
    auto invalid = plan;
    invalid.replace(invalid.rfind("30"),2,wrong);
    assert(!parse_expression(invalid.c_str(), e));
  }
  assert(!parse_expression((plan.substr(0,plan.size()-1)+R"(,"gaze":"center"})").c_str(),e));
  for (unsigned g=0; g<8; ++g) {
    const auto aim = direct(Gaze(g),{1,2},{-7,6});
    assert(std::abs(aim.x)<=16 && std::abs(aim.y)<=10);
    if (g==unsigned(Gaze::Focus)) assert(aim.x==-7 && aim.y==6);
    if (g==unsigned(Gaze::Center)) assert(!aim.x && !aim.y);
    if (g==unsigned(Gaze::UpLeft)) assert(aim.x>0 && aim.y<0);
    for (unsigned tail=0; tail<4; ++tail) {
      Expression both{Mood::Sleep, Gesture::LookBackRight, 8000, 100, Gaze(g), Gaze(7-g), Mood::Shy, tail};
      sequence.accept(pack(both),100);
      assert(sequence.gesture == both.gesture && sequence.duration==8000 && sequence.intensity==100);
      assert(sequence.direction(100)==both.gaze && sequence.direction(4100)==both.next_gaze);
      assert(sequence.phase(100)==both.mood && sequence.phase(4100)==both.next);
      assert(sequence.fade==tails[tail]*1000);
    }
  }
  auto preselect = plan;
  preselect.replace(preselect.find("none"),4,"listen_nod");
  assert(parse_expression(preselect.c_str(),e) && !e.tail);
  assert(e.gesture==Gesture::ListenNod);
  NodTicket gate_nod;
  assert(!gate_nod.arm(false));
  auto id = gate_nod.arm(true);
  listen.queue(pack(e),10,id);
  assert(!listen.update(20,true,true,false));
  assert(!listen.update(900,true,true,false));
  assert(listen.ticket==id && listen.update(1530,true,true,false)==pack(e));
  assert(!listen.update(2000,true,true,false));
  gate_nod.signal(id,1530);
  assert(gate_nod.take(1650)==id && !gate_nod.take(1651));
  id=gate_nod.arm(true);
  gate_nod.cancel();
  gate_nod.signal(id,2000);
  assert(!gate_nod.take(2001));
  id=gate_nod.arm(true);
  gate_nod.signal(id,UINT32_MAX-200);
  assert(!gate_nod.take(300));
  listen.queue(pack(e),0,id);
  assert(!listen.update(200,true,true,false));
  assert(!listen.update(1800,true,true,false) && !listen.ticket);
  listen.queue(pack(e),0,id);
  listen.queue(queued,100);
  assert(!listen.ticket);
  assert(wire.find("listen_nod")!=std::string::npos);
  assert(wire.find("then_gaze")!=std::string::npos);
#else
  assert(wire.find("then_gaze")==std::string::npos);
  assert(!parse_expression(R"({"emotion":"Calm","gesture":"listen_nod","duration_ms":4000,"intensity":1})",e));
#endif
  constexpr auto gentle = smile_eyes(Mood::Happy, 30, 100);
  constexpr auto full = smile_eyes(Mood::Happy, 90, 100);
  static_assert(gentle.opacity == 255 && full.opacity == 255);
  static_assert(gentle.half_angle < full.half_angle && gentle.stroke < full.stroke);
  static_assert(smile_eyes(Mood::Happy, 0, 100).opacity == 0);
  static_assert(smile_eyes(Mood::Happy, 90, 0).opacity == 0);
  static_assert(smile_eyes(Mood::Calm, 90, 100).opacity == 0);
  static_assert(smile_eyes(Mood::Laugh, 45, 100).opacity == 255);
  Blend blend;
  for (unsigned t=0;t<=300;t+=30) blend.step(t,Mood::Happy,80,true);
  assert(blend.amount == 80 && blend.mood == Mood::Happy);
  blend.step(330,Mood::Sad,50,true);
  assert(blend.mood == Mood::Happy && blend.amount < 80);
  for (unsigned t=360;t<=930;t+=30) blend.step(t,Mood::Sad,50,true);
  assert(blend.amount == 50 && blend.mood == Mood::Sad);
  blend.step(950,Mood::Sad,50,false);
  assert(!blend.amount && blend.mood == Mood::Calm);
  assert(lead(Gesture::Left,50,80)>0 && lead(Gesture::Right,50,80)<0);
  assert(!lead(Gesture::Right,600,80));
  for (int step=0;step<=40;step++)
    assert(gesture_duration(step,0,40,4000)>=duration_ms(step,0));
  Cooldown gate;
  assert(gate.reserve(0));
  assert(gate.remaining_seconds(0) == 8);
  assert(gate.remaining_seconds(1000000) == 7);
  assert(!gate.reserve(7999999));
  assert(gate.remaining_seconds(7999999) == 1);
  assert(gate.remaining_seconds(8000000) == 0);
  assert(gate.reserve(8000000));

  const int low[] = {20, 20}, high[] = {1000, 1000};
  const Point rest{432, 706};
  assert(!nod_complete(721, 714, 715, 714)); // V0.9.3.2: down only
  assert(!nod_complete(721, 721, 727, 721));
  assert(!nod_complete(721, 714, 722, 715)); // fell back after release
  assert(nod_complete(721, 714, 721, 720));
  for (auto nod : {Gesture::MicroNod, Gesture::Nod}) {
    for (unsigned strength : {1u, 40u, 100u}) {
      for (int p = 689; p <= 855; ++p) {
        auto path = gesture_path(nod, {457, p}, 435, 661, low, high, strength, true);
        if (p < 693 + 8 || p > 853 - 6) {
          assert(!path.count);
          continue;
        }
        assert(path.count == 3 && path.points[0].pitch <= p - 8);
        assert(path.points[1].pitch == p + 6 && path.points[2].pitch == p);
        unsigned total = 0;
        int previous = p;
        for (auto point : path.points) {
          assert(point.yaw == 457 && point.pitch >= 693 && point.pitch <= 853);
          total += gesture_duration(0, point.pitch - previous, strength, 8000);
          previous = point.pitch;
        }
        assert(total <= 3500);
      }
    }
    const int limited[] = {1000, 711};
    assert(!gesture_path(nod, rest, 435, 661, low, limited, 40, true).count);
  }
  // Loaded V0.9.3.2 rest feedback was just below the 10 degree pitch floor.
  // Neither a nod nor a lateral glance may implicitly re-center the head.
  for (auto action : {Gesture::MicroNod, Gesture::LookBackLeft}) {
    for (Point measured : {Point{455, 690}, Point{457, 692}})
      assert(!gesture_path(action, measured, 435, 661, low, high, 45).count);
    const Point raised{435, 725}; // explicit 20 degree pitch
    auto safe = gesture_path(action, raised, 435, 661, low, high, 45);
    assert(safe.count == (action == Gesture::MicroNod ? 2u : 3u));
    assert(safe.points[safe.count - 1].pitch == raised.pitch);
  }
  assert(!gesture_path(Gesture::ListenNext, rest,435,661,low,high).count);
  assert(!gesture_path(Gesture::None, rest, 435, 661, low, high).count);
  for (auto choice : choices) {
    const auto action = choice.gesture;
    auto path = gesture_path(action, rest, 435, 661, low, high);
    assert(path.count == (action == Gesture::Shake || action == Gesture::LookBackLeft || action == Gesture::LookBackRight ? 3u : 2u));
    assert(!gesture_path(action, rest, 435, 661,low,high,0).count);
    auto soft = gesture_path(action, rest, 435, 661,low,high,25);
    assert(soft.count == path.count);
    auto first = path.points[0];
    assert(std::abs(soft.points[0].yaw-rest.yaw) <= std::abs(first.yaw-rest.yaw));
    assert(std::abs(soft.points[0].pitch-rest.pitch) <= std::abs(first.pitch-rest.pitch));
    if (action == Gesture::Left) assert(first.yaw > rest.yaw);
    if (action == Gesture::Right) assert(first.yaw < rest.yaw);
    if (action == Gesture::Ponder) assert(first.pitch > rest.pitch && first.yaw > rest.yaw);
    if (action == Gesture::Lift) assert(first.pitch > rest.pitch && first.yaw == rest.yaw);
    for (int y = 306; y <= 564; ++y) {
      for (int p = 692; p <= 854; ++p) {
        path = gesture_path(action, {y, p}, 435, 661, low, high);
        if (!path.count)
          continue;
        assert(path.points[path.count - 1].yaw == y);
        assert(path.points[path.count - 1].pitch == p);
        for (unsigned n = 0; n < path.count; ++n) {
          const Point pt = path.points[n];
          assert(std::abs(pt.yaw - y) <= 25 && std::abs(pt.pitch - p) <= 16);
          assert(pt.yaw >= 307 && pt.yaw <= 563);
          assert(pt.pitch >= 693 && pt.pitch <= 853);
        }
      }
    }
  }
  assert(!gesture_path(Gesture::Nod, {435, 693}, 435, 661, low, high).count);
  assert(!gesture_path(Gesture::Shake, {563, 706}, 435, 661, low, high).count);
  const int restricted[] = {445, 850};
  assert(!gesture_path(Gesture::Left, rest, 435, 661, low, restricted).count);
}
