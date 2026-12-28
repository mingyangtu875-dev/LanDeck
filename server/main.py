"""
LanDeck 核心服务端 (FastAPI + WebSocket) · v1.1.2
- 兼容源码运行与 PyInstaller 单文件 .exe 运行
- 触控板低延迟 WS 通道（move / click / scroll / mouse_down / mouse_up + 断线自动释放防卡死）
- psutil 每 2s 推送电脑状态（CPU / 内存 / 电量 / 前台窗口 / 媒体状态，无连接时零消耗）
- 文件直存 Downloads\\LanDeck（防路径穿越 + 500MB 流式上限 + 托盘提醒 + 高亮定位）
- 校园网安全 4 件套（一键全踢重置、新设备电脑确认弹窗、访客权限强制拦截、最近 20 条安全日志）
"""

from __future__ import annotations

import asyncio
import hashlib
import html as html_lib
import io
import json
import math
import os
import re
import secrets
import shutil
import socket
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

import qrcode
import qrcode.image.svg
from fastapi import (
    Depends,
    FastAPI,
    File,
    Header,
    HTTPException,
    Query,
    Request,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

try:
    import psutil  # type: ignore[import-untyped]
except Exception:
    psutil = None  # type: ignore[assignment]

from . import firewall, updater, win_control
from .danmaku import DesktopDanmakuEngine
from .state import StateStore
from .system_bridge import detect_network_profiles, system_bridge

# 初始化 psutil CPU 采样基准，避免首次推送读数为 0%
if psutil is not None:
    try:
        psutil.cpu_percent(interval=None)
    except Exception:
        pass


def is_frozen() -> bool:
    """判断当前是否以 PyInstaller 单文件 .exe 形态运行。"""
    return bool(getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"))


def get_resource_dir() -> Path:
    """只读静态资源根目录（单文件模式指向临时解压目录 _MEIPASS，源码模式指向项目根目录）。"""
    if is_frozen():
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent.parent


def get_runtime_dir() -> Path:
    """可写运行数据目录（用于存放用户可编辑的 config.json 与 state.json）。"""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def _resolve_upload_dir() -> tuple[Path, str]:
    """优先使用用户 Downloads\\LanDeck 目录方便一眼找到文件，失败时回退到运行目录下 uploads。"""
    env_override = os.environ.get("LANDECK_UPLOAD_DIR", "").strip()
    if env_override:
        p = Path(env_override).resolve()
        p.mkdir(parents=True, exist_ok=True)
        return p, r"Downloads\LanDeck"
    try:
        downloads_dir = Path.home() / "Downloads" / "LanDeck"
        downloads_dir.mkdir(parents=True, exist_ok=True)
        return downloads_dir, r"Downloads\LanDeck"
    except Exception:
        fallback = get_runtime_dir() / "uploads"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback, "uploads"


RESOURCE_DIR = get_resource_dir()
RUNTIME_DIR = get_runtime_dir()
WEB_DIR = RESOURCE_DIR / "web"
UPLOAD_DIR, UPLOAD_DIR_DISPLAY = _resolve_upload_dir()
BUNDLED_CONFIG_PATH = RESOURCE_DIR / "server" / "config.json"
CONFIG_PATH = (RUNTIME_DIR / "config.json") if is_frozen() else BUNDLED_CONFIG_PATH
STATE_PATH = Path(os.environ["LANDECK_STATE_PATH"]).resolve() if os.environ.get("LANDECK_STATE_PATH") else (RUNTIME_DIR / "state.json")

_FROZEN_ASSET_HASH: str | None = None


def get_asset_hash() -> str:
    """基于前端文件内容计算 10 位指纹：小版本改动自动变更，彻底消除 iOS PWA 旧缓存。"""
    global _FROZEN_ASSET_HASH
    if _FROZEN_ASSET_HASH is not None:
        return _FROZEN_ASSET_HASH
    h = hashlib.sha256()
    h.update(updater.APP_VERSION.encode("utf-8"))
    for fname in ("index.html", "style.css", "app.js", "manifest.json"):
        p = WEB_DIR / fname
        if p.is_file():
            h.update(fname.encode("utf-8"))
            h.update(p.read_bytes())
    digest = h.hexdigest()[:10]
    if is_frozen():
        _FROZEN_ASSET_HASH = digest
    return digest

MAX_UPLOAD_BYTES = 500 * 1024 * 1024  # 单文件上传硬上限 500 MB
GUEST_TICKET_TTL_SECONDS = 900.0      # 访客配对二维码 15 分钟有效，一键全踢立即作废

_WIN_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}
_MEDIA_WINDOW_KEYWORDS = (
    "bilibili", "哔哩哔哩", "youtube", "spotify", "网易云", "qq音乐", "qq music",
    "抖音", "music", "potplayer", "vlc", "foobar", "腾讯视频", "爱奇艺", "优酷", "播客",
)

if is_frozen() and not CONFIG_PATH.exists() and BUNDLED_CONFIG_PATH.exists():
    try:
        shutil.copy2(BUNDLED_CONFIG_PATH, CONFIG_PATH)
    except OSError:
        pass


def _ip_priority(ip: str) -> tuple[int, str]:
    """优先真实局域网 Wi-Fi/以太网 IP，将代理 TUN (198.18.*) / 链路本地 (169.254.*) 排到最后。"""
    if ip.startswith("192.168."):
        return (0, ip)
    if ip.startswith("10."):
        return (1, ip)
    if ip.startswith("172."):
        try:
            second = int(ip.split(".")[1])
            if 16 <= second <= 31:
                return (2, ip)
        except ValueError:
            pass
    if ip.startswith("198.18.") or ip.startswith("198.19."):
        return (8, ip)
    if ip.startswith("169.254."):
        return (9, ip)
    return (5, ip)


def get_all_lan_ips() -> list[str]:
    """枚举本机所有可用局域网 IPv4 地址，按真实局域网优先级排序。"""
    found: set[str] = set()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                found.add(ip)
    except OSError:
        pass

    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith("127.") and not ip.startswith("169.254."):
                found.add(ip)
    except OSError:
        pass

    if not found:
        return ["127.0.0.1"]
    return sorted(found, key=_ip_priority)


def get_lan_ip() -> str:
    return get_all_lan_ips()[0]


def load_deck_config() -> dict[str, Any]:
    """每次请求实时读取按键配置，用户编辑保存 config.json 后无需重启即可生效。"""
    target = CONFIG_PATH if CONFIG_PATH.exists() else BUNDLED_CONFIG_PATH
    with target.open("r", encoding="utf-8") as f:
        return json.load(f)


def build_button_index(cfg: dict[str, Any]) -> dict[str, dict[str, Any]]:
    index: dict[str, dict[str, Any]] = {}
    for cat in cfg.get("categories", []):
        for btn in cat.get("buttons", []):
            index[btn["id"]] = btn
    return index


def generate_qr_svg(data: str) -> str:
    img = qrcode.make(data, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2)
    buf = io.BytesIO()
    img.save(buf)
    return buf.getvalue().decode("utf-8")


def sanitize_upload_filename(raw_name: str | None) -> str:
    """严格清洗上传文件名：防 ../ 与 ..\\ 路径穿越、剔除控制字符与 Windows 非法字符。"""
    text = str(raw_name or "").replace("\x00", "")
    # 同时按 POSIX / 与 Windows \ 分割，确保无论来自 iOS/Android/恶意客户端都只取最后段
    segments = [seg for seg in re.split(r"[/\\]+", text) if seg]
    base = segments[-1] if segments else ""
    base = re.sub(r"[\x00-\x1f\x7f<>:\"/\\|?*]+", "_", base)
    while ".." in base:
        base = base.replace("..", "_")
    base = base.strip(" .")
    if not base:
        return "upload.bin"
    stem = Path(base).stem.upper()
    if stem in _WIN_RESERVED_NAMES:
        base = f"_{base}"
    if len(base) > 180:
        p = Path(base)
        base = p.stem[:160] + p.suffix[:20]
    return base


# ==========================================================================
# 防爆破限流器：按客户端 IP 统计连续认证失败次数，错 5 次锁定 60 秒 (HTTP 429)
# ==========================================================================

MAX_AUTH_FAILURES = 5
AUTH_LOCKOUT_SECONDS = 60.0


class AuthRateLimiter:
    def __init__(self, max_failures: int = MAX_AUTH_FAILURES, lock_seconds: float = AUTH_LOCKOUT_SECONDS) -> None:
        self.max_failures = max_failures
        self.lock_seconds = lock_seconds
        self._lock = threading.Lock()
        self._records: dict[str, dict[str, float]] = {}

    def check_locked(self, client_ip: str) -> int:
        now = time.monotonic()
        with self._lock:
            rec = self._records.get(client_ip)
            if not rec:
                return 0
            lock_until = rec.get("lock_until", 0.0)
            if lock_until > now:
                return max(1, int(math.ceil(lock_until - now)))
            if lock_until > 0.0:
                self._records.pop(client_ip, None)
            return 0

    def record_failure(self, client_ip: str) -> int:
        now = time.monotonic()
        with self._lock:
            rec = self._records.setdefault(client_ip, {"count": 0.0, "lock_until": 0.0})
            if rec["lock_until"] > now:
                return max(1, int(math.ceil(rec["lock_until"] - now)))
            rec["count"] += 1.0
            if rec["count"] >= self.max_failures:
                rec["lock_until"] = now + self.lock_seconds
                rec["count"] = 0.0
                return int(self.lock_seconds)
            return 0

    def record_success(self, client_ip: str) -> None:
        with self._lock:
            self._records.pop(client_ip, None)


def _format_429_payload(sec: int) -> dict[str, Any]:
    return {
        "detail": f"输错次数过多，请 {sec} 秒后重试（可在电脑右下角托盘查看最新配对码）",
        "detail_en": f"Too many failed attempts. Retry in {sec}s (check the system tray for PIN).",
        "retry_after": sec,
    }


def _raise_429(sec: int) -> None:
    raise HTTPException(
        status_code=429,
        detail=_format_429_payload(sec),
        headers={"Retry-After": str(sec)},
    )


# ==========================================================================
# 全局运行时状态、短时访客票据与系统遥测采集
# ==========================================================================

state_store = StateStore(STATE_PATH, RESOURCE_DIR)
auth_limiter = AuthRateLimiter()

SERVER_PIN: str = os.environ.get("LANDECK_PIN") or state_store.get_pin()
SERVER_PORT: int = int(os.environ.get("LANDECK_PORT", "8765"))
HOSTNAME: str = socket.gethostname()
MDNS_HOST: str = f"{HOSTNAME}.local"
LAN_IP: str = get_lan_ip()
SHUTDOWN_CALLBACK: Callable[[], None] | None = None
TRAY_NOTIFY_CALLBACK: Callable[[str, str], None] | None = None
LATEST_UPLOAD_FILENAME: str | None = None

danmaku_engine = DesktopDanmakuEngine()
connected_clients: dict[WebSocket, dict[str, Any]] = {}
_event_loop: asyncio.AbstractEventLoop | None = None
_telemetry_task: asyncio.Task | None = None
_owner_events_task: asyncio.Task | None = None

_guest_ticket_lock = threading.Lock()
_guest_tickets: dict[str, float] = {}  # ticket -> expire_monotonic

_media_state_lock = threading.Lock()
_media_playing_hint: bool = False
_media_hint_expires: float = 0.0

_net_state_lock = threading.Lock()
_last_net_sample: tuple[float, int, int] | None = None

_SCENE_RULES: list[tuple[str, tuple[str, ...], tuple[str, ...]]] = [
    # (scene_id, process_names_lower, window_keywords_lower)
    (
        "music",
        ("cloudmusic.exe", "qqmusic.exe", "spotify.exe", "applemusic.exe", "kugou.exe", "kwmusic.exe", "foobar2000.exe", "music.ui.exe"),
        ("网易云音乐", "qq音乐", "qq music", "spotify", "apple music", "酷狗", "酷我", "汽水音乐"),
    ),
    (
        "video",
        ("potplayermini64.exe", "potplayermini.exe", "vlc.exe", "bilibili.exe", "douyin.exe", "qqlive.exe", "qyclient.exe", "mpv.exe"),
        ("哔哩哔哩", "bilibili", "youtube", "抖音", "腾讯视频", "爱奇艺", "优酷", "netflix", "potplayer", "vlc"),
    ),
    (
        "ppt",
        ("powerpnt.exe", "wpp.exe", "keynote.exe", "wemeetapp.exe"),
        ("powerpoint", "幻灯片放映", "wps 演示", "演示文稿", ".pptx", ".ppt", "腾讯会议"),
    ),
    (
        "coding",
        ("code.exe", "cursor.exe", "windsurf.exe", "pycharm64.exe", "idea64.exe", "devenv.exe", "windowsterminal.exe", "wt.exe", "powershell.exe", "cmd.exe", "antigravity.exe"),
        ("visual studio code", "cursor", "pycharm", "intellij", "terminal", "powershell", "github", "deepseek", "chatgpt", "claude"),
    ),
    (
        "chat",
        ("weixin.exe", "wechat.exe", "qq.exe", "feishu.exe", "lark.exe", "dingtalk.exe", "discord.exe", "telegram.exe", "workbuddy.exe"),
        ("微信", "wechat", "qq", "飞书", "lark", "钉钉", "discord", "telegram", "workbuddy"),
    ),
    (
        "game",
        ("steam.exe", "steamwebhelper.exe", "wegame.exe", "epicgameslauncher.exe", "valorant.exe", "cs2.exe", "genshinimpact.exe", "yuanshen.exe", "starrail.exe", "league of legends.exe"),
        ("steam", "wegame", "epic games", "原神", "崩坏", "英雄联盟", "无畏契约"),
    ),
    (
        "browser",
        ("msedge.exe", "chrome.exe", "firefox.exe", "brave.exe", "arc.exe", "opera.exe", "360chrome.exe"),
        ("edge", "chrome", "firefox", "知乎", "小红书", "学习通", "中国知网", "百度网盘"),
    ),
]


def _classify_app_scene(proc_name: str, title: str, cpu_pct: int, media_hint: bool) -> tuple[str, str]:
    """根据前台进程名与窗口标题识别电脑当前场景，返回 (scene, scene_app_label)。"""
    p = (proc_name or "").lower().strip()
    t_low = (title or "").lower().strip()

    # 浏览器内看视频/听歌/写代码/看网课优先按内容场景识别，让灵动岛更懂你在做什么
    for scene_id, procs, kws in _SCENE_RULES:
        if scene_id == "browser":
            continue
        if p in procs or any(kw in t_low for kw in kws):
            label = p.removesuffix(".exe") if p else scene_id
            return scene_id, label

    if p in _SCENE_RULES[-1][1] or any(kw in t_low for kw in _SCENE_RULES[-1][2]):
        return "browser", (p.removesuffix(".exe") if p else "browser")

    if media_hint:
        return "music", "media"
    if cpu_pct >= 72 and p and p not in ("explorer.exe", "taskmgr.exe"):
        return "game", p.removesuffix(".exe")
    return "desktop", (p.removesuffix(".exe") if p else "desktop")


def _mark_media_hint(toggle: bool = False) -> None:
    """记录近期媒体键操作，用于灵动岛卫星声波圆岛轻量状态判断。"""
    global _media_playing_hint, _media_hint_expires
    now = time.monotonic()
    with _media_state_lock:
        if toggle:
            if now < _media_hint_expires:
                _media_playing_hint = not _media_playing_hint
            else:
                _media_playing_hint = True
        else:
            _media_playing_hint = True
        _media_hint_expires = now + 180.0 if _media_playing_hint else 0.0


def _issue_guest_ticket() -> str:
    """生成 15 分钟有效的访客配对票据（不暴露主人 4 位 PIN，防室友提权）。"""
    now = time.monotonic()
    ticket = secrets.token_urlsafe(12)
    with _guest_ticket_lock:
        expired = [k for k, exp in _guest_tickets.items() if exp <= now]
        for k in expired:
            _guest_tickets.pop(k, None)
        _guest_tickets[ticket] = now + GUEST_TICKET_TTL_SECONDS
    return ticket


def _verify_guest_ticket(ticket: str) -> bool:
    if not ticket:
        return False
    now = time.monotonic()
    with _guest_ticket_lock:
        exp = _guest_tickets.get(ticket)
        if exp is None:
            return False
        if exp <= now:
            _guest_tickets.pop(ticket, None)
            return False
        return True


def _clear_guest_tickets() -> None:
    with _guest_ticket_lock:
        _guest_tickets.clear()


def collect_system_status() -> dict[str, Any]:
    """轻量采集 CPU / 内存 / 电量 / 实时网速 / 前台进程与场景标签（缺失 psutil 时优雅降级）。"""
    global _last_net_sample
    raw_title, fg_pid = win_control.get_active_window_info()
    active_window = (raw_title or "桌面")[:44]
    title_l = active_window.lower()

    active_process = ""
    if psutil is not None and fg_pid > 0:
        try:
            active_process = psutil.Process(fg_pid).name() or ""
        except Exception:
            active_process = ""

    with _media_state_lock:
        hint_active = _media_playing_hint and (time.monotonic() < _media_hint_expires)

    cpu_pct: int | None = None
    mem_pct: int | None = None
    mem_used_gb: float | None = None
    mem_total_gb: float | None = None
    battery_pct: int | None = None
    battery_plugged: bool | None = None
    net_down_kbps: float = 0.0
    net_up_kbps: float = 0.0

    if psutil is not None:
        try:
            cpu_pct = int(round(float(psutil.cpu_percent(interval=None))))
        except Exception:
            cpu_pct = None
        try:
            vm = psutil.virtual_memory()
            mem_pct = int(round(float(vm.percent)))
            mem_used_gb = round(float(vm.used) / (1024 ** 3), 1)
            mem_total_gb = round(float(vm.total) / (1024 ** 3), 1)
        except Exception:
            pass
        try:
            bat = psutil.sensors_battery()
            if bat is not None:
                battery_pct = int(round(float(bat.percent)))
                battery_plugged = bool(bat.power_plugged)
        except Exception:
            pass
        try:
            nio = psutil.net_io_counters()
            now_mono = time.monotonic()
            with _net_state_lock:
                if _last_net_sample is not None:
                    dt = now_mono - _last_net_sample[0]
                    if dt >= 0.25:
                        net_down_kbps = round(max(0.0, (nio.bytes_recv - _last_net_sample[1]) / 1024.0 / dt), 1)
                        net_up_kbps = round(max(0.0, (nio.bytes_sent - _last_net_sample[2]) / 1024.0 / dt), 1)
                        _last_net_sample = (now_mono, nio.bytes_recv, nio.bytes_sent)
                else:
                    _last_net_sample = (now_mono, nio.bytes_recv, nio.bytes_sent)
        except Exception:
            pass

    cpu_val = cpu_pct if cpu_pct is not None else 0
    net_down_mbps = round(net_down_kbps / 1024.0, 2)
    net_up_mbps = round(net_up_kbps / 1024.0, 2)

    # 读取 Windows 底层原生状态（SMTC / WASAPI / WMI 亮度 / 定时关机），全部隔离异常优雅降级
    audio = system_bridge.get_audio_state()
    brightness_supported, brightness_pct = system_bridge.get_brightness_info()
    media = system_bridge.get_media_state()
    shutdown_at = system_bridge.get_shutdown_at()

    scene, scene_app = _classify_app_scene(active_process, active_window, cpu_val, hint_active)
    smtc_playing = bool(media and media.get("status") == "playing")
    if smtc_playing and scene == "desktop":
        scene = "music"
        scene_app = media.get("app_name") or "media"
    media_active = smtc_playing or hint_active or scene in ("music", "video") or any(kw in title_l for kw in _MEDIA_WINDOW_KEYWORDS)

    return {
        "cpu_pct": cpu_val,
        "mem_pct": mem_pct if mem_pct is not None else 0,
        "mem_used_gb": mem_used_gb if mem_used_gb is not None else 0.0,
        "mem_total_gb": mem_total_gb if mem_total_gb is not None else 0.0,
        "battery_pct": battery_pct,
        "battery_plugged": battery_plugged,
        "net_down_kbps": net_down_kbps,
        "net_up_kbps": net_up_kbps,
        "net_down_mbps": net_down_mbps,
        "net_up_mbps": net_up_mbps,
        "active_window": active_window,
        "active_process": active_process,
        "scene": scene,
        "scene_app": scene_app,
        "media_active": media_active,
        "volume_pct": audio.get("volume_pct"),
        "muted": bool(audio.get("muted", False)),
        "mic_active": bool(audio.get("mic_active", False)),
        "mic_app": str(audio.get("mic_app", "")),
        "mic_muted": bool(audio.get("mic_muted", False)),
        "brightness_supported": bool(brightness_supported),
        "brightness_pct": brightness_pct,
        "media": media,
        "shutdown_at": shutdown_at,
        "psutil_available": psutil is not None,
    }


def init_runtime_state(*, override_pin: str | None = None, disable_pin: bool = False, port: int = 8765) -> str:
    global SERVER_PIN, SERVER_PORT
    SERVER_PORT = port
    if disable_pin:
        SERVER_PIN = ""
    elif override_pin is not None:
        SERVER_PIN = override_pin.strip()
    else:
        SERVER_PIN = state_store.get_pin()
    state_store.sync_autostart_on_boot()
    return SERVER_PIN


def _close_all_ws_sync(reason: str = "PIN reset") -> None:
    loop = _event_loop
    if loop is None or loop.is_closed():
        return
    for ws in list(connected_clients.keys()):
        try:
            asyncio.run_coroutine_threadsafe(ws.close(code=4001, reason=reason), loop)
        except Exception:
            pass


def _close_device_ws_sync(device_id: str, reason: str = "Device revoked") -> None:
    loop = _event_loop
    if loop is None or loop.is_closed():
        return
    for ws, meta in list(connected_clients.items()):
        if meta.get("device_id") == device_id:
            try:
                asyncio.run_coroutine_threadsafe(ws.close(code=4001, reason=reason), loop)
            except Exception:
                pass


def _broadcast_ws_event_sync(payload: dict[str, Any]) -> None:
    loop = _event_loop
    if loop is None or loop.is_closed():
        return
    for ws in list(connected_clients.keys()):
        try:
            asyncio.run_coroutine_threadsafe(ws.send_json(payload), loop)
        except Exception:
            pass


def revoke_all_and_disconnect(*, actor_ip: str = "127.0.0.1") -> str:
    """一键全踢：清空全部信任设备、作废访客票据、强制断开所有在线 WS、生成新 4 位 PIN 并记录日志。"""
    global SERVER_PIN
    new_pin = state_store.reset_pin()
    SERVER_PIN = new_pin
    _clear_guest_tickets()
    _close_all_ws_sync("Revoked all devices")
    state_store.add_security_log(
        "revoke_all",
        ip=actor_ip,
        device="PC Local",
        detail="已踢出全部设备并重置配对码与密钥",
    )
    return new_pin


# 向下兼容旧函数名
reset_pin_and_disconnect = revoke_all_and_disconnect


def _client_ip(request: Request) -> str:
    return (request.client.host if request.client else "") or "unknown"


def verify_auth(
    request: Request,
    x_landeck_token: str | None = Header(default=None),
    x_landeck_pin: str | None = Header(default=None),
    token: str | None = Query(default=None),
    pin: str | None = Query(default=None),
) -> dict[str, Any]:
    """统一双轨鉴权：优先校验永久设备 Token（含 owner/guest 角色），向下兼容固定 PIN；错 5 次触发 429。"""
    if not SERVER_PIN:
        ctx = {"mode": "open", "device_id": None, "device_name": "Open Client", "role": "owner"}
        request.state.auth = ctx
        return ctx

    ip = _client_ip(request)
    locked_sec = auth_limiter.check_locked(ip)
    if locked_sec > 0:
        _raise_429(locked_sec)

    provided_token = (x_landeck_token or token or "").strip()
    if provided_token:
        dev = state_store.verify_token(provided_token)
        if dev is not None:
            auth_limiter.record_success(ip)
            ctx = {
                "mode": "token",
                "device_id": dev["id"],
                "device_name": dev["name"],
                "role": dev.get("role", "owner"),
            }
            request.state.auth = ctx
            return ctx

    provided_pin = (x_landeck_pin or pin or "").strip()
    if provided_pin and secrets.compare_digest(provided_pin, SERVER_PIN):
        auth_limiter.record_success(ip)
        ctx = {"mode": "pin", "device_id": None, "device_name": "PIN Client", "role": "owner"}
        request.state.auth = ctx
        return ctx

    if provided_token or provided_pin:
        lock_sec = auth_limiter.record_failure(ip)
        if lock_sec > 0:
            state_store.add_security_log("rate_limited", ip=ip, detail=f"连续认证失败，已锁定 {lock_sec} 秒")
            _raise_429(lock_sec)

    raise HTTPException(status_code=401, detail="配对码（PIN）或设备授权无效，请重新配对")


def require_owner(auth: dict[str, Any] = Depends(verify_auth)) -> dict[str, Any]:
    """强制主人权限拦截：访客 (guest) 仅允许弹幕与快传，操控鼠标/键盘/锁屏/剪贴板一律 403。"""
    if auth.get("role") != "owner":
        raise HTTPException(status_code=403, detail="访客模式仅允许发送弹幕与快传文件")
    return auth


def require_local(request: Request) -> None:
    """敏感管理操作仅允许电脑本机 127.0.0.1 / ::1 调用。"""
    client_host = request.client.host if request.client else ""
    if client_host not in ("127.0.0.1", "::1", "localhost"):
        raise HTTPException(status_code=403, detail="该操作仅允许在电脑本机执行")


app = FastAPI(title="LanDeck", version=updater.APP_VERSION)


async def _broadcast_owner_ws(payload: dict[str, Any]) -> int:
    """严格仅向 role == 'owner' 的在线 WebSocket 推送敏感事件（剪贴板接力 / 系统通知穿透），绝不泄露给访客。"""
    sent = 0
    stale: list[WebSocket] = []
    for ws, meta in list(connected_clients.items()):
        if meta.get("role") != "owner":
            continue
        try:
            await ws.send_json(payload)
            sent += 1
        except Exception:
            stale.append(ws)
    for ws in stale:
        connected_clients.pop(ws, None)
    return sent


async def _telemetry_broadcast_loop() -> None:
    """仅当存在活跃 WS 客户端时，每 2000ms 采集并广播一次电脑状态给多岛灵动岛（零连接零消耗）。"""
    while True:
        await asyncio.sleep(2.0)
        if not connected_clients:
            continue
        try:
            snapshot = await asyncio.to_thread(collect_system_status)
        except Exception:
            continue
        payload = {"type": "sys_status", "data": snapshot}
        stale: list[WebSocket] = []
        for ws in list(connected_clients.keys()):
            try:
                await ws.send_json(payload)
            except Exception:
                stale.append(ws)
        for ws in stale:
            connected_clients.pop(ws, None)


async def _owner_events_loop() -> None:
    """仅当存在 owner 在线客户端时，每 800ms 零锁监听电脑剪贴板变更，并按开关轮询实验性系统通知。"""
    tick = 0
    while True:
        await asyncio.sleep(0.8)
        has_owner = any(meta.get("role") == "owner" for meta in list(connected_clients.values()))
        if not has_owner:
            continue

        # 1) 零锁剪贴板变更推送（仅 owner 可见）
        try:
            clip_evt = await asyncio.to_thread(system_bridge.poll_clipboard_change)
            if clip_evt:
                await _broadcast_owner_ws({"type": "clipboard_update", **clip_evt})
        except Exception:
            pass

        # 2) 实验性电脑通知穿透（默认关闭，仅开启时每 ~1.6s 轮询只读快照）
        tick += 1
        if tick % 2 == 0:
            try:
                if state_store.get_security_settings().get("enable_notif_mirror"):
                    notifs = await asyncio.to_thread(system_bridge.poll_windows_notifications)
                    for item in notifs:
                        await _broadcast_owner_ws({"type": "pc_notification", **item})
            except Exception:
                pass


@app.on_event("startup")
async def _on_startup() -> None:
    global _event_loop, _telemetry_task, _owner_events_task
    _event_loop = asyncio.get_running_loop()
    if _telemetry_task is None or _telemetry_task.done():
        _telemetry_task = asyncio.create_task(_telemetry_broadcast_loop())
    if _owner_events_task is None or _owner_events_task.done():
        _owner_events_task = asyncio.create_task(_owner_events_loop())


@app.on_event("shutdown")
async def _on_shutdown() -> None:
    global _telemetry_task, _owner_events_task
    for task in (_telemetry_task, _owner_events_task):
        if task is not None and not task.done():
            task.cancel()
    _telemetry_task = None
    _owner_events_task = None


@app.middleware("http")
async def disable_web_cache(request: Request, call_next):
    """彻底禁止 iOS Safari / 主屏 PWA 缓存前端页面、静态脚本与状态接口，并移除 ETag/Last-Modified 避免 304 脏缓存。"""
    response = await call_next(request)
    path = request.url.path
    if path in ("/", "/manifest.json", "/api/health", "/api/config") or path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
        if "etag" in response.headers:
            del response.headers["etag"]
        if "last-modified" in response.headers:
            del response.headers["last-modified"]
    return response


app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")


# ==========================================================================
# Pydantic 请求模型
# ==========================================================================

class PairRequest(BaseModel):
    pin: str = ""
    guest_code: str = ""
    role: str = "owner"
    device_name: str = "Mobile Browser"


class AutostartRequest(BaseModel):
    enabled: bool


class SecuritySettingsRequest(BaseModel):
    require_pc_approval: bool | None = None
    auto_open_upload_dir: bool | None = None
    enable_notif_mirror: bool | None = None


class MediaControlRequest(BaseModel):
    action: str


class VolumeRequest(BaseModel):
    level: int | None = None
    muted: bool | None = None


class MicMuteRequest(BaseModel):
    muted: bool | None = None


class BrightnessRequest(BaseModel):
    level: int


class PowerRequest(BaseModel):
    action: str
    minutes: int | None = None


class DeviceRoleRequest(BaseModel):
    role: str


class OpenUploadsRequest(BaseModel):
    filename: str | None = None


class ActionRequest(BaseModel):
    button_id: str | None = None
    quick: str | None = None


class ScrollRequest(BaseModel):
    delta: int


class ClipboardPayload(BaseModel):
    text: str


class TypeTextPayload(BaseModel):
    text: str
    press_enter: bool = False


class DanmakuPayload(BaseModel):
    text: str
    color: str = "#2878E5"
    size: int = 30


class UpdateApplyRequest(BaseModel):
    download_url: str


def execute_button(btn: dict[str, Any]) -> str:
    """白名单动作执行：仅允许 config.json 中已声明的安全动作类型，不执行任意外部命令。"""
    action = btn.get("action")
    if action == "boss_key":
        win_control.boss_key()
        return "已触发老板键（静音 + 切桌面）"
    if action == "lock_screen":
        win_control.lock_screen()
        return "已锁屏"
    if action == "key":
        key_name = str(btn["key"])
        if key_name == "media_play_pause":
            _mark_media_hint(toggle=True)
        elif key_name in ("media_next", "media_prev"):
            _mark_media_hint(toggle=False)
        win_control.tap_key(key_name, repeat=int(btn.get("repeat", 1)))
        return f"已执行：{btn['label']}"
    if action == "hotkey":
        win_control.press_hotkey(btn["keys"])
        return f"已执行：{btn['label']}"
    if action == "open_url":
        win_control.open_url(btn["url"])
        return f"已打开：{btn['label']}"
    if action == "launch_app":
        try:
            return win_control.launch_app(btn["app"], custom_path=btn.get("path"))
        except (FileNotFoundError, OSError) as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    raise HTTPException(status_code=400, detail=f"未知动作类型: {action}")


@app.get("/", response_class=HTMLResponse)
async def index_page() -> HTMLResponse:
    asset_hash = get_asset_hash()
    raw_html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    html_out = raw_html.replace("__ASSET_HASH__", asset_hash)
    html_out = re.sub(r'(/static/(?:style\.css|app\.js))\?v=[^"\']+', rf"\1?v={asset_hash}", html_out)
    return HTMLResponse(
        content=html_out,
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0",
            "X-LanDeck-Build": asset_hash,
        },
    )


@app.get("/manifest.json")
async def pwa_manifest() -> JSONResponse:
    asset_hash = get_asset_hash()
    data = json.loads((WEB_DIR / "manifest.json").read_text(encoding="utf-8"))
    data["start_url"] = f"/?v={asset_hash}"
    return JSONResponse(
        content=data,
        media_type="application/manifest+json",
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0",
        },
    )


# ==========================================================================
# 电脑端 /pair 配对、校园网安全与穿透组网管理页 (v1.2.0)
# ==========================================================================

@app.get("/pair", response_class=HTMLResponse)
async def pair_page(
    mode: str = Query(default="mdns"),
    ip: str | None = Query(default=None),
    role: str = Query(default="owner"),
) -> HTMLResponse:
    """Light, Quiet, Precise 风格 PC 配对、校园网穿透组网与安全中心页。"""
    profiles = detect_network_profiles(MDNS_HOST, SERVER_PORT, get_all_lan_ips())
    lan_profiles = [p for p in profiles if p["kind"] == "lan"]
    ts_profiles = [p for p in profiles if p["kind"] == "tailscale"]
    zt_profiles = [p for p in profiles if p["kind"] == "zerotier"]

    all_ips = [p["host"] for p in lan_profiles] or get_all_lan_ips()
    active_ip = ip if (ip in all_ips) else all_ips[0]

    req_mode = (mode or "mdns").strip().lower()
    if req_mode == "tailscale" and ts_profiles:
        active_mode = "tailscale"
        active_host = ts_profiles[0]["host"]
    elif req_mode == "zerotier" and zt_profiles:
        active_mode = "zerotier"
        active_host = zt_profiles[0]["host"]
    elif req_mode == "ip":
        active_mode = "ip"
        active_host = active_ip
    else:
        active_mode = "mdns"
        active_host = MDNS_HOST

    is_guest_qr = role.strip().lower() == "guest"

    asset_hash = get_asset_hash()
    if is_guest_qr:
        guest_ticket = _issue_guest_ticket()
        url = f"http://{active_host}:{SERVER_PORT}/?guest_code={guest_ticket}&v={asset_hash}"
    else:
        url = (
            f"http://{active_host}:{SERVER_PORT}/?pin={SERVER_PIN}&v={asset_hash}"
            if SERVER_PIN
            else f"http://{active_host}:{SERVER_PORT}/?v={asset_hash}"
        )

    svg = generate_qr_svg(url)

    fw_ok = firewall.is_firewall_rule_installed()
    autostart_on = state_store.get_autostart()
    sec_settings = state_store.get_security_settings()
    devices = state_store.list_devices()
    logs = state_store.list_security_logs(20)

    role_qs = "&role=guest" if is_guest_qr else ""
    if active_mode == "ip":
        mode_qs = f"mode=ip&ip={html_lib.escape(active_ip)}"
    else:
        mode_qs = f"mode={active_mode}"

    ip_chips_html = ""
    if active_mode == "ip" and len(all_ips) > 1:
        chips = "".join(
            f'<a class="ip-chip {"active" if c == active_ip else ""}" href="/pair?mode=ip&ip={html_lib.escape(c)}{role_qs}">{html_lib.escape(c)}</a>'
            for c in all_ips
        )
        ip_chips_html = f'<div class="ip-bar"><span class="ip-hint" data-i18n="ipHint">多网卡切换（若扫码连不上请切换 Wi-Fi 真实 IP）</span><div class="ip-chips">{chips}</div></div>'

    safe_mdns = html_lib.escape(MDNS_HOST)
    safe_ip = html_lib.escape(active_ip)
    safe_addr = html_lib.escape(f"{active_host}:{SERVER_PORT}")
    safe_pin = html_lib.escape(SERVER_PIN or "OFF")
    safe_url = html_lib.escape(url)
    safe_upload_disp = html_lib.escape(UPLOAD_DIR_DISPLAY)
    js_url = json.dumps(url)
    js_devices = json.dumps(devices, ensure_ascii=False)
    js_logs = json.dumps(logs, ensure_ascii=False)
    js_upload_disp = json.dumps(UPLOAD_DIR_DISPLAY, ensure_ascii=False)

    # 自适应网络选项卡：mDNS + 局域网 IP + 自动亮出的 Tailscale / ZeroTier 穿透组网标签
    net_tabs = [
        f'<a class="{"active" if active_mode == "mdns" else ""}" href="/pair?mode=mdns{role_qs}">mDNS · {safe_mdns}</a>',
        f'<a class="{"active" if active_mode == "ip" else ""}" href="/pair?mode=ip&ip={safe_ip}{role_qs}">IP · {safe_ip}</a>',
    ]
    if ts_profiles:
        ts_ip = html_lib.escape(ts_profiles[0]["host"])
        net_tabs.append(
            f'<a class="{"active-vpn" if active_mode == "tailscale" else ""}" href="/pair?mode=tailscale{role_qs}">'
            f'<span><span class="vpn-badge" data-i18n="vpnBadge">穿透组网</span>Tailscale</span><span class="mono" style="font-size:11px;opacity:.85">{ts_ip}</span></a>'
        )
    if zt_profiles:
        zt_ip = html_lib.escape(zt_profiles[0]["host"])
        net_tabs.append(
            f'<a class="{"active-vpn" if active_mode == "zerotier" else ""}" href="/pair?mode=zerotier{role_qs}">'
            f'<span><span class="vpn-badge" data-i18n="vpnBadge">穿透组网</span>ZeroTier</span><span class="mono" style="font-size:11px;opacity:.85">{zt_ip}</span></a>'
        )
    net_tab_cols = len(net_tabs)
    net_seg_html = f'<div class="seg" style="grid-template-columns: repeat({net_tab_cols}, minmax(0, 1fr));">{"".join(net_tabs)}</div>'
    vpn_hint_html = (
        '<div class="vpn-hint-bar" data-i18n="vpnHint">校园网隔离无法直连时，切换到 Tailscale / ZeroTier 扫码，免开热点满速使用全功能</div>'
        if (ts_profiles or zt_profiles)
        else '<div class="vpn-hint-bar subtle" data-i18n="vpnTipNoDetect">校园网若开启客户端隔离，可安装 Tailscale / ZeroTier，此处会自动亮出「穿透组网」二维码</div>'
    )

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <link rel="icon" href="/static/icon.svg" type="image/svg+xml" />
  <title>LanDeck v{updater.APP_VERSION} · Pairing & Security</title>
  <style>
    :root {{
      --bg: #F5F5F7;
      --card: #FFFFFF;
      --sub: #E9E9ED;
      --accent: #2878E5;
      --accent-soft: rgba(40, 120, 229, 0.12);
      --tx: #1C1C1E;
      --tx2: #86868B;
      --line: rgba(28, 28, 30, 0.08);
      --line2: rgba(28, 28, 30, 0.14);
      --green: #24A148;
      --orange: #E67E22;
      --orange-soft: rgba(230, 126, 34, 0.12);
      --red: #D9383A;
      --red-soft: rgba(217, 56, 58, 0.10);
      --seg-act: #FFFFFF;
    }}
    @media (prefers-color-scheme: dark) {{
      :root {{
        --bg: #101114;
        --card: #1C1D22;
        --sub: #292B31;
        --accent: #5B9BFF;
        --accent-soft: rgba(91, 155, 255, 0.16);
        --tx: #F5F5F7;
        --tx2: #989BA3;
        --line: rgba(255, 255, 255, 0.07);
        --line2: rgba(255, 255, 255, 0.14);
        --green: #34C759;
        --orange: #FF9F0A;
        --orange-soft: rgba(255, 159, 10, 0.16);
        --red: #FF453A;
        --red-soft: rgba(255, 69, 58, 0.16);
        --seg-act: #292B31;
      }}
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0; min-height: 100vh; display: flex; align-items: flex-start; justify-content: center;
      background: var(--bg); color: var(--tx);
      font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "SF Pro Text", "PingFang SC", "Microsoft YaHei", sans-serif;
      -webkit-font-smoothing: antialiased;
      padding: 24px 18px 40px;
    }}
    .wrap {{ width: 100%; max-width: 560px; display: flex; flex-direction: column; gap: 13px; }}
    .head {{ display: flex; align-items: center; justify-content: space-between; gap: 12px; }}
    .brand {{ display: flex; align-items: center; gap: 12px; }}
    .brand-icon {{ width: 42px; height: 42px; border-radius: 11px; border: 1px solid var(--line2); display: block; }}
    .brand-title {{ font-size: 18px; font-weight: 600; letter-spacing: -0.02em; display: flex; align-items: baseline; gap: 8px; }}
    .ver {{ font-family: "SFMono-Regular", Consolas, "Cascadia Mono", Menlo, monospace; font-size: 12px; font-weight: 500; color: var(--tx2); }}
    .brand-sub {{ font-size: 12.5px; color: var(--tx2); margin-top: 2px; }}
    .head-right {{ display: flex; align-items: center; gap: 8px; }}
    .trust-pill {{ font-size: 12px; color: var(--tx2); background: var(--card); border: 1px solid var(--line); border-radius: 8px; padding: 5px 9px; font-variant-numeric: tabular-nums; }}
    .lang-seg {{ display: inline-flex; padding: 2px; border-radius: 8px; background: var(--sub); border: 1px solid var(--line); cursor: pointer; }}
    .lang-seg span {{ font-size: 12px; font-weight: 500; padding: 3px 7px; border-radius: 6px; color: var(--tx2); }}
    .lang-seg span.active {{ background: var(--seg-act); color: var(--tx); }}
    .seg {{ display: grid; grid-template-columns: 1fr 1fr; padding: 3px; border-radius: 10px; background: var(--sub); border: 1px solid var(--line); }}
    .seg a {{ text-decoration: none; text-align: center; padding: 7px 8px; border-radius: 8px; font-size: 12px; font-weight: 500; color: var(--tx2); display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 2px; line-height: 1.25; transition: background 0.16s ease, color 0.16s ease; }}
    .seg a.active {{ background: var(--seg-act); color: var(--tx); }}
    .seg a.active-guest {{ background: var(--seg-act); color: var(--orange); font-weight: 600; }}
    .seg a.active-vpn {{ background: var(--seg-act); color: var(--accent); font-weight: 600; }}
    .vpn-badge {{
      display: inline-block; font-size: 10px; font-weight: 600; padding: 1px 5px; border-radius: 5px;
      background: var(--accent-soft); color: var(--accent); margin-right: 4px; vertical-align: 1px;
    }}
    .vpn-hint-bar {{
      font-size: 11.5px; color: var(--accent); background: var(--accent-soft);
      border: 1px solid rgba(40, 120, 229, 0.22); border-radius: 10px; padding: 7px 11px; line-height: 1.45;
    }}
    .vpn-hint-bar.subtle {{
      color: var(--tx2); background: transparent; border: none; padding: 0 4px; text-align: center;
    }}
    .exp-tag {{
      display: inline-block; font-size: 10px; font-weight: 600; padding: 1px 6px; border-radius: 999px;
      background: var(--orange-soft); color: var(--orange); margin-left: 5px; vertical-align: 1px;
    }}
    .actions-sub.single {{ grid-template-columns: 1fr; }}
    .fw-hidden {{ display: none !important; }}
    .guest-banner {{
      display: flex; align-items: center; justify-content: space-between; gap: 10px;
      padding: 9px 13px; border-radius: 11px; font-size: 12.5px; font-weight: 500;
      background: var(--orange-soft); color: var(--orange); border: 1px solid rgba(230, 126, 34, 0.28);
    }}
    .ip-bar {{ display: flex; flex-direction: column; gap: 6px; }}
    .ip-hint {{ font-size: 12px; color: var(--tx2); }}
    .ip-chips {{ display: flex; flex-wrap: wrap; gap: 6px; }}
    .ip-chip {{ text-decoration: none; font-size: 12px; font-family: "SFMono-Regular", Consolas, monospace; color: var(--tx); background: var(--card); border: 1px solid var(--line); padding: 4px 10px; border-radius: 8px; }}
    .ip-chip.active {{ border-color: var(--accent); color: var(--accent); }}
    .card {{ background: var(--card); border: 1px solid var(--line); border-radius: 16px; padding: 16px 18px; }}
    .card-hd {{ display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px; }}
    .card-title {{ font-size: 13.5px; font-weight: 600; color: var(--tx); }}
    .card-sub {{ font-size: 12px; color: var(--tx2); }}
    .main-grid {{ display: flex; gap: 18px; align-items: center; }}
    @media (max-width: 500px) {{ .main-grid {{ flex-direction: column; }} }}
    .qr-box {{ width: 152px; height: 152px; background: #FFFFFF; border: 1px solid var(--line); border-radius: 12px; padding: 10px; flex-shrink: 0; display: grid; place-items: center; }}
    .qr-box.guest-qr {{ border: 2px solid var(--orange); }}
    .qr-box svg {{ width: 100%; height: 100%; display: block; }}
    .meta {{ flex: 1; width: 100%; display: flex; flex-direction: column; }}
    .row {{ display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 9px 0; border-bottom: 1px solid var(--line); font-size: 13px; }}
    .row:first-child {{ padding-top: 2px; }}
    .row:last-child {{ border-bottom: none; padding-bottom: 2px; }}
    .k {{ color: var(--tx2); }}
    .k-col {{ display: flex; flex-direction: column; gap: 2px; }}
    .k-main {{ color: var(--tx); font-weight: 500; font-size: 13px; }}
    .k-desc {{ color: var(--tx2); font-size: 11.5px; }}
    .v {{ font-weight: 500; font-variant-numeric: tabular-nums; }}
    .mono {{ font-family: "SFMono-Regular", Consolas, "Cascadia Mono", Menlo, monospace; }}
    .pin-val {{ font-size: 15px; font-weight: 600; letter-spacing: 0.14em; }}
    .toggle-btn {{ background: none; border: none; padding: 0; font: inherit; font-weight: 500; cursor: pointer; color: var(--accent); }}
    .toggle-btn.ok {{ color: var(--green); }}
    .toggle-btn.warn {{ color: var(--orange); }}
    .ios-switch {{
      position: relative; width: 40px; height: 24px; border-radius: 999px;
      background: var(--sub); border: 1px solid var(--line2); cursor: pointer;
      transition: background-color 0.22s ease, border-color 0.22s ease; padding: 0; flex-shrink: 0;
    }}
    .ios-switch::after {{
      content: ""; position: absolute; top: 2px; left: 2px; width: 18px; height: 18px;
      border-radius: 50%; background: #FFFFFF; box-shadow: 0 1px 3px rgba(0,0,0,0.22);
      transition: transform 0.24s cubic-bezier(0.32, 0.72, 0, 1);
    }}
    .ios-switch.on {{ background: var(--accent); border-color: transparent; }}
    .ios-switch.on::after {{ transform: translateX(16px); }}
    .actions {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }}
    .actions-sub {{ display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }}
    .btn {{
      height: 38px; border-radius: 10px; border: 1px solid var(--line); background: var(--card); color: var(--tx);
      font-size: 13px; font-weight: 500; cursor: pointer; text-decoration: none;
      display: inline-flex; align-items: center; justify-content: center; gap: 6px;
      transition: transform 0.12s ease, opacity 0.12s ease;
    }}
    .btn:active {{ transform: scale(0.97); }}
    .btn-primary {{ background: var(--accent); border-color: transparent; color: #FFFFFF; }}
    .btn-danger-full {{ width: 100%; background: var(--red-soft); border-color: rgba(217, 56, 58, 0.25); color: var(--red); font-weight: 600; }}
    .btn-apply {{ display: none; width: 100%; background: var(--green); border-color: transparent; color: #FFFFFF; }}
    .dev-list {{ display: flex; flex-direction: column; }}
    .dev-item {{ display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 9px 0; border-bottom: 1px solid var(--line); font-size: 12.5px; }}
    .dev-item:last-child {{ border-bottom: none; padding-bottom: 2px; }}
    .dev-acts {{ display: flex; align-items: center; gap: 6px; flex-shrink: 0; }}
    .role-pill {{
      padding: 3px 9px; border-radius: 999px; font-size: 11.5px; font-weight: 600; cursor: pointer;
      border: 1px solid var(--line); background: var(--accent-soft); color: var(--accent);
    }}
    .role-pill.guest {{ background: var(--orange-soft); color: var(--orange); border-color: rgba(230,126,34,0.28); }}
    .rm-btn {{ background: none; border: none; color: var(--red); font-size: 12px; font-weight: 500; cursor: pointer; padding: 3px 6px; border-radius: 6px; }}
    details.log-card {{ background: var(--card); border: 1px solid var(--line); border-radius: 14px; padding: 12px 16px; }}
    details.log-card summary {{ cursor: pointer; font-size: 13px; font-weight: 600; color: var(--tx2); list-style: none; display: flex; align-items: center; justify-content: space-between; }}
    details.log-card summary::-webkit-details-marker {{ display: none; }}
    .log-list {{ margin-top: 10px; display: flex; flex-direction: column; gap: 6px; max-height: 220px; overflow-y: auto; }}
    .log-row {{ font-size: 11.5px; color: var(--tx2); display: flex; flex-wrap: wrap; gap: 6px; padding: 6px 8px; border-radius: 8px; background: var(--bg); }}
    .log-ev {{ font-weight: 600; color: var(--tx); }}
    .tip {{ margin: 0; font-size: 12px; color: var(--tx2); line-height: 1.5; text-align: center; min-height: 18px; }}
    .modal-mask {{ position: fixed; inset: 0; background: rgba(0,0,0,0.45); display: none; align-items: center; justify-content: center; padding: 20px; z-index: 50; }}
    .modal-mask.show {{ display: flex; }}
    .modal {{ width: 100%; max-width: 350px; background: var(--card); border: 1px solid var(--line2); border-radius: 16px; padding: 20px; display: flex; flex-direction: column; gap: 12px; }}
    .modal h3 {{ margin: 0; font-size: 16px; font-weight: 600; }}
    .modal p {{ margin: 0; font-size: 13px; color: var(--tx2); line-height: 1.5; }}
    .modal-acts {{ display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 4px; }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="head">
      <div class="brand">
        <img class="brand-icon" src="/static/icon.svg" alt="LanDeck" />
        <div>
          <div class="brand-title">LanDeck <span class="ver">v{updater.APP_VERSION}</span></div>
          <div class="brand-sub" data-i18n="sub">扫码绑定一次，后续自动重连</div>
        </div>
      </div>
      <div class="head-right">
        <span class="trust-pill" id="trustCount">{len(devices)} 台设备</span>
        <button class="lang-seg" id="langToggle" type="button" aria-label="Switch language">
          <span id="pillZh" class="active">中</span>
          <span id="pillEn">EN</span>
        </button>
      </div>
    </div>

    <!-- 主人配对码 vs 访客配对码切换 -->
    <div class="seg">
      <a class="{"active" if not is_guest_qr else ""}" href="/pair?{mode_qs}&role=owner" data-i18n="qrOwner">主人配对码（完全控制）</a>
      <a class="{"active-guest" if is_guest_qr else ""}" href="/pair?{mode_qs}&role=guest" data-i18n="qrGuest">访客配对码（仅弹幕与快传）</a>
    </div>

    {('<div class="guest-banner"><span data-i18n="guestBanner">访客二维码：扫码仅允许发弹幕和传文件，无法操控鼠标键盘（15 分钟有效）</span></div>' if is_guest_qr else '')}

    <!-- mDNS / IP / Tailscale / ZeroTier 自适应网络切换 -->
    {net_seg_html}
    {vpn_hint_html}

    {ip_chips_html}

    <div class="card main-grid">
      <div class="qr-box {"guest-qr" if is_guest_qr else ""}">{svg}</div>
      <div class="meta">
        <div class="row"><span class="k" data-i18n="addr">地址</span><span class="v mono">{safe_addr}</span></div>
        <div class="row"><span class="k" data-i18n="pin">{"访客模式" if is_guest_qr else "固定配对码"}</span><span class="v mono pin-val" id="pinDisplay">{"GUEST" if is_guest_qr else safe_pin}</span></div>
        <div class="row"><span class="k" data-i18n="saveDir">快传目录</span><span class="v mono" style="font-size:12px">{safe_upload_disp}</span></div>
        <div class="row"><span class="k" data-i18n="fw">防火墙 {SERVER_PORT}</span><button type="button" class="toggle-btn {"ok" if fw_ok else "warn"}" id="fwBtn" onclick="allowFirewall()">{"已放行" if fw_ok else "点击放行"}</button></div>
      </div>
    </div>

    <!-- 校园网安全与文件接收开关 -->
    <div class="card">
      <div class="card-hd">
        <span class="card-title" data-i18n="secCardTitle">安全与接收偏好</span>
      </div>
      <div class="row">
        <div class="k-col">
          <span class="k-main" data-i18n="autostart">开机静默自启</span>
          <span class="k-desc" data-i18n="autostartDesc">开机自动挂在右下角托盘，免管理员权限</span>
        </div>
        <button type="button" role="switch" aria-checked="{"true" if autostart_on else "false"}" class="ios-switch {"on" if autostart_on else ""}" id="autoBtn" onclick="toggleAutostart()"></button>
      </div>
      <div class="row">
        <div class="k-col">
          <span class="k-main" data-i18n="pcApproval">新设备连接需电脑确认</span>
          <span class="k-desc" data-i18n="pcApprovalDesc">开启后，新手机首次配对需在电脑弹窗点允许（30秒超时自动拒）</span>
        </div>
        <button type="button" role="switch" aria-checked="{"true" if sec_settings["require_pc_approval"] else "false"}" class="ios-switch {"on" if sec_settings["require_pc_approval"] else ""}" id="approvalBtn" onclick="toggleSec('require_pc_approval')"></button>
      </div>
      <div class="row">
        <div class="k-col">
          <span class="k-main" data-i18n="autoOpenDir">收到文件自动打开文件夹</span>
          <span class="k-desc" data-i18n="autoOpenDirDesc">手机传完文件后自动在资源管理器高亮定位该文件</span>
        </div>
        <button type="button" role="switch" aria-checked="{"true" if sec_settings["auto_open_upload_dir"] else "false"}" class="ios-switch {"on" if sec_settings["auto_open_upload_dir"] else ""}" id="autoOpenBtn" onclick="toggleSec('auto_open_upload_dir')"></button>
      </div>
      <div class="row">
        <div class="k-col">
          <span class="k-main"><span data-i18n="notifMirror">电脑系统通知穿透</span><span class="exp-tag" data-i18n="expTag">实验性</span></span>
          <span class="k-desc" data-i18n="notifMirrorDesc">开启后可将 Windows 右下角弹窗通知（微信/下载完成等）只读推送到手机灵动岛（仅主人可见）</span>
        </div>
        <button type="button" role="switch" aria-checked="{"true" if sec_settings["enable_notif_mirror"] else "false"}" class="ios-switch {"on" if sec_settings["enable_notif_mirror"] else ""}" id="notifMirrorBtn" onclick="toggleSec('enable_notif_mirror')"></button>
      </div>
    </div>

    <!-- 已授权设备列表（可实时切换主人/访客或移除） -->
    <div class="card">
      <div class="card-hd">
        <span class="card-title" data-i18n="devCardTitle">已授权设备与角色</span>
        <span class="card-sub" data-i18n="devRoleHint">点击标签可切换主人 / 访客</span>
      </div>
      <div class="dev-list" id="devList"></div>
    </div>

    <div class="actions">
      <button type="button" class="btn btn-primary" onclick="copyUrl()" data-i18n="copy">复制链接</button>
      <a class="btn" href="{safe_url}" target="_blank" data-i18n="preview">本机预览</a>
      <button type="button" class="btn" id="btnCheckUpd" onclick="checkUpdate()" data-i18n="upd">检查更新</button>
    </div>

    <div class="actions-sub {"single" if fw_ok else ""}" id="actionsSubRow">
      <button type="button" class="btn" id="subSecondBtn" onclick="openUploadsLocal()" data-i18n="openUploads">打开 Downloads\\LanDeck</button>
      <button type="button" class="btn {"fw-hidden" if fw_ok else ""}" id="fwActionBtn" onclick="allowFirewall()" data-i18n="fwAct">一键放行防火墙</button>
    </div>

    <!-- 红色一键全踢并重置密钥 -->
    <button type="button" class="btn btn-danger-full" onclick="openResetModal()" data-i18n="revokeAll">一键踢出所有设备并重置密钥</button>

    <button type="button" class="btn btn-apply" id="btnApplyUpd" onclick="applyUpdate()">立即更新</button>
    <p class="tip" id="tip" data-i18n="tipDefault">优先使用 mDNS (.local) 扫码，路由器重启换 IP 后主屏图标依然可秒连。</p>

    <!-- 可折叠：最近 20 条安全与连接记录 -->
    <details class="log-card" id="logDetails">
      <summary>
        <span data-i18n="logTitle">安全与连接记录（最近 20 条）</span>
        <span class="mono" id="logCount">{len(logs)}</span>
      </summary>
      <div class="log-list" id="logList"></div>
    </details>
  </div>

  <div class="modal-mask" id="resetModal">
    <div class="modal">
      <h3 data-i18n="resetTitle">踢出所有设备并重置密钥？</h3>
      <p data-i18n="resetDesc">将立即断开全部在线手机、清空所有已授权设备（含访客），并生成新的 4 位固定配对码。</p>
      <div class="modal-acts">
        <button type="button" class="btn" onclick="closeResetModal()" data-i18n="cancel">取消</button>
        <button type="button" class="btn btn-primary" style="background:var(--red)" onclick="confirmRevokeAll()" data-i18n="confirmReset">确认全踢并重置</button>
      </div>
    </div>
  </div>

  <script>
    const TARGET_URL = {js_url};
    const UPLOAD_DISP = {js_upload_disp};
    const IS_GUEST_QR = {"true" if is_guest_qr else "false"};
    let fwInstalled = {"true" if fw_ok else "false"};
    let autoEnabled = {"true" if autostart_on else "false"};
    let secCfg = {{
      require_pc_approval: {"true" if sec_settings["require_pc_approval"] else "false"},
      auto_open_upload_dir: {"true" if sec_settings["auto_open_upload_dir"] else "false"},
      enable_notif_mirror: {"true" if sec_settings["enable_notif_mirror"] else "false"},
    }};
    let devices = {js_devices};
    let secLogs = {js_logs};
    let pendingDownloadUrl = "";
    let lang = localStorage.getItem("landeck_pair_lang") || ((navigator.language || "").toLowerCase().startsWith("en") ? "en" : "zh");

    const I18N = {{
      zh: {{
        sub: "扫码绑定一次，后续自动重连",
        qrOwner: "主人配对码（完全控制）",
        qrGuest: "访客配对码（仅弹幕与快传）",
        guestBanner: "访客二维码：扫码仅允许发弹幕和传文件，无法操控鼠标键盘（15 分钟有效）",
        addr: "地址", pin: IS_GUEST_QR ? "当前模式" : "固定配对码", saveDir: "快传目录", fw: "防火墙 {SERVER_PORT}",
        secCardTitle: "安全与接收偏好",
        autostart: "开机静默自启", autostartDesc: "开机自动挂在右下角托盘，免管理员权限",
        pcApproval: "新设备连接需电脑确认", pcApprovalDesc: "开启后，新手机首次配对需在电脑弹窗点允许（30 秒超时自动拒）",
        autoOpenDir: "收到文件自动打开文件夹", autoOpenDirDesc: "手机传完文件后自动在资源管理器高亮定位该文件",
        notifMirror: "电脑系统通知穿透", expTag: "实验性",
        notifMirrorDesc: "开启后可将 Windows 右下角弹窗通知只读推送到手机灵动岛（仅主人可见）",
        vpnBadge: "穿透组网",
        vpnHint: "校园网隔离无法直连时，切换到 Tailscale / ZeroTier 扫码，免开热点满速使用全功能",
        vpnTipNoDetect: "校园网若开启客户端隔离，安装 Tailscale / ZeroTier 后此处会自动亮出「穿透组网」二维码",
        devCardTitle: "已授权设备与角色", devRoleHint: "点击角色可切换主人 / 访客",
        devEmpty: "暂无已授权设备，手机扫码后会自动显示在这里",
        roleOwner: "主人", roleGuest: "访客", remove: "移除",
        copy: "复制链接", preview: "本机预览", upd: "检查更新",
        openUploads: `打开 ${{UPLOAD_DISP}}`, fwAct: "一键放行防火墙",
        revokeAll: "一键踢出所有设备并重置密钥",
        tipDefault: "优先使用 mDNS (.local) 扫码，宿舍联机可切换顶部「访客配对码」防室友乱动鼠标。",
        ipHint: "多网卡切换（若扫码连不上请切换 Wi-Fi 真实 IP）",
        logTitle: "安全与连接记录（最近 20 条）", logEmpty: "暂无安全记录",
        fwOk: "已放行", fwWarn: "点击放行",
        trust: (n) => `已信任 ${{n}} 台设备`,
        copied: "已复制直连链接，可发给手机打开",
        resetTitle: "踢出所有设备并重置密钥？",
        resetDesc: "将立即断开全部在线手机、清空所有已授权设备（含访客），并生成新的 4 位固定配对码。",
        cancel: "取消", confirmReset: "确认全踢并重置",
        checking: "检查中…", updating: "下载中…",
        savedSec: "安全设置已保存"
      }},
      en: {{
        sub: "Scan once to trust this device permanently",
        qrOwner: "Owner QR (Full Control)",
        qrGuest: "Guest QR (Danmaku & Files)",
        guestBanner: "Guest QR: allows Danmaku & file upload only. Mouse/keyboard blocked (15 min valid).",
        addr: "Address", pin: IS_GUEST_QR ? "Mode" : "Persistent PIN", saveDir: "Downloads Dir", fw: "Firewall {SERVER_PORT}",
        secCardTitle: "Security & File Preferences",
        autostart: "Launch at Login", autostartDesc: "Start silently in system tray without UAC prompt",
        pcApproval: "Require PC Approval for New Devices", pcApprovalDesc: "Pop up a 30s Windows confirmation dialog on first pairing",
        autoOpenDir: "Auto-Open Folder on File Receive", autoOpenDirDesc: "Reveal newly received files in Explorer automatically",
        notifMirror: "Mirror PC Toast Notifications", expTag: "Experimental",
        notifMirrorDesc: "Read-only mirror of Windows notifications to Owner's Dynamic Island",
        vpnBadge: "Mesh VPN",
        vpnHint: "Bypass campus Wi-Fi client isolation via Tailscale / ZeroTier without a mobile hotspot.",
        vpnTipNoDetect: "Install Tailscale or ZeroTier to auto-enable campus-bypass Mesh VPN QR codes here.",
        devCardTitle: "Trusted Devices & Roles", devRoleHint: "Click badge to switch Owner / Guest",
        devEmpty: "No trusted devices yet.",
        roleOwner: "Owner", roleGuest: "Guest", remove: "Revoke",
        copy: "Copy Link", preview: "Preview UI", upd: "Updates",
        openUploads: `Open ${{UPLOAD_DISP}}`, fwAct: "Allow Firewall",
        revokeAll: "Kick All Devices & Reset Keys",
        tipDefault: "Use mDNS (.local) for IP resilience; use Guest QR for safe dorm sharing.",
        ipHint: "Switch network adapter if your phone cannot reach the current IP",
        logTitle: "Security & Connection Log (Last 20)", logEmpty: "No security events yet",
        fwOk: "Allowed", fwWarn: "Allow Now",
        trust: (n) => `${{n}} Trusted`,
        copied: "Direct link copied to clipboard",
        resetTitle: "Kick All & Reset Keys?",
        resetDesc: "Disconnects all active clients, clears all trusted devices & guests, and rotates the 4-digit PIN.",
        cancel: "Cancel", confirmReset: "Kick All & Reset",
        checking: "Checking…", updating: "Downloading…",
        savedSec: "Security preference saved"
      }}
    }};

    function renderDevices() {{
      const t = I18N[lang];
      const box = document.getElementById("devList");
      document.getElementById("trustCount").textContent = t.trust(devices.length);
      box.innerHTML = "";
      if (!devices.length) {{
        box.innerHTML = `<div class="card-sub" style="padding:8px 0">${{t.devEmpty}}</div>`;
        return;
      }}
      devices.forEach((d) => {{
        const row = document.createElement("div");
        row.className = "dev-item";
        const isGuest = d.role === "guest";
        const info = document.createElement("div");
        info.innerHTML = `<div style="font-weight:500"></div><div class="card-sub mono" style="font-size:11px;margin-top:2px"></div>`;
        info.children[0].textContent = d.name;
        info.children[1].textContent = `${{d.ip || "-"}} · ${{(d.last_seen || d.created_at || "").replace("T", " ")}}`;

        const acts = document.createElement("div");
        acts.className = "dev-acts";

        const roleBtn = document.createElement("button");
        roleBtn.type = "button";
        roleBtn.className = "role-pill" + (isGuest ? " guest" : "");
        roleBtn.textContent = isGuest ? t.roleGuest : t.roleOwner;
        roleBtn.onclick = () => switchRole(d.id, isGuest ? "owner" : "guest");

        const rmBtn = document.createElement("button");
        rmBtn.type = "button";
        rmBtn.className = "rm-btn";
        rmBtn.textContent = t.remove;
        rmBtn.onclick = () => revokeOne(d.id);

        acts.appendChild(roleBtn);
        acts.appendChild(rmBtn);
        row.appendChild(info);
        row.appendChild(acts);
        box.appendChild(row);
      }});
    }}

    function renderLogs() {{
      const t = I18N[lang];
      const box = document.getElementById("logList");
      document.getElementById("logCount").textContent = String(secLogs.length);
      box.innerHTML = "";
      if (!secLogs.length) {{
        box.innerHTML = `<div class="card-sub">${{t.logEmpty}}</div>`;
        return;
      }}
      secLogs.forEach((entry) => {{
        const row = document.createElement("div");
        row.className = "log-row";
        row.innerHTML = `<span class="mono"></span><span class="log-ev"></span><span></span>`;
        row.children[0].textContent = `[${{entry.time}}] ${{entry.ip}}`;
        row.children[1].textContent = `${{entry.event}} (${{entry.device}})`;
        row.children[2].textContent = entry.detail || "";
        box.appendChild(row);
      }});
    }}

    function renderLang() {{
      const t = I18N[lang];
      document.documentElement.lang = lang === "en" ? "en" : "zh-CN";
      document.getElementById("pillZh").classList.toggle("active", lang === "zh");
      document.getElementById("pillEn").classList.toggle("active", lang === "en");
      document.querySelectorAll("[data-i18n]").forEach((el) => {{
        const k = el.getAttribute("data-i18n");
        if (typeof t[k] === "string") el.textContent = t[k];
      }});
      const fwBtn = document.getElementById("fwBtn");
      fwBtn.textContent = fwInstalled ? t.fwOk : t.fwWarn;
      fwBtn.className = "toggle-btn " + (fwInstalled ? "ok" : "warn");
      document.getElementById("autoBtn").classList.toggle("on", autoEnabled);
      document.getElementById("approvalBtn").classList.toggle("on", !!secCfg.require_pc_approval);
      document.getElementById("autoOpenBtn").classList.toggle("on", !!secCfg.auto_open_upload_dir);
      document.getElementById("notifMirrorBtn").classList.toggle("on", !!secCfg.enable_notif_mirror);
      const fwActBtn = document.getElementById("fwActionBtn");
      const subRow = document.getElementById("actionsSubRow");
      if (fwActBtn) fwActBtn.classList.toggle("fw-hidden", !!fwInstalled);
      if (subRow) subRow.classList.toggle("single", !!fwInstalled);
      renderDevices();
      renderLogs();
    }}

    document.getElementById("langToggle").onclick = () => {{
      lang = lang === "zh" ? "en" : "zh";
      localStorage.setItem("landeck_pair_lang", lang);
      renderLang();
    }};

    function setTip(msg) {{ document.getElementById("tip").textContent = msg; }}
    function copyUrl() {{
      navigator.clipboard.writeText(TARGET_URL).then(() => setTip(I18N[lang].copied));
    }}
    function openResetModal() {{ document.getElementById("resetModal").classList.add("show"); }}
    function closeResetModal() {{ document.getElementById("resetModal").classList.remove("show"); }}

    async function refreshLocalState() {{
      try {{
        const [dr, lr] = await Promise.all([fetch("/api/local/devices"), fetch("/api/local/security-logs")]);
        const dd = await dr.json();
        const ld = await lr.json();
        if (dd.ok) devices = dd.devices || [];
        if (ld.ok) secLogs = ld.logs || [];
        renderDevices();
        renderLogs();
      }} catch {{}}
    }}

    async function confirmRevokeAll() {{
      closeResetModal();
      try {{
        const r = await fetch("/api/local/revoke-all", {{ method: "POST" }});
        const d = await r.json();
        if (d.ok) {{
          location.reload();
        }} else {{
          setTip(d.detail || "Reset failed");
        }}
      }} catch (e) {{
        setTip(e.message);
      }}
    }}

    async function switchRole(id, nextRole) {{
      try {{
        const r = await fetch(`/api/local/devices/${{encodeURIComponent(id)}}/role`, {{
          method: "POST",
          headers: {{ "Content-Type": "application/json" }},
          body: JSON.stringify({{ role: nextRole }}),
        }});
        const d = await r.json();
        if (d.ok) {{
          await refreshLocalState();
          setTip(d.message || I18N[lang].savedSec);
        }}
      }} catch (e) {{
        setTip(e.message);
      }}
    }}

    async function revokeOne(id) {{
      try {{
        const r = await fetch(`/api/local/devices/${{encodeURIComponent(id)}}`, {{ method: "DELETE" }});
        const d = await r.json();
        if (d.ok) {{
          await refreshLocalState();
          setTip(d.message || "");
        }}
      }} catch (e) {{
        setTip(e.message);
      }}
    }}

    async function toggleSec(key) {{
      const payload = {{}};
      payload[key] = !secCfg[key];
      try {{
        const r = await fetch("/api/local/security-settings", {{
          method: "POST",
          headers: {{ "Content-Type": "application/json" }},
          body: JSON.stringify(payload),
        }});
        const d = await r.json();
        if (d.ok && d.settings) {{
          secCfg = d.settings;
          renderLang();
          setTip(I18N[lang].savedSec);
        }}
      }} catch (e) {{
        setTip(e.message);
      }}
    }}

    async function toggleAutostart() {{
      try {{
        const r = await fetch("/api/local/autostart", {{
          method: "POST",
          headers: {{ "Content-Type": "application/json" }},
          body: JSON.stringify({{ enabled: !autoEnabled }}),
        }});
        const d = await r.json();
        if (d.ok) {{
          autoEnabled = !!d.enabled;
          renderLang();
        }}
        setTip(d.message || d.detail || "");
      }} catch (e) {{
        setTip(e.message);
      }}
    }}

    async function openUploadsLocal() {{
      try {{
        const r = await fetch("/api/local/open-uploads", {{ method: "POST" }});
        const d = await r.json();
        setTip(d.message || d.detail || "");
      }} catch (e) {{
        setTip(e.message);
      }}
    }}

    async function allowFirewall() {{
      try {{
        const r = await fetch("/api/local/firewall", {{ method: "POST" }});
        const d = await r.json();
        setTip(d.message || d.detail || "");
        if (d.ok) {{
          fwInstalled = true;
          renderLang();
        }}
      }} catch (e) {{
        setTip(e.message);
      }}
    }}

    async function checkUpdate() {{
      const btn = document.getElementById("btnCheckUpd");
      btn.textContent = I18N[lang].checking;
      try {{
        const r = await fetch("/api/local/update/check");
        const d = await r.json();
        setTip(d.message || "");
        if (d.has_update && d.download_url) {{
          pendingDownloadUrl = d.download_url;
          const applyBtn = document.getElementById("btnApplyUpd");
          applyBtn.style.display = "inline-flex";
          applyBtn.textContent = (lang === "en" ? "Update to v" : "立即更新到 v") + d.latest_version;
        }}
      }} catch (e) {{
        setTip(e.message);
      }} finally {{
        btn.textContent = I18N[lang].upd;
      }}
    }}

    async function applyUpdate() {{
      if (!pendingDownloadUrl) return;
      const btn = document.getElementById("btnApplyUpd");
      btn.disabled = true;
      btn.textContent = I18N[lang].updating;
      try {{
        const r = await fetch("/api/local/update/apply", {{
          method: "POST",
          headers: {{ "Content-Type": "application/json" }},
          body: JSON.stringify({{ download_url: pendingDownloadUrl }}),
        }});
        const d = await r.json();
        setTip(d.message || d.detail || "");
        if (!d.ok) btn.disabled = false;
      }} catch (e) {{
        setTip(e.message);
        btn.disabled = false;
      }}
    }}

    renderLang();
  </script>
</body>
</html>"""
    return HTMLResponse(html)


# ==========================================================================
# 健康检查、配对认证与本机安全管理 API
# ==========================================================================

@app.get("/api/health")
async def health() -> dict[str, Any]:
    sys_status = await asyncio.to_thread(collect_system_status)
    sec = state_store.get_security_settings()
    profiles = detect_network_profiles(MDNS_HOST, SERVER_PORT, get_all_lan_ips())
    return {
        "status": "ok",
        "version": updater.APP_VERSION,
        "asset_hash": get_asset_hash(),
        "hostname": HOSTNAME,
        "mdns_host": MDNS_HOST,
        "lan_ip": get_lan_ip(),
        "all_ips": get_all_lan_ips(),
        "network_profiles": profiles,
        "port": SERVER_PORT,
        "clients": len(connected_clients),
        "trusted_devices": len(state_store.list_devices()),
        "autostart": state_store.get_autostart(),
        "require_pc_approval": sec["require_pc_approval"],
        "auto_open_upload_dir": sec["auto_open_upload_dir"],
        "enable_notif_mirror": sec["enable_notif_mirror"],
        "brightness_supported": bool(sys_status.get("brightness_supported", False)),
        "upload_dir_display": UPLOAD_DIR_DISPLAY,
        "danmaku_available": danmaku_engine.available,
        "pin_required": bool(SERVER_PIN),
        "frozen": is_frozen(),
        "system_status": sys_status,
    }


@app.post("/api/auth/pair")
async def pair_device(req: PairRequest, request: Request) -> dict[str, Any]:
    """
    配对换取永久设备 Token：
    - 支持两种通道：
      1) 访客二维码短时票据 (guest_code) -> 固定签发 role="guest"（不暴露主人 PIN）
      2) 4 位固定 PIN (pin) -> 签发 owner 或显式降级为 guest
    - 开启 require_pc_approval 时，在电脑端弹出 30 秒置顶确认框，拒绝/超时返回 HTTP 403。
    """
    ip = _client_ip(request)
    locked_sec = auth_limiter.check_locked(ip)
    if locked_sec > 0:
        _raise_429(locked_sec)

    guest_code = (req.guest_code or "").strip()
    target_role = "guest" if (req.role or "").strip().lower() == "guest" else "owner"

    if guest_code:
        if not _verify_guest_ticket(guest_code):
            lock_sec = auth_limiter.record_failure(ip)
            if lock_sec > 0:
                state_store.add_security_log("rate_limited", ip=ip, device=req.device_name, detail=f"访客票据失败锁定 {lock_sec}s")
                _raise_429(lock_sec)
            raise HTTPException(status_code=401, detail="访客二维码已失效，请在电脑配对页刷新二维码")
        target_role = "guest"
    elif SERVER_PIN:
        provided = (req.pin or "").strip()
        if not provided or not secrets.compare_digest(provided, SERVER_PIN):
            lock_sec = auth_limiter.record_failure(ip)
            if lock_sec > 0:
                state_store.add_security_log("rate_limited", ip=ip, device=req.device_name, detail=f"配对码连续错 5 次，锁定 {lock_sec}s")
                _raise_429(lock_sec)
            raise HTTPException(status_code=401, detail="配对码不正确，请查看电脑托盘或配对页")

    auth_limiter.record_success(ip)

    # 新设备首次连接电脑端确认（可开关，默认关闭）
    sec = state_store.get_security_settings()
    if sec["require_pc_approval"]:
        approved = await asyncio.to_thread(
            win_control.prompt_device_approval,
            req.device_name or "Mobile Browser",
            ip,
            role=target_role,
            timeout_ms=30000,
        )
        if not approved:
            state_store.add_security_log(
                "pair_rejected",
                ip=ip,
                device=req.device_name,
                detail=f"电脑端拒绝或超时未确认 ({target_role})",
            )
            raise HTTPException(
                status_code=403,
                detail={
                    "detail": "电脑端已拒绝此次连接",
                    "detail_en": "Connection declined on PC",
                },
            )

    dev = state_store.issue_token(req.device_name, role=target_role, ip=ip)
    state_store.add_security_log(
        "pair_ok",
        ip=ip,
        device=dev["name"],
        detail=f"已授权 ({dev['role']})",
    )
    return {
        "ok": True,
        "token": dev["token"],
        "device_id": dev["id"],
        "device_name": dev["name"],
        "role": dev["role"],
        "hostname": HOSTNAME,
        "mdns_host": MDNS_HOST,
    }


@app.get("/api/devices")
async def list_trusted_devices(auth: dict[str, Any] = Depends(require_owner)) -> dict[str, Any]:
    return {
        "ok": True,
        "auth_mode": auth["mode"],
        "current_device_id": auth.get("device_id"),
        "devices": state_store.list_devices(),
    }


@app.delete("/api/devices/{device_id}", dependencies=[Depends(require_owner)])
async def delete_trusted_device(device_id: str, request: Request) -> dict[str, Any]:
    removed = state_store.revoke_device(device_id)
    if not removed:
        raise HTTPException(status_code=404, detail="设备不存在")
    _close_device_ws_sync(device_id)
    state_store.add_security_log("device_revoked", ip=_client_ip(request), device=device_id, detail="手机端移除设备")
    return {"ok": True}


@app.post("/api/local/revoke-all", dependencies=[Depends(require_local)])
async def api_revoke_all(request: Request) -> dict[str, Any]:
    new_pin = revoke_all_and_disconnect(actor_ip=_client_ip(request))
    return {"ok": True, "pin": new_pin, "message": "已踢出全部设备并重置配对码与密钥"}


@app.post("/api/local/reset-pin", dependencies=[Depends(require_local)])
async def api_reset_pin(request: Request) -> dict[str, Any]:
    new_pin = revoke_all_and_disconnect(actor_ip=_client_ip(request))
    return {"ok": True, "pin": new_pin}


@app.get("/api/local/security-settings", dependencies=[Depends(require_local)])
async def api_get_security_settings() -> dict[str, Any]:
    return {"ok": True, "settings": state_store.get_security_settings()}


@app.post("/api/local/security-settings", dependencies=[Depends(require_local)])
async def api_set_security_settings(req: SecuritySettingsRequest) -> dict[str, Any]:
    if req.enable_notif_mirror is True:
        system_bridge.reset_notification_cursor()
    updated = state_store.update_security_settings(
        require_pc_approval=req.require_pc_approval,
        auto_open_upload_dir=req.auto_open_upload_dir,
        enable_notif_mirror=req.enable_notif_mirror,
    )
    return {"ok": True, "settings": updated}


@app.get("/api/local/devices", dependencies=[Depends(require_local)])
async def api_local_devices() -> dict[str, Any]:
    return {"ok": True, "devices": state_store.list_devices()}


@app.post("/api/local/devices/{device_id}/role", dependencies=[Depends(require_local)])
async def api_local_set_device_role(device_id: str, req: DeviceRoleRequest, request: Request) -> dict[str, Any]:
    next_role = req.role.strip().lower()
    if next_role not in ("owner", "guest"):
        raise HTTPException(status_code=400, detail="角色仅支持 owner 或 guest")
    updated = state_store.set_device_role(device_id, next_role)
    if updated is None:
        raise HTTPException(status_code=404, detail="设备不存在")
    # 立即同步该设备当前在线 WS 权限（若降级为 guest，自动释放可能按住的鼠标键）
    for ws, meta in list(connected_clients.items()):
        if meta.get("device_id") == device_id:
            meta["role"] = next_role
            if next_role == "guest":
                for btn in list(meta.get("pressed") or ()):
                    win_control.mouse_up(btn)
                meta["pressed"].clear()
            try:
                await ws.send_json({"type": "role_changed", "role": next_role})
            except Exception:
                pass
    state_store.add_security_log(
        "role_changed",
        ip=_client_ip(request),
        device=updated["name"],
        detail=f"角色切换为 {next_role}",
    )
    return {"ok": True, "device": updated, "message": f"已将 {updated['name']} 设为 {'访客' if next_role == 'guest' else '主人'}"}


@app.delete("/api/local/devices/{device_id}", dependencies=[Depends(require_local)])
async def api_local_delete_device(device_id: str, request: Request) -> dict[str, Any]:
    removed = state_store.revoke_device(device_id)
    if not removed:
        raise HTTPException(status_code=404, detail="设备不存在")
    _close_device_ws_sync(device_id)
    state_store.add_security_log("device_revoked", ip=_client_ip(request), device=device_id, detail="电脑配对页移除设备")
    return {"ok": True, "message": "已移除设备授权"}


@app.get("/api/local/security-logs", dependencies=[Depends(require_local)])
async def api_local_security_logs() -> dict[str, Any]:
    return {"ok": True, "logs": state_store.list_security_logs(20)}


@app.get("/api/local/autostart", dependencies=[Depends(require_local)])
async def api_get_autostart() -> dict[str, Any]:
    return {"ok": True, "enabled": state_store.get_autostart()}


@app.post("/api/local/autostart", dependencies=[Depends(require_local)])
async def api_set_autostart(req: AutostartRequest) -> dict[str, Any]:
    ok, msg = state_store.set_autostart(req.enabled)
    return {"ok": ok, "enabled": state_store.get_autostart(), "message": msg}


@app.post("/api/local/firewall", dependencies=[Depends(require_local)])
async def api_allow_firewall() -> dict[str, Any]:
    ok, msg = firewall.request_firewall_allow(SERVER_PORT)
    return {"ok": ok, "message": msg}


@app.post("/api/local/open-uploads", dependencies=[Depends(require_local)])
async def api_local_open_uploads() -> dict[str, Any]:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    select_path = str(UPLOAD_DIR / LATEST_UPLOAD_FILENAME) if LATEST_UPLOAD_FILENAME else None
    win_control.open_folder(str(UPLOAD_DIR), select_file=select_path)
    return {"ok": True, "message": f"已在电脑上打开 {UPLOAD_DIR_DISPLAY}"}


@app.get("/api/app-icon/{app_id}", dependencies=[Depends(require_owner)])
async def get_app_icon(app_id: str) -> Response:
    png_bytes = await asyncio.to_thread(win_control.extract_app_icon_png, app_id)
    if not png_bytes:
        raise HTTPException(status_code=404, detail="未找到应用图标")
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Cache-Control": "private, max-age=86400"},
    )


@app.get("/api/local/update/check", dependencies=[Depends(require_local)])
async def api_check_update() -> dict[str, Any]:
    cfg = load_deck_config()
    return await asyncio.to_thread(updater.check_for_update, cfg.get("update"))


@app.post("/api/local/update/apply", dependencies=[Depends(require_local)])
async def api_apply_update(req: UpdateApplyRequest) -> dict[str, Any]:
    ok, msg = await asyncio.to_thread(updater.download_and_schedule_swap, req.download_url, RUNTIME_DIR)
    if ok and SHUTDOWN_CALLBACK is not None:
        threading.Timer(0.6, SHUTDOWN_CALLBACK).start()
    return {"ok": ok, "message": msg}


# ==========================================================================
# 手机端配置、动作、剪贴板、弹幕与文件快传 API
# ==========================================================================

@app.get("/api/config")
async def get_config(auth: dict[str, Any] = Depends(verify_auth)) -> dict[str, Any]:
    cfg = load_deck_config()
    is_guest = auth.get("role") == "guest"
    sys_status = await asyncio.to_thread(collect_system_status)
    profiles = detect_network_profiles(MDNS_HOST, SERVER_PORT, get_all_lan_ips())
    return {
        "version": updater.APP_VERSION,
        "asset_hash": get_asset_hash(),
        "hostname": HOSTNAME,
        "mdns_host": MDNS_HOST,
        "auth_mode": auth["mode"],
        "role": auth.get("role", "owner"),
        "device_id": auth.get("device_id"),
        "trusted_count": 0 if is_guest else len(state_store.list_devices()),
        "active_window": sys_status["active_window"],
        "system_status": sys_status,
        "brightness_supported": bool(sys_status.get("brightness_supported", False)),
        "network_profiles": [] if is_guest else profiles,
        "upload_dir_display": UPLOAD_DIR_DISPLAY,
        "latest_upload": LATEST_UPLOAD_FILENAME,
        "danmaku_available": danmaku_engine.available,
        "categories": [] if is_guest else cfg.get("categories", []),
    }


@app.post("/api/action", dependencies=[Depends(require_owner)])
async def run_action(req: ActionRequest) -> dict[str, Any]:
    if req.quick == "lock_screen":
        win_control.lock_screen()
        return {"ok": True, "message": "已锁屏"}
    if req.quick == "boss_key":
        win_control.boss_key()
        return {"ok": True, "message": "已触发老板键"}

    quick_map = {
        "volume_up": ("volume_up", "音量 +"),
        "volume_down": ("volume_down", "音量 -"),
        "volume_mute": ("volume_mute", "静音切换"),
        "play_pause": ("media_play_pause", "播放 / 暂停"),
        "next": ("media_next", "下一首"),
        "prev": ("media_prev", "上一首"),
        "backspace": ("backspace", "退格"),
        "enter": ("enter", "回车"),
        "esc": ("esc", "Esc"),
    }
    if req.quick:
        if req.quick not in quick_map:
            raise HTTPException(status_code=400, detail=f"未知快捷指令: {req.quick}")
        if req.quick == "play_pause":
            _mark_media_hint(toggle=True)
        elif req.quick in ("next", "prev"):
            _mark_media_hint(toggle=False)
        key_name, msg = quick_map[req.quick]
        win_control.tap_key(key_name)
        return {"ok": True, "message": msg}

    if req.button_id:
        cfg = load_deck_config()
        idx = build_button_index(cfg)
        btn = idx.get(req.button_id)
        if not btn:
            raise HTTPException(status_code=404, detail="找不到对应按钮")
        msg = execute_button(btn)
        return {"ok": True, "message": msg}

    raise HTTPException(status_code=400, detail="请提供 button_id 或 quick")


@app.post("/api/scroll", dependencies=[Depends(require_owner)])
async def api_scroll(req: ScrollRequest) -> dict[str, Any]:
    win_control.mouse_scroll(req.delta)
    return {"ok": True}


@app.get("/api/clipboard", dependencies=[Depends(require_owner)])
async def read_clipboard() -> dict[str, Any]:
    text = win_control.get_clipboard()
    return {"ok": True, "text": text}


@app.post("/api/clipboard", dependencies=[Depends(require_owner)])
async def write_clipboard(payload: ClipboardPayload) -> dict[str, Any]:
    win_control.set_clipboard(payload.text)
    system_bridge.mark_phone_clipboard(payload.text)
    return {"ok": True, "message": "已写入电脑剪贴板"}


# ==========================================================================
# v1.2.0 活体灵动岛 & 原生硬件控制 API（SMTC / WASAPI / WMI 亮度 / 电源管理）
# ==========================================================================

@app.get("/api/media/thumbnail", dependencies=[Depends(verify_auth)])
async def get_media_thumbnail(h: str = Query(default="")) -> Response:
    """按哈希返回缓存的 128x128 JPEG 专辑封面，避免每次 WS 心跳塞 Base64 大图。"""
    raw = system_bridge.get_thumbnail_bytes(h)
    if not raw:
        raise HTTPException(status_code=404, detail="封面不存在或已过期")
    return Response(
        content=raw,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=3600"},
    )


@app.post("/api/media/control", dependencies=[Depends(require_owner)])
async def api_media_control(req: MediaControlRequest) -> dict[str, Any]:
    try:
        ok, msg = await asyncio.to_thread(system_bridge.media_control, req.action)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if req.action == "play_pause":
        _mark_media_hint(toggle=True)
    else:
        _mark_media_hint(toggle=False)
    return {"ok": ok, "message": msg}


@app.post("/api/system/volume", dependencies=[Depends(require_owner)])
async def api_set_volume(req: VolumeRequest) -> dict[str, Any]:
    if req.level is None and req.muted is None:
        raise HTTPException(status_code=400, detail="请提供 level (0..100) 或 muted")
    if req.level is not None and not (0 <= req.level <= 100):
        raise HTTPException(status_code=400, detail="音量范围必须为 0 ~ 100")
    try:
        res = await asyncio.to_thread(system_bridge.set_volume, req.level, req.muted)
        return {"ok": True, **res}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"调节音量失败: {exc}")


@app.post("/api/system/mic-mute", dependencies=[Depends(require_owner)])
async def api_set_mic_mute(req: MicMuteRequest | None = None) -> dict[str, Any]:
    target = req.muted if req is not None else None
    try:
        res = await asyncio.to_thread(system_bridge.set_mic_mute, target)
        msg = "麦克风已静音" if res.get("mic_muted") else "麦克风已取消静音"
        return {"ok": True, "message": msg, **res}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"切换麦克风静音失败: {exc}")


@app.post("/api/system/brightness", dependencies=[Depends(require_owner)])
async def api_set_brightness(req: BrightnessRequest) -> dict[str, Any]:
    if not (0 <= req.level <= 100):
        raise HTTPException(status_code=400, detail="亮度范围必须为 0 ~ 100")
    try:
        val = await asyncio.to_thread(system_bridge.set_brightness, req.level)
        return {"ok": True, "brightness_pct": val}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"调节亮度失败: {exc}")


@app.post("/api/system/power", dependencies=[Depends(require_owner)])
async def api_power_action(req: PowerRequest, request: Request) -> dict[str, Any]:
    """电源与定时关机控制（严格仅 owner 可用，全白名单动作 + 审计日志 + 立即广播倒计时）。"""
    try:
        res = await asyncio.to_thread(system_bridge.execute_power_action, req.action, req.minutes)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))

    state_store.add_security_log(
        "power_action",
        ip=_client_ip(request),
        device=getattr(request.state, "auth", {}).get("device_name", "Owner"),
        detail=f"{req.action}" + (f" ({req.minutes}m)" if req.minutes else ""),
    )
    # 立即刷新广播系统状态，让手机灵动岛秒级出现或撤下定时关机倒计时岛
    try:
        snap = await asyncio.to_thread(collect_system_status)
        _broadcast_ws_event_sync({"type": "sys_status", "data": snap})
    except Exception:
        pass
    return res


@app.post("/api/type", dependencies=[Depends(require_owner)])
async def remote_type(payload: TypeTextPayload) -> dict[str, Any]:
    win_control.type_text(payload.text, press_enter=payload.press_enter)
    return {"ok": True, "message": "已发送到电脑光标处"}


@app.post("/api/danmaku", dependencies=[Depends(verify_auth)])
async def shoot_danmaku(payload: DanmakuPayload) -> dict[str, Any]:
    """弹幕接口允许主人与访客调用。"""
    if not danmaku_engine.available:
        return JSONResponse(
            status_code=503,
            content={"ok": False, "message": "当前环境不支持桌面透明弹幕窗口"},
        )
    ok = danmaku_engine.send(payload.text, color=payload.color, size=payload.size)
    if not ok:
        raise HTTPException(status_code=400, detail="弹幕内容不能为空或发送过于频繁")
    return {"ok": True, "message": "弹幕已发射"}


@app.get("/api/files", dependencies=[Depends(verify_auth)])
async def list_files() -> dict[str, Any]:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    items = []
    for p in sorted(UPLOAD_DIR.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
        if p.is_file() and not p.name.startswith("."):
            st = p.stat()
            items.append(
                {
                    "name": p.name,
                    "size": st.st_size,
                    "mtime": int(st.st_mtime),
                }
            )
    return {
        "ok": True,
        "upload_dir_display": UPLOAD_DIR_DISPLAY,
        "latest_upload": LATEST_UPLOAD_FILENAME,
        "files": items,
    }


@app.post("/api/upload")
async def upload_file(
    request: Request,
    file: UploadFile = File(...),
    auth: dict[str, Any] = Depends(verify_auth),
) -> dict[str, Any]:
    """流式接收文件到 Downloads\\LanDeck：严格防路径穿越、重名自动递增、500MB 硬上限、托盘气泡提醒。"""
    global LATEST_UPLOAD_FILENAME
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

    safe_name = sanitize_upload_filename(file.filename)
    dest = (UPLOAD_DIR / safe_name).resolve()
    if dest.parent != UPLOAD_DIR.resolve():
        raise HTTPException(status_code=400, detail="非法文件名")

    if dest.exists():
        stem, suffix = dest.stem, dest.suffix
        counter = 1
        while (UPLOAD_DIR / f"{stem}_{counter}{suffix}").exists():
            counter += 1
        dest = (UPLOAD_DIR / f"{stem}_{counter}{suffix}").resolve()

    total = 0
    try:
        with dest.open("wb") as out:
            while chunk := await file.read(1024 * 256):
                total += len(chunk)
                if total > MAX_UPLOAD_BYTES:
                    out.close()
                    try:
                        dest.unlink(missing_ok=True)
                    except OSError:
                        pass
                    raise HTTPException(status_code=413, detail="单文件大小超过 500 MB 上限")
                out.write(chunk)
    except HTTPException:
        raise
    except Exception as exc:
        try:
            dest.unlink(missing_ok=True)
        except OSError:
            pass
        raise HTTPException(status_code=500, detail=f"文件保存失败：{exc}")

    LATEST_UPLOAD_FILENAME = dest.name
    state_store.add_security_log(
        "upload",
        ip=_client_ip(request),
        device=str(auth.get("device_name") or "Device"),
        detail=f"{dest.name} ({total} B)",
    )

    if TRAY_NOTIFY_CALLBACK is not None:
        try:
            TRAY_NOTIFY_CALLBACK(f"LanDeck 收到文件：{dest.name}", "LanDeck 文件快传")
        except Exception:
            pass

    _broadcast_ws_event_sync({"type": "file_uploaded", "filename": dest.name})

    if state_store.get_security_settings().get("auto_open_upload_dir"):
        try:
            win_control.open_folder(str(UPLOAD_DIR), select_file=str(dest))
        except Exception:
            pass

    return {
        "ok": True,
        "filename": dest.name,
        "size": total,
        "upload_dir_display": UPLOAD_DIR_DISPLAY,
        "message": f"已存至 {UPLOAD_DIR_DISPLAY}",
    }


@app.get("/api/files/{filename}", dependencies=[Depends(verify_auth)])
async def download_file(filename: str) -> Response:
    safe_name = sanitize_upload_filename(filename)
    target = (UPLOAD_DIR / safe_name).resolve()
    if target.parent != UPLOAD_DIR.resolve() or not target.is_file():
        raise HTTPException(status_code=404, detail="文件不存在")
    return FileResponse(target, filename=safe_name)


@app.post("/api/open-uploads", dependencies=[Depends(require_owner)])
async def open_uploads_folder(req: OpenUploadsRequest | None = None) -> dict[str, Any]:
    """在电脑上打开 Downloads\\LanDeck；优先高亮选中指定文件或最新上传文件。"""
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    target_name = (req.filename if req and req.filename else LATEST_UPLOAD_FILENAME) or ""
    select_path: str | None = None
    if target_name:
        safe_name = sanitize_upload_filename(target_name)
        cand = (UPLOAD_DIR / safe_name).resolve()
        if cand.parent == UPLOAD_DIR.resolve() and cand.is_file():
            select_path = str(cand)
    win_control.open_folder(str(UPLOAD_DIR), select_file=select_path)
    return {"ok": True, "message": f"已在电脑定位 {UPLOAD_DIR_DISPLAY}"}


# ==========================================================================
# 低延迟 WebSocket 通道（120Hz 触控板 + 按住拖拽防卡死 + 2s 多岛状态推送）
# ==========================================================================

@app.websocket("/ws")
async def websocket_endpoint(
    ws: WebSocket,
    token: str | None = Query(default=None),
    pin: str | None = Query(default=None),
) -> None:
    ip = (ws.client.host if ws.client else "") or "unknown"
    ws_role = "owner"
    ws_device_id: str | None = None

    if SERVER_PIN:
        if auth_limiter.check_locked(ip) > 0:
            await ws.close(code=4029, reason="Rate limited")
            return
        ok = False
        if token:
            dev = state_store.verify_token(token.strip())
            if dev is not None:
                ok = True
                ws_role = dev.get("role", "owner")
                ws_device_id = dev.get("id")
        if not ok and pin and secrets.compare_digest(pin.strip(), SERVER_PIN):
            ok = True
            ws_role = "owner"
        if not ok:
            if token or pin:
                auth_limiter.record_failure(ip)
            await ws.close(code=4001, reason="Unauthorized")
            return
        auth_limiter.record_success(ip)

    await ws.accept()
    meta: dict[str, Any] = {
        "role": ws_role,
        "device_id": ws_device_id,
        "ip": ip,
        "pressed": set(),
    }
    connected_clients[ws] = meta

    # 建连立刻推送服务端构建指纹与当前系统状态，旧版主屏 PWA 可在 1 秒内感知并自动热刷新
    try:
        await ws.send_json({
            "type": "server_info",
            "version": updater.APP_VERSION,
            "asset_hash": get_asset_hash(),
        })
        init_status = await asyncio.to_thread(collect_system_status)
        await ws.send_json({"type": "sys_status", "data": init_status})
    except Exception:
        pass

    try:
        while True:
            data = await ws.receive_json()
            msg_type = data.get("type")
            if msg_type == "ping":
                await ws.send_json({"type": "pong", "role": meta["role"]})
                continue

            # 访客角色强制拦截所有键鼠指令
            if meta["role"] != "owner":
                await ws.send_json({"type": "error", "code": 403, "message": "访客模式禁止操控键鼠"})
                continue

            if msg_type == "move":
                dx = int(round(float(data.get("dx", 0))))
                dy = int(round(float(data.get("dy", 0))))
                win_control.move_mouse(dx, dy)
            elif msg_type == "click":
                btn = str(data.get("button", "left"))
                win_control.mouse_click(btn)
            elif msg_type == "mouse_down":
                btn = str(data.get("button", "left"))
                if btn not in ("left", "right", "middle"):
                    btn = "left"
                win_control.mouse_down(btn)
                meta["pressed"].add(btn)
            elif msg_type == "mouse_up":
                btn = str(data.get("button", "left"))
                if btn not in ("left", "right", "middle"):
                    btn = "left"
                win_control.mouse_up(btn)
                meta["pressed"].discard(btn)
            elif msg_type == "scroll":
                delta = int(round(float(data.get("delta", 0))))
                win_control.mouse_scroll(delta)
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        # 防卡死安全兜底：无论正常断开、切后台还是异常掉线，自动释放所有未抬起的鼠标按键
        for stuck_btn in list(meta["pressed"]):
            try:
                win_control.mouse_up(stuck_btn)
            except Exception:
                pass
        meta["pressed"].clear()
        connected_clients.pop(ws, None)
