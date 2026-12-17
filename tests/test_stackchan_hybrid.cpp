// SPDX-License-Identifier: Apache-2.0
#include "HybridPolicy.hpp"
#include "../examples/stackchan/main/TrackingPolicy.hpp"
#include "ViewConsent.hpp"
#include "RemoteVision.hpp"
#include <cassert>

int main() {
    using namespace hybrid;
    static_assert(camera_allowed(true, false, false));
    static_assert(!camera_allowed(true, true, true));
    static_assert(!camera_allowed(false, false, false));
    static_assert(camera_allowed(false, true, true));
    static_assert(retry_pairing(Stage::Connect,0,false));
    static_assert(retry_pairing(Stage::Challenge,0,false));
    static_assert(!retry_pairing(Stage::Verify,0,false));
    static_assert(!retry_pairing(Stage::Join,0,false));
    static_assert(!retry_pairing(Stage::Setup,0,false));
    static_assert(!retry_pairing(Stage::Connect,1,false));
    static_assert(!retry_pairing(Stage::Challenge,1,false));
    static_assert(!retry_pairing(Stage::Connect,0,true));
    static_assert(!retry_pairing(Stage::Challenge,0,true));

    static_assert(weak_signal(-71,false));
    static_assert(weak_signal(-68,true));
    static_assert(!weak_signal(-68,false));
    static_assert(!weak_signal(-65,true));
    LocalPacing pace;
    assert(pace.interval == 110);
    pace.record(true, 180);
    assert(pace.interval == 167);
    pace.record(false, 5);
    assert(pace.interval == 240);
    for (int i=0; i<6; ++i) pace.record(true, 110);
    assert(pace.interval == 167);
    for (int i=0; i<6; ++i) pace.record(true, 110);
    assert(pace.interval == 110);
    pace.record(true, 251);
    assert(pace.interval == 240);
    ViewConsent consent;
    assert(consent.begin(10,"开启看物"));
    for (auto phrase : {"不要开启看物", "如果开启看物呢", "开启看物？", "看看我的东西", "开启看物然后关掉"}) {
        consent.user_at = 20;
        assert(consent.begin(30,phrase) && !consent.permitted());
    }
    consent.user_at = 10;
    assert(consent.begin(12011,"开启看物"));
    consent.user_at = 20;
    assert(!consent.begin(500,"请开启看物。"));
    assert(!consent.indicator());
    consent.shown();
    assert(!consent.permitted() && consent.ready() && consent.indicator());
    assert(!consent.permitted());
    consent.shown();
    assert(consent.permitted());
    consent.stop();
    consent.shown();
    assert(!consent.permitted() && consent.begin(560,"开启看物"));
    assert(explicit_view(" 请开启看物模式。 \n"));
    assert(explicit_view("打开看物模式 "));
    assert(!explicit_view("  不要打开看物模式  "));
    assert(!explicit_view("请开启看物模式？ "));
    assert(!explicit_view("你好。 打开看物模式"));
    assert(!explicit_view("  "));
    consent.user_at = 600;
    assert(!consent.begin(630,"打开看物模式"));
    consent.stop();
    assert(!consent.ready() && !consent.indicator() && !consent.permitted());
    VisionRecovery link;
    for (unsigned i = 1; i <= 12; ++i) {
        const uint32_t now = 0xffffff00u + (i-4)*2000u;
        assert(link.retry(now) == (i < 12));
        const unsigned delay = i == 4 ? 600 : i == 8 ? 1200 : 0;
        if (delay) assert(link.waiting(now+delay-1));
        assert(!link.waiting(now+delay));
    }
    link = {};
    assert(!link.waiting(0) && link.misses == 0);

    Interruption overlap;
    assert(!overlap.update(50,true,false,1,true));
    assert(!overlap.update(200,true,true,1,true));
    assert(!overlap.update(500,true,true,2,false));
    assert(overlap.update(1100,true,true,3,true));
    assert(!overlap.update(1200,true,true,4,true));
    assert(overlap.until == 1340);
    assert(!overlap.update(1340,true,true,5,true) && !overlap.until);
    assert(!overlap.update(1400,false,true,6,true));
    assert(overlap.update(UINT32_MAX-99,true,true,7,true));
    assert(!overlap.update(130,true,true,7,true) && overlap.until == 140);
    assert(!overlap.update(131,false,true,8,true) && !overlap.until);
    SpeakerGain gain;
    assert(gain.apply(INT16_MIN,false) == INT16_MIN);
    for (int i=119; i>=0; --i) assert(gain.apply(12000,true) == 100*i);
    assert(!gain.apply(INT16_MAX,true));
    for (int i=1; i<=120; ++i) assert(gain.apply(-12000,false) == -100*i);
    assert(gain.apply(INT16_MAX,false) == INT16_MAX);

    VoiceMonitor voice;
    static_assert(recovery_interval(false,true) == 0);
    static_assert(recovery_interval(true,false) == 0);
    constexpr auto interval = recovery_interval(true,true);
    static_assert(interval >= 500 && interval < 900);
    stackchan::tracking::AudioPacing pacing;
    stackchan::tracking::Filter filter;
    for (unsigned i = 0; i < 3; ++i) {
        const unsigned now = (interval + 65) * i;
        assert(pacing.sample(now,true,i,interval));
        auto target = filter.update(now,220,120,true);
        assert(target.found == (i >= 1));
        assert(target.step.moving() == (i >= 2));
    }
    assert(!filter.update(3000,220,120,true).found);
    assert(!filter.update(3100,-1,-1,false).found);
    assert(!voice.flowing(0));
    assert(voice.update(0,true,false,10,1,1) == Load::Normal);
    assert(voice.update(50,true,true,13,1,1) == Load::Speaking);
    assert(voice.update(149,true,true,13,1,1) == Load::Speaking);
    assert(voice.flowing(149));
    assert(voice.update(150,true,true,13,1,1) == Load::Recovering);
    assert(!voice.flowing(150));
    assert(voice.update(1649,true,false,85,1,1) == Load::Recovering);
    assert(voice.flowing(1649));
    assert(voice.update(1650,true,false,86,1,1) == Load::Normal);
    assert(voice.update(1700,true,false,88,2,1) == Load::Recovering);
    assert(voice.update(3100,true,false,154,2,2) == Load::Recovering);
    assert(voice.update(3200,true,true,159,2,2) == Load::Recovering);
    assert(voice.update(4600,true,true,229,2,2) == Load::Speaking);
    assert(voice.update(4650,false,true,229,2,2) == Load::Normal);
    assert(!voice.flowing(4650));
    assert(voice.update(5000,true,false,0,0,0) == Load::Normal);
    assert(voice.update(5500,true,false,0,0,0) == Load::Normal);
    assert(voice.update(UINT32_MAX-49,true,false,5,0,0) == Load::Normal);
    assert(voice.update(50,true,false,5,0,0) == Load::Recovering);
    assert(voice.update(1550,true,false,80,0,0) == Load::Normal);
    static_assert(interval_ms(Load::Normal) == 167);
    static_assert(interval_ms(Load::Speaking) == 250);
    static_assert(interval_ms(Load::Recovering) == 500);
    static_assert(batch_gap_ms(Load::Normal) < batch_gap_ms(Load::Speaking));
    static_assert(batch_gap_ms(Load::Speaking) < batch_gap_ms(Load::Recovering));

    for (unsigned last=0; last<=stackchan::vision::LastChunk; ++last) {
        unsigned pending=0, sent=0, writes=0;
        for (unsigned i=0; i<=last; ++i) {
            pending++;
            assert(pending <= Batch);
            if (flush_batch(i,last)) {
                sent += pending;
                pending = 0;
                ++writes;
            }
        }
        assert(!pending && sent == last+1);
        assert(writes == (last+Batch)/Batch);
        if (last == stackchan::vision::LastChunk) assert(writes == 7);
    }
}
