"""
LanDeck 核心服务端 (FastAPI + WebSocket)
- 兼容源码运行与 PyInstaller 单文件 .exe 运行
- 内置多网卡 IP 智能识别、一键放行防火墙、GitHub/镜像在线自动更新
"""

from __future__ import annotations

import asyncio
import io
import json
import os
import random
import shutil
import socket
import sys
import threading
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


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"))


def get_resource_dir() -> Path:
    if is_frozen():
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent.parent


def get_runtime_dir() -> Path:
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


RESOURCE_DIR = get_resource_dir()
RUNTIME_DIR = get_runtime_dir()
WEB_DIR = RESOURCE_DIR / "web"
UPLOAD_DIR = RUNTIME_DIR / "uploads"
BUNDLED_CONFIG_PATH = RESOURCE_DIR / "server" / "config.json"
CONFIG_PATH = (RUNTIME_DIR / "config.json") if is_frozen() else BUNDLED_CONFIG_PATH

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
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


# Runtime state (populated by run.py or env vars)
SERVER_PIN: str = os.environ.get("LANDECK_PIN", f"{random.randint(1000, 9999)}")
SERVER_PORT: int = int(os.environ.get("LANDECK_PORT", "8765"))
LAN_IP: str = get_lan_ip()
HOSTNAME: str = socket.gethostname()
SHUTDOWN_CALLBACK: Callable[[], None] | None = None

danmaku_engine = DesktopDanmakuEngine()
connected_clients: set[WebSocket] = set()


def verify_pin(
    x_landeck_pin: str | None = Header(default=None),
    pin: str | None = Query(default=None),
) -> None:
    if not SERVER_PIN:
        return
    provided = x_landeck_pin or pin
    if provided != SERVER_PIN:
        raise HTTPException(status_code=401, detail="配对码（PIN）错误，请重新扫码连接")


def require_local(request: Request) -> None:
    """敏感管理操作（放行防火墙、应用更新）仅允许本机 127.0.0.1 调用。"""
    client_host = request.client.host if request.client else ""
    if client_host not in ("127.0.0.1", "::1", "localhost"):
        raise HTTPException(status_code=403, detail="该操作仅允许在电脑本机执行")


app = FastAPI(title="LanDeck", version=updater.APP_VERSION)


@app.middleware("http")
async def disable_web_cache(request: Request, call_next):
    response = await call_next(request)
    if request.url.path in ("/", "/manifest.json") or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
    return response


app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")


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
    color: str = "#007AFF"
    size: int = 30


class UpdateApplyRequest(BaseModel):
    download_url: str


def execute_button(btn: dict[str, Any]) -> str:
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
async def pair_page(ip: str | None = Query(default=None)) -> HTMLResponse:
    """iOS 26 / macOS Tahoe 液态玻璃风格电脑配对页（支持多网卡切换、一键放行防火墙与在线更新）。"""
    all_ips = get_all_lan_ips()
    active_ip = ip if (ip in all_ips) else all_ips[0]
    url = f"http://{active_ip}:{SERVER_PORT}/?pin={SERVER_PIN}" if SERVER_PIN else f"http://{active_ip}:{SERVER_PORT}/"
    svg = generate_qr_svg(url)
    fw_ok = firewall.is_firewall_rule_installed()
    fw_badge = "已放行" if fw_ok else "建议一键放行"
    fw_cls = "ok" if fw_ok else "warn"

    ip_pills_html = ""
    if len(all_ips) > 1:
        pills = "".join(
            f'<a class="ip-chip {"active" if candidate == active_ip else ""}" href="/pair?ip={candidate}">{candidate}</a>'
            for candidate in all_ips
        )
        ip_pills_html = f'<div class="ip-switch"><span class="ip-switch-title">检测到多个网卡（若扫码转圈请切换 Wi-Fi 真实 IP）</span><div class="ip-chips">{pills}</div></div>'

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <link rel="icon" href="/static/icon.svg" type="image/svg+xml" />
  <title>LanDeck v{updater.APP_VERSION} · 配对中心</title>
  <style>
    :root {{
      --bg: #E9EFF8;
      --wallpaper:
        radial-gradient(ellipse 75% 60% at 18% 16%, rgba(56, 189, 248, 0.42), transparent 60%),
        radial-gradient(ellipse 70% 60% at 84% 22%, rgba(192, 132, 252, 0.34), transparent 58%),
        radial-gradient(ellipse 75% 60% at 74% 86%, rgba(52, 211, 153, 0.30), transparent 60%),
        radial-gradient(ellipse 65% 55% at 16% 84%, rgba(255, 140, 178, 0.26), transparent 58%),
        linear-gradient(155deg, #EEF4FC, #E6ECF7);
      --glass: linear-gradient(148deg, rgba(255,255,255,0.74) 0%, rgba(255,255,255,0.32) 55%, rgba(255,255,255,0.54) 100%);
      --border: rgba(255, 255, 255, 0.78);
      --rim: inset 0 1.5px 1px rgba(255,255,255,0.96), inset 1px 0 1px rgba(255,255,255,0.55), inset 0 -1.5px 2px rgba(15,23,42,0.06);
      --hairline: rgba(15, 23, 42, 0.08);
      --text: #111827;
      --muted: rgba(17, 24, 39, 0.62);
      --blue: #007AFF;
      --green: #28CD41;
      --orange: #FF9500;
      --pill: rgba(255, 255, 255, 0.48);
      --shadow: 0 26px 68px rgba(15, 30, 60, 0.14), 0 4px 14px rgba(15, 30, 60, 0.06);
    }}
    @media (prefers-color-scheme: dark) {{
      :root {{
        --bg: #050814;
        --wallpaper:
          radial-gradient(ellipse 75% 60% at 18% 16%, rgba(10, 132, 255, 0.34), transparent 60%),
          radial-gradient(ellipse 70% 60% at 84% 22%, rgba(191, 90, 242, 0.30), transparent 58%),
          radial-gradient(ellipse 75% 60% at 74% 86%, rgba(48, 209, 88, 0.22), transparent 60%),
          linear-gradient(155deg, #060916, #090F22);
        --glass: linear-gradient(148deg, rgba(255,255,255,0.18) 0%, rgba(255,255,255,0.06) 55%, rgba(255,255,255,0.12) 100%);
        --border: rgba(255, 255, 255, 0.22);
        --rim: inset 0 1.5px 1px rgba(255,255,255,0.36), inset 1px 0 1px rgba(255,255,255,0.18), inset 0 -1.5px 2px rgba(0,0,0,0.35);
        --hairline: rgba(255, 255, 255, 0.10);
        --text: #F8FAFC;
        --muted: rgba(248, 250, 252, 0.66);
        --blue: #0A84FF;
        --green: #30D158;
        --orange: #FF9F0A;
        --pill: rgba(255, 255, 255, 0.09);
        --shadow: 0 30px 76px rgba(0, 0, 0, 0.62);
      }}
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0; min-height: 100vh; display: flex; align-items: center; justify-content: center;
      background: var(--bg); background-image: var(--wallpaper);
      color: var(--text);
      font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "PingFang SC", "Microsoft YaHei", sans-serif;
      -webkit-font-smoothing: antialiased;
      padding: 22px;
    }}
    .sheet {{
      width: 100%; max-width: 450px;
      background: var(--glass);
      border: 1px solid var(--border);
      border-radius: 36px;
      padding: 32px 30px 26px;
      text-align: center;
      box-shadow: var(--rim), var(--shadow);
      backdrop-filter: blur(32px) saturate(210%);
      -webkit-backdrop-filter: blur(32px) saturate(210%);
    }}
    .top-badge {{
      display: inline-flex; align-items: center; gap: 6px;
      font-size: 11.5px; font-weight: 600; color: var(--blue);
      background: rgba(0,122,255,0.12); padding: 4px 12px; border-radius: 999px; margin-bottom: 12px;
    }}
    .app-icon {{
      width: 60px; height: 60px; margin: 0 auto 10px; display: block;
      border-radius: 18px;
      box-shadow: 0 12px 28px rgba(0, 122, 255, 0.34);
    }}
    h1 {{ margin: 0 0 6px; font-size: 26px; font-weight: 700; letter-spacing: -0.03em; }}
    .sub {{ margin: 0 0 20px; color: var(--muted); font-size: 13.5px; line-height: 1.5; }}
    .qr-wrap {{
      background: rgba(255,255,255,0.96); padding: 15px; border-radius: 26px; display: inline-block;
      box-shadow: inset 0 1px 1px #fff, 0 14px 32px rgba(15, 30, 60, 0.12);
    }}
    .qr-wrap svg {{ width: 204px; height: 204px; display: block; }}
    .ip-switch {{ margin-top: 14px; text-align: left; }}
    .ip-switch-title {{ display: block; font-size: 11.5px; color: var(--muted); margin-bottom: 6px; }}
    .ip-chips {{ display: flex; flex-wrap: wrap; gap: 6px; }}
    .ip-chip {{
      text-decoration: none; font-size: 12px; font-weight: 600; color: var(--text);
      background: var(--pill); border: 1px solid var(--border); padding: 5px 11px; border-radius: 999px;
    }}
    .ip-chip.active {{ background: var(--blue); color: #fff; border-color: transparent; }}
    .meta-list {{
      margin-top: 18px; background: var(--pill); border: 1px solid var(--border);
      border-radius: 22px; padding: 4px 16px; text-align: left; font-size: 13.5px;
    }}
    .meta-row {{
      display: flex; justify-content: space-between; align-items: center;
      padding: 10px 0; border-bottom: 1px solid var(--hairline); gap: 8px;
    }}
    .meta-row:last-child {{ border-bottom: none; }}
    .meta-k {{ color: var(--muted); }}
    .meta-v {{ font-weight: 600; font-variant-numeric: tabular-nums; }}
    .pin-val {{ color: var(--blue); font-size: 16px; letter-spacing: 0.14em; }}
    .fw-tag {{ font-size: 12px; padding: 3px 10px; border-radius: 999px; font-weight: 600; }}
    .fw-tag.ok {{ background: rgba(40,205,65,0.16); color: var(--green); }}
    .fw-tag.warn {{ background: rgba(255,149,0,0.18); color: var(--orange); }}
    .actions {{ margin-top: 16px; display: grid; grid-template-columns: 1fr 1fr; gap: 9px; }}
    .btn {{
      border: 1px solid transparent; border-radius: 999px; padding: 11px 12px;
      font-size: 13.5px; font-weight: 600; cursor: pointer; text-decoration: none;
      display: inline-flex; align-items: center; justify-content: center;
      transition: transform 0.14s cubic-bezier(0.22, 1, 0.36, 1);
    }}
    .btn:active {{ transform: scale(0.95); }}
    .btn-primary {{
      background: linear-gradient(145deg, #32A3FF, var(--blue)); color: #fff;
      box-shadow: inset 0 1.5px 1px rgba(255,255,255,0.6), 0 8px 20px rgba(0, 122, 255, 0.34);
    }}
    .btn-secondary {{ background: var(--pill); border-color: var(--border); color: var(--text); }}
    .btn-green {{
      background: linear-gradient(145deg, #34D957, var(--green)); color: #fff;
      grid-column: span 2; display: none;
    }}
    .tip {{ margin: 14px 0 0; font-size: 12px; color: var(--muted); line-height: 1.55; }}
  </style>
</head>
<body>
  <div class="sheet">
    <img class="app-icon" src="/static/icon.svg" alt="LanDeck" />
    <div class="top-badge">iOS 26 Liquid Glass · v{updater.APP_VERSION}</div>
    <h1>LanDeck</h1>
    <p class="sub">手机与电脑连入同一 Wi-Fi，扫码开启液态玻璃控制中心</p>
    <div class="qr-wrap">{svg}</div>
    {ip_pills_html}
    <div class="meta-list">
      <div class="meta-row"><span class="meta-k">设备名称</span><span class="meta-v">{HOSTNAME}</span></div>
      <div class="meta-row"><span class="meta-k">局域网地址</span><span class="meta-v">http://{active_ip}:{SERVER_PORT}</span></div>
      <div class="meta-row"><span class="meta-k">安全配对码</span><span class="meta-v pin-val">{SERVER_PIN or "未启用"}</span></div>
      <div class="meta-row"><span class="meta-k">防火墙状态</span><span class="fw-tag {fw_cls}" id="fwBadge">{fw_badge}</span></div>
    </div>
    <div class="actions">
      <button class="btn btn-primary" onclick="copyUrl()">复制直连链接</button>
      <a class="btn btn-secondary" href="{url}" target="_blank">本机预览</a>
      <button class="btn btn-secondary" onclick="allowFirewall()">🛡️ 一键放行防火墙</button>
      <button class="btn btn-secondary" onclick="checkUpdate()" id="btnCheckUpd">🔄 检查在线更新</button>
      <button class="btn btn-green" id="btnApplyUpd" onclick="applyUpdate()">🚀 立即一键更新</button>
    </div>
    <p class="tip" id="tip">提示：点「一键放行防火墙」只开放 8765 端口，无需关闭 Windows 防火墙！</p>
  </div>
  <script>
    let pendingDownloadUrl = "";
    function setTip(msg) {{ document.getElementById("tip").textContent = msg; }}
    function copyUrl() {{
      navigator.clipboard.writeText("{url}").then(() => setTip("已复制直连链接，可直接发给手机！"));
    }}
    async function allowFirewall() {{
      setTip("正在请求 Windows 管理员放行端口（请在弹窗点「是」）...");
      try {{
        const r = await fetch("/api/local/firewall", {{ method: "POST" }});
        const d = await r.json();
        setTip(d.message || d.detail || "操作完成");
        if (d.ok) {{
          const b = document.getElementById("fwBadge");
          b.textContent = "已发起放行";
          b.className = "fw-tag ok";
        }}
      }} catch (e) {{
        setTip("请求失败：" + e.message);
      }}
    }}
    async function checkUpdate() {{
      const btn = document.getElementById("btnCheckUpd");
      btn.textContent = "检查中...";
      try {{
        const r = await fetch("/api/local/update/check");
        const d = await r.json();
        setTip(d.message || "检查完成");
        if (d.has_update && d.download_url) {{
          pendingDownloadUrl = d.download_url;
          const applyBtn = document.getElementById("btnApplyUpd");
          applyBtn.style.display = "inline-flex";
          applyBtn.textContent = "🚀 立即更新到 v" + d.latest_version;
        }}
      }} catch (e) {{
        setTip("检查更新失败：" + e.message);
      }} finally {{
        btn.textContent = "🔄 检查在线更新";
      }}
    }}
    async function applyUpdate() {{
      if (!pendingDownloadUrl) return;
      const btn = document.getElementById("btnApplyUpd");
      btn.disabled = true;
      btn.textContent = "正在下载新版...";
      setTip("正在后台下载新版 LanDeck.exe（支持国内免翻墙镜像自动加速）...");
      try {{
        const r = await fetch("/api/local/update/apply", {{
          method: "POST",
          headers: {{ "Content-Type": "application/json" }},
          body: JSON.stringify({{ download_url: pendingDownloadUrl }}),
        }});
        const d = await r.json();
        setTip(d.message || d.detail || "更新请求已处理");
        if (!d.ok) {{
          btn.disabled = false;
          btn.textContent = "重试更新";
        }}
      }} catch (e) {{
        setTip("下载更新出错：" + e.message);
        btn.disabled = false;
      }}
    }}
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
        "lan_ip": get_lan_ip(),
        "all_ips": get_all_lan_ips(),
        "port": SERVER_PORT,
        "clients": len(connected_clients),
        "danmaku_available": danmaku_engine.available,
        "pin_required": bool(SERVER_PIN),
        "frozen": is_frozen(),
    }


@app.post("/api/local/firewall", dependencies=[Depends(require_local)])
async def api_allow_firewall() -> dict[str, Any]:
    ok, msg = firewall.request_firewall_allow(SERVER_PORT)
    return {"ok": ok, "message": msg}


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


@app.get("/api/config", dependencies=[Depends(verify_pin)])
async def get_config() -> dict[str, Any]:
    cfg = load_deck_config()
    return {
        "version": updater.APP_VERSION,
        "hostname": HOSTNAME,
        "active_window": win_control.get_active_window_title(),
        "danmaku_available": danmaku_engine.available,
        "categories": cfg.get("categories", []),
    }


@app.post("/api/action", dependencies=[Depends(verify_pin)])
async def run_action(req: ActionRequest) -> dict[str, Any]:
    quick_map = {
        "volume_up": ("volume_up", "音量 +"),
        "volume_down": ("volume_down", "音量 -"),
        "volume_mute": ("volume_mute", "静音切换"),
        "play_pause": ("media_play_pause", "播放 / 暂停"),
        "next": ("media_next", "下一首"),
        "prev": ("media_prev", "上一首"),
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


@app.post("/api/scroll", dependencies=[Depends(verify_pin)])
async def api_scroll(req: ScrollRequest) -> dict[str, Any]:
    win_control.mouse_scroll(req.delta)
    return {"ok": True}


@app.get("/api/clipboard", dependencies=[Depends(verify_pin)])
async def read_clipboard() -> dict[str, Any]:
    text = win_control.get_clipboard()
    return {"ok": True, "text": text}


@app.post("/api/clipboard", dependencies=[Depends(verify_pin)])
async def write_clipboard(payload: ClipboardPayload) -> dict[str, Any]:
    win_control.set_clipboard(payload.text)
    return {"ok": True, "message": "已写入电脑剪贴板"}


@app.post("/api/type", dependencies=[Depends(verify_pin)])
async def remote_type(payload: TypeTextPayload) -> dict[str, Any]:
    win_control.type_text(payload.text, press_enter=payload.press_enter)
    return {"ok": True, "message": "已发送到电脑光标处"}


@app.post("/api/danmaku", dependencies=[Depends(verify_pin)])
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


@app.get("/api/files", dependencies=[Depends(verify_pin)])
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


@app.post("/api/upload", dependencies=[Depends(verify_pin)])
async def upload_file(file: UploadFile = File(...)) -> dict[str, Any]:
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


@app.get("/api/files/{filename}", dependencies=[Depends(verify_pin)])
async def download_file(filename: str) -> Response:
    safe_name = Path(filename).name
    target = (UPLOAD_DIR / safe_name).resolve()
    if target.parent != UPLOAD_DIR.resolve() or not target.is_file():
        raise HTTPException(status_code=404, detail="文件不存在")
    return FileResponse(target, filename=safe_name)


@app.post("/api/open-uploads", dependencies=[Depends(verify_pin)])
async def open_uploads_folder() -> dict[str, Any]:
    win_control.open_folder(str(UPLOAD_DIR))
    return {"ok": True, "message": "已在电脑上打开上传文件夹"}


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket, pin: str | None = Query(default=None)) -> None:
    if SERVER_PIN and pin != SERVER_PIN:
        await ws.close(code=4001, reason="Invalid PIN")
        return

    await ws.accept()
    connected_clients.add(ws)

    async def push_window_title() -> None:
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
