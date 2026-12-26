"""Compare scan points without pooling gates or loops between variables."""
import csv
import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore as C, QtWidgets as W
from . import views, analysis, controls, scan_data


class CheckList(W.QListWidget):
    def mousePressEvent(self,event):
        item=self.itemAt(event.position().toPoint())
        if item is not None and event.button()==C.Qt.LeftButton:
            self.setCurrentItem(item)
            item.setCheckState(C.Qt.Unchecked if item.checkState()==C.Qt.Checked else C.Qt.Checked)
            event.accept()
            return
        super().mousePressEvent(event)


class ScanPage(W.QWidget):
    def __init__(self,host):
        super().__init__()
        self.host=host
        box=W.QVBoxLayout(self)
        self.kind=views.select(["平均光子数 ± SEM","Variable × Gate","时间轨迹","直方图","g²(τ)","Variable × Loop","原子占据"])
        self.mode=views.select(["叠加","瀑布","瀑布 3D","热图"])
        self.group=views.select([])
        self.ch=views.select([])
        self.other=views.select([])
        self.blabel=W.QLabel("B")
        self.frame=W.QSpinBox()
        self.frame.setRange(1,10000)
        self.frame.setPrefix("F")
        self.frame.hide()
        self.frame.valueChanged.connect(self.draw)
        self.multi=views.btn("多选…",self.choose)
        self.single=views.btn("恢复单选",self.reset_selection)
        self.single.hide()
        self.selection=None
        self.panels=[]
        self.ch.setMaximumWidth(140)
        self.other.setMaximumWidth(140)
        self.group.setMaximumWidth(135)
        views.row(box,self.kind,self.mode,"组",self.group,"通道",self.ch,self.blabel,self.other,self.frame,self.multi,self.single,None,
                  views.btn("导出图数据",self.export))
        self.tools=controls.PlotTools(self,box)
        self.summary=W.QLabel()
        self.summary.setTextFormat(C.Qt.PlainText)
        self.summary.setWordWrap(True)
        box.addWidget(self.summary)
        self.scroll=W.QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.inner=W.QWidget()
        self.inner.setObjectName("page")
        self.grid=W.QGridLayout(self.inner)
        self.grid.setContentsMargins(0,0,0,0)
        self.scroll.setWidget(self.inner)
        box.addWidget(self.scroll,1)
        self.kind.currentIndexChanged.connect(self.change)
        self.mode.currentIndexChanged.connect(self.draw)
        self.ch.currentIndexChanged.connect(self.change)
        self.other.currentIndexChanged.connect(self.change)
        self.group.currentIndexChanged.connect(self.draw)
        self.clear()

    def clear(self):
        for panel in self.panels:
            panel.clear()
        self.active=[]
        self.matrix=None
        self.points=[]
        self.lines=[]
        self.summary.clear()

    def choose(self):
        if not self.group.count():
            self.summary.show()
            self.summary.setText("请先加载有效数据")
            return
        dlg=W.QDialog(self)
        dlg.setWindowTitle("VarList · 多组和多通道")
        layout=W.QVBoxLayout(dlg)
        layout.addWidget(W.QLabel("选择需要同时比较的组和通道。g² 使用 A → B，自动跳过同一通道。"))
        columns=W.QHBoxLayout()
        layout.addLayout(columns)
        lists=[]
        for title,box,chosen in zip(("Gate 分组","通道 / A","B · 仅 g²"),(self.group,self.ch,self.other),self.selected()):
            col=W.QVBoxLayout()
            columns.addLayout(col)
            col.addWidget(W.QLabel(title))
            lst=CheckList()
            lists.append(lst)
            for i in range(box.count()):
                item=W.QListWidgetItem(box.itemText(i))
                item.setData(C.Qt.UserRole,box.itemData(i))
                item.setCheckState(C.Qt.Checked if box.itemData(i) in chosen else C.Qt.Unchecked)
                lst.addItem(item)
            col.addWidget(lst)
            views.row(col,views.btn("全选",lambda _,l=lst:self.mark(l,True)),
                      views.btn("清空",lambda _,l=lst:self.mark(l,False)))
        info=W.QLabel()
        layout.addWidget(info)
        def accept():
            picks=tuple(tuple(lst.item(i).data(C.Qt.UserRole) for i in range(lst.count())
                              if lst.item(i).checkState()==C.Qt.Checked) for lst in lists)
            if not all(picks):
                info.setText("每列至少选择一项，B 只用于 g²。")
                return
            if self.kind.currentIndex()==4 and not any(a!=b for a in picks[1] for b in picks[2]):
                info.setText("g² 需要两个不同的通道")
                return
            self.selection=picks
            dlg.accept()
        views.row(layout,None,views.btn("取消",dlg.reject),views.btn("应用多选",accept))
        dlg.resize(600,350)
        if dlg.exec():
            self.change()

    @staticmethod
    def mark(lst,checked):
        for i in range(lst.count()):
            lst.item(i).setCheckState(C.Qt.Checked if checked else C.Qt.Unchecked)

    def selected(self):
        return self.selection or tuple((b.currentData(),) for b in (self.group,self.ch,self.other))

    def pairs(self):
        _,aa,bb=self.selected()
        return [(a,b) for a in aa for b in bb if a!=b]

    def reset_selection(self):
        self.selection=None
        self.change()

    def change(self,*_):
        if self.kind.currentIndex()==4:
            self.host.update_now()
        else:
            self.draw()

    def sync(self):
        h=self.host
        names=list(dict.fromkeys(name for groups,_ in h.last_result[0].values() for name in groups))
        for box,keys,default in ((self.group,names,None),(self.ch,h.last_result[2],h.ca.currentData()),
                                  (self.other,h.last_result[2],h.cb.currentData())):
            old=box.currentData()
            with C.QSignalBlocker(box):
                box.clear()
                for k in keys:
                    box.addItem(str(k) if box is self.group else h.channels.name(k),k)
                box.setCurrentIndex(max(0,box.findData(old if old in keys else default)))
        if self.selection and names:
            for chosen,keys in zip(self.selection,(names,h.last_result[2],h.last_result[2])):
                if not set(chosen).issubset(keys):
                    self.selection=None
                    break
        self.draw()

    def draw(self,*_):
        self.clear()
        k=self.kind.currentIndex()
        self.frame.setVisible(k==6)
        with C.QSignalBlocker(self.frame):
            self.frame.setMaximum(self.host.params[3] if self.host.params else 10000)
        self.mode.setEnabled(2<=k<=4)
        self.tools.flags["norm"].setEnabled(2<=k<=4)
        self.single.setVisible(bool(self.selection))
        for b in (self.ch,self.group,self.other):
            b.setEnabled(not self.selection)
        self.other.setVisible(k==4)
        self.blabel.setVisible(k==4)
        if self.host.last_result is None:
            return
        names,channels,_=self.selected()
        gl=self.host.group_list
        with C.QSignalBlocker(gl):
            gl.clear()
            for i in range(self.group.count()):
                label=self.group.itemText(i)
                item=W.QListWidgetItem(label)
                item.setCheckState(C.Qt.Checked if label in names else C.Qt.Unchecked)
                gl.addItem(item)
        pairs=self.pairs() if k==4 else [(c,"") for c in channels]
        combos=[(n,c,b) for n in names if n is not None for c,b in pairs]
        if k==6:
            combos=[(f"F{self.frame.value()}","","")]
        mode=self.mode.currentIndex() if 2<=k<=4 else 0
        batches=([combos] if k==0 and combos else [[v] for v in combos])
        while self.grid.count():
            self.grid.takeAt(0)
        for p in self.panels:
            p.hide()
        self.summary.show()
        if not combos:
            self.summary.setText("请选择不同的 A、B 通道" if k==4 else "请勾选 Gate 组和信号通道，并检查筛选条件")
            return
        self.summary.setText("  ·  ".join((", ".join(names),", ".join(f"CH{a} → CH{b}" if b else f"CH{a}" for a,b in pairs))) if self.selection else "")
        self.summary.setVisible(bool(self.selection) and k!=6)
        for b in (self.group,self.ch,self.other):
            b.setToolTip("多选生效中，点击多选更改" if self.selection else "")
        columns=2 if len(batches)>1 else 1
        self.tools.busy=True
        for i,items in enumerate(batches):
            if i==len(self.panels):
                self.panels.append(Panel(self.host))
                self.tools.bind(self.panels[-1])
            panel=self.panels[i]
            panel.setMinimumHeight((310 if mode==2 else 272) if columns==2 else 270)
            self.grid.addWidget(panel,i//columns,i%columns)
            self.active.append(panel)
            panel.show()
            panel.draw(k,mode,items)
        self.tools.finish()
        self.tools.busy=False
        first=self.active[0]
        self.matrix,self.points,self.lines=first.matrix,first.points,first.lines

    def all_rows(self):
        for panel in self.active:
            if panel.series:
                for g,c,points in panel.series:
                    for v,_,y,e in points:
                        yield v,g,c,"",panel.xname,v,panel.yname,y,e
            else:
                for v,x,y,e in panel.rows():
                    yield v,panel.name,panel.channel,panel.partner,panel.xname,x,panel.yname,y,e

    def rows(self):
        for row in self.all_rows():
            yield row[0],row[5],row[7],row[8]

    def export(self):
        self.summary.show()
        if not any(p.matrix is not None or p.points or p.lines for p in self.active):
            self.summary.setText("没有可导出的数据")
            return
        path,_=W.QFileDialog.getSaveFileName(self,"导出 VarList","scan.csv","CSV (*.csv)")
        if not path:
            return
        try:
            with open(path,"x",encoding="utf-8-sig",newline="") as f:
                w=csv.writer(f)
                w.writerow(["Variable","Group","CH","CH_B","x_unit","x","y_unit","y","SEM","roi_us","mask","gate_groups","sem_by"])
                for row in self.all_rows():
                    w.writerow([*row,
                                self.host.roi_label,self.host.params[1],self.host.params[0],self.host.params[5]])
            self.summary.setText("已导出 "+path)
        except OSError as exc:
            self.summary.setText(str(exc))


from .waterfall import Waterfall


class Panel(W.QWidget):
    def __init__(self,host):
        super().__init__()
        self.host=host
        box=W.QVBoxLayout(self)
        box.setContentsMargins(2,1,2,1)
        self.info=W.QLabel()
        self.info.setTextFormat(C.Qt.PlainText)
        self.info.setObjectName("formula")
        self.info.setWordWrap(True)
        box.addWidget(self.info)
        self.plot=pg.PlotWidget()
        self.plot.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Ignored)
        self.plot.setMinimumHeight(154)
        self.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Ignored)
        self.legend=self.plot.addLegend(offset=(-8,8),colCount=2)
        self.water=Waterfall()
        box.addWidget(self.plot,1)
        self.scale=W.QLabel()
        self.scale.setFixedHeight(20)
        box.addWidget(self.scale)
        box.addWidget(self.water,1)
        self.cursor=W.QLabel()
        self.cursor.setWordWrap(True)
        self.cursor.setTextFormat(C.Qt.PlainText)
        box.addWidget(self.cursor)
        self.water.moved.connect(self.cursor.setText)
        self.plot.scene().sigMouseMoved.connect(self.hover)
        self.clear()

    def clear(self):
        self.plot.clear()
        self.scale.hide()
        self.high=0.
        self.image=None
        self.cross=[]
        self.heat=None
        self.water.set_data([],"","",self.host.dark if hasattr(self.host,"dark") else False)
        self.info.clear()
        self.cursor.clear()
        self.matrix=None
        self.lines=[]
        self.points=[]
        self.series=[]

    def draw(self,kind,mode,combos):
        self.clear()
        h=self.host
        p=self.plot
        k=kind
        tools=h.scan.tools
        self.tools=tools
        self.water.options=tools.options
        palette=[[(28,57,121),(24,123,164),(42,197,149),(255,220,64)],
                 [(44,18,92),(140,42,140),(231,89,86),(255,224,82)],
                 [(40,90,177),(143,199,245),(250,205,170),(198,43,61)],
                 [(29,41,104),(25,99,173),(10,164,200),(98,235,227)]][tools.options["palette"]]
        self.lut=pg.ColorMap(np.linspace(0,1,4),palette)
        self.water.palette_map=self.lut
        self.legend.setVisible(k==0 or (k>=2 and k<=4 and mode in (0,1)))
        self.plot.setVisible(mode!=2)
        self.water.setVisible(mode==2)
        self.name,self.channel,self.partner=combos[0]
        result=h.last_result[0]
        self.variables=list(result)
        self.kind_id=k
        unit=h.trace_unit.currentText().lower()
        self.xname=["Variable","Gate","Time (μs)","Counts / gate","τ (ns)","Loop","Site ID"][k]
        self.yname=["Counts / gate","Counts / gate","Counts / bin / gate" if unit=="counts" else "Rate (cps)","Gates","g²(τ)","Counts / gate","Occupancy"][k]
        ink=views.style_plot(p,h)
        for side,label in (("bottom",self.xname),("left","Variable" if k in (1,5,6) else self.yname)):
            p.getAxis(side).setTicks(None)
            p.setLabel(side,label,color=ink)
        if tools.on("cursor") and mode!=2:
            for angle in (90,0):
                line=pg.InfiniteLine(angle=angle,pen=pg.mkPen("#de8840",width=1))
                line.hide()
                p.addItem(line,ignoreBounds=True)
                self.cross.append(line)
        if self.name is None:
            self.info.setText("尚无通过筛选的完整 Loop")
            return
        if k==6:
            frame=h.scan.frame.value()
            rows=[h.scan_data["occupancy"].get(v,{}).get(frame,{}) for v in self.variables]
            self.gates=sorted({site for row in rows for site in row})
            if not self.gates:
                self.info.setText("未找到匹配帧。选择 PyBSI 目录，填写 F1>=0 或其他 Mask 并应用设置。")
                return
            self.matrix=np.array([[row[g][0]/row[g][1] if g in row else np.nan for g in self.gates] for row in rows])
            self.info.setText(f"F{frame} · 通过 Mask 且该帧已匹配的 Loop · 各位置占据概率")
            self.show_heat(self.matrix)
            self.high=1.
            self.levels(1.)
            for side,items in (("bottom",self.gates),("left",self.variables)):
                stride=max(1,int(np.ceil(len(items)/12)))
                p.getAxis(side).setTicks([[(i+.5,str(items[i])) for i in range(0,len(items),stride)]])
            return
        valid={v:groups[self.name][self.channel] for v,(groups,_) in result.items() if self.name in groups}
        pair=f" → CH{self.partner}" if k==4 else ""
        self.info.setText(f"{self.name}   /   CH{self.channel}{pair}     ·     {len(valid)}/{len(result)} 个变量")
        if not valid:
            return
        color=h.channels.color(self.channel)
        if k==0:
            xs,ticks=views.axis_for(result)
            p.getAxis("bottom").setTicks(ticks)
            names=list(dict.fromkeys(g for g,c,b in combos))
            for g,c,_ in combos:
                points=[(v,xs[v],groups[g][c][1].count,groups[g][c][1].count_sem)
                        for v,(groups,_) in result.items() if g in groups]
                if not points:
                    continue
                self.series.append((g,c,points))
                x,y,e=np.asarray([r[1:] for r in points]).T
                color=h.channels.color(c)
                idx=names.index(g)
                pen=pg.mkPen(color,width=2,style=views.STYLES[idx%len(views.STYLES)])
                p.plot(x,y,pen=pen,symbol=("o","s","t","d","+")[idx%5],symbolBrush=color,symbolPen=None,
                       name=views.escape(f"{g} / {h.channels.name(c)}"))
                ok=np.isfinite(e)
                if ok.any():
                    p.addItem(pg.ErrorBarItem(x=x[ok],y=y[ok],top=e[ok],bottom=e[ok],pen=pg.mkPen(color)))
            self.points=self.series[0][2] if self.series else []
            self.info.setText(f"{len(self.series)} 条曲线    ·    通道按颜色区分，组按线型区分    ·    SEM 按 {h.params[5]} 计算")
        elif k in (1,5):
            maps=h.scan_data["means"] if k==1 else h.last_result[-1]
            self.gates=sorted({g for v in valid for g in maps[v][self.name][self.channel]})
            if len(self.gates)*len(result)>12000000:
                self.info.setText("热图过大，请减少变量")
                return
            self.matrix=np.array([[maps[v][self.name][self.channel].get(g,np.nan) for g in self.gates]
                                  if v in valid else [np.nan]*len(self.gates) for v in result],float)
            self.show_heat(self.matrix)
            for side,items in (("bottom",self.gates),("left",self.variables)):
                stride=max(1,int(np.ceil(len(items)/15)))
                p.getAxis(side).setTicks([[(i+.5,str(items[i])) for i in range(0,len(items),stride)]])

        else:
            if k==4 and h.scan_data["error"]:
                self.info.setText(h.scan_data["error"])
                return
            peak=0.
            for v,(st,t) in valid.items():
                if k==2:
                    edges=st.edges_us
                    x=(edges[1:]+edges[:-1])/2
                    y=analysis.trace_values(st,unit)
                elif k==3:
                    x=np.arange(max(st.histogram,default=0)+1)
                    y=np.array([st.histogram.get(i,0) for i in x])
                else:
                    r=h.scan_data["curves"].get((v,self.name,self.channel,self.partner))
                    if r is None:
                        continue
                    x,y=r.delay_ns,r.g2
                self.lines.append((v,x,y))
                finite=y[np.isfinite(y)]
                if finite.size:
                    peak=max(peak,float(finite.max()))
            display=self.lines
            self.display_unit=self.yname
            if tools.on("norm"):
                display=[]
                peak=0.
                for v,x,y in self.lines:
                    denom=y.sum() if k==3 else np.max(y[np.isfinite(y)],initial=0)
                    z=y/denom if denom>0 else np.full(len(y),np.nan)
                    display.append((v,x,z))
                    peak=max(peak,np.max(z[np.isfinite(z)],initial=0))
                self.display_unit="Probability" if k==3 else "Normalized"
                p.setLabel("left",self.display_unit,color=ink)
                self.info.setText(self.info.text()+" · "+self.display_unit)
            self.display=display
            self.high=peak
            if not display:
                self.info.setText("暂无关联结果，请重新应用设置")
                return
            if mode==3:
                try:
                    self.heat=scan_data.heat(display,self.variables,k)
                except ValueError as e:
                    self.info.setText(str(e))
                    return
                self.show_heat(self.heat)
                xs=max(display,key=lambda r:len(r[1]))[1]
                for side,items in (("bottom",xs),("left",self.variables)):
                    stride=max(1,int(np.ceil(len(items)/(8 if side=="bottom" else 12))))
                    p.getAxis(side).setTicks([[(i+.5,views.fmt(items[i]) if side=="bottom" else str(items[i])) for i in range(0,len(items),stride)]])
                p.setLabel("left","Variable",color=ink)
                p.enableAutoRange()
                return
            if mode==2:
                self.water.set_data(display,self.xname,self.display_unit,h.dark)
                self.cursor.setText("左键旋转 · 滚轮缩放 · 双击复位")
                return
            step=(peak or 1)*tools.options["瀑布间距"] if mode else 0.
            self.offset=step
            for i,(v,x,y) in enumerate(display):
                c=h.colors[i%len(h.colors)]
                p.plot(x,y+i*step,pen=pg.mkPen(c,width=tools.options["线宽"],style=views.STYLES[(i//len(h.colors))%5]),
                       connect="finite",symbol="o" if len(x)<30 else None,symbolBrush=c,
                       name=views.escape(str(v)) if len(self.lines)<=14 else None)
            if step:
                p.setLabel("left","Variable  ·  "+self.display_unit,color=ink)
                p.getAxis("left").setTicks([[(i*step,str(v)) for i,(v,_,_) in enumerate(self.lines)]])
                self.info.setText(self.info.text()+f"    ·    每条上移 {step:.5g}，导出原值")
            if k==4:
                self.info.setToolTip("Bin、范围和旧门宽沿用 g² 页，未定义点留空")
            if len(self.lines)>14 and not step:
                self.info.setText(self.info.text()+"    ·    超过 14 条曲线，建议使用瀑布显示")
        p.enableAutoRange()

    def show_heat(self,values):
        self.image=pg.ImageItem(axisOrder="row-major")
        self.image.setLookupTable(self.lut.getLookupTable(nPts=256))
        self.image.setImage(values,levels=(0,1))
        self.plot.addItem(self.image)
        self.high=float(np.max(values[np.isfinite(values)],initial=0))
        self.levels(self.high or 1.)
        self.plot.enableAutoRange()

    def levels(self,hi):
        self.image.setLevels((0,hi))
        stops=",".join(f"stop:{t:.3f} {self.lut.map(float(t),mode='qcolor').name()}" for t in np.linspace(0,1,4))
        self.scale.setStyleSheet("background:qlineargradient(x1:0,y1:0,x2:1,y2:0,"+stops+");")
        self.scale.setText(f'<table width="100%"><tr><td style="color:white">0</td><td align="right" style="color:#101828">{hi:.5g}</td></tr></table>')
        self.scale.show()
        self.info.setText(self.info.text().split("    |    ")[0]+f"    |    0 – {hi:.5g} "+(self.display_unit if self.heat is not None else self.yname))

    def hover(self,pos):
        if self.water.isVisible():
            return
        vb=self.plot.getViewBox()
        if not vb.sceneBoundingRect().contains(pos):
            return
        pt=vb.mapSceneToView(pos)
        x,y=pt.x(),pt.y()
        if self.cross:
            for p in self.host.scan.active:
                for line,val in zip(p.cross,(x,y)):
                    line.setPos(val)
                    line.show()
        if self.heat is not None:
            i,j=int(np.floor(y)),int(np.floor(x))
            if 0<=i<len(self.variables) and 0<=j<self.heat.shape[1]:
                v=self.variables[i]
                xs=next((xx for key,xx,_ in self.display if key==v),[])
                xv=xs[j] if j<len(xs) else j if self.kind_id==3 else np.nan
                self.cursor.setText(f"Variable {v}    {self.xname} {views.fmt(xv)}    {self.display_unit} {views.fmt(self.heat[i,j])}")
        elif self.matrix is not None:
            i,j=int(np.floor(y)),int(np.floor(x))
            if 0<=i<len(self.variables) and 0<=j<len(self.gates):
                self.cursor.setText(f"Variable {self.variables[i]}    {self.xname} {self.gates[j]}    Mean {views.fmt(self.matrix[i,j])}")
        elif self.points:
            g,c,(v,_,m,s)=min(((g,c,min(pts,key=lambda r:abs(r[1]-x))) for g,c,pts in self.series),
                               key=lambda row:abs(row[2][2]-y))
            self.cursor.setText(f"{g} CH{c}    Variable {v}    {views.fmt(m)} ± {views.fmt(s)}")
        elif self.lines:
            near=[]
            for i,(v,xs,ys) in enumerate(self.display):
                if len(xs):
                    j=min(len(xs)-1,int(np.searchsorted(xs,x)))
                    if j and abs(xs[j-1]-x)<abs(xs[j]-x):
                        j-=1
                    if np.isfinite(ys[j]):
                        near.append((abs(ys[j]+i*self.offset-y),str(v),xs[j],ys[j]))
            if near:
                _,v,t,z=min(near)
                self.cursor.setText(f"Variable {v}    {self.xname} {t:.6g}    {self.display_unit} {z:.6g}")

    def rows(self):
        if self.matrix is not None:
            for v,row in zip(self.variables,self.matrix):
                for g,y in zip(self.gates,row):
                    yield v,g,y,""
        elif self.points:
            for v,_,m,s in self.points:
                yield v,v,m,s
        else:
            for v,x,y in self.lines:
                for t,z in zip(x,y):
                    yield v,t,z,""
