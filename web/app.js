// ============================================================================
// LanDeck v1.2.0 Mobile PWA Controller
// - Living Dynamic Island: SMTC Album Art & Controls, Mic Orange Dot, Download Speed Satellite,
//   Zero-Lock Clipboard Handoff, Experimental PC Notification Mirror & Shutdown Countdown
// - True WASAPI Volume & Conditional WMI Brightness Sliders + Owner Power Control Drawer
// - ProMotion 120Hz Trackpad + Zero-Filter Canvas + Floating Micro-Optical Bottom Nav Capsule
// ============================================================================

const DEFAULT_SENSITIVITY = 2.2;
const DEFAULT_SCROLL_SPEED = 1.2;

// 当前前端页面打包指纹（由服务端动态注入 <meta name="landeck-build">）
const CLIENT_BUILD = (() => {
  const meta = document.querySelector('meta[name="landeck-build"]');
  const val = meta ? (meta.getAttribute("content") || "").trim() : "";
  return val && val !== "__ASSET_HASH__" ? val : "";
})();

let _assetReloadPending = false;
let _lastVersionProbeAt = 0;

const state = {
  token: "",
  legacyPin: "",
  authMode: "none",
  role: "owner",                  // "owner" | "guest"
  deviceId: null,
  hostname: "Windows",
  mdnsHost: "",
  activeWindow: "",
  version: "1.2.0",
  trustedCount: 0,
  uploadDirDisplay: "Downloads\\LanDeck",
  latestUpload: null,
  danmakuAvailable: true,
  brightnessSupported: false,
  categories: [],
  ws: null,
  wsStatus: "connecting",         // online | connecting | offline
  wsReconnectTimer: null,
  themeMode: "light",
  langMode: "zh",
  lang: "zh",
  sensitivity: DEFAULT_SENSITIVITY,
  scrollSpeed: DEFAULT_SCROLL_SPEED,
  naturalScroll: true,            // true = 自然滚动（默认）, false = 传统滚动
  buttonsTop: false,              // true = 按键栏置顶（鼠标模式）, false = 底部（默认）
  showScrollRail: true,
  islandPref: "multi",            // "multi" | "mini"
  autoSyncClip: true,             // true = 自动接收电脑 Ctrl+C 剪贴板接力（默认开启）
  islandExpanded: false,
  islandToast: null,              // P0: { msg, isErr, isCharge } | null
  islandToastTimer: null,
  islandBanner: null,             // P1: { kind: "clip"|"notif", title, body, text } | null
  islandBannerTimer: null,
  netSatActive: false,            // 高速下载网速岛迟滞状态 (>=1MB/s 弹出, <0.3MB/s 持续3s收回)
  netLowSince: 0,
  filePulseActive: false,
  filePulseTimer: null,
  prevBatteryPlugged: null,
  isDragging: false,
  mediaPosRefTs: 0,
  mediaPosRefSec: 0,
  sysStatus: {
    cpu_pct: 0,
    mem_pct: 0,
    mem_used_gb: 0,
    mem_total_gb: 0,
    battery_pct: null,
    battery_plugged: null,
    net_down_kbps: 0,
    net_up_kbps: 0,
    net_down_mbps: 0,
    net_up_mbps: 0,
    active_window: "",
    active_process: "",
    scene: "desktop",
    scene_app: "desktop",
    media_active: false,
    volume_pct: 50,
    muted: false,
    mic_active: false,
    mic_app: "",
    mic_muted: false,
    brightness_supported: false,
    brightness_pct: null,
    media: null,
    shutdown_at: null,
  },
  danmakuColor: "#2878E5",
  lockoutTimer: null,
  activePageId: "page-control",
  activeSubpage: null,
  pendingConfirmAction: null,     // { kind: "revoke", dev } | { kind: "power", action }
  pairingBusy: false,
};

// ============================================================================
// 1. 全量中英文双语字典 (i18n)
// ============================================================================

const I18N = {
  zh: {
    statusOnline: (h) => `${h} · 已连接`,
    statusConnecting: (h) => `${h} · 连接中`,
    statusOffline: (h) => `${h} · 已断开`,
    islandConnecting: "连接中",
    islandOffline: "已断开 · 重连",
    islandCollapse: "收起 ▴",
    islandDetail: "连接详情 ›",
    expRam: "内存",
    expBat: "电量",
    expNet: "网速",
    expState: "状态",
    expCharging: "充电中",
    expOnBat: "电池供电",
    expOnline: "在线",
    expLan: "局域网直连",
    diDragging: "拖拽中",
    diChargeStart: (p) => `已接入电源 · ${p}%`,
    sceneNames: {
      music: "音乐播放",
      video: "正在观影",
      coding: "代码开发",
      chat: "聊天通讯",
      ppt: "演讲演示",
      game: "性能模式",
      browser: "网页浏览",
      desktop: "电脑在线",
    },
    sceneShort: {
      music: "音乐",
      video: "视频",
      coding: "开发",
      chat: "聊天",
      ppt: "演示",
      game: "游戏",
      browser: "浏览",
      desktop: "在线",
    },
    diActPrev: "上一首",
    diActPlay: "播放/暂停",
    diActNext: "下一首",
    diActMute: "静音",
    diActFull: "全屏",
    diActSave: "保存",
    diActSwitch: "切窗",
    diActType: "隔空回复",
    diActPullClip: "拉剪贴板",
    diActPushClip: "发剪贴板",
    diActBoss: "老板键",
    diActRefresh: "刷新",
    diActNewTab: "新标签",
    diActCloseTab: "关标签",
    offlineMsg: "连接已断开，按键暂不可用",
    retryNow: "立即重连",
    tpHint: "单指移动 · 双指滚动 · 双击按住拖",
    mLeft: "左键",
    mRight: "右键",
    nControl: "控制",
    nShort: "快捷",
    nFile: "文件",
    nGuestFile: "快传",
    nGuestDm: "弹幕",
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
    fSaveTo: "保存到电脑：",
    fDir: "电脑共享文件",
    fOpenDir: "打开电脑目录",
    fRef: "刷新",
    fEmpty: (dir) => `暂无文件，将文件放入电脑 ${dir} 即可下载`,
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
    stRefreshUI: "刷新到最新界面",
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
    stScrollDir: "滚动方向",
    stScrollNatural: "自然滚动（默认）",
    stScrollClassic: "传统滚动",
    stBtnPos: "按键栏位置",
    stBtnBottom: "底部（默认）",
    stBtnTop: "顶部（鼠标模式）",
    stRail: "右侧单指滚轮条",
    stIslandMode: "顶部电脑灵动岛",
    stIslandMulti: "多岛并存",
    stIslandMini: "极简微缩",
    stAutoClip: "自动同步电脑剪贴板",
    stOn: "开启",
    stOff: "关闭",
    volBrightTitle: "音量与亮度",
    sysVol: "系统音量",
    sysBright: "屏幕亮度",
    volUnmute: "已静音",
    micUsing: (app) => `麦克风使用中 · ${app || "应用"}`,
    micMuteBtn: "一键闭麦",
    micMutedBtn: "已闭麦",
    clipBannerTitle: "电脑刚复制了内容",
    notifBannerTitle: (app) => `${app || "电脑"} · 系统通知`,
    powerTitle: "电源管理",
    pwScheduled: "已设定定时关机",
    pwCountdownShort: (mmss) => `定时关机 ${mmss}`,
    pwCancel: "取消定时",
    pwCancelShort: "取消",
    pwSecQuick: "屏幕与锁定（即时生效）",
    pwScreenOff: "息屏",
    pwScreenWake: "亮屏唤醒",
    pwLock: "锁屏",
    pwSecTimer: "定时关机（灵动岛实时倒计时）",
    pwMin15: "15 分钟",
    pwMin30: "30 分钟",
    pwMin60: "60 分钟",
    pwSecDanger: "系统电源（需二次确认）",
    pwSleep: "睡眠",
    pwRestart: "重启",
    pwShutdown: "立即关机",
    pwConfirmTitle: (label) => `确认执行「${label}」？`,
    pwConfirmDesc: (label) => `请确认已保存电脑上的文档与工作进度，确定要立即执行「${label}」吗？`,
    pwConfirmOk: "确认执行",
    pwSubGroup: "电源与定时关机",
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
    pairWaiting: "等待电脑端确认…",
    pairRejected: "电脑端已拒绝此次连接",
    guestBadge: "访客模式",
    guestDesc: "当前为访客权限：仅支持发弹幕和传文件，无法操控电脑键鼠",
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
    toastUploaded: (dir) => `已存至 ${dir}`,
    toastDanmakuSent: "弹幕已发射",
    toastPaired: "绑定成功，后续打开将自动重连",
    toastGuestPaired: "已进入访客模式（仅弹幕与快传）",
    toastSensReset: "已恢复推荐灵敏度 2.2",
    toastRevoked: "已移除该设备授权",
    toastUiUpdating: "发现新版界面，正在自动刷新…",
    toastRoleSwitched: (r) => r === "guest" ? "电脑已将本机切换为访客模式" : "电脑已恢复本机主人权限",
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
    islandConnecting: "Connecting",
    islandOffline: "Offline · Retry",
    islandCollapse: "Hide ▴",
    islandDetail: "Details ›",
    expRam: "RAM",
    expBat: "Battery",
    expNet: "Network",
    expState: "Status",
    expCharging: "Charging",
    expOnBat: "On Battery",
    expOnline: "Online",
    expLan: "Direct LAN",
    diDragging: "Dragging",
    diChargeStart: (p) => `Charging · ${p}%`,
    sceneNames: {
      music: "Now Playing",
      video: "Watching",
      coding: "Coding",
      chat: "Messaging",
      ppt: "Presenting",
      game: "Performance",
      browser: "Browsing",
      desktop: "PC Online",
    },
    sceneShort: {
      music: "Music",
      video: "Video",
      coding: "Dev",
      chat: "Chat",
      ppt: "Slides",
      game: "Game",
      browser: "Web",
      desktop: "Online",
    },
    diActPrev: "Prev",
    diActPlay: "Play/Pause",
    diActNext: "Next",
    diActMute: "Mute",
    diActFull: "Fullscreen",
    diActSave: "Save",
    diActSwitch: "Switch",
    diActType: "Reply",
    diActPullClip: "Pull Clip",
    diActPushClip: "Send Clip",
    diActBoss: "Boss Key",
    diActRefresh: "Refresh",
    diActNewTab: "New Tab",
    diActCloseTab: "Close Tab",
    offlineMsg: "Disconnected · controls unavailable",
    retryNow: "Reconnect",
    tpHint: "Move · 2-Finger Scroll · Tap-Hold Drag",
    mLeft: "Left",
    mRight: "Right",
    nControl: "Control",
    nShort: "Shortcuts",
    nFile: "Files",
    nGuestFile: "Transfer",
    nGuestDm: "Danmaku",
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
    fSaveTo: "Saved to PC: ",
    fDir: "PC Shared Folder",
    fOpenDir: "Reveal on PC",
    fRef: "Refresh",
    fEmpty: (dir) => `No files yet. Drop files into ${dir} on PC to download.`,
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
    stRefreshUI: "Refresh Latest UI",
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
    stScrollDir: "Scroll Direction",
    stScrollNatural: "Natural (Default)",
    stScrollClassic: "Traditional",
    stBtnPos: "Button Bar Position",
    stBtnBottom: "Bottom (Default)",
    stBtnTop: "Top (Mouse Mode)",
    stRail: "Right Scroll Rail",
    stIslandMode: "PC Dynamic Island",
    stIslandMulti: "Multi-Island",
    stIslandMini: "Minimal Pill",
    stAutoClip: "Auto-Sync PC Clipboard",
    stOn: "On",
    stOff: "Off",
    volBrightTitle: "Volume & Brightness",
    sysVol: "System Volume",
    sysBright: "Display Brightness",
    volUnmute: "Muted",
    micUsing: (app) => `Mic Active · ${app || "App"}`,
    micMuteBtn: "Mute Mic",
    micMutedBtn: "Mic Muted",
    clipBannerTitle: "Copied on PC",
    notifBannerTitle: (app) => `${app || "PC"} · Notification`,
    powerTitle: "Power Control",
    pwScheduled: "Shutdown Scheduled",
    pwCountdownShort: (mmss) => `Shutdown ${mmss}`,
    pwCancel: "Cancel Timer",
    pwCancelShort: "Cancel",
    pwSecQuick: "Display & Lock (Instant)",
    pwScreenOff: "Display Off",
    pwScreenWake: "Wake Display",
    pwLock: "Lock PC",
    pwSecTimer: "Scheduled Shutdown (Live Island Countdown)",
    pwMin15: "15 min",
    pwMin30: "30 min",
    pwMin60: "60 min",
    pwSecDanger: "System Power (Confirm Required)",
    pwSleep: "Sleep",
    pwRestart: "Restart",
    pwShutdown: "Shut Down",
    pwConfirmTitle: (label) => `Confirm "${label}"?`,
    pwConfirmDesc: (label) => `Please make sure all work on your PC is saved before executing "${label}".`,
    pwConfirmOk: "Confirm",
    pwSubGroup: "Power & Timer",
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
    pairWaiting: "Waiting for PC approval…",
    pairRejected: "Connection declined on PC",
    guestBadge: "Guest Mode",
    guestDesc: "Guest access: Danmaku & file transfer only. Mouse & keyboard disabled.",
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
    toastUploaded: (dir) => `Saved to ${dir}`,
    toastDanmakuSent: "Danmaku sent",
    toastPaired: "Device trusted · auto-connect enabled",
    toastGuestPaired: "Connected in Guest Mode",
    toastSensReset: "Reset sensitivity to 2.2",
    toastRevoked: "Device removed",
    toastUiUpdating: "New UI detected, refreshing…",
    toastRoleSwitched: (r) => r === "guest" ? "Switched to Guest Mode by PC" : "Owner access restored by PC",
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
// 2. 100% 离线品牌 SVG 图标字典
// ============================================================================

const BRAND_ICONS = {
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
// 3. Apple 物理动效 + 多岛联动电脑灵动岛引擎
// ============================================================================

function haptic(ms = 10) {
  if (navigator.vibrate) {
    try { navigator.vibrate(ms); } catch {}
  }
}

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

function formatNetRate(kbps) {
  const v = Number(kbps || 0);
  if (v >= 1024) return `${(v / 1024).toFixed(1)}M`;
  if (v >= 10) return `${Math.round(v)}K`;
  return "0K";
}

const SCENE_VISUALS = {
  music: {
    color: "#FF375F",
    bg: "rgba(255, 55, 95, 0.22)",
    icon: '<svg class="spin-slow" viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="#FF375F" stroke-width="2"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="2.5" fill="#FF375F"/></svg>',
    expIcon: '<svg class="spin-slow" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="#FF375F" stroke-width="1.8"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="2.6" fill="#FF375F"/></svg>',
  },
  video: {
    color: "#FB7299",
    bg: "rgba(251, 114, 153, 0.22)",
    icon: '<svg viewBox="0 0 24 24" width="12" height="12" fill="#FB7299"><polygon points="6 4 20 12 6 20 6 4"/></svg>',
    expIcon: '<svg viewBox="0 0 24 24" width="18" height="18" fill="#FB7299"><polygon points="6 4 20 12 6 20 6 4"/></svg>',
  },
  coding: {
    color: "#38BDF8",
    bg: "rgba(56, 189, 248, 0.20)",
    icon: '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="#38BDF8" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><polyline points="8 6 2 12 8 18"/><polyline points="16 6 22 12 16 18"/></svg>',
    expIcon: '<svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="#38BDF8" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><polyline points="8 6 2 12 8 18"/><polyline points="16 6 22 12 16 18"/></svg>',
  },
  chat: {
    color: "#34C759",
    bg: "rgba(52, 199, 89, 0.22)",
    icon: '<svg viewBox="0 0 24 24" width="12" height="12" fill="#34C759"><path d="M21 14a2 2 0 0 1-2 2H8l-5 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>',
    expIcon: '<svg viewBox="0 0 24 24" width="18" height="18" fill="#34C759"><path d="M21 14a2 2 0 0 1-2 2H8l-5 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>',
  },
  ppt: {
    color: "#FF9F0A",
    bg: "rgba(255, 159, 10, 0.22)",
    icon: '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="#FF9F0A" stroke-width="2" stroke-linecap="round"><rect x="2" y="3" width="20" height="14" rx="2"/><line x1="8" y1="21" x2="16" y2="21"/><line x1="12" y1="17" x2="12" y2="21"/></svg>',
    expIcon: '<svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="#FF9F0A" stroke-width="1.8" stroke-linecap="round"><rect x="2" y="3" width="20" height="14" rx="2"/><line x1="8" y1="21" x2="16" y2="21"/><line x1="12" y1="17" x2="12" y2="21"/></svg>',
  },
  game: {
    color: "#A78BFA",
    bg: "rgba(167, 139, 250, 0.22)",
    icon: '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="#A78BFA" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="7" width="20" height="11" rx="4"/><path d="M6 12h4M8 10v4"/><circle cx="15.5" cy="11.5" r="0.8" fill="#A78BFA"/><circle cx="17.5" cy="13.5" r="0.8" fill="#A78BFA"/></svg>',
    expIcon: '<svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="#A78BFA" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="7" width="20" height="11" rx="4"/><path d="M6 12h4M8 10v4"/><circle cx="15.5" cy="11.5" r="1" fill="#A78BFA"/><circle cx="17.5" cy="13.5" r="1" fill="#A78BFA"/></svg>',
  },
  browser: {
    color: "#5B9BFF",
    bg: "rgba(91, 155, 255, 0.22)",
    icon: '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="#5B9BFF" stroke-width="2"><circle cx="12" cy="12" r="9"/><line x1="3" y1="12" x2="21" y2="12"/><path d="M12 3a13 13 0 0 1 3.5 9 13 13 0 0 1-3.5 9 13 13 0 0 1-3.5-9A13 13 0 0 1 12 3Z"/></svg>',
    expIcon: '<svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="#5B9BFF" stroke-width="1.8"><circle cx="12" cy="12" r="9"/><line x1="3" y1="12" x2="21" y2="12"/><path d="M12 3a13 13 0 0 1 3.5 9 13 13 0 0 1-3.5 9 13 13 0 0 1-3.5-9A13 13 0 0 1 12 3Z"/></svg>',
  },
  desktop: {
    color: "#34C759",
    bg: "rgba(52, 199, 89, 0.20)",
    icon: '<span class="island-dot online"></span>',
    expIcon: '<svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="#34C759" stroke-width="1.8" stroke-linecap="round"><rect x="3" y="4" width="18" height="13" rx="2.5"/><line x1="8" y1="21" x2="16" y2="21"/><line x1="12" y1="17" x2="12" y2="21"/></svg>',
  },
};

function buildExpandedMetricsHtml(s, showNet = false) {
  const thirdLabel = showNet
    ? t("expNet")
    : (s.battery_pct !== null && s.battery_pct !== undefined ? t("expBat") : t("expNet"));
  let thirdVal = "";
  let thirdSub = "";
  let thirdColor = "#F5F5F7";

  if (!showNet && s.battery_pct !== null && s.battery_pct !== undefined) {
    const bolt = s.battery_plugged
      ? ' <svg viewBox="0 0 16 16" width="10" height="10" fill="currentColor" style="vertical-align:-1px"><path d="M9.5 1.5 3.5 9h4l-1 5.5 6-7.5h-4l1-5.5Z"/></svg>'
      : "";
    thirdVal = `${s.battery_pct}%${bolt}`;
    thirdSub = s.battery_plugged ? t("expCharging") : t("expOnBat");
    thirdColor = s.battery_plugged ? "#34C759" : (s.battery_pct < 20 ? "#FF9F0A" : "#F5F5F7");
  } else {
    thirdVal = `↓${formatNetRate(s.net_down_kbps)}`;
    thirdSub = `↑${formatNetRate(s.net_up_kbps)}`;
    thirdColor = "#38BDF8";
  }

  return `
    <div class="di-metrics-grid">
      <div class="di-metric-cell">
        <div class="di-metric-k">CPU</div>
        <div class="di-metric-v mono" id="diLiveCpu" style="color:#5B9BFF">${s.cpu_pct ?? 0}%</div>
      </div>
      <div class="di-metric-cell">
        <div class="di-metric-k">${t("expRam")}</div>
        <div class="di-metric-v mono" id="diLiveMem">${s.mem_pct ?? 0}%</div>
        <div class="di-metric-sub mono" id="diLiveMemSub">${s.mem_total_gb > 0 ? `${s.mem_used_gb}/${s.mem_total_gb}G` : ""}</div>
      </div>
      <div class="di-metric-cell">
        <div class="di-metric-k">${thirdLabel}</div>
        <div class="di-metric-v mono" id="diLiveThird" style="color:${thirdColor}">${thirdVal}</div>
        <div class="di-metric-sub mono" id="diLiveThirdSub">${thirdSub}</div>
      </div>
    </div>
  `;
}

function formatMediaTime(sec) {
  const s = Math.max(0, Math.floor(Number(sec || 0)));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${m}:${String(r).padStart(2, "0")}`;
}

function formatCountdown(shutdownAt) {
  if (!shutdownAt) return "";
  const rem = Math.max(0, Math.ceil(Number(shutdownAt) - Date.now() / 1000));
  if (rem <= 0) return "";
  const h = Math.floor(rem / 3600);
  const m = Math.floor((rem % 3600) / 60);
  const s = rem % 60;
  if (h > 0) return `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

function getMediaThumbUrl(hash) {
  if (!hash) return "";
  const auth = buildAuthQuery();
  const sep = auth ? "&" : "?";
  return `/api/media/thumbnail${auth}${sep}h=${encodeURIComponent(hash)}`;
}

function getLiveMediaPos(media) {
  if (!media) return 0;
  let pos = Number(media.position_s || 0);
  if (media.status === "playing" && state.mediaPosRefTs > 0) {
    pos = state.mediaPosRefSec + (Date.now() - state.mediaPosRefTs) / 1000;
  }
  const dur = Number(media.duration_s || 0);
  return dur > 0 ? Math.min(dur, Math.max(0, pos)) : Math.max(0, pos);
}

function updateDownloadHysteresis(downMbps) {
  const now = Date.now();
  const speed = Number(downMbps || 0);
  if (speed >= 1.0) {
    state.netSatActive = true;
    state.netLowSince = 0;
  } else if (state.netSatActive) {
    if (speed < 0.3) {
      if (!state.netLowSince) state.netLowSince = now;
      else if (now - state.netLowSince >= 3000) {
        state.netSatActive = false;
        state.netLowSince = 0;
      }
    } else {
      state.netLowSince = 0;
    }
  }
}

function escapeHtml(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function buildSmtcCardHtml(media) {
  const title = escapeHtml(media.title || media.app_name || "媒体");
  const subParts = [media.artist, media.app_name].filter(Boolean).map(escapeHtml);
  const sub = subParts.join(" · ") || "Windows Media";
  const isPlaying = media.status === "playing";
  const thumbUrl = media.thumbnail_hash ? getMediaThumbUrl(media.thumbnail_hash) : "";
  const artInner = thumbUrl
    ? `<img src="${thumbUrl}" alt="" onerror="this.remove()" />`
    : '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="#FFFFFF" stroke-width="2" stroke-linecap="round"><path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/></svg>';
  const pos = getLiveMediaPos(media);
  const dur = Number(media.duration_s || 0);
  const pct = dur > 0 ? Math.min(100, Math.max(0, (pos / dur) * 100)) : 0;
  const playSvg = isPlaying
    ? '<svg viewBox="0 0 24 24" width="15" height="15" fill="currentColor"><rect x="6" y="4" width="4" height="16" rx="1"/><rect x="14" y="4" width="4" height="16" rx="1"/></svg>'
    : '<svg viewBox="0 0 24 24" width="15" height="15" fill="currentColor"><polygon points="6 4 20 12 6 20 6 4"/></svg>';

  return `
    <div class="di-smtc-card">
      <div class="di-smtc-top">
        <div class="di-smtc-art">${artInner}</div>
        <div class="di-smtc-info">
          <div class="di-smtc-title">${title}</div>
          <div class="di-smtc-sub">${sub}</div>
        </div>
        ${isPlaying ? '<span class="eq-bars" style="--eq-color:#FF6B8A"><span class="b1"></span><span class="b2"></span><span class="b3"></span><span class="b4"></span></span>' : ""}
      </div>
      ${dur > 0 ? `
      <div class="di-smtc-prog-wrap">
        <div class="di-smtc-bar"><div class="di-smtc-fill" id="diSmtcFill" style="width:${pct.toFixed(1)}%"></div></div>
        <div class="di-smtc-times mono"><span id="diSmtcPos">${formatMediaTime(pos)}</span><span>${formatMediaTime(dur)}</span></div>
      </div>` : ""}
      <div class="di-smtc-ctrls">
        <button class="di-smtc-btn" data-di-media="prev" type="button" aria-label="Previous">
          <svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor"><polygon points="19 20 9 12 19 4 19 20"/><rect x="5" y="5" width="2.2" height="14" rx="1"/></svg>
        </button>
        <button class="di-smtc-btn play-main" data-di-media="play_pause" type="button" aria-label="Play/Pause">${playSvg}</button>
        <button class="di-smtc-btn" data-di-media="next" type="button" aria-label="Next">
          <svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor"><polygon points="5 4 15 12 5 20 5 4"/><rect x="16.8" y="5" width="2.2" height="14" rx="1"/></svg>
        </button>
      </div>
    </div>
  `;
}

function renderExpandedSceneBody(scene, s) {
  const body = document.getElementById("diExpBody");
  const shell = document.getElementById("dynamicIsland");
  const expHead = document.getElementById("diExpHead");
  if (!body) return;

  const media = s.media && s.media.status !== "stopped" && (s.media.title || s.media.app_name) ? s.media : null;
  const cdStr = formatCountdown(s.shutdown_at);
  const micActive = !!s.mic_active;
  const micMuted = !!s.mic_muted;

  // 有 SMTC 媒体卡时精简顶部通用头以给专辑封面与进度条足够空间，计算精确展开高度防止任何裁切
  if (expHead) expHead.classList.toggle("hidden", !!media);

  let targetH = 178;
  if (media) {
    targetH = (Number(media.duration_s || 0) > 0 ? 152 : 132) + 72 + 44; // SMTC卡 + 3格指标 + 底栏
  } else if (scene === "coding" || scene === "game" || scene === "browser") {
    targetH = 222;
  } else if (scene === "music" || scene === "video" || scene === "chat" || scene === "ppt") {
    targetH = 166;
  } else {
    targetH = 186;
  }
  if (cdStr) targetH += 44;
  if (micActive) targetH += 44;
  if (shell) shell.style.setProperty("--di-exp-h", `${targetH}px`);

  const mediaSig = media ? `${media.title}|${media.artist}|${media.status}|${media.thumbnail_hash}|${media.duration_s > 0 ? 1 : 0}` : "none";
  const cacheKey = `${scene}|${state.lang}|${mediaSig}|${cdStr ? 1 : 0}|${micActive ? 1 : 0}|${micMuted ? 1 : 0}|${s.mic_app || ""}`;

  if (body.dataset.sceneKey === cacheKey) {
    // 原地刷新动态数字与进度条，零 DOM 重建不闪烁
    const cpuEl = document.getElementById("diLiveCpu");
    if (cpuEl) cpuEl.textContent = `${s.cpu_pct ?? 0}%`;
    const memEl = document.getElementById("diLiveMem");
    if (memEl) memEl.textContent = `${s.mem_pct ?? 0}%`;
    const memSub = document.getElementById("diLiveMemSub");
    if (memSub && s.mem_total_gb > 0) memSub.textContent = `${s.mem_used_gb}/${s.mem_total_gb}G`;
    const thirdEl = document.getElementById("diLiveThird");
    const thirdSub = document.getElementById("diLiveThirdSub");
    if (thirdEl) {
      const showNet = state.netSatActive || scene === "coding" || scene === "browser" || s.battery_pct === null || s.battery_pct === undefined;
      if (showNet) {
        thirdEl.textContent = `↓${formatNetRate(s.net_down_kbps)}`;
        if (thirdSub) thirdSub.textContent = `↑${formatNetRate(s.net_up_kbps)}`;
      } else {
        const bolt = s.battery_plugged
          ? ' <svg viewBox="0 0 16 16" width="10" height="10" fill="currentColor" style="vertical-align:-1px"><path d="M9.5 1.5 3.5 9h4l-1 5.5 6-7.5h-4l1-5.5Z"/></svg>'
          : "";
        thirdEl.innerHTML = `${s.battery_pct}%${bolt}`;
        if (thirdSub) thirdSub.textContent = s.battery_plugged ? t("expCharging") : t("expOnBat");
      }
    }
    const cdEl = document.getElementById("diExpCdText");
    if (cdEl && cdStr) cdEl.textContent = t("pwCountdownShort")(cdStr);
    if (media && Number(media.duration_s || 0) > 0) {
      const pos = getLiveMediaPos(media);
      const posEl = document.getElementById("diSmtcPos");
      const fillEl = document.getElementById("diSmtcFill");
      if (posEl) posEl.textContent = formatMediaTime(pos);
      if (fillEl) fillEl.style.width = `${Math.min(100, (pos / Number(media.duration_s)) * 100).toFixed(1)}%`;
    }
    return;
  }

  body.dataset.sceneKey = cacheKey;
  const parts = [];

  if (media) {
    parts.push(buildSmtcCardHtml(media));
  }

  if (cdStr) {
    parts.push(`
      <div class="di-alert-strip shutdown">
        <div class="di-alert-left">
          <span class="pw-red-dot"></span>
          <span class="mono" id="diExpCdText">${escapeHtml(t("pwCountdownShort")(cdStr))}</span>
        </div>
        <button class="di-alert-pill cancel-pw" data-di-cancel-pw="1" type="button">${t("pwCancelShort")}</button>
      </div>
    `);
  }

  if (micActive) {
    parts.push(`
      <div class="di-alert-strip">
        <div class="di-alert-left">
          <span class="mic-dot-orange"></span>
          <span>${escapeHtml(t("micUsing")(s.mic_app))}</span>
        </div>
        <button class="di-alert-pill ${micMuted ? "muted" : ""}" data-di-mic-mute="1" type="button">${micMuted ? t("micMutedBtn") : t("micMuteBtn")}</button>
      </div>
    `);
  }

  if (media) {
    parts.push(buildExpandedMetricsHtml(s, state.netSatActive));
  } else if (scene === "music") {
    parts.push(`
      <div class="di-ctrl-row">
        <button class="di-ctrl-btn" data-di-media="prev" type="button">‹ ${t("diActPrev")}</button>
        <button class="di-ctrl-btn primary-act" data-di-media="play_pause" type="button">${t("diActPlay")}</button>
        <button class="di-ctrl-btn" data-di-media="next" type="button">${t("diActNext")} ›</button>
      </div>
    `);
  } else if (scene === "video") {
    parts.push(`
      <div class="di-ctrl-row">
        <button class="di-ctrl-btn" data-di-quick="volume_mute" type="button">${t("diActMute")}</button>
        <button class="di-ctrl-btn primary-act" data-di-media="play_pause" type="button">${t("diActPlay")}</button>
        <button class="di-ctrl-btn" data-di-btn="fullscreen" type="button">${t("diActFull")}</button>
      </div>
    `);
  } else if (scene === "ppt") {
    parts.push(`
      <div class="di-ctrl-row">
        <button class="di-ctrl-btn" data-di-btn="ppt_prev" type="button">‹ ${t("pptPrev")}</button>
        <button class="di-ctrl-btn primary-act" data-di-btn="ppt_next" type="button">${t("pptNext")} ›</button>
        <button class="di-ctrl-btn" data-di-btn="ppt_black" type="button">${t("pptBlack")}</button>
      </div>
    `);
  } else if (scene === "chat") {
    parts.push(`
      <div class="di-ctrl-row">
        <button class="di-ctrl-btn primary-act" data-di-drawer="drawerKeyboard" type="button">${t("diActType")}</button>
        <button class="di-ctrl-btn" data-di-clip="pull" type="button">${t("diActPullClip")}</button>
        <button class="di-ctrl-btn" data-di-clip="push" type="button">${t("diActPushClip")}</button>
      </div>
    `);
  } else if (scene === "coding") {
    parts.push(buildExpandedMetricsHtml(s, true) + `
      <div class="di-ctrl-row">
        <button class="di-ctrl-btn primary-act" data-di-btn="save" type="button">${t("diActSave")}</button>
        <button class="di-ctrl-btn" data-di-btn="alt_tab" type="button">${t("diActSwitch")}</button>
      </div>
    `);
  } else if (scene === "game") {
    parts.push(buildExpandedMetricsHtml(s, false) + `
      <div class="di-ctrl-row">
        <button class="di-ctrl-btn" data-di-quick="volume_mute" type="button">${t("diActMute")}</button>
        <button class="di-ctrl-btn danger-act" data-di-btn="boss_key" type="button">${t("diActBoss")}</button>
      </div>
    `);
  } else if (scene === "browser") {
    parts.push(buildExpandedMetricsHtml(s, true) + `
      <div class="di-ctrl-row">
        <button class="di-ctrl-btn" data-di-btn="refresh" type="button">${t("diActRefresh")}</button>
        <button class="di-ctrl-btn primary-act" data-di-btn="new_tab" type="button">${t("diActNewTab")}</button>
        <button class="di-ctrl-btn" data-di-btn="close_tab" type="button">${t("diActCloseTab")}</button>
      </div>
    `);
  } else {
    parts.push(buildExpandedMetricsHtml(s, state.netSatActive));
  }

  body.innerHTML = parts.join("");
}

/** 渲染活体电脑灵动岛（P0 Toast > P1 剪贴板/通知横条 > P2 主岛 + 最多 2 颗活动卫星岛） */
function renderIsland() {
  const header = document.getElementById("controlHeader");
  const shell = document.getElementById("dynamicIsland");
  const sat1 = document.getElementById("diSat1");
  const sat1Inner = document.getElementById("diSat1Inner");
  const sat2 = document.getElementById("diSat2");
  const sat2Inner = document.getElementById("diSat2Inner");
  if (!header || !shell) return;

  const s = state.sysStatus || {};
  const host = state.hostname || "LanDeck";
  const online = state.wsStatus === "online";
  const offline = state.wsStatus === "offline";
  const media = s.media && s.media.status !== "stopped" && (s.media.title || s.media.app_name) ? s.media : null;
  const smtcPlaying = !!(media && media.status === "playing");
  const scene = online && SCENE_VISUALS[s.scene] ? s.scene : "desktop";
  const vis = SCENE_VISUALS[scene];

  updateDownloadHysteresis(s.net_down_mbps || (Number(s.net_down_kbps || 0) / 1024));

  // ---- 1. 两侧丰富状态栏 ----
  const dot = document.getElementById("statusDot");
  if (dot) dot.className = `sb-dot ${state.wsStatus}`;
  const sbHost = document.getElementById("sbHostName");
  if (sbHost) sbHost.textContent = host;
  const sbLeft = document.getElementById("sbLeftMetric");
  if (sbLeft) {
    if (!online) {
      sbLeft.textContent = offline ? t("stateOffline") : t("stateConnecting");
    } else if (Number(s.net_down_kbps || 0) >= 15) {
      sbLeft.textContent = `↓${formatNetRate(s.net_down_kbps)} · ${s.cpu_pct ?? 0}%`;
    } else {
      sbLeft.textContent = `CPU ${s.cpu_pct ?? 0}% · ${s.mem_pct ?? 0}%`;
    }
  }

  const sbPow = document.getElementById("sbPowerBadge");
  const sbPowText = document.getElementById("sbPowerText");
  const sbBatFill = document.getElementById("sbBatFill");
  if (sbPow && sbPowText) {
    if (s.battery_pct !== null && s.battery_pct !== undefined) {
      sbPow.classList.remove("is-desktop");
      sbPow.classList.toggle("charging", !!s.battery_plugged);
      sbPow.classList.toggle("low-bat", !s.battery_plugged && s.battery_pct < 20);
      sbPowText.textContent = `${s.battery_pct}%`;
      if (sbBatFill) sbBatFill.style.width = `${Math.max(8, Math.min(100, s.battery_pct))}%`;
    } else {
      sbPow.classList.add("is-desktop");
      sbPow.classList.remove("charging", "low-bat");
      sbPowText.textContent = `${s.mem_pct ?? 0}%`;
    }
  }

  // ---- 2. 中央灵动岛优先级调度：P0 Toast > P1 推送横条 > 展开大岛 > 常态药丸 ----
  const isToast = !!state.islandToast;
  const isBanner = !isToast && !!state.islandBanner && state.role === "owner";
  const isExpanded = !isToast && !isBanner && state.islandExpanded;
  const isMini = state.islandPref === "mini";

  header.classList.toggle("island-open", isExpanded || isBanner);

  const stateClass = isToast
    ? "state-toast"
    : isBanner
      ? "state-banner"
      : isExpanded
        ? "state-expanded"
        : "state-compact";

  shell.className = [
    "di-shell",
    stateClass,
    `scene-${smtcPlaying ? "music" : scene}`,
    isMini ? "is-mini" : "",
    offline ? "is-offline" : "",
    state.isDragging ? "is-dragging" : "",
    isToast && state.islandToast.isErr ? "is-err" : "",
    isToast && state.islandToast.isCharge ? "is-charge" : "",
  ].filter(Boolean).join(" ");
  shell.setAttribute("aria-expanded", isExpanded ? "true" : "false");

  // 层 1：常态紧凑药丸（SMTC 播放时直接展示迷你圆角专辑封面 + 歌名 + 彩色跳动声波）
  const cIcon = document.getElementById("diCompactIcon");
  const cLabel = document.getElementById("diCompactLabel");
  const cRight = document.getElementById("diCompactRight");

  if (cIcon && cLabel && cRight) {
    cIcon.classList.remove("art-thumb");
    if (offline) {
      cIcon.style.background = "rgba(255, 69, 58, 0.22)";
      cIcon.innerHTML = '<span class="island-dot offline"></span>';
      cLabel.textContent = t("islandOffline");
      cRight.innerHTML = "";
    } else if (!online) {
      cIcon.style.background = "rgba(255, 159, 10, 0.22)";
      cIcon.innerHTML = '<span class="island-dot connecting"></span>';
      cLabel.textContent = t("islandConnecting");
      cRight.innerHTML = "";
    } else if (state.isDragging) {
      cIcon.style.background = "rgba(91, 155, 255, 0.24)";
      cIcon.innerHTML = '<span class="pulse-dot" style="background:#5B9BFF"></span>';
      cLabel.textContent = t("diDragging");
      cRight.innerHTML = "";
    } else if (smtcPlaying && !isMini) {
      cIcon.classList.add("art-thumb");
      const thumbUrl = media.thumbnail_hash ? getMediaThumbUrl(media.thumbnail_hash) : "";
      cIcon.style.background = "linear-gradient(135deg,#FF4D6D,#5B9BFF)";
      cIcon.innerHTML = thumbUrl
        ? `<img src="${thumbUrl}" alt="" onerror="this.remove()" />`
        : '<svg viewBox="0 0 24 24" width="11" height="11" fill="none" stroke="#FFFFFF" stroke-width="2.2"><path d="M9 18V5l12-2v13"/></svg>';
      cLabel.textContent = media.title || media.app_name || host;
      cRight.innerHTML = '<span class="eq-bars" style="--eq-color:#FF6B8A"><span class="b1"></span><span class="b2"></span><span class="b3"></span><span class="b4"></span></span>';
    } else if (isMini) {
      cIcon.style.background = vis.bg;
      cIcon.innerHTML = vis.icon;
      cLabel.textContent = host;
      cRight.innerHTML = "";
    } else {
      cIcon.style.background = vis.bg;
      cIcon.innerHTML = vis.icon;
      cLabel.textContent = scene === "desktop" ? host : (I18N[state.lang].sceneShort[scene] || host);
      if (scene === "music") {
        cRight.innerHTML = '<span class="eq-bars" style="--eq-color:#FF375F"><span class="b1"></span><span class="b2"></span><span class="b3"></span><span class="b4"></span></span>';
      } else if (scene === "video") {
        cRight.innerHTML = '<span class="video-prog"><span class="video-prog-fill"></span></span>';
      } else if (scene === "coding") {
        cRight.innerHTML = `<span class="mono" style="color:#38BDF8">${s.cpu_pct ?? 0}%</span>`;
      } else if (scene === "chat") {
        cRight.innerHTML = '<span class="pulse-dot" style="background:#34C759"></span>';
      } else if (scene === "ppt") {
        cRight.innerHTML = '<span class="mono" style="color:#FF9F0A">PPT</span>';
      } else if (scene === "game") {
        cRight.innerHTML = `<span class="mono" style="color:#A78BFA">${s.cpu_pct ?? 0}%</span>`;
      } else if (scene === "browser") {
        const netTxt = Number(s.net_down_kbps || 0) >= 10 ? `↓${formatNetRate(s.net_down_kbps)}` : `${s.mem_pct ?? 0}%`;
        cRight.innerHTML = `<span class="mono" style="color:#5B9BFF">${netTxt}</span>`;
      } else {
        cRight.innerHTML = `<span class="mono" style="color:#989BA3">${s.cpu_pct ?? 0}%</span>`;
      }
    }
  }

  // 层 2：P0 操作反馈 / 充电 / 文件到达融合条
  if (isToast) {
    const badge = document.getElementById("diToastBadge");
    const txt = document.getElementById("diToastTxt");
    if (badge) {
      if (state.islandToast.isCharge) {
        badge.innerHTML = '<svg viewBox="0 0 16 16" width="11" height="11" fill="currentColor"><path d="M9.5 1.5 3.5 9h4l-1 5.5 6-7.5h-4l1-5.5Z"/></svg>';
      } else {
        badge.textContent = state.islandToast.isErr ? "!" : "✓";
      }
      badge.classList.toggle("err", !!state.islandToast.isErr);
    }
    if (txt) txt.textContent = state.islandToast.msg;
  }

  // 层 2B：P1 电脑剪贴板接力 / 实验性系统通知穿透横条
  if (isBanner) {
    const bn = state.islandBanner;
    const bnIcon = document.getElementById("diBannerIcon");
    const bnK = document.getElementById("diBannerK");
    const bnV = document.getElementById("diBannerV");
    const bnAct = document.getElementById("btnDiBannerAct");
    if (bnIcon && bnK && bnV && bnAct) {
      if (bn.kind === "clip") {
        bnIcon.className = "di-bn-icon";
        bnIcon.innerHTML = '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><rect x="8" y="3" width="8" height="4" rx="1"/><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/></svg>';
        bnK.textContent = t("clipBannerTitle");
        bnV.textContent = bn.preview || "";
        bnV.classList.add("mono");
        bnAct.classList.remove("hidden");
      } else {
        bnIcon.className = "di-bn-icon notif";
        bnIcon.innerHTML = '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.73 21a2 2 0 0 1-3.46 0"/></svg>';
        bnK.textContent = t("notifBannerTitle")(bn.app);
        bnV.textContent = [bn.title, bn.body].filter(Boolean).join(" · ");
        bnV.classList.remove("mono");
        bnAct.classList.add("hidden");
      }
    }
  }

  // 层 3：展开大岛（SMTC 专辑封面卡 + 倒计时/闭麦提醒 + 3格指标 + 电源入口）
  const expIcon = document.getElementById("diExpIcon");
  const expTitle = document.getElementById("diExpTitle");
  const expSub = document.getElementById("diExpSub");
  const expBadge = document.getElementById("diExpBadge");
  if (expIcon) {
    expIcon.style.background = vis.bg;
    expIcon.innerHTML = vis.expIcon;
  }
  if (expTitle) {
    expTitle.textContent = scene === "desktop" ? host : (I18N[state.lang].sceneNames[scene] || host);
  }
  if (expSub) {
    expSub.textContent = state.activeWindow || s.active_window || "桌面";
  }
  if (expBadge) {
    expBadge.textContent = online ? (I18N[state.lang].sceneShort[scene] || t("expOnline")) : t("stateOffline");
    expBadge.style.color = online ? vis.color : "#FF453A";
    expBadge.style.background = online ? vis.bg : "rgba(255,69,58,0.2)";
  }
  renderExpandedSceneBody(scene, s);

  // ---- 3. P2 活动卫星岛按优先级择优最多显示 2 颗（定时关机 > 麦克风橙点 > 高速下载网速 > 文件脉冲 > 后台声波） ----
  const diRow = document.getElementById("diRow");
  const canSplit = online && !isMini && !isExpanded && !isToast && !isBanner;
  const satellites = [];

  if (canSplit) {
    const cdStr = formatCountdown(s.shutdown_at);
    if (cdStr) {
      satellites.push({
        kind: "shutdown",
        circle: false,
        html: `<span class="pw-red-dot"></span><span class="mono" style="color:#FF9F0A">${cdStr}</span>`,
      });
    }
    if (s.mic_active) {
      satellites.push({
        kind: "mic",
        circle: true,
        html: s.mic_muted
          ? '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="#8E8E93" stroke-width="2" stroke-linecap="round"><line x1="2" y1="2" x2="22" y2="22"/><path d="M12 2a3 3 0 0 0-3 3v4"/><path d="M19 10v2a7 7 0 0 1-11.6 5.3"/></svg>'
          : '<span class="mic-dot-orange"></span>',
      });
    }
    if (state.netSatActive) {
      const mbps = Number(s.net_down_mbps || (Number(s.net_down_kbps || 0) / 1024));
      satellites.push({
        kind: "net",
        circle: false,
        html: `<span class="mono" style="color:#5B9BFF">↓${mbps.toFixed(1)}M</span>`,
      });
    }
    if (state.filePulseActive) {
      satellites.push({
        kind: "file",
        circle: true,
        html: '<svg viewBox="0 0 24 24" width="14" height="14" stroke="#34C759" fill="none" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 4v12M7 11l5 5 5-5M5 20h14"/></svg>',
      });
    }
    if (!smtcPlaying && s.media_active && scene !== "music" && scene !== "video") {
      satellites.push({
        kind: "media",
        circle: true,
        html: '<span class="eq-bars" style="--eq-color:#FF375F"><span class="b1"></span><span class="b2"></span><span class="b3"></span></span>',
      });
    }
  }

  const activeSats = satellites.slice(0, 2);
  if (diRow) {
    diRow.classList.toggle("has-sat-1", activeSats.length === 1);
    diRow.classList.toggle("has-sat-2", activeSats.length >= 2);
  }

  [[sat1, sat1Inner, activeSats[0]], [sat2, sat2Inner, activeSats[1]]].forEach(([el, inner, item]) => {
    if (!el || !inner) return;
    if (!item) {
      el.classList.add("sat-hidden");
      el.classList.remove("is-circle");
      el.dataset.satKind = "";
    } else {
      el.classList.remove("sat-hidden");
      el.classList.toggle("is-circle", !!item.circle);
      el.dataset.satKind = item.kind;
      inner.innerHTML = item.html;
    }
  });
}

function showIslandBanner(bannerObj, durationMs = 3800) {
  if (state.role !== "owner") return;
  if (state.activePageId !== "page-control" || state.activeSubpage) {
    // 非控制页降级为顶部轻提示，不打断当前页面操作
    const msg = bannerObj.kind === "clip"
      ? `${t("clipBannerTitle")}: ${bannerObj.preview || ""}`
      : `${bannerObj.app || "PC"}: ${bannerObj.title || ""}`;
    showToast(msg);
    return;
  }
  state.islandBanner = bannerObj;
  state.islandExpanded = false;
  renderIsland();
  clearTimeout(state.islandBannerTimer);
  state.islandBannerTimer = setTimeout(() => {
    state.islandBanner = null;
    renderIsland();
  }, durationMs);
}

function pulseIslandFile() {
  state.filePulseActive = true;
  renderIsland();
  clearTimeout(state.filePulseTimer);
  state.filePulseTimer = setTimeout(() => {
    state.filePulseActive = false;
    renderIsland();
  }, 2400);
}

// 融合操作反馈 Toast：在控制首页以 580ms 弹性微胀主灵动岛，其余页面走顶部同款纯黑药丸
let floatingToastTimer = null;
function showToast(msg, { isErr = false, isCharge = false } = {}) {
  if (!msg) return;
  const duration = isErr ? 2400 : isCharge ? 2400 : 1550;

  if (state.activePageId === "page-control" && state.role === "owner" && !state.activeSubpage) {
    state.islandToast = { msg, isErr, isCharge };
    renderIsland();
    clearTimeout(state.islandToastTimer);
    state.islandToastTimer = setTimeout(() => {
      state.islandToast = null;
      renderIsland();
    }, duration);
    return;
  }

  const el = document.getElementById("toast");
  const txt = document.getElementById("toastTxt");
  const chk = document.getElementById("toastCheck");
  if (txt) txt.textContent = msg;
  if (chk) {
    chk.textContent = isErr ? "!" : "✓";
    chk.classList.toggle("err", isErr);
  }
  el.classList.add("show");
  clearTimeout(floatingToastTimer);
  floatingToastTimer = setTimeout(() => el.classList.remove("show"), isErr ? 2400 : 1650);
}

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
  if (id === "drawerVolume") {
    syncVolumeBrightnessUI();
  }
  if (id === "drawerPower") {
    syncPowerDrawerUI();
  }
}

function closeAllDrawers() {
  document.getElementById("appLayer")?.classList.remove("sheet-scaled");
  document.querySelectorAll(".sheet-backdrop").forEach((s) => s.classList.add("closed"));
}

// ============================================================================
// 4. 主题、双语与用户偏好持久化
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
  const gDmInput = document.getElementById("guestDanmakuInput");
  if (gDmInput) gDmInput.placeholder = t("dmPh");

  document.querySelectorAll("[data-lang-opt]").forEach((el) => {
    el.classList.toggle("active", el.dataset.langOpt === state.langMode);
  });

  updateConnectionUI();
  updateSettingsUI();
  updateHubMeta();
  renderDanmakuPresets();
  applyRoleUI(false);
  if (state.activeSubpage) renderSubpageContent(state.activeSubpage, false);
}

function initPreferences() {
  const savedTheme = localStorage.getItem("landeck_theme_mode") || "light";
  applyThemeMode(["light", "dark", "system"].includes(savedTheme) ? savedTheme : "light");

  const savedSens = parseFloat(localStorage.getItem("landeck_sens_v2") || "");
  state.sensitivity = !Number.isNaN(savedSens) && savedSens >= 1.0 && savedSens <= 5.0
    ? savedSens
    : DEFAULT_SENSITIVITY;

  const savedScroll = parseFloat(localStorage.getItem("landeck_scroll_speed") || "");
  state.scrollSpeed = !Number.isNaN(savedScroll) && savedScroll >= 0.5 && savedScroll <= 2.5
    ? savedScroll
    : DEFAULT_SCROLL_SPEED;

  const savedNatural = localStorage.getItem("landeck_natural_scroll");
  state.naturalScroll = savedNatural === null ? true : savedNatural !== "0";

  const savedTop = localStorage.getItem("landeck_buttons_top");
  state.buttonsTop = savedTop === "1";

  const savedRail = localStorage.getItem("landeck_scroll_rail");
  state.showScrollRail = savedRail === null ? true : savedRail !== "0";

  const savedIsland = localStorage.getItem("landeck_island_mode");
  state.islandPref = savedIsland === "mini" ? "mini" : "multi";

  const savedAutoClip = localStorage.getItem("landeck_auto_clip");
  state.autoSyncClip = savedAutoClip === null ? true : savedAutoClip !== "0";

  const savedLang = localStorage.getItem("landeck_lang_mode") || "zh";
  applyLangMode(["zh", "en", "system"].includes(savedLang) ? savedLang : "zh");

  if (window.matchMedia) {
    window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
      if (state.themeMode === "system") applyThemeMode("system");
    });
  }
}

// ============================================================================
// 5. 免重扫认证、电脑端确认等待态、访客扫码与 429 倒计时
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
  const d = data?.detail;
  if (respStatus === 429) {
    if (d && typeof d === "object") {
      const sec = Number(d.retry_after || 60);
      return state.lang === "en" ? (d.detail_en || t("err429")(sec)) : (d.detail || t("err429")(sec));
    }
    return t("err429")(60);
  }
  if (d && typeof d === "object") {
    return state.lang === "en" ? (d.detail_en || d.detail || `HTTP ${respStatus}`) : (d.detail || `HTTP ${respStatus}`);
  }
  if (typeof d === "string") return d;
  return data?.message || `HTTP ${respStatus}`;
}

async function apiFetch(path, options = {}) {
  const headers = Object.assign({}, options.headers || {});
  if (state.token) headers["X-LanDeck-Token"] = state.token;
  else if (state.legacyPin) headers["X-LanDeck-Pin"] = state.legacyPin;

  const resp = await fetch(path, { cache: "no-store", ...options, headers });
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

function setPairingBusy(busy) {
  state.pairingBusy = busy;
  const btn = document.getElementById("btnSubmitPin");
  if (btn) {
    btn.disabled = busy;
    btn.textContent = busy ? t("pairWaiting") : t("pairConnect");
    btn.style.opacity = busy ? "0.72" : "";
  }
}

function showPairOverlay(show, closable = false) {
  const overlay = document.getElementById("pairOverlay");
  const cancelBtn = document.getElementById("btnCancelPair");
  const input = document.getElementById("pinInput");
  const fb = document.getElementById("pairFeedback");

  overlay.classList.toggle("hidden", !show);
  cancelBtn.classList.toggle("hidden", !closable);
  if (show) {
    setPairingBusy(false);
    input.value = "";
    if (!state.lockoutTimer && fb) fb.textContent = "";
    renderPinBoxes("");
    setTimeout(() => input.focus(), 100);
  }
}

async function exchangeCredentials({ pin = "", guestCode = "", silent = false } = {}) {
  const cleanPin = String(pin || "").trim();
  const cleanGuest = String(guestCode || "").trim();
  const fb = document.getElementById("pairFeedback");

  if (!cleanGuest && !silent && cleanPin.length < 4) {
    if (fb) fb.textContent = t("pinIncomplete");
    return false;
  }
  if (state.pairingBusy) return false;
  setPairingBusy(true);
  if (!silent && fb) fb.textContent = "";

  try {
    const body = { device_name: detectDeviceName() };
    if (cleanGuest) body.guest_code = cleanGuest;
    else body.pin = cleanPin;

    const resp = await fetch("/api/auth/pair", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await resp.json().catch(() => ({}));

    if (resp.status === 429) {
      start429Countdown(Number(data?.detail?.retry_after || 60));
      return false;
    }
    if (resp.status === 403) {
      const msg = extractErrorMessage(403, data) || t("pairRejected");
      if (fb) fb.textContent = msg;
      showToast(msg, { isErr: true });
      return false;
    }
    if (!resp.ok || !data.ok) {
      const msg = extractErrorMessage(resp.status, data) || t("pinInvalid");
      if (!silent && fb) fb.textContent = msg;
      return false;
    }

    state.token = data.token;
    state.deviceId = data.device_id || null;
    state.role = data.role === "guest" ? "guest" : "owner";
    state.legacyPin = "";
    localStorage.setItem("landeck_token", state.token);
    localStorage.removeItem("landeck_pin");
    clearInterval(state.lockoutTimer);
    state.lockoutTimer = null;
    if (fb) fb.textContent = "";
    showPairOverlay(false);
    if (!silent) {
      showToast(state.role === "guest" ? t("toastGuestPaired") : t("toastPaired"));
    }
    return true;
  } catch {
    if (!silent && fb) fb.textContent = t("offlineMsg");
    return false;
  } finally {
    setPairingBusy(false);
  }
}

function forceReloadToLatest(targetHash = "", { manual = false } = {}) {
  const cleanTarget = String(targetHash || "refresh").trim();
  if (!manual) {
    try {
      const raw = sessionStorage.getItem("landeck_reload_guard");
      if (raw) {
        const guard = JSON.parse(raw);
        if (guard && guard.hash === cleanTarget && Date.now() - Number(guard.ts || 0) < 15000) {
          return false;
        }
      }
      sessionStorage.setItem("landeck_reload_guard", JSON.stringify({ hash: cleanTarget, ts: Date.now() }));
    } catch {}
  }
  _assetReloadPending = true;
  showToast(t("toastUiUpdating"));
  const nextUrl = `/?_v=${encodeURIComponent(cleanTarget)}&_t=${Date.now()}`;
  setTimeout(() => {
    window.location.replace(nextUrl);
  }, manual ? 80 : 280);
  return true;
}

function checkAssetUpdate(serverHash) {
  const clean = String(serverHash || "").trim();
  if (!CLIENT_BUILD || !clean || _assetReloadPending) return false;
  if (clean !== CLIENT_BUILD) {
    return forceReloadToLatest(clean, { manual: false });
  }
  return false;
}

async function probeServerVersion() {
  if (!CLIENT_BUILD || _assetReloadPending) return;
  const now = Date.now();
  if (now - _lastVersionProbeAt < 2500) return;
  _lastVersionProbeAt = now;
  try {
    const resp = await fetch(`/api/health?_t=${now}`, { cache: "no-store" });
    if (!resp.ok) return;
    const health = await resp.json();
    if (health && health.asset_hash) {
      checkAssetUpdate(health.asset_hash);
    }
  } catch {}
}

async function bootstrapAuth() {
  const params = new URLSearchParams(window.location.search);
  const urlGuest = params.get("guest_code");
  const urlPin = params.get("pin");

  if (urlGuest !== null) {
    window.history.replaceState({}, "", "/");
    const ok = await exchangeCredentials({ guestCode: urlGuest, silent: true });
    if (ok) {
      await loadConfig();
      return;
    }
    showPairOverlay(true, false);
    return;
  }

  if (urlPin !== null) {
    window.history.replaceState({}, "", "/");
    const ok = await exchangeCredentials({ pin: urlPin, silent: true });
    if (ok) {
      await loadConfig();
      return;
    }
    showPairOverlay(true, false);
    return;
  }

  // 清理自动热刷新或 PWA start_url 带入的防缓存参数，保持地址栏干净
  if (params.has("_v") || params.has("_t") || params.has("v")) {
    window.history.replaceState({}, "", "/");
  }

  state.token = localStorage.getItem("landeck_token") || "";
  state.legacyPin = localStorage.getItem("landeck_pin") || "";

  if (state.token) {
    await loadConfig();
    return;
  }
  if (state.legacyPin) {
    const upgraded = await exchangeCredentials({ pin: state.legacyPin, silent: true });
    if (upgraded) {
      await loadConfig();
      return;
    }
  }

  try {
    const healthResp = await fetch(`/api/health?_t=${Date.now()}`, { cache: "no-store" });
    const health = await healthResp.json();
    if (checkAssetUpdate(health.asset_hash)) return;
    state.hostname = health.hostname || "Windows";
    state.mdnsHost = health.mdns_host || "";
    state.version = health.version || state.version;
    if (health.system_status) state.sysStatus = health.system_status;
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
// 6. WebSocket 连接、实时系统遥测 & 访客权限切换
// ============================================================================

function setWSStatus(status) {
  state.wsStatus = status;
  updateConnectionUI();
  updateSettingsUI();
}

function updateConnectionUI() {
  const banner = document.getElementById("offlineBanner");
  if (banner) banner.classList.toggle("hidden", state.wsStatus !== "offline");

  const connHost = document.getElementById("connHost");
  if (connHost) connHost.textContent = state.mdnsHost || state.hostname;
  const connWin = document.getElementById("connWindow");
  if (connWin) connWin.textContent = state.activeWindow || state.sysStatus.active_window || "Desktop";
  const connAuth = document.getElementById("connAuth");
  if (connAuth) {
    const modeLabel = state.authMode === "token" ? t("stToken") : state.authMode === "open" ? t("stOpenAuth") : t("stPinAuth");
    connAuth.textContent = state.role === "guest" ? `${modeLabel} · ${t("guestBadge")}` : modeLabel;
  }

  const gDot = document.getElementById("guestStatusDot");
  if (gDot) gDot.className = `island-dot ${state.wsStatus}`;
  const gHost = document.getElementById("guestHostName");
  if (gHost) gHost.textContent = state.hostname || "LanDeck";
  const gfHost = document.getElementById("guestFileHost");
  if (gfHost) gfHost.textContent = state.hostname || "LanDeck";

  renderIsland();
}

function syncSysStatusSideEffects(sys) {
  if (!sys) return;
  state.sysStatus = sys;
  state.activeWindow = sys.active_window || state.activeWindow;
  if (typeof sys.brightness_supported === "boolean") {
    state.brightnessSupported = sys.brightness_supported;
  }
  if (sys.media && typeof sys.media.position_s === "number") {
    state.mediaPosRefTs = Date.now();
    state.mediaPosRefSec = Number(sys.media.position_s || 0);
  }
  const connWin = document.getElementById("connWindow");
  if (connWin) connWin.textContent = state.activeWindow || "Desktop";
  syncVolumeBrightnessUI();
  syncPowerDrawerUI();
}

function handleIncomingClipboard(msg) {
  if (state.role !== "owner" || !msg || !msg.text) return;
  const clipArea = document.getElementById("clipText");
  if (clipArea && document.activeElement !== clipArea) {
    clipArea.value = msg.text;
    const foot = document.getElementById("clipFoot");
    if (foot) foot.classList.remove("hidden");
  }
  if (!state.autoSyncClip) return;
  showIslandBanner({
    kind: "clip",
    preview: msg.preview || String(msg.text).trim().slice(0, 80),
    text: msg.text,
  }, 4000);
}

function handleIncomingNotification(msg) {
  if (state.role !== "owner" || !msg) return;
  showIslandBanner({
    kind: "notif",
    app: msg.app || "Windows",
    title: msg.title || "",
    body: msg.body || "",
  }, 3500);
}

async function copyTextToPhoneClipboard(text) {
  if (!text) return;
  try {
    await navigator.clipboard.writeText(text);
    showToast(t("toastClipCopied"));
  } catch {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand("copy"); } catch {}
    ta.remove();
    showToast(t("toastClipCopied"));
  }
}

async function triggerMediaControl(action, el = null, ev = null) {
  haptic(10);
  if (el) triggerButtonFx(el, ev);
  try {
    const res = await apiFetch("/api/media/control", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action }),
    });
    showToast(res.message || t("toastDone"));
  } catch (err) {
    showToast(err.message, { isErr: true });
  }
}

async function toggleMicMute(el = null, ev = null) {
  haptic(10);
  if (el) triggerButtonFx(el, ev);
  try {
    const res = await apiFetch("/api/system/mic-mute", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({}),
    });
    state.sysStatus.mic_muted = !!res.mic_muted;
    renderIsland();
    showToast(res.message || t("toastDone"));
  } catch (err) {
    showToast(err.message, { isErr: true });
  }
}

let _volThrottleTimer = null;
let _volPendingVal = null;
let _volUserDragging = false;
let _brightThrottleTimer = null;
let _brightPendingVal = null;
let _brightUserDragging = false;

function syncVolumeBrightnessUI() {
  const s = state.sysStatus || {};
  const volRange = document.getElementById("volRange");
  const volPct = document.getElementById("volPctVal");
  const muteBtn = document.getElementById("btnVolMuteToggle");
  if (volRange && volPct && !_volUserDragging && s.volume_pct !== null && s.volume_pct !== undefined) {
    volRange.value = String(s.volume_pct);
    volPct.textContent = `${s.volume_pct}%`;
  }
  if (muteBtn) {
    muteBtn.classList.toggle("active", !!s.muted);
    muteBtn.textContent = s.muted ? t("volUnmute") : t("volMute");
  }

  const bGroup = document.getElementById("brightnessGroup");
  const bRange = document.getElementById("brightRange");
  const bPct = document.getElementById("brightPctVal");
  const supported = !!state.brightnessSupported;
  if (bGroup) bGroup.classList.toggle("hidden", !supported);
  if (supported && bRange && bPct && !_brightUserDragging && s.brightness_pct !== null && s.brightness_pct !== undefined) {
    bRange.value = String(s.brightness_pct);
    bPct.textContent = `${s.brightness_pct}%`;
  }

  const mediaMeta = document.getElementById("volMediaMeta");
  const media = s.media && s.media.status !== "stopped" && s.media.title ? s.media : null;
  if (mediaMeta) {
    if (media) {
      mediaMeta.textContent = [media.title, media.artist, media.app_name].filter(Boolean).join(" · ");
      mediaMeta.classList.remove("hidden");
    } else {
      mediaMeta.classList.add("hidden");
    }
  }
}

function syncPowerDrawerUI() {
  const card = document.getElementById("powerCountdownCard");
  const val = document.getElementById("powerCountdownVal");
  const cdStr = formatCountdown(state.sysStatus?.shutdown_at);
  if (card) card.classList.toggle("hidden", !cdStr);
  if (val && cdStr) val.textContent = cdStr;
}

async function executePowerAction(action, minutes = null, el = null, ev = null) {
  haptic(12);
  if (el) triggerButtonFx(el, ev);
  try {
    const body = minutes !== null ? { action, minutes } : { action };
    const res = await apiFetch("/api/system/power", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if ("shutdown_at" in res) {
      state.sysStatus.shutdown_at = res.shutdown_at;
      syncPowerDrawerUI();
      renderIsland();
    }
    showToast(res.message || t("toastDone"));
  } catch (err) {
    showToast(err.message, { isErr: true });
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
      if (msg.type === "server_info") {
        if (checkAssetUpdate(msg.asset_hash)) return;
      } else if (msg.type === "sys_status" && msg.data) {
        const prevPlug = state.prevBatteryPlugged;
        const nextPlug = msg.data.battery_plugged;
        syncSysStatusSideEffects(msg.data);
        if (prevPlug === false && nextPlug === true && msg.data.battery_pct !== null) {
          showToast(t("diChargeStart")(msg.data.battery_pct), { isCharge: true });
        }
        state.prevBatteryPlugged = nextPlug;
        renderIsland();
      } else if (msg.type === "clipboard_update") {
        handleIncomingClipboard(msg);
      } else if (msg.type === "pc_notification") {
        handleIncomingNotification(msg);
      } else if (msg.type === "active_window") {
        state.activeWindow = msg.title || "";
        renderIsland();
      } else if (msg.type === "file_uploaded") {
        pulseIslandFile();
        if (state.activePageId === "page-files") refreshFiles();
      } else if (msg.type === "role_changed" && msg.role) {
        state.role = msg.role === "guest" ? "guest" : "owner";
        showToast(t("toastRoleSwitched")(state.role));
        loadConfig();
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

function applyRoleUI(switchToDefault = true) {
  const isGuest = state.role === "guest";
  document.body.dataset.role = state.role;

  const nav = document.getElementById("bottomNav");
  if (nav) nav.classList.toggle("guest-nav", isGuest);

  const fileLabel = document.getElementById("navFileLabel");
  if (fileLabel) fileLabel.textContent = isGuest ? t("nGuestFile") : t("nFile");

  const guestFilePill = document.getElementById("guestFilePill");
  if (guestFilePill) guestFilePill.classList.toggle("hidden", !isGuest);

  document.querySelectorAll(".bottom-nav .nav-item").forEach((btn) => {
    const rt = btn.dataset.roleTab;
    const visible = isGuest ? (rt === "guest" || rt === "both") : (rt === "owner" || rt === "both");
    btn.classList.toggle("hidden", !visible);
  });

  if (switchToDefault) {
    if (isGuest) {
      switchToPage("page-guest-danmaku");
    } else if (state.activePageId === "page-guest-danmaku") {
      switchToPage("page-control");
    } else {
      updateNavPillPosition();
    }
  } else {
    updateNavPillPosition();
  }
}

async function loadConfig() {
  try {
    const data = await apiFetch("/api/config");
    if (checkAssetUpdate(data.asset_hash)) return;
    state.version = data.version || state.version;
    state.hostname = data.hostname || "Windows";
    state.mdnsHost = data.mdns_host || "";
    state.authMode = data.auth_mode || (state.token ? "token" : "pin");
    state.role = data.role === "guest" ? "guest" : "owner";
    state.deviceId = data.device_id || state.deviceId;
    state.trustedCount = Number(data.trusted_count || 0);
    state.activeWindow = data.active_window || "";
    if (typeof data.brightness_supported === "boolean") {
      state.brightnessSupported = data.brightness_supported;
    }
    if (data.system_status) syncSysStatusSideEffects(data.system_status);
    state.uploadDirDisplay = data.upload_dir_display || state.uploadDirDisplay;
    state.latestUpload = data.latest_upload || null;
    state.danmakuAvailable = !!data.danmaku_available;
    state.categories = data.categories || [];

    const dmSub = document.getElementById("danmakuCardSub");
    if (dmSub) dmSub.textContent = state.danmakuAvailable ? t("sDmSub") : t("sDmOff");
    const saveVal = document.getElementById("fileSaveDirVal");
    if (saveVal) saveVal.textContent = state.uploadDirDisplay;

    applyRoleUI(true);
    updateConnectionUI();
    updateSettingsUI();
    updateHubMeta();
    connectWS();
    refreshFiles();
  } catch (err) {
    if (err.message && document.getElementById("pairOverlay").classList.contains("hidden")) {
      showToast(err.message, { isErr: true });
    }
  }
}

// ============================================================================
// 7. ProMotion 120Hz 触控板：双指平滑滚动修复 + 双模式按住拖拽 + 防卡死兜底
// ============================================================================

function computeProMotionGain(velocityPtPerMs) {
  if (velocityPtPerMs <= 0.14) return 0.72 + (velocityPtPerMs / 0.14) * 0.28;
  if (velocityPtPerMs <= 0.75) return 1.0 + ((velocityPtPerMs - 0.14) / 0.61) * 0.58;
  return 1.58 + 1.32 * (1 - Math.exp(-(velocityPtPerMs - 0.75) * 1.15));
}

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

function setDraggingVisual(active) {
  state.isDragging = active;
  document.getElementById("trackpad")?.classList.toggle("dragging", active);
  renderIsland();
}

function bindTrackpad() {
  const pad = document.getElementById("trackpad");
  const hint = document.getElementById("tpHint");
  const leftBtn = document.getElementById("btnLeftClick");

  // 彻底拦截 iOS Safari / Edge 缩放手势，防止双指滚动误触发网页缩放导致 touchcancel
  ["gesturestart", "gesturechange", "gestureend"].forEach((evt) => {
    pad.addEventListener(evt, (e) => e.preventDefault(), { passive: false });
  });

  // 按 identifier 映射记录每个触点坐标，防止某指先抬起造成跳变
  let prevTouchMap = new Map();
  let lastEventTs = 0;
  let lastSendTs = 0;
  let touchStartTime = 0;
  let tapPos = { x: 0, y: 0 };
  let movedDist = 0;
  let maxTouchCount = 0;
  let isTwoFingerScrolling = false;
  let smoothVelocity = 0;

  // 双击按住拖拽（Tap-and-Drag）状态
  let lastSingleTapEndTs = 0;
  let tapDragArmed = false;
  let isTapDragging = false;

  // 长按「左键」拖拽状态
  let leftHoldTimer = null;
  let isBtnDragging = false;

  let pendingDx = 0;
  let pendingDy = 0;
  let remDx = 0;
  let remDy = 0;
  let scrollAccum = 0;
  let rafId = null;

  function toTouchMap(touchList) {
    const m = new Map();
    for (let i = 0; i < touchList.length; i++) {
      const pt = touchList[i];
      m.set(pt.identifier, { x: pt.clientX, y: pt.clientY });
    }
    return m;
  }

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

  function releaseAllDrags() {
    clearTimeout(leftHoldTimer);
    leftHoldTimer = null;
    if (isTapDragging) {
      isTapDragging = false;
      sendWS({ type: "mouse_up", button: "left" });
    }
    if (isBtnDragging) {
      isBtnDragging = false;
      leftBtn?.classList.remove("is-holding");
      sendWS({ type: "mouse_up", button: "left" });
    }
    tapDragArmed = false;
    setDraggingVisual(false);
  }

  // 切后台 / 失焦自动释放左键防卡死
  document.addEventListener("visibilitychange", () => {
    if (document.hidden && (isTapDragging || isBtnDragging)) releaseAllDrags();
  });
  window.addEventListener("blur", () => {
    if (isTapDragging || isBtnDragging) releaseAllDrags();
  });

  pad.addEventListener("touchstart", (e) => {
    e.preventDefault();
    // 触摸触控板空白处顺手收起展开的大灵动岛
    if (state.islandExpanded) {
      state.islandExpanded = false;
      renderIsland();
    }

    const now = e.timeStamp > 0 ? e.timeStamp : performance.now();
    pad.classList.add("touching");
    if (hint) hint.classList.add("faded");

    if (e.touches.length === 1 && maxTouchCount === 0) {
      touchStartTime = now;
      tapPos = { x: e.touches[0].clientX, y: e.touches[0].clientY };
      movedDist = 0;
      smoothVelocity = 0;
      // 上次轻点抬起后 260ms 内再次按下：进入双击按住拖预备态
      tapDragArmed = !isBtnDragging && (now - lastSingleTapEndTs <= 260);
    } else if (e.touches.length >= 2) {
      isTwoFingerScrolling = true;
      tapDragArmed = false;
      if (isTapDragging) {
        isTapDragging = false;
        sendWS({ type: "mouse_up", button: "left" });
        setDraggingVisual(isBtnDragging);
      }
    }

    maxTouchCount = Math.max(maxTouchCount, e.touches.length);
    prevTouchMap = toTouchMap(e.touches);
    lastEventTs = now;
    scrollAccum = 0;
  }, { passive: false });

  pad.addEventListener("touchmove", (e) => {
    e.preventDefault();
    if (!e.touches.length || prevTouchMap.size === 0) return;
    const now = e.timeStamp > 0 ? e.timeStamp : performance.now();
    const dt = Math.min(40, Math.max(4, now - lastEventTs || 8.33));
    lastEventTs = now;
    maxTouchCount = Math.max(maxTouchCount, e.touches.length);

    const currMap = toTouchMap(e.touches);

    if (e.touches.length >= 2) {
      // 双指平滑滚动：仅使用两帧共同存在的触点 identifier 计算平均 dy，彻底防坐标跳变
      isTwoFingerScrolling = true;
      let sumDy = 0;
      let matched = 0;
      for (const [id, currPt] of currMap.entries()) {
        const prevPt = prevTouchMap.get(id);
        if (prevPt) {
          sumDy += (currPt.y - prevPt.y);
          matched += 1;
        }
      }
      if (matched >= 2) {
        const avgDy = sumDy / matched;
        movedDist += Math.abs(avgDy);
        // 细粒度平滑滚动：每累计 4.5px 发送 ±42 WHEEL_DELTA（支持自然/传统方向切换）
        const dirSign = state.naturalScroll ? 1 : -1;
        scrollAccum += avgDy * state.scrollSpeed * dirSign;
        const STEP_PX = 4.5;
        const WHEEL_STEP = 42;
        if (Math.abs(scrollAccum) >= STEP_PX) {
          const steps = Math.trunc(scrollAccum / STEP_PX);
          scrollAccum -= steps * STEP_PX;
          sendScrollDelta(steps * WHEEL_STEP);
        }
      }
    } else if (e.touches.length === 1 && !isTwoFingerScrolling) {
      const onlyTouch = e.touches[0];
      const prevPt = prevTouchMap.get(onlyTouch.identifier);
      if (prevPt) {
        const rawDx = onlyTouch.clientX - prevPt.x;
        const rawDy = onlyTouch.clientY - prevPt.y;
        const dist = Math.hypot(rawDx, rawDy);
        movedDist += dist;

        // 双击不松手且位移 > 5px -> 正式进入左键拖拽态
        if (tapDragArmed && !isTapDragging && movedDist > 5) {
          isTapDragging = true;
          tapDragArmed = false;
          haptic(12);
          sendWS({ type: "mouse_down", button: "left" });
          setDraggingVisual(true);
        }

        const instV = dist / dt;
        smoothVelocity = smoothVelocity * 0.35 + instV * 0.65;
        const gain = computeProMotionGain(smoothVelocity);

        pendingDx += rawDx * state.sensitivity * gain;
        pendingDy += rawDy * state.sensitivity * gain;

        if (now - lastSendTs >= 7.5) {
          flushMove(now);
        } else if (rafId === null) {
          rafId = requestAnimationFrame(() => flushMove(performance.now()));
        }
      }
    }

    prevTouchMap = currMap;
  }, { passive: false });

  pad.addEventListener("touchend", (e) => {
    e.preventDefault();
    flushMove(performance.now());
    const now = e.timeStamp > 0 ? e.timeStamp : performance.now();

    if (e.touches.length === 0) {
      if (isTapDragging) {
        isTapDragging = false;
        sendWS({ type: "mouse_up", button: "left" });
        setDraggingVisual(isBtnDragging);
      } else {
        const duration = now - touchStartTime;
        if (duration < 240 && movedDist < 12) {
          spawnTrackpadRipple(pad, tapPos.x, tapPos.y);
          if (maxTouchCount >= 2) {
            haptic(14);
            sendWS({ type: "click", button: "right" });
            lastSingleTapEndTs = 0;
          } else {
            haptic(8);
            sendWS({ type: "click", button: "left" });
            lastSingleTapEndTs = now;
          }
        } else {
          lastSingleTapEndTs = 0;
        }
      }

      prevTouchMap = new Map();
      maxTouchCount = 0;
      isTwoFingerScrolling = false;
      tapDragArmed = false;
      smoothVelocity = 0;
      scrollAccum = 0;
      remDx = 0;
      remDy = 0;
      pad.classList.remove("touching");
    } else {
      prevTouchMap = toTouchMap(e.touches);
      scrollAccum = 0;
    }
  }, { passive: false });

  pad.addEventListener("touchcancel", () => {
    if (isTapDragging) {
      isTapDragging = false;
      sendWS({ type: "mouse_up", button: "left" });
      setDraggingVisual(isBtnDragging);
    }
    prevTouchMap = new Map();
    maxTouchCount = 0;
    isTwoFingerScrolling = false;
    tapDragArmed = false;
    smoothVelocity = 0;
    scrollAccum = 0;
    remDx = 0;
    remDy = 0;
    pad.classList.remove("touching");
  });

  pad.addEventListener("click", (e) => {
    if (state.islandExpanded) {
      state.islandExpanded = false;
      renderIsland();
      return;
    }
    if (e.detail > 0) {
      if (hint) hint.classList.add("faded");
      spawnTrackpadRipple(pad, e.clientX, e.clientY);
      sendWS({ type: "click", button: "left" });
    }
  });

  // 右侧极细单指滚轮轨（与自然/传统方向开关保持一致，细粒度平滑滚动）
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
    const dirSign = state.naturalScroll ? 1 : -1;
    railAccum += dy * state.scrollSpeed * dirSign;
    const STEP_PX = 4.5;
    const WHEEL_STEP = 42;
    if (Math.abs(railAccum) >= STEP_PX) {
      const steps = Math.trunc(railAccum / STEP_PX);
      railAccum -= steps * STEP_PX;
      sendScrollDelta(steps * WHEEL_STEP);
    }
  }, { passive: false });

  const endRail = () => {
    railLastY = null;
    railAccum = 0;
    rail.classList.remove("scrolling");
  };
  rail.addEventListener("touchend", endRail);
  rail.addEventListener("touchcancel", endRail);

  // 「左键」按钮：轻点发左键点击；长按 >= 220ms 触发 mouse_down("left") 配合另一指拖拽
  let leftHandledByTouch = false;

  const startLeftHold = (e) => {
    clearTimeout(leftHoldTimer);
    leftHoldTimer = setTimeout(() => {
      isBtnDragging = true;
      leftBtn.classList.add("is-holding");
      haptic(14);
      sendWS({ type: "mouse_down", button: "left" });
      setDraggingVisual(true);
    }, 220);
  };

  const endLeftHold = (e, triggerClick) => {
    clearTimeout(leftHoldTimer);
    leftHoldTimer = null;
    if (isBtnDragging) {
      isBtnDragging = false;
      leftBtn.classList.remove("is-holding");
      sendWS({ type: "mouse_up", button: "left" });
      setDraggingVisual(isTapDragging);
    } else if (triggerClick) {
      haptic(8);
      triggerButtonFx(leftBtn, e);
      sendWS({ type: "click", button: "left" });
    }
  };

  leftBtn.addEventListener("touchstart", (e) => {
    e.preventDefault();
    leftHandledByTouch = true;
    startLeftHold(e);
  }, { passive: false });
  leftBtn.addEventListener("touchend", (e) => {
    e.preventDefault();
    endLeftHold(e, true);
    setTimeout(() => { leftHandledByTouch = false; }, 350);
  }, { passive: false });
  leftBtn.addEventListener("touchcancel", (e) => endLeftHold(e, false));

  leftBtn.addEventListener("mousedown", (e) => {
    if (leftHandledByTouch) return;
    startLeftHold(e);
  });
  leftBtn.addEventListener("mouseup", (e) => {
    if (leftHandledByTouch) return;
    endLeftHold(e, true);
  });
  leftBtn.addEventListener("mouseleave", (e) => {
    if (!leftHandledByTouch && isBtnDragging) endLeftHold(e, false);
  });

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

  // 顶部居中 iPhone 灵动岛与丰富状态栏交互绑定
  document.getElementById("btnStatusLeft").onclick = (e) => {
    haptic(6);
    triggerButtonFx(e.currentTarget, e);
    openDrawer("drawerConn");
  };

  let lastIslandClickTs = 0;
  let islandClickTimer = null;

  document.getElementById("dynamicIsland").onclick = (e) => {
    // P1 剪贴板接力条的「复制到手机」按钮
    if (e.target.closest("#btnDiBannerAct")) {
      e.stopPropagation();
      haptic(10);
      const txt = state.islandBanner?.text || "";
      state.islandBanner = null;
      clearTimeout(state.islandBannerTimer);
      renderIsland();
      if (txt) copyTextToPhoneClipboard(txt);
      return;
    }
    // 展开大岛内部 SMTC 切歌、一键闭麦、取消定时关机与快捷按钮委托处理
    const mediaBtn = e.target.closest("[data-di-media]");
    if (mediaBtn) {
      e.stopPropagation();
      triggerMediaControl(mediaBtn.dataset.diMedia, mediaBtn, e);
      return;
    }
    if (e.target.closest("[data-di-mic-mute]")) {
      e.stopPropagation();
      toggleMicMute(e.target.closest("[data-di-mic-mute]"), e);
      return;
    }
    if (e.target.closest("[data-di-cancel-pw]")) {
      e.stopPropagation();
      executePowerAction("cancel_shutdown", null, e.target.closest("[data-di-cancel-pw]"), e);
      return;
    }
    const quickBtn = e.target.closest("[data-di-quick]");
    if (quickBtn) {
      e.stopPropagation();
      triggerQuickAction(quickBtn.dataset.diQuick, quickBtn, e);
      return;
    }
    const actBtn = e.target.closest("[data-di-btn]");
    if (actBtn) {
      e.stopPropagation();
      triggerButtonAction(actBtn.dataset.diBtn, actBtn, e, false);
      return;
    }
    const drawerBtn = e.target.closest("[data-di-drawer]");
    if (drawerBtn) {
      e.stopPropagation();
      state.islandExpanded = false;
      renderIsland();
      openDrawer(drawerBtn.dataset.diDrawer);
      return;
    }
    const clipBtn = e.target.closest("[data-di-clip]");
    if (clipBtn) {
      e.stopPropagation();
      haptic(8);
      if (clipBtn.dataset.diClip === "pull") {
        document.getElementById("btnPullClip")?.click();
      } else {
        document.getElementById("btnPushClip")?.click();
      }
      return;
    }
    if (e.target.closest("#btnIslandConnDetail") || e.target.closest("#btnIslandPower")) return;

    haptic(6);
    if (state.islandBanner) {
      state.islandBanner = null;
      clearTimeout(state.islandBannerTimer);
      renderIsland();
      return;
    }
    if (state.wsStatus === "offline") {
      loadConfig();
      return;
    }
    if (state.islandExpanded) {
      state.islandExpanded = false;
      renderIsland();
      return;
    }
    const now = Date.now();
    if (now - lastIslandClickTs < 280) {
      clearTimeout(islandClickTimer);
      lastIslandClickTs = 0;
      state.islandPref = state.islandPref === "multi" ? "mini" : "multi";
      localStorage.setItem("landeck_island_mode", state.islandPref);
      updateSettingsUI();
      renderIsland();
      return;
    }
    lastIslandClickTs = now;
    islandClickTimer = setTimeout(() => {
      state.islandExpanded = true;
      renderIsland();
    }, 180);
  };

  ["diSat1", "diSat2"].forEach((satId) => {
    const el = document.getElementById(satId);
    if (!el) return;
    el.onclick = () => {
      haptic(6);
      if (el.dataset.satKind === "shutdown") {
        openDrawer("drawerPower");
        return;
      }
      state.islandExpanded = !state.islandExpanded;
      renderIsland();
    };
  });
  document.getElementById("btnIslandPower").onclick = (e) => {
    e.stopPropagation();
    haptic(8);
    state.islandExpanded = false;
    renderIsland();
    openDrawer("drawerPower");
  };
  document.getElementById("btnIslandConnDetail").onclick = (e) => {
    e.stopPropagation();
    haptic(6);
    state.islandExpanded = false;
    renderIsland();
    openDrawer("drawerConn");
  };
}

// ============================================================================
// 8. 快捷 Hub + iOS 原生右推子页面
// ============================================================================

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

  if (btn.action === "launch_app" && btn.app) {
    const img = document.createElement("img");
    img.alt = "";
    img.loading = "lazy";
    img.src = `/api/app-icon/${encodeURIComponent(btn.app)}${buildAuthQuery()}`;
    img.onerror = () => {
      box.innerHTML = fallbackSvg || BRAND_ICONS.default_bolt;
    };
    box.appendChild(img);
    return box;
  }

  if (fallbackSvg) {
    box.innerHTML = fallbackSvg;
    return box;
  }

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

  // 在「系统与窗口效率」子页顶部置入电源管理入口卡（仅 owner 可见）
  if (key === "system" && state.role === "owner") {
    const pwSec = document.createElement("div");
    pwSec.className = "sub-group";
    const pwHead = document.createElement("div");
    pwHead.className = "sub-group-title";
    pwHead.textContent = t("pwSubGroup");
    pwSec.appendChild(pwHead);

    const pwGrid = document.createElement("div");
    pwGrid.className = "sub-card-grid";

    const pwCard = document.createElement("button");
    pwCard.type = "button";
    pwCard.className = "sub-action-card fx-btn";
    pwCard.style.opacity = "1";
    pwCard.innerHTML = `
      <span class="brand-icon-box"><svg class="ic accent-text" viewBox="0 0 24 24"><path d="M12 2v8"/><path d="M17.66 6.34a8 8 0 1 1-11.32 0"/></svg></span>
      <span class="sub-action-name">${escapeHtml(t("powerTitle"))}</span>
    `;
    pwCard.onclick = (e) => {
      haptic(8);
      triggerButtonFx(pwCard, e);
      openDrawer("drawerPower");
    };

    const vbCard = document.createElement("button");
    vbCard.type = "button";
    vbCard.className = "sub-action-card fx-btn";
    vbCard.style.opacity = "1";
    vbCard.innerHTML = `
      <span class="brand-icon-box"><svg class="ic accent-text" viewBox="0 0 24 24"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.5 8.5a5 5 0 0 1 0 7"/></svg></span>
      <span class="sub-action-name">${escapeHtml(t("volBrightTitle"))}</span>
    `;
    vbCard.onclick = (e) => {
      haptic(8);
      triggerButtonFx(vbCard, e);
      openDrawer("drawerVolume");
    };

    pwGrid.appendChild(pwCard);
    pwGrid.appendChild(vbCard);
    pwSec.appendChild(pwGrid);
    body.appendChild(pwSec);
  }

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
    showToast(err.message, { isErr: true });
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
    showToast(err.message, { isErr: true });
  }
}

// ============================================================================
// 9. 文件传输（Downloads\LanDeck 展示 + 单文件高亮定位）& 剪贴板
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

async function openUploadsOnPC(filename = null) {
  try {
    const res = await apiFetch("/api/open-uploads", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(filename ? { filename } : {}),
    });
    showToast(res.message || t("toastDone"));
  } catch (err) {
    showToast(err.message, { isErr: true });
  }
}

async function refreshFiles() {
  const container = document.getElementById("fileList");
  if (!container) return;
  try {
    const data = await apiFetch("/api/files");
    if (data.upload_dir_display) {
      state.uploadDirDisplay = data.upload_dir_display;
      const saveVal = document.getElementById("fileSaveDirVal");
      if (saveVal) saveVal.textContent = state.uploadDirDisplay;
    }
    if (data.latest_upload) state.latestUpload = data.latest_upload;

    container.innerHTML = "";
    if (!data.files || !data.files.length) {
      const empty = document.createElement("div");
      empty.className = "file-empty";
      empty.textContent = t("fEmpty")(state.uploadDirDisplay);
      container.appendChild(empty);
      return;
    }

    const qs = buildAuthQuery();
    data.files.forEach((f) => {
      const wrap = document.createElement("div");
      wrap.className = "file-row-wrap";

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
      wrap.appendChild(row);

      if (state.role === "owner") {
        const loc = document.createElement("button");
        loc.type = "button";
        loc.className = "file-locate-btn fx-btn owner-only";
        loc.title = t("fOpenDir");
        loc.innerHTML = '<svg class="ic-sm" viewBox="0 0 24 24"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/></svg>';
        loc.onclick = (e) => {
          haptic(8);
          triggerButtonFx(loc, e);
          openUploadsOnPC(f.name);
        };
        wrap.appendChild(loc);
      }

      container.appendChild(wrap);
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
      showToast(err.message, { isErr: true });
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
      showToast(err.message, { isErr: true });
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

  document.getElementById("btnOpenUploads").onclick = (e) => {
    haptic(8);
    triggerButtonFx(e.currentTarget, e);
    openUploadsOnPC(state.latestUpload);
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
        if (res.filename) state.latestUpload = res.filename;
        if (res.upload_dir_display) state.uploadDirDisplay = res.upload_dir_display;
        pulseIslandFile();
        showToast(res.message || t("toastUploaded")(state.uploadDirDisplay));
      } catch (err) {
        showToast(err.message, { isErr: true });
      }
    }
    status.textContent = t("toastUploaded")(state.uploadDirDisplay);
    fileInput.value = "";
    refreshFiles();
  };
}

// ============================================================================
// 10. 弹幕（主人抽屉 + 访客专属页）、抽屉与设备管理
// ============================================================================

function renderDanmakuPresets() {
  ["presetChips", "guestPresetChips"].forEach((wrapId) => {
    const wrap = document.getElementById(wrapId);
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
  });
}

async function sendDanmaku(text) {
  const clean = String(text || "").trim();
  if (!clean) return;
  haptic(12);
  ["dmPreviewText", "guestDmPreviewText"].forEach((id) => {
    const preview = document.getElementById(id);
    if (preview) {
      preview.textContent = clean;
      preview.style.color = state.danmakuColor;
    }
  });
  try {
    const res = await apiFetch("/api/danmaku", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: clean, color: state.danmakuColor, size: 30 }),
    });
    showToast(res.message || t("toastDanmakuSent"));
  } catch (err) {
    showToast(err.message, { isErr: true });
  }
}

function showConfirmModal({ title, desc, okText, action }) {
  state.pendingConfirmAction = action;
  document.getElementById("confirmTitle").textContent = title;
  document.getElementById("confirmDesc").textContent = desc;
  document.getElementById("btnConfirmOk").textContent = okText;
  document.getElementById("confirmMask").classList.remove("hidden");
}

function showConfirmRevoke(dev) {
  showConfirmModal({
    title: t("confirmRevokeTitle"),
    desc: t("confirmRevokeDesc")(dev.name),
    okText: t("devRevoke"),
    action: { kind: "revoke", dev },
  });
}

function showConfirmPower(powerAction) {
  const labelMap = { sleep: t("pwSleep"), restart: t("pwRestart"), shutdown: t("pwShutdown") };
  const label = labelMap[powerAction] || powerAction;
  showConfirmModal({
    title: t("pwConfirmTitle")(label),
    desc: t("pwConfirmDesc")(label),
    okText: t("pwConfirmOk"),
    action: { kind: "power", powerAction },
  });
}

function hideConfirmRevoke() {
  state.pendingConfirmAction = null;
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
      const roleTag = dev.role === "guest" ? ` · ${t("guestBadge")}` : "";
      const left = document.createElement("div");
      left.innerHTML = `<div style="font-weight:500"></div><div class="row-val mono" style="font-size:11.5px;margin-top:2px"></div>`;
      left.children[0].textContent = (isMe ? `${dev.name} (${t("devCurrent")})` : dev.name) + roleTag;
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

  document.querySelectorAll("[data-quick]").forEach((btn) => {
    btn.onclick = (e) => triggerQuickAction(btn.dataset.quick, btn, e);
  });
  document.querySelectorAll("[data-btn-id]").forEach((btn) => {
    btn.onclick = (e) => triggerButtonAction(btn.dataset.btnId, btn, e, btn.dataset.showCheck === "1");
  });

  // 隔空键盘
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
      showToast(err.message, { isErr: true });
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

  // 弹幕（抽屉 + 访客页双绑定）
  function bindDanmakuControls(inputId, btnId, previewId, pickerId) {
    const input = document.getElementById(inputId);
    const btn = document.getElementById(btnId);
    const preview = document.getElementById(previewId);
    if (!input || !btn) return;
    input.oninput = () => {
      if (preview) preview.textContent = input.value.trim() || "LanDeck";
    };
    btn.onclick = (e) => {
      triggerButtonFx(btn, e);
      sendDanmaku(input.value);
      input.value = "";
    };
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        sendDanmaku(input.value);
        input.value = "";
      }
    });
    document.querySelectorAll(`#${pickerId} .swatch`).forEach((sw) => {
      sw.onclick = () => {
        document.querySelectorAll(".swatch-row .swatch").forEach((x) => {
          x.classList.toggle("active", x.dataset.color === sw.dataset.color);
        });
        state.danmakuColor = sw.dataset.color;
        ["dmPreviewText", "guestDmPreviewText"].forEach((pid) => {
          const p = document.getElementById(pid);
          if (p) p.style.color = state.danmakuColor;
        });
      };
    });
  }
  bindDanmakuControls("danmakuInput", "btnSendDanmaku", "dmPreviewText", "colorPicker");
  bindDanmakuControls("guestDanmakuInput", "btnGuestSendDanmaku", "guestDmPreviewText", "guestColorPicker");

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

  document.querySelectorAll("[data-media-ctrl]").forEach((btn) => {
    btn.onclick = (e) => triggerMediaControl(btn.dataset.mediaCtrl, btn, e);
  });

  // 真·音量无级滑条（60ms 节流调用 /api/system/volume）
  const volRange = document.getElementById("volRange");
  const volPct = document.getElementById("volPctVal");
  if (volRange) {
    const flushVolume = () => {
      _volThrottleTimer = null;
      if (_volPendingVal === null) return;
      const lvl = _volPendingVal;
      _volPendingVal = null;
      apiFetch("/api/system/volume", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ level: lvl }),
      }).then((res) => {
        if (typeof res.volume_pct === "number") state.sysStatus.volume_pct = res.volume_pct;
        if (typeof res.muted === "boolean") state.sysStatus.muted = res.muted;
        syncVolumeBrightnessUI();
      }).catch(() => {});
    };
    volRange.addEventListener("pointerdown", () => { _volUserDragging = true; });
    volRange.addEventListener("pointerup", () => { _volUserDragging = false; });
    volRange.addEventListener("pointercancel", () => { _volUserDragging = false; });
    volRange.oninput = () => {
      const lvl = parseInt(volRange.value, 10);
      if (volPct) volPct.textContent = `${lvl}%`;
      state.sysStatus.volume_pct = lvl;
      _volPendingVal = lvl;
      if (!_volThrottleTimer) _volThrottleTimer = setTimeout(flushVolume, 60);
    };
    volRange.onchange = () => {
      _volUserDragging = false;
      _volPendingVal = parseInt(volRange.value, 10);
      if (_volThrottleTimer) { clearTimeout(_volThrottleTimer); _volThrottleTimer = null; }
      flushVolume();
    };
  }
  const btnVolMute = document.getElementById("btnVolMuteToggle");
  if (btnVolMute) {
    btnVolMute.onclick = async (e) => {
      haptic(8);
      triggerButtonFx(btnVolMute, e);
      try {
        const nextMuted = !state.sysStatus.muted;
        const res = await apiFetch("/api/system/volume", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ muted: nextMuted }),
        });
        state.sysStatus.muted = !!res.muted;
        if (typeof res.volume_pct === "number") state.sysStatus.volume_pct = res.volume_pct;
        syncVolumeBrightnessUI();
      } catch (err) {
        showToast(err.message, { isErr: true });
      }
    };
  }

  // 真·屏幕亮度无级滑条（60ms 节流调用 /api/system/brightness）
  const brightRange = document.getElementById("brightRange");
  const brightPct = document.getElementById("brightPctVal");
  if (brightRange) {
    const flushBright = () => {
      _brightThrottleTimer = null;
      if (_brightPendingVal === null) return;
      const lvl = _brightPendingVal;
      _brightPendingVal = null;
      apiFetch("/api/system/brightness", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ level: lvl }),
      }).then((res) => {
        if (typeof res.brightness_pct === "number") state.sysStatus.brightness_pct = res.brightness_pct;
      }).catch(() => {});
    };
    brightRange.addEventListener("pointerdown", () => { _brightUserDragging = true; });
    brightRange.addEventListener("pointerup", () => { _brightUserDragging = false; });
    brightRange.addEventListener("pointercancel", () => { _brightUserDragging = false; });
    brightRange.oninput = () => {
      const lvl = parseInt(brightRange.value, 10);
      if (brightPct) brightPct.textContent = `${lvl}%`;
      state.sysStatus.brightness_pct = lvl;
      _brightPendingVal = lvl;
      if (!_brightThrottleTimer) _brightThrottleTimer = setTimeout(flushBright, 60);
    };
    brightRange.onchange = () => {
      _brightUserDragging = false;
      _brightPendingVal = parseInt(brightRange.value, 10);
      if (_brightThrottleTimer) { clearTimeout(_brightThrottleTimer); _brightThrottleTimer = null; }
      flushBright();
    };
  }

  // 电源管理抽屉动作绑定（轻量即时 + 定时关机 + 高危二次确认）
  document.querySelectorAll("[data-power-act]").forEach((btn) => {
    btn.onclick = (e) => executePowerAction(btn.dataset.powerAct, null, btn, e);
  });
  document.querySelectorAll("[data-schedule-min]").forEach((btn) => {
    btn.onclick = (e) => executePowerAction("schedule_shutdown", parseInt(btn.dataset.scheduleMin, 10), btn, e);
  });
  document.querySelectorAll("[data-power-confirm]").forEach((btn) => {
    btn.onclick = (e) => {
      haptic(10);
      triggerButtonFx(btn, e);
      showConfirmPower(btn.dataset.powerConfirm);
    };
  });
  const btnCancelShutdown = document.getElementById("btnCancelShutdown");
  if (btnCancelShutdown) {
    btnCancelShutdown.onclick = (e) => executePowerAction("cancel_shutdown", null, btnCancelShutdown, e);
  }

  document.getElementById("btnConfirmCancel").onclick = hideConfirmRevoke;
  document.getElementById("confirmMask").addEventListener("click", (e) => {
    if (e.target === e.currentTarget) hideConfirmRevoke();
  });
  document.getElementById("btnConfirmOk").onclick = async () => {
    const act = state.pendingConfirmAction;
    hideConfirmRevoke();
    if (!act) return;
    if (act.kind === "revoke" && act.dev) {
      try {
        await apiFetch(`/api/devices/${encodeURIComponent(act.dev.id)}`, { method: "DELETE" });
        showToast(t("toastRevoked"));
        refreshDevicesList();
      } catch (err) {
        showToast(err.message, { isErr: true });
      }
    } else if (act.kind === "power" && act.powerAction) {
      closeAllDrawers();
      await executePowerAction(act.powerAction);
    }
  };
}

// ============================================================================
// 11. 导航悬浮胶囊、设置页与配对盘绑定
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

  const natVal = document.getElementById("setNaturalScrollVal");
  if (natVal) natVal.textContent = state.naturalScroll ? t("stScrollNatural") : t("stScrollClassic");

  const posVal = document.getElementById("setBtnPosVal");
  if (posVal) posVal.textContent = state.buttonsTop ? t("stBtnTop") : t("stBtnBottom");
  document.getElementById("page-control")?.classList.toggle("mouse-mode", state.buttonsTop);

  const railVal = document.getElementById("setRailVal");
  if (railVal) {
    railVal.textContent = state.showScrollRail ? t("stOn") : t("stOff");
    railVal.className = "row-val " + (state.showScrollRail ? "accent-text" : "");
  }
  document.getElementById("scrollRail")?.classList.toggle("hidden", !state.showScrollRail);

  const islVal = document.getElementById("setIslandModeVal");
  if (islVal) islVal.textContent = state.islandPref === "multi" ? t("stIslandMulti") : t("stIslandMini");

  const clipVal = document.getElementById("setAutoClipVal");
  if (clipVal) {
    clipVal.textContent = state.autoSyncClip ? t("stOn") : t("stOff");
    clipVal.className = "row-val " + (state.autoSyncClip ? "accent-text" : "");
  }

  const verEl = document.getElementById("setVerVal");
  if (verEl) verEl.textContent = CLIENT_BUILD ? `v${state.version} · ${CLIENT_BUILD.slice(0, 6)}` : `v${state.version}`;
}

function getVisibleNavButtons() {
  return Array.from(document.querySelectorAll(".bottom-nav .nav-item:not(.hidden)"));
}

function updateNavPillPosition() {
  const visibleBtns = getVisibleNavButtons();
  const activeVisualIdx = Math.max(0, visibleBtns.findIndex((b) => b.dataset.target === state.activePageId));
  const pill = document.getElementById("navPill");
  if (pill) {
    pill.style.transform = `translateX(${activeVisualIdx * 100}%)`;
  }
}

function switchToPage(pageId) {
  state.activePageId = pageId;
  state.islandExpanded = false;
  closeSubpage();
  document.querySelectorAll(".root-pages .page").forEach((p) => {
    p.classList.toggle("active", p.id === pageId);
  });
  document.querySelectorAll(".bottom-nav .nav-item").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.target === pageId);
  });
  updateNavPillPosition();
  renderIsland();
  if (pageId === "page-files") refreshFiles();
}

function bindNavigationAndSettings() {
  document.querySelectorAll(".bottom-nav .nav-item").forEach((btn) => {
    btn.onclick = () => {
      haptic(6);
      switchToPage(btn.dataset.target);
    };
  });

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

  // 子页面左侧边缘右滑返回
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

  document.getElementById("btnSetReconnect").onclick = (e) => {
    haptic(8);
    triggerButtonFx(e.currentTarget, e);
    loadConfig();
  };
  document.getElementById("btnSetRefreshUI").onclick = (e) => {
    haptic(8);
    triggerButtonFx(e.currentTarget, e);
    forceReloadToLatest("manual", { manual: true });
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

  document.getElementById("btnToggleNaturalScroll").onclick = (e) => {
    haptic(8);
    triggerButtonFx(e.currentTarget, e);
    state.naturalScroll = !state.naturalScroll;
    localStorage.setItem("landeck_natural_scroll", state.naturalScroll ? "1" : "0");
    updateSettingsUI();
  };

  document.getElementById("btnToggleButtonsTop").onclick = (e) => {
    haptic(8);
    triggerButtonFx(e.currentTarget, e);
    state.buttonsTop = !state.buttonsTop;
    localStorage.setItem("landeck_buttons_top", state.buttonsTop ? "1" : "0");
    updateSettingsUI();
  };

  document.getElementById("btnToggleRail").onclick = (e) => {
    haptic(8);
    triggerButtonFx(e.currentTarget, e);
    state.showScrollRail = !state.showScrollRail;
    localStorage.setItem("landeck_scroll_rail", state.showScrollRail ? "1" : "0");
    updateSettingsUI();
  };

  document.getElementById("btnToggleIslandStyle").onclick = (e) => {
    haptic(8);
    triggerButtonFx(e.currentTarget, e);
    state.islandPref = state.islandPref === "multi" ? "mini" : "multi";
    localStorage.setItem("landeck_island_mode", state.islandPref);
    updateSettingsUI();
    renderIsland();
  };

  document.getElementById("btnToggleAutoClip").onclick = (e) => {
    haptic(8);
    triggerButtonFx(e.currentTarget, e);
    state.autoSyncClip = !state.autoSyncClip;
    localStorage.setItem("landeck_auto_clip", state.autoSyncClip ? "1" : "0");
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

  // 4 位数字配对盘
  const pinInput = document.getElementById("pinInput");
  pinInput.oninput = async () => {
    const clean = pinInput.value.replace(/\D/g, "").slice(0, 4);
    pinInput.value = clean;
    renderPinBoxes(clean);
    if (clean.length === 4) {
      const ok = await exchangeCredentials({ pin: clean });
      if (ok) await loadConfig();
    }
  };
  document.getElementById("btnSubmitPin").onclick = async (e) => {
    triggerButtonFx(e.currentTarget, e);
    const ok = await exchangeCredentials({ pin: pinInput.value });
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

// 每 1 秒驱动定时关机倒计时与 SMTC 播放进度条原地平滑跳动（零额外网络请求）
setInterval(() => {
  const s = state.sysStatus || {};
  const hasCountdown = !!formatCountdown(s.shutdown_at);
  const mediaPlaying = !!(s.media && s.media.status === "playing" && Number(s.media.duration_s || 0) > 0);
  if (hasCountdown) {
    syncPowerDrawerUI();
    renderIsland();
  } else if (mediaPlaying && state.islandExpanded) {
    const pos = getLiveMediaPos(s.media);
    const posEl = document.getElementById("diSmtcPos");
    const fillEl = document.getElementById("diSmtcFill");
    if (posEl) posEl.textContent = formatMediaTime(pos);
    if (fillEl) fillEl.style.width = `${Math.min(100, (pos / Number(s.media.duration_s)) * 100).toFixed(1)}%`;
  }
}, 1000);

// 后台切回前台时主动探测后端前端构建指纹，小版本更新免删主屏图标自动热刷新
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) probeServerVersion();
});
window.addEventListener("pageshow", (e) => {
  if (e.persisted) probeServerVersion();
});

initPreferences();
bindNavigationAndSettings();
bindTrackpad();
bindDrawers();
bindFilesAndClipboard();
updateSettingsUI();
bootstrapAuth();
