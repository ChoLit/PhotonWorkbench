"""Non-modal comparison of complete loops. Computation never runs in the SDK callback."""
import math
from pathlib import Path
import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore as C, QtWidgets as W
from . import analysis as a, atom, preferences
from . import controls, scan_data, comparison, views, varlist, scanview
from .correlation import cross_correlation
from configparser import Error as ConfigError
LIGHT_COLORS=("#006db1","#cf5311","#008275","#7847a7","#bc4269","#95711a","#477834","#4462bc")

COLORS=("#64d5b4","#74b9ff","#f6b66c","#ce9afb","#ef899c","#e5d06d","#65dae7","#adbcda")


class Job(C.QThread):
    def __init__(self, key, fn):
        super().__init__()
        self.key=key
        self.fn=fn
        self.error=None

    def run(self):
        try:
            self.result=self.fn()
        except Exception as exc:
            self.error=str(exc)


def combo(*items):
    box=W.QComboBox()
    box.addItems(items)
    return box


def number(x):
    return f"{x:.5g}" if np.isfinite(x) else "—"


class PhotonWorkbench(W.QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Photon Workbench   |   光子数据分析工作台   ·   1.7.3")
        self.resize(1370,810)
        self.setWindowFlag(C.Qt.WindowMinMaxButtonsHint)
        self.setSizeGripEnabled(True)
        self.setObjectName("photon")
        self.template=Path(__file__).with_name("photon.qss").read_text(encoding="utf8")
        self.manager=None
        self.last_result=None
        self.correlations={}
        self.corr_params=None
        def button(text,fn,name=""):
            b=W.QPushButton(text)
            b.setAutoDefault(False)
            b.setObjectName(name)
            b.clicked.connect(fn)
            return b
        def heading(text,name="section"):
            h=W.QLabel(text)
            h.setObjectName(name)
            return h
        def paper():
            f=W.QFrame()
            f.setObjectName("paper")
            return f
        root=W.QVBoxLayout(self)
        root.setContentsMargins(10,7,10,6)
        bar=paper()
        root.addWidget(bar)
        top=W.QHBoxLayout(bar)
        top.addWidget(heading("Photon Workbench","heading"))
        top.addWidget(W.QLabel("光子数据分析工作台"))
        top.addStretch()
        self.theme=button("切换主题",lambda:self.apply_theme(not self.dark))
        self.theme.setVisible(parent is None)
        self.focus_btn=button("专注图表",self.focus_plots)
        self.focus_btn.setCheckable(True)
        for b in (button("实验比较",self.open_comparison,"teal"),button("打开实验",self.directory,"blue"),button("打开数据",self.browse),
                  button("导出统计",self.export),button("导出 g²",self.export_g2),
                  self.focus_btn,self.theme):
            top.addWidget(b)
        split=W.QSplitter()
        split.setHandleWidth(9)
        root.addWidget(split,1)
        self.list_path=None
        self.library=paper()
        left=W.QVBoxLayout(self.library)
        split.addWidget(self.library)
        self.library.setMinimumWidth(170)
        self.library.setMaximumWidth(370)
        self.auto=W.QCheckBox("实时刷新")
        self.auto.setChecked(parent is not None)
        line=W.QHBoxLayout()
        line.addWidget(heading("数据集"))
        line.addStretch()
        line.addWidget(self.auto)
        left.addLayout(line)
        self.source=combo("Live · 当前采集","CSV / HDF5 · 已保存")
        left.addWidget(self.source)
        self.search=W.QLineEdit()
        self.search.setPlaceholderText("搜索 Variable")
        self.search.textChanged.connect(self.filter_list)
        left.addWidget(button("打开 VarList…",self.open_list))
        left.addWidget(self.search)
        self.experiments=W.QListWidget()
        self.experiments.setMinimumHeight(85)
        self.all_keys=[]
        self.cache=scan_data.Cache()
        self.live_cache={}
        self.pick=controls.Selection(self,left)
        left.addWidget(self.experiments,1)
        left.addWidget(button("重新读取",self.reload_files))
        self.settings=W.QScrollArea()
        self.settings.setWidgetResizable(True)
        self.settings.setMinimumWidth(240)
        self.settings.setMaximumWidth(415)
        split.addWidget(self.settings)
        card=paper()
        self.settings.setWidget(card)
        side=W.QVBoxLayout(card)
        side.setSpacing(7)
        views.row(side,button("载入模板",lambda:controls.preset(self,False)),button("保存模板",lambda:controls.preset(self,True)))
        side.addWidget(heading("读取设置"))
        self.variable=combo("Latest")
        self.channels=views.ChannelPanel(self)
        self.channels.setObjectName("page")
        channels_scroll=W.QScrollArea()
        channels_scroll.setWidgetResizable(True)
        channels_scroll.setMaximumHeight(168)
        channels_scroll.setMinimumHeight(96)
        channels_scroll.setWidget(self.channels)
        left.addWidget(channels_scroll)
        self.split_mode=combo("叠加显示","分图显示")
        self.split_mode.setToolTip("控制独立图表页，分图时每通道一行")
        left.addWidget(self.split_mode)
        self.split_mode.currentIndexChanged.connect(self.redraw)
        self.group_rows=[]
        self.last_spec=None
        self.roi_label="Full"
        self.sem=combo("Loop","Gate")
        self.bin=W.QLineEdit("1")
        self.repeat=W.QSpinBox()
        self.repeat.setRange(1,1000000)
        self.repeat.setValue(min(1000000,int(parent.ui.repeat.text())) if parent and parent.ui.repeat.text().isdecimal() else 30)
        self.repeat.setEnabled(False)
        self.records=[]
        self.trace_unit=combo("Counts","cps")
        self.trace_unit.currentIndexChanged.connect(self.redraw)
        def fields(rows):
            f=W.QFormLayout()
            f.setFieldGrowthPolicy(W.QFormLayout.AllNonFixedFieldsGrow)
            for text,widget in rows:
                f.addRow(text,widget)
            side.addLayout(f)
        fields([("Variable",self.variable),("Gates / Loop",self.repeat),
                ("时间 Bin (μs)",self.bin),("轨迹单位",self.trace_unit),("SEM 单位",self.sem)])
        side.addWidget(heading("Gate 分组"))
        self.spec=W.QLineEdit("All:*")
        views.row(side,self.spec,button("编辑…",self.edit_groups))
        self.hint=W.QLabel("示例   A:1-5; B:6-10,12")
        self.hint.setObjectName("hint")
        side.addWidget(self.hint)
        self.group_list=scanview.CheckList()
        self.group_list.setObjectName("groupList")
        self.group_list.setFixedHeight(88)
        self.group_list.setToolTip("勾选要与左侧信号通道一起绘制的 Gate 组")
        self.group_list.itemChanged.connect(lambda *_:C.QTimer.singleShot(0,self.side_changed))
        side.addWidget(self.group_list)
        self.group_list.hide()
        self.roi_on=W.QCheckBox("Time ROI  (μs)")
        side.addWidget(self.roi_on)
        self.start_us=W.QLineEdit("5")
        self.end_us=W.QLineEdit("20")
        views.row(side,self.start_us,"到",self.end_us)
        self.roi_on.toggled.connect(self.roi_change)
        self.start_us.setEnabled(False)
        self.end_us.setEnabled(False)
        side.addWidget(heading("原子占据筛选"))
        self.frames=W.QSpinBox()
        self.frames.setRange(1,10000)
        fields([("Frames / Loop",self.frames)])
        self.path=W.QLineEdit()
        self.path.setPlaceholderText("PyBSI 实验目录")
        side.addWidget(self.path)
        side.addWidget(button("选择 PyBSI 目录…",self.folder))
        self.rule=W.QLineEdit()
        self.rule.setPlaceholderText("Atom mask · 留空不过滤")
        side.addWidget(self.rule)
        side.addWidget(button("筛选条件示例",self.examples))
        side.addWidget(button("应用设置",self.update_now,"teal"))
        side.addStretch()
        right=W.QWidget()
        split.addWidget(right)
        split.setSizes([210,257,870])
        layout=W.QVBoxLayout(right)
        layout.setContentsMargins(0,0,0,0)
        self.status=W.QLabel()
        self.status.setTextFormat(C.Qt.PlainText)
        self.status.setWordWrap(True)
        self.status.setObjectName("formula")
        layout.addWidget(self.status)
        grid=W.QGridLayout()
        self.tabs=W.QTabWidget()
        layout.addWidget(self.tabs,1)
        page=W.QWidget()
        page.setLayout(grid)
        self.tabs.addTab(page,"对照总览")
        self.summary=W.QTableWidget(0,9)
        self.summary.setHorizontalHeaderLabels(["Variable","Group","CH","Loops","Gates","Mean","SEM","cps","SEM cps"])
        self.summary.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        self.tabs.addTab(self.summary,"逐点统计")
        self.audit=W.QTableWidget(0,4)
        self.audit.setHorizontalHeaderLabels(["Variable","Loop","Mask","Occupancy by frame"])
        self.audit.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        self.audit.horizontalHeader().setStretchLastSection(True)
        self.tabs.addTab(self.audit,"原子筛选")
        self.corr_page=W.QWidget()
        self.corr_page.setObjectName("page")
        corr=W.QVBoxLayout(self.corr_page)
        self.ca=combo()
        self.cb=combo()
        self.gbin=W.QLineEdit("10")
        self.limit=W.QLineEdit("500")
        self.width=W.QLineEdit()
        self.width.setPlaceholderText("仅旧文件 需填")
        self.width.setToolTip("实际 Gate 宽度，单位 μs。优先使用 数据中的 duration_ps。")
        for field in (self.gbin,self.limit,self.width):
            field.setMaximumWidth(116)
            field.returnPressed.connect(self.update_now)
        inputs=W.QHBoxLayout()
        corr.addLayout(inputs)
        for name,field in (("A",self.ca),("B",self.cb),("Bin (ns)",self.gbin),("±τ (ns)",self.limit)):
            inputs.addWidget(W.QLabel(name))
            inputs.addWidget(field,1)
        inputs.addWidget(button("计算 g²(τ)",self.update_now,"blue"))
        opts=W.QHBoxLayout()
        corr.addLayout(opts)
        opts.addWidget(W.QLabel("旧门宽 (μs)"))
        opts.addWidget(self.width)
        opts.addStretch()
        opts.addWidget(W.QLabel("τ = tB − tA   ·   正延迟表示 B 晚于 A"))
        self.gplot=pg.PlotWidget()
        self.gplot.setLabel("bottom","τ (ns)")
        self.gplot.setLabel("left","g² AB (τ)")
        self.gplot.setTitle("二阶互相关   g²(τ)")
        self.gplot.addLegend(offset=(-12,10),labelTextSize="10pt")
        corr.addWidget(self.gplot,1)
        self.ginfo=W.QLabel()
        self.ginfo.setWordWrap(True)
        self.ginfo.setTextFormat(C.Qt.PlainText)
        self.ginfo.setObjectName("formula")
        corr.addWidget(self.ginfo)
        self.gcursor=W.QLabel("鼠标移入图内查看每个延迟区间的符合数和 g²")
        self.gcursor.setTextFormat(C.Qt.PlainText)
        self.gcursor.setWordWrap(True)
        corr.addWidget(self.gcursor)
        self.gplot.scene().sigMouseMoved.connect(self.hover_g2)
        self.tabs.addTab(self.corr_page,"g²(τ)")
        self.tabs.currentChanged.connect(self.fill_tables)
        self.tabs.currentChanged.connect(self.enter_tab)
        self.ca.currentIndexChanged.connect(self.update_now)
        self.cb.currentIndexChanged.connect(self.update_now)

        self.plots=[]
        for i,(title,x,y) in enumerate([("Mean time trace","Time (μs)","Counts / bin / gate"),
                ("Histogram","Counts / gate","Gates"),("Mean count ± SEM","Variable","Counts / gate")]):
            plot=pg.PlotWidget(background="#131d28")
            plot.setTitle(title,color="#d0deec",size="11pt")
            plot.setLabel("left",y)
            plot.setLabel("bottom",x)
            plot.showGrid(x=True,y=True,alpha=.2)
            for side in ("bottom","left"):
                plot.getAxis(side).enableAutoSIPrefix(False)
            grid.addWidget(plot,i//2,i%2)
            self.plots.append(plot)
        self.table=W.QTableWidget(0,6)
        self.table.setHorizontalHeaderLabels(["Group","CH","Loops","Gates","Mean ± SEM","cps ± SEM"])
        self.table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(W.QHeaderView.Interactive)
        self.table.setShowGrid(False)
        self.table.setHorizontalScrollBarPolicy(C.Qt.ScrollBarAsNeeded)
        self.table.setTextElideMode(C.Qt.ElideNone)
        self.table.setHorizontalScrollMode(W.QAbstractItemView.ScrollPerPixel)
        grid.addWidget(self.table,1,1)
        for i in range(2):
            grid.setColumnStretch(i,1)
            grid.setRowStretch(i,1)
        self.detail_pages=[]
        for i,title in enumerate(("时间轨迹","直方图","平均计数")):
            page=views.Detail(self,i)
            self.detail_pages.append(page)
            self.tabs.addTab(page,title)
        self.math_page=views.MathPage(self)
        self.tabs.addTab(self.math_page,"配对运算")
        self.scan=scanview.ScanPage(self)
        self.tabs.addTab(self.scan,"VarList · 综合")
        self.tabs.tabBar().setExpanding(False)
        self.tabs.setUsesScrollButtons(True)
        self.files=[]
        self.feed=None
        self.job=None
        self.key=None
        self.version=0
        self.cached=None
        self.timer=C.QTimer(self)
        self.timer.setInterval(800)
        self.timer.timeout.connect(lambda: self.refresh() if self.auto.isChecked() else None)
        self.source.currentIndexChanged.connect(self.change_source)
        for b in (self.variable,self.sem):
            b.currentIndexChanged.connect(self.update_now)
        for b in (self.spec,self.path,self.rule,self.bin,self.start_us,self.end_us):
            b.returnPressed.connect(self.update_now)
        self.params=None
        try:
            dark=preferences.read_config().get("workspace","theme",fallback="dark")!="light"
        except (ValueError,ConfigError,OSError):
            dark=True
        self.apply_theme(getattr(getattr(parent,"workspace",None),"dark",dark))
        if not parent:
            self.source.setCurrentIndex(1)
            self.source.setEnabled(False)
            self.auto.setChecked(False)
        self.update_now()

    def side_changed(self,*_):
        if self.tabs.currentWidget() is not self.scan or self.last_result is None:
            self.redraw()
            return
        names=tuple(self.group_list.item(i).text() for i in range(self.group_list.count())
                    if self.group_list.item(i).checkState()==C.Qt.Checked)
        sel=self.scan.selected()
        self.scan.selection=(names,tuple(self.channels.selected()),sel[2])
        self.scan.change()

    def enter_tab(self,*_):
        self.group_list.setVisible(self.tabs.currentWidget() is self.scan)
        if self.tabs.currentWidget() is self.corr_page or (self.tabs.currentWidget() is self.scan and self.scan.kind.currentIndex()==4):
            self.update_now()
        elif self.last_result is not None:
            self.redraw()

    def open_comparison(self):
        if self.manager is None:
            from .experiment_view import Manager
            self.manager=Manager(self)
        self.manager.show()
        self.manager.raise_()
        self.manager.activateWindow()
        return self.manager

    def comparing(self):
        return self.manager is not None and self.manager.job is not None

    def edit_groups(self):
        editor=views.GroupEditor(self)
        if editor.exec():
            self.group_rows=editor.rows()
            self.last_spec=editor.value
            self.spec.setText(editor.value)
            self.update_now()

    def roi_change(self,enabled):
        self.start_us.setEnabled(enabled)
        self.end_us.setEnabled(enabled)
        if self.last_result is not None:
            if enabled:
                self.tabs.setCurrentWidget(self.detail_pages[0])
                self.detail_pages[0].draw()
            else:
                self.update_now()

    def focus_plots(self,checked):
        self.library.setVisible(not checked)
        self.settings.setVisible(not checked)
        self.focus_btn.setText("恢复布局" if checked else "专注图表")

    def apply_theme(self,dark):
        self.dark=dark
        if self.manager is not None:self.manager.dark=dark
        self.theme.setText("浅色" if dark else "暗色")
        light=("#eff3f8","#ffffff","#21354a","#183651","#48617a","#dbe3eb","#cdd7e1","#edf2f7","#d9ebfc","#145f98")
        night=("#10151d","#171f2a","#d6e0ec","#a9d6ef","#adc0d5","#2c394a","#41556a","#203144","#284766","#a8d3fc")
        colors=night if dark else light
        css=self.template
        for key,value in zip("base paper ink heading muted border line button hover accent".split(),colors):
            css=css.replace("@"+key+"@",value)
        self.setStyleSheet(css)
        if self.manager is not None:self.manager.draw()
        self.colors=COLORS if dark else LIGHT_COLORS
        ink="#afc0d2" if dark else "#273b4c"
        for p in [*self.plots,self.gplot]:
            p.setBackground(colors[1])
            p.getViewBox().setBackgroundColor(colors[1])
            p.setTitle(p.getPlotItem().titleLabel.text,color=colors[3],size="11pt")
            p.showGrid(x=True,y=True,alpha=.15)
            for edge in ("top","bottom","left","right"):
                p.showAxis(edge)
                axis=p.getAxis(edge)
                axis.setStyle(tickLength=-5,showValues=edge in ("left","bottom"))
                axis.setPen("#61758b" if dark else "#405064")
                axis.setTextPen(ink)
                axis.enableAutoSIPrefix(False)
                axis.autoSIPrefixScale=1.0
                if edge in ("bottom","left"):
                    axis.setLabel(axis.labelText,color=ink)
        legend=self.gplot.getPlotItem().legend
        legend.setBrush(pg.mkBrush(colors[1]))
        legend.setPen(pg.mkPen(colors[5]))
        legend.setLabelTextColor(ink)
        if self.last_result is not None:
            self.render(self.last_result)

    def draw_g2(self,curves,error,params,variable):
        self.correlations=curves
        self.corr_params=params
        self.corr_variable=variable
        self.gplot.clear()
        self.gcursor.setText("鼠标移入图内查看每个延迟区间的符合数和 g²")
        self.ginfo.setText(error or "暂无匹配的完整 Gate")
        if not curves:
            return
        ca,cb,*_=params
        ref=pg.mkPen("#8a9dad",style=C.Qt.DashLine)
        self.gplot.addLine(x=0,pen=ref)
        self.gplot.addLine(y=1,pen=ref)
        self.gplot.setTitle(f"CH{ca} → CH{cb}   ·   g²(τ)",color="#a9d6ef" if self.dark else "#183651")
        summary=[]
        for i,(name,r) in enumerate(curves.items()):
            color=self.colors[i%len(self.colors)]
            good=np.isfinite(r.g2)
            if good.any():
                self.gplot.plot(r.delay_ns,r.g2,pen=pg.mkPen(color,width=1.7),connect="finite",
                                symbol="o" if len(r.g2)<=201 else None,symbolSize=4,
                                symbolBrush=color,symbolPen=None,name=name)
            summary.append(f"{name}  ·  {r.gates} 门  ·  A/B {r.clicks_a}/{r.clicks_b}" +
                           ("" if good.any() else "  ·  零计数，g² 未定义"))
        self.ginfo.setText("     |     ".join(summary)+"\n稳态计数率归一化，已校正有限门宽。门内强度随时间变化时，曲线也包含脉冲包络。")

    def hover_g2(self,pos):
        view=self.gplot.getViewBox()
        if not self.correlations or not view.sceneBoundingRect().contains(pos):
            return
        x=view.mapSceneToView(pos).x()
        rows=[]
        for name,r in self.correlations.items():
            j=round(x*1000/r.bin_ps)+len(r.pairs)//2
            if not 0<=j<len(r.pairs):
                return
            rows.append(f"{name}   g² {number(r.g2[j])}   符合 {r.pairs[j]}   期望 {number(r.expected[j])}")
        self.gcursor.setText(f"τ {r.delay_ns[j]:g} ns    ·    "+"    |    ".join(rows))

    def export_g2(self):
        import csv
        if not self.correlations:
            self.status.setText("请先在 g²(τ) 页选择两个通道并计算")
            return
        path,_=W.QFileDialog.getSaveFileName(self,"导出 g²","photon_g2.csv","CSV (*.csv)")
        if not path:
            return
        ca,cb,*_=self.corr_params
        try:
            with open(path,"x",encoding="utf-8-sig",newline="") as f:
                writer=csv.writer(f)
                writer.writerow(["Variable","group","channel_A","channel_B","tau_ns","bin_ps","pairs","expected","g2","gates","clicks_A","clicks_B","width_source","gate_groups","atom_mask","frames_per_loop","roi_us"])
                for name,r in self.correlations.items():
                    for tau,n,exp,g in zip(r.delay_ns,r.pairs,r.expected,r.g2):
                        writer.writerow([self.corr_variable,name,ca,cb,tau,r.bin_ps,n,exp,g,r.gates,
                                         r.clicks_a,r.clicks_b,r.width_source,self.params[0],self.params[1],self.params[3],self.roi_label])
            self.status.setText("已导出 "+path)
        except OSError as exc:
            self.status.setText(str(exc))

    def open_list(self):
        path,_=W.QFileDialog.getOpenFileName(self,"VarList",str(getattr(self,"folderpath",None) or ""),"VarList (*.txt)")
        if path:
            directory=W.QFileDialog.getExistingDirectory(self,"选择保存光子数据 的目录",str(getattr(self,"folderpath",None) or Path(path).parent))
            if directory:
                self.load_scan(directory,path)

    def load_scan(self,directory,path):
        folder = Path(directory)
        if (folder / "photondata").is_dir():
            folder = folder / "photondata"
            directory = str(folder)
            if path and Path(path) == folder.parent / "VarList.txt":
                path = None
        if folder.name.lower() == "photondata":
            self.path.setText(str(folder.parent))
        self.pick.keys=None
        self.tabs.setCurrentWidget(self.scan)
        self.list_path=path
        self.folderpath=directory
        self.files=[]
        self.source.setCurrentIndex(1)
        self.update_now()

    def directory(self):
        directory=W.QFileDialog.getExistingDirectory(self,"Tagger")
        if directory:
            path=Path(directory)/"VarList.txt"
            self.load_scan(directory,path if path.is_file() else None)

    def filter_list(self,*_):
        for i in range(self.experiments.count()):
            item=self.experiments.item(i)
            item.setHidden(self.search.text().lower() not in item.text().lower())

    def select_variable(self,i):
        if i>=0:
            self.variable.setCurrentIndex(i+1)

    def export(self):
        import csv
        if not self.records:
            self.status.setText("当前没有可导出的统计结果")
            return
        path,_=W.QFileDialog.getSaveFileName(self,"导出","photon_summary.csv","CSV (*.csv)")
        if path:
            try:
                with open(path,"x",encoding="utf-8-sig",newline="") as f:
                    writer=csv.writer(f)
                    writer.writerow(["Variable","Group","channel","loops","gates","mean","SEM","cps","SEM_cps","sem_by","gate_groups","atom_mask","frames_per_loop","roi_us"])
                    for r in self.records:
                        writer.writerow([*r,self.params[5],self.params[0],self.params[1],self.params[3],self.roi_label])
                self.status.setText("已导出 "+path)
            except OSError as exc:
                self.status.setText(str(exc))

    def fill_tables(self,*_):
        idx=self.tabs.currentIndex()
        if idx not in (1,2):
            return
        table=self.summary if idx==1 else self.audit
        rows=self.records if idx==1 else getattr(self,"details",[])
        table.setRowCount(min(2000,len(rows)))
        for i,r in enumerate(rows[:2000]):
            for j,value in enumerate(r):
                table.setItem(i,j,W.QTableWidgetItem(number(value) if isinstance(value,float) else str(value)))
        table.resizeColumnsToContents()
        if len(rows)>2000:
            self.status.setText(self.status.text()+" · 仅预览前 2000 行")

    def examples(self):
        dialog=W.QDialog(self)
        dialog.setWindowTitle("筛选条件示例")
        layout=W.QVBoxLayout(dialog)
        text=W.QTextBrowser()
        text.setPlainText(
            "每组使用相同的完整 Loop。Gate、帧从 1 开始。位置沿用 ID 列编号，旧 arraylog 从 1 开始。\n"
            "A:1-5; B:6-10; C:11,15,20-30   或 All:*\n\n"
            "F1=2 & F2=1   两帧都满足\nF1=2 | F2=1   至少满足一项\n"
            "F1=[2,4]   只有 ID2、ID4 占据\nF1=[]   空阵列\n"
            "TOTAL>=3   跨帧求和，同一原子可能重复计入\n"
            "支持括号和 = != > >= < <=，先 & 后 |。缺少引用帧时挂起整个 Loop。\n\n"
            "新版 PyBSI 启用 occupancy.csv 输出。老版需启用保存和占据分析，逐帧判定时将 Frames / cycle 设为 1。"
            "此处 Frames / Loop 填实际帧数。请使用本次实验的全新目录。")
        layout.addWidget(text)
        views.row(layout,None,views.btn("关闭",dialog.accept))
        dialog.resize(565,380)
        dialog.exec()
        dialog.deleteLater()

    def folder(self):
        path=W.QFileDialog.getExistingDirectory(self,"PyBSI")
        if path:
            self.path.setText(path)
            self.update_now()

    def browse(self):
        paths,_=W.QFileDialog.getOpenFileNames(self,"Tagger CSV / HDF5",self.parent().ui.folder.text() if self.parent() else "","Photon data (*.csv *.h5 *.hdf5)")
        if paths:
            self.list_path=None
            self.folderpath=None
            self.pick.keys=None
            self.files=paths
            self.source.setCurrentIndex(1)
            self.update_now()

    def change_source(self):
        self.pick.keys=None
        if self.feed and not self.source.currentIndex():
            self.feed.enabled=True
            self.follow_camera()
        self.repeat.setEnabled(bool(self.source.currentIndex()))
        self.update_now()

    def follow_camera(self):
        if getattr(self.feed, "camera", None):
            root, cycle = self.feed.camera
            self.path.setText(str(root))
            self.frames.setValue(cycle)

    def bind(self,feed):
        self.pick.keys=None
        self.live_cache={}
        self.feed=feed
        if feed:
            feed.enabled=self.source.currentIndex()==0
            if not self.source.currentIndex():
                self.repeat.setValue(feed.repeat)
                self.follow_camera()
        self.update_now()

    def showEvent(self,event):
        super().showEvent(event)
        self.timer.start()
        self.refresh()

    def closeEvent(self,event):
        self.timer.stop()
        if self.comparing() or (self.job is not None and not self.parent()):
            event.ignore()
            C.QTimer.singleShot(100,self.close)
            return
        super().closeEvent(event)

    def reject(self):
        if self.parent():
            super().reject()
        elif self.job is None and not self.comparing():
            super().reject()
        else:
            self.close()

    def hideEvent(self,event):
        self.timer.stop()
        super().hideEvent(event)

    def reload_files(self):
        self.cache=scan_data.Cache()
        self.update_now()

    def update_now(self,*_):
        self.version+=1
        self.roi_input=(self.start_us.text(),self.end_us.text()) if self.roi_on.isChecked() else None
        self.roi_label="Full" if self.roi_input is None else f"[{self.roi_input[0]}, {self.roi_input[1]})"
        self.params=(self.spec.text(),self.rule.text(),self.path.text(),self.frames.value(),
                     self.bin.text(),self.sem.currentText().lower(),self.repeat.value())
        self.key=None
        self.status.setText("正在读取…")
        self.clear()
        self.refresh()

    def clear(self):
        self.last_result=None
        self.correlations={}
        self.gplot.clear()
        self.gplot.setTitle("二阶互相关   g²(τ)")
        self.ginfo.clear()
        self.gcursor.clear()
        self.records=[]
        self.details=[]
        self.summary.setRowCount(0)
        self.audit.setRowCount(0)
        self.table.setRowCount(0)
        self.experiments.clear()
        for p in self.plots:
            p.clear()
        for detail in self.detail_pages:
            detail.clear()
        self.math_page.clear()
        self.scan.clear()

    def refresh(self):
        if self.job or not self.isVisible():
            return
        live=not self.source.currentIndex()
        feed=self.feed if live else None
        paths=tuple(self.files)
        if live and (feed is None or not feed.loops):
            self.status.setText((feed.warning if feed else "") or "等待完整 Loop · 请在 Run 前打开本窗口，支持关闭 Save")
            return
        if not live and not paths and not getattr(self,"folderpath",None):
            self.status.setText("请选择已保存的 Tagger CSV / HDF5，填写实际 Gates / Loop 后按 Apply")
            return
        spec,rule,folder,frames,step,sem,repeat=self.params
        batch=tuple(feed.loops) if feed else ()
        key=(self.version,len(batch),feed.warning if feed else "")
        if key==self.key and not rule.strip() and live:
            return
        if feed:
            repeat=feed.repeat
            self.repeat.setValue(repeat)
        directory=getattr(self,"folderpath",None)
        list_path=None if live else self.list_path
        chosen=self.pick.keys
        ordering=self.pick.order.currentIndex()
        pooled=self.pick.merge.isChecked()
        cache=self.cache
        live_cache=self.live_cache
        previous=self.cached
        roi_input=self.roi_input
        want_g2=self.tabs.currentWidget() is self.corr_page
        choice=self.variable.currentText() if self.variable.currentIndex()>0 else None
        pair=(self.ca.currentData(),self.cb.currentData())
        scan_g2=self.tabs.currentWidget() is self.scan and self.scan.kind.currentIndex()==4
        scan_pairs=self.scan.pairs() if scan_g2 else []
        multi=self.scan.selection
        options=(self.gbin.text(),self.limit.text(),self.width.text().strip())
        def work():
            # Never read widgets in this worker. Completed loops are immutable.
            files=a.photon_files(directory) if directory and not live else paths
            stamps=[] if live else [(str(p),Path(p).stat().st_size,Path(p).stat().st_mtime_ns) for p in files]
            file_stamps=tuple(stamps)
            if rule.strip() and folder.strip():
                for name in ("occupancy.csv","arraylog.csv","group.json","experiment.json"):
                    for p in [f for pattern in (name,"*/"+name,"images/*/"+name) for f in Path(folder).glob(pattern)]:
                        stamps.append((str(p),p.stat().st_size,p.stat().st_mtime_ns))
            if list_path:
                stamps.append(Path(list_path).stat().st_mtime_ns)
            signature=(key,stamps)
            if previous==signature:
                return None
            missing=[]
            if feed:
                by_variable={}
                for loop in batch:
                    by_variable.setdefault(loop[0].variable,[]).append(loop)
                data={}
                for v,loops in by_variable.items():
                    old=live_cache.get(v)
                    if old is None or old[0]!=len(loops):
                        live_cache[v]=(len(loops),a.from_gates(g for loop in loops for g in loop)[v])
                    data[v]=live_cache[v][1]
                latest=batch[-1][0].variable
                single=len(feed.variables)==1
                channels=feed.channels
                variables=feed.variables
                if not set(data).difference(variables):
                    data={v:data[v] for v in variables if v in data}
                    missing=[v for v in variables if v not in data]
            else:
                data=cache.load(file_stamps)
                variables=varlist.read(list_path) if list_path else tuple(data)
                if list_path:
                    data,missing=varlist.ordered(data,variables)
                latest=list(data)[-1]
                single=len(variables)==1
                channels=tuple(data[latest].channels)
            if rule.strip() and any(atom.same_variable(v,w) for i,v in enumerate(variables) for w in variables[:i]):
                raise ValueError("相机无法区分数值相同的 Variable")
            if rule.strip() and len({v.replace(".","p").replace("-","m") for v in variables})!=len(variables):
                raise ValueError("PyBSI 文件夹名冲突，请分开分析")
            if ordering:
                data=dict(sorted(data.items(),key=lambda kv:a.variable_key(kv[0]),reverse=ordering==2))
            available=tuple(data)
            if chosen is not None:
                data={v:d for v,d in data.items() if v in chosen}
                if not data:
                    raise ValueError("没有符合条件的变量，请点全部")
                if latest not in data:latest=next(reversed(data))
            result={}
            paired={}
            roi=comparison.interval(*roi_input) if roi_input else None
            details={}
            curves={}
            scan={"means":{},"curves":{},"error":"","available":available,"selected":tuple(data),"pool":pooled}
            scan["occupancy"]={}
            pool_parts={}
            problem=""
            target=choice if choice in data else latest
            ca=pair[0] if pair[0] in channels else channels[0]
            cb=pair[1] if pair[1] in channels else next((c for c in channels if c!=ca),ca)
            def correlate(name,subset):
                nonlocal problem
                if problem:
                    return
                try:
                    curves[name]=cross_correlation(subset,ca,cb,bin_ns=options[0],
                                                    limit_ns=options[1],gate_us=options[2] or None)
                except (ValueError,OverflowError) as exc:
                    problem=str(exc)
                    curves.clear()
            if scan_g2 and (not scan_pairs or any(l not in channels or r not in channels for l,r in scan_pairs)):
                scan_pairs[:]=[(ca,cb)] if ca!=cb else []
                if not scan_pairs:
                    scan["error"]="请选择不同的 A、B 通道"
            def collect(name,subset):
                paired[v][name]=comparison.loop_means(subset)
                scan["means"][v][name]=varlist.gate_means(subset)
                if scan_g2 and not scan["error"] and (not multi or name in multi[0]):
                    for left,right in scan_pairs:
                        if left not in channels or right not in channels:
                            continue
                        try:
                            scan["curves"][v,name,left,right]=cross_correlation(
                                subset,left,right,bin_ns=options[0],limit_ns=options[1],gate_us=options[2] or None)
                        except (ValueError,OverflowError) as exc:
                            scan["error"]=str(exc)
                            break
                if want_g2 and v==target:
                    correlate(name,subset)
            for v,d in data.items():
                details[v]=[]
                paired[v]={}
                scan["means"][v]={}
                def gather(name,subset):
                    if pooled:
                        pool_parts.setdefault(name,[]).append(subset)
                    else:
                        collect(name,subset)
                result[v]=atom.summarize(d,repeat,channels,spec,rule,folder,frames,float(step),sem,single,details[v],
                    gather,roi,scan["occupancy"].setdefault("Pooled" if pooled else v,{}))
            if pooled:
                counts=tuple(map(sum,zip(*(info for _,info in result.values()))))
                v=target=latest="Pooled"
                paired={v:{}}
                scan["means"]={v:{}}
                groups={}
                for name,parts in pool_parts.items():
                    subset=scan_data.pool(parts)
                    collect(name,subset)
                    stats=a.analyze(subset,bin_us=float(step))
                    trend=a.trends({v:subset},sem_by=sem)[v]
                    if roi:
                        for stat in stats.values():stat.edges_us+=roi[0]/1e6
                    groups[name]={ch:(stats[ch],trend[ch]) for ch in channels}
                result={v:(groups,counts)}
                details={v:[r for rows in details.values() for r in rows]}
            return result,latest,channels,signature,details,curves,problem,(ca,cb,*options),missing,scan,paired
        self.job=Job(key,work)
        self.job.finished.connect(self.finish)
        self.job.start(C.QThread.LowPriority)

    def finish(self):
        job=self.job
        self.job=None
        job.deleteLater()
        if job.key[0]!=self.version:
            self.refresh()
            return
        if job.error:
            self.cached=None
            self.clear()
            self.status.setText("分析暂停 · "+job.error)
            return
        self.key=job.key
        if job.result is None:
            return
        self.render(job.result)

    def render(self,payload):
        result,latest,channels,self.cached,details,curves,problem,settings,missing,self.scan_data,paired=payload
        self.all_keys=list(self.scan_data["available"])
        if self.scan.selection and not all(self.scan.selection):self.scan.selection=None
        self.channels.sync(channels)
        for box,selected in zip((self.ca,self.cb),settings[:2]):
            box.blockSignals(True)
            box.clear()
            for c in channels:
                box.addItem(f"CH{c}",c)
            box.setCurrentIndex(box.findData(selected))
            box.blockSignals(False)
        for box,items in ((self.variable,["Latest",*result]),):
            old=box.currentText()
            box.blockSignals(True)
            box.clear()
            box.addItems(items)
            if old in items:
                box.setCurrentText(old)
            box.blockSignals(False)
        v=self.variable.currentText() if self.variable.currentIndex()>0 else latest
        self.active_variable=v
        stats,(keep,total,pending,partial)=result[v]
        self.search.setToolTip("未收到文件 / 完整数据："+", ".join(missing) if missing else "全部变量已载入")
        msg=f"VarList {len(self.scan_data['selected'])}/{len(self.all_keys)+len(missing)}   ·   Variable {v}   ·   Loop 选中 {keep}/{total}   ·   待匹配 {pending}   ·   不完整 {partial}"
        if missing:
            msg+="   ·   缺 "+", ".join(missing[:3])+("…" if len(missing)>3 else "")
        if pending:
            msg+="   ·   检查 占据表、每 Loop 帧数与 ROI"
        if self.feed and not self.source.currentIndex():
            msg+="   "+self.feed.warning
            if self.feed.skipped:
                msg+="   ·   仅含开启预览后的完整 Loop"
        if not total and partial:
            msg+="   ·   请检查 Gates / Loop"
        self.status.setText(msg+"    ·    ROI "+self.roi_label+(" μs" if self.roi_input else ""))
        self.clear()
        self.last_result=payload
        self.draw_g2(curves,problem,settings,v)
        self.experiments.blockSignals(True)
        self.experiments.clear()
        for k in self.all_keys:
            suffix="已合并" if self.pick.merge.isChecked() else ""
            if k not in self.scan_data["selected"]:suffix="未选"
            elif k in result and not self.pick.merge.isChecked():
                info=result[k][1]
                suffix=f"{info[0]}/{info[1]} loops"
            item=W.QListWidgetItem(f"{k}     ·     {suffix}")
            item.setData(C.Qt.UserRole,k)
            self.experiments.addItem(item)
        for k,(series,info) in result.items():
            for name,group in series.items():
                for channel,(st,t) in group.items():
                    self.records.append((k,name,channel,st.n_loops,st.n_gates,t.count,t.count_sem,t.rate,t.rate_sem))
        if v in self.all_keys:self.experiments.setCurrentRow(self.all_keys.index(v))
        self.experiments.blockSignals(False)
        self.filter_list()
        self.details=[row for rows in details.values() for row in rows]
        self.fill_tables()
        self.redraw()

    def redraw(self,*_):
        if self.last_result is None:
            return
        selected=self.channels.selected()
        for i,plot in enumerate(self.plots):
            views.draw_series(plot,self,i,selected)
        stats=self.last_result[0][self.active_variable][0]
        self.table.setRowCount(0)
        for i,(name,group) in enumerate(stats.items()):
            for channel in selected:
                st,t=group[channel]
                r=self.table.rowCount()
                self.table.insertRow(r)
                line=("━","┄","···","┅","┈")[i%5]
                for j,value in enumerate((line+" "+name,self.channels.name(channel),st.n_loops,st.n_gates,
                        f"{number(t.count)} ± {number(t.count_sem)}",f"{number(t.rate)} ± {number(t.rate_sem)}")):
                    item=W.QTableWidgetItem(str(value))
                    item.setToolTip(str(value))
                    item.setForeground(pg.mkColor(self.channels.color(channel)))
                    self.table.setItem(r,j,item)
        self.table.resizeColumnsToContents()
        for i in (4,5):
            self.table.setColumnWidth(i,self.table.columnWidth(i)+10)
        current=self.tabs.currentWidget()
        if current in self.detail_pages:
            current.draw()
        if current is self.math_page:
            current.sync()
        if current is self.scan:
            current.sync()
