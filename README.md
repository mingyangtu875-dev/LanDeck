# LanDeck

<p align="center">
  <img src="web/icon.svg" width="88" height="88" alt="LanDeck Icon" />
</p>

<p align="center">
  <strong>把手机变成 Windows 电脑的无线触控板、快捷控制台、文件快传和桌面弹幕工具</strong>
</p>

<p align="center">
  <a href="https://github.com/mingyangtu875-dev/LanDeck/releases/latest"><img src="https://img.shields.io/github/v/release/mingyangtu875-dev/LanDeck?color=2878E5&label=Release" alt="Latest Release" /></a>
  <img src="https://img.shields.io/badge/Platform-Windows%2010%2F11-1C1D22" alt="Platform Windows" />
  <img src="https://img.shields.io/badge/Mobile-iOS%20%2F%20Android%20PWA-24A148" alt="Mobile PWA" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-86868B" alt="MIT License" /></a>
</p>

---

**LanDeck** 是一个开源免费的局域网控电脑工具。不用装手机 App，不用插线，也不用走云端服务器——电脑上双击打开单个程序，手机连上同一个 Wi-Fi 扫码就能用。

<p align="center">
  <img src="assets/preview-ui.jpg" width="100%" alt="LanDeck 界面预览" />
</p>

## ✨ 能做什么

- **触控板和打字**
  - 手机直接当鼠标用，针对 iPhone 的 120Hz 屏幕调过手感，滑起来很跟手。
  - 单指移动、轻点是左键、双指点是右键、双指滑动是滚轮。右边还有一条滚动条，单手刷网页很方便。
  - 点右上角的键盘图标，就能用手机打字或语音输入，文字直接出现在电脑光标处。

- **老板键和快捷启动**
  - 顶部固定放着“防查寝”键和锁屏键，点一下马上静音、切回桌面，或者锁屏。
  - 常用网站点开即达：Bilibili、DeepSeek、通义千问、ChatGPT、GitHub、学习通、知网、抖音、小红书、知乎、YouTube、百度网盘。
  - 自动识别电脑上装了哪些软件（微信、QQ、WorkBuddy、飞书、Steam、网易云音乐、QQ 音乐、VS Code、WPS、Edge），用原版图标显示，点一下就打开。
  - 截图、切窗口、任务管理器、资源管理器、全屏、保存、关标签页，也都有按钮。

- **PPT 翻页和桌面弹幕**
  - 答辩、汇报时手机就是翻页笔：上一页、下一页、从头放映、黑屏。
  - 还能往电脑屏幕上发彩色弹幕，从顶部飘过，不挡鼠标操作。

- **局域网传文件、同步剪贴板**
  - 手机里的照片和文件直接传到电脑，不压缩，也不耗公网流量。电脑 `uploads` 文件夹里的文件也能下载到手机。
  - 手机和电脑的剪贴板一键互传，复制个链接或一段话很方便。

- **省心**
  - 手机端可以添加到主屏幕，支持深色/浅色主题和中英文切换。
  - 电脑端就一个文件，免安装，安静地待在右下角托盘。支持开机自启、一键放行防火墙和检查更新。
---

## 🚀 快速开始

<p align="center">
  <img src="assets/quickstart-steps.jpg" width="100%" alt="LanDeck 三步上手" />
</p>

### 普通用户：直接下载运行

1. 打开 [**Releases 页面**](https://github.com/mingyangtu875-dev/LanDeck/releases/latest)，下载最新的 `LanDeck-v1.1.1.exe`。
2. 双击运行，程序会在右下角系统托盘运行，并自动打开配对网页。
3. 如果手机扫不开，点一下配对页里的 **放行防火墙端口**，不需要关闭系统防火墙。
4. 手机和电脑连同一个 Wi-Fi，扫码即可连接；建议顺手添加到手机主屏幕，下次点图标直接打开。

> 如果在部分校园网或隔离 Wi-Fi 下无法通过 `.local` 地址访问，在配对页顶部切到 `IP` 模式扫码即可。

### 开发者：源码运行与打包

环境要求 Python 3.10+：

```bash
git clone https://github.com/mingyangtu875-dev/LanDeck.git
cd LanDeck
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python run.py
```

运行冒烟测试：

```bash
python tests/test_smoke.py
```

重新打包单文件 `.exe`：

```bash
pip install pyinstaller
python build_exe.py
```

---

## ⚙️ 自定义与常用参数

- **自定义按键**：右键右下角托盘选择「编辑按键配置」，打开同级目录的 `config.json` 即可增删网站、快捷键或手动指定软件路径。
- **在线更新**：右键托盘点「检查在线更新」或在配对页点「检查更新」，支持国内镜像自动回退加速下载并原地替换重启。
- **常用启动参数**：

```bash
LanDeck-v1.1.1.exe --port 8765     # 修改端口
LanDeck-v1.1.1.exe --pin 1234      # 临时指定配对码
LanDeck-v1.1.1.exe --no-pin        # 关闭配对码验证
LanDeck-v1.1.1.exe --no-browser    # 启动时不自动打开网页
LanDeck-v1.1.1.exe --no-danmaku    # 关闭桌面弹幕功能
LanDeck-v1.1.1.exe --no-tray       # 前台命令行模式运行
```

## 📄 License

本项目基于 [MIT License](LICENSE) 开源。
