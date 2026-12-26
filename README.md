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

- **无线触控板 & 隔空打字**
  - 手机直接当电脑鼠标用，专门针对 iPhone 120Hz 高刷屏优化过滑动手感。
  - 支持单指移动、轻点左键、双指右键和滚轮，右侧带一条单指滚轮条，方便单手刷网页。
  - 点右上角键盘图标，可以直接在手机上打字或语音输入中文到电脑光标处。

- **老板键 & 高频快捷启动**
  - 顶部常驻防查寝老板键和一键锁屏，点一下立刻静音并切回桌面。
  - 常用网站直达：内置 Bilibili、DeepSeek、通义千问、ChatGPT、GitHub、学习通、知网、抖音、小红书、知乎、YouTube、百度网盘。
  - 桌面软件一键启动：自动识别你电脑上装的微信、QQ、WorkBuddy、飞书、Steam、网易云音乐、QQ 音乐、VS Code、WPS、Edge，直接提取显示软件原版图标。
  - 系统效率快捷键：截图、切窗口、任务管理器、资源管理器、全屏、保存、关闭标签页等。

- **PPT 翻页 & 桌面弹幕**
  - 答辩或汇报时，手机直接变成翻页笔，支持上一页、下一页、从头放映和黑屏暂停。
  - 可以给电脑屏幕发彩色弹幕，文字从顶部飘过，鼠标穿透不影响正常操作。

- **局域网快传 & 双向剪贴板**
  - 手机照片和文件原画直传电脑，不压缩、不走公网流量；也能直接把电脑 `uploads` 文件夹里的文件下回手机。
  - 手机和电脑剪贴板互相一键同步，复制链接或文字很方便。

- **省心好用**
  - 手机端支持添加到主屏幕，自带浅色/深色主题和中英文切换，全程纯离线运行。
  - 电脑端单文件绿色运行，静默常驻右下角托盘，支持开机自启、一键放行防火墙和在线检查更新。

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
