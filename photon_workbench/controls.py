"""Photon Workbench view preferences. Never writes the acquisition config."""
import json
from pathlib import Path
import math
from PySide6 import QtCore as C, QtWidgets as W
from . import views, atom, comparison, analysis


class Selection:
    def __init__(self,h,layout):
        self.host=h
        self.keys=None
        self.order=views.select(["列表顺序","数值升序","数值降序"])
        self.merge=W.QCheckBox("合并统计")
        self.order.currentIndexChanged.connect(h.update_now)
        self.merge.clicked.connect(h.update_now)
        layout.addWidget(self.order)
        h.experiments.setSelectionMode(W.QAbstractItemView.ExtendedSelection)
        h.experiments.setToolTip("Ctrl / Shift 多选后点「仅选中」或「排除」。双击查看单点。")
        h.experiments.itemDoubleClicked.connect(self.inspect)
        views.row(layout,views.btn("仅选中",lambda:self.apply("only")),
                  views.btn("排除",lambda:self.apply("exclude")),views.btn("全部",self.reset))
        views.row(layout,views.btn("范围 / 步长",self.range_dialog),self.merge)

    def inspect(self,item):
        v=item.data(C.Qt.UserRole)
        idx=self.host.variable.findText(v)
        if idx>0:
            self.host.variable.setCurrentIndex(idx)
        else:
            self.keys=(v,)
            self.merge.setChecked(False)
            self.host.update_now()

    def reset(self):
        self.keys=None
        self.host.update_now()

    def apply(self,mode):
        h=self.host
        picked={x.data(C.Qt.UserRole) for x in h.experiments.selectedItems() if not x.isHidden()}
        if not picked:
            h.status.setText("请先用 Ctrl 或 Shift 选择变量")
            return
        keys=[v for v in h.all_keys if v in picked] if mode=="only" else [
              v for v in h.all_keys if v not in picked and (self.keys is None or v in self.keys)]
        if not keys:
            h.status.setText("请至少保留一个变量")
            return
        self.keys=tuple(keys)
        h.update_now()

    def range_dialog(self):
        h=self.host
        if not h.all_keys:
            h.status.setText("请先加载数据")
            return
        d=W.QDialog(h)
        d.setWindowTitle("Variable 范围 · 含首尾")
        form=W.QFormLayout(d)
        start,end=(views.select(h.all_keys) for _ in range(2))
        end.setCurrentIndex(len(h.all_keys)-1)
        step=W.QSpinBox()
        step.setRange(1,len(h.all_keys))
        for name,w in (("首点",start),("末点",end),("每 N 点取 1 点",step)):
            form.addRow(name,w)
        form.addRow(views.btn("应用范围",d.accept))
        if d.exec():
            first,last=sorted([start.currentIndex(),end.currentIndex()])
            self.keys=tuple(h.all_keys[first:last+1:step.value()])
            h.update_now()


def fields(h):
    s=h.scan
    return dict(repeat=h.repeat,frames=h.frames,groups=h.spec,atom_mask=h.rule,roi=h.roi_on,
                start_us=h.start_us,end_us=h.end_us,bin_us=h.bin,unit=h.trace_unit,sem=h.sem,
                g2_bin=h.gbin,g2_limit=h.limit,legacy_width=h.width,kind=s.kind,mode=s.mode,frame=s.frame,
                sort=h.pick.order,pool=h.pick.merge,split=h.split_mode,**s.tools.flags)


def value(w):
    if isinstance(w,W.QCheckBox):return w.isChecked()
    if isinstance(w,W.QComboBox):return w.currentIndex()
    if isinstance(w,W.QSpinBox):return w.value()
    return w.text()


def snapshot(h):
    s=h.scan
    return dict(schema=1,settings={k:value(w) for k,w in fields(h).items()},
                variables=h.pick.keys,selection=s.selection,plot=s.tools.options,
                single=[w.currentData() for w in (s.group,s.ch,s.other,h.ca,h.cb)],
                channels={str(ch):[b.isChecked(),e.text()] for ch,(b,e) in h.channels.entries.items()})


def restore(h,data):
    if not isinstance(data,dict) or data.get("schema")!=1:
        raise ValueError("不支持的分析模板")
    f=fields(h)
    state=data["settings"]
    for k,w in f.items():
        v=state[k]
        if type(v)!=type(value(w)):
            raise ValueError(k)
        if isinstance(w,W.QComboBox) and not 0<=v<w.count():raise ValueError(k)
        if isinstance(w,W.QSpinBox) and not w.minimum()<=v<=(state["frames"] if k=="frame" else w.maximum()):raise ValueError(k)
    if not h.repeat.isEnabled() and state["repeat"]!=h.repeat.value():
        raise ValueError("模板门数与实时实验不一致")
    groups=atom.groups(state["groups"],state["repeat"])
    atom.condition(state["atom_mask"],state["frames"])
    if state["roi"]:comparison.interval(state["start_us"],state["end_us"])
    for k in ("bin_us","g2_bin","g2_limit"):
        if not 0<float(state[k])<math.inf:raise ValueError(k)
    s=h.scan
    opts=data["plot"]
    s.tools.validate(opts)
    keys=data["variables"]
    if keys is not None and (not keys or not set(keys)<=set(h.all_keys)):
        raise ValueError("当前数据缺少模板中的变量")
    sel=data["selection"]
    chs=set(h.channels.entries)
    if sel is not None:
        if len(sel)!=3 or not all(sel) or not set(sel[0])<=set(groups) or not set(sel[1]+sel[2])<=chs:
            raise ValueError("模板的组或通道与数据不一致")
    single=data["single"]
    if len(single)!=5 or any(c not in chs for c in single[1:] if c is not None):
        raise ValueError("模板通道不匹配")
    if not sel and single[0] and single[0] not in groups:
        raise ValueError("请先应用 Gate 分组再保存模板")
    for name,(on,alias) in data["channels"].items():
        if int(name) not in chs or type(on)!=bool or not isinstance(alias,str):raise ValueError("通道不匹配")
    with C.QSignalBlocker(s.frame):s.frame.setMaximum(state["frames"])
    for k,w in f.items():
        v=state[k]
        with C.QSignalBlocker(w):
            if isinstance(w,W.QCheckBox):w.setChecked(v)
            elif isinstance(w,W.QComboBox):w.setCurrentIndex(v)
            elif isinstance(w,W.QSpinBox):w.setValue(v)
            else:w.setText(v)
    for name,(on,alias) in data["channels"].items():
        b,e=h.channels.entries[int(name)]
        with C.QSignalBlocker(b):b.setChecked(on)
        e.setText(alias)
    for w in (h.start_us,h.end_us):w.setEnabled(state["roi"])
    h.pick.keys=tuple(keys) if keys else None
    s.tools.options=opts.copy()
    s.selection=tuple(map(tuple,sel)) if sel else None
    for w,v in zip((s.group,s.ch,s.other,h.ca,h.cb),single):
        with C.QSignalBlocker(w):
            if v is not None:
                if w.findData(v)<0:w.addItem(str(v),v)
                w.setCurrentIndex(w.findData(v))
    s.tools.reset_camera()
    h.tabs.setCurrentWidget(s)
    h.update_now()


def preset(h,save):
    if not h.last_result:
        h.status.setText("请先打开数据并应用分析设置")
        return
    select=W.QFileDialog.getSaveFileName if save else W.QFileDialog.getOpenFileName
    path,_=select(h,"分析模板","analysis.json" if save else "","分析模板 (*.json)")
    if not path:return
    try:
        if save:
            payload=json.dumps(snapshot(h),ensure_ascii=False,indent=2)
            out=C.QSaveFile(path)
            raw=payload.encode()
            if not out.open(C.QIODevice.WriteOnly) or out.write(raw)!=len(raw) or not out.commit():
                raise OSError(out.errorString())
            h.status.setText("已保存分析模板 "+path)
        else:
            restore(h,json.loads(Path(path).read_text(encoding="utf-8-sig")))
    except (OSError,ValueError,TypeError,KeyError,IndexError,AttributeError,OverflowError) as e:
        h.status.setText("模板未应用 · "+str(e))


class PlotTools:
    limits={"X 比例":(.3,2.,1.),"纵深":(.2,2.,1.),"Z 比例":(.2,2.,1.),
            "线宽":(.5,5.,1.7),"填充 %":(0.,100.,16.),"瀑布间距":(.1,5.,1.12)}
    def __init__(self,page,box):
        self.page=page
        self.busy=False
        self.flags={}
        self.options={k:v[2] for k,v in self.limits.items()}
        self.options.update(view=0,spacing=False,palette=0)
        row=W.QHBoxLayout()
        box.addLayout(row)
        for key,title in (("link_x","联动 X"),("link_y","联动 Y"),("link_z","统一 Z / 色阶"),
                          ("camera","同步视角"),("cursor","十字线"),("norm","归一化")):
            b=W.QCheckBox(title)
            b.setChecked(key in ("camera","link_z"))
            self.flags[key]=b
            b.clicked.connect(page.draw)
            row.addWidget(b)
        row.addStretch()
        row.addWidget(views.btn("视图设置",self.configure))
        row.addWidget(views.btn("复位",self.reset))
        self.flags["norm"].setToolTip("轨迹与 g² 各曲线除以自身峰值，直方图转为概率。图数据仍导出原始值。")

    def validate(self,opts):
        if set(opts)!=set(self.options):raise ValueError("显示选项不完整")
        for key,(lo,hi,_) in self.limits.items():
            if not lo<=opts[key]<=hi:raise ValueError(key)
        for k in ("view","palette"):
            if type(opts[k])!=int or not 0<=opts[k]<=3:raise ValueError(k)
        if type(opts["spacing"])!=bool:raise ValueError("spacing")

    def configure(self):
        dlg=W.QDialog(self.page)
        dlg.setWindowTitle("瀑布与热图设置")
        form=W.QFormLayout(dlg)
        fields={}
        for k,(lo,hi,_) in self.limits.items():
            val=W.QDoubleSpinBox()
            val.setRange(lo,hi)
            val.setSingleStep(.1 if hi<10 else 5)
            val.setValue(self.options[k])
            fields[k]=val
            form.addRow(k,val)
        for k,label,choices in (("view","3D 方向",["斜视","俯视","正视","侧视"]),
                                ("palette","色带",["蓝绿黄","紫红黄","蓝白红","青蓝"])):
            combo=views.select(choices)
            combo.setCurrentIndex(self.options[k])
            fields[k]=combo
            form.addRow(label,combo)
        fields["spacing"]=W.QCheckBox("按数值间距排列 3D 变量")
        fields["spacing"].setChecked(self.options["spacing"])
        form.addRow(fields["spacing"])
        form.addRow(views.btn("应用",dlg.accept))
        if dlg.exec():
            self.options={k:(w.value() if k in self.limits else value(w)) for k,w in fields.items()}
            self.reset()

    def reset(self):
        self.reset_camera()
        self.page.draw()

    def reset_camera(self):
        for panel in self.page.panels:
            panel.water.options=self.options
            panel.water.reset()

    def on(self,key):
        return self.flags[key].isChecked()

    def bind(self,p):
        p.plot.getViewBox().sigRangeChanged.connect(lambda vb,ranges,changed:self.sync(p,ranges,changed))
        p.water.changed.connect(lambda:self.rotate(p))

    def rotate(self,origin):
        if self.on("camera"):
            for p in self.page.active:
                if p is origin:continue
                for k in ("azimuth","elevation","zoom"):
                    setattr(p.water,k,getattr(origin.water,k))
                p.water.update()

    def sync(self,p,ranges,changed):
        if self.busy or p not in self.page.active:return
        self.busy=True
        try:
            for q in self.page.active:
                if q is p:continue
                if changed[0] and self.on("link_x"):q.plot.setXRange(*ranges[0],padding=0)
                if changed[1] and self.on("link_y"):q.plot.setYRange(*ranges[1],padding=0)
        finally:
            self.busy=False

    def finish(self):
        panels=self.page.active
        if not panels:return
        if self.on("link_z"):
            high=max((p.high for p in panels),default=0) or 1.
            for p in panels:
                if p.image is not None:p.levels(high)
                if p.water.lines:p.water.set_peak(high)
        for axis,key in enumerate(("link_x","link_y")):
            if not self.on(key):continue
            ranges=[p.plot.getViewBox().childrenBounds()[axis] for p in panels]
            ranges=[r for r in ranges if r and r[0] is not None and r[1] is not None]
            if ranges:
                lo=min(r[0] for r in ranges)
                hi=max(r[1] for r in ranges)
                if hi>lo:
                    for p in panels:
                        (p.plot.setYRange if axis else p.plot.setXRange)(lo,hi,padding=.025)
        if self.on("camera"):self.rotate(panels[0])
