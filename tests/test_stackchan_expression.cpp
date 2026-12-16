#include "ExpressionTool.hpp"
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
      {"ponder", Gesture::Ponder}, {"lift", Gesture::Lift}};
  for (auto choice : choices) {
    const std::string json = std::string(R"({"emotion":"Calm","gesture":")") +
        choice.name + R"(","duration_ms":4000,"intensity":0.8})";
    assert(wire.find(choice.name) != std::string::npos);
    assert(parse_expression(json.c_str(), e) && e.gesture == choice.gesture);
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
  assert(!gesture_path(Gesture::None, rest, 435, 661, low, high).count);
  for (auto choice : choices) {
    const auto action = choice.gesture;
    auto path = gesture_path(action, rest, 435, 661, low, high);
    assert(path.count == (action == Gesture::Shake ? 3u : 2u));
    auto first = path.points[0];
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
