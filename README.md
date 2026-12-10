# 明日之后 · 赏金远航垂钓助手

适用于《明日之后》官方 Windows PC 客户端的赏金远航钓位。助手读取游戏画面，从角色上方的蓝色感叹号判断提竿时机，并根据金圈与白鱼的位置按住或松开左键。

**账号风险**　本工具使用 Python 模拟键鼠操作，未修改游戏包体。自动操作仍有封号风险，请自行判断是否使用。

## 2026-12-10 更新 · v0.1.1

- 新增「遮挡辅助（试验）」，每次启动默认关闭。勾选后，轻量 YOLO 模型配合鱼头轮廓识别，在鱼获横幅盖住搏鱼条时继续定位金圈和白鱼。
- 只看得清金圈时，助手会尽量稳在最近的可靠位置。白鱼重新露出后继续跟随，金圈卡在最左侧时会尝试重新按住左键。
- 改进横幅旁三个蓝色感叹号的识别。连续出现鱼获横幅时，会检查搏鱼条端点，减少中途误抛。

## 下载和开始

1. 打开本仓库的 **Releases**，在最新版本的 **Assets** 下下载 `LifeAfter-Voyage-Angler-Windows-x64.zip`。
2. 将 ZIP 全部解压，右键「赏金远航垂钓助手.exe」，选择「以管理员身份运行」。压缩包自带运行环境、模型和中文使用说明。
3. 关闭启动公告，回到游戏钓位，按一次**空格**开始，再按一次停止。在控制台也可以用按钮启停。

建议单人选择「满舱船长」。组队时，第 5 至第 7 站的多人技能动画可能遮住识别区域，建议这几站手动钓鱼。站间请自行选技能和补给，回到钓位再开始。[完整使用说明](src/使用说明.txt)

## 助手能做什么

| 时机 | 助手动作 |
| --- | --- |
| 抛竿后出现 1、2 或 3 个蓝色感叹号 | 结束连点，轻点一次左键提竿 |
| 搏鱼条出现 | 追踪白鱼与金圈，按住向右，松开向左 |
| 搏鱼条消失或低级鱼直接入篓 | 连点左键接下一竿 |
| 鱼王动画出现 | 点击右上角「跳过动画」，按钮消失且点击已满 3 秒后接竿 |
| 黄色专注度达到设定格数 | 自动按 Q，可选至少 3 格或 4 格 |

窗口化游戏可用。控制台提供小窗置顶、主窗口置顶和不置顶三种模式。切到其他软件时会等待，回到游戏继续。

## 从源码运行

在 Windows x64 上安装带 Tk 的 Python 3.12，在仓库根目录打开 PowerShell。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r src/requirements.txt
.\.venv\Scripts\python src/app.py
```

使用相同环境可以构建单文件程序。生成的文件位于 `dist/VoyageAngler.exe`。

```powershell
.\.venv\Scripts\python -m pip install PyInstaller==6.22.3
.\.venv\Scripts\python -m PyInstaller --noconfirm VoyageAngler.spec
.\dist\VoyageAngler.exe --self-test
.\.venv\Scripts\python package_release.py
```

最后一条命令把程序和中文 TXT 打进 `dist/LifeAfter-Voyage-Angler-Windows-x64.zip`，可作为新版本的 Release 附件。[发布流程](RELEASING.md)

## 反馈问题

请在 Issues 中写明版本、站数、窗口分辨率和小窗显示的状态。例如「第 5 站出现三个感叹号，小窗仍显示等待咬钩」。截图或短录屏可以遮去角色名和账号信息。
