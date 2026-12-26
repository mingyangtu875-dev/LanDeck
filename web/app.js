// ============================================================================
// LanDeck v1.1.1 Mobile PWA Controller
// - Minimalist 4-Tab Architecture + iOS Right-Push Subpages (32 high-freq items)
// - Real Native Windows .exe Icons (/api/app-icon) + Offline Brand SVGs (Zero CDN)
// - 6 Apple Physical Motions (Ripple+Tapped, ✓ Badge, Dual-Ring Trackpad, Subpage Push,
//   Sliding Nav Pill, Spring Sheet + Scale-Back + Dynamic Island Toast)
// - iPhone ProMotion 120Hz True-dt Trackpad Engine + Zero-Rescan Token Auth
// ============================================================================

const DEFAULT_SENSITIVITY = 2.2;  // 针对 ProMotion 120Hz 曲线校准后的默认指针灵敏度
const DEFAULT_SCROLL_SPEED = 1.2; // 默认滚轮速度倍率

// 全局响应式运行时状态（持久化偏好存 localStorage，连接态随 WebSocket 实时更新）
const state = {
  token: "",                      // 永久设备信任 Token（存 localStorage.landeck_token）
  legacyPin: "",                  // 兼容旧版遗留 PIN（启动时自动静默升级为永久 Token）
  authMode: "none",               // 当前认证模式：token / pin / open / none
  deviceId: null,                 // 本机在服务端 state.json 中的设备 ID
  hostname: "Windows",            // 电脑主机名
  mdnsHost: "",                   // mDNS 地址（如 Tutu.local）
  activeWindow: "",               // 电脑当前前台窗口标题（由 WS 每 1.5s 增量推送）
  version: "1.1.1",               // 服务端版本号
  trustedCount: 0,                // 已授权设备总数
  danmakuAvailable: true,         // 电脑端是否启用透明弹幕窗口
  categories: [],                 // 从 /api/config 拉取的按钮分组数据
  ws: null,                       // 当前 WebSocket 实例
  wsStatus: "connecting",         // 连接三态：online / connecting / offline
  wsReconnectTimer: null,         // 断线自动重连定时器句柄
  themeMode: "light",             // 外观模式：light / dark / system（默认浅色）
  langMode: "zh",                 // 语言模式：zh / en / system
  lang: "zh",                     // 解析后的实际语言：zh / en
  sensitivity: DEFAULT_SENSITIVITY,
  scrollSpeed: DEFAULT_SCROLL_SPEED,
  showScrollRail: true,           // 是否显示触控板右侧单指滚轮轨
  danmakuColor: "#2878E5",        // 当前选中的弹幕颜色
  lockoutTimer: null,             // 429 防爆破倒计时定时器
  activeTabIdx: 0,                // 当前激活底栏索引（0 控制 / 1 快捷 / 2 文件 / 3 设置）
  activeSubpage: null,            // 当前推入的子页面键：websites / apps / system / null
  pendingRevoke: null,            // 待二次确认移除的设备对象
};

// ============================================================================
// 1. 全量中英文双语字典 (i18n)
// ============================================================================

const I18N = {
  zh: {
    statusOnline: (h) => `${h} · 已连接`,
    statusConnecting: (h) => `${h} · 连接中`,
    statusOffline: (h) => `${h} · 已断开`,
    offlineMsg: "连接已断开，按键暂不可用",
    retryNow: "立即重连",
    tpHint: "单指移动 · 轻点左键 · 双指滚动",
    mLeft: "左键",
    mRight: "右键",
    nControl: "控制",
    nShort: "快捷",
    nFile: "文件",
    nSet: "设置",
    sTitle: "快捷",
    dBoss: "防查寝老板键",
    dLock: "一键锁屏",
    subWebTitle: "常用网站直达",
    subAppTitle: "桌面应用启动",
    subSysTitle: "系统与窗口效率",
    subWebMeta: (n) => `DeepSeek · 通义千问 · Bilibili 等 ${n} 项`,
    subAppMeta: (n) => `微信 · QQ · Steam · WorkBuddy 等 ${n} 项`,
    subSysMeta: (n) => `截图 · 切窗 · 任务管理 · 保存等 ${n} 项`,
    sPpt: "演示控制",
    sPptSub: "PPT 翻页 · 黑屏",
    sDm: "桌面弹幕",
    sDmSub: "透明穿透",
    sDmOff: "当前环境未启用",
    fTitle: "文件",
    fSend: "发送文件到电脑",
    fSendSub: "原画直传 · 局域网零压缩",
    fDir: "电脑共享文件",
    fOpenDir: "打开目录",
    fRef: "刷新",
    fEmpty: "暂无文件，将文件放入电脑 uploads 目录即可下载",
    fClip: "通用剪贴板",
    fClipPh: "粘贴文本以双向同步…",
    fPull: "拉取",
    fPush: "发送",
    fCopyPhone: "复制到手机",
    fClear: "清空",
    stTitle: "设置",
    stSecConnDev: "连接与设备",
    stPc: "当前电脑",
    stConnState: "连接状态",
    stReconnect: "重新连接",
    stManualPin: "手动输入配对码",
    stDevices: "已授权设备管理",
    stAuth: "信任状态",
    stToken: "已授权 Token",
    stPinAuth: "固定配对码",
    stOpenAuth: "免配对模式",
    stSecPad: "触控板",
    stSens: "触控板灵敏度",
    stResetDef: "恢复默认",
    stSensHint: "已针对 iPhone ProMotion 120Hz 优化时间速度曲线",
    stScrollSpd: "滚动速度",
    stRail: "右侧单指滚轮条",
    stOn: "开启",
    stOff: "关闭",
    stSecGeneral: "外观、语言与关于",
    stSecTheme: "外观",
    thLight: "浅色",
    thDark: "深色",
    thSystem: "跟随系统",
    stSecLang: "语言 / Language",
    langSystem: "跟随系统",
    stVer: "版本号",
    aboutDesc: "LanDeck · Local Network Companion",
    done: "完成",
    kbTitle: "隔空输入",
    kbPh: "输入中文、英文或语音转文字…",
    kbSend: "发送",
    kbSendEnter: "发送并回车",
    volTitle: "音量与切歌",
    volDown: "音量 -",
    volMute: "静音",
    volUp: "音量 +",
    prevTrack: "上一首",
    nextTrack: "下一首",
    pptPrev: "上一页",
    pptNext: "下一页",
    pptStart: "从头放映",
    pptCurrent: "当前页",
    pptBlack: "黑屏",
    pptExit: "退出",
    dmPreviewTag: "桌面预览",
    dmPh: "输入弹幕内容…",
    dmFire: "发射",
    connTitle: "连接详情",
    connWin: "前台窗口",
    pairTitle: "绑定电脑",
    pairSub: "首次从主屏幕打开需输入 1 次配对码，验证后自动记住本机",
    pairConnect: "验证并永久信任本机",
    cancel: "取消",
    stateOnline: "已连接",
    stateConnecting: "连接中",
    stateOffline: "已断开",
    toastDone: "已执行",
    toastTyped: "已发送到电脑",
    toastTypedEnter: "已发送并回车",
    toastClipPulled: "已拉取电脑剪贴板",
    toastClipEmpty: "电脑剪贴板为空",
    toastClipPushed: "已同步到电脑剪贴板",
    toastClipCopied: "已复制到手机",
    toastUploading: (i, n, name) => `传输中 (${i}/${n}) · ${name}`,
    toastUploaded: "传输完成，点击可继续发送",
    toastDanmakuSent: "弹幕已发射",
    toastPaired: "绑定成功，后续打开将自动重连",
    toastSensReset: "已恢复推荐灵敏度 2.2",
    toastRevoked: "已移除该设备授权",
    devCurrent: "本机",
    devRevoke: "移除",
    devEmpty: "暂无已授权设备",
    confirmRevokeTitle: "移除设备授权？",
    confirmRevokeDesc: (name) => `确定移除「${name}」吗？移除后该设备需重新输入配对码才能连接。`,
    pinIncomplete: "请输入完整的 4 位配对码",
    pinInvalid: "配对码不正确，请查看电脑右下角托盘",
    err429: (s) => `输错次数过多，请 ${s} 秒后重试（可在电脑右下角托盘查看最新配对码）`,
    presets: [
      "别摸鱼了快去学习！",
      "DDL 正在逼近",
      "写代码辛苦了，喝口水",
      "666666666",
      "兄弟上号开黑吗？",
      "注意查寝预警",
    ],
    groupNames: {
      ai_study: "AI 与学习",
      media_daily: "视频与日常",
      social_ai: "社交与 AI",
      media_music: "娱乐与音乐",
      dev_office: "开发与办公",
      window_tools: "窗口与工具",
      doc_tools: "文档与标签",
      other: "自定义快捷",
    },
    btnLabels: {
      open_deepseek: "DeepSeek",
      open_qwen: "通义千问",
      open_chatgpt: "ChatGPT",
      open_chaoxing: "学习通",
      open_cnki: "中国知网",
      open_github: "GitHub",
      open_bilibili: "Bilibili",
      open_douyin: "抖音",
      open_xhs: "小红书",
      open_zhihu: "知乎",
      open_youtube: "YouTube",
      open_baidudisk: "百度网盘",
      app_wechat: "微信",
      app_qq: "QQ",
      app_workbuddy: "WorkBuddy",
      app_feishu: "飞书",
      app_steam: "Steam",
      app_cloudmusic: "网易云音乐",
      app_qqmusic: "QQ 音乐",
      app_vscode: "VS Code",
      app_wps: "WPS Office",
      app_browser: "Edge 浏览器",
      boss_key: "防查寝老板键",
      lock_pc: "一键锁屏",
      screenshot: "系统截图",
      alt_tab: "切换窗口",
      task_mgr: "任务管理器",
      explorer: "资源管理器",
      fullscreen: "全屏切换",
      save: "保存文档",
      close_tab: "关闭标签页",
      new_tab: "新建标签页",
      undo: "撤销",
      refresh: "刷新页面",
      copy: "复制",
      paste: "粘贴",
    },
  },
  en: {
    statusOnline: (h) => `${h} · Connected`,
    statusConnecting: (h) => `${h} · Connecting`,
    statusOffline: (h) => `${h} · Disconnected`,
    offlineMsg: "Disconnected · controls unavailable",
    retryNow: "Reconnect",
    tpHint: "Move · Tap Click · Two-Finger Scroll",
    mLeft: "Left",
    mRight: "Right",
    nControl: "Control",
    nShort: "Shortcuts",
    nFile: "Files",
    nSet: "Settings",
    sTitle: "Shortcuts",
    dBoss: "Boss Key",
    dLock: "Lock PC",
    subWebTitle: "Frequent Websites",
    subAppTitle: "Desktop Apps",
    subSysTitle: "System & Windows",
    subWebMeta: (n) => `DeepSeek · Qwen · Bilibili & ${n} sites`,
    subAppMeta: (n) => `WeChat · Steam · WorkBuddy & ${n} apps`,
    subSysMeta: (n) => `Screenshot · Switch · Task Mgr & ${n} actions`,
    sPpt: "Presentation",
    sPptSub: "Slides · Blackout",
    sDm: "Danmaku",
    sDmSub: "Overlay Text",
    sDmOff: "Unavailable on host",
    fTitle: "Files",
    fSend: "Send File to PC",
    fSendSub: "Original quality over LAN",
    fDir: "PC Shared Folder",
    fOpenDir: "Open Folder",
    fRef: "Refresh",
    fEmpty: "No files yet. Drop files into PC uploads folder to download.",
    fClip: "Clipboard",
    fClipPh: "Paste text to sync with PC…",
    fPull: "Pull",
    fPush: "Send",
    fCopyPhone: "Copy to Phone",
    fClear: "Clear",
    stTitle: "Settings",
    stSecConnDev: "Connection & Devices",
    stPc: "Host PC",
    stConnState: "Status",
    stReconnect: "Reconnect",
    stManualPin: "Enter PIN Manually",
    stDevices: "Trusted Devices",
    stAuth: "Trust Status",
    stToken: "Trusted Token",
    stPinAuth: "Persistent PIN",
    stOpenAuth: "Open Mode",
    stSecPad: "Trackpad",
    stSens: "Sensitivity",
    stResetDef: "Reset",
    stSensHint: "Time-delta velocity curve tuned for iPhone ProMotion 120Hz",
    stScrollSpd: "Scroll Speed",
    stRail: "Right Scroll Rail",
    stOn: "On",
    stOff: "Off",
    stSecGeneral: "Appearance, Language & About",
    stSecTheme: "Appearance",
    thLight: "Light",
    thDark: "Dark",
    thSystem: "System",
    stSecLang: "Language",
    langSystem: "System",
    stVer: "Version",
    aboutDesc: "LanDeck · Local Network Companion",
    done: "Done",
    kbTitle: "Remote Input",
    kbPh: "Type or dictate text to send to PC…",
    kbSend: "Send",
    kbSendEnter: "Send & Enter",
    volTitle: "Volume & Media",
    volDown: "Vol -",
    volMute: "Mute",
    volUp: "Vol +",
    prevTrack: "Previous",
    nextTrack: "Next",
    pptPrev: "Previous",
    pptNext: "Next Slide",
    pptStart: "From Start",
    pptCurrent: "Current",
    pptBlack: "Blackout",
    pptExit: "Exit",
    dmPreviewTag: "Desktop Preview",
    dmPh: "Type overlay text…",
    dmFire: "Send",
    connTitle: "Connection",
    connWin: "Active Window",
    pairTitle: "Pair with PC",
    pairSub: "Enter the 4-digit PIN once to trust this device permanently.",
    pairConnect: "Verify & Trust Device",
    cancel: "Cancel",
    stateOnline: "Connected",
    stateConnecting: "Connecting",
    stateOffline: "Disconnected",
    toastDone: "Done",
    toastTyped: "Sent to PC",
    toastTypedEnter: "Sent with Enter",
    toastClipPulled: "Pulled PC clipboard",
    toastClipEmpty: "PC clipboard is empty",
    toastClipPushed: "Synced to PC clipboard",
    toastClipCopied: "Copied to phone",
    toastUploading: (i, n, name) => `Uploading (${i}/${n}) · ${name}`,
    toastUploaded: "Upload complete",
    toastDanmakuSent: "Danmaku sent",
    toastPaired: "Device trusted · auto-connect enabled",
    toastSensReset: "Reset sensitivity to 2.2",
    toastRevoked: "Device removed",
    devCurrent: "This device",
    devRevoke: "Revoke",
    devEmpty: "No trusted devices",
    confirmRevokeTitle: "Revoke Device?",
    confirmRevokeDesc: (name) => `Remove "${name}"? It will need to enter the PIN again to reconnect.`,
    pinIncomplete: "Enter all 4 digits",
    pinInvalid: "Incorrect PIN. Check Windows system tray.",
    err429: (s) => `Too many failed attempts. Retry in ${s}s (check the system tray for PIN).`,
    presets: [
      "Back to work!",
      "Deadline approaching",
      "Take a sip of water",
      "Nice one!",
      "Ready to play?",
      "Heads up!",
    ],
    groupNames: {
      ai_study: "AI & Study",
      media_daily: "Video & Daily",
      social_ai: "Social & AI",
      media_music: "Entertainment & Music",
      dev_office: "Dev & Office",
      window_tools: "Windows & Tools",
      doc_tools: "Documents & Tabs",
      other: "Custom",
    },
    btnLabels: {
      open_deepseek: "DeepSeek",
      open_qwen: "Qwen",
      open_chatgpt: "ChatGPT",
      open_chaoxing: "Chaoxing",
      open_cnki: "CNKI",
      open_github: "GitHub",
      open_bilibili: "Bilibili",
      open_douyin: "Douyin",
      open_xhs: "Xiaohongshu",
      open_zhihu: "Zhihu",
      open_youtube: "YouTube",
      open_baidudisk: "Baidu Netdisk",
      app_wechat: "WeChat",
      app_qq: "QQ",
      app_workbuddy: "WorkBuddy",
      app_feishu: "Feishu / Lark",
      app_steam: "Steam",
      app_cloudmusic: "NetEase Music",
      app_qqmusic: "QQ Music",
      app_vscode: "VS Code",
      app_wps: "WPS Office",
      app_browser: "Edge",
      boss_key: "Boss Key",
      lock_pc: "Lock PC",
      screenshot: "Screenshot",
      alt_tab: "Switch App",
      task_mgr: "Task Mgr",
      explorer: "Explorer",
      fullscreen: "Fullscreen",
      save: "Save",
      close_tab: "Close Tab",
      new_tab: "New Tab",
      undo: "Undo",
      refresh: "Refresh",
      copy: "Copy",
      paste: "Paste",
    },
  },
};

function t(key) {
  return I18N[state.lang][key];
}

// ============================================================================
// 2. 100% 离线品牌 SVG 图标字典（12 网站 + 10 桌面应用降级标 + 10 系统细线标）
// ============================================================================

const BRAND_ICONS = {
  // --- 12 网站真实品牌矢量 ---
  open_deepseek: '<svg viewBox="0 0 24 24" fill="none"><path d="M12 2.6c1.5 4.2 3.2 5.9 7.4 7.4-4.2 1.5-5.9 3.2-7.4 7.4-1.5-4.2-3.2-5.9-7.4-7.4 4.2-1.5 5.9-3.2 7.4-7.4Z" fill="#4D6BFE"/><circle cx="17.8" cy="17.8" r="2.1" fill="#4D6BFE" fill-opacity="0.72"/></svg>',
  open_qwen: '<svg viewBox="0 0 24 24" fill="none"><path d="M12 3.2c2.2 0 3.6 1.8 3.6 4.2 2.4 0 4.2 1.4 4.2 3.6s-1.8 3.6-4.2 3.6c0 2.4-1.4 4.2-3.6 4.2s-3.6-1.8-3.6-4.2c-2.4 0-4.2-1.4-4.2-3.6s1.8-3.6 4.2-3.6c0-2.4 1.4-4.2 3.6-4.2Z" stroke="#615CED" stroke-width="1.8"/><circle cx="12" cy="11" r="2.2" fill="#615CED"/></svg>',
  open_chatgpt: '<svg viewBox="0 0 24 24" fill="none" stroke="#10A37F" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="2.5"/><path d="M12 3.5a4.2 4.2 0 0 1 3.7 2.2l1.8 3.1a4.2 4.2 0 0 1-1.5 5.7"/><path d="M19.4 7.8a4.2 4.2 0 0 1 0 4.4l-1.8 3.1a4.2 4.2 0 0 1-5.7 1.5"/><path d="M19.4 16.2a4.2 4.2 0 0 1-3.7 2.2H12a4.2 4.2 0 0 1-4.2-4.2"/><path d="M12 20.5a4.2 4.2 0 0 1-3.7-2.2l-1.8-3.1A4.2 4.2 0 0 1 8 9.5"/><path d="M4.6 16.2a4.2 4.2 0 0 1 0-4.4l1.8-3.1A4.2 4.2 0 0 1 12 7.2"/><path d="M4.6 7.8A4.2 4.2 0 0 1 8.3 5.6H12"/></svg>',
  open_chaoxing: '<svg viewBox="0 0 24 24" fill="none"><path d="M2.5 9.8 12 5l9.5 4.8L12 14.6 2.5 9.8Z" fill="#2878E5" fill-opacity="0.18" stroke="#2878E5" stroke-width="1.7" stroke-linejoin="round"/><path d="M6.2 12v4.6c0 1.4 2.6 2.6 5.8 2.6s5.8-1.2 5.8-2.6V12" stroke="#2878E5" stroke-width="1.7" stroke-linecap="round"/></svg>',
  open_cnki: '<svg viewBox="0 0 24 24" fill="none"><rect x="3.5" y="4" width="17" height="16" rx="3.5" stroke="#1B6EC2" stroke-width="1.7"/><path d="M8 9h8M8 12.5h8M8 16h5" stroke="#1B6EC2" stroke-width="1.7" stroke-linecap="round"/></svg>',
  open_github: '<svg viewBox="0 0 24 24" fill="currentColor"><path fill-rule="evenodd" clip-rule="evenodd" d="M12 2.5a9.5 9.5 0 0 0-3 18.52c.47.09.65-.2.65-.45v-1.6c-2.65.58-3.21-1.13-3.21-1.13-.43-1.1-1.06-1.4-1.06-1.4-.87-.6.06-.58.06-.58.96.07 1.46.98 1.46.98.85 1.46 2.23 1.04 2.78.8.09-.62.33-1.04.6-1.28-2.12-.24-4.35-1.06-4.35-4.72 0-1.04.37-1.9.98-2.57-.1-.24-.43-1.21.09-2.53 0 0 .8-.26 2.62.98a9.1 9.1 0 0 1 4.76 0c1.82-1.24 2.62-.98 2.62-.98.52 1.32.19 2.29.09 2.53.61.67.98 1.53.98 2.57 0 3.67-2.24 4.48-4.37 4.71.34.3.65.88.65 1.78v2.64c0 .25.17.55.66.45A9.5 9.5 0 0 0 12 2.5Z"/></svg>',
  open_bilibili: '<svg viewBox="0 0 24 24" fill="none"><rect x="3" y="6.5" width="18" height="13" rx="3.2" stroke="#FB7299" stroke-width="1.8"/><path d="M8 3.5 10.6 6.5M16 3.5 13.4 6.5" stroke="#FB7299" stroke-width="1.8" stroke-linecap="round"/><line x1="8.8" y1="11.5" x2="8.8" y2="14.2" stroke="#FB7299" stroke-width="2" stroke-linecap="round"/><line x1="15.2" y1="11.5" x2="15.2" y2="14.2" stroke="#FB7299" stroke-width="2" stroke-linecap="round"/></svg>',
  open_douyin: '<svg viewBox="0 0 24 24" fill="none"><path d="M14.2 4v10.2a3.7 3.7 0 1 1-2.7-3.56" stroke="#FE2C55" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/><path d="M14.2 4c.8 2.2 2.4 3.6 4.8 3.8" stroke="#25F4EE" stroke-width="2" stroke-linecap="round"/></svg>',
  open_xhs: '<svg viewBox="0 0 24 24" fill="none"><rect x="3" y="3" width="18" height="18" rx="5" fill="#FF2442"/><path d="M7.8 9.2h8.4M7.8 12.2h8.4M9.5 15.2h5" stroke="#FFFFFF" stroke-width="1.7" stroke-linecap="round"/></svg>',
  open_zhihu: '<svg viewBox="0 0 24 24" fill="none"><rect x="3" y="3" width="18" height="18" rx="5" fill="#0066FF"/><path d="M8 8.5h4.2M9.8 8.5v7.2M7.5 12.2h4.7M14.2 9.4h2.8v5.8h-2.8z" stroke="#FFFFFF" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  open_youtube: '<svg viewBox="0 0 24 24" fill="none"><rect x="2.5" y="5.5" width="19" height="13" rx="3.8" fill="#FF0000"/><polygon points="10.2,9.2 15.6,12 10.2,14.8" fill="#FFFFFF"/></svg>',
  open_baidudisk: '<svg viewBox="0 0 24 24" fill="none"><path d="M7.2 18h10a3.6 3.6 0 0 0 .5-7.16A5.2 5.2 0 0 0 7.6 9.3 3.9 3.9 0 0 0 7.2 18Z" stroke="#06A7FF" stroke-width="1.8" stroke-linejoin="round"/><circle cx="10.2" cy="13.5" r="1.3" fill="#06A7FF"/><circle cx="14.2" cy="13.5" r="1.3" fill="#06A7FF"/></svg>',

  // --- 10 桌面应用离线降级品牌标（本机提取 .exe 图标失败时无缝顶上） ---
  app_wechat: '<svg viewBox="0 0 24 24" fill="none"><rect x="3" y="4.5" width="14.5" height="11.5" rx="4" fill="#07C160"/><circle cx="8" cy="10" r="1.1" fill="#fff"/><circle cx="12.5" cy="10" r="1.1" fill="#fff"/><rect x="9.5" y="10.5" width="11.5" height="9" rx="3.2" fill="#07C160" stroke="#fff" stroke-width="1.2"/></svg>',
  app_qq: '<svg viewBox="0 0 24 24" fill="none"><circle cx="12" cy="11.5" r="7.2" stroke="#12B7F5" stroke-width="1.8"/><circle cx="9.8" cy="10.5" r="1" fill="#12B7F5"/><circle cx="14.2" cy="10.5" r="1" fill="#12B7F5"/><path d="M9.6 13.8c1.4.9 3.4.9 4.8 0" stroke="#12B7F5" stroke-width="1.6" stroke-linecap="round"/></svg>',
  app_workbuddy: '<svg viewBox="0 0 24 24" fill="none"><rect x="3" y="3" width="18" height="18" rx="5" fill="#2878E5"/><path d="M7.5 9.2 9.5 15l2.5-4.4L14.5 15l2-5.8" stroke="#FFFFFF" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  app_feishu: '<svg viewBox="0 0 24 24" fill="none"><path d="M5 12.5 11.5 5l7.5 4.2-6.5 9.8L5 12.5Z" fill="#00D6B9" fill-opacity="0.22" stroke="#00B8A9" stroke-width="1.7" stroke-linejoin="round"/></svg>',
  app_steam: '<svg viewBox="0 0 24 24" fill="none"><circle cx="12" cy="12" r="8.8" fill="#1B2838"/><circle cx="14.8" cy="9.4" r="2.3" stroke="#FFFFFF" stroke-width="1.5"/><circle cx="9.2" cy="14.6" r="1.8" stroke="#FFFFFF" stroke-width="1.5"/><line x1="10.7" y1="13.4" x2="13.1" y2="11" stroke="#FFFFFF" stroke-width="1.7"/></svg>',
  app_cloudmusic: '<svg viewBox="0 0 24 24" fill="none"><circle cx="12" cy="12" r="8.8" fill="#E60026"/><path d="M13.5 7.5v6.4a2.2 2.2 0 1 1-1.5-2.1V8.6l3.8-.9" stroke="#FFFFFF" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  app_qqmusic: '<svg viewBox="0 0 24 24" fill="none"><circle cx="12" cy="12" r="8.8" fill="#31C27C"/><path d="M13.6 7.6v6.5a2.1 2.1 0 1 1-1.5-2V8.8l3.6-.8" stroke="#FFFFFF" stroke-width="1.6" stroke-linecap="round"/></svg>',
  app_vscode: '<svg viewBox="0 0 24 24" fill="none"><path d="M16.8 4.2 20 5.8v12.4l-3.2 1.6-9.6-7.8 9.6-7.8Z" stroke="#007ACC" stroke-width="1.7" stroke-linejoin="round"/><path d="M4.5 9 8.2 12 4.5 15" stroke="#007ACC" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  app_wps: '<svg viewBox="0 0 24 24" fill="none"><rect x="3" y="3" width="18" height="18" rx="5" fill="#E63B2E"/><path d="M6.8 8.8 9.2 15l2.8-4.5 2.8 4.5 2.4-6.2" stroke="#FFFFFF" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  app_browser: '<svg viewBox="0 0 24 24" fill="none"><circle cx="12" cy="12" r="8.5" stroke="#0078D4" stroke-width="1.8"/><path d="M6.5 13.5c1.5-3.2 5.2-4.2 8.5-2.6 1.5.7 2.5 2 2.8 3.2" stroke="#30C78B" stroke-width="1.8" stroke-linecap="round"/></svg>',

  // --- 10 系统与窗口效率细线几何图标 ---
  screenshot: '<svg class="ic" viewBox="0 0 24 24"><path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/><circle cx="12" cy="13" r="3.5"/></svg>',
  alt_tab: '<svg class="ic" viewBox="0 0 24 24"><rect x="3" y="3" width="8" height="8" rx="1.5"/><rect x="13" y="13" width="8" height="8" rx="1.5"/></svg>',
  task_mgr: '<svg class="ic" viewBox="0 0 24 24"><polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/></svg>',
  explorer: '<svg class="ic" viewBox="0 0 24 24"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/></svg>',
  fullscreen: '<svg class="ic" viewBox="0 0 24 24"><polyline points="15 3 21 3 21 9"/><polyline points="9 21 3 21 3 15"/><line x1="21" y1="3" x2="14" y2="10"/><line x1="3" y1="21" x2="10" y2="14"/></svg>',
  save: '<svg class="ic" viewBox="0 0 24 24"><path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/><polyline points="17 21 17 13 7 13 7 21"/><polyline points="7 3 7 8 15 8"/></svg>',
  close_tab: '<svg class="ic" viewBox="0 0 24 24"><rect x="3" y="3" width="18" height="18" rx="3"/><line x1="9" y1="9" x2="15" y2="15"/><line x1="15" y1="9" x2="9" y2="15"/></svg>',
  new_tab: '<svg class="ic" viewBox="0 0 24 24"><rect x="3" y="3" width="18" height="18" rx="3"/><line x1="12" y1="8" x2="12" y2="16"/><line x1="8" y1="12" x2="16" y2="12"/></svg>',
  undo: '<svg class="ic" viewBox="0 0 24 24"><polyline points="9 14 4 9 9 4"/><path d="M20 20v-7a4 4 0 0 0-4-4H4"/></svg>',
  refresh: '<svg class="ic" viewBox="0 0 24 24"><polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/></svg>',
  default_bolt: '<svg class="ic" viewBox="0 0 24 24"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/></svg>',
};

// ============================================================================
// 3. 6 套 Apple 物理动效核心辅助函数
// ============================================================================

function haptic(ms = 10) {
  if (navigator.vibrate) {
    try { navigator.vibrate(ms); } catch {}
  }
}

// 动效 #1（按钮落点水波 + 240ms .is-tapped 高亮）+ 动效 #2（右上角完成微勾 ✓）
function triggerButtonFx(el, event, { showCheck = false } = {}) {
  if (!el) return;
  const rect = el.getBoundingClientRect();
  const cx = event && typeof event.clientX === "number" && event.clientX > 0 ? event.clientX - rect.left : rect.width / 2;
  const cy = event && typeof event.clientY === "number" && event.clientY > 0 ? event.clientY - rect.top : rect.height / 2;

  const wave = document.createElement("span");
  const size = Math.max(rect.width, rect.height) * 0.85;
  wave.className = "btn-ripple";
  wave.style.width = `${size}px`;
  wave.style.height = `${size}px`;
  wave.style.left = `${cx}px`;
  wave.style.top = `${cy}px`;
  el.appendChild(wave);
  setTimeout(() => wave.remove(), 440);

  el.classList.remove("is-tapped");
  void el.offsetWidth;
  el.classList.add("is-tapped");
  clearTimeout(el._tapTimer);
  el._tapTimer = setTimeout(() => el.classList.remove("is-tapped"), 240);

  if (showCheck) {
    const old = el.querySelector(".done-badge");
    if (old) old.remove();
    const badge = document.createElement("span");
    badge.className = "done-badge";
    badge.textContent = "✓";
    el.appendChild(badge);
    setTimeout(() => badge.remove(), 580);
  }
}

// 动效 #3：触控板双层精准涟漪
function spawnTrackpadRipple(padEl, clientX, clientY) {
  const rect = padEl.getBoundingClientRect();
  const x = clientX - rect.left;
  const y = clientY - rect.top;
  const r1 = document.createElement("span");
  const r2 = document.createElement("span");
  r1.className = "tp-r1";
  r2.className = "tp-r2";
  r1.style.left = r2.style.left = `${x}px`;
  r1.style.top = r2.style.top = `${y}px`;
  padEl.appendChild(r1);
  padEl.appendChild(r2);
  setTimeout(() => { r1.remove(); r2.remove(); }, 540);
}

// 动效 #6：灵动岛弹性 Toast
let toastTimer = null;
function showToast(msg) {
  if (!msg) return;
  const el = document.getElementById("toast");
  const txt = document.getElementById("toastTxt");
  if (txt) txt.textContent = msg;
  el.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), 1650);
}

// 动效 #6：弹簧抽屉 + 背板柔和微缩
function openDrawer(id) {
  closeAllDrawers();
  const el = document.getElementById(id);
  if (!el) return;
  document.getElementById("appLayer")?.classList.add("sheet-scaled");
  el.classList.remove("closed");
  if (id === "drawerKeyboard") {
    setTimeout(() => document.getElementById("remoteTypeInput")?.focus(), 140);
  }
  if (id === "drawerDevices") {
    refreshDevicesList();
  }
}

function closeAllDrawers() {
  document.getElementById("appLayer")?.classList.remove("sheet-scaled");
  document.querySelectorAll(".sheet-backdrop").forEach((s) => s.classList.add("closed"));
}

// ============================================================================
// 4. 主题与双语系统
// ============================================================================

function resolveTheme(mode) {
  if (mode === "light" || mode === "dark") return mode;
  return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function applyThemeMode(mode) {
  state.themeMode = mode;
  localStorage.setItem("landeck_theme_mode", mode);
  const resolved = resolveTheme(mode);
  document.documentElement.setAttribute("data-theme", resolved);

  const metaColor = document.getElementById("metaThemeColor");
  if (metaColor) metaColor.setAttribute("content", resolved === "dark" ? "#101114" : "#F5F5F7");
  const metaBar = document.getElementById("metaStatusBar");
  if (metaBar) metaBar.setAttribute("content", resolved === "dark" ? "black-translucent" : "default");

  document.querySelectorAll("[data-theme-opt]").forEach((el) => {
    el.classList.toggle("active", el.dataset.themeOpt === mode);
  });
}

function resolveLang(mode) {
  if (mode === "zh" || mode === "en") return mode;
  return (navigator.language || "").toLowerCase().startsWith("en") ? "en" : "zh";
}

function applyLangMode(mode) {
  state.langMode = mode;
  state.lang = resolveLang(mode);
  localStorage.setItem("landeck_lang_mode", mode);
  document.documentElement.lang = state.lang === "en" ? "en" : "zh-CN";

  document.querySelectorAll("[data-i18n]").forEach((el) => {
    const key = el.getAttribute("data-i18n");
    const val = t(key);
    if (typeof val === "string") el.textContent = val;
  });

  const kbInput = document.getElementById("remoteTypeInput");
  if (kbInput) kbInput.placeholder = t("kbPh");
  const clipInput = document.getElementById("clipText");
  if (clipInput) clipInput.placeholder = t("fClipPh");
  const dmInput = document.getElementById("danmakuInput");
  if (dmInput) dmInput.placeholder = t("dmPh");

  document.querySelectorAll("[data-lang-opt]").forEach((el) => {
    el.classList.toggle("active", el.dataset.langOpt === state.langMode);
  });

  updateConnectionUI();
  updateSettingsUI();
  updateHubMeta();
  renderDanmakuPresets();
  if (state.activeSubpage) renderSubpageContent(state.activeSubpage, false);
}

function initPreferences() {
  const savedTheme = localStorage.getItem("landeck_theme_mode") || "light";
  applyThemeMode(["light", "dark", "system"].includes(savedTheme) ? savedTheme : "light");

  const savedLang = localStorage.getItem("landeck_lang_mode") || "zh";
  applyLangMode(["zh", "en", "system"].includes(savedLang) ? savedLang : "zh");

  const savedSens = parseFloat(localStorage.getItem("landeck_sens_v2") || "");
  state.sensitivity = !Number.isNaN(savedSens) && savedSens >= 1.0 && savedSens <= 5.0
    ? savedSens
    : DEFAULT_SENSITIVITY;

  const savedScroll = parseFloat(localStorage.getItem("landeck_scroll_speed") || "");
  state.scrollSpeed = !Number.isNaN(savedScroll) && savedScroll >= 0.5 && savedScroll <= 2.5
    ? savedScroll
    : DEFAULT_SCROLL_SPEED;

  const savedRail = localStorage.getItem("landeck_scroll_rail");
  state.showScrollRail = savedRail === null ? true : savedRail !== "0";

  if (window.matchMedia) {
    window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
      if (state.themeMode === "system") applyThemeMode("system");
    });
  }
}

// ============================================================================
// 5. 免重扫认证、iOS 配对盘 & 429 防爆破倒计时
// ============================================================================

function detectDeviceName() {
  const ua = navigator.userAgent || "";
  if (/iPhone/i.test(ua)) return "iPhone Safari";
  if (/iPad/i.test(ua)) return "iPad Safari";
  if (/Android/i.test(ua)) return "Android Browser";
  return "Web Browser";
}

function buildAuthQuery() {
  if (state.token) return `?token=${encodeURIComponent(state.token)}`;
  if (state.legacyPin) return `?pin=${encodeURIComponent(state.legacyPin)}`;
  return "";
}

function extractErrorMessage(respStatus, data) {
  if (respStatus === 429) {
    const d = data?.detail;
    if (d && typeof d === "object") {
      const sec = Number(d.retry_after || 60);
      return state.lang === "en" ? (d.detail_en || t("err429")(sec)) : (d.detail || t("err429")(sec));
    }
    return t("err429")(60);
  }
  if (typeof data?.detail === "string") return data.detail;
  return data?.message || `HTTP ${respStatus}`;
}

async function apiFetch(path, options = {}) {
  const headers = Object.assign({}, options.headers || {});
  if (state.token) headers["X-LanDeck-Token"] = state.token;
  else if (state.legacyPin) headers["X-LanDeck-Pin"] = state.legacyPin;

  const resp = await fetch(path, { ...options, headers });
  const data = await resp.json().catch(() => ({}));

  if (resp.status === 429) {
    const sec = Number(data?.detail?.retry_after || 60);
    start429Countdown(sec);
    throw new Error(extractErrorMessage(429, data));
  }

  if (resp.status === 401) {
    state.token = "";
    state.legacyPin = "";
    localStorage.removeItem("landeck_token");
    localStorage.removeItem("landeck_pin");
    showPairOverlay(true, false);
    throw new Error(t("pinInvalid"));
  }

  if (!resp.ok) throw new Error(extractErrorMessage(resp.status, data));
  return data;
}

function start429Countdown(seconds) {
  clearInterval(state.lockoutTimer);
  let remaining = Math.max(1, Math.ceil(seconds));
  const fb = document.getElementById("pairFeedback");
  const tick = () => {
    if (fb) fb.textContent = t("err429")(remaining);
    if (remaining <= 0) {
      clearInterval(state.lockoutTimer);
      state.lockoutTimer = null;
      if (fb) fb.textContent = "";
    }
    remaining -= 1;
  };
  tick();
  state.lockoutTimer = setInterval(tick, 1000);
}

function renderPinBoxes(val) {
  const boxes = document.querySelectorAll("#pinBoxes .pin-box");
  boxes.forEach((box, idx) => {
    box.textContent = val[idx] || "";
    box.classList.toggle("active", idx === Math.min(val.length, 3));
  });
}

function showPairOverlay(show, closable = false) {
  const overlay = document.getElementById("pairOverlay");
  const cancelBtn = document.getElementById("btnCancelPair");
  const input = document.getElementById("pinInput");
  const fb = document.getElementById("pairFeedback");

  overlay.classList.toggle("hidden", !show);
  cancelBtn.classList.toggle("hidden", !closable);
  if (show) {
    input.value = "";
    if (!state.lockoutTimer && fb) fb.textContent = "";
    renderPinBoxes("");
    setTimeout(() => input.focus(), 100);
  }
}

async function exchangePinForToken(pin, { silent = false } = {}) {
  const cleanPin = String(pin || "").trim();
  const fb = document.getElementById("pairFeedback");
  if (!silent && cleanPin.length < 4) {
    if (fb) fb.textContent = t("pinIncomplete");
    return false;
  }

  try {
    const resp = await fetch("/api/auth/pair", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pin: cleanPin, device_name: detectDeviceName() }),
    });
    const data = await resp.json().catch(() => ({}));

    if (resp.status === 429) {
      start429Countdown(Number(data?.detail?.retry_after || 60));
      return false;
    }
    if (!resp.ok || !data.ok) {
      if (!silent && fb) fb.textContent = t("pinInvalid");
      return false;
    }

    state.token = data.token;
    state.deviceId = data.device_id || null;
    state.legacyPin = "";
    localStorage.setItem("landeck_token", state.token);
    localStorage.removeItem("landeck_pin");
    clearInterval(state.lockoutTimer);
    state.lockoutTimer = null;
    if (fb) fb.textContent = "";
    showPairOverlay(false);
    if (!silent) showToast(t("toastPaired"));
    return true;
  } catch {
    if (!silent && fb) fb.textContent = t("offlineMsg");
    return false;
  }
}

/**
 * 启动期认证编排（实现“扫码一次、永久免重扫”及 iOS 主屏首次冷启动优雅承接）：
 * 1. URL 携带 ?pin=（扫码进入）-> 立刻擦除地址栏参数 -> 静默调用 /api/auth/pair 换取永久 Token
 * 2. 已有 localStorage Token -> 直接拉取配置并建立 WebSocket
 * 3. 仅有旧版 PIN -> 自动静默升级为永久 Token
 * 4. 全空（如 iOS 添加到主屏幕后的独立沙箱首次冷启动）-> 探测 /api/health，若需鉴权则柔和弹出 4 位配对盘
 */
async function bootstrapAuth() {
  const params = new URLSearchParams(window.location.search);
  const urlPin = params.get("pin");

  if (urlPin !== null) {
    window.history.replaceState({}, "", "/");
    const ok = await exchangePinForToken(urlPin, { silent: true });
    if (ok) {
      await loadConfig();
      return;
    }
    showPairOverlay(true, false);
    return;
  }

  state.token = localStorage.getItem("landeck_token") || "";
  state.legacyPin = localStorage.getItem("landeck_pin") || "";

  if (state.token) {
    await loadConfig();
    return;
  }
  if (state.legacyPin) {
    const upgraded = await exchangePinForToken(state.legacyPin, { silent: true });
    if (upgraded) {
      await loadConfig();
      return;
    }
  }

  try {
    const healthResp = await fetch("/api/health");
    const health = await healthResp.json();
    state.hostname = health.hostname || "Windows";
    state.mdnsHost = health.mdns_host || "";
    state.version = health.version || state.version;
    updateConnectionUI();
    if (!health.pin_required) {
      await loadConfig();
      return;
    }
  } catch {
    setWSStatus("offline");
  }
  showPairOverlay(true, false);
}

// ============================================================================
// 6. WebSocket 三态连接状态
// ============================================================================

function setWSStatus(status) {
  state.wsStatus = status;
  updateConnectionUI();
  updateSettingsUI();
}

function updateConnectionUI() {
  const dot = document.getElementById("statusDot");
  const title = document.getElementById("headerStatusTitle");
  const banner = document.getElementById("offlineBanner");

  if (dot) dot.className = `status-dot ${state.wsStatus}`;
  if (title) {
    const label = state.hostname || "LanDeck";
    title.textContent =
      state.wsStatus === "online"
        ? t("statusOnline")(label)
        : state.wsStatus === "offline"
          ? t("statusOffline")(label)
          : t("statusConnecting")(label);
  }
  if (banner) banner.classList.toggle("hidden", state.wsStatus !== "offline");

  const connHost = document.getElementById("connHost");
  if (connHost) connHost.textContent = state.mdnsHost || state.hostname;
  const connWin = document.getElementById("connWindow");
  if (connWin) connWin.textContent = state.activeWindow || "Desktop";
  const connAuth = document.getElementById("connAuth");
  if (connAuth) {
    connAuth.textContent =
      state.authMode === "token"
        ? t("stToken")
        : state.authMode === "open"
          ? t("stOpenAuth")
          : t("stPinAuth");
  }
}

function connectWS() {
  clearTimeout(state.wsReconnectTimer);
  if (state.ws) {
    try { state.ws.onclose = null; state.ws.close(); } catch {}
  }

  setWSStatus("connecting");
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws${buildAuthQuery()}`);
  state.ws = ws;

  ws.onopen = () => setWSStatus("online");
  ws.onmessage = (ev) => {
    try {
      const msg = JSON.parse(ev.data);
      if (msg.type === "active_window") {
        state.activeWindow = msg.title || "";
        const connWin = document.getElementById("connWindow");
        if (connWin) connWin.textContent = state.activeWindow || "Desktop";
      }
    } catch {}
  };
  ws.onclose = (ev) => {
    setWSStatus("offline");
    if (ev.code === 4001) {
      state.token = "";
      localStorage.removeItem("landeck_token");
      showPairOverlay(true, false);
      return;
    }
    if (ev.code === 4029) {
      showPairOverlay(true, false);
      start429Countdown(60);
      return;
    }
    state.wsReconnectTimer = setTimeout(connectWS, 2500);
  };
}

function sendWS(payload) {
  if (state.ws && state.ws.readyState === WebSocket.OPEN) {
    state.ws.send(JSON.stringify(payload));
    return true;
  }
  return false;
}

async function loadConfig() {
  try {
    const data = await apiFetch("/api/config");
    state.version = data.version || state.version;
    state.hostname = data.hostname || "Windows";
    state.mdnsHost = data.mdns_host || "";
    state.authMode = data.auth_mode || (state.token ? "token" : "pin");
    state.deviceId = data.device_id || state.deviceId;
    state.trustedCount = Number(data.trusted_count || 0);
    state.activeWindow = data.active_window || "";
    state.danmakuAvailable = !!data.danmaku_available;
    state.categories = data.categories || [];

    const dmSub = document.getElementById("danmakuCardSub");
    if (dmSub) dmSub.textContent = state.danmakuAvailable ? t("sDmSub") : t("sDmOff");

    updateConnectionUI();
    updateSettingsUI();
    updateHubMeta();
    connectWS();
    refreshFiles();
  } catch (err) {
    if (err.message && document.getElementById("pairOverlay").classList.contains("hidden")) {
      showToast(err.message);
    }
  }
}

// ============================================================================
// 7. iOS ProMotion 120Hz 触控板引擎 + 动效 #3 双层涟漪
// ============================================================================

/**
 * iPhone ProMotion 120Hz 三段精密速度增益曲线（与屏幕刷新率完全解耦）：
 * - 输入为逻辑像素速度 velocityPtPerMs（单位 pt/ms = dist / dt）
 * - 微调精准区 (<= 0.14): 0.72 -> 1.00，过滤手指微抖，点小关闭按钮/文字光标更稳
 * - 常规跟手区 (0.14 - 0.75): 1.00 -> 1.58，线性平滑接近 MacBook Force Touch 触控板
 * - 快速跨屏区 (> 0.75): 指数渐近上限 ~2.90，单指轻扫即可跨 2K/4K 屏而不发飘
 */
function computeProMotionGain(velocityPtPerMs) {
  if (velocityPtPerMs <= 0.14) return 0.72 + (velocityPtPerMs / 0.14) * 0.28;
  if (velocityPtPerMs <= 0.75) return 1.0 + ((velocityPtPerMs - 0.14) / 0.61) * 0.58;
  return 1.58 + 1.32 * (1 - Math.exp(-(velocityPtPerMs - 0.75) * 1.15));
}

/** 发送滚轮步进量：优先走低延迟 WebSocket，断线时自动回退 HTTP /api/scroll 兜底。 */
function sendScrollDelta(delta) {
  if (!delta) return;
  if (!sendWS({ type: "scroll", delta })) {
    apiFetch("/api/scroll", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ delta }),
    }).catch(() => {});
  }
}

function bindTrackpad() {
  const pad = document.getElementById("trackpad");
  const hint = document.getElementById("tpHint");

  let lastTouches = null;
  let lastEventTs = 0;
  let lastSendTs = 0;
  let touchStartTime = 0;
  let tapPos = { x: 0, y: 0 };
  let movedDist = 0;
  let maxTouchCount = 0;
  let isTwoFingerScrolling = false;
  let smoothVelocity = 0;
  // 亚像素小数累加器：保留每次取整后的小数残差，保证慢速微移指针不会因截断丢失位移
  let pendingDx = 0;
  let pendingDy = 0;
  let remDx = 0;
  let remDy = 0;
  let scrollAccum = 0;
  let rafId = null;

  function flushMove(nowTs) {
    if (rafId !== null) {
      cancelAnimationFrame(rafId);
      rafId = null;
    }
    remDx += pendingDx;
    remDy += pendingDy;
    pendingDx = 0;
    pendingDy = 0;

    const sendX = Math.trunc(remDx);
    const sendY = Math.trunc(remDy);
    if (sendX !== 0 || sendY !== 0) {
      remDx -= sendX;
      remDy -= sendY;
      lastSendTs = nowTs || performance.now();
      sendWS({ type: "move", dx: sendX, dy: sendY });
    }
  }

  function snapshot(touchList) {
    return Array.from(touchList).map((pt) => ({ id: pt.identifier, x: pt.clientX, y: pt.clientY }));
  }

  pad.addEventListener("touchstart", (e) => {
    e.preventDefault();
    const now = e.timeStamp > 0 ? e.timeStamp : performance.now();
    pad.classList.add("touching");
    if (hint) hint.classList.add("faded");

    if (e.touches.length === 1 && maxTouchCount === 0) {
      touchStartTime = now;
      tapPos = { x: e.touches[0].clientX, y: e.touches[0].clientY };
      movedDist = 0;
      smoothVelocity = 0;
    }
    maxTouchCount = Math.max(maxTouchCount, e.touches.length);
    lastTouches = snapshot(e.touches);
    lastEventTs = now;
    scrollAccum = 0;
    if (e.touches.length >= 2) isTwoFingerScrolling = true;
  }, { passive: false });

  pad.addEventListener("touchmove", (e) => {
    e.preventDefault();
    if (!lastTouches || !e.touches.length) return;
    const now = e.timeStamp > 0 ? e.timeStamp : performance.now();
    const dt = Math.min(40, Math.max(4, now - lastEventTs || 8.33));
    lastEventTs = now;
    maxTouchCount = Math.max(maxTouchCount, e.touches.length);

    if (e.touches.length >= 2 && lastTouches.length >= 2) {
      isTwoFingerScrolling = true;
      const prevY = (lastTouches[0].y + lastTouches[1].y) / 2;
      const currY = (e.touches[0].y + e.touches[1].y) / 2;
      const dy = currY - prevY;
      movedDist += Math.abs(dy);
      scrollAccum += dy * state.scrollSpeed;
      const STEP_PX = 10;
      if (Math.abs(scrollAccum) >= STEP_PX) {
        const steps = Math.trunc(scrollAccum / STEP_PX);
        scrollAccum -= steps * STEP_PX;
        sendScrollDelta(steps * 120);
      }
    } else if (e.touches.length === 1 && lastTouches.length === 1 && !isTwoFingerScrolling) {
      const rawDx = e.touches[0].clientX - lastTouches[0].x;
      const rawDy = e.touches[0].clientY - lastTouches[0].y;
      const dist = Math.hypot(rawDx, rawDy);
      movedDist += dist;

      const instV = dist / dt;
      // 轻度 EMA 低通滤波消除触控芯片单帧采样抖动，同时延迟控制在 1 帧以内
      smoothVelocity = smoothVelocity * 0.35 + instV * 0.65;
      const gain = computeProMotionGain(smoothVelocity);

      pendingDx += rawDx * state.sensitivity * gain;
      pendingDy += rawDy * state.sensitivity * gain;

      // 120Hz 低延迟直发：达到 ~7.5ms 间隔立刻发包，规避 Safari 默认 60Hz rAF 攒帧抖动
      if (now - lastSendTs >= 7.5) {
        flushMove(now);
      } else if (rafId === null) {
        rafId = requestAnimationFrame(() => flushMove(performance.now()));
      }
    }
    lastTouches = snapshot(e.touches);
  }, { passive: false });

  pad.addEventListener("touchend", (e) => {
    e.preventDefault();
    flushMove(performance.now());
    const now = e.timeStamp > 0 ? e.timeStamp : performance.now();

    if (e.touches.length === 0) {
      const duration = now - touchStartTime;
      if (duration < 240 && movedDist < 12) {
        spawnTrackpadRipple(pad, tapPos.x, tapPos.y);
        if (maxTouchCount >= 2) {
          haptic(14);
          sendWS({ type: "click", button: "right" });
        } else {
          haptic(8);
          sendWS({ type: "click", button: "left" });
        }
      }
      lastTouches = null;
      maxTouchCount = 0;
      isTwoFingerScrolling = false;
      smoothVelocity = 0;
      scrollAccum = 0;
      remDx = 0;
      remDy = 0;
      pad.classList.remove("touching");
    } else {
      lastTouches = snapshot(e.touches);
      scrollAccum = 0;
    }
  }, { passive: false });

  pad.addEventListener("touchcancel", () => {
    lastTouches = null;
    maxTouchCount = 0;
    isTwoFingerScrolling = false;
    smoothVelocity = 0;
    scrollAccum = 0;
    remDx = 0;
    remDy = 0;
    pad.classList.remove("touching");
  });

  // 桌面浏览器预览时点击触控板也可触发双层涟漪体验
  pad.addEventListener("click", (e) => {
    if (e.detail > 0) {
      if (hint) hint.classList.add("faded");
      spawnTrackpadRipple(pad, e.clientX, e.clientY);
      sendWS({ type: "click", button: "left" });
    }
  });

  // 右侧极细单指滚轮轨
  const rail = document.getElementById("scrollRail");
  let railLastY = null;
  let railAccum = 0;

  rail.addEventListener("touchstart", (e) => {
    e.preventDefault();
    if (!e.touches.length) return;
    railLastY = e.touches[0].clientY;
    railAccum = 0;
    rail.classList.add("scrolling");
  }, { passive: false });

  rail.addEventListener("touchmove", (e) => {
    e.preventDefault();
    if (railLastY === null || !e.touches.length) return;
    const currY = e.touches[0].clientY;
    const dy = currY - railLastY;
    railLastY = currY;
    railAccum += dy * state.scrollSpeed;
    const STEP_PX = 9;
    if (Math.abs(railAccum) >= STEP_PX) {
      const steps = Math.trunc(railAccum / STEP_PX);
      railAccum -= steps * STEP_PX;
      sendScrollDelta(steps * 120);
    }
  }, { passive: false });

  const endRail = () => {
    railLastY = null;
    railAccum = 0;
    rail.classList.remove("scrolling");
  };
  rail.addEventListener("touchend", endRail);
  rail.addEventListener("touchcancel", endRail);

  // 唯一连体 4 键鼠标与媒体控制
  document.getElementById("btnLeftClick").onclick = (e) => {
    haptic(8);
    triggerButtonFx(e.currentTarget, e);
    sendWS({ type: "click", button: "left" });
  };
  document.getElementById("btnRightClick").onclick = (e) => {
    haptic(12);
    triggerButtonFx(e.currentTarget, e);
    sendWS({ type: "click", button: "right" });
  };
  document.getElementById("btnOpenKeyboard").onclick = (e) => {
    haptic(8);
    triggerButtonFx(e.currentTarget, e);
    openDrawer("drawerKeyboard");
  };
  document.getElementById("btnQuickVol").onclick = (e) => {
    haptic(8);
    triggerButtonFx(e.currentTarget, e);
    openDrawer("drawerVolume");
  };
}

// ============================================================================
// 8. 快捷 Hub + iOS 原生右推子页面（32 项 + 真实本机图标 & 离线品牌 SVG）
// ============================================================================

/**
 * 将后端下发的 config.json 按钮自动归入 3 个子页面桶（websites / apps / system），
 * 同时兼容旧版 quick_launch / daily / study 分类结构，确保老用户自定义配置无缝可用。
 */
function getBuckets() {
  const websites = [];
  const apps = [];
  const system = [];

  for (const cat of state.categories) {
    if (cat.id === "ppt") continue;
    for (const btn of cat.buttons || []) {
      if (btn.id === "boss_key" || btn.id === "lock_pc") continue;
      if (cat.id === "websites" || btn.action === "open_url") {
        websites.push(btn);
      } else if (cat.id === "apps" || btn.action === "launch_app") {
        apps.push(btn);
      } else {
        if (["play_pause", "prev_track", "next_track"].includes(btn.id)) continue;
        system.push(btn);
      }
    }
  }
  return { websites, apps, system };
}

function updateHubMeta() {
  const { websites, apps, system } = getBuckets();
  const webEl = document.getElementById("subWebMeta");
  const appEl = document.getElementById("subAppMeta");
  const sysEl = document.getElementById("subSysMeta");
  if (webEl) webEl.textContent = t("subWebMeta")(websites.length);
  if (appEl) appEl.textContent = t("subAppMeta")(apps.length);
  if (sysEl) sysEl.textContent = t("subSysMeta")(system.length);
}

function getButtonLabel(btn) {
  return I18N[state.lang].btnLabels[btn.id] || btn.label || btn.id;
}

function buildBrandIconElement(btn) {
  const box = document.createElement("span");
  box.className = "brand-icon-box";

  const fallbackSvg = BRAND_ICONS[btn.id] || (btn.icon ? null : BRAND_ICONS.default_bolt);

  // 桌面应用：优先请求本机提取的官方真实 .exe 图标，加载失败立即无痕降级离线品牌 SVG
  if (btn.action === "launch_app" && btn.app) {
    const img = document.createElement("img");
    img.alt = "";
    img.loading = "lazy";
    img.src = `/api/app-icon/${encodeURIComponent(btn.app)}${buildAuthQuery()}`;
    img.onerror = () => {
      if (fallbackSvg) {
        box.innerHTML = fallbackSvg;
      } else {
        box.innerHTML = BRAND_ICONS.default_bolt;
      }
    };
    box.appendChild(img);
    return box;
  }

  if (fallbackSvg) {
    box.innerHTML = fallbackSvg;
    return box;
  }

  // 向后兼容旧 config.json 用户自定义按钮 Emoji
  const glyph = document.createElement("span");
  glyph.className = "fallback-glyph";
  glyph.textContent = String(btn.icon).slice(0, 4);
  box.appendChild(glyph);
  return box;
}

function renderSubpageContent(key, animate = true) {
  const buckets = getBuckets();
  const items = buckets[key] || [];
  const titleMap = {
    websites: t("subWebTitle"),
    apps: t("subAppTitle"),
    system: t("subSysTitle"),
  };
  document.getElementById("subpageTitle").textContent = titleMap[key] || "";

  // 按 group 分组
  const groupsOrder = [];
  const groupsMap = new Map();
  items.forEach((btn) => {
    const gKey = btn.group || "other";
    if (!groupsMap.has(gKey)) {
      groupsMap.set(gKey, []);
      groupsOrder.push(gKey);
    }
    groupsMap.get(gKey).push(btn);
  });

  const body = document.getElementById("subpageBody");
  body.innerHTML = "";
  let idx = 0;

  groupsOrder.forEach((gKey) => {
    const sec = document.createElement("div");
    sec.className = "sub-group";

    const heading = document.createElement("div");
    heading.className = "sub-group-title";
    heading.textContent = I18N[state.lang].groupNames[gKey] || gKey;
    sec.appendChild(heading);

    const grid = document.createElement("div");
    grid.className = "sub-card-grid";

    groupsMap.get(gKey).forEach((btn) => {
      const card = document.createElement("button");
      card.type = "button";
      card.className = "sub-action-card fx-btn";
      if (animate) {
        card.style.animationDelay = `${Math.min(idx * 26, 280)}ms`;
      } else {
        card.style.animation = "none";
        card.style.opacity = "1";
      }
      idx += 1;

      card.appendChild(buildBrandIconElement(btn));
      const label = document.createElement("span");
      label.className = "sub-action-name";
      label.textContent = getButtonLabel(btn);
      card.appendChild(label);

      card.onclick = (e) => triggerButtonAction(btn.id, card, e, true);
      grid.appendChild(card);
    });

    sec.appendChild(grid);
    body.appendChild(sec);
  });
}

function openSubpage(key) {
  state.activeSubpage = key;
  renderSubpageContent(key, true);
  document.getElementById("rootPages").classList.add("pushed-back");
  const sub = document.getElementById("subpage");
  sub.classList.add("open");
  sub.setAttribute("aria-hidden", "false");
}

function closeSubpage() {
  state.activeSubpage = null;
  document.getElementById("rootPages").classList.remove("pushed-back");
  const sub = document.getElementById("subpage");
  sub.classList.remove("open");
  sub.setAttribute("aria-hidden", "true");
}

async function triggerButtonAction(buttonId, el = null, event = null, showCheck = false) {
  haptic(12);
  if (el) triggerButtonFx(el, event, { showCheck });
  try {
    const res = await apiFetch("/api/action", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ button_id: buttonId }),
    });
    showToast(res.message || t("toastDone"));
  } catch (err) {
    showToast(err.message);
  }
}

async function triggerQuickAction(quickKey, el = null, event = null) {
  haptic(10);
  if (el) triggerButtonFx(el, event);
  try {
    const res = await apiFetch("/api/action", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ quick: quickKey }),
    });
    showToast(res.message || t("toastDone"));
  } catch (err) {
    showToast(err.message);
  }
}

// ============================================================================
// 9. 文件传输 & 单行自动展开剪贴板
// ============================================================================

function formatSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function getExtLabel(name) {
  const parts = String(name || "").split(".");
  return parts.length > 1 ? parts.pop().toUpperCase().slice(0, 6) : "FILE";
}

async function refreshFiles() {
  const container = document.getElementById("fileList");
  if (!container) return;
  try {
    const data = await apiFetch("/api/files");
    container.innerHTML = "";
    if (!data.files || !data.files.length) {
      const empty = document.createElement("div");
      empty.className = "file-empty";
      empty.textContent = t("fEmpty");
      container.appendChild(empty);
      return;
    }

    const qs = buildAuthQuery();
    data.files.forEach((f) => {
      const row = document.createElement("a");
      row.className = "file-row fx-btn";
      row.href = `/api/files/${encodeURIComponent(f.name)}${qs}`;
      row.setAttribute("download", f.name);
      row.innerHTML = `
        <div class="file-info">
          <div class="file-name"></div>
          <div class="file-meta"></div>
        </div>
        <svg class="ic accent-text" viewBox="0 0 24 24"><path d="M12 4v12M7 11l5 5 5-5M4 20h16"/></svg>
      `;
      row.querySelector(".file-name").textContent = f.name;
      row.querySelector(".file-meta").textContent = `${formatSize(f.size)} · ${getExtLabel(f.name)}`;
      container.appendChild(row);
    });
  } catch {}
}

function bindFilesAndClipboard() {
  const clipArea = document.getElementById("clipText");
  const clipFoot = document.getElementById("clipFoot");

  const syncClipExpand = () => {
    const hasText = clipArea.value.trim().length > 0;
    clipArea.classList.toggle("expanded", hasText || document.activeElement === clipArea);
    clipFoot.classList.toggle("hidden", !hasText && document.activeElement !== clipArea);
  };
  clipArea.addEventListener("focus", syncClipExpand);
  clipArea.addEventListener("blur", () => setTimeout(syncClipExpand, 140));
  clipArea.addEventListener("input", syncClipExpand);

  document.getElementById("btnPullClip").onclick = async (e) => {
    haptic(8);
    triggerButtonFx(e.currentTarget, e);
    try {
      const data = await apiFetch("/api/clipboard");
      clipArea.value = data.text || "";
      syncClipExpand();
      showToast(data.text ? t("toastClipPulled") : t("toastClipEmpty"));
    } catch (err) {
      showToast(err.message);
    }
  };

  document.getElementById("btnPushClip").onclick = async (e) => {
    haptic(8);
    triggerButtonFx(e.currentTarget, e);
    try {
      await apiFetch("/api/clipboard", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: clipArea.value }),
      });
      showToast(t("toastClipPushed"));
    } catch (err) {
      showToast(err.message);
    }
  };

  document.getElementById("btnCopyLocal").onclick = async (e) => {
    if (!clipArea.value) return;
    triggerButtonFx(e.currentTarget, e);
    try {
      await navigator.clipboard.writeText(clipArea.value);
      showToast(t("toastClipCopied"));
    } catch {
      clipArea.select();
      document.execCommand("copy");
      showToast(t("toastClipCopied"));
    }
  };

  document.getElementById("btnClearClip").onclick = (e) => {
    triggerButtonFx(e.currentTarget, e);
    clipArea.value = "";
    syncClipExpand();
  };

  document.getElementById("btnRefreshFiles").onclick = (e) => {
    haptic(6);
    triggerButtonFx(e.currentTarget, e);
    refreshFiles();
  };

  document.getElementById("btnOpenUploads").onclick = async (e) => {
    haptic(8);
    triggerButtonFx(e.currentTarget, e);
    try {
      const res = await apiFetch("/api/open-uploads", { method: "POST" });
      showToast(res.message || t("toastDone"));
    } catch (err) {
      showToast(err.message);
    }
  };

  const fileInput = document.getElementById("fileInput");
  fileInput.onchange = async () => {
    const files = Array.from(fileInput.files || []);
    if (!files.length) return;
    const status = document.getElementById("uploadStatus");
    for (let i = 0; i < files.length; i++) {
      const f = files[i];
      status.textContent = t("toastUploading")(i + 1, files.length, f.name);
      const form = new FormData();
      form.append("file", f);
      try {
        const res = await apiFetch("/api/upload", { method: "POST", body: form });
        showToast(res.message || t("toastUploaded"));
      } catch (err) {
        showToast(err.message);
      }
    }
    status.textContent = t("toastUploaded");
    fileInput.value = "";
    refreshFiles();
  };
}

// ============================================================================
// 10. 弹幕、抽屉与设备管理（含移除二次确认）
// ============================================================================

function renderDanmakuPresets() {
  const wrap = document.getElementById("presetChips");
  if (!wrap) return;
  wrap.innerHTML = "";
  t("presets").forEach((text) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "chip fx-btn";
    btn.textContent = text;
    btn.onclick = (e) => {
      triggerButtonFx(btn, e);
      sendDanmaku(text);
    };
    wrap.appendChild(btn);
  });
}

async function sendDanmaku(text) {
  const clean = String(text || "").trim();
  if (!clean) return;
  haptic(12);
  const preview = document.getElementById("dmPreviewText");
  if (preview) {
    preview.textContent = clean;
    preview.style.color = state.danmakuColor;
  }
  try {
    const res = await apiFetch("/api/danmaku", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: clean, color: state.danmakuColor, size: 30 }),
    });
    showToast(res.message || t("toastDanmakuSent"));
  } catch (err) {
    showToast(err.message);
  }
}

function showConfirmRevoke(dev) {
  state.pendingRevoke = dev;
  document.getElementById("confirmTitle").textContent = t("confirmRevokeTitle");
  document.getElementById("confirmDesc").textContent = t("confirmRevokeDesc")(dev.name);
  document.getElementById("confirmMask").classList.remove("hidden");
}

function hideConfirmRevoke() {
  state.pendingRevoke = null;
  document.getElementById("confirmMask").classList.add("hidden");
}

async function refreshDevicesList() {
  const list = document.getElementById("devicesList");
  if (!list) return;
  try {
    const data = await apiFetch("/api/devices");
    const devices = data.devices || [];
    state.trustedCount = devices.length;
    updateSettingsUI();
    list.innerHTML = "";
    if (!devices.length) {
      const empty = document.createElement("div");
      empty.className = "file-empty";
      empty.textContent = t("devEmpty");
      list.appendChild(empty);
      return;
    }
    devices.forEach((dev) => {
      const row = document.createElement("div");
      row.className = "group-row";
      const isMe = dev.id && dev.id === data.current_device_id;
      const left = document.createElement("div");
      left.innerHTML = `<div style="font-weight:500"></div><div class="row-val mono" style="font-size:11.5px;margin-top:2px"></div>`;
      left.children[0].textContent = isMe ? `${dev.name} (${t("devCurrent")})` : dev.name;
      left.children[1].textContent = (dev.last_seen || dev.created_at || "").replace("T", " ");
      row.appendChild(left);

      if (!isMe) {
        const rev = document.createElement("button");
        rev.type = "button";
        rev.className = "text-btn danger-text fx-btn";
        rev.textContent = t("devRevoke");
        rev.onclick = (e) => {
          triggerButtonFx(rev, e);
          showConfirmRevoke(dev);
        };
        row.appendChild(rev);
      }
      list.appendChild(row);
    });
  } catch {}
}

function bindDrawers() {
  document.querySelectorAll(".sheet-backdrop").forEach((backdrop) => {
    backdrop.addEventListener("click", (e) => {
      if (e.target === backdrop) closeAllDrawers();
    });
  });
  document.querySelectorAll("[data-close-drawer]").forEach((btn) => {
    btn.onclick = (e) => {
      triggerButtonFx(btn, e);
      closeAllDrawers();
    };
  });

  document.getElementById("btnOpenPpt").onclick = (e) => {
    haptic(8);
    triggerButtonFx(e.currentTarget, e);
    openDrawer("drawerPpt");
  };
  document.getElementById("btnOpenDanmaku").onclick = (e) => {
    haptic(8);
    triggerButtonFx(e.currentTarget, e);
    openDrawer("drawerDanmaku");
  };
  document.getElementById("btnConnDetail").onclick = (e) => {
    haptic(8);
    triggerButtonFx(e.currentTarget, e);
    openDrawer("drawerConn");
  };

  document.querySelectorAll("[data-quick]").forEach((btn) => {
    btn.onclick = (e) => triggerQuickAction(btn.dataset.quick, btn, e);
  });
  document.querySelectorAll("[data-btn-id]").forEach((btn) => {
    btn.onclick = (e) => triggerButtonAction(btn.dataset.btnId, btn, e, btn.dataset.showCheck === "1");
  });

  // 隔空键盘（支持空文本直接回车）
  async function sendRemoteText(pressEnter, btnEl, ev) {
    const input = document.getElementById("remoteTypeInput");
    const text = input.value;
    if (!text && !pressEnter) return;
    haptic(8);
    if (btnEl) triggerButtonFx(btnEl, ev);
    try {
      await apiFetch("/api/type", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, press_enter: pressEnter }),
      });
      input.value = "";
      showToast(pressEnter ? t("toastTypedEnter") : t("toastTyped"));
    } catch (err) {
      showToast(err.message);
    }
  }
  document.getElementById("btnRemoteType").onclick = (e) => sendRemoteText(false, e.currentTarget, e);
  document.getElementById("btnRemoteTypeEnter").onclick = (e) => sendRemoteText(true, e.currentTarget, e);
  document.getElementById("remoteTypeInput").addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      sendRemoteText(true, null, null);
    }
  });

  // 弹幕色板与发送
  const dmInput = document.getElementById("danmakuInput");
  dmInput.oninput = () => {
    const preview = document.getElementById("dmPreviewText");
    if (preview) preview.textContent = dmInput.value.trim() || "LanDeck";
  };
  document.getElementById("btnSendDanmaku").onclick = (e) => {
    triggerButtonFx(e.currentTarget, e);
    sendDanmaku(dmInput.value);
    dmInput.value = "";
  };
  dmInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      sendDanmaku(dmInput.value);
      dmInput.value = "";
    }
  });
  document.querySelectorAll("#colorPicker .swatch").forEach((sw) => {
    sw.onclick = () => {
      document.querySelectorAll("#colorPicker .swatch").forEach((x) => x.classList.remove("active"));
      sw.classList.add("active");
      state.danmakuColor = sw.dataset.color;
      const preview = document.getElementById("dmPreviewText");
      if (preview) preview.style.color = state.danmakuColor;
    };
  });

  // 连接详情抽屉
  document.getElementById("btnConnReconnect").onclick = (e) => {
    triggerButtonFx(e.currentTarget, e);
    closeAllDrawers();
    loadConfig();
  };
  document.getElementById("btnConnRepair").onclick = (e) => {
    triggerButtonFx(e.currentTarget, e);
    closeAllDrawers();
    showPairOverlay(true, true);
  };

  // 移除设备二次确认弹层
  document.getElementById("btnConfirmCancel").onclick = hideConfirmRevoke;
  document.getElementById("confirmMask").addEventListener("click", (e) => {
    if (e.target === e.currentTarget) hideConfirmRevoke();
  });
  document.getElementById("btnConfirmOk").onclick = async () => {
    const dev = state.pendingRevoke;
    hideConfirmRevoke();
    if (!dev) return;
    try {
      await apiFetch(`/api/devices/${encodeURIComponent(dev.id)}`, { method: "DELETE" });
      showToast(t("toastRevoked"));
      refreshDevicesList();
    } catch (err) {
      showToast(err.message);
    }
  };
}

// ============================================================================
// 11. 导航滑行胶囊、子页面边缘右滑返回 & 设置页绑定
// ============================================================================

function updateSettingsUI() {
  const hostEl = document.getElementById("setHostVal");
  if (hostEl) hostEl.textContent = state.mdnsHost || state.hostname;

  const connEl = document.getElementById("setConnVal");
  if (connEl) {
    connEl.textContent =
      state.wsStatus === "online"
        ? t("stateOnline")
        : state.wsStatus === "offline"
          ? t("stateOffline")
          : t("stateConnecting");
    connEl.className = "row-val " + (state.wsStatus === "online" ? "ok-text" : state.wsStatus === "offline" ? "danger-text" : "");
  }

  const countEl = document.getElementById("setDevCount");
  if (countEl) countEl.textContent = String(state.trustedCount);

  const sensSlider = document.getElementById("sensSlider");
  const sensVal = document.getElementById("sensVal");
  if (sensSlider) sensSlider.value = String(state.sensitivity);
  if (sensVal) sensVal.textContent = state.sensitivity.toFixed(1);

  const scrollSlider = document.getElementById("scrollSlider");
  const scrollVal = document.getElementById("scrollVal");
  if (scrollSlider) scrollSlider.value = String(state.scrollSpeed);
  if (scrollVal) scrollVal.textContent = state.scrollSpeed.toFixed(1);

  const railVal = document.getElementById("setRailVal");
  if (railVal) {
    railVal.textContent = state.showScrollRail ? t("stOn") : t("stOff");
    railVal.className = "row-val " + (state.showScrollRail ? "accent-text" : "");
  }
  const railEl = document.getElementById("scrollRail");
  if (railEl) railEl.classList.toggle("hidden", !state.showScrollRail);

  const verEl = document.getElementById("setVerVal");
  if (verEl) verEl.textContent = `v${state.version}`;
}

function switchTab(idx) {
  state.activeTabIdx = idx;
  closeSubpage();
  const navItems = document.querySelectorAll(".bottom-nav .nav-item");
  const pages = document.querySelectorAll(".root-pages .page");
  navItems.forEach((btn, i) => btn.classList.toggle("active", i === idx));
  pages.forEach((p, i) => p.classList.toggle("active", i === idx));

  // 动效 #5：底栏胶囊平滑滑行
  const pill = document.getElementById("navPill");
  if (pill) pill.style.transform = `translateX(calc(${idx * 100}% + ${idx * 12}px))`;

  if (idx === 2) refreshFiles();
}

function bindNavigationAndSettings() {
  document.querySelectorAll(".bottom-nav .nav-item").forEach((btn) => {
    btn.onclick = () => {
      haptic(6);
      switchTab(Number(btn.dataset.tabIdx || 0));
    };
  });

  // 快捷 Hub 3 大子页面入口
  document.querySelectorAll("[data-open-sub]").forEach((btn) => {
    btn.onclick = (e) => {
      haptic(8);
      triggerButtonFx(btn, e);
      openSubpage(btn.dataset.openSub);
    };
  });
  document.getElementById("btnSubBack").onclick = (e) => {
    haptic(6);
    triggerButtonFx(e.currentTarget, e);
    closeSubpage();
  };

  // 子页面左侧边缘右滑返回手势（仅在距左边缘 <=32px 处起手且右滑 >55px 时触发，避免与纵向滚动冲突）
  const subEl = document.getElementById("subpage");
  let swipeStartX = null;
  let swipeStartY = null;
  subEl.addEventListener("touchstart", (e) => {
    if (!state.activeSubpage || e.touches.length !== 1) return;
    const x = e.touches[0].clientX;
    if (x <= 32) {
      swipeStartX = x;
      swipeStartY = e.touches[0].clientY;
    } else {
      swipeStartX = null;
    }
  }, { passive: true });
  subEl.addEventListener("touchend", (e) => {
    if (swipeStartX === null || !e.changedTouches.length) return;
    const dx = e.changedTouches[0].clientX - swipeStartX;
    const dy = Math.abs(e.changedTouches[0].clientY - swipeStartY);
    if (dx > 55 && dy < 70) closeSubpage();
    swipeStartX = null;
  }, { passive: true });

  document.getElementById("btnOfflineRetry").onclick = (e) => {
    haptic(8);
    triggerButtonFx(e.currentTarget, e);
    loadConfig();
  };

  // 设置页交互
  document.getElementById("btnSetReconnect").onclick = (e) => {
    haptic(8);
    triggerButtonFx(e.currentTarget, e);
    loadConfig();
  };
  document.getElementById("btnSetManualPin").onclick = (e) => {
    haptic(8);
    triggerButtonFx(e.currentTarget, e);
    showPairOverlay(true, true);
  };
  document.getElementById("btnOpenDevices").onclick = (e) => {
    haptic(8);
    triggerButtonFx(e.currentTarget, e);
    openDrawer("drawerDevices");
  };

  document.getElementById("sensSlider").oninput = (e) => {
    state.sensitivity = parseFloat(e.target.value);
    localStorage.setItem("landeck_sens_v2", String(state.sensitivity));
    updateSettingsUI();
  };
  document.getElementById("btnResetSens").onclick = (e) => {
    haptic(8);
    triggerButtonFx(e.currentTarget, e);
    state.sensitivity = DEFAULT_SENSITIVITY;
    localStorage.setItem("landeck_sens_v2", String(state.sensitivity));
    updateSettingsUI();
    showToast(t("toastSensReset"));
  };

  document.getElementById("scrollSlider").oninput = (e) => {
    state.scrollSpeed = parseFloat(e.target.value);
    localStorage.setItem("landeck_scroll_speed", String(state.scrollSpeed));
    updateSettingsUI();
  };

  document.getElementById("btnToggleRail").onclick = (e) => {
    haptic(8);
    triggerButtonFx(e.currentTarget, e);
    state.showScrollRail = !state.showScrollRail;
    localStorage.setItem("landeck_scroll_rail", state.showScrollRail ? "1" : "0");
    updateSettingsUI();
  };

  document.querySelectorAll("[data-theme-opt]").forEach((btn) => {
    btn.onclick = (e) => {
      haptic(6);
      triggerButtonFx(btn, e);
      applyThemeMode(btn.dataset.themeOpt);
    };
  });

  document.querySelectorAll("[data-lang-opt]").forEach((btn) => {
    btn.onclick = (e) => {
      haptic(6);
      triggerButtonFx(btn, e);
      applyLangMode(btn.dataset.langOpt);
    };
  });

  // 4 位数字配对盘（透明 input 覆盖整个框体，稳定唤起 iOS 数字键盘）
  const pinInput = document.getElementById("pinInput");
  pinInput.oninput = async () => {
    const clean = pinInput.value.replace(/\D/g, "").slice(0, 4);
    pinInput.value = clean;
    renderPinBoxes(clean);
    if (clean.length === 4) {
      const ok = await exchangePinForToken(clean);
      if (ok) await loadConfig();
    }
  };
  document.getElementById("btnSubmitPin").onclick = async (e) => {
    triggerButtonFx(e.currentTarget, e);
    const ok = await exchangePinForToken(pinInput.value);
    if (ok) await loadConfig();
  };
  document.getElementById("btnCancelPair").onclick = () => showPairOverlay(false);

  // iOS Safari 软键盘视口适配
  if (window.visualViewport) {
    const shell = document.getElementById("appShell");
    const syncViewport = () => {
      if (window.innerWidth < 520) {
        shell.style.height = `${Math.round(window.visualViewport.height)}px`;
      } else {
        shell.style.height = "";
      }
    };
    window.visualViewport.addEventListener("resize", syncViewport);
  }
}

// ============================================================================
// 启动
// ============================================================================

initPreferences();
bindNavigationAndSettings();
bindTrackpad();
bindDrawers();
bindFilesAndClipboard();
updateSettingsUI();
bootstrapAuth();
