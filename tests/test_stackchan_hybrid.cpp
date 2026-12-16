// SPDX-License-Identifier: Apache-2.0
#include "HybridPolicy.hpp"
#include "RemoteVision.hpp"
#include <cassert>

int main() {
    using namespace hybrid;
    static_assert(retry_pairing(Stage::Connect,0,false));
    static_assert(retry_pairing(Stage::Challenge,0,false));
    static_assert(!retry_pairing(Stage::Verify,0,false));
    static_assert(!retry_pairing(Stage::Join,0,false));
    static_assert(!retry_pairing(Stage::Setup,0,false));
    static_assert(!retry_pairing(Stage::Connect,1,false));
    static_assert(!retry_pairing(Stage::Challenge,1,false));
    static_assert(!retry_pairing(Stage::Connect,0,true));
    static_assert(!retry_pairing(Stage::Challenge,0,true));

    VoiceMonitor voice;
    assert(voice.update(0,true,false,10,1,1) == Load::Normal);
    assert(voice.update(50,true,true,13,1,1) == Load::Speaking);
    assert(voice.update(149,true,true,13,1,1) == Load::Speaking);
    assert(voice.update(150,true,true,13,1,1) == Load::Recovering);
    assert(voice.update(1649,true,false,85,1,1) == Load::Recovering);
    assert(voice.update(1650,true,false,86,1,1) == Load::Normal);
    assert(voice.update(1700,true,false,88,2,1) == Load::Recovering);
    assert(voice.update(3100,true,false,154,2,2) == Load::Recovering);
    assert(voice.update(3200,true,true,159,2,2) == Load::Recovering);
    assert(voice.update(4600,true,true,229,2,2) == Load::Speaking);
    assert(voice.update(4650,false,true,229,2,2) == Load::Normal);
    assert(voice.update(5000,true,false,0,0,0) == Load::Normal);
    assert(voice.update(5500,true,false,0,0,0) == Load::Normal);
    assert(voice.update(UINT32_MAX-49,true,false,5,0,0) == Load::Normal);
    assert(voice.update(50,true,false,5,0,0) == Load::Recovering);
    assert(voice.update(1550,true,false,80,0,0) == Load::Normal);
    static_assert(interval_ms(Load::Normal) == 0);
    static_assert(interval_ms(Load::Speaking) == 320);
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
