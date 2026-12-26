"""Ordered Tagger and PyBSI scan points, matched by value, never by directory order."""
from pathlib import Path
from spcm_tagger.analysis import variable_key


def read(path):
    path=Path(path)
    try:
        raw=path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raw=path.read_text(encoding="gb18030")
    return tuple(x for line in raw.splitlines() if (x:=line.split("#",1)[0].strip()))


def key(v):
    parts=variable_key(str(v))
    return parts[:2] if parts[0]==0 else (1,str(v))


def ordered(data, values):
    if not values:
        raise ValueError("VarList 为空")
    lookup={}
    for v in data:
        if key(v) in lookup:
            raise ValueError(f"多个文件对应同一变量 {v}")
        lookup[key(v)]=v
    found={}
    missing=[]
    seen=set()
    for value in values:
        k=key(value)
        if k in seen:
            raise ValueError(f"VarList 重复变量 {value}")
        seen.add(k)
        if k in lookup:
            v=lookup[k]
            found[v]=data[v]
        else:
            missing.append(str(value))
    if not found:
        raise ValueError("尚未找到与 VarList 匹配的光子数据")
    return found,missing


def gate_means(data):
    import numpy as np
    out={}
    for ch,c in data.channels.items():
        ids,idx,n=np.unique(c.gates,return_inverse=True,return_counts=True)
        out[ch]=dict(zip(map(int,ids),map(float,np.bincount(idx,weights=c.counts)/n)))
    return out
