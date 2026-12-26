"""
LanDeck 核心服务端 (FastAPI + WebSocket)
- 兼容源码运行与 PyInstaller 单文件 .exe 运行
- 独立 state.json 持久化配对码 + 永久设备信任 Token + 防爆破 429 冷却限流
- mDNS (.local) 优先配对页 + 多网卡 IP 切换 + 一键放行防火墙 + 免 UAC 开机自启 + 在线自动更新
"""

from __future__ import annotations

import asyncio
import html as html_lib
import io
import json
import math
import os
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

from . import firewall, updater, win_control
from .danmaku import DesktopDanmakuEngine
from .state import StateStore


def is_frozen() -> bool:
    """判断当前是否以 PyInstaller 单文件 .exe 形态运行。"""
    return bool(getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"))


def get_resource_dir() -> Path:
    """只读静态资源根目录（单文件模式指向临时解压目录 _MEIPASS，源码模式指向项目根目录）。"""
    if is_frozen():
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent.parent


def get_runtime_dir() -> Path:
    """可写运行数据目录（用于存放用户可编辑的 config.json、state.json 与 uploads/）。"""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


RESOURCE_DIR = get_resource_dir()
RUNTIME_DIR = get_runtime_dir()
WEB_DIR = RESOURCE_DIR / "web"
UPLOAD_DIR = RUNTIME_DIR / "uploads"
BUNDLED_CONFIG_PATH = RESOURCE_DIR / "server" / "config.json"
# 单文件模式下优先读取 .exe 同级目录的外部 config.json，方便用户自定义按钮且升级不覆盖
CONFIG_PATH = (RUNTIME_DIR / "config.json") if is_frozen() else BUNDLED_CONFIG_PATH
STATE_PATH = RUNTIME_DIR / "state.json"

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
# 首次运行单文件 .exe 时，自动释放内置默认按键配置到同级目录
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
    """将多分组按钮展平为 {button_id: button_cfg} 字典，方便 O(1) 查找执行。"""
    index: dict[str, dict[str, Any]] = {}
    for cat in cfg.get("categories", []):
        for btn in cat.get("buttons", []):
            index[btn["id"]] = btn
    return index


def generate_qr_svg(data: str) -> str:
    """将配对 URL 渲染为纯矢量 SVG 二维码，确保高分屏下任意缩放依然锐利。"""
    img = qrcode.make(data, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2)
    buf = io.BytesIO()
    img.save(buf)
    return buf.getvalue().decode("utf-8")


# ==========================================================================
# 防爆破限流器：按客户端 IP 统计连续认证失败次数，错 5 次锁定 60 秒 (HTTP 429)
# ==========================================================================

MAX_AUTH_FAILURES = 5
AUTH_LOCKOUT_SECONDS = 60.0


class AuthRateLimiter:
    """内存级防爆破限流器：验证通过立即清空计数，冷却到期自动解锁。"""

    def __init__(self, max_failures: int = MAX_AUTH_FAILURES, lock_seconds: float = AUTH_LOCKOUT_SECONDS) -> None:
        self.max_failures = max_failures
        self.lock_seconds = lock_seconds
        self._lock = threading.Lock()
        self._records: dict[str, dict[str, float]] = {}

    def check_locked(self, client_ip: str) -> int:
        """查询当前 IP 是否处于冷却锁定期；若锁定返回剩余秒数，否则返回 0。"""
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
        """记录一次失败；若达到阈值返回锁定秒数，否则返回 0。"""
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


# Runtime state (populated by init_runtime_state in run.py)
state_store = StateStore(STATE_PATH, RESOURCE_DIR)
auth_limiter = AuthRateLimiter()

SERVER_PIN: str = os.environ.get("LANDECK_PIN") or state_store.get_pin()
SERVER_PORT: int = int(os.environ.get("LANDECK_PORT", "8765"))
HOSTNAME: str = socket.gethostname()
MDNS_HOST: str = f"{HOSTNAME}.local"
LAN_IP: str = get_lan_ip()
SHUTDOWN_CALLBACK: Callable[[], None] | None = None

danmaku_engine = DesktopDanmakuEngine()
connected_clients: set[WebSocket] = set()
_event_loop: asyncio.AbstractEventLoop | None = None


def init_runtime_state(*, override_pin: str | None = None, disable_pin: bool = False, port: int = 8765) -> str:
    """由 run.py 启动时调用：初始化持久化 PIN、端口并校准开机自启路径。"""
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


def _close_all_ws_sync() -> None:
    loop = _event_loop
    if loop is None or loop.is_closed():
        return
    for ws in list(connected_clients):
        try:
            asyncio.run_coroutine_threadsafe(ws.close(code=4001, reason="PIN reset"), loop)
        except Exception:
            pass


def reset_pin_and_disconnect() -> str:
    """重置固定配对码、吊销所有信任设备并断开现有 WebSocket 连接。"""
    global SERVER_PIN
    new_pin = state_store.reset_pin()
    SERVER_PIN = new_pin
    _close_all_ws_sync()
    return new_pin


def _client_ip(request: Request) -> str:
    return (request.client.host if request.client else "") or "unknown"


def verify_auth(
    request: Request,
    x_landeck_token: str | None = Header(default=None),
    x_landeck_pin: str | None = Header(default=None),
    token: str | None = Query(default=None),
    pin: str | None = Query(default=None),
) -> dict[str, Any]:
    """统一双轨鉴权：优先校验永久设备 Token，向下兼容固定 PIN；连续错 5 次触发 429 冷却。"""
    if not SERVER_PIN:
        ctx = {"mode": "open", "device_id": None}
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
            ctx = {"mode": "token", "device_id": dev["id"], "device_name": dev["name"]}
            request.state.auth = ctx
            return ctx

    provided_pin = (x_landeck_pin or pin or "").strip()
    if provided_pin and secrets.compare_digest(provided_pin, SERVER_PIN):
        auth_limiter.record_success(ip)
        ctx = {"mode": "pin", "device_id": None}
        request.state.auth = ctx
        return ctx

    # 仅在确实提供了错误凭据时计入防爆破次数（避免未配对首次加载页面触发限流）
    if provided_token or provided_pin:
        lock_sec = auth_limiter.record_failure(ip)
        if lock_sec > 0:
            _raise_429(lock_sec)

    raise HTTPException(status_code=401, detail="配对码（PIN）或设备授权无效，请重新配对")


def require_local(request: Request) -> None:
    """敏感管理操作（放行防火墙、应用更新、开机自启、重置配对码）仅允许本机 127.0.0.1 调用。"""
    client_host = request.client.host if request.client else ""
    if client_host not in ("127.0.0.1", "::1", "localhost"):
        raise HTTPException(status_code=403, detail="该操作仅允许在电脑本机执行")


app = FastAPI(title="LanDeck", version=updater.APP_VERSION)


@app.on_event("startup")
async def _capture_loop() -> None:
    global _event_loop
    _event_loop = asyncio.get_running_loop()


@app.middleware("http")
async def disable_web_cache(request: Request, call_next):
    """禁止手机浏览器缓存前端静态页面与脚本，确保升级新版后刷新即刻生效。"""
    response = await call_next(request)
    if request.url.path in ("/", "/manifest.json") or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
    return response


app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")


class PairRequest(BaseModel):
    pin: str = ""
    device_name: str = "Mobile Browser"


class AutostartRequest(BaseModel):
    enabled: bool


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
    """统一分派 config.json 中定义的宏按键动作（老板键 / 锁屏 / 按键 / 组合键 / 网页 / 应用）。"""
    action = btn.get("action")
    if action == "boss_key":
        win_control.boss_key()
        return "已触发老板键（静音 + 切桌面）"
    if action == "lock_screen":
        win_control.lock_screen()
        return "已锁屏"
    if action == "key":
        win_control.tap_key(btn["key"], repeat=int(btn.get("repeat", 1)))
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
async def index_page() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


@app.get("/manifest.json")
async def pwa_manifest() -> FileResponse:
    return FileResponse(WEB_DIR / "manifest.json", media_type="application/manifest+json")


@app.get("/pair", response_class=HTMLResponse)
async def pair_page(
    mode: str = Query(default="mdns"),
    ip: str | None = Query(default=None),
) -> HTMLResponse:
    """Light, Quiet, Precise 风格 PC 配对页（mDNS 优先 + IP 切换 + 开机自启 + 重置配对码 + 中/EN）。"""
    all_ips = get_all_lan_ips()
    active_ip = ip if (ip in all_ips) else all_ips[0]
    use_mdns = mode != "ip"
    active_host = MDNS_HOST if use_mdns else active_ip
    url = f"http://{active_host}:{SERVER_PORT}/?pin={SERVER_PIN}" if SERVER_PIN else f"http://{active_host}:{SERVER_PORT}/"
    svg = generate_qr_svg(url)

    fw_ok = firewall.is_firewall_rule_installed()
    autostart_on = state_store.get_autostart()
    trusted_count = len(state_store.list_devices())

    ip_chips_html = ""
    if not use_mdns and len(all_ips) > 1:
        chips = "".join(
            f'<a class="ip-chip {"active" if c == active_ip else ""}" href="/pair?mode=ip&ip={html_lib.escape(c)}">{html_lib.escape(c)}</a>'
            for c in all_ips
        )
        ip_chips_html = f'<div class="ip-bar"><span class="ip-hint" data-i18n="ipHint">多网卡切换（若扫码连不上请切换 Wi-Fi 真实 IP）</span><div class="ip-chips">{chips}</div></div>'

    safe_mdns = html_lib.escape(MDNS_HOST)
    safe_ip = html_lib.escape(active_ip)
    safe_addr = html_lib.escape(f"{active_host}:{SERVER_PORT}")
    safe_pin = html_lib.escape(SERVER_PIN or "OFF")
    safe_url = html_lib.escape(url)
    js_url = json.dumps(url)

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <link rel="icon" href="/static/icon.svg" type="image/svg+xml" />
  <title>LanDeck v{updater.APP_VERSION} · Pairing</title>
  <style>
    :root {{
      --bg: #F5F5F7;
      --card: #FFFFFF;
      --sub: #E9E9ED;
      --accent: #2878E5;
      --tx: #1C1C1E;
      --tx2: #86868B;
      --line: rgba(28, 28, 30, 0.08);
      --line2: rgba(28, 28, 30, 0.14);
      --green: #24A148;
      --orange: #E67E22;
      --red: #D9383A;
      --seg-act: #FFFFFF;
    }}
    @media (prefers-color-scheme: dark) {{
      :root {{
        --bg: #101114;
        --card: #1C1D22;
        --sub: #292B31;
        --accent: #5B9BFF;
        --tx: #F5F5F7;
        --tx2: #989BA3;
        --line: rgba(255, 255, 255, 0.07);
        --line2: rgba(255, 255, 255, 0.14);
        --green: #34C759;
        --orange: #FF9F0A;
        --red: #FF453A;
        --seg-act: #292B31;
      }}
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0; min-height: 100vh; display: flex; align-items: center; justify-content: center;
      background: var(--bg); color: var(--tx);
      font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "SF Pro Text", "PingFang SC", "Microsoft YaHei", sans-serif;
      -webkit-font-smoothing: antialiased;
      padding: 24px;
    }}
    .wrap {{ width: 100%; max-width: 520px; display: flex; flex-direction: column; gap: 14px; }}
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
    .seg a {{ text-decoration: none; text-align: center; padding: 7px 10px; border-radius: 8px; font-size: 12.5px; font-weight: 500; color: var(--tx2); }}
    .seg a.active {{ background: var(--seg-act); color: var(--tx); }}
    .ip-bar {{ display: flex; flex-direction: column; gap: 6px; }}
    .ip-hint {{ font-size: 12px; color: var(--tx2); }}
    .ip-chips {{ display: flex; flex-wrap: wrap; gap: 6px; }}
    .ip-chip {{ text-decoration: none; font-size: 12px; font-family: ui-monospace, monospace; color: var(--tx); background: var(--card); border: 1px solid var(--line); padding: 4px 10px; border-radius: 8px; }}
    .ip-chip.active {{ border-color: var(--accent); color: var(--accent); }}
    .card {{ background: var(--card); border: 1px solid var(--line); border-radius: 16px; padding: 18px; }}
    .main-grid {{ display: flex; gap: 18px; align-items: center; }}
    @media (max-width: 500px) {{ .main-grid {{ flex-direction: column; }} }}
    .qr-box {{ width: 154px; height: 154px; background: #FFFFFF; border: 1px solid var(--line); border-radius: 12px; padding: 10px; flex-shrink: 0; display: grid; place-items: center; }}
    .qr-box svg {{ width: 100%; height: 100%; display: block; }}
    .meta {{ flex: 1; width: 100%; display: flex; flex-direction: column; }}
    .row {{ display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 9px 0; border-bottom: 1px solid var(--line); font-size: 13px; }}
    .row:first-child {{ padding-top: 2px; }}
    .row:last-child {{ border-bottom: none; padding-bottom: 2px; }}
    .k {{ color: var(--tx2); }}
    .v {{ font-weight: 500; font-variant-numeric: tabular-nums; }}
    .mono {{ font-family: "SFMono-Regular", Consolas, "Cascadia Mono", Menlo, monospace; }}
    .pin-val {{ font-size: 15px; font-weight: 600; letter-spacing: 0.14em; }}
    .toggle-btn {{ background: none; border: none; padding: 0; font: inherit; font-weight: 500; cursor: pointer; color: var(--accent); }}
    .toggle-btn.ok {{ color: var(--green); }}
    .toggle-btn.warn {{ color: var(--orange); }}
    .toggle-btn.off {{ color: var(--tx2); }}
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
    .btn-danger {{ color: var(--red); }}
    .btn-apply {{ display: none; width: 100%; background: var(--green); border-color: transparent; color: #FFFFFF; }}
    .tip {{ margin: 0; font-size: 12px; color: var(--tx2); line-height: 1.5; text-align: center; min-height: 18px; }}
    .modal-mask {{ position: fixed; inset: 0; background: rgba(0,0,0,0.45); display: none; align-items: center; justify-content: center; padding: 20px; z-index: 50; }}
    .modal-mask.show {{ display: flex; }}
    .modal {{ width: 100%; max-width: 340px; background: var(--card); border: 1px solid var(--line2); border-radius: 16px; padding: 20px; display: flex; flex-direction: column; gap: 12px; }}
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
        <span class="trust-pill" id="trustCount">{trusted_count} 台设备</span>
        <button class="lang-seg" id="langToggle" type="button" aria-label="Switch language">
          <span id="pillZh" class="active">中</span>
          <span id="pillEn">EN</span>
        </button>
      </div>
    </div>

    <div class="seg">
      <a class="{"active" if use_mdns else ""}" href="/pair?mode=mdns">mDNS · {safe_mdns}</a>
      <a class="{"active" if not use_mdns else ""}" href="/pair?mode=ip&ip={safe_ip}">IP · {safe_ip}</a>
    </div>

    {ip_chips_html}

    <div class="card main-grid">
      <div class="qr-box">{svg}</div>
      <div class="meta">
        <div class="row"><span class="k" data-i18n="addr">地址</span><span class="v mono">{safe_addr}</span></div>
        <div class="row"><span class="k" data-i18n="pin">固定配对码</span><span class="v mono pin-val" id="pinDisplay">{safe_pin}</span></div>
        <div class="row"><span class="k" data-i18n="fw">防火墙 {SERVER_PORT}</span><button type="button" class="toggle-btn {"ok" if fw_ok else "warn"}" id="fwBtn" onclick="allowFirewall()">{"已放行" if fw_ok else "点击放行"}</button></div>
        <div class="row"><span class="k" data-i18n="autostart">开机静默自启</span><button type="button" role="switch" aria-checked="{"true" if autostart_on else "false"}" class="ios-switch {"on" if autostart_on else ""}" id="autoBtn" onclick="toggleAutostart()" aria-label="Launch at login"></button></div>
      </div>
    </div>

    <div class="actions">
      <button type="button" class="btn btn-primary" onclick="copyUrl()" data-i18n="copy">复制链接</button>
      <button type="button" class="btn btn-danger" onclick="openResetModal()" data-i18n="reset">重置配对码</button>
      <button type="button" class="btn" id="btnCheckUpd" onclick="checkUpdate()" data-i18n="upd">检查更新</button>
    </div>

    <div class="actions-sub">
      <a class="btn" href="{safe_url}" target="_blank" data-i18n="preview">本机预览手机端</a>
      <button type="button" class="btn" id="subSecondBtn" onclick="{"openUploadsLocal()" if fw_ok else "allowFirewall()"}" data-i18n="{"openUploads" if fw_ok else "fwAct"}">{"打开快传目录 (uploads)" if fw_ok else "放行防火墙端口"}</button>
    </div>

    <button type="button" class="btn btn-apply" id="btnApplyUpd" onclick="applyUpdate()">立即更新</button>
    <p class="tip" id="tip" data-i18n="tipDefault">优先使用 mDNS (.local) 扫码，路由器重启换 IP 后主屏图标依然可秒连。</p>
  </div>

  <div class="modal-mask" id="resetModal">
    <div class="modal">
      <h3 data-i18n="resetTitle">重置配对码？</h3>
      <p data-i18n="resetDesc">将生成新的 4 位固定配对码，并清空所有已信任设备。手机需要重新输入一次新配对码。</p>
      <div class="modal-acts">
        <button type="button" class="btn" onclick="closeResetModal()" data-i18n="cancel">取消</button>
        <button type="button" class="btn btn-primary" style="background:var(--red)" onclick="confirmResetPin()" data-i18n="confirmReset">确认重置</button>
      </div>
    </div>
  </div>

  <script>
    const TARGET_URL = {js_url};
    let fwInstalled = {"true" if fw_ok else "false"};
    let autoEnabled = {"true" if autostart_on else "false"};
    let trustedCount = {trusted_count};
    let pendingDownloadUrl = "";
    let lang = localStorage.getItem("landeck_pair_lang") || ((navigator.language || "").toLowerCase().startsWith("en") ? "en" : "zh");

    const I18N = {{
      zh: {{
        sub: "扫码绑定一次，后续自动重连",
        addr: "地址", pin: "固定配对码", fw: "防火墙 {SERVER_PORT}", autostart: "开机静默自启",
        copy: "复制链接", reset: "重置配对码", upd: "检查更新", preview: "本机预览手机端", fwAct: "放行防火墙端口", openUploads: "打开快传目录 (uploads)",
        tipDefault: "优先使用 mDNS (.local) 扫码，路由器重启换 IP 后主屏图标依然可秒连。",
        ipHint: "多网卡切换（若扫码连不上请切换 Wi-Fi 真实 IP）",
        fwOk: "已放行", fwWarn: "点击放行", on: "开启", off: "关闭",
        trust: (n) => `已信任 ${{n}} 台设备`,
        copied: "已复制直连链接，可发给手机打开",
        resetTitle: "重置配对码？",
        resetDesc: "将生成新的 4 位固定配对码，并清空所有已信任设备。手机需要重新输入一次新配对码。",
        cancel: "取消", confirmReset: "确认重置",
        checking: "检查中…", updating: "下载中…"
      }},
      en: {{
        sub: "Scan once to trust this device permanently",
        addr: "Address", pin: "Persistent PIN", fw: "Firewall {SERVER_PORT}", autostart: "Launch at Login",
        copy: "Copy Link", reset: "Reset PIN", upd: "Updates", preview: "Preview Mobile UI", fwAct: "Allow Firewall Port", openUploads: "Open Uploads Folder",
        tipDefault: "mDNS (.local) stays connected even if your router assigns a new LAN IP.",
        ipHint: "Switch network adapter if your phone cannot reach the current IP",
        fwOk: "Allowed", fwWarn: "Allow Now", on: "On", off: "Off",
        trust: (n) => `${{n}} Trusted`,
        copied: "Direct link copied to clipboard",
        resetTitle: "Reset PIN?",
        resetDesc: "Generates a new 4-digit PIN and revokes all trusted devices. Phones will need to pair once again.",
        cancel: "Cancel", confirmReset: "Reset",
        checking: "Checking…", updating: "Downloading…"
      }}
    }};

    function renderLang() {{
      const t = I18N[lang];
      document.documentElement.lang = lang === "en" ? "en" : "zh-CN";
      document.getElementById("pillZh").classList.toggle("active", lang === "zh");
      document.getElementById("pillEn").classList.toggle("active", lang === "en");
      document.querySelectorAll("[data-i18n]").forEach((el) => {{
        const k = el.getAttribute("data-i18n");
        if (typeof t[k] === "string") el.textContent = t[k];
      }});
      document.getElementById("trustCount").textContent = t.trust(trustedCount);
      const fwBtn = document.getElementById("fwBtn");
      fwBtn.textContent = fwInstalled ? t.fwOk : t.fwWarn;
      fwBtn.className = "toggle-btn " + (fwInstalled ? "ok" : "warn");
      const autoBtn = document.getElementById("autoBtn");
      autoBtn.classList.toggle("on", autoEnabled);
      autoBtn.setAttribute("aria-checked", autoEnabled ? "true" : "false");
      const subBtn = document.getElementById("subSecondBtn");
      if (subBtn) {{
        subBtn.textContent = fwInstalled ? t.openUploads : t.fwAct;
        subBtn.onclick = fwInstalled ? openUploadsLocal : allowFirewall;
      }}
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

    async function confirmResetPin() {{
      closeResetModal();
      try {{
        const r = await fetch("/api/local/reset-pin", {{ method: "POST" }});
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


@app.get("/api/health")
async def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "version": updater.APP_VERSION,
        "hostname": HOSTNAME,
        "mdns_host": MDNS_HOST,
        "lan_ip": get_lan_ip(),
        "all_ips": get_all_lan_ips(),
        "port": SERVER_PORT,
        "clients": len(connected_clients),
        "trusted_devices": len(state_store.list_devices()),
        "autostart": state_store.get_autostart(),
        "danmaku_available": danmaku_engine.available,
        "pin_required": bool(SERVER_PIN),
        "frozen": is_frozen(),
    }


@app.post("/api/auth/pair")
async def pair_device(req: PairRequest, request: Request) -> dict[str, Any]:
    """使用 4 位固定配对码换取永久设备信任 Token（受 5 次错码 429 冷却保护）。"""
    ip = _client_ip(request)
    locked_sec = auth_limiter.check_locked(ip)
    if locked_sec > 0:
        _raise_429(locked_sec)

    if SERVER_PIN:
        provided = (req.pin or "").strip()
        if not provided or not secrets.compare_digest(provided, SERVER_PIN):
            lock_sec = auth_limiter.record_failure(ip)
            if lock_sec > 0:
                _raise_429(lock_sec)
            raise HTTPException(status_code=401, detail="配对码不正确，请查看电脑托盘或配对页")

    auth_limiter.record_success(ip)
    dev = state_store.issue_token(req.device_name)
    return {
        "ok": True,
        "token": dev["token"],
        "device_id": dev["id"],
        "device_name": dev["name"],
        "hostname": HOSTNAME,
        "mdns_host": MDNS_HOST,
    }


@app.get("/api/devices")
async def list_trusted_devices(auth: dict[str, Any] = Depends(verify_auth)) -> dict[str, Any]:
    return {
        "ok": True,
        "auth_mode": auth["mode"],
        "current_device_id": auth.get("device_id"),
        "devices": state_store.list_devices(),
    }


@app.delete("/api/devices/{device_id}", dependencies=[Depends(verify_auth)])
async def delete_trusted_device(device_id: str) -> dict[str, Any]:
    removed = state_store.revoke_device(device_id)
    if not removed:
        raise HTTPException(status_code=404, detail="设备不存在")
    return {"ok": True}


@app.post("/api/local/reset-pin", dependencies=[Depends(require_local)])
async def api_reset_pin() -> dict[str, Any]:
    new_pin = reset_pin_and_disconnect()
    return {"ok": True, "pin": new_pin}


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
    win_control.open_folder(str(UPLOAD_DIR))
    return {"ok": True, "message": "已在电脑上打开上传文件夹"}


@app.get("/api/app-icon/{app_id}", dependencies=[Depends(verify_auth)])
async def get_app_icon(app_id: str) -> Response:
    """提取并返回本机已安装应用的真实官方 PNG 图标（内存缓存，纯离线）。"""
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


@app.get("/api/config")
async def get_config(auth: dict[str, Any] = Depends(verify_auth)) -> dict[str, Any]:
    cfg = load_deck_config()
    return {
        "version": updater.APP_VERSION,
        "hostname": HOSTNAME,
        "mdns_host": MDNS_HOST,
        "auth_mode": auth["mode"],
        "device_id": auth.get("device_id"),
        "trusted_count": len(state_store.list_devices()),
        "active_window": win_control.get_active_window_title(),
        "danmaku_available": danmaku_engine.available,
        "categories": cfg.get("categories", []),
    }


@app.post("/api/action", dependencies=[Depends(verify_auth)])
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


@app.post("/api/scroll", dependencies=[Depends(verify_auth)])
async def api_scroll(req: ScrollRequest) -> dict[str, Any]:
    win_control.mouse_scroll(req.delta)
    return {"ok": True}


@app.get("/api/clipboard", dependencies=[Depends(verify_auth)])
async def read_clipboard() -> dict[str, Any]:
    text = win_control.get_clipboard()
    return {"ok": True, "text": text}


@app.post("/api/clipboard", dependencies=[Depends(verify_auth)])
async def write_clipboard(payload: ClipboardPayload) -> dict[str, Any]:
    win_control.set_clipboard(payload.text)
    return {"ok": True, "message": "已写入电脑剪贴板"}


@app.post("/api/type", dependencies=[Depends(verify_auth)])
async def remote_type(payload: TypeTextPayload) -> dict[str, Any]:
    win_control.type_text(payload.text, press_enter=payload.press_enter)
    return {"ok": True, "message": "已发送到电脑光标处"}


@app.post("/api/danmaku", dependencies=[Depends(verify_auth)])
async def shoot_danmaku(payload: DanmakuPayload) -> dict[str, Any]:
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
    return {"ok": True, "files": items}


@app.post("/api/upload", dependencies=[Depends(verify_auth)])
async def upload_file(file: UploadFile = File(...)) -> dict[str, Any]:
    """流式接收手机上传的原画照片/文件到 uploads/，自动清洗文件名防路径穿越并处理重名。"""
    raw_name = Path(file.filename or "upload.bin").name
    safe_name = raw_name.replace("..", "_").strip() or "upload.bin"
    dest = UPLOAD_DIR / safe_name
    if dest.exists():
        stem, suffix = dest.stem, dest.suffix
        counter = 1
        while (UPLOAD_DIR / f"{stem}_{counter}{suffix}").exists():
            counter += 1
        dest = UPLOAD_DIR / f"{stem}_{counter}{suffix}"

    total = 0
    with dest.open("wb") as out:
        while chunk := await file.read(1024 * 256):
            out.write(chunk)
            total += len(chunk)

    return {"ok": True, "filename": dest.name, "size": total, "message": f"已保存到 uploads/{dest.name}"}


@app.get("/api/files/{filename}", dependencies=[Depends(verify_auth)])
async def download_file(filename: str) -> Response:
    """提供 uploads/ 内单文件下载，通过 resolve() 校验父目录严格防路径穿越。"""
    safe_name = Path(filename).name
    target = (UPLOAD_DIR / safe_name).resolve()
    if target.parent != UPLOAD_DIR.resolve() or not target.is_file():
        raise HTTPException(status_code=404, detail="文件不存在")
    return FileResponse(target, filename=safe_name)


@app.post("/api/open-uploads", dependencies=[Depends(verify_auth)])
async def open_uploads_folder() -> dict[str, Any]:
    win_control.open_folder(str(UPLOAD_DIR))
    return {"ok": True, "message": "已在电脑上打开上传文件夹"}


@app.websocket("/ws")
async def websocket_endpoint(
    ws: WebSocket,
    token: str | None = Query(default=None),
    pin: str | None = Query(default=None),
) -> None:
    """
    低延迟 WebSocket 通道（承载 120Hz 触控板移动/点击/滚轮指令 + 实时推送前台窗口标题）：
    - 鉴权失败关闭码 4001（前端弹出配对盘）；触发防爆破限流关闭码 4029（前端显示冷却倒计时）
    - 支持的消息类型：move(dx, dy) / click(button) / scroll(delta) / ping
    """
    ip = (ws.client.host if ws.client else "") or "unknown"
    if SERVER_PIN:
        if auth_limiter.check_locked(ip) > 0:
            await ws.close(code=4029, reason="Rate limited")
            return
        ok = False
        if token and state_store.verify_token(token.strip()) is not None:
            ok = True
        elif pin and secrets.compare_digest(pin.strip(), SERVER_PIN):
            ok = True
        if not ok:
            if token or pin:
                auth_limiter.record_failure(ip)
            await ws.close(code=4001, reason="Unauthorized")
            return
        auth_limiter.record_success(ip)

    await ws.accept()
    connected_clients.add(ws)

    async def push_window_title() -> None:
        """每 1.5 秒轮询一次 Windows 当前前台窗口标题，仅在变化时主动推送给手机端。"""
        last_title = None
        while True:
            title = win_control.get_active_window_title()
            if title != last_title:
                last_title = title
                await ws.send_json({"type": "active_window", "title": title or "桌面"})
            await asyncio.sleep(1.5)

    pusher = asyncio.create_task(push_window_title())
    try:
        while True:
            data = await ws.receive_json()
            msg_type = data.get("type")
            if msg_type == "move":
                dx = int(round(float(data.get("dx", 0))))
                dy = int(round(float(data.get("dy", 0))))
                win_control.move_mouse(dx, dy)
            elif msg_type == "click":
                btn = str(data.get("button", "left"))
                win_control.mouse_click(btn)
            elif msg_type == "scroll":
                delta = int(round(float(data.get("delta", 0))))
                win_control.mouse_scroll(delta)
            elif msg_type == "ping":
                await ws.send_json({"type": "pong"})
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        pusher.cancel()
        connected_clients.discard(ws)
