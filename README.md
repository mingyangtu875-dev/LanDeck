<p align="center">
  <img src="web/icon.svg" width="96" height="96" alt="LanDeck" />
</p>

<h1 align="center">LanDeck</h1>

<p align="center">
  <strong>躺在床上，用手机把 Windows 电脑“遥控”起来。</strong><br/>
  无线触控板 · 遥控器 · 原画快传 · 桌面弹幕 —— 电脑一个 exe，手机一个浏览器。
</p>

<p align="center">
  <a href="https://github.com/mingyangtu875-dev/LanDeck/releases/latest"><img src="https://img.shields.io/github/v/release/mingyangtu875-dev/LanDeck?color=2878E5&label=Release" alt="Latest Release" /></a>
  <img src="https://img.shields.io/badge/Platform-Windows%2010%2F11-1C1D22" alt="Windows" />
  <img src="https://img.shields.io/badge/Mobile-iOS%20%2F%20Android%20PWA-24A148" alt="PWA" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-86868B" alt="MIT" /></a>
</p>

<p align="center">
  <b>简体中文</b> · <a href="#english">English</a>
</p>

<p align="center">
  <img src="assets/preview-ui.jpg" width="100%" alt="LanDeck 界面预览" />
</p>

---

## 这玩意儿是干嘛的？

电脑上双击一个 `.exe`，手机扫个码，**手机就变成了电脑的触控板、遥控器和传文件工具**。

- 📵 手机**不用装 App**，浏览器直接用
- 🙅 **不用注册账号**，不走云端服务器
- 📡 **纯局域网直连**，数据不出你家 / 宿舍的 Wi-Fi
- 💸 **完全免费、MIT 开源**
- 📦 电脑端**免安装**，单文件，安静地缩在右下角托盘

---

## 你大概会在这些时候想起它

| 场景 | LanDeck 怎么救你 |
| --- | --- |
| 🛏️ **冬天赖在被窝，电脑在桌上** | 手机当触控板，调音量、切歌、暂停，不用下床。还能直接用手机语音 / 中文输入往电脑里打字。 |
| 🫣 **宿舍 / 工位，有人来了** | 顶部固定「防查寝老板键」，一键切走；也有一键锁屏。 |
| 🖼️ **传图不想被微信压糊** | 局域网原画快传，手机→电脑、电脑→手机都行；还有双向通用剪贴板。 |
| 🎤 **答辩 / 讲课没有翻页笔** | 内置 PPT 遥控：上一页、下一页、开始放映、黑屏暂停。 |
| ⚡ **总是重复点同样几个东西** | 30+ 常用网站、桌面软件和系统快捷键分类收好，点一下，电脑直接打开。 |
| 🎉 **宿舍整活** | 手机往电脑屏幕发**透明弹幕**，鼠标可穿透——你打游戏、写代码、看剧，它飘过去，不影响操作。 |

---

## ✨ 功能一览

### 🏝️ 活体电脑灵动岛（v1.2.0）
- **全局媒体直读（SMTC）**：不管网易云、QQ 音乐、Spotify 还是 B 站，后台播放也能在手机灵动岛显示真实专辑封面、歌名、进度条和切歌键
- **麦克风占用提醒**：电脑开麦自动亮起橙色呼吸点，点开大岛一键闭麦
- **高速下载网速岛**：下载速度 ≥ 1 MB/s 自动弹出实时网速卫星岛，下完自动收回
- **剪贴板自动接力**：电脑按 `Ctrl+C`，手机灵动岛自动弹出预览，一键复制到手机（仅主人可见）
- **定时关机倒计时 & 实验性通知穿透**：实时显示倒计时并支持随时取消；电脑配对页可按需开启系统通知穿透

### 🖱️ 触控板 & 打字
- 单指移动、轻点左键、双指点按右键、双指平滑滚动（支持自然/传统方向切换）
- 支持双击按住拖拽与长按左键拖拽，断线自动释放按键防卡死；可选「按键置顶（鼠标模式）」
- 针对 **iPhone 120Hz 高刷屏**调过手感，跟手
- 右侧自带**单指滚轮条**，单手刷网页也顺
- 点键盘图标，用手机**语音 / 中文输入**，字直接出现在电脑光标处

### 🔊 真·音量 / 亮度 & 电源管理
- **精确音量与屏幕亮度**：接入 Windows 底层音频与亮度接口，无级滑条实时调节（台式机不支持亮度时自动隐藏）
- **电源管理（仅主人可用）**：一键息屏 / 亮屏唤醒 / 锁屏即时生效；支持 15 / 30 / 60 分钟定时关机；睡眠 / 重启 / 立即关机强制二次确认防误触

### 🚀 一键直达
- 按分类整理的 30+ 个入口：B站、学习通、DeepSeek、通义千问、GitHub、微信、QQ、Steam、WorkBuddy……
- 系统效率键：截图、任务管理器等，点一下就触发
- 防查寝老板键、一键锁屏

### 📊 PPT 遥控
上一页 / 下一页 / 开始放映 / 黑屏暂停。

### 📁 快传 & 剪贴板
- 手机 ⇄ 电脑原画互传，默认直存 `Downloads\LanDeck`，电脑托盘提醒并支持一键高亮定位文件
- 手机和电脑的剪贴板双向自动同步

### 💬 桌面弹幕 & 宿舍安全
- 手机发送彩色透明弹幕从电脑屏幕飘过，鼠标穿透，不挡你干活
- **访客模式**：给室友扫访客二维码，只能发弹幕和快传，后端强制拦截鼠标/键盘/剪贴板/电源操作
- **校园网安全**：支持新设备连接需电脑弹窗确认、一键踢出全部设备并重置密钥、最近 20 条连接审计日志

### 🎨 好看，且不折腾
- 苹果极简风，浅色 / 深色，中文 / English 一键切换
- 配对一次，**以后不用重新扫码**；电脑更新小版本后，主屏图标**自动无感热刷新**
- 支持 `.local` 局域网域名与 **Tailscale / ZeroTier 穿透组网**自动识别，打破校园网隔离，免开热点满速直连
- 可添加到手机主屏幕，用起来就像原生 App
- 内置 GitHub Releases 在线更新，并做了国内镜像加速

---

## 🚀 10 秒上手

<p align="center">
  <img src="assets/quickstart-steps.jpg" width="100%" alt="三步上手" />
</p>

1. 到 [**Releases**](https://github.com/mingyangtu875-dev/LanDeck/releases/latest) 下载 `LanDeck-v1.2.0.exe`
2. 双击运行。它会缩到右下角托盘，并自动打开配对页
3. 手机连**同一个 Wi-Fi**（或同个 Tailscale / ZeroTier 虚拟组网），扫码，搞定
4. 顺手「添加到主屏幕」，下次点图标就能用，以后版本更新也会自动刷新界面

**扫不开？** 点配对页里的 **「放行防火墙」**。它只放行 `8765` 端口，**不需要关掉整个 Windows 防火墙**。

> 在部分校园网 / 隔离 Wi-Fi 下 `.local` 域名可能解析不了：在配对页顶部切到 **IP 模式**，或使用 **Tailscale / ZeroTier 穿透组网** 再扫码即可。
> 电脑有多张网卡？配对页里可以切换。也支持开机静默自启。

---

## ⚙️ 进阶

- **自定义按键**：右键托盘 →「编辑按键配置」，打开同级目录的 `config.json`，增删网站、快捷键，或手动指定软件路径
- **检查更新**：右键托盘「检查在线更新」，或在配对页点「检查更新」
- **启动参数**：

```bash
LanDeck-v1.2.0.exe --port 8765     # 修改端口
LanDeck-v1.2.0.exe --pin 1234      # 临时指定配对码
LanDeck-v1.2.0.exe --no-pin        # 关闭配对码验证
LanDeck-v1.2.0.exe --no-browser    # 启动时不自动打开网页
LanDeck-v1.2.0.exe --no-danmaku    # 关闭桌面弹幕
LanDeck-v1.2.0.exe --no-tray       # 前台命令行模式运行
```

## 🧑‍💻 从源码运行

需要 Python 3.10+：

```bash
git clone https://github.com/mingyangtu875-dev/LanDeck.git
cd LanDeck
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python run.py
```

```bash
python tests/test_smoke.py         # 冒烟测试
pip install pyinstaller
python build_exe.py                # 打包单文件 exe
```

## 🔒 关于隐私与安全

LanDeck 只在你的局域网内工作，没有云端服务器，不需要账号。默认通过配对码验证设备；请只在你信任的网络里使用，公共 Wi-Fi 下建议保持配对码开启。

## 🗺️ Roadmap（计划中，**尚未实现**）

- [ ] 窗口感知：根据当前前台软件自动切换面板
- [ ] 网页端拖拽自定义按钮
- [ ] 宿舍多人联机：多人弹幕 / 点歌队列

想要别的功能？欢迎开 [Issue](https://github.com/mingyangtu875-dev/LanDeck/issues) 聊聊。

## 🤝 贡献者

- [@mingyangtu875-dev](https://github.com/mingyangtu875-dev) — 项目作者与核心维护
- **Google Gemini** — 产品架构、UI/UX 设计与全栈协作开发

## ⭐ 觉得有用？

如果 LanDeck 帮你少下了一次床、少被查寝一次，点个 **Star** 就是对我们最大的鼓励，也能让更多宿舍的人找到它。

## 📄 License

[MIT](LICENSE)

---

<a id="english"></a>

## English

**LanDeck turns your phone into a wireless touchpad, remote and file-drop for your Windows PC.**

Run one portable `.exe` on the PC, scan the QR code with your phone's browser, done. **No app to install on the phone, no account, no cloud — LAN-only, free and open source (MIT).**

**What's in v1.2.0**
- **Living Dynamic Island**: Windows SMTC album art, track info, progress & playback controls; WASAPI mic-active orange dot with one-tap mute; auto-expanding download speed satellite (≥ 1 MB/s); zero-lock PC clipboard handoff; experimental PC notification mirror
- **True Volume / Brightness & Power Control**: real-time WASAPI volume slider & conditional WMI screen brightness slider; instant display off / wake / lock, 15/30/60 min scheduled shutdown with live island countdown, and confirm-guarded sleep / restart / shutdown (owner-only)
- **Touchpad & Typing**: tap / two-finger right-click / smooth scroll (natural & traditional), hold-and-drag with disconnect auto-release, optional top mouse-button mode, right-edge scroll strip, tuned for 120Hz iPhones, phone voice & IME typing
- **Campus Security & Guest Mode**: Guest QR (Danmaku & file transfer only, strict 403 block on controls), optional 30s PC approval dialog, one-click kick-all & key reset, 20-entry audit log
- **Campus Wi-Fi Bypass**: auto-detects Tailscale (`100.64.0.0/10`) and ZeroTier mesh VPN interfaces on `/pair`
- **Seamless PWA**: pair once and stay paired, `.local` hostname support, automatic frontend hot-reload on updates without reinstalling the home-screen icon
- **Shortcuts, PPT, Files & Danmaku**: 30+ launchers, boss key, PPT remote, direct `Downloads\LanDeck` transfer with Explorer reveal, click-through transparent desktop danmaku

**Quick start:** download `LanDeck-v1.2.0.exe` from [Releases](https://github.com/mingyangtu875-dev/LanDeck/releases/latest), run it, scan the QR code on the same Wi-Fi (or Tailscale / ZeroTier). If it won't connect, hit "Allow firewall" on the pairing page.

**Contributors:** [@mingyangtu875-dev](https://github.com/mingyangtu875-dev) & **Google Gemini**.

If it saves you a trip out of bed, a ⭐ would mean a lot.
