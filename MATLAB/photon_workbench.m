function W=photon_workbench(path,visible)
% PHOTON_WORKBENCH  MATLAB viewer for PyTagger CSV/HDF5 experiments.
% W=photon_workbench('D:\experiment'); W.toWorkspace(); W.code('my_plot.m')
if nargin<2,visible='on';end
paper=[1 1 1];bg=[.94 .957 .973];ink=[.08 .16 .25];muted=[.29 .38 .46];
blue=[.02 .34 .68];teal=[0 .46 .43];font='Microsoft YaHei UI';
scr=get(groot,'ScreenSize');sz=min([1410 820],scr(3:4)-[42 110]);
f=figure('Name','Photon Workbench  |  光子数据分析  ·  MATLAB 1.0','Tag','PhotonWorkbench',...
 'NumberTitle','off','Color',bg,'MenuBar','none','ToolBar','none','Visible','off',...
 'Position',[20 50 max([1080 640],sz)],'DefaultUicontrolFontName',font,'DefaultUicontrolFontSize',10);
movegui(f,'center')
head=panel([.009 .908 .982 .08]);side=panel([.009 .05 .223 .845]);page=panel([.241 .05 .75 .845]);
lab(head,'Photon Workbench',[.012 .18 .214 .62],15,ink);
btn(head,'打开实验',[.235 .21 .093 .58],blue,@()choose(true));
btn(head,'打开文件',[.335 .21 .093 .58],bg,@()choose(false));
btn(head,'工作区',[.447 .21 .087 .58],teal,@()publish());
btn(head,'生成绘图代码',[.541 .21 .122 .58],teal,@()exportcode());
btn(head,'导出图片',[.67 .21 .096 .58],blue,@image);
btn(head,'导出表格',[.773 .21 .096 .58],bg,@csvout);
btn(head,'专注图表',[.876 .21 .111 .58],bg,@focus);
status=lab(f,'打开实验目录、photondata 或单个文件开始分析。',[.017 .004 .965 .035],9,muted);
status.BackgroundColor=bg;
lab(side,'数据集',[.05 .948 .33 .043],11,ink);
lab(side,'Ctrl 多选比较',[.43 .948 .53 .043],9,muted);
list=uicontrol(side,'Style','listbox','Units','normalized','Position',[.05 .824 .90 .12],...
 'Max',10000,'Min',0,'String',{},'Value',[],'BackgroundColor',paper,'ForegroundColor',ink,...
 'Callback',@(~,~)guard(@apply));
btn(side,'移除所选',[.05 .768 .425 .045],bg,@remove);
btn(side,'重新读取',[.50 .768 .45 .045],bg,@reload);
lab(side,'分析设置',[.05 .708 .49 .048],11,ink);
btn(side,'重置',[.67 .712 .28 .042],bg,@reset);
box=struct();y=.659;
field('Variables','Variable','','留空选择全部，或按绘图顺序输入 2,0,1');
field('Channels','信号 CH','','留空选择全部，例 1,2,3');
field('Repeat','Gates / Loop','','留空按最大 Gate 推断，提前停止时请填实际设置');
field('Groups','Gate 分组','All:*','Signal:1-5;Ref:6-10');
field('Bin_us','Bin (μs)','1','时间轨迹分箱宽度');
field('ROI_us','ROI (μs)','','起点,终点，例 5,20，左闭右开');
field('Width_us','旧门宽 (μs)','','仅旧数据缺失时使用，留空不推算计数率');
field('Pair','g² 通道','','例 1,2，第 2 路相对第 1 路的延迟');
field('Delay','Bin / ±τ (ns)','10,500','延迟分箱宽度和单侧最大延迟，单位 ns');
field('Frames','帧 / Loop','1','PyBSI cycle');
field('Rule','原子 Mask','','(F1=2 & F2=1) | F1=[0,2]，或 TOTAL>=2');
btn(side,'相机目录',[.05 .117 .425 .044],bg,@camera);
btn(side,'Loop Mask',[.5 .117 .45 .044],bg,@maskfile);
btn(side,'应用设置',[.05 .033 .90 .064],blue,@apply);
views=["Time trace","Count ± SEM","Rate ± SEM","Rate trace","Histogram","Variable × Gate","g²(τ)"];
styles=["Overlay","Waterfall","3D"];
viewbox=popup(page,{'时间轨迹','平均光子数 ± SEM','平均计数率 ± SEM','计数率轨迹','计数直方图','Variable × Gate','g²(τ)'},[.025 .927 .26 .055],@change);
stylebox=popup(page,{'叠加','瀑布','3D 瀑布'},[.305 .927 .155 .055],@change);
lab(page,'SEM',[.49 .932 .063 .043],9,muted);
unit=popup(page,{'Loop','Gate'},[.554 .927 .117 .055],@apply);
btn(page,'缩放',[.71 .932 .082 .049],bg,@()interaction(zoom(f)));
btn(page,'读数',[.802 .932 .082 .049],bg,@()interaction(datacursormode(f)));
btn(page,'旋转',[.894 .932 .082 .049],bg,@()interaction(rotate3d(f)));
ax=axes(page,'Units','normalized','Position',[.093 .36 .86 .50],'FontName',font);
axis(ax,'off');text(ax,.5,.52,'打开实验目录或选择 CSV / HDF5 文件','HorizontalAlignment','center',...
 'Color',muted,'FontSize',13,'FontName',font);
gridTable=uitable(page,'Units','normalized','Position',[.024 .024 .952 .232],...
 'RowName',[],'FontName',font,'FontSize',9,'BackgroundColor',[paper;bg]);
paths=strings(0,1);cache={};A=[];P=[];mask=[];cam="";focused=false;
W=struct('Figure',f,'Axes',ax,'Fields',box,'List',list,'open',@add,'apply',@apply,...
    'view',@setview,'toWorkspace',@publish,'code',@exportcode,'result',@result,'plotData',@snapshot);
if nargin>0 && strlength(string(path))>0,guard(@()add(path));end
f.Visible=visible;

    function h=panel(pos)
        h=uipanel(f,'Units','normalized','Position',pos,'BackgroundColor',paper,'BorderType','none');
    end
    function h=lab(parent,txt,pos,fs,color)
        h=uicontrol(parent,'Style','text','String',txt,'Units','normalized','Position',pos,...
            'HorizontalAlignment','left','ForegroundColor',color,'BackgroundColor',paper,'FontSize',fs);
        if fs>10,h.FontWeight='bold';end
    end
    function h=btn(parent,txt,pos,color,fun)
        fg=paper;if isequal(color,bg),fg=ink;end
        h=uicontrol(parent,'Style','pushbutton','String',txt,'Units','normalized','Position',pos,...
         'ForegroundColor',fg,'BackgroundColor',color,'Callback',@(~,~)guard(fun),'Interruptible','off');
    end
    function h=popup(parent,items,pos,fun)
        h=uicontrol(parent,'Style','popupmenu','String',items,'Units','normalized','Position',pos,...
            'BackgroundColor',paper,'ForegroundColor',ink,'Callback',@(~,~)guard(fun));
    end
    function field(key,txt,initial,tip)
        if strcmp(key,'Variables')
            btn(side,'VarList…',[.05 y .38 .043],bg,@varlist);
        else
            lab(side,txt,[.05 y-.002 .42 .042],9,muted);
        end
        box.(key)=uicontrol(side,'Style','edit','Units','normalized','Position',[.457 y .493 .043],...
         'BackgroundColor',paper,'ForegroundColor',ink,'String',initial,'HorizontalAlignment','left',...
         'TooltipString',tip,'Callback',@(~,~)msg('设置已改变，请点击应用设置。'));
        y=y-.049;
    end
    function msg(text)
        status.ForegroundColor=muted;status.String=char(text);status.TooltipString=char(text);
    end
    function guard(fun)
        try,fun();catch err
            msg("操作失败 · "+string(err.message));status.ForegroundColor=[.74 .19 .12];
        end
    end
    function choose(folder)
        if folder
            p=uigetdir(pwd,'选择实验目录或 photondata');if isequal(p,0),return;end
        else
            [file,dir0]=uigetfile({'*.csv;*.h5;*.hdf5','Photon data'},'打开光子文件');
            if isequal(file,0),return;end
            p=fullfile(dir0,file);
        end
        add(p)
    end
    function add(p)
        [ok,info]=fileattrib(char(p));assert(ok,'找不到文件或目录');p=string(info.Name);
        msg("读取 "+p);drawnow
        d=photon_load(p);idx=find(paths==p,1);
        if isempty(idx),idx=numel(paths)+1;paths(idx,1)=p;end
        if isfile(p),[~,stem]=fileparts(p);name=d(1).Experiment+" / "+stem;else,name=d(1).Experiment;end
        others=setdiff(1:numel(cache),idx);
        for j=others
            if cache{j}(1).Experiment==name,name=name+" #"+idx;end
        end
        for j=1:numel(d),d(j).Experiment=name;end
        cache{idx}=d;refreshList(idx);
        if isempty(numbers('Width_us')) && isempty(numbers('ROI_us')) && any(arrayfun(@(x)all(isnan(x.Rows.Duration_ps)),d))
            box.Pair.String='';
            if ismember(viewbox.Value,[3 4 7]),viewbox.Value=1;end
        end
        apply()
    end
    function refreshList(idx)
        labels=cell(size(paths));
        for j=1:numel(cache),labels{j}=char(cache{j}(1).Experiment+"   ·   "+numel(cache{j})+" V");end
        set(list,'String',labels,'Value',idx,'TooltipString',char(join(paths,newline)));
    end
    function reload()
        ids=list.Value;for j=ids(:)',add(paths(j));end
        list.Value=ids;apply()
    end
    function remove()
        ids=list.Value;paths(ids)=[];cache(ids)=[];A=[];P=[];cla(ax);legend(ax,'off');colorbar(ax,'off');gridTable.Data={};
        if isempty(paths),refreshList([]);msg('已清空列表，原始文件保留。');else,refreshList(1);apply();end
    end
    function camera()
        p=uigetdir(pwd,'选择 PyBSI 目录，重置恢复自动匹配');if isequal(p,0),return;end
        cam=string(p);msg("已指定 "+cam+"，请应用设置")
    end
    function varlist()
        [file,folder]=uigetfile('*.txt','每行一个 Variable');
        if isequal(file,0),return;end
        values=strtrim(regexprep(readlines(fullfile(folder,file)),'#.*$',''));
        values=values(strlength(values)>0);
        assert(~isempty(values)&&~any(contains(values,[",",char(9)])),'仅支持单列 VarList')
        box.Variables.String=char(join(values,','));msg('VarList 已载入，请应用设置')
    end
    function maskfile()
        [file,folder]=uigetfile('*.csv','导入 loop,mask 或 Variable,loop,mask');
        if isequal(file,0),return;end
        file=fullfile(folder,file);
        opts=detectImportOptions(file);key=strcmpi(opts.VariableNames,'Variable');
        if any(key),opts=setvartype(opts,opts.VariableNames(key),'string');end
        mask=readtable(file,opts);msg("已加载 "+string(file)+"，请应用设置")
    end
    function reset()
        for key=fieldnames(box)',box.(key{1}).String='';end
        box.Groups.String='All:*';box.Bin_us.String='1';box.Delay.String='10,500';box.Frames.String='1';
        cam="";mask=[];unit.Value=1;viewbox.Value=1;stylebox.Value=1;
        if ~isempty(paths),apply();end
    end
    function v=numbers(key)
        text0=strtrim(box.(key).String);v=[];
        if ~isempty(text0)
            v=str2double(regexp(text0,'[,，\s]+','split'));
            assert(all(isfinite(v)),'数字输入错误 %s',key)
        end
    end
    function apply()
        assert(~isempty(list.Value),'请先选择实验')
        A=[];P=[];gridTable.Data={};cla(ax);legend(ax,'off');colorbar(ax,'off');
        msg('正在计算…');drawnow nocallbacks
        o=photon_options();o.Camera=cam;o.Mask=mask;
        for key={'Channels','Repeat','Bin_us','Width_us','ROI_us','Pair','Frames'},o.(key{1})=numbers(key{1});end
        v=strtrim(box.Variables.String);if ~isempty(v),o.Variables=strtrim(split(string(v),','));end
        o.Rule=string(box.Rule.String);o.Groups=string(box.Groups.String);o.SEM=string(unit.String{unit.Value});
        tau=numbers('Delay');assert(numel(tau)==2,'请输入延迟 Bin,范围');o.DelayBin_ns=tau(1);o.Limit_ns=tau(2);
        if viewbox.Value==7&&isempty(o.Pair)
            if isempty(o.Width_us)&&isempty(o.ROI_us)&&any(arrayfun(@(u)all(isnan(u.Rows.Duration_ps)),[cache{list.Value}]))
                viewbox.Value=1;error('g² 需要门宽，请输入旧门宽或 ROI 后应用设置')
            end
            o.Pair=[1 2];box.Pair.String='1,2';
        end
        selected=[cache{list.Value}];
        assert(numel(list.Value)==1||strlength(cam)==0||strlength(o.Rule)==0,'多实验 Mask 请重置相机路径，使用各自的 PyBSI 目录')
        B=photon_analyze(selected,o);
        Q=photon_plotdata(B,views(viewbox.Value),styles(stylebox.Value));
        A=B;render(Q)
    end
    function change()
        if isempty(A)||(viewbox.Value==7&&isempty(A.Correlation)),apply();return;end
        if any(viewbox.Value==[3 4]) && any(isnan(A.Summary.Rate_cps))
            viewbox.Value=find(views==P.View,1);
            error('计数率需要门宽，请填写旧门宽或 ROI 后应用设置')
        end
        render(photon_plotdata(A,views(viewbox.Value),styles(stylebox.Value)))
    end
    function render(Q)
        ax.Position=[.093 .36 .86 .50];if Q.View=="Variable × Gate"||Q.Style=="3D",ax.Position=[.21 .36 .71 .50];end
        photon_draw(Q,ax);P=Q;
        data=table2cell(A.Summary);for j=1:3,data(:,j)=cellstr(A.Summary{:,j});end
        set(gridTable,'ColumnName',A.Summary.Properties.VariableNames,'Data',data,...
            'ColumnWidth',{128,73,80,66,57,57,85,85,96,100});
        warn="";if any([A.Data.Status]=="partial"),warn="   ·   采集提前停止";end
        msg("当前结果   ·   "+numel(A.Data)+" 个变量记录   ·   Loop 通过 "+nnz(A.Audit.Keep)+" / "+height(A.Audit)+...
            "   ·   待匹配 "+nnz(A.Audit.Pending)+"   ·   不完整 "+nnz(~A.Audit.Complete)+warn)
    end
    function setview(i,j)
        viewbox.Value=i;if nargin>1,stylebox.Value=j;end;change()
    end
    function output=result()
        assert(~isempty(A),'请先分析数据');output=A;
    end
    function Q=snapshot()
        assert(~isempty(P),'请先生成图形');Q=P;Q.Limits=[ax.XLim ax.YLim ax.ZLim];Q.Angle=ax.View;
    end
    function name=publish(request)
        if nargin==0,request='PW';end
        item=result();item.Plot=snapshot();name=photon_publish(item,request);
        msg("已导入 MATLAB 工作区   ·   "+string(name)+"   ·   Data / Summary / Audit / Series / Correlation / Plot")
    end
    function name=exportcode(file)
        Q=snapshot();interactive=nargin==0;
        if interactive
            [fn,folder]=uiputfile('*.m','保存独立绘图函数和数据',['photon_plot_' datestr(now,'yyyymmdd_HHMMSS') '.m']);
            if isequal(fn,0),name='';return;end
            file=fullfile(folder,fn);
        end
        name=photon_export_plot(Q,file);msg("已生成绘图代码和配套 MAT   ·   工作区 "+string(name));
        if interactive,edit(file);end
    end
    function image()
        snapshot();[file,folder]=uiputfile({'*.png';'*.pdf'},'导出当前图','photon.png');
        if ~isequal(file,0),exportgraphics(ax,fullfile(folder,file),'Resolution',300);end
    end
    function csvout()
        item=result();[file,folder]=uiputfile('*.csv','导出统计表','photon_summary.csv');
        if ~isequal(file,0),writetable(item.Summary,fullfile(folder,file));end
    end
    function interaction(mode)
        if strcmp(mode.Enable,'on'),mode.Enable='off';else,mode.Enable='on';end
    end
    function focus()
        focused=~focused;
        if focused,side.Visible='off';page.Position=[.009 .05 .982 .845];
        else,side.Visible='on';page.Position=[.241 .05 .75 .845];end
    end
end