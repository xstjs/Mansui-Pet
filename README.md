# Mansui Pet · 满穗桌宠

用一张透明精灵图，在桌面上养一只会眨眼、跟着鼠标转头、还能捧书读的小伙伴。支持 **9 种动作、16 个注视方向、50%–300% 缩放**。加载图片和播放动画都在本地完成，无需登录。

<p align="center">
  <img src="docs/demo.gif" width="192" height="208" alt="原创小兔示例，展示眨眼、跑动、挥手、跳跃和转头等动作">
  <br>
  <sub>仓库自带的原创小兔，由 demo.py 绘制</sub>
</p>

本项目源自《饿殍：明末千里行》满穗同人桌宠的制作过程。公开版提供独立播放器和图集工具，**不含满穗角色图包、参考图或原游戏资源**。有相应授权的图集可从右键菜单载入。

## 快速运行

使用 Python 3.11 或 3.12，在终端中执行以下命令。

```bash
git clone https://github.com/xstjs/Mansui-Pet.git
cd Mansui-Pet
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python pet.py
```

Windows PowerShell 用户可以在项目目录执行以下命令。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe pet.py
```

已在 macOS 上通过 Qt 离屏测试。Windows 和 Linux 的原生窗口行为尚未实机验证，置顶与透明效果会受桌面环境影响。

## 操作

| 操作 | 效果 |
| --- | --- |
| 单击 / 双击 | 挥手 / 跳跃 |
| 按住左键拖动 | 移动桌宠，按拖动方向播放跑动 |
| 移动鼠标 | 空闲时跟随视线，停下约一秒后恢复待机 |
| 滚轮 | 调整大小，脚底位置尽量保持不动 |
| 右键 | 选动作、切换视线跟随、调整大小、载入本地图集、退出 |

直接指定图集和初始大小也可以。下面的路径需要换成自己的文件。

```bash
python pet.py "assets/my-pet.png" --scale 1.5
```

## 制作与检查图集

工具可以单独使用，只需要安装 Pillow。以下命令从零生成示例图集、检查布局并导出 GIF。输出路径必须是新文件。

```bash
python atlas.py demo assets/bunny.png
python atlas.py check assets/bunny.png
python atlas.py preview assets/bunny.png assets/preview.gif
python pet.py assets/bunny.png
```

要从逐帧 PNG 拼出图集，可执行 `python atlas.py pack frames assets/pet.png`。在 `frames/` 下按表格中的目录名放置图片，每个目录从 `00.png` 开始连续编号。单帧为 **192 × 208** 像素，画布透明，全身留在画框内。各帧保持人物比例和站立基线，跳跃时给头顶预留空间。

| 行号（从 0 开始） | 目录 | 用途 | 帧数 |
| --- | --- | --- | --- |
| 0 | idle | 待机 | 6 |
| 1 / 2 | right / left | 右跑 / 左跑 | 各 8 |
| 3 | wave | 挥手 | 4 |
| 4 | jump | 跳跃 | 5 |
| 5 | sad | 失落 | 8 |
| 6 | wait | 等待 | 6 |
| 7 | read | 工作或读书 | 6 |
| 8 | review | 检查或思考 | 6 |
| 9 / 10 | gaze | 从正上方顺时针，每 22.5° 一帧 | 共 16 |

成品为 **1536 × 2288** 的单张透明 PNG 或 WebP，8 列 11 行。拼图时会把待机首帧复制到第 0 行第 6 列供静止显示。读取时允许这个位置留空，其余未使用格必须全透明。检查器会提示空帧、越界风险和多余像素，动作方向和连贯性请结合 GIF 确认。

## 测试

```bash
python -m unittest discover -s tests -v
```

可通过环境变量 `MANSUI_TEST_SHEET` 指定自己的图集来运行播放器测试。请勿提交未经许可的图包、个人配置或本地路径。

## 授权

本仓库的原创程序和小兔示例采用 [MIT 许可证](LICENSE)。PySide6 和 Pillow 适用各自的许可。本项目为非官方同人工具，与游戏开发方和 OpenAI 无隶属关系。游戏角色和第三方美术的权利归相应权利人所有，仓库许可不授予这些内容的使用权。
