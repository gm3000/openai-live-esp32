// SPDX-License-Identifier: Apache-2.0
#pragma once
#include "MicProbe.hpp"

namespace alpha_mic {

// One complex transform packs two real channels. Only evaluate the central
// nine inverse transform samples. No allocations or trig in the capture task.
class GccPhat {
    struct C { float r,i; };
    static constexpr int N=512, half=N/2, low=7, high=128, span=4;
    C z[N]{}, root[half]{};
    float taper[frames]{};
    static C times(C a,C b) {
        return {a.r*b.r-a.i*b.i,a.i*b.r+a.r*b.i};
    }
    void fft() {
        for (int i=1,j=0;i<N;++i) {
            int bit=half;
            while (j&bit) { j^=bit; bit>>=1; }
            j|=bit;
            if (i<j) std::swap(z[i],z[j]);
        }
        for (int n=1;n<N;n*=2) {
            for (int p=0;p<N;p+=2*n) {
                for (int k=0;k<n;++k) {
                    C a=z[p+k], b=times(z[p+k+n],root[k*(half/n)]);
                    z[p+k]={a.r+b.r,a.i+b.i};
                    z[p+k+n]={a.r-b.r,a.i-b.i};
                }
            }
        }
    }
public:
    GccPhat() {
        constexpr float tau=6.28318530718f;
        for (int i=0;i<half;++i) root[i]={std::cos(tau*i/N),-std::sin(tau*i/N)};
        for (int i=0;i<frames;++i) taper[i]=.5f-.5f*std::cos(tau*i/(frames-1));
    }
    Sample analyze(const int16_t *pcm,int stride=2) {
        Sample s{};
        if (!pcm || (stride!=2 && stride!=4)) return s;
        const int other=stride/2;
        float mean[2]{},energy[2]{};
        for (int i=0;i<frames;++i) {
            s.equal+=pcm[i*stride]==pcm[i*stride+other];
            for (int k=0;k<2;++k) {
                int v=pcm[i*stride+k*other];
                s.clipped[k]+=std::abs(v)>=32700;
                mean[k]+=v;
                energy[k]+=float(v)*v;
            }
        }
        for (int k=0;k<2;++k) {
            mean[k]/=frames;
            s.rms[k]=std::sqrt(std::max(0.f,energy[k]/frames-mean[k]*mean[k]));
        }
        if (std::min(s.rms[0],s.rms[1])<120 || s.clipped[0] || s.clipped[1] ||
            s.equal>=frames-4 || std::max(s.rms[0],s.rms[1])>2*std::min(s.rms[0],s.rms[1])) return s;
        for (int i=0;i<frames;++i)
            z[i]={(pcm[i*stride]-mean[0])*taper[i],(pcm[i*stride+other]-mean[1])*taper[i]};
        std::fill(z+frames,z+N,C{});
        fft();
        float total=0;
        for (int k=low;k<=high;++k) {
            const C a=z[k], b=z[N-k];
            // 4 * X * conj(Y). A delayed comparison channel has positive lag.
            const C cross=times({a.r+b.r,a.i-b.i},{a.i+b.i,a.r-b.r});
            float mag=std::sqrt(cross.r*cross.r+cross.i*cross.i);
            z[k]=cross;
            z[N-k].r=mag;
            total+=mag;
        }
        if (!(total>0)) return s;
        const float floor=total*(.08f/(high-low+1));
        float score[2*span+1]{}, weight=0;
        unsigned bins=0;
        for (int k=low;k<=high;++k) {
            float mag=z[N-k].r;
            if (mag<floor*.25f) continue;
            ++bins;
            float norm=1.f/std::max(floor,mag);
            weight+=mag*norm;
            C v{z[k].r*norm,z[k].i*norm};
            score[span]+=v.r;
            C phase=root[k];
            for (int j=1;j<=span;++j) {
                float re=v.r*phase.r, im=v.i*phase.i;
                score[span+j]+=re-im;
                score[span-j]+=re+im;
                phase=times(phase,root[k]);
            }
        }
        if (bins<12 || weight<10) return s;
        int peak=int(std::max_element(score,score+2*span+1)-score);
        if (peak==0 || peak==2*span) return s;
        s.corr=score[peak]/weight;
        float curvature=2*score[peak]-score[peak-1]-score[peak+1];
        if (curvature<.045f*weight || s.corr<.45f) return s;
        s.lag=float(peak-span)+.5f*(score[peak+1]-score[peak-1])/curvature;
        s.valid=std::abs(s.lag)<=2.5f;
        return s;
    }
};

// A deliberate offline Center stage is the only source of new calibration.
// Values stay in RAM. Discard unstable or incomplete runs.
struct Center {
    float medians[12]{};
    unsigned n{}, kept{};
    void add(float v) { if (n<12 && std::isfinite(v)) medians[n++]=v; }
    static float median(float *data,unsigned size) {
        std::sort(data,data+size);
        return (data[size/2]+data[(size-1)/2])*.5f;
    }
    bool estimate(float &value) {
        kept=0;
        if (n<5) return false;
        const float mid=median(medians,n);
        float delta[12]{};
        for (unsigned i=0;i<n;++i) delta[i]=std::abs(medians[i]-mid);
        // Floor handles quantized, nearly identical delays. Don't let a
        // high MAD trim an ambiguous run into an apparently stable one.
        const float limit=std::max(.06f,3.f*median(delta,n));
        float inliers[12]{}, sum=0;
        for (unsigned i=0;i<n;++i) {
            if (std::abs(medians[i]-mid)>limit) continue;
            inliers[kept++]=medians[i];
            sum+=medians[i];
        }
        if (kept<5 || kept*3<n*2 || inliers[3*kept/4]-inliers[kept/4]>.30f)
            return false;
        const float candidate=sum/kept;
        if (std::abs(candidate)>.25f || std::abs(mid)>.25f) return false;
        value=candidate;
        return true;
    }
};
}
