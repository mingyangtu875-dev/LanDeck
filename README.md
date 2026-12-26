# LanDeck

<p align="center">
  <img src="web/icon.svg" width="92" height="92" alt="LanDeck Icon" />
</p>

<p align="center">
  <strong>Light, Quiet, Precise —— 把手机变成 Windows 电脑的精密无线触控板与硬件级控制中心</strong>
</p>

<p align="center">
  <a href="https://github.com/mingyangtu875-dev/LanDeck/releases/latest"><img src="https://img.shields.io/github/v/release/mingyangtu875-dev/LanDeck?color=2878E5&label=Release" alt="Latest Release" /></a>
  <img src="https://img.shields.io/badge/Platform-Windows%2010%2F11-1C1D22" alt="Platform Windows" />
  <img src="https://img.shields.io/badge/Mobile-iOS%20%2F%20Android%20PWA-24A148" alt="Mobile PWA" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-86868B" alt="MIT License" /></a>
</p>

---

**LanDeck** 是一款开源免费的局域网无线电脑控制工具（Python + FastAPI + WebSocket + Win32 原生控制 + PWA）。  
**无需安装手机端 App、无需数据线、无需云端服务器与公网流量**——Windows 端双击单文件 `.exe` 静默常驻系统托盘，手机扫码一次即可永久绑定，添加到主屏幕即成原生质感控制中心。

<p align="center">
  <img src="assets/preview-ui.jpg" width="100%" alt="LanDeck 极简界面预览：无线触控板、快捷操作与局域网文件传输" />
</p>

## ✨ 核心特性（v1.1.1）

| 模块 | 亮点说明 |
|---|---|
| **扫码一次 · 永久直连** | 独立 `state.json` 保存 4 位固定配对码与永久设备信任 Token；默认 **`mDNS (.local)` 优先**（路由器重启换 IP 依然秒连）；支持免 UAC 开机静默自启、已授权设备管理与连续 5 次错码 60 秒 `429` 防爆破冷却。 |
| **ProMotion 120Hz 无线触控板** | 专为 iPhone ProMotion 120Hz 优化的真实时间差（`dt`）三段速度曲线（微调精准 / 常规跟手 / 快速跨屏）与 120Hz 低延迟派发；支持轻点左键、双指右键/滚轮、右侧极细单指滚轮轨、隔空中文与语音打字（含 `Backspace` / `Enter` / `Esc`）。 |
| **极简主屏 + 32 项高频子页面** | 快捷页顶部保留 **0.5 秒秒触发防查寝老板键（静音+切桌面）** 与 **一键锁屏**；中部三大 iOS 右推子页面收纳 **12 个常用网站**（DeepSeek / 通义千问 / ChatGPT / 学习通 / 知网 / GitHub / Bilibili / 抖音 / 小红书 / 知乎 / YouTube / 百度网盘）、**10 款桌面应用**（微信 / QQ / WorkBuddy / 飞书 / Steam / 网易云音乐 / QQ 音乐 / VS Code / WPS / Edge）与 **10 项系统窗口效率操作**；底部收纳 **PPT 演示控制** 与 **透明穿透桌面弹幕** 抽屉。 |
| **本机真实图标 · 全离线零外链** | 后端通过 Win32 `SHGetFileInfoW` + Pillow 直接提取并缓存你电脑里已安装软件的真实官方透明图标（未安装则优雅降级为内置品牌矢量 SVG）；网站均采用离线品牌矢量标，全程零外部 CDN 依赖。 |
| **Light, Quiet, Precise 与 6 套动效** | 默认高对比浅色 + 完整深色主题、中英文双语全量覆盖；落点水波 + 240ms 确认态、完成微勾 `✓`、触控板双层精准涟漪、iOS 子页右推 + 卡片阶梯入场 + 边缘右滑返回、底栏滑行胶囊、弹簧抽屉背板微缩与灵动岛弹性提示。 |
| **原画快传 · 剪贴板 · 在线更新** | 手机与 Windows 剪贴板双向同步、照片与大文件局域网原画零压缩直传；支持一键精准放行 `8765` 防火墙端口（无需关闭 Windows 防火墙）与 GitHub Releases + 国内加速镜像自动回退在线一键更新。 |

---

## 🚀 快速开始

<p align="center">
  <img src="assets/quickstart-steps.jpg" width="100%" alt="LanDeck 三步上手：运行电脑端、首次扫码信任、添加到主屏幕" />
</p>

### 方式一：直接下载绿色单文件 `.exe`（推荐普通用户）

1. 前往 [**Releases 最新版本页**](https://github.com/mingyangtu875-dev/LanDeck/releases/latest) 下载 `LanDeck-v1.1.1.exe`（约 28 MB，免安装 Python）。
2. 双击运行，程序自动静默常驻 Windows 右下角系统托盘并打开配对页（`http://127.0.0.1:8765/pair`）。
3. 如首次使用手机扫不开，点击配对页 **「放行防火墙端口」** 精准放行 TCP `8765`（无需关闭系统防火墙）。
4. 确保手机与电脑连接同一 Wi-Fi，用手机相机扫描默认的 **`mDNS (.local)`** 二维码即可永久信任直连；推荐在浏览器中选择 **「添加到主屏幕」**（iOS 首次从主屏图标启动只需输入 1 次电脑托盘上的 4 位固定配对码，之后永久免输）。
5. 可在配对页开启 **「开机静默自启」**（写入 `HKCU\...\Run`，免管理员权限，移动 `.exe` 目录后自动校准路径）。

> **小提示**：极少数禁用 mDNS 组播的校园网/隔离 Wi-Fi，可在配对页顶部切至 **`IP`** 模式并选择真实 Wi-Fi 网卡 IP 扫码。

---

### 方式二：源码运行（开发者）

需要 Python 3.10+（已在 Windows 11 + Python 3.15 验证）：

```bash
git clone https://github.com/mingyangtu875-dev/LanDeck.git
cd LanDeck
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python run.py
```

运行自动化冒烟测试（验证健康检查、Token 配对、本机图标提取、静态 PWA 资源与 429 限流）：

```bash
python tests/test_smoke.py
```

### 自己重新打包单文件 `.exe`

```bash
pip install pyinstaller
python build_exe.py
```

构建脚本会自动调用 Pillow 生成深石墨精密触控 `.ico` 与 `180 / 192 / 512` PWA PNG 图标，输出位于 `dist/LanDeck-v1.1.1.exe`。可用以下命令校验打包产物：

```bash
python tests/test_smoke.py --exe
```

---

## 🔄 在线自动更新机制

- 电脑端右键系统托盘 **「检查在线更新」** 或在配对页 `/pair` 点击 **「检查更新」**，即可自动检测 GitHub 最新 Release。
- 无代理网络环境下，若 GitHub API 超时，[server/updater.py](server/updater.py) 会自动通过国内加速镜像拉取主分支 [version.json](version.json) 并加速下载新版 `.exe`，校验 Windows PE (`MZ`) 文件头后原地无缝替换并自动重启（保留你的 `config.json` 与 `state.json`）。

---

## ⚙️ 自定义按键与启动参数

- 首次运行 `.exe` 会在同级目录自动释放可编辑的 `config.json`（右键托盘 → **编辑按键配置**），支持自由增删网站 URL、快捷键组合或指定桌面应用的 `"path": "C:\\path\\to\\app.exe"`；旧版含 Emoji 的自定义按钮同样向后兼容。
- 固定配对码、已授权设备列表与自启开关独立保存在同级 `state.json` 中，不与 `config.json` 混杂。

常用命令行参数：

```bash
LanDeck-v1.1.1.exe --port 8765        # 指定端口
LanDeck-v1.1.1.exe --pin 1234         # 临时覆盖配对码（不修改 state.json）
LanDeck-v1.1.1.exe --no-pin           # 关闭配对码（仅限信任网络）
LanDeck-v1.1.1.exe --no-browser       # 启动时不自动打开配对页
LanDeck-v1.1.1.exe --no-danmaku       # 禁用桌面透明弹幕浮窗
LanDeck-v1.1.1.exe --no-tray          # 禁用托盘（命令行前台模式）
```

---

## 🗺️ 迭代路线图

- [x] **v1.0.0**：扫码直连、宏按键、无线触控板、隔空中文打字、剪贴板/快传、透明桌面弹幕、防火墙放行与在线更新
- [x] **v1.1.0**：免重复扫码（持久化 PIN + Token + `state.json` + mDNS + 免 UAC 自启 + 429 防爆破）、Light/Quiet/Precise 极简重构、中英双语、ProMotion 120Hz 触控板算法、深石墨精密硬件图标
- [x] **v1.1.1**：极致瘦身主屏 + 32 项高频子页面（网站/应用/系统）、本机真实 `.exe` 图标提取、6 套 Apple 物理动效
- [ ] **v1.2.0**：前台窗口感知自动切换面板、移动端可视化编辑与排序自定义按钮、多房间协作弹幕

## 📄 License

本项目基于 [MIT License](LICENSE) 开源。
