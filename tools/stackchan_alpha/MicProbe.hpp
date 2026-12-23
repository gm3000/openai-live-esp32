// SPDX-License-Identifier: Apache-2.0
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>

namespace alpha_mic {
// 20 ms at 24 kHz. A six-sample search covers about 86 mm of path difference.
constexpr int frames=480, radius=6;
struct Sample {
    float rms[2]{}, corr{}, lag{};
    unsigned clipped[2]{}, equal{};
    bool valid{};
};

// First differences reduce DC and pitch ambiguity. Correlation is normalized
// independently at each lag because the two ADC gains can differ.
// Positive lag means the comparison slot is delayed. Physical direction needs calibration.
inline Sample measure(const int16_t *pcm, int stride=2, int slot=1) {
    Sample s;
    if (!pcm || (stride!=2 && stride!=4) || slot<=0 || slot>=stride) return s;
    float sum[2]{}, energy[2]{};
    for (int i=0;i<frames;++i) {
        s.equal+=pcm[stride*i]==pcm[stride*i+slot];
        for(int k=0;k<2;++k) {
            const int v=pcm[stride*i+k*slot];
            s.clipped[k]+=std::abs(v)>=32700;
            sum[k]+=v;
            energy[k]+=float(v)*v;
        }
    }
    for(int k=0;k<2;++k) {
        const float mean=sum[k]/frames;
        s.rms[k]=std::sqrt(std::max(0.f,energy[k]/frames-mean*mean));
    }
    float scores[2*radius+1]{};
    int best=0;
    for(int j=0;j<=2*radius;++j) {
        float aa=0,bb=0,ab=0;
        for(int i=radius+1;i<frames-radius;++i) {
            const int p=stride*i, q=p+stride*(j-radius)+slot;
            const float a=pcm[p]-pcm[p-stride], b=pcm[q]-pcm[q-stride];
            aa+=a*a; bb+=b*b; ab+=a*b;
        }
        if(aa>0 && bb>0) scores[j]=ab/std::sqrt(aa*bb);
        if(std::abs(scores[j])>std::abs(scores[best])) best=j;
    }
    s.corr=scores[best];
    s.lag=float(best-radius);
    if(best==0 || best==2*radius) return s;
    const float l=std::abs(scores[best-1]), r=std::abs(scores[best+1]);
    const float peak=std::abs(s.corr), curvature=2*peak-l-r;
    if(curvature>0) s.lag+=.5f*(r-l)/curvature;
    s.valid=peak>=.30f && curvature>.025f && s.rms[0]>=12 && s.rms[1]>=12 &&
            s.equal<frames-4 && s.clipped[0]<5 && s.clipped[1]<5;
    return s;
}

struct Window {
    unsigned count{}, valid{}, equal{}, clip[2]{}, peak_us{}, cost_us{};
    float power[2]{}, corr{}, lags[25]{};
    void add(const Sample& s,unsigned us) {
        if(count>=25) return;
        ++count;
        equal+=s.equal;
        for(int k=0;k<2;++k) {
            clip[k]+=s.clipped[k];
            power[k]+=s.rms[k]*s.rms[k];
        }
        cost_us+=us;
        peak_us=std::max(peak_us,us);
        if(s.valid) { lags[valid++]=s.lag; corr+=s.corr; }
    }
    float median() {
        if(!valid) return 0;
        std::sort(lags,lags+valid);
        return (lags[valid/2]+lags[(valid-1)/2])*.5f;
    }
};
} // namespace alpha_mic
