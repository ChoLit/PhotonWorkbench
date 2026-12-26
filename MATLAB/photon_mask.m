function [keep,pending]=photon_mask(d,L,o,single)
% PyBSI occupancy grammar. Only explicit operators are accepted.
root=string(o.Camera);if strlength(root)==0,root=d.Root;end
frames=o.Frames;assert(isscalar(frames)&&frames>0&&frames==fix(frames),'Frames / Loop 无效')
cfg=struct();meta=fullfile(root,'experiment.json');
if isfile(meta),cfg=jsondecode(fileread(meta));end
if isfile(fullfile(root,'group.json')),cfg=jsondecode(fileread(fullfile(root,'group.json')));end
dir0=root;if isfolder(fullfile(root,'images')),dir0=fullfile(root,'images');end
list=dir(fullfile(dir0,'*','group.json'));found=false;
for i=1:numel(list)
    c=jsondecode(fileread(fullfile(list(i).folder,list(i).name)));
    if isfield(c,'var_value') && same(string(c.var_value),d.Variable)
        assert(~found,'同一变量有多个相机分组，请指定唯一分组目录')
        root=string(list(i).folder);cfg=c;found=true;
    end
end
if isfield(cfg,'cycle'),assert(double(cfg.cycle)==frames,'Frames / Loop 与相机 cycle 不符');end
if isfield(cfg,'var_value'),assert(same(string(cfg.var_value),d.Variable),'相机组 Variable 不匹配');end
path=fullfile(root,'occupancy.csv');assert(isfile(path),'缺少 %s',path)
opts=detectImportOptions(path,'VariableNamingRule','preserve');
if ismember('var_value',opts.VariableNames),opts=setvartype(opts,'var_value','string');end
T=readtable(path,opts);names=string(T.Properties.VariableNames);
if ismember("var_value",names)&&any(~ismissing(T.var_value))
    T=T(same(string(T.var_value),d.Variable),:);
elseif ismember("var_index",names)&&isfield(cfg,'variables')&&~found
    idx=double(T.var_index)+1;T=T(same(reshape(string(cfg.variables(idx)),[],1),d.Variable),:);
else
    assert(single||found||isfield(cfg,'var_value'),'无法确定相机 Variable')
end
idx=~cellfun('isempty',regexp(cellstr(names),'^ID\d+$','once'));
ids=str2double(extractAfter(names(idx),2));bits=double(T{:,idx});
assert(~isempty(ids)&&all(ismember(bits(:),[0 1])),'占据表需包含 ID 列，取值 0 或 1')
ix=T.local_index;assert(all(ix>0&ix==fix(ix))&&numel(unique(ix))==numel(ix),'相机帧编号错误或重复')
[seen,lookup]=ismember((L-1)*frames+(1:frames),ix);
bits=[zeros(1,numel(ids));bits];counts=reshape(sum(bits(lookup(:)+1,:),2),size(lookup));
s=replace(upper(regexprep(string(o.Rule),'\s','')),["AND","OR","，"],["&","|",","]);
tokens=regexp(char(s),'F\d+|TOTAL|>=|<=|!=|==|[=<>]|[()&|]|\[\d*(?:,\d+)*\]|\d+','match');
assert(strcmp(strjoin(tokens,''),s)&&numel(tokens)<=200,'Mask 语法错误')
pos=1;needed=false(1,frames);keep=expr();assert(pos>numel(tokens),'Mask 存在多余输入')
pending=~all(seen(:,needed),2);keep=keep & ~pending;
    function t=pop()
        assert(pos<=numel(tokens),'Mask 缺少条件');t=tokens{pos};pos=pos+1;
    end
    function a=expr()
        a=both();
        while pos<=numel(tokens)&&strcmp(tokens{pos},'|'),pop();b=both();a=a|b;end
    end
    function a=both()
        a=term();
        while pos<=numel(tokens)&&strcmp(tokens{pos},'&'),pop();b=term();a=a&b;end
    end
    function a=term()
        k=pop();
        if strcmp(k,'('),a=expr();assert(strcmp(pop(),')'),'缺少右括号');return;end
        op=pop();rhs=pop();
        if strcmp(k,'TOTAL')
            needed(:)=true;y=sum(counts,2);frame=0;
        else
            frame=str2double(k(2:end));assert(startsWith(k,'F')&&frame>=1&&frame<=frames,'帧号超界')
            needed(frame)=true;y=counts(:,frame);
        end
        if startsWith(rhs,'[')
            assert(frame>0&&ismember(string(op),["=","==","!="]),'位置条件需要 F1=[0,2]')
            want=[];if numel(rhs)>2,want=str2double(split(rhs(2:end-1),','));end
            assert(all(ismember(want,ids))&&numel(unique(want))==numel(want),'位置超界或重复')
            a=all(bits(lookup(:,frame)+1,:)==ismember(ids,want),2);
            if strcmp(op,'!='),a=~a;end
        else
            z=str2double(rhs);assert(isfinite(z),'Mask 需要数字')
            switch op
                case {'=','=='},a=y==z;
                case '!=',a=y~=z;
                case '<',a=y<z;
                case '>',a=y>z;
                case '<=',a=y<=z;
                case '>=',a=y>=z;
                otherwise,error('比较符错误')
            end
        end
    end
end
function b=same(x,y)
b=(x==y)|(str2double(x)==str2double(y));
end