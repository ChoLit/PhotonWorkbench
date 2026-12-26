function ax=photon_draw(P,ax)
% Edit P.Curves(i).X / Y, colors and line widths below.
if nargin<2 || isempty(ax)
    f=figure('Color','w','Name',char(P.Title),'NumberTitle','off');
    ax=axes('Parent',f);
end
legend(ax,'off');colorbar(ax,'off');cla(ax,'reset');
hold(ax,'on');box(ax,'on');grid(ax,'on');
set(ax,'FontName','Microsoft YaHei UI','FontSize',10,'TickLabelInterpreter','none',...
 'GridAlpha',.13,'XColor',[.18 .26 .35],'YColor',[.18 .26 .35]);
C=P.Curves;n=numel(C);names=[C.Name];lw=1.6;
colors=[.02 .34 .68;0 .46 .43;.84 .35 .09;.48 .29 .71;.72 .18 .32;.12 .55 .78];
if n>size(colors,1),colors=lines(n);end
showKey=true;
if P.View=="Variable × Gate"
    allX=unique(vertcat(C.X));Z=nan(n,numel(allX));
    for i=1:n
        [~,j]=ismember(C(i).X,allX);Z(i,j)=C(i).Y;
    end
    imagesc(ax,Z,'AlphaData',isfinite(Z));axis(ax,'tight');colormap(ax,parula(256));
    cb=colorbar(ax);cb.Label.String=char(P.YLabel);showKey=false;
    idx=1:max(1,ceil(numel(allX)/18)):numel(allX);
    xticks(ax,idx);xticklabels(ax,string(allX(idx)));series_ticks(ax,names);
elseif isfield(C,'Error')
    labels=unique(vertcat(C.X),'stable');numeric=all(isfinite(str2double(labels)));
    for i=1:n
        if numeric,x=str2double(C(i).X);else,[~,x]=ismember(C(i).X,labels);end
        e=C(i).Error;e(isnan(e))=0;
        errorbar(ax,x,C(i).Y,e,'-o','Color',colors(i,:),'MarkerFaceColor','w',...
            'LineWidth',lw,'CapSize',7,'DisplayName',char(names(i)));
    end
    if ~numeric,xticks(ax,1:numel(labels));xticklabels(ax,labels);end
    ylabel(ax,P.YLabel)
else
    offset=0;stack=P.Style=="Waterfall";three=P.Style=="3D";
    if stack
        yy=vertcat(C.Y);yy=yy(isfinite(yy));
        if isempty(yy),offset=1;else,offset=max(1e-12,1.12*(max(yy)-min(0,min(yy))));end
        ylabel(ax,P.YLabel+" + offset")
    elseif three
        view(ax,[-36 28]);zlabel(ax,P.YLabel);showKey=false;
        series_ticks(ax,names)
    else
        ylabel(ax,P.YLabel)
    end
    for i=1:n
        x=C(i).X;y=C(i).Y+(i-1)*offset;
        args={'Color',colors(i,:),'LineWidth',lw,'DisplayName',char(names(i))};
        if three
            plot3(ax,x,i*ones(size(y)),y,args{:})
        elseif P.View=="Histogram"
            stem(ax,x,y,'BaseValue',(i-1)*offset,'MarkerSize',4,args{:});
        else
            plot(ax,x,y,args{:})
        end
    end
    if P.View=="g²(τ)" && ~three && ~stack,yline(ax,1,'--','HandleVisibility','off');end
end
if showKey && n<=16,legend(ax,'show','Location','best','Interpreter','none','FontSize',8);end
xlabel(ax,P.XLabel);title(ax,P.Title,'Interpreter','none');hold(ax,'off')
if isfield(P,'Limits')
    xlim(ax,P.Limits(1:2));ylim(ax,P.Limits(3:4));zlim(ax,P.Limits(5:6));view(ax,P.Angle)
end
end
function series_ticks(ax,names)
idx=1:max(1,ceil(numel(names)/12)):numel(names);
yticks(ax,idx);yticklabels(ax,names(idx))
end