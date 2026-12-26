"""Offline cross-experiment analysis. All raw data remains keyed by experiment."""
from dataclasses import dataclass,field,asdict
from decimal import Decimal,InvalidOperation
from pathlib import Path
import math
import numpy as np
from . import atom,analysis,comparison,scan_data,varlist
from .correlation import cross_correlation

OPS=comparison.OPERATIONS
KINDS=("平均光子数 ± SEM","时间轨迹","直方图","g²(τ)","原子占据","跨实验运算")
MODES=("叠加","并排","瀑布","瀑布 3D","热图")
SHARED=("camera","repeat","spec","mask","frames","roi","channel","partner","width")


@dataclass
class Experiment:
    name:str
    folder:str=""
    camera:str=""
    list_path:str=""
    enabled:bool=True
    color:str="#138dcc"
    style:int=0
    repeat:int=30
    spec:str="All:*"
    group:str=""
    mask:str=""
    frames:int=1
    roi:str=""
    channel:int=1
    partner:int=2
    width:str=""
    unit:str=""
    factor:str="1"
    offset:str="0"
    shared:list=field(default_factory=list)

    def resolved(self,defaults):
        settings=asdict(self)
        for k in self.shared:
            if k not in SHARED:raise ValueError("未知共享字段")
            settings[k]=getattr(defaults,k)
        return Experiment(**settings)

    def bounds(self):
        if not self.roi.strip():return None
        ab=self.roi.replace("，",",").split(",")
        if len(ab)!=2:raise ValueError("ROI 填写 起点,终点 (μs)")
        return comparison.interval(*ab)

    def gates(self):
        groups=atom.groups(self.spec,self.repeat)
        name=self.group.strip() or next(iter(groups))
        if name not in groups:raise ValueError(f"找不到 Gate 组 {name}")
        return name

    def aligned(self,value):
        scale,offset=Decimal(self.factor),Decimal(self.offset)
        if not scale.is_finite() or not scale or not offset.is_finite():
            raise ValueError("Variable 缩放必须非零且偏移必须有限")
        try:
            x=Decimal(value)
        except InvalidOperation:
            if scale!=1 or offset:raise ValueError("文本变量不支持换算")
            return value
        x=x*scale+offset
        if not x.is_finite() or not math.isfinite(float(x)):raise ValueError("Variable 超出范围")
        return (format(x.normalize(),"f") if -12<=x.adjusted()<=15 else str(x.normalize())) if x else "0"

    def validate(self):
        if not self.name.strip():raise ValueError("实验名不能为空")
        if not 1<=self.repeat<=1000000 or not 1<=self.frames<=10000:raise ValueError("门数或帧数不合法")
        if not 1<=self.channel<=8 or not 1<=self.partner<=8:raise ValueError("请选择通道 1–8")
        if self.style not in range(5):raise ValueError("未知线型")
        self.aligned("0")
        self.bounds()
        self.gates()
        atom.condition(self.mask,self.frames)


@dataclass
class Point:
    raw:str
    source:str
    counts:dict
    info:tuple
    stat:object=None
    trend:object=None
    corr:object=None
    occupation:dict=field(default_factory=dict)


def analyze(experiments,defaults,options,cache=None):
    cache=cache or scan_data.Cache()
    result={}
    unit=None
    for entry in experiments:
        if not entry.enabled:continue
        e=entry.resolved(defaults)
        try:
            e.validate()
            if e.name in result:raise ValueError("重复实验名")
            if unit is not None and unit!=e.unit:
                raise ValueError("请先通过缩放和偏移统一各实验的输出单位")
            unit=e.unit
            folder=Path(e.folder)
            if (folder / "photondata").is_dir():
                folder = folder / "photondata"
            camera = e.camera or (str(folder.parent) if folder.name.lower() == "photondata" else "")
            if not e.folder or not (folder.is_dir() or (folder.is_file() and folder.suffix.lower() in analysis.SUFFIXES)):
                raise ValueError("请选择光子数据 文件或目录")
            paths=[folder] if folder.is_file() else analysis.photon_files(folder)
            stamps=[]
            for p in paths:
                stat=p.stat()
                stamps.append((str(p.resolve()),stat.st_size,stat.st_mtime_ns))
            data=cache.load(stamps)
            list_path=Path(e.list_path) if e.list_path else folder/"VarList.txt"
            missing=[]
            values=tuple(data)
            if e.list_path or (folder.is_dir() and list_path.is_file()):
                values=varlist.read(list_path)
                data,missing=varlist.ordered(data,values)
            if len(set(map(varlist.key,values)))!=len(values):raise ValueError("变量值有重复")
            points={}
            group=e.gates()
            spec=group+":"+','.join(map(str,atom.groups(e.spec,e.repeat)[group]))
            for v,d in data.items():
                key=e.aligned(v)
                if key in points:raise ValueError("Variable 换算后重复")
                if e.channel not in d.channels:raise ValueError(f"{v} 缺少 CH{e.channel}")
                pt=Point(v,str(d.path),{},())
                def collect(_,subset):
                    pt.counts=comparison.loop_means(subset)[e.channel]
                    if options["kind"]==3:
                        pt.corr=cross_correlation(subset,e.channel,e.partner,bin_ns=options["g_bin"],
                                             limit_ns=options["limit"],gate_us=e.width or None)
                mask=e.mask
                if options["kind"]==4 and not mask.strip():mask=f"F{options['frame']}>=0"
                groups,pt.info=atom.summarize(d,e.repeat,tuple(d.channels),spec,mask,camera,e.frames,
                     float(options["bin"]), "loop",len(values)==1,None,collect,e.bounds(),pt.occupation)
                if groups:pt.stat,pt.trend=groups[group][e.channel]
                points[key]=pt
            result[e.name]=(e,points,missing)
        except (ValueError,KeyError,ArithmeticError,OSError,IndexError) as exc:
            raise ValueError(f"{e.name} · {exc}") from exc
    if not result:raise ValueError("请勾选实验")
    return result


def propagate(points,operation):
    """Delta method using contributions indexed by actual CSV and physical Loop."""
    a,b=[p.trend.count for p in points[:2]]
    c=points[2].trend.count if len(points)==3 else 0.
    op=OPS.index(operation)
    if op==0:y,grad=a+b,(1.,1.)
    elif op==1:y,grad=a-b,(1.,-1.)
    else:
        num,den=((a,b),(a-b,a+b),(a-c,b-c))[op-2]
        if den==0:return math.nan,math.nan,"分母为零"
        y=num/den
        if op==2:grad=(1/den,-y/den)
        elif op==3:grad=((1-y)/den,(-1-y)/den)
        else:grad=(1/den,-y/den,(y-1)/den)
    contributions={}
    for p,g in zip(points,grad):
        n=len(p.counts)
        if n<2:return y,math.nan,"有效 Loop 不足"
        for l,value in p.counts.items():
            key=(p.source,l)
            contributions[key]=contributions.get(key,0.)+g*(value-p.trend.count)/math.sqrt(n*(n-1))
    return y,math.sqrt(sum(z*z for z in contributions.values())),""


def calculate(result,names,operation,paired=False):
    n=3 if operation==OPS[4] else 2
    sets=[result[name][1] for name in names[:n]]
    if len(sets)!=n:raise ValueError("请选择运算实验")
    for v in sorted(set().union(*sets),key=analysis.variable_key):
        pts=[s.get(v) for s in sets]
        sizes=[len(p.counts) if p else 0 for p in pts]
        if not all(sizes):
            yield v,math.nan,math.nan,sizes,"缺少变量或有效 Loop"
        elif paired:
            common=set.intersection(*(set(p.counts) for p in pts))
            cols={i:{1:{j:p.counts[j] for j in common}} for i,p in enumerate(pts)}
            r=comparison.compare(cols,[(i,1) for i in range(n)],operation)
            yield v,r.mean,r.sem,sizes,f"共同 {len(common)}，有效 {len(r.values)}，零分母 {r.excluded}"
        else:
            y,se,note=propagate(pts,operation)
            yield v,y,se,sizes,note


def series(pt,kind,opts):
    st=pt.stat
    if st is None:return np.array([]),np.array([])
    if kind==1:
        return (st.edges_us[:-1]+st.edges_us[1:])/2,analysis.trace_values(st,opts["unit"])
    if kind==2:
        xs=np.arange(max(st.histogram,default=0)+1)
        values=np.array([st.histogram.get(i,0) for i in xs],float)
        return xs,values/st.n_gates if opts["probability"] else values
    if kind==3:return pt.corr.delay_ns,pt.corr.g2
    cells=pt.occupation.get(opts["frame"],{})
    xs=sorted(cells)
    return np.array(xs),np.array([cells[i][0]/cells[i][1] for i in xs])


def decode(payload):
    if not isinstance(payload,dict) or payload.get("schema")!="photon/1":raise ValueError("工作空间版本不支持")
    def parse(row):
        exp=Experiment(**row)
        for key,default in asdict(Experiment("")).items():
            if type(getattr(exp,key))!=type(default):raise ValueError(f"实验字段错误 {key}")
        if not set(exp.shared)<=set(SHARED) or exp.style not in range(5):raise ValueError("无效的工作空间设置")
        return exp
    entries=[parse(row) for row in payload["experiments"]]
    if len({e.name for e in entries})!=len(entries):raise ValueError("实验名重复")
    return entries,parse(payload["defaults"]),payload["options"]
