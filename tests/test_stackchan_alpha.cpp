// SPDX-License-Identifier: Apache-2.0
#include "ExpressionTool.hpp"
#include "TrackingPolicy.hpp"
#include "LiveFeedback.hpp"
#include "VolumeTool.hpp"
#include "client_tools.hpp"
#include <cassert>
#include "SoundFocus.hpp"
#include "DynamicUI.hpp"
#include "GccPhat.hpp"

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
    for (int i = 0; i < LIVE_MAX_FUNCTION_TOOLS; ++i) {
        if (i) tools += ",";
        tools += R"({"type":"function","name":"tool)" + std::to_string(i) + R"(","parameters":{}})";
        if (i == LIVE_MAX_FUNCTION_TOOLS - 2) assert(live_tools::configure((tools + "]").c_str(), true, wire));
    }
    assert(!live_tools::configure((tools + "]").c_str(), true, wire));
}

static void behavior_tests() {
    constexpr int low[]={20,20},high[]={1000,1000};
    static_assert(behavior::slots==26);
    assert(behavior::tempo(6000,3450,5)==10 && behavior::tempo(4000,2000,4)==0);
    for (int d=-72;d<=72;++d) {
        const unsigned ms=behavior::curve_ms(d,0);
        assert(ms>=stackchan::duration_ms(d,0));
        for (bool vertical : {false,true}) {
            int prev=435;
            for (unsigned t=0;t<=ms;++t) {
                int val=behavior::curve(435,435+d,t,ms,vertical);
                assert((val-prev)*d>=0 && std::abs(val-435)<=std::abs(d));
                prev=val;
            }
            assert(prev==435+d);
        }
    }
    assert(behavior::curve(0,20,200,400,true)>behavior::curve(0,20,200,400,false));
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

static void microphone_tests() {
    using namespace alpha_mic;
    int16_t pcm[frames*2]{};
    assert(!measure(pcm).valid);
    uint32_t seed=28;
    int16_t data[frames+2*radius]{};
    for(auto &v:data) {
        seed=1664525u*seed+1013904223u;
        v=int(seed>>20)-2048;
    }
    int16_t tdm[4*frames]{};
    for(int i=0;i<frames;++i) {
        tdm[4*i]=data[i+radius];
        tdm[4*i+2]=data[i+radius-3];
        tdm[4*i+3]=data[i+radius+2];
    }
    assert(!measure(tdm,4,1).valid && !measure(tdm,4,4).valid);
    assert(measure(tdm,4,2).valid && std::abs(measure(tdm,4,2).lag-3)<.05f);
    assert(measure(tdm,4,3).valid && std::abs(measure(tdm,4,3).lag+2)<.05f);
    Window w;
    for(int lag=-radius;lag<=radius;++lag) {
        for(int i=0;i<frames;++i) {
            pcm[2*i]=data[i+radius];
            pcm[2*i+1]=200-3*data[i+radius-lag];
        }
        auto result=measure(pcm);
        assert(result.valid==(std::abs(lag)<radius));
        assert(result.corr<-.99f && std::abs(result.lag-lag)<.05f);
        w.add(result,32);
    }
    assert(w.valid==11 && std::abs(w.median())<.05f);
    for(int i=0;i<frames;++i) pcm[2*i+1]=pcm[2*i];
    assert(!measure(pcm).valid && measure(pcm).equal==frames);
    for(int i=0;i<frames;++i) pcm[2*i+1]=0;
    assert(!measure(pcm).valid);
    for(int i=0;i<frames;++i) pcm[2*i+1]=pcm[2*i]<0?-32768:32767;
    assert(!measure(pcm).valid && measure(pcm).clipped[1]==frames);
}

static void gcc_tests() {
    using namespace alpha_mic;
    GccPhat gcc;
    int16_t stereo[2*frames]{},tdm[4*frames]{};
    assert(!gcc.analyze(stereo).valid && !gcc.analyze(nullptr).valid);
    // Broadband fractional delays with gain mismatch, DC and a reflection
    // arriving at a different angle. No microphone recordings are used.
    auto signal=[](double t) {
        double total=0;
        for (int k=9;k<=122;k+=3)
            total+=260*std::sin(.012271846303*k*t+.37*k*k);
        return total;
    };
    for (double lag:{-1.8,-.51,-.12,.28,1.7}) {
        for (int i=0;i<frames;++i) {
            stereo[2*i]=tdm[4*i]=int16_t(signal(i)+.38*signal(i-34)+50);
            stereo[2*i+1]=tdm[4*i+2]=int16_t(.76*(signal(i-lag)+.38*signal(i-32))-150);
        }
        auto a=gcc.analyze(stereo),b=gcc.analyze(tdm,4);
        assert(a.valid && b.valid && std::abs(a.lag-lag)<.1 && a.lag==b.lag);
        Focus focus;
        int result=0;
        for(unsigned i=0;i<75;++i) result=focus.feed(i*20,a);
        assert(result==(lag<-.3 ? 3 : lag>0 ? -3 : 0));
    }
    stereo[2]=32767;
    assert(!gcc.analyze(stereo).valid);
    for (int i=0;i<frames;++i) {
        stereo[2*i]=int16_t(1000*std::sin(i*.23));
        stereo[2*i+1]=int16_t(1000*std::sin(i*.23+.1));
    }
    assert(!gcc.analyze(stereo).valid);
    Center center;
    float bias=default_center;
    assert(!center.estimate(bias));
    for (float v:{-.18f,-.17f,-.16f,-.17f,-.17f,1.2f}) center.add(v);
    assert(center.estimate(bias) && std::abs(bias+.17f)<.001f);
    for (float v:{-.9f,-.8f,.8f,.9f}) center.add(v);
    assert(!center.estimate(bias) && std::abs(bias+.17f)<.001f);
    // Captured half-second medians, rounded to 0.001 sample. No audio.
    Center first,second,mirror;
    for (float v:{-.169f,-.062f,.045f,.166f,.236f,.269f,.403f}) first.add(v);
    for (float v:{-.108f,-.080f,-.072f,.008f,.152f,.506f,.587f}) {
        second.add(v);
        mirror.add(-v);
    }
    assert(!first.estimate(bias) && first.kept==7 && std::abs(bias+.17f)<.001f);
    assert(second.estimate(bias) && second.kept==5 && std::abs(bias+.020f)<.001f);
    assert(mirror.estimate(bias) && mirror.kept==5 && std::abs(bias-.020f)<.001f);
    Center skew;
    for (int i=0;i<8;++i) skew.add(.31f);
    assert(!skew.estimate(bias) && std::abs(bias-.020f)<.001f);
    Look eye;
    assert(eye.update(0xffffff00u,-3,true)==-1);
    assert(eye.update(1243,0,true)==-1 && eye.update(1244,0,true)==0);
    assert(eye.update(2000,2,true)==1 && eye.update(2050,0,false)==0);
    assert(!eye.update(2100,0,true));
}

static void reversal_tests() {
    using namespace alpha_mic;
    for (int side : {-1,1}) {
        DirectionLock lock;
        Look look;
        // Replay the observed right/left/right event spacing and its mirror.
        // Even assuming every opposing frame is unanimous, 300 ms is too short.
        for (uint32_t t=0;t<=4800;t+=20) {
            int vote=t<=280 || (t>=3220 && t<3600) ? side :
                     t>=820 && t<=1120 ? -side : 0;
            int level=lock.update(t,vote,10,10)*2;
            int shown=look.update(t,level,true);
            assert(shown!=-side);
            if (t<=1500 || t>=3220) assert(shown==side);
            if (t==2000) assert(!shown);
        }
        assert(!look.update(5100,0,true));
        lock={};
        assert(lock.update(0,side,7,10)==side);
        for (unsigned t=20;t<=500;t+=20) assert(!lock.update(t,-side,7,10));
        for (unsigned t=520;t<920;t+=20) assert(!lock.update(t,-side,9,10));
        assert(lock.update(920,-side,9,10)==-side && lock.switched);
        assert(!lock.update(940,side,10,10));
        for (unsigned t=1100;t<1500;t+=20) assert(!lock.update(t,side,10,10));
        assert(lock.update(1500,side,10,10)==side);
        assert(lock.update(3000,-side,7,10)==-side && !lock.switched);
        lock={};
        uint32_t start=0xffffff80u;
        assert(lock.update(start,side,9,10)==side);
        for (unsigned i=1;i<=6;++i) assert(!lock.update(start+i*80,-side,9,10));
        assert(!lock.update(start+520,-side,9,10));
        assert(lock.update(start+540,-side,9,10)==-side);
    }
}

static void sound_step_tests() {
    using namespace alpha_mic;
    for (int side:{-1,1}) {
        SoundFocus f;
        uint32_t now=0xfffff900u;
        Sample s{};
        s.rms[0]=s.rms[1]=300;
        s.corr=.78f;
        const float lag=side<0 ? .285f : -.254f;
        auto feed=[&](float value,bool valid=true) {
            now+=20;
            assert(f.ready(now));
            s.valid=valid;
            s.lag=value;
            f.publish(now,s,600);
            return f.direction(now);
        };
        f.allow(true);
        for(int i=0;i<100;++i) assert(std::abs(feed(lag))<=2);
        assert(f.stable_frames>0);
        f.allow(true,true);
        assert(!f.direction(now));
        // Start counting at the first accepted eye vote (frame 15).
        for(int i=1;i<65;++i) assert(std::abs(feed(lag))<=2);
        assert(feed(lag)==side*3);
        assert(std::abs(feed(-lag))<=2);
        for(int i=0;i<20;++i) feed(0,false);
        assert(!f.direction(now));
        for(int i=0;i<40;++i) assert(std::abs(feed(lag))<=2);
        f.allow(false);
        assert(!f.direction(now));
        f.allow(true,true);
        // Intermittent speech still provides 25 matching frames per second.
        for(int i=0;i<80;++i) feed(lag,i%2==0);
        assert(f.direction(now)==side*3);
        f.allow(true,false);
        assert(!f.direction(now));
        f.allow(true,true);
        for(int i=0;i<100;++i) assert(std::abs(feed(i%2 ? lag : -lag))<=2);
        f.allow(false);
        f.allow(true,true);
        f.center=side*.22f;
        for(int i=0;i<100;++i) assert(std::abs(feed(-side*.02f))<=2);
        SoundStep step;
        for(unsigned i=0;i<60;++i) {
            // Plenty of votes but clustered into only three of five blocks.
            bool match=i%50<30;
            assert(!step.update(i*20,match ? side : 0,match ? side : 0,false));
        }
        step={};
        for(unsigned i=0;i<70;++i)
            assert(!step.update(i*20,side,side,i==39));
    }
}

static void sound_focus_tests() {
    using namespace alpha_mic;
    Sample s{};
    s.valid=true;
    s.corr=.8f;
    s.rms[0]=s.rms[1]=350;
    SoundFocus f;
    uint32_t now=0x1fff00;
    assert(!f.ready(now));
    f.allow(true);
    auto run=[&](float lag,int count=10) {
        s.lag=lag;
        for (int i=0;i<count;++i) {
            now+=20;
            assert(f.ready(now));
            f.publish(now,s,500);
        }
        return f.direction(now);
    };
    assert(!run(-.135f,30)); // center, including a packed timestamp wrap
    assert(f.center==0.f);
    assert(!run(.28f) && run(.27f)==-2 && run(.26f)==-2);
    for (int sign:{-1,1}) {
        auto classify=[&](float lag,float bias) {
            Focus focus;
            Sample sample=s;
            sample.lag=lag*sign;
            int result=0;
            for (int i=0;i<30;++i) result=focus.feed(i*20,sample,bias*sign);
            return result;
        };
        assert(classify(.008f,-.02f)==0);
        assert(classify(.285f,-.02f)==-2*sign);
        assert(classify(-.254f,-.02f)==2*sign);
        assert(classify(.359f,0)==-2*sign);
        assert(classify(.4f,.20f)==-2*sign);
        assert(classify(.4f,.05f)==-2*sign);
    }
    assert(!f.direction(now+101));
    assert(std::abs(run(-.52f))<=2 && run(-.50f)==0 && run(-.51f)==0);
    assert(f.suppressed>0 && f.switches==0);
    assert(run(-.51f)==2 && f.switches==1);
    assert(recent_empty(1950,1000) && !recent_empty(2100,1000) && !recent_empty(50,0));
    Focus sparse;
    int result=0;
    for(unsigned i=0;i<60;++i) {
        Sample v=s;
        v.valid=i%3==0;
        result=sparse.feed(i*20,v);
        assert(std::abs(result)<=2);
    }
    assert(result==2);
    for(unsigned i=60;i<80;++i) result=sparse.feed(i*20,Sample{});
    assert(!result);
    int16_t speaker[]={0,0,-110};
    f.playback(now,speaker,3);
    assert(!f.direction(now) && !f.ready(now+499));
    now+=500;
    assert(!run(.4f) && run(.4f)==-2);
    f.allow(false);
    f.allow(true);
    assert(!f.direction(now) && !run(.4f));
    now+=100;
    assert(!run(.4f));
    s.rms[0]=s.rms[1]=48;
    assert(!run(-.8f,30));
    s.rms[0]=s.rms[1]=300;
    s.corr=-.8f;
    assert(!run(-.8f,30));
    s.corr=.8f;
    assert(!run(4,30));
    for(int i=0;i<30;++i) assert(!run(i%2 ? .8f : -.8f,1));
    assert(can_seek(10000,-3,9700,2000,true,false,false));
    assert(can_seek(10000,3,9700,0,true,false,false));
    assert(!can_seek(10000,2,9700,0,true,false,false));
    assert(!can_seek(10000,3,9700,2100,true,false,false));
    assert(!can_seek(10000,3,8400,0,true,false,false));
    assert(!can_seek(10000,3,0,0,true,false,false));
    assert(!can_seek(10000,3,9700,0,false,false,false));
    assert(!can_seek(10000,3,9700,0,true,true,false));
    assert(!can_seek(10000,3,9700,0,true,false,true));
}

#include "Stage.hpp"
static void stage_tests() {
    stage::Stopwatch watch;
    stage::Scene op;
    assert(stage::parse(R"({"op":"watch_start","title":"","text":"","value":0})",op));
    watch.apply(op.kind,500);
    watch.apply(stage::WatchStart,800);
    watch.apply(stage::WatchStatus,900);
    assert(watch.running && watch.read(1500)==1000);
    watch.apply(stage::WatchStop,1700);
    watch.apply(stage::WatchStop,2200);
    assert(!watch.running && watch.read(3200)==1200 && watch.visible(6699));
    assert(!watch.visible(6700) && watch.read(6800)==1200);
    watch.apply(stage::WatchStart,7200);
    assert(watch.read(7200)==0);
    stage::Player p;
    stage::Scene s;
    assert(!stage::parse(R"({"op":"progress","title":"a","text":"","value":101})",s));
    assert(!stage::parse(R"({"op":"story","title":"Happy,Bad","text":"none","value":4})",s));
    assert(!stage::parse(R"({"op":"story","title":"Happy,Sad","text":"turn","value":4})",s));
    assert(stage::parse(R"({"op":"story","title":"Happy, Curious,Surprise,Happy","text":"sway","value":4})",s));
    assert(p.submit(s,0,false));
    assert(p.tick(500,true,true,false,false,false,true)<0);
    assert(p.tick(600,true,true,false,true,false,true)==int(Mood::Happy));
    assert(!stage::ticket.load());
    for (int t=700;t<=1600;t+=100) p.tick(t,true,true,false,true,false,true);
    assert(p.tick(1700,true,true,false,false,false,true)==int(Mood::Curious));
    assert(p.tick(1800,true,true,true,true,false,true)<0);
    assert(p.scene.kind==stage::Face);
    assert(p.submit(s,2000,true));
    p.tick(2050,true,true,false,true,false,true);
    auto ticket=stage::ticket.exchange(0);
    assert(ticket && (ticket&255)==behavior::index("sway")+1);
    p.tick(2100,true,true,false,true,false,true);
    assert(!stage::ticket.load());
    p.tick(2150,true,true,false,true,true,true);
    assert((ticket>>8)!=stage::epoch.load() && p.scene.kind==stage::Face);
    assert(stage::parse(R"({"op":"math","title":"7+8","text":"","value":0})",s));
    assert(p.submit(s,3000,true));
    assert(p.tick(3200,true,true,true,false,false,true)<0 && p.scene.panel());
    assert(stage::parse(R"({"op":"answer","title":"","text":"","value":15})",s));
    assert(p.submit(s,3300,true) && p.game.points==1 && !p.submit(s,3400,true));
    p.tick(8299,true,true,false,false,false,false);
    assert(p.scene.panel());
    p.tick(8300,true,true,false,false,false,false);
    assert(!p.scene.panel() && p.game.points==1 && p.game.rounds==1);
    p.tick(8500,false,false,false,false,false,false);
    assert(!p.game.points && !p.scene.panel());
    assert(stage::parse(R"({"op":"card","title":"小苹果","text":"你好","value":0})",s));
    assert(p.submit(s,4000,false));
    p.tick(49000,true,true,false,false,false,false);
    assert(!p.scene.panel());
    assert(stage::parse(R"({"op":"guess","title":"","text":"","value":0})",s));
    assert(p.submit(s,50000,false,41));
    assert(stage::parse(R"({"op":"try","title":"","text":"","value":41})",s));
    assert(p.submit(s,51000,false) && p.game.guessing && !strcmp(p.scene.title,"小了"));
    assert(p.panel_ms()==45000);
    s.value=42;
    assert(p.submit(s,52000,false) && !p.game.guessing && !p.submit(s,53000,false));
    assert(p.panel_ms()==5000);
    for (auto kind:{stage::Number,stage::Card,stage::Score,stage::Progress,stage::Choices,stage::Quiz}) {
        s={};
        s.kind=kind;
        s.value=100;
        constexpr uint32_t start=0xffffff00u;
        assert(p.submit(s,start,false));
        const auto duration=(kind==stage::Choices || kind==stage::Quiz)?45000u:5000u;
        p.tick(start+duration-1,true,true,false,false,false,false);
        assert(p.scene.panel());
        p.tick(start+duration,true,true,false,false,false,false);
        assert(p.scene.kind==stage::Face);
    }
    assert(stage::parse(R"({"op":"math","title":"7+8","text":"","value":0})",s));
    assert(p.submit(s,0,false) && p.panel_ms()==45000);
    p.dismiss_panel("tap");
    assert(!p.game.waiting && !p.scene.panel());
    s.kind=stage::Progress;
    s.value=99;
    assert(p.submit(s,0,false) && p.panel_ms()==45000);
    p.dismiss_panel("standby");
    assert(!p.scene.panel());
    // Replay sparse speech with a six-second silent interval, then resume.
    assert(stage::parse(R"({"op":"story","title":"Curious,Surprise,Happy","text":"none","value":15})",s));
    assert(p.submit(s,0,false));
    for (unsigned t=0;t<=4200;t+=33)
        p.tick(t,true,true,false,true,false,false);
    assert(p.tick(6500,true,true,false,false,false,false)<0);
    assert(p.scene.kind==stage::Story);
    bool surprise=false, happy=false;
    for (unsigned t=10200;t<18000;t+=33) {
        auto mood=p.tick(t,true,true,false,true,false,false);
        surprise |= mood==int(Mood::Surprise);
        happy |= mood==int(Mood::Happy);
    }
    assert(surprise && happy);
    assert(p.tick(18000,true,true,true,false,false,false)<0 && p.scene.kind==stage::Face);
    assert(!stage::parse(R"({"op":"story","title":"Curious,Happy","text":"hello,sway","value":8})",s));
    assert(stage::parse(R"({"op":"story","title":"Curious,Happy","text":"hello,sway","value":16})",s));
    assert(p.submit(s,0,true));
    p.tick(50,true,true,false,true,false,true);
    assert(stage::ticket.exchange(0));
    p.tick(2000,true,true,false,false,false,true);
    assert(p.paused && p.scene.later==behavior::slots);
    for (int t=3000;t<=16000;t+=100) p.tick(t,true,true,false,true,false,true);
    assert(!stage::ticket.load() && p.phase==1);
    p.tick(25000,true,true,false,true,false,true);
    assert(p.scene.kind==stage::Face && !strcmp(p.ended,"silence"));
    for (bool keep:{false,true}) {
        assert(p.submit(s,60000,true));
        p.tick(60000,true,true,false,true,false,true);
        assert((stage::ticket.exchange(0)&255)==behavior::index("hello")+1);
        for (int t=60100;t<=72000;t+=100)
            p.tick(t,true,true,false,true,false,keep || t!=63000);
        auto second=stage::ticket.exchange(0);
        if (keep) assert((second&255)==behavior::index("sway")+1);
        else assert(!second);
        assert(p.tick(74000,true,true,false,false,false,true)<0);
    }
}

int main() {
    {
        dynamic_ui::Bus b;
        b.boot=7;
        b.poll(1000);
        uint8_t packet[960]{};
        assert(b.take(packet,1000) && !memcmp(packet,"U150",4));
        assert(!b.take(packet,1899) && b.take(packet,1900));
        uint8_t response[960]{};
        memcpy(response,"V150",4);
        b.accept(response,2000);
        assert(b.pending==1);
        response[4]=1;
        response[12]=2;
        response[13]=100;
        response[29]='T';
        memcpy(response+361,"A160",4);
        response[365]=1;
        response[403]=8;
        response[404]=3;
        b.accept(response,2000);
        assert(!b.pending && b.view.visible(2099));
        assert(b.view.graphic.rows[0]==1 && b.view.graphic.bars[6]==8 && b.poll_seconds==3);
        b.poll(7100);
        assert(b.pending && b.enqueue(R"({"op":"menu"})",7101));
        assert(!b.enqueue("{}",7101));
        assert(!b.view.mode && !b.view.visible(7100));
        b.enqueue("{}",8000);
        b.poll(10200);
        assert(b.error && !b.pending);
    }
  stage_tests();
    gcc_tests();
    reversal_tests();
    sound_step_tests();
    sound_focus_tests();
    microphone_tests();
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
