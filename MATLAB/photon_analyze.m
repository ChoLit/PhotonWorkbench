function A=photon_analyze(D,o)
% PHOTON_ANALYZE One result per variable, group and physical channel.
if nargin<2,o=photon_options();end
bin=round(o.Bin_us*1e6);assert(isscalar(bin)&&isfinite(bin)&&bin>=1,'时间 Bin 至少 1 ps')
o.Pair=reshape(o.Pair,1,[]);
assert(isempty(o.Pair)||numel(o.Pair)==2,'g² 请选择两个通道')
if ~isempty(o.Variables)
    vs=string(o.Variables);assert(numel(unique(vs))==numel(vs),'变量重复')
    list=[];
    for v=reshape(vs,1,[])
        hit=find([D.Variable]==v);
        if isempty(hit),hit=find(str2double([D.Variable])==str2double(v));end
        assert(~isempty(hit),'未找到变量 %s',v);list=[list hit]; %#ok<AGROW>
    end
    assert(numel(unique(list))==numel(list),'变量重复匹配'); D=D(list);
end
S=struct([]);audit=table();pairs=struct([]);
for k=1:numel(D)
    d=D(k); r=d.Rows;
    channels=unique(r.Channel)';chs=reshape(o.Channels,1,[]);if isempty(chs),chs=channels;end
    assert(all(ismember([chs o.Pair],channels)),'变量 %s 缺少所选通道',d.Variable)
    assert(numel(unique(chs))==numel(chs),'通道重复')
    rep=o.Repeat;if isempty(rep),rep=max(r.Gate);end
    assert(isscalar(rep)&&isfinite(rep)&&rep==fix(rep)&&rep>=max(r.Gate),'Gates / Loop 不正确')
    [L,~,li]=unique(r.Loop);complete=accumarray(li,1)==rep*numel(channels);
    keep=complete; pending=false(size(L));
    if strlength(strtrim(o.Rule))>0
        [mask,pending]=photon_mask(d,L,o,numel(D)==1);keep=keep & mask;
    end
    if ~isempty(o.Mask)
        M=o.Mask;
        if istable(M)
            keys=lower(string(M.Properties.VariableNames));
            keys(keys=="mask")="keep";
            assert(all(ismember(["loop","keep"],keys)),'Mask 表头应为 loop,mask 或 Variable,loop,mask')
            M.Properties.VariableNames=cellstr(upper(extractBefore(keys,2))+extractAfter(keys,1));
            if ismember('Variable',M.Properties.VariableNames),M=M(string(M.Variable)==d.Variable,:);end
            assert(all(ismember(L,M.Loop)),'Mask 缺少部分 Loop')
            assert(numel(unique(M.Loop))==height(M)&&all(ismember(M.Keep,[0 1])),'Mask 重复或 Keep 非 0/1')
            keep=keep & ismember(L,M.Loop(logical(M.Keep)));
        else
            keep=keep & ismember(L,M);
        end
    end
    audit=[audit;table(repmat(d.Experiment,size(L)),repmat(d.Variable,size(L)),L,complete,pending,keep,...
        'VariableNames',{'Experiment','Variable','Loop','Complete','Pending','Keep'})]; %#ok<AGROW>
    if ~any(keep),continue;end
    r=r(keep(li),:); 
    if all(isnan(r.Duration_ps)) && ~isempty(o.Width_us)
        w=round(o.Width_us*1e6);assert(isscalar(w)&&isfinite(w)&&w>0&&all(d.Timestamp_ps<=w),'旧数据门宽过短或无效')
        r.Duration_ps(:)=w;
    end
    groups=split(string(o.Groups),';');used=strings(0);
    for g=1:numel(groups)
        spec=split(strtrim(groups(g)),':');assert(numel(spec)==2,'示例 Signal:1-5;Ref:6-10')
        name=strtrim(spec(1));assert(strlength(name)>0&&~ismember(name,used),'组名为空或重复');used(end+1)=name;
        gates=gate_ids(spec(2),rep);
        group=r(ismember(r.Gate,gates),:);
        wanted=unique([chs o.Pair]); chunks=cell(1,8);
        for ch=wanted(:)'
            rows=group(group.Channel==ch,:);
            x=extract_tags(d.Timestamp_ps,rows,o.ROI_us);chunks{ch}=x;
            if ~ismember(ch,chs),continue;end
            [mu,se,rate,rs]=means(x,o.SEM);
            span=max(x.width);
            if isnan(span),span=max([bin;x.t+1]);end
            N=ceil(span/bin);assert(N<=2e6,'时间 Bin 太小，请增大')
            edges=(0:N)'*bin;
            t=x.t;
            if ~isnan(x.width(1)),t=min(t,x.width(x.row)-1);end
            hits=accumarray(1+floor(t/bin),1,[N,1]);
            expo=nan(N,1);
            if ~isnan(x.width(1))
                [ws,~,ic]=unique(x.width);mult=accumarray(ic,1);
                pre=[0;cumsum(mult.*ws)];cnt=[0;cumsum(mult)];
                j=discretize(edges,[-inf;ws;inf]);
                area=pre(j)+edges.*(height(rows)-cnt(j));expo=diff(area);
            end
            [values,~,idx]=unique(x.n);freq=accumarray(idx,1);
            [gn,~,gi]=unique(rows.Gate);
            s=struct('Experiment',d.Experiment,'Variable',d.Variable,'Group',name,'Channel',ch,...
                'Loops',nnz(keep),'Gates',height(rows),'Mean',mu,'SEM',se,'Rate_cps',rate,'RateSEM_cps',rs,...
                'Time_us',(edges(1:end-1)+bin/2+x.origin)/1e6,'Trace',hits/height(rows),...
                'Trace_cps',hits./expo*1e12,'Count',values,'Frequency',freq,'Gate',gn,...
                'GateMean',accumarray(gi,x.n,[],@mean),'LoopID',rows.Loop,'GateID',rows.Gate,'Counts',x.n);
            S=[S s]; %#ok<AGROW>
        end
        if ~isempty(o.Pair)
            assert(numel(o.Pair)==2&&o.Pair(1)~=o.Pair(2),'g² 请选择两个不同通道')
            q=g2(chunks{o.Pair(1)},chunks{o.Pair(2)},o);
            q.Experiment=d.Experiment;q.Variable=d.Variable;q.Group=name;q.Pair=o.Pair;
            pairs=[pairs q]; %#ok<AGROW>
        end
    end
end
assert(~isempty(S),'无完整且符合筛选条件的 Loop，请核对门数或 Mask')
summary=struct2table(rmfield(S,{'Time_us','Trace','Trace_cps','Count','Frequency','Gate','GateMean','LoopID','GateID','Counts'}));
A=struct('Data',D,'Settings',o,'Audit',audit,'Summary',summary,'Series',S,'Correlation',pairs);
end

function ids=gate_ids(text,rep)
ids=[];
for part=split(erase(text,' '),',')'
    if part=="*",ids=1:rep;continue;end
    assert(~isempty(regexp(char(part),'^\d+(-\d+)?$','once')),'门号格式错误')
    v=str2double(split(part,'-'));assert(v(1)>0&&v(1)<=v(end)&&v(end)<=rep,'门号超界')
    ids=union(ids,v(1):v(end));
end
end

function x=extract_tags(tags,r,roi)
n=r.Count;row=repelem((1:height(r))',n);
shift=r.Offset-(cumsum(n)-n);
t=double(tags((1:sum(n))'+shift(row)));w=r.Duration_ps;origin=0;
if ~isempty(roi)
    v=round(roi*1e6);
    assert(numel(v)==2&&all(isfinite(v))&&v(1)>=0&&v(2)>v(1)&&~any(w<v(2)),'ROI 无效或超过门宽')
    select=t>=v(1)&t<v(2);origin=v(1);row=row(select);t=t(select)-origin;
    n=accumarray(row,1,[height(r),1]);w(:)=diff(v);
end
x=struct('t',t(:),'n',n,'row',row,'width',w,'loop',r.Loop,'origin',origin);
end

function [mu,se,rate,rs]=means(x,unit)
y=x.n;g=ones(size(y));w=x.width/1e12;
if strcmpi(unit,'Loop')
    [~,~,k]=unique(x.loop);y=accumarray(k,y);g=accumarray(k,g);w=accumarray(k,w);
end
[mu,se]=ratio(y,g);[rate,rs]=ratio(y,w);
end
function [m,e]=ratio(y,w)
m=sum(y)/sum(w);n=numel(y);e=NaN;
if n>1,e=sqrt(n/(n-1)*sum((y-m*w).^2))/sum(w);end
end

function q=g2(a,b,o)
w=a.width;assert(all(isfinite(w)),'g² 需要门宽，请为旧 CSV 填写已知门宽或 ROI')
step=round(o.DelayBin_ns*1000);lim=round(o.Limit_ns*1000);m=floor(lim/step);
assert(step>=1&&m>=1&&m<=10000,'延迟 Bin 或范围无效')
centers=(-m:m)'*step;lo=centers(1)-floor(step/2);hi=lo+numel(centers)*step;
p=zeros(size(centers));ia=cumsum(a.n)-a.n;ib=cumsum(b.n)-b.n;
for i=find(a.n & b.n)'
    x=a.t(ia(i)+(1:a.n(i)));y=b.t(ib(i)+(1:b.n(i)));
    for j=1:256:numel(x)
        for k=1:1024:numel(y)
            dt=reshape(y(k:min(end,k+1023)),[],1)-reshape(x(j:min(end,j+255)),1,[]);
            dt=dt(dt>=lo & dt<hi);
            if ~isempty(dt),p=p+accumarray(1+floor((dt(:)-lo)/step),1,size(p));end
        end
    end
end
edges=lo+(0:numel(centers))'*step;v=abs(edges);
[width,~,idx]=unique(w);n=accumarray(idx,1);j=discretize(v,[-inf;width;inf]);
pre=[0;cumsum(n.*width.^2/2)];cnt=[0;cumsum(n)];tot=[0;cumsum(width.*n)];
area=sign(edges).*(pre(j)+v.*(sum(w)-tot(j))-.5*v.^2.*(numel(w)-cnt(j)));
expected=diff(area)*(numel(a.t)/sum(w))*(numel(b.t)/sum(w));
z=p./expected;z(expected<=0)=NaN;
q=struct('Delay_ns',centers/1000,'G2',z,'Pairs',p,'Expected',expected);
end