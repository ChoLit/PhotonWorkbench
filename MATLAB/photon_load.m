function D=photon_load(path)
% One struct per experiment and variable. Offsets are zero-based.
path=char(path);
if isfolder(path)
    if isfolder(fullfile(path,'photondata')),path=fullfile(path,'photondata');end
    a=dir(path); names=string({a(~[a.isdir]).name});
    files=fullfile(path,names(endsWith(lower(names),[".csv",".h5",".hdf5"])));
else
    assert(isfile(path),'找不到文件 %s',path); files=string(path);
end
D=struct([]);
for f=files
    [ok,attr]=fileattrib(char(f));assert(ok,'读取路径失败'); f=attr.Name;
    [root,stem,ext]=fileparts(f);
    if strcmpi(ext,'.csv')
        fid=fopen(f,'rt','n','UTF-8');assert(fid>=0,'打开失败 %s',f)
        clean=onCleanup(@()fclose(fid)); head=fgetl(fid);clear clean
        if ~ischar(head),continue;end
        head=lower(strtrim(erase(string(head),char(65279))));
        base="variable,loop,gate,channel,total count,";
        if ~ismember(head,base+["timestamp","duration_ps,timestamp"]),continue;end
        width=contains(head,'duration_ps'); nc=6+width;
        opts=delimitedTextImportOptions('NumVariables',nc,'DataLines',[2 Inf],'Delimiter',',');
        opts.VariableTypes=[{'string'},repmat({'double'},1,nc-2),{'string'}];
        opts.ExtraColumnsRule='error'; opts.EmptyLineRule='skip';
        T=readtable(f,opts);assert(height(T)>0,'空文件 %s',f)
        v=unique(strtrim(T{:,1}));assert(isscalar(v),'每个文件只允许一个 Variable')
        m=T{:,2:nc-1}; n=m(:,4);check(n,0);
        off=cumsum(n)-n; dur=nan(size(n));if width,dur=m(:,5);end
        tags=zeros(sum(n),1,'int64'); text=T{:,nc};
        assert(all(ismissing(text(n==0)) | strlength(strtrim(text(n==0)))==0),'零计数行含时间戳')
        for i=find(n>0)'
            [x,num,err]=sscanf(char(text(i)),'%f');
            assert(num==n(i)&&isempty(err)&&all(x==fix(x)&x>=0&x<=flintmax),'%s 第 %d 行时间戳错误',f,i+1)
            tags(off(i)+(1:n(i)))=int64(x);
        end
        status="csv";
    else
        info=h5info(f);
        if ~ismember("schema",string({info.Attributes.Name})),continue;end
        if string(h5readatt(f,'/','schema'))~="spcm-tagger-1",continue;end
        assert(h5readatt(f,'/','complete')==1,'文件尚未正常关闭 %s',f)
        v=string(h5readatt(f,'/','Variable'));status="complete";
        if ismember("status",string({info.Attributes.Name})),status=string(h5readatt(f,'/','status'));end
        get=@(key) reshape(double(h5read(f,['/' key])),[],1);
        m=[get('loop'),get('gate'),get('channel')];n=get('count');off=get('offset');
        dur=nan(size(n));width=ismember("duration_ps",string({info.Datasets.Name}));if width,dur=get('duration_ps');end
        tags=reshape(h5read(f,'/timestamp_ps'),[],1);
        assert(isa(tags,'int64') && all(tags>=0),'时间戳必须为非负 int64')
    end
    assert(~ismissing(v)&&strlength(v)>0&&~isempty(n),'空 Variable 或无数据')
    check(n,0);check(m(:,1:3),1);assert(all(m(:,3)<=8),'CH 超过 8')
    assert(isequal(off,cumsum(n)-n)&&sum(n)==numel(tags),'计数和时间戳不一致')
    R=table(m(:,1),m(:,2),m(:,3),n,dur,off,'VariableNames',{'Loop','Gate','Channel','Count','Duration_ps','Offset'});
    R=sortrows(R,1:3);
    assert(size(unique(R{:,1:3},'rows'),1)==height(R),'重复的 Loop / Gate / CH')
    if width
        check(dur,1);same=all(diff(R{:,1:2})==0,2);
        assert(~any(same & diff(R.Duration_ps)~=0),'同一 Gate 内门宽不一致')
        for i=1:100000:numel(n)
            j=i:min(i+99999,numel(n));
            assert(all(tags(off(i)+1:off(j(end))+n(j(end)))<=repelem(dur(j),n(j))),'时间戳超出门宽')
        end
    end
    [parent,name,extName]=fileparts(root);if strcmpi(name,'photondata'),root=parent;[~,name,extName]=fileparts(root);end;name=[name extName];
    d=struct('Experiment',string(name),'Root',string(root),'File',string(f),'Variable',v,...
        'Rows',R,'Timestamp_ps',tags,'Status',status);
    if ~isempty(D)
        k=find([D.Variable]==v,1);
        if ~isempty(k)
            [~,s,e]=fileparts(D(k).File);
            assert(strcmp(s,stem)&&xor(strcmpi(e,'.csv'),strcmpi(ext,'.csv'))&&isequaln(D(k).Rows,R)&&isequal(D(k).Timestamp_ps,tags),'Variable %s 重复或数据冲突',v)
            if ~strcmpi(ext,'.csv'),D(k)=d;end
            continue
        end
    end
    D=[D,d]; %#ok<AGROW>
end
assert(~isempty(D),'未找到 PyTagger CSV / HDF5 文件')
values=[D.Variable];x=str2double(values);
if all(isfinite(x)),[~,idx]=sort(x);else,[~,idx]=sort(values);end
D=D(idx);
end
function check(x,minimum)
assert(all(isfinite(x(:)) & x(:)>=minimum & x(:)==fix(x(:)) & x(:)<=flintmax),'存在无效整数列')
end