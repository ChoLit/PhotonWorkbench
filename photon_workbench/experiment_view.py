"""Non-modal saved-experiment workspace for Photon Workbench."""
import csv,json,math
from dataclasses import asdict,replace
from pathlib import Path
import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore as C,QtWidgets as W,QtGui as G
from . import views,cross,analysis,scan_data
from .waterfall import Waterfall
from .views import btn,row,select,fmt

LABELS=dict(name="实验名",folder="光子数据",camera="PyBSI 目录",list_path="VarList 文件",color="颜色",
            style="线型",repeat="Gates / Loop",spec="Gate 分组",group="使用组",mask="原子 Mask",
            frames="Frames / Loop",roi="ROI (μs)",channel="信号 CH / A",partner="关联 CH B",
            width="旧门宽 (μs)",unit="输出单位",factor="Variable ×",offset="再加偏移")
HINT=dict(roi="5,20  ·  留空使用全门",group="留空使用第一组",mask="F1=1  ·  留空不过滤",
          list_path="可选，自动识别 VarList.txt",unit="如 kHz，所有实验须一致",camera="使用原子筛选或占据图时选择")


def spin(n,maximum):
    b=W.QSpinBox()
    b.setRange(1,maximum)
    b.setValue(n)
    return b


class Editor(W.QDialog):
    def __init__(self,owner,e,common=False):
        super().__init__(owner)
        self.setWindowTitle("共享分析设置" if common else "实验设置")
        self.resize(665,662)
        box=W.QVBoxLayout(self)
        box.addWidget(W.QLabel("修改共享值后，仅勾选了「共享」的字段跟随更新。" if common else
            "每项可独立设置。使用同一数据比较不同 Mask 时，复制实验并修改名称和筛选条件。"))
        area=W.QScrollArea()
        area.setWidgetResizable(True)
        box.addWidget(area,1)
        inner=W.QWidget()
        inner.setObjectName("page")
        area.setWidget(inner)
        form=W.QGridLayout(inner)
        form.setColumnStretch(1,1)
        self.widgets={}
        self.shared={}
        for k,title in LABELS.items():
            if common and k not in cross.SHARED:continue
            value=getattr(e,k)
            if k=="style":
                w=select(["实线","虚线","点线","点划线","双点划线"])
                w.setCurrentIndex(value)
            elif type(value)==int:
                w=spin(value,dict(repeat=1000000,frames=10000).get(k,8))
            else:
                w=W.QLineEdit(value)
                w.setPlaceholderText(HINT.get(k,""))
            i=len(self.widgets)
            self.widgets[k]=w
            form.addWidget(W.QLabel(title),i,0)
            form.addWidget(w,i,1)
            if k in ("folder","camera","list_path","color"):
                form.addWidget(btn("目录…" if k=="folder" else "选择…",lambda _,k=k:self.browse(k)),i,2)
                if k=="folder":
                    form.addWidget(btn("单文件…",lambda:self.browse("csv")),i,3)
            if not common and k in cross.SHARED:
                ck=W.QCheckBox("共享")
                ck.setToolTip("共享值  "+str(getattr(owner.defaults,k)))
                ck.setChecked(k in e.shared)
                w.setDisabled(ck.isChecked())
                ck.toggled.connect(w.setDisabled)
                self.shared[k]=ck
                form.addWidget(ck,i,3)
        self.note=W.QLabel()
        self.note.setWordWrap(True)
        box.addWidget(self.note)
        def save():
            values={k:w.value() if isinstance(w,W.QSpinBox) else w.currentIndex() if isinstance(w,W.QComboBox)
                    else w.text().strip() for k,w in self.widgets.items()}
            new=replace(e,**values,shared=[k for k,b in self.shared.items() if b.isChecked()])
            try:
                new.resolved(owner.defaults).validate()
                if not common:
                    if not new.folder:raise ValueError("需要选择光子数据 目录")
                    if any(x is not e and x.name==new.name for x in owner.items):raise ValueError("实验名重复")
                    if not G.QColor(new.color).isValid():raise ValueError("颜色无效")
                self.result_entry=new
                self.accept()
            except (ArithmeticError,ValueError) as exc:self.note.setText(str(exc))
        row(box,None,btn("取消",self.reject),btn("应用",save))

    def browse(self,k):
        w=self.widgets["folder" if k=="csv" else k]
        if k=="csv":
            path=W.QFileDialog.getOpenFileName(self,"光子数据",w.text(),"Photon data (*.csv *.h5 *.hdf5)")[0]
            if path:self.widgets["list_path"].clear()
        elif k=="color":
            c=W.QColorDialog.getColor(G.QColor(w.text()),self)
            path=c.name() if c.isValid() else ""
        elif k=="list_path":
            path=W.QFileDialog.getOpenFileName(self,"VarList",w.text(),"VarList (*.txt)")[0]
        else:path=W.QFileDialog.getExistingDirectory(self,LABELS[k],w.text())
        if path:
            if k=="folder" and w.text()!=path:self.widgets["list_path"].clear()
            w.setText(path)


class Manager(W.QDialog):
    def __init__(self,host):
        super().__init__(host)
        self.host=host
        self.setWindowTitle("Photon Workbench   /   实验比较   ·   1.7.3")
        self.setWindowFlag(C.Qt.WindowMinMaxButtonsHint)
        self.resize(1330,800)
        self.items=[]
        self.defaults=cross.Experiment("Shared",camera=host.path.text(),repeat=host.repeat.value(),spec=host.spec.text(),
             mask=host.rule.text(),frames=host.frames.value(),width=host.width.text(),
             roi=host.start_us.text()+","+host.end_us.text() if host.roi_on.isChecked() else "")
        self.cache=scan_data.Cache()
        self.job=None
        self.results={}
        self.export_rows=[]
        self.dark=host.dark
        self.panels=[]
        self.pending=None
        self.current_path=""
        main=W.QVBoxLayout(self)
        heading=W.QLabel("Experiment Comparison")
        heading.setObjectName("heading")
        self.run=btn("计算 / 刷新",self.analyze)
        self.run.setObjectName("blue")
        row(main,heading,"跨实验比较",None,btn("打开工作空间",self.open_file),btn("另存工作空间",self.save_file),
            btn("导出 CSV",self.export),self.run)
        self.split=W.QSplitter()
        main.addWidget(self.split,1)
        left=W.QFrame()
        left.setObjectName("paper")
        left.setMinimumWidth(274)
        left.setMaximumWidth(400)
        self.split.addWidget(left)
        col=W.QVBoxLayout(left)
        row(col,"实验",None,btn("添加…",self.add),btn("共享设置",self.common))
        self.library=W.QListWidget()
        self.library.itemDoubleClicked.connect(lambda *_:self.edit())
        self.library.itemChanged.connect(self.toggle)
        self.library.currentRowChanged.connect(self.details)
        col.addWidget(self.library,1)
        row(col,btn("编辑",self.edit),btn("复制",self.duplicate),btn("移除",self.remove))
        self.detail=W.QLabel()
        self.detail.setTextFormat(C.Qt.PlainText)
        self.detail.setWordWrap(True)
        self.detail.setMinimumHeight(72)
        self.detail.setObjectName("formula")
        col.addWidget(self.detail)
        self.settings=W.QWidget()
        form=W.QFormLayout(self.settings)
        form.setContentsMargins(0,3,0,3)
        self.bin=W.QLineEdit(host.bin.text())
        self.g_bin=W.QLineEdit(host.gbin.text())
        self.limit=W.QLineEdit(host.limit.text())
        self.frame=spin(1,10000)
        self.unit=select(["counts","cps"])
        self.unit.setCurrentIndex(host.trace_unit.currentIndex())
        self.probability=W.QCheckBox("直方图显示概率")
        self.probability.setChecked(True)
        for label,w in (("时间 Bin (μs)",self.bin),("轨迹单位",self.unit),("g² Bin (ns)",self.g_bin),
                          ("±τ (ns)",self.limit),("占据帧",self.frame)):
            form.addRow(label,w)
        form.addRow(self.probability)
        col.addWidget(self.settings)
        right=W.QFrame()
        right.setObjectName("paper")
        self.split.addWidget(right)
        self.split.setSizes([300,990])
        box=W.QVBoxLayout(right)
        self.kind=select(cross.KINDS)
        self.mode=select(cross.MODES)
        self.var=select(["全部"])
        self.lock=W.QCheckBox("统一色阶 / Z")
        self.lock.setChecked(True)
        row(box,self.kind,self.mode,"Variable",self.var,self.lock,None,btn("图表复位",self.draw))
        self.math=W.QWidget()
        line=W.QHBoxLayout(self.math)
        line.setContentsMargins(0,0,0,0)
        self.op=select(cross.OPS)
        line.addWidget(self.op)
        self.terms=[select([]) for i in range(3)]
        for label,b in zip("ABC",self.terms):
            line.addWidget(W.QLabel(label))
            b.setMaximumWidth(160)
            line.addWidget(b,1)
            b.currentIndexChanged.connect(self.draw)
        self.paired=W.QCheckBox("同步 Loop 配对")
        self.paired.setToolTip("仅在已确认不同实验同编号 Loop 一一同步时启用。按共同编号逐轮运算。")
        line.addWidget(self.paired)
        box.addWidget(self.math)
        self.status=W.QLabel("添加包含光子数据 的目录。可复制同一实验并设置多个原子 Mask。")
        self.status.setTextFormat(C.Qt.PlainText)
        self.status.setObjectName("formula")
        self.status.setWordWrap(True)
        box.addWidget(self.status)
        self.stack=W.QSplitter(C.Qt.Vertical)
        box.addWidget(self.stack,1)
        self.area=W.QScrollArea()
        self.area.setWidgetResizable(True)
        self.canvas=W.QWidget()
        self.canvas.setObjectName("page")
        self.grid=W.QGridLayout(self.canvas)
        self.grid.setContentsMargins(0,0,0,0)
        self.area.setWidget(self.canvas)
        self.stack.addWidget(self.area)
        self.table=W.QTableWidget()
        self.table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.setAlternatingRowColors(True)
        self.stack.addWidget(self.table)
        self.stack.setSizes([520,158])
        self.cursor=W.QLabel()
        self.cursor.setTextFormat(C.Qt.PlainText)
        box.addWidget(self.cursor)
        for b in (self.var,self.mode,self.op,self.unit):b.currentIndexChanged.connect(self.draw)
        for b in (self.lock,self.paired,self.probability):b.toggled.connect(self.draw)
        self.kind.currentIndexChanged.connect(self.switch)
        self.frame.valueChanged.connect(self.invalidate)
        for w in (self.bin,self.g_bin,self.limit):
            w.textEdited.connect(self.invalidate)
            w.returnPressed.connect(self.analyze)
        self.switch()
        if (getattr(host,"folderpath",None) or len(host.files)==1) and host.source.currentIndex():
            self.items=[self.fresh()]
            self.rebuild()

    def fresh(self):
        directory=(getattr(self.host,"folderpath",None) or (self.host.files[0] if len(self.host.files)==1 else "")) if self.host.source.currentIndex() else ""
        e=replace(self.defaults,name=self.unique("实验"),folder=str(directory),camera=self.host.path.text(),
                  list_path=str(self.host.list_path or ""),color=self.host.colors[len(self.items)%len(self.host.colors)])
        return e

    def unique(self,base):
        i=1
        names={e.name for e in self.items}
        while f"{base} {i}" in names:i+=1
        return f"{base} {i}"

    def add(self):
        self.editor(self.fresh(),-1)

    def edit(self):
        i=self.library.currentRow()
        if i>=0:self.editor(self.items[i],i)

    def duplicate(self):
        i=self.library.currentRow()
        if i>=0:
            e=self.items[i]
            self.editor(replace(e,name=self.unique(e.name),enabled=True,color=self.host.colors[len(self.items)%len(self.host.colors)]),-1)

    def editor(self,e,i):
        d=Editor(self,e)
        if d.exec():
            if i<0:
                self.items.append(d.result_entry)
                i=len(self.items)-1
            else:self.items[i]=d.result_entry
            self.rebuild(i)
            self.invalidate()
        d.deleteLater()

    def common(self):
        d=Editor(self,self.defaults,True)
        if d.exec():
            self.defaults=d.result_entry
            self.details(self.library.currentRow())
            self.invalidate()
        d.deleteLater()

    def remove(self):
        i=self.library.currentRow()
        if i>=0:
            self.items.pop(i)
            self.rebuild(min(i,len(self.items)-1))
            self.invalidate()

    def toggle(self,item):
        self.items[self.library.row(item)].enabled=item.checkState()==C.Qt.Checked
        self.invalidate()

    def details(self,i):
        if i<0:
            self.detail.setText("双击实验编辑参数")
            return
        e=self.items[i].resolved(self.defaults)
        self.detail.setText(f"{e.name}    CH{e.channel}    {e.repeat} 门 / Loop\n{e.spec}\nMask  {e.mask or '全部'}    ROI  {e.roi or '全门'}")
        self.detail.setToolTip(e.folder+"\n"+e.camera)

    def rebuild(self,idx=0):
        with C.QSignalBlocker(self.library):
            self.library.clear()
            for e in self.items:
                item=W.QListWidgetItem(e.name)
                item.setForeground(G.QColor(e.color))
                item.setCheckState(C.Qt.Checked if e.enabled else C.Qt.Unchecked)
                item.setToolTip(e.folder)
                self.library.addItem(item)
            self.library.setCurrentRow(idx)
        self.details(self.library.currentRow())

    def invalidate(self,*_):
        self.results={}
        self.clear()
        self.status.setText("设置已变更，点击「计算 / 刷新」更新结果。")
        if self.job:self.pending=True

    def switch(self,*_):
        k=self.kind.currentIndex()
        self.math.setVisible(k==5)
        self.mode.setEnabled(k in (1,2,3,4))
        self.frame.setEnabled(k==4)
        if self.items:self.analyze()
        else:self.draw()

    def options(self):
        return dict(kind=self.kind.currentIndex(),mode=self.mode.currentIndex(),frame=self.frame.value(),
            bin=self.bin.text(),g_bin=self.g_bin.text(),limit=self.limit.text(),unit=self.unit.currentText(),
            probability=self.probability.isChecked(),lock=self.lock.isChecked(),paired=self.paired.isChecked(),
            op=self.op.currentIndex(),terms=[b.currentText() for b in self.terms],variable=self.var.currentData())

    def analyze(self,*_):
        if self.job:
            self.pending=True
            return
        from .live import Job
        self.invalidate()
        self.status.setText("正在后台读取并按实验分别筛选…")
        entries=[replace(e) for e in self.items]
        common=self.defaults
        opts=self.options()
        cache=self.cache
        self.job=Job(0,lambda:cross.analyze(entries,common,opts,cache))
        self.job.finished.connect(self.finish)
        self.run.setEnabled(False)
        self.job.start(C.QThread.LowPriority)

    def finish(self):
        j=self.job
        self.job=None
        self.run.setEnabled(True)
        j.deleteLater()
        if self.pending:
            self.pending=None
            self.analyze()
            return
        if j.error:
            self.status.setText("分析暂停 · "+j.error)
            return
        self.results=j.result
        keys=sorted({v for e,pts,m in self.results.values() for v in pts},key=analysis.variable_key)
        for i,b in enumerate([*self.terms,self.var]):
            old=b.currentData()
            with C.QSignalBlocker(b):
                b.clear()
                if i==3:b.addItem("全部",None)
                for key in (keys if i==3 else self.results):b.addItem(key,key)
                b.setCurrentIndex(b.findData(old) if old is not None and b.findData(old)>=0 else (0 if i==3 else min(i,b.count()-1)))
        self.draw()

    def clear(self):
        while self.grid.count():
            w=self.grid.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        self.panels=[]
        self.table.setRowCount(0)
        self.export_rows=[]
        self.cursor.clear()

    def panel(self,title,idx=0,count=1,water=False):
        w=W.QWidget()
        w.setObjectName("page")
        w.setMinimumHeight(280)
        w.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Ignored)
        box=W.QVBoxLayout(w)
        box.setContentsMargins(3,2,3,2)
        label=W.QLabel(title)
        label.setTextFormat(C.Qt.PlainText)
        label.setObjectName("section")
        box.addWidget(label)
        p=Waterfall() if water else pg.PlotWidget()
        if water:
            p.moved.connect(self.cursor.setText)
        else:
            p.addLegend(offset=(-8,8),colCount=2)
            views.style_plot(p,self)
            p.scene().sigMouseMoved.connect(lambda pos:self.hover(p,pos))
        box.addWidget(p,1)
        self.panels.append(p)
        self.grid.addWidget(w,idx//2,idx%2)
        return p

    def hover(self,p,pos):
        if p not in self.panels:return
        vb=p.getViewBox()
        if not vb.sceneBoundingRect().contains(pos):return
        t=vb.mapSceneToView(pos)
        if hasattr(p,"matrix"):
            xs,vs,z=p.matrix
            i,j=math.floor(t.y()),math.floor(t.x())
            if 0<=i<len(vs) and 0<=j<len(xs):
                self.cursor.setText(f"Variable {vs[i]}    x {xs[j]:.7g}    y {fmt(z[i,j])}")
        else:self.cursor.setText(f"x  {t.x():.7g}       y  {t.y():.7g}")

    def axes(self,p,x,y):
        ink="#c4d5eb" if self.dark else "#203b54"
        p.setLabel("bottom",x,color=ink)
        p.setLabel("left",y,color=ink)

    def fill(self,headers,rows):
        self.headers=headers
        self.export_rows=rows
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setRowCount(min(len(rows),1500))
        for i,r in enumerate(rows[:1500]):
            for j,v in enumerate(r):
                self.table.setItem(i,j,W.QTableWidgetItem(fmt(v) if isinstance(v,(float,np.floating)) else str(v)))
        self.table.resizeColumnsToContents()
        for j in range(len(headers)):
            self.table.setColumnWidth(j,max(76,self.table.columnWidth(j)+10))
        if len(rows)>1500:self.status.setText(self.status.text()+" · 表格预览 1500 行")

    def draw(self,*_):
        self.clear()
        if not self.results:return
        try:self.paint_results()
        except (ValueError,KeyError,IndexError,ArithmeticError,TypeError) as exc:
            self.clear()
            self.status.setText("无法绘图 · "+str(exc))

    def paint_results(self):
        opts=self.options()
        k,mode=opts["kind"],opts["mode"]
        v0=opts["variable"]
        unit=next(iter(self.results.values()))[0].unit
        variable="Variable"+(f" ({unit})" if unit else "")
        keys=sorted({v for e,pts,_ in self.results.values() for v in pts if v0 is None or v0==v},key=analysis.variable_key)
        xs,ticks=views.axis_for(keys)
        missing=sum(len(m) for e,pts,m in self.results.values())
        zero=sum(pt.stat is None for e,pts,m in self.results.values() for pt in pts.values())
        self.status.setText(f"{len(self.results)} 个实验    ·    {len(keys)} 个变量    ·    列表缺点 {missing}    ·    无有效 Loop {zero}    ·    SEM 按 Loop")
        self.status.setToolTip("\n".join(f"{e.name} 缺少 {', '.join(m)}" for e,pts,m in self.results.values() if m))
        if k==5:
            op=cross.OPS[opts["op"]]
            n=3 if opts["op"]==4 else 2
            self.terms[2].setEnabled(n==3)
            chosen=opts["terms"][:n]
            rows=[]
            for v,m,se,sizes,note in cross.calculate(self.results,chosen,op,opts["paired"]):
                if v in keys:rows.append([v,m,se,*sizes,note])
            p=self.panel(op)
            self.axes(p,variable,op)
            p.getAxis("bottom").setTicks(ticks)
            self.error_curve(p,[(xs[r[0]],r[1],r[2]) for r in rows],"#169fab",0,op)
            self.fill(["Variable","Result","SEM",*["Loops "+l for l in "ABC"[:n]],"Note"],rows)
            self.status.setText(("同步配对 · 按共同 Loop 先运算再平均" if opts["paired"] else
                "分别求均值再运算 · 一阶误差传播，同源文件 按 Loop 计入协方差")+"    ·    缺点或分母为零时留空")
            return
        rows=[]
        series=[]
        if k==0:
            p=self.panel("Mean count ± SEM")
            self.axes(p,variable,"Counts / gate")
            p.getAxis("bottom").setTicks(ticks)
        for e,points,_ in self.results.values():
            vals=[]
            for v in keys:
                pt=points.get(v)
                if k==0:
                    t=pt.trend if pt else None
                    y,se=(t.count,t.count_sem) if t else (np.nan,np.nan)
                    vals.append((xs[v],y,se))
                    rows.append([e.name,v,pt.raw if pt else "",e.gates(),e.channel,y,se,t.rate if t else np.nan,
                                 *(pt.info if pt else ("","","","")),e.mask,e.roi])
                elif pt:
                    x,y=cross.series(pt,k,opts)
                    if len(x):
                        series.append((e,v,x,y))
            if k==0:self.error_curve(p,vals,e.color,e.style,e.name)
        if k==0:
            self.fill(["Experiment","Variable","Original","Group","CH","Mean","SEM","cps","Loops","Complete","Pending","Partial","Mask","ROI μs"],rows)
            return
        if not series:raise ValueError("没有可比较的数据，请检查 Mask、帧号和 Variable")
        xlabel=["","Time (μs)","Photons / gate","τ (ns)","Site ID"][k]
        ylabel=["","Counts / bin / gate" if opts["unit"]=="counts" else "Rate (cps)",
                "Probability" if opts["probability"] else "Gates","g²(τ)","Occupancy"][k]
        maximum=max(np.max(y[np.isfinite(y)],initial=0) for e,v,x,y in series) or 1.
        if k==4:maximum=1.
        if mode==4:
            xx=sorted({float(t) for e,v,x,y in series for t in x})
            index={v:i for i,v in enumerate(keys)}
            if len(xx)*len(keys)*len(self.results)>16000000:raise ValueError("热图过大，请选择变量或增大 Bin")
            lut=pg.ColorMap([0,.33,.66,1],[(26,47,108),(24,123,164),(39,197,149),(255,219,75)])
            for i,(name,(e,points,_)) in enumerate(self.results.items()):
                mat=np.full((len(keys),len(xx)),np.nan)
                for exp,v,x,y in series:
                    if e is not exp:continue
                    if k==2:mat[index[v]]=0
                    mat[index[v],np.searchsorted(xx,x)]=y
                hi=maximum if opts["lock"] else np.max(mat[np.isfinite(mat)],initial=0) or 1.
                p=self.panel(f"{name}    ·    {ylabel}    0 – {hi:.5g}",i)
                p.matrix=(xx,keys,mat)
                p.getPlotItem().legend.hide()
                self.axes(p,xlabel,variable)
                im=pg.ImageItem(axisOrder="row-major")
                im.setLookupTable(lut.getLookupTable(nPts=256))
                im.setImage(mat,levels=(0,hi))
                p.addItem(im)
                for edge,labels in (("bottom",xx),("left",keys)):
                    p.getAxis(edge).setTicks([[(j+.5,str(labels[j])) for j in range(0,len(labels),max(1,math.ceil(len(labels)/9)))]])
        elif mode==3:
            for i,(name,(e,_,_)) in enumerate(self.results.items()):
                p=self.panel(name,i,water=True)
                p.palette_map=pg.ColorMap([0,.5,1],[(39,155,243),(27,200,145),(252,176,45)])
                p.set_data([(v,x,y) for exp,v,x,y in series if exp is e],xlabel,ylabel,self.dark)
                if opts["lock"] and p.lines:p.set_peak(maximum)
        else:
            if mode!=1:
                p=self.panel(cross.KINDS[k])
                self.axes(p,xlabel,ylabel if mode!=2 else "Experiment / Variable")
            labels=[]
            for i,(name,(e,_,_)) in enumerate(self.results.items()):
                if mode==1:
                    p=self.panel(name,i)
                    self.axes(p,xlabel,ylabel)
                for exp,v,x,y in series:
                    if e is not exp:continue
                    offset=len(labels)*maximum*1.12 if mode==2 else 0.
                    label=f"{name} · {v}"
                    labels.append((offset,label))
                    if not np.isfinite(y).any():continue
                    p.plot(x,y+offset,pen=pg.mkPen(e.color,width=1.8,style=views.STYLES[e.style]),
                           symbol="o" if len(x)<25 else None,symbolSize=5,symbolBrush=e.color,
                           connect="finite",name=views.escape(label) if len(series)<=12 and mode!=2 else None)
            if mode==2:
                p.getAxis("left").setTicks([labels[::max(1,math.ceil(len(labels)/16))]])
                self.status.setText("瀑布图仅将曲线向上平移，表格和导出均保留原值。")
            elif len(series)>12:
                self.status.setText("曲线多于 12 条，建议选择单个 Variable 或切换为热图。")
        for e,v,x,y in series:
            rows.extend([e.name,v,e.gates(),e.channel if k!=4 else "",e.partner if k==3 else "",t,z] for t,z in zip(x,y))
        self.fill(["Experiment","Variable","Group","CH","CH_B",xlabel,ylabel],rows)

    def error_curve(self,p,pts,color,style,label):
        if not pts:return
        x,y,e=np.array(pts,float).T
        if not np.isfinite(y).any():return
        p.plot(x,y,connect="finite",symbol=("o","s","t","d","+")[style],symbolSize=8,symbolBrush=color,
               symbolPen=None,pen=pg.mkPen(color,width=2,style=views.STYLES[style]),name=views.escape(label))
        ok=np.isfinite(e)&np.isfinite(y)
        if ok.any():
            p.addItem(pg.ErrorBarItem(x=x[ok],y=y[ok],top=e[ok],bottom=e[ok],pen=pg.mkPen(color,width=1.5)))

    def export(self):
        if not self.export_rows:
            self.status.setText("请先计算有效结果")
            return
        path,_=W.QFileDialog.getSaveFileName(self,"导出比较","comparison.csv","CSV (*.csv)")
        if not path:return
        try:
            with open(path,"x",encoding="utf-8-sig",newline="") as f:
                w=csv.writer(f)
                opts=self.options()
                opts["formula"]=cross.OPS[opts["op"]] if opts["kind"]==5 else ""
                opts["variable_unit"]=next(iter(self.results.values()))[0].unit
                desc=json.dumps(opts,ensure_ascii=False)
                w.writerow([*self.headers,"options"])
                for line in self.export_rows:
                    w.writerow([*["" if isinstance(x,(float,np.floating)) and not math.isfinite(x) else x for x in line],desc])
            self.status.setText("已导出 "+path)
        except OSError as e:self.status.setText(str(e))

    def save_file(self):
        path,_=W.QFileDialog.getSaveFileName(self,"保存分析工作空间",self.current_path or "comparison.photon","Photon (*.photon)")
        if path:
            try:
                self.save(path)
                self.status.setText("工作空间已保存 "+path)
            except (ValueError,OSError) as e:self.status.setText(str(e))

    def save(self,path):
        data=dict(schema="photon/1",defaults=asdict(self.defaults),experiments=[asdict(e) for e in self.items],
            options=self.options(),layout=[self.split.sizes(),self.stack.sizes()])
        raw=json.dumps(data,ensure_ascii=False,indent=2).encode()
        f=C.QSaveFile(str(path))
        if not f.open(C.QIODevice.WriteOnly) or f.write(raw)!=len(raw) or not f.commit():
            raise OSError(f.errorString())
        self.current_path=str(path)

    def open_file(self):
        path,_=W.QFileDialog.getOpenFileName(self,"打开工作空间","","Photon (*.photon)")
        if path:
            try:self.load(path)
            except (OSError,ValueError,TypeError,KeyError,IndexError,AttributeError,OverflowError) as e:
                self.status.setText("无法打开工作空间 · "+str(e))

    def load(self,path):
        data=json.loads(Path(path).read_text(encoding="utf-8-sig"))
        items,defaults,o=cross.decode(data)
        for k,v in self.options().items():
            if k!="variable" and type(o[k])!=type(v):raise ValueError(k)
        if len(o["terms"])!=3 or not all(type(t)==str for t in o["terms"]):raise ValueError("terms")
        if o["variable"] is not None and type(o["variable"])!=str:raise ValueError("variable")
        if o["kind"] not in range(len(cross.KINDS)) or o["mode"] not in range(5) or o["op"] not in range(5):
            raise ValueError("图表设置无效")
        self.items=items
        self.defaults=defaults
        self.current_path=str(path)
        self.rebuild()
        for w,k in ((self.kind,"kind"),(self.mode,"mode"),(self.op,"op")):
            with C.QSignalBlocker(w):w.setCurrentIndex(o[k])
        for w,k in ((self.lock,"lock"),(self.paired,"paired"),(self.probability,"probability")):
            with C.QSignalBlocker(w):w.setChecked(o[k])
        for w,k in ((self.bin,"bin"),(self.g_bin,"g_bin"),(self.limit,"limit")):w.setText(o[k])
        with C.QSignalBlocker(self.frame):self.frame.setValue(o["frame"])
        with C.QSignalBlocker(self.unit):self.unit.setCurrentText(o["unit"])
        for b,v in zip([*self.terms,self.var],[*o["terms"],o["variable"]]):
            with C.QSignalBlocker(b):
                b.clear()
                if v is not None:b.addItem(v,v)
        for w,sz in zip((self.split,self.stack),data.get("layout",[])):
            if len(sz)==2 and all(type(t)==int and 0<t<10000 for t in sz):w.setSizes(sz)
        self.invalidate()
        self.switch()
