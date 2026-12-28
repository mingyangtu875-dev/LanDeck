"""
LanDeck 一键启动入口（支持系统托盘后台常驻 + 无控制台单文件 .exe 运行）
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser

import qrcode
import uvicorn


def _ensure_utf8_stdout() -> None:
    """强制标准输出使用 UTF-8，避免 Windows GBK 控制台打印中文或二维码字符时报错。"""
    if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _is_port_in_use(port: int) -> bool:
    """探测本机回环端口是否已被占用，用于实现单实例保护。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def print_terminal_qr(url: str) -> None:
    """利用 Unicode 半块字符（█ ▀ ▄）将两行二维码像素压缩为一行终端字符输出。"""
    if sys.stdout is None:
        return
    qr = qrcode.QRCode(border=1)
    qr.add_data(url)
    qr.make(fit=True)
    matrix = qr.get_matrix()
    lines = []
    for r in range(0, len(matrix), 2):
        row_top = matrix[r]
        row_bot = matrix[r + 1] if r + 1 < len(matrix) else [False] * len(row_top)
        chars = []
        for top, bot in zip(row_top, row_bot):
            if top and bot:
                chars.append("█")
            elif top and not bot:
                chars.append("▀")
            elif not top and bot:
                chars.append("▄")
            else:
                chars.append(" ")
        lines.append("".join(chars))
    print("\n".join(lines))


def main() -> None:
    _ensure_utf8_stdout()
    parser = argparse.ArgumentParser(description="LanDeck · 精密手机无线控制中心")
    parser.add_argument("--host", type=str, default="0.0.0.0", help="绑定监听地址（默认 0.0.0.0）")
    parser.add_argument("--port", type=int, default=8765, help="监听端口（默认 8765）")
    parser.add_argument("--pin", type=str, default=None, help="临时覆盖配对码（不修改 state.json 中的固定配对码）")
    parser.add_argument("--no-pin", action="store_true", help="关闭配对码验证（仅建议信任的私密网络）")
    parser.add_argument("--no-browser", action="store_true", help="启动时不自动打开配对二维码网页")
    parser.add_argument("--no-danmaku", action="store_true", help="禁用桌面弹幕透明浮窗")
    parser.add_argument("--no-tray", action="store_true", help="禁用系统托盘，以前台命令行模式运行")
    args = parser.parse_args()

    # 若端口已被已运行的 LanDeck 占用：检查版本号，若旧版仍在后台运行则明确弹窗提示
    if _is_port_in_use(args.port):
        from server.updater import APP_VERSION

        running_ver = ""
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(f"http://127.0.0.1:{args.port}/api/health", timeout=1.2) as resp:
                running_ver = str(json.loads(resp.read().decode("utf-8")).get("version") or "")
        except Exception:
            pass

        # 仅在检测到“旧版本占着端口”且非静默启动时弹窗提示，防止双击新版却误看旧版页面
        if running_ver and running_ver != APP_VERSION and sys.platform == "win32" and not args.no_browser:
            ctypes.windll.user32.MessageBoxW(
                0,
                f"检测到旧版 LanDeck v{running_ver} 仍在右下角系统托盘运行并占用端口 {args.port}。\n\n"
                f"请先右键托盘退出旧版，再重新双击启动 LanDeck v{APP_VERSION}。",
                f"LanDeck v{APP_VERSION} · 端口被旧版占用",
                0x30 | 0x40000,
            )
            return

        if not args.no_browser:
            webbrowser.open(f"http://127.0.0.1:{args.port}/pair")
        if sys.stdout is not None:
            print(f"[LanDeck] 端口 {args.port} 已在运行中，已为你打开配对页。")
        return

    os.environ["LANDECK_PORT"] = str(args.port)

    # 延迟导入服务端模块，避免单实例命中提前退出时浪费 FastAPI/Uvicorn 加载时间
    from server import main as server_main
    from server.updater import APP_VERSION

    # 初始化持久化配对码并自动校准开机自启路径
    pin = server_main.init_runtime_state(
        override_pin=args.pin,
        disable_pin=args.no_pin,
        port=args.port,
    )
    os.environ["LANDECK_PIN"] = pin

    # 启动独立线程的透明鼠标穿透桌面弹幕浮窗
    if not args.no_danmaku:
        server_main.danmaku_engine.start()

    ip = server_main.get_lan_ip()
    mdns_host = server_main.MDNS_HOST
    mobile_url = f"http://{mdns_host}:{args.port}/?pin={pin}" if pin else f"http://{mdns_host}:{args.port}/"
    pair_url = f"http://127.0.0.1:{args.port}/pair"

    if sys.stdout is not None:
        print("=" * 58)
        print(f"  LanDeck v{APP_VERSION} 已启动 · 手机扫码一次永久直连 Windows")
        print("=" * 58)
        print(f"  推荐 mDNS : http://{mdns_host}:{args.port}")
        print(f"  局域网 IP : http://{ip}:{args.port}")
        print(f"  固定配对码 : {pin or '未启用'}")
        print(f"  电脑配对页 : {pair_url}")
        print("-" * 58)
        try:
            print_terminal_qr(mobile_url)
        except Exception:
            print(f"  扫码直连链接: {mobile_url}")
        print("-" * 58)
        print("  系统托盘模式：可在右下角托盘右键打开配对页、开关自启或退出。")
        print("=" * 58)

    if not args.no_browser:
        def _open_pair() -> None:
            time.sleep(1.1)
            webbrowser.open(pair_url)

        threading.Thread(target=_open_pair, daemon=True).start()

    # 关键：无控制台模式 (--noconsole) 下 log_config=None 避免 uvicorn isatty() 崩溃
    config = uvicorn.Config(
        server_main.app,
        host=args.host,
        port=args.port,
        log_level="warning",
        log_config=None,
    )
    uv_server = uvicorn.Server(config)

    use_tray = (not args.no_tray) and sys.platform == "win32"
    if not use_tray:
        uv_server.run()
        return

    # 托盘模式：Uvicorn 跑在后台线程，系统托盘占主线程，点击「退出」或「在线更新」时优雅关闭服务
    server_thread = threading.Thread(target=uv_server.run, name="LanDeck-HTTP", daemon=True)
    server_thread.start()

    tray_ref: list = []

    def _shutdown() -> None:
        uv_server.should_exit = True
        if tray_ref:
            tray_ref[0].stop()

    server_main.SHUTDOWN_CALLBACK = _shutdown

    def _get_mobile_url() -> str:
        cur = server_main.SERVER_PIN
        return f"http://{mdns_host}:{args.port}/?pin={cur}" if cur else f"http://{mdns_host}:{args.port}/"

    def _toggle_autostart() -> tuple[bool, str]:
        cur = server_main.state_store.get_autostart()
        return server_main.state_store.set_autostart(not cur)

    try:
        from server.tray import LanDeckTray

        tray = LanDeckTray(
            pair_url=pair_url,
            get_mobile_url=_get_mobile_url,
            lan_addr=f"{mdns_host}:{args.port}",
            port=args.port,
            get_pin=lambda: server_main.SERVER_PIN,
            upload_dir=server_main.UPLOAD_DIR,
            upload_dir_display=server_main.UPLOAD_DIR_DISPLAY,
            config_path=server_main.CONFIG_PATH,
            get_update_cfg=lambda: server_main.load_deck_config().get("update"),
            get_autostart=server_main.state_store.get_autostart,
            on_toggle_autostart=_toggle_autostart,
            on_reset_pin=server_main.revoke_all_and_disconnect,
            on_quit=_shutdown,
        )
        server_main.TRAY_NOTIFY_CALLBACK = tray.notify
        tray_ref.append(tray)
        tray.run()
    except KeyboardInterrupt:
        _shutdown()
    finally:
        _shutdown()
        server_thread.join(timeout=3)


if __name__ == "__main__":
    main()
