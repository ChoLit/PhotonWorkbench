function pw_verify()
% Run in a desktop or with matlab -batch pw_verify. Uses only synthetic data.
tmp=tempname;mkdir(tmp);addpath(tmp);clean=onCleanup(@()rmpath(tmp));
csv=fullfile(tmp,'0.csv');fid=fopen(csv,'w');
fprintf(fid,'Variable,loop,gate,channel,total count,duration_ps,timestamp\n');
for l=1:4
    for g=1:2
        fprintf(fid,'0,%d,%d,1,1,10000,2000\n',l,g);
        fprintf(fid,'0,%d,%d,2,1,10000,5000\n',l,g);
        fprintf(fid,'0,%d,%d,3,0,10000,\n',l,g);
    end
end
fclose(fid);
file=fullfile(tmp,'1.h5');
mat=[repelem((1:4)',6),repmat(repelem([1;2],3),4,1),repmat([1;2;3],8,1),repmat([1;1;0],8,1)];
mat(:,5)=cumsum(mat(:,4))-mat(:,4);mat(:,6)=10000;
names=["loop","gate","channel","count","offset","duration_ps","timestamp_ps"];
for k=1:numel(names)
    if k==7,x=repmat([2000;5000],8,1);else,x=mat(:,k);end
    h5create(file,"/"+names(k),numel(x),'Datatype','int64');h5write(file,"/"+names(k),int64(x))
end
h5writeatt(file,'/','schema','spcm-tagger-1');h5writeatt(file,'/','Variable','1');h5writeatt(file,'/','complete',1)
D=photon_load(tmp);assert(numel(D)==2&&isequal(D(1).Rows,D(2).Rows))
o=photon_options();o.Pair=[1,2];o.DelayBin_ns=1;o.Limit_ns=10;o.Bin_us=.001;
o.Groups="A:1;B:2";A=photon_analyze(D,o);
assert(height(A.Summary)==12 && all(A.Summary.Mean(3:3:end)==0))
q=A.Correlation(1);assert(sum(q.Pairs)==4&&q.Pairs(q.Delay_ns==3)==4)
assert(abs(sum(q.Expected)-4)<1e-10)
o.ROI_us=[0 .004];B=photon_analyze(D,o);assert(all(B.Summary.Mean(2:3:end)==0))
o.ROI_us=[];o.Mask=table((1:4)',[1;0;0;1],'VariableNames',{'loop','mask'});
B=photon_analyze(D,o);assert(nnz(B.Audit.Keep)==4)
o.Mask=[];o.Frames=2;o.Rule="(F1=2 & F2=0) | F1=[0,2]";
T=table(repelem(["0";"1"],8),repmat((1:8)',2,1),repmat([1;0;0;0],4,1),repmat([1;0;0;1],4,1),...
    'VariableNames',{'var_value','local_index','ID0','ID2'});
writetable(T,fullfile(tmp,'occupancy.csv'));B=photon_analyze(D,o);assert(nnz(B.Audit.Keep)==4)
W=photon_workbench(tmp,'off');cleanup=onCleanup(@()delete(W.Figure));
W.Fields.Pair.String='1,2';W.apply();
for k=1:7,W.view(k,1);end
W.view(1,2);W.view(7,3);W.view(2,1);
n1=W.toWorkspace('PWTest');n2=W.toWorkspace('PWTest');assert(~strcmp(n1,n2))
name=W.code(fullfile(tmp,'pw_test_plot.m'));ax=pw_test_plot();
assert(isequal(ax.XLim,W.Axes.XLim));close(ancestor(ax,'figure'))
fprintf('PASS. Workspace: %s, %s, %s. Test files: %s\n',n1,n2,name,tmp)
end