"""Cross-channel delay correlation, with finite-gate exposure normalization."""
from dataclasses import dataclass
import numpy as np


@dataclass(frozen=True)
class Correlation:
    delay_ns: np.ndarray
    pairs: np.ndarray
    expected: np.ndarray
    g2: np.ndarray
    gates: int
    clicks_a: int
    clicks_b: int
    bin_ps: int
    width_source: str


def exposure(widths, centers, step):
    """Integral of sum_i max(T_i - |tau|, 0) across each symmetric delay bin."""
    t, n = np.unique(np.asarray(widths, dtype=float), return_counts=True)
    lo = np.maximum(np.abs(centers) - step/2, 0.)
    hi = np.abs(centers) + step/2
    area = np.zeros_like(lo)
    # Each full bin integrates a linear function exactly. Each width has at
    # most one partially covered bin per side (two copies at the origin).
    right = np.searchsorted(t, hi, side="left")
    tails = np.r_[np.cumsum((t*n)[::-1])[::-1], 0.]
    counts = np.r_[np.cumsum(n[::-1])[::-1], 0]
    area[:] = (hi-lo) * (tails[right] - (hi+lo)*.5*counts[right])
    idx = np.floor(t/step + .5).astype(np.int64)
    mask = idx <= len(centers)//2
    j = idx[mask]
    part = np.maximum(0., t[mask] - np.maximum(0., (j-.5)*step))**2 * n[mask] / 2
    mid = len(centers)//2
    np.add.at(area, mid+j, part)
    np.add.at(area, mid-j, part)
    area[mid] = np.sum(n * (2*t*np.minimum(t,step/2) - np.minimum(t,step/2)**2))
    return area


def cross_correlation(data, channel_a, channel_b, *, bin_ns=10., limit_ns=500., gate_us=None):
    """All A/B pairs per gate. Positive lag means B follows A. Half-open bins."""
    if channel_a==channel_b or not {channel_a,channel_b} <= set(data.channels):
        raise ValueError("请选择两个不同且已采集的信号通道")
    step = round(float(bin_ns)*1000)
    limit = round(float(limit_ns)*1000)
    if not 1 <= step <= limit <= 10**15 or limit//step > 10000:
        raise ValueError("Bin 至少 1 ps，范围至少一个 Bin，每侧最多 10000 个 Bin")
    half = limit//step
    centers = np.arange(-half,half+1,dtype=np.int64)*step
    hist = np.zeros(len(centers),dtype=np.int64)
    a,b = data.channels[channel_a],data.channels[channel_b]
    def index(c):
        stops=np.cumsum(c.counts,dtype=np.int64)
        result={(int(l),int(g)):(int(end-n),int(end),i) for i,(l,g,n,end) in
                enumerate(zip(c.loops,c.gates,c.counts,stops))}
        if len(result)!=len(c.counts):
            raise ValueError("通道中存在重复 Loop / Gate")
        return result
    ia,ib=index(a),index(b)
    if not ia or ia.keys()!=ib.keys():
        raise ValueError("两路 Gate 不完整或没有有效 Gate")
    widths=a.durations_ps
    if widths is None:
        if gate_us is None or float(gate_us)<=0:
            raise ValueError("旧文件 缺少门宽，请填写已知门宽 (μs) 后重新计算")
        widths=np.full(len(ia),round(float(gate_us)*1e6),dtype=np.int64)
        if max(a.times_ps.max(initial=0),b.times_ps.max(initial=0))>widths[0]:
            raise ValueError("检测到超过输入门宽的时间戳")
    if np.any(widths<=0):
        raise ValueError("无效门宽")
    lower=int(centers[0])-step//2
    upper=int(centers[-1])+step-step//2
    for key,(start,end,i) in ia.items():
        first,last,j=ib[key]
        if b.durations_ps is not None and b.durations_ps[j]!=widths[i]:
            raise ValueError("同一 Gate 两路门宽不一致")
        if first==last or start==end:
            continue
        x,y=a.times_ps[start:end],b.times_ps[first:last]
        # Small sparse gates: direct differences; never form a full dense matrix.
        if len(x)*len(y)<=4096:
            dt=(y[:,None]-x).ravel()
            dt=dt[(dt>=lower)&(dt<upper)]
            np.add.at(hist,(dt-lower)//step,1)
            continue
        y=np.sort(y)
        for offset in range(0,len(x),4096):
            xs=x[offset:offset+4096]
            lo=np.searchsorted(y,xs+lower)
            hi=np.searchsorted(y,xs+upper)
            cumulative=np.cumsum(hi-lo)
            for pos in range(0,int(cumulative[-1]),131072):
                ids=np.arange(pos,min(pos+131072,int(cumulative[-1])))
                ix=np.searchsorted(cumulative,ids,side="right")
                dt=y[hi[ix]-cumulative[ix]+ids]-xs[ix]
                hist+=np.bincount((dt-lower)//step,minlength=len(hist))
    na,nb=len(a.times_ps),len(b.times_ps)
    expected=exposure(widths,centers,step)*(na/widths.sum(dtype=float))*(nb/widths.sum(dtype=float))
    g=np.divide(hist,expected,out=np.full(len(hist),np.nan),where=expected>0)
    return Correlation(centers/1000.,hist,expected,g,len(ia),na,nb,step,
                       "duration_ps" if data.measured else f"{gate_us} μs")
