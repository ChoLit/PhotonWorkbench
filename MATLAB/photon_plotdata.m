function P=photon_plotdata(A,view,style)
% Editable plotting snapshot, independent of the raw photon records.
if nargin<3,style="Overlay";end
P=struct('View',string(view),'Style',string(style),'Curves',struct('Name',{},'X',{},'Y',{}),...
 'XLabel',"",'YLabel',"",'Title',string(view),'Settings',A.Settings);
s=A.Series;
switch P.View
    case {"Count ± SEM","Rate ± SEM"}
        P.XLabel="Variable";P.YLabel="Photons / gate";
        keys=string({});obs="Mean";err="SEM";
        if startsWith(P.View,"Rate")
            obs="Rate_cps";err="RateSEM_cps";P.YLabel="Count rate (cps)";
        end
        for i=1:numel(s)
            u=s(i);label=legendname(u);
            k=find(keys==label,1);
            if isempty(k)
                keys(end+1)=label;k=numel(keys);
                P.Curves(k).Name=label;P.Curves(k).X=strings(0,1);
                P.Curves(k).Y=[];P.Curves(k).Error=[];
            end
            P.Curves(k).X(end+1,1)=u.Variable;
            P.Curves(k).Y(end+1,1)=u.(obs);
            P.Curves(k).Error(end+1,1)=u.(err);
        end
    case "g²(τ)"
        assert(~isempty(A.Correlation),'请填写两个 g² 通道并重新分析')
        P.XLabel="Delay τ (ns)";P.YLabel="g²(τ)";
        for q=A.Correlation
            label=q.Experiment+" · "+q.Group+" · CH"+q.Pair(1)+" → CH"+q.Pair(2)+" · V="+q.Variable;
            P.Curves(end+1)=struct('Name',label,'X',q.Delay_ns,'Y',q.G2);
        end
    otherwise
        for u=s
            switch P.View
                case {"Time trace","Rate trace"}
                    X=u.Time_us;Y=u.Trace;P.XLabel="Time (μs)";P.YLabel="Photons / bin / gate";
                    if P.View=="Rate trace",Y=u.Trace_cps;P.YLabel="Count rate (cps)";end
                case "Histogram"
                    X=u.Count;Y=u.Frequency;P.XLabel="Photons / gate";P.YLabel="Gates";
                case "Variable × Gate"
                    X=u.Gate;Y=u.GateMean;P.XLabel="Gate";P.YLabel="Photons / gate";
                otherwise,error('Unknown view')
            end
            label=legendname(u)+" · V="+u.Variable;
            P.Curves(end+1)=struct('Name',label,'X',X,'Y',Y);
        end
end
if startsWith(P.View,"Rate")
    assert(all(arrayfun(@(c)any(isfinite(c.Y)),P.Curves)),'计数率需要门宽，请填写旧文件门宽或 ROI')
end
end
function name=legendname(s)
name=s.Experiment+" · "+s.Group+" · CH"+s.Channel;
end