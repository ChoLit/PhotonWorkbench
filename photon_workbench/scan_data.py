"""Non-Qt scan utilities. One cache per window, used only by its analysis worker."""
from collections import OrderedDict
from pathlib import Path
import numpy as np
from . import analysis as a


class Cache:
    def __init__(self,limit=384*1024**2):
        self.entries=OrderedDict()
        self.size=0
        self.limit=limit
        self.hits=0
        self.reads=0

    def load(self,stamps):
        result={}
        for key in stamps:
            if key in self.entries:
                self.hits+=1
                self.entries.move_to_end(key)
                item=self.entries[key][0]
            else:
                p=Path(key[0])
                item=a.load_file(p,growing=True)
                self.reads+=1
                if item is None:
                    continue
                stat=p.stat()
                if (stat.st_size,stat.st_mtime_ns)==key[1:]:
                    cost=1024+len(item.loops)*40+sum(arr.nbytes for c in item.channels.values()
                        for arr in vars(c).values() if arr is not None)
                    if cost<=self.limit:
                        while self.entries and self.size+cost>self.limit:
                            self.size-=self.entries.popitem(last=False)[1][1]
                        self.entries[key]=(item,cost)
                        self.size+=cost
            a.add_variable(result,item)
        if not result:
            raise ValueError("没有找到符合格式的门控 CSV 或 HDF5")
        return dict(sorted(result.items(),key=lambda pair:a.variable_key(pair[0])))


def pool(parts):
    """Reindex each (variable, loop) once per already masked gate group."""
    if len({d.measured for d in parts})>1:
        raise ValueError("请分开合并含门宽和不含门宽的文件，或设置统一 ROI")
    channels={}
    offsets=np.cumsum([0]+[len(d.loops) for d in parts])
    for ch in parts[0].channels:
        cs=[d.channels[ch] for d in parts]
        ids=np.concatenate([np.searchsorted(d.loops,c.loops)+1+n for d,c,n in zip(parts,cs,offsets)])
        def join(field):
            return np.concatenate([getattr(c,field) for c in cs])
        channels[ch]=a.Channel(ids,join("gates"),join("counts"),join("times_ps"),
                               join("durations_ps") if parts[0].measured else None)
    return a.Data(None,"Pooled",tuple(range(1,int(offsets[-1])+1)),channels,())


def heat(lines,variables,kind):
    """An absent photon number means zero. Missing exposure or g² stays NaN."""
    width=max(len(x) for _,x,y in lines)
    if width*len(variables)>12000000:
        raise ValueError("热图过大，请减少变量或增大 Bin")
    matrix=np.full((len(variables),width),np.nan)
    index={v:i for i,v in enumerate(variables)}
    for v,x,y in lines:
        row=matrix[index[v]]
        if kind==3:
            row[:]=0
        row[:len(y)]=y
    return matrix


def numeric_depth(values):
    try:
        xs=np.array(values,float)
        if len(xs)>1 and np.all(np.isfinite(xs)) and len(np.unique(xs))==len(xs):
            return (xs-xs.min())/np.ptp(xs)
    except ValueError:
        pass
    return None
