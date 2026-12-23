// SPDX-License-Identifier: Apache-2.0
#include "ExpressionTool.hpp"
#include "Stage.hpp"
#include "api.hpp"
#include <cassert>
#include <chrono>
#include <cstdio>
using namespace stackchan::stage;
extern "C" int32_t sc_probe();
extern "C" int32_t sc_panel_ms(int32_t,int32_t,int32_t);

static int32_t reference(int32_t kind, int32_t value, int32_t waiting) {
    Player p;
    p.scene.kind=static_cast<Kind>(kind);
    p.scene.value=value;
    p.game.waiting=waiting;
    return p.panel_ms();
}
static void time_calls(const char *label,int32_t (*volatile fn)(int32_t,int32_t,int32_t)) {
    using namespace std::chrono;
    constexpr int n=2000000;
    const auto start=steady_clock::now();
    int64_t sum=0;
    for (int i=0;i<n;++i) sum+=fn(2+(i%11),i%101,i%5==0);
    const double ns=duration<double,std::nano>(steady_clock::now()-start).count()/n;
    fprintf(stderr,"%s %.2f ns/call checksum=%lld\n",label,ns,(long long)sum);
}
int main(){
    assert(sc_probe()==13);
    assert(sc_seconds(-5000)==-1 && sc_seconds(-4999)==0 && sc_seconds(1001)==2);
    assert(sc_math(4,9,true)==-5 && sc_math(7,8,false)==15);
    assert(sc_points(2,15,15)==3 && sc_points(2,13,15)==2);
    assert(sc_compare(5,4)==1 && sc_compare(4,5)==-1 && sc_compare(5,5)==0);
    assert(!sc_second(1999,4000) && sc_second(2000,4000));
    assert(sc_strength(4000,4000,15000,90)==30 && sc_strength(11500,4000,15000,90)==15);
    assert(sc_strength(19000,4000,15000,90)==0);
    assert(sc_state(2000,16000,1900,true)==3 && sc_state(8501,16000,8501,true)==2);
    assert(sc_beat(3500,16000,4)==1 && sc_beat(16000,16000,4)==-1);
    assert(sc_cue(12000,true,false,true)==2 && !sc_cue(12000,true,false,false));
    for (int k=Number;k<=Try;++k)
        for (int v:{-1,0,1,99,100,101})
            for (int w:{0,1}) {
                const int ms=reference(k,v,w);
                assert(sc_panel_ms(k,v,w)==ms);
                printf("%d %d %d %d\n",k,v,w,ms);
            }
    for (int i=0;i<3;++i) {
        time_calls("C++",reference);
        time_calls("MoonBit C",sc_panel_ms);
    }
}
