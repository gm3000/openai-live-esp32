// SPDX-License-Identifier: Apache-2.0
#include "Interaction.hpp"
#include "MotionPolicy.hpp"
#include "client_tools.hpp"
#include <cassert>
#include <cstdio>

int main(int argc, char **argv) {
    static_assert(!hybrid::motion_allowed(false, true));
    static_assert(!hybrid::motion_allowed(true, false));
    static_assert(!hybrid::motion_allowed(false, false));
    static_assert(hybrid::motion_allowed(true, true));
    std::string wire;
    assert(live_tools::configure(stackchan::TOOLS_JSON, true, wire));
    for (const char *name : {"set_view", "set_actions", "set_tracking", "set_expression",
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
