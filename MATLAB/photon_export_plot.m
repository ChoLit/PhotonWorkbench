function variable=photon_export_plot(P,file)
% Standalone .m + .mat, no Photon Workbench dependencies.
[folder,name,ext]=fileparts(char(file));
assert(isvarname(name)&&(isempty(ext)||strcmpi(ext,'.m')),'文件名须为有效 MATLAB 函数名')
if isempty(folder),folder=pwd;end
script=fullfile(folder,[name '.m']);mat=fullfile(folder,[name '_data.mat']);
assert(~isfile(script)&&~isfile(mat),'文件已存在，请换一个名称')
code=fileread(fullfile(fileparts(mfilename('fullpath')),'photon_draw.m'));
header=sprintf(['function ax=%s(P,ax)\n%% %s() loads the saved snapshot. Or use %s(PWPlot).\n' ...
 'if nargin<1 || isempty(P)\n    data=load(fullfile(fileparts(mfilename(''fullpath'')),''%s_data.mat''),''P''); P=data.P;\nend\n' ...
 '%% Remove the following field to use automatic axis limits after editing.\n%% P=rmfield(P,''Limits'');'],name,name,name,name);
code=strrep(code,'function ax=photon_draw(P,ax)',header);
tmp=[tempname(folder) '.m'];tmpmat=[tempname(folder) '.mat'];
clean=onCleanup(@()discard(tmp,tmpmat));
save(tmpmat,'P','-v7.3')
fid=fopen(tmp,'w','n','UTF-8');assert(fid>=0,'无法写入绘图文件')
closer=onCleanup(@()fclose(fid));fprintf(fid,'%s',code);clear closer
movefile(tmpmat,mat);movefile(tmp,script);
variable=photon_publish(P,'PWPlot');
end
function discard(varargin)
for i=1:nargin
    if isfile(varargin{i}),delete(varargin{i});end
end
end