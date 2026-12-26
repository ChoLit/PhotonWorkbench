# Photon Workbench

**[中文使用说明 · 快速开始与界面图解](docs/USAGE.md)**

多通道光子分组统计、时间关联与原子条件筛选。Python 界面复用采集包的文件读取和统计模块。[MATLAB 版](MATLAB/README.md) 独立运行，无需安装 Python。

## 源码安装

将 [SPCM-TimeTagger](https://github.com/ChoLit/SPCM-TimeTagger) 与 [PhotonWorkbench](https://github.com/ChoLit/PhotonWorkbench) 克隆到同一父目录。使用独立 Python 3.13 环境，在父目录运行以下命令。两个仓库采用可编辑安装，修改源码后重启即可生效。

```powershell
python -m pip install -e "./SPCM-TimeTagger[gui]" -e "./PhotonWorkbench"
python -m spcm_tagger --self-test
```

建议从仓库外独立的空白工作目录启动，避免加载旧 config.ini。采集端和分析端配套版本均为 1.7.3。使用 PySide6，请与 PyQt6 程序分开安装。

启动分析界面用 `python -m photon_workbench`。

© Hao Lab @ GSCAEP。第三方组件权利归原作者所有。
