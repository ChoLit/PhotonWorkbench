"""Photon Workbench controls and plots shared across acquisition and CSV modes."""
import csv
from pathlib import Path
from html import escape
import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore as C, QtWidgets as W
from . import atom, comparison, analysis as a

STYLES=(C.Qt.SolidLine,C.Qt.DashLine,C.Qt.DotLine,C.Qt.DashDotLine,C.Qt.DashDotDotLine)


def btn(text,fn):
    b=W.QPushButton(text)
    b.setAutoDefault(False)
    b.clicked.connect(fn)
    return b


def select(items):
    w=W.QComboBox()
    w.addItems(items)
    return w


def row(layout,*widgets):
    r=W.QHBoxLayout()
    layout.addLayout(r)
    for w in widgets:
        if w is None:
            r.addStretch()
        else:
            r.addWidget(W.QLabel(w) if isinstance(w,str) else w)
    return r


def fmt(value):
    return f"{value:.6g}" if np.isfinite(value) else "—"


def axis_for(result):
    keys=list(result)
    try:
        xs=list(map(float,keys))
        if not np.isfinite(xs).all() or len(set(xs))!=len(xs):
            raise ValueError
        ticks=None
    except ValueError:
        xs=list(range(len(keys)))
        ticks=[list(enumerate(keys))]
    return dict(zip(keys,xs)),ticks


class GroupEditor(W.QDialog):
    def __init__(self,host):
        super().__init__(host)
        self.setWindowTitle("Gate 分组模板")
        self.resize(550,370)
        self.repeat=host.repeat.value()
        self.setStyleSheet("QDialog {background:"+("#10151d" if host.dark else "#eff3f8")+";}")
        box=W.QVBoxLayout(self)
        box.addWidget(W.QLabel(f"每轮 {self.repeat} 门   ·   示例 1-5,8,10   ·   * 表示全部"))
        self.grid=W.QTableWidget(0,3)
        self.grid.setHorizontalHeaderLabels(["启用","组名","Gate 范围"])
        self.grid.horizontalHeader().setSectionResizeMode(2,W.QHeaderView.Stretch)
        self.grid.setColumnWidth(0,54)
        self.grid.setColumnWidth(1,160)
        box.addWidget(self.grid)
        self.info=W.QLabel()
        self.info.setWordWrap(True)
        box.addWidget(self.info)
        row(box,btn("新增",lambda:self.add()),btn("复制",self.duplicate),
            btn("删除",lambda:self.grid.removeRow(self.grid.currentRow())),
            None,btn("加载模板",self.load),btn("保存模板",self.save))
        row(box,None,btn("取消",self.reject),btn("应用分组",self.commit))
        if host.group_rows and host.spec.text()==host.last_spec:
            for values in host.group_rows:
                self.add(*values)
        else:
            for group in (host.spec.text().strip() or "All:*").replace("\n",";").split(";"):
                name,_,gates=group.partition(":")
                self.add(True,name.strip(),gates.strip())

    def add(self,enabled=True,name="",numbers=""):
        i=self.grid.rowCount()
        self.grid.insertRow(i)
        item=W.QTableWidgetItem()
        item.setFlags(C.Qt.ItemIsEnabled|C.Qt.ItemIsUserCheckable|C.Qt.ItemIsSelectable)
        item.setCheckState(C.Qt.Checked if enabled else C.Qt.Unchecked)
        self.grid.setItem(i,0,item)
        self.grid.setItem(i,1,W.QTableWidgetItem(name))
        self.grid.setItem(i,2,W.QTableWidgetItem(numbers))
        self.grid.setCurrentCell(i,1)

    def rows(self):
        return [(self.grid.item(i,0).checkState()==C.Qt.Checked,
                 self.grid.item(i,1).text().strip(),self.grid.item(i,2).text().strip())
                for i in range(self.grid.rowCount())]

    def duplicate(self):
        i=self.grid.currentRow()
        if i>=0:
            on,name,spec=self.rows()[i]
            self.add(on,name+" copy",spec)

    def validate(self):
        values=self.rows()
        if any(not name or any(c in name+spec for c in ":;\n\r") for _,name,spec in values):
            raise ValueError("组名不能为空，组名和范围内不能有冒号或分号")
        text="; ".join(f"{n}:{s}" for on,n,s in values if on)
        if not text:
            raise ValueError("至少启用一组")
        atom.groups(text,self.repeat)
        return text

    def commit(self):
        try:
            self.value=self.validate()
            self.accept()
        except ValueError as e:
            self.info.setText(str(e))

    def save(self):
        try:
            self.validate()
            path,_=W.QFileDialog.getSaveFileName(self,"保存分组模板","gate_groups.csv","CSV (*.csv)")
            if path:
                with open(path,"x",encoding="utf-8-sig",newline="") as f:
                    out=csv.writer(f)
                    out.writerow(["enabled","group","gates"])
                    out.writerows((int(on),name,g) for on,name,g in self.rows())
                self.info.setText("已保存 "+path)
        except (ValueError,OSError) as e:
            self.info.setText(str(e))

    def load(self):
        path,_=W.QFileDialog.getOpenFileName(self,"打开分组模板","","CSV (*.csv)")
        if not path:
            return
        try:
            with open(path,encoding="utf-8-sig",newline="") as f:
                rows=list(csv.reader(f))
            if not rows or rows[0]!=["enabled","group","gates"] or any(len(r)!=3 or r[0] not in ("0","1") for r in rows[1:]):
                raise ValueError("模板表头需要 enabled,group,gates")
            self.grid.setRowCount(0)
            for on,name,g in rows[1:]:
                self.add(on=="1",name,g)
            self.validate()
            self.info.setText("模板已加载，确认后点击应用分组")
        except (ValueError,OSError,csv.Error) as e:
            self.info.setText(str(e))


class ChannelPanel(W.QWidget):
    def __init__(self,host):
        super().__init__()
        self.host=host
        self.entries={}
        self.state={}
        self.box=W.QVBoxLayout(self)
        self.box.setContentsMargins(0,0,0,0)
        self.box.setSpacing(3)
        row(self.box,"信号通道 / 别名",None,btn("全选",self.all_on))
        self.empty=W.QLabel("读入数据后显示通道")
        self.box.addWidget(self.empty)

    def all_on(self):
        for b,_ in self.entries.values():
            b.blockSignals(True)
            b.setChecked(True)
            b.blockSignals(False)
        self.host.side_changed()

    def sync(self,channels):
        if tuple(self.entries)!=tuple(channels):
            for ch,(b,e) in self.entries.items():
                self.state[ch]=(b.isChecked(),e.text())
            self.entries.clear()
            while self.box.count()>2:
                self.box.takeAt(2).widget().deleteLater()
            self.empty.hide()
            for ch in channels:
                active,alias=self.state.get(ch,(True,""))
                w=W.QWidget()
                h=W.QHBoxLayout(w)
                h.setContentsMargins(0,0,0,0)
                b=W.QCheckBox(f"CH{ch}")
                b.setChecked(active)
                e=W.QLineEdit(alias)
                e.setMaxLength(28)
                e.setPlaceholderText("别名")
                h.addWidget(b)
                h.addWidget(e,1)
                self.box.addWidget(w)
                self.entries[ch]=(b,e)
                b.toggled.connect(self.host.side_changed)
                e.editingFinished.connect(self.host.redraw)
            if channels and not self.selected():
                with C.QSignalBlocker(self.entries[channels[0]][0]):
                    self.entries[channels[0]][0].setChecked(True)
        for ch,(b,e) in self.entries.items():
            b.setStyleSheet(f"QCheckBox {{color:{self.color(ch)};font-weight:600}}")

    def selected(self):
        return [ch for ch,(b,e) in self.entries.items() if b.isChecked()]

    def name(self,ch):
        alias=self.entries[ch][1].text().strip()
        return f"CH{ch}"+(" · "+alias if alias else "")

    def color(self,ch):
        colors=self.host.colors
        return colors[(ch-1)%len(colors)]


def style_plot(p,host):
    color="#afc0d2" if host.dark else "#273b4c"
    bg="#171f2a" if host.dark else "#ffffff"
    p.setBackground(bg)
    p.getViewBox().setBackgroundColor(bg)
    p.showGrid(x=True,y=True,alpha=.16)
    for edge in ("bottom","left","right","top"):
        p.showAxis(edge)
        axis=p.getAxis(edge)
        axis.setStyle(tickLength=-4,showValues=edge in ("bottom","left"))
        axis.setTextPen(color)
        axis.setPen("#60738a" if host.dark else "#495f74")
        axis.enableAutoSIPrefix(False)
        # PyQtGraph can recompute a prefix even when disabling it.
        axis.autoSIPrefixScale=1.0
    legend=p.getPlotItem().legend
    if legend:
        legend.setBrush(pg.mkBrush(bg))
        legend.setLabelTextColor(color)
    return color


def draw_series(p,host,kind,selected,legend=False):
    result=host.last_result[0]
    series=result[host.active_variable][0]
    p.clear()
    color=style_plot(p,host)
    unit=host.trace_unit.currentText().lower()
    xlabel=("Time (μs)","Counts / gate","Variable")[kind]
    ylabel=(("Counts / bin / gate" if unit=="counts" else "Rate (cps)"),"Gates","Counts / gate ± SEM")[kind]
    p.setLabel("bottom",xlabel,color=color)
    p.setLabel("left",ylabel,color=color)
    axis,ticks=axis_for(result)
    if kind==2:
        p.getAxis("bottom").setTicks(ticks)
    names=list(dict.fromkeys(name for groups,_ in result.values() for name in groups))
    if not selected:
        return
    n=max(1,len(selected)*len(names))
    for i,name in enumerate(names):
        for j,ch in enumerate(selected):
            c=host.channels.color(ch)
            pen=pg.mkPen(c,width=1.8,style=STYLES[i%len(STYLES)])
            key=escape(f"{host.channels.name(ch)} / {name}") if legend else None
            if kind==2:
                pts=[(axis[v],g[name][ch][1]) for v,(g,_) in result.items() if name in g]
                x=np.array([v for v,t in pts])
                y=np.array([t.count for v,t in pts])
                e=np.array([t.count_sem for v,t in pts])
                p.plot(x,y,pen=pen,symbol=("o","s","t","d","+")[i%5],symbolBrush=c,
                       symbolPen=None,symbolSize=7,name=key)
                ok=np.isfinite(e)
                if ok.any():
                    p.addItem(pg.ErrorBarItem(x=x[ok],y=y[ok],top=e[ok],bottom=e[ok],pen=pg.mkPen(c)))
            elif name in series:
                st=series[name][ch][0]
                if kind==0:
                    p.plot(st.edges_us,a.trace_values(st,unit),stepMode="center",pen=pen,name=key)
                else:
                    xs=np.array(list(st.histogram))
                    width=.86/n
                    brush=pg.mkColor(c)
                    brush.setAlpha([240,145,95,200,115][i%5])
                    bar=pg.BarGraphItem(x=xs+(i*len(selected)+j-(n-1)/2)*width,
                        width=width,height=list(st.histogram.values()),pen=None,brush=brush,name=key)
                    p.addItem(bar)


class Detail(W.QWidget):
    def __init__(self,host,kind):
        super().__init__()
        self.host=host
        self.kind=kind
        self.panels=[]
        self.layout_box=W.QVBoxLayout(self)
        self.tip=W.QLabel("滚轮缩放，左键平移。点击图例可隐藏对应曲线。")
        self.layout_box.addWidget(self.tip)
        self.scroll=W.QScrollArea()
        self.scroll.setWidgetResizable(True)
        inner=W.QWidget()
        inner.setObjectName("page")
        self.box=W.QVBoxLayout(inner)
        self.scroll.setWidget(inner)
        self.layout_box.addWidget(self.scroll,1)

    def clear(self):
        for p in self.panels:
            p.clear()

    def draw(self):
        host=self.host
        self.regions=[]
        channels=host.channels.selected()
        selection=[[c] for c in channels] if host.split_mode.currentIndex() else [channels]
        while len(self.panels)<len(selection):
            p=pg.PlotWidget()
            p.setMinimumHeight(245)
            p.addLegend(offset=(-9,9),colCount=2)
            self.box.addWidget(p,1)
            self.panels.append(p)
            p.scene().sigMouseMoved.connect(lambda pos,plot=p:self.hover(plot,pos))
        for i,p in enumerate(self.panels):
            p.setVisible(i<len(selection))
            if i>=len(selection):
                continue
            draw_series(p,host,self.kind,selection[i],True)
            if self.kind==0 and host.roi_on.isChecked():
                try:
                    bounds=tuple(map(float,(host.start_us.text(),host.end_us.text())))
                    if not 0<=bounds[0]<bounds[1]:
                        continue
                except ValueError:
                    continue
                region=pg.LinearRegionItem(bounds,brush=pg.mkBrush(39,163,144,34),pen=pg.mkPen("#169889",width=2))
                p.addItem(region,ignoreBounds=True)
                self.regions.append(region)
                region.sigRegionChangeFinished.connect(self.move_roi)
        self.tip.setText("拖动绿色边界调整 ROI，点击应用设置重新计算" if self.kind==0 and host.roi_on.isChecked()
                         else "滚轮缩放，左键平移。点击图例可隐藏对应曲线。")

    def move_roi(self,region):
        x,y=region.getRegion()
        for item in self.regions:
            with C.QSignalBlocker(item):
                item.setRegion((max(0,x),max(0,y)))
        y=max(0,y)
        self.host.start_us.setText(f"{max(0,x):.6f}")
        self.host.end_us.setText(f"{y:.6f}")
        self.tip.setText(f"已选 {max(0,x):.6f} – {y:.6f} μs，点击应用设置生效")

    def hover(self,p,pos):
        view=p.getViewBox()
        if view.sceneBoundingRect().contains(pos):
            coord=view.mapSceneToView(pos)
            self.tip.setText(f"x  {coord.x():.7g}     y  {coord.y():.7g}    ·    滚轮缩放，左键平移")

class MathPage(W.QWidget):
    def __init__(self,host):
        super().__init__()
        self.host=host
        self.result={}
        self.terms=[]
        box=W.QVBoxLayout(self)
        self.op=select(comparison.OPERATIONS)
        row(box,"运算",self.op,None,btn("导出配对结果",self.export))
        line=W.QGridLayout()
        box.addLayout(line)
        for i,key in enumerate("ABC"):
            g,c=W.QComboBox(),W.QComboBox()
            line.addWidget(W.QLabel(key),0,i*3)
            line.addWidget(g,0,i*3+1)
            line.addWidget(c,0,i*3+2)
            self.terms.append((g,c))
            for field in (g,c):
                field.currentIndexChanged.connect(self.draw)
        self.op.currentIndexChanged.connect(self.draw)
        self.note=W.QLabel()
        self.note.setWordWrap(True)
        self.note.setObjectName("formula")
        box.addWidget(self.note)
        self.plot=pg.PlotWidget()
        box.addWidget(self.plot,1)
        self.table=W.QTableWidget(0,5)
        self.table.setHorizontalHeaderLabels(["Variable","有效 Loop","分母为零","Mean","SEM (Loop)"])
        self.table.horizontalHeader().setSectionResizeMode(W.QHeaderView.Stretch)
        self.table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        self.table.setMaximumHeight(175)
        box.addWidget(self.table)
        box.addWidget(W.QLabel("每项取同一 Loop 内所选组的每门平均光子数。逐 Loop 运算，再求均值和 SEM。"))

    def clear(self):
        self.table.setRowCount(0)
        self.result={}
        self.note.clear()
        self.plot.clear()

    def sync(self):
        host=self.host
        names=list(dict.fromkeys(n for g,_ in host.last_result[0].values() for n in g))
        channels=host.last_result[2]
        if not names:
            self.clear()
            return
        for i,(g,c) in enumerate(self.terms):
            for box,keys,default in ((g,names,min(i,len(names)-1)),(c,channels,1 if len(names)==1 and i==1 and len(channels)>1 else 0)):
                old=box.currentData()
                box.blockSignals(True)
                box.clear()
                for k in keys:
                    box.addItem(host.channels.name(k) if box is c else k,k)
                box.setCurrentIndex(box.findData(old) if old in keys else default)
                box.blockSignals(False)
        self.draw()

    def draw(self,*_):
        self.clear()
        host=self.host
        if host.last_result is None:
            return
        use_c=self.op.currentIndex()==4
        for w in self.terms[2]:
            w.setEnabled(use_c)
        terms=[(g.currentData(),c.currentData()) for g,c in self.terms]
        op=self.op.currentText()
        data=host.last_result[-1]
        xs,ticks=axis_for(data)
        points=[]
        for v,groups in data.items():
            if not groups:
                continue
            res=comparison.compare(groups,terms,op)
            self.result[v]=res
            r=self.table.rowCount()
            self.table.insertRow(r)
            for j,value in enumerate((v,len(res.loops),res.excluded,fmt(res.mean),fmt(res.sem))):
                self.table.setItem(r,j,W.QTableWidgetItem(str(value)))
            points.append((xs[v],res.mean,res.sem))
        self.note.setText("分母为零的 Loop 已排除；独立样本不足两个时 SEM 显示 —" if self.op.currentIndex()>=2 else "保留零光子门，使用相同的有效 Loop")
        color=style_plot(self.plot,host)
        self.plot.setLabel("bottom","Variable",color=color)
        self.plot.getAxis("bottom").setTicks(ticks)
        self.plot.setLabel("left",op,color=color)
        if points:
            x,y,e=np.asarray(points).T
            pen=pg.mkPen(host.colors[0],width=2)
            self.plot.plot(x,y,pen=pen,symbol="o",symbolBrush=host.colors[0],connect="finite")
            valid=np.isfinite(e)
            if valid.any():
                self.plot.addItem(pg.ErrorBarItem(x=x[valid],y=y[valid],top=e[valid],bottom=e[valid],pen=pen))

    def export(self):
        if not self.result:
            self.note.setText("暂无配对结果")
            return
        path,_=W.QFileDialog.getSaveFileName(self,"导出配对结果","paired.csv","CSV (*.csv)")
        if not path:
            return
        try:
            with open(path,"x",encoding="utf-8-sig",newline="") as f:
                out=csv.writer(f)
                out.writerow(["Variable","Loop","value","mean","SEM","valid","excluded","operation","A","B","C","groups","mask","frames_per_loop","ROI_us"])
                names=[f"{g.currentData()}/CH{c.currentData()}" for g,c in self.terms]
                if self.op.currentIndex()!=4:
                    names[2]=""
                for v,r in self.result.items():
                    for l,y in list(zip(r.loops,r.values)) or [("","")]:
                        out.writerow([v,l,y,r.mean,r.sem,len(r.loops),r.excluded,self.op.currentText(),*names,
                                      self.host.params[0],self.host.params[1],self.host.params[3],self.host.roi_label])
            self.note.setText("已导出 "+path)
        except OSError as exc:
            self.note.setText(str(exc))
