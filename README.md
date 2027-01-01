# Mansui Pet · 满穗桌宠

启动后，满穗会在桌面上眨眼，跟着鼠标转头。单击让她挥手，双击让她轻轻跳一下。播放器支持 **9 种动作、16 个注视方向和 50%–300% 缩放**，可离线运行。

<p align="center">
  <img src="mansui/portrait.png" width="285" alt="满穗同人立绘，黑发白花，雾蓝襦裙">
</p>

<p align="center">
  <img src="mansui/actions.gif" width="192" height="208" alt="满穗挥手、小跑、跳跃、读书等九种动作">
  <img src="mansui/gaze.gif" width="192" height="208" alt="满穗顺时针转头的十六方向预览">
</p>

<p align="center">
  <a href="mansui/portrait.png">高清立绘</a> · <a href="mansui/spritesheet.png">透明图集</a> · <a href="mansui/README.md">美术素材说明</a>
</p>

这是《饿殍：明末千里行》的非官方同人项目。运行时默认加载仓库内的加大版满穗图集，无需另行下载素材或登录。也可以从右键菜单载入自己的图集。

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
| 右键 | Codex 任务与会话、选动作、切换视线跟随、调整大小、载入本地图集、退出 |

只想调大满穗时，运行 `python pet.py --scale 1.5`。也可以同时指定自己的图集和初始大小。

```bash
python pet.py "assets/my-pet.png" --scale 1.5
```

## 悬浮工具条与任务气泡

检测到 Codex 后，满穗脚下会出现一条深色工具条。展开时显示最近两个本地会话的状态、标题和文字片段，有任务进行时约每 6 秒更新，其他时候约每 15 秒更新。工具条随角色移动，靠近屏幕边缘时会自动调整位置。

- **点气泡**即可在原地回复该会话。「打开 ↗」可跳回桌面客户端。
- **笔形键**打开快捷输入框。点标题切换收件会话，按 Esc 返回，草稿按会话分别保留。
- **波形键**刷新最近任务。**箭头键**收起或展开气泡，收起后停止自动查询。
- 如果想隐藏会话内容，右键取消勾选「悬浮工具条与任务气泡」。显示和收起状态在重启后保留。

### 完整会话列表

右键满穗，选择 **Codex 任务与会话**。首次打开会按最近的会话活动时间列出当前账号的本地会话。可按标题搜索、加载更多，或点击「查询 / 刷新」重新读取。选中一行可查看最新一轮文字摘要和队列数量。蓝色时钟表示进行中，绿色对勾表示已完成或已收到回复。若历史记录落后于桌面端，桌宠会标明「你问」并显示最近的提问。「已回复」表示检测到了新的回复记录，正文可能尚未同步。「未同步」表示当前记录不足以判定结果，请打开原会话查看。

输入文字后，点击 **发送到队列**。回车只换行。草稿按会话分别保存在内存中，退出桌宠后清除。收到入队回执表示 Codex 已接收消息，空闲会话可能需要点击「打开原会话」再继续。如果无法确认发送结果，请先查看原会话，避免重复发送。

该功能需要本机已登录且支持这些实验性接口的 Codex CLI。优先使用 macOS 桌面客户端附带的版本，其次使用 PATH 中的 `codex`。展开气泡或操作面板时，程序会调用本地 `app-server --stdio`，当接口返回的历史不完整时，桌宠还会以只读方式查询当前会话对应的本地桌面活动、回复记录和最近提问。这些数据的格式可能随客户端版本变化。桌宠不保存会话副本到磁盘。发送的文字由 Codex 按所选会话的设置处理。普通桌宠功能不依赖 Codex。

## 制作与检查图集

工具可以单独使用，只需要安装 Pillow。以下命令从零生成[原创小兔示例](docs/demo.gif)、检查布局并导出 GIF。输出路径必须是新文件。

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

本仓库的原创程序和小兔示例采用 [MIT 许可证](LICENSE)。**满穗同人美术及其预览不适用 MIT 许可证**，详见[美术素材说明](mansui/README.md)。PySide6 和 Pillow 适用各自的许可。本项目为非官方同人工具，与游戏开发方和 OpenAI 无隶属关系。游戏角色和第三方美术的权利归相应权利人所有，仓库许可不授予这些内容的使用权。
