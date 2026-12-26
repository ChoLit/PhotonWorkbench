# Photon Workbench · MATLAB 1.0

在 MATLAB R2023a 验证。解压后将 MATLAB 当前文件夹切换到本目录，输入 `photon_workbench`。也可以双击 Start_PhotonWorkbench.cmd 打开新的 MATLAB 桌面。希望导入已经打开的 MATLAB 工作区时，请直接在该会话启动。无需 Python、仪器驱动或相机连接。

## 载入与筛选

- 点击「打开实验」选 PyBSI 实验根目录或 photondata 文件夹，也可打开单个 PyTagger CSV、.h5、.hdf5。只读离线数据，HDF5 须已正常关闭。重复打开同一路径会刷新。左栏按 Ctrl 多选实验进行叠加。重新读取后请核对筛选范围。
- 点击 VarList… 可载入每行一个变量的 TXT，支持 # 注释。旁边输入框留空按数值排序，可填 `2,0,1` 指定顺序。信号 CH 留空使用全部物理通道，也可填 `1,3`。Gates / Loop 自动取每个文件中的最大 Gate 编号。若开头一轮就中止，请填写实验原本的门数。仅完整 Loop 进入分析，未通过筛选的变量不补零。
- 分组示例 `Signal:1-10;Ref:11-20;Dark:21-30`。ROI 输入 `5,20` 表示相对开门的 [5,20) μs。旧文件没有门宽时，整门计数率显示 NaN。填写已知门宽或确认每个门都覆盖所选 ROI 后可以分析曝光和关联。
- SEM 取 Loop 时按独立 Loop 计算，取 Gate 时按独立 Gate 计算。计数率为光子总数除以总曝光时间。只有一个样本时 SEM 在表中为 NaN，图中不画误差范围。轨迹按每门平均光子数或有效曝光计数率显示。
- g² 通道输入 `1,2`，延迟参数 `10,500` 表示 10 ns 分箱，范围 ±500 ns。只在同一实验、变量、Loop、Gate 内配对，正延迟表示 CH2 晚于 CH1。归一化按门宽计算每个延迟区间的有效重叠，缺少有效曝光或任一通道无光子时为 NaN。光子很多时计算较慢，可清空通道对跳过。
- 选择叠加、瀑布或 3D 对比轨迹、直方图和 g²。热图每行一个实验、变量、组和通道组合。点击「应用设置」更新，顶栏可导出 PNG、PDF 或统计 CSV。离线读取会把所选数据装入内存，超大实验可单独打开一个变量文件。

## Mask

相机数据默认查找实验目录的 occupancy.csv 或 images 下按 group.json 匹配的组。也可选择单独的相机目录。需要 local_index 及 ID0、ID1 等二值列。帧编号从 1 开始，位置按文件列名。按相机实际 cycle 填写帧 / Loop，确认两台设备从同一 Loop 同步采集。缺失所需帧的 Loop 记为等待匹配。多实验对照使用各自的相机目录。

- `F1=2 & F2=1` 选择第一帧两个、第二帧一个原子。
- `F1=[0,2] | F2=[]` 选择第一帧仅 ID0 和 ID2 有原子，或第二帧为空。
- `TOTAL>=2` 统计各帧占据数之和，同一原子在不同帧会多次计入。
- 「Loop Mask」可导入 Python 版的 `loop,mask` 或 `Variable,loop,mask`，要求覆盖所分析的 Loop。0 排除，1 保留。外部 Mask 与相机条件取交集。点击重置清除。

## 工作区与绘图函数

点击「工作区」得到 PW。已有同名变量自动取 PW_1 等名称。PW.Data 为选中变量的原始数据，PW.Audit 记录各 Loop 是否通过，PW.Summary 为统计表，PW.Series 含分组后的计数、轨迹和直方图，PW.Correlation 包含延迟、符合数、期望值和归一化 g²，PW.Settings 与 PW.Plot 保存本次参数及图形数据。

```matlab
disp(PW.Summary)
r = PW.Data(1).Rows(1,:);
t_ps = PW.Data(1).Timestamp_ps(r.Offset + (1:r.Count));
plot(PW.Series(1).Time_us,PW.Series(1).Trace)
```

「生成绘图代码」选择有效函数名，例如 my_scan.m，保存后自动打开编辑器。将 my_scan.m 和 my_scan_data.mat 一起复制到任意目录即可复现，无需原始文件或工作台。可直接改函数中的颜色、线宽和标注。PWPlot.Curves 存放横纵坐标及适用的误差。导出快照保留当前缩放和视角，不包含后期手工添加的图形批注。

```matlab
my_scan()
Q = PWPlot;
Q.Curves(1).Y = 2*Q.Curves(1).Y;
Q = rmfield(Q,'Limits');
my_scan(Q)
```

## 自动化

```matlab
W = photon_workbench('D:\Data\experiment');
W.Fields.Channels.String = '1,2';
W.apply();
W.view(2,1);
name = W.toWorkspace();
W.code('my_scan.m');

D = photon_load('D:\Data\experiment');
o = photon_options();
o.Groups = "A:1-10;B:11-20";
A = photon_analyze(D,o);
P = photon_plotdata(A,"Time trace","Overlay");
photon_draw(P);
```

运行 `pw_verify` 执行模拟回归测试，会生成临时文件和命名安全的工作区测试变量。