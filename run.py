"""
LanDeck 一键启动入口（支持系统托盘后台常驻 + 无控制台单文件 .exe 运行）
"""

from __future__ import annotations

import argparse
import os
import random
import socket
import sys
import threading
import time
import webbrowser

import qrcode
import uvicorn


def _ensure_utf8_stdout() -> None:
    if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _is_port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def print_terminal_qr(url: str) -> None:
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
    parser = argparse.ArgumentParser(description="LanDeck · 苹果风手机无线控制台")
    parser.add_argument("--host", type=str, default="0.0.0.0", help="绑定监听地址（默认 0.0.0.0）")
    parser.add_argument("--port", type=int, default=8765, help="监听端口（默认 8765）")
    parser.add_argument("--pin", type=str, default=None, help="自定义配对码（默认随机 4 位数字）")
    parser.add_argument("--no-pin", action="store_true", help="关闭配对码验证（仅建议信任的私密网络）")
    parser.add_argument("--no-browser", action="store_true", help="启动时不自动打开配对二维码网页")
    parser.add_argument("--no-danmaku", action="store_true", help="禁用桌面弹幕透明浮窗")
    parser.add_argument("--no-tray", action="store_true", help="禁用系统托盘，以前台命令行模式运行")
    args = parser.parse_args()

    # 若端口已被已运行的 LanDeck 占用，直接拉起配对页，避免重复启动报错
    if _is_port_in_use(args.port):
        if not args.no_browser:
            webbrowser.open(f"http://127.0.0.1:{args.port}/pair")
        if sys.stdout is not None:
            print(f"[LanDeck] 端口 {args.port} 已在运行中，已为你打开配对页。")
        return

    pin = "" if args.no_pin else (args.pin or f"{random.randint(1000, 9999)}")
    os.environ["LANDECK_PIN"] = pin
    os.environ["LANDECK_PORT"] = str(args.port)

    from server import main as server_main

    server_main.SERVER_PIN = pin
    server_main.SERVER_PORT = args.port

    if not args.no_danmaku:
        server_main.danmaku_engine.start()

    ip = server_main.get_lan_ip()
    mobile_url = f"http://{ip}:{args.port}/?pin={pin}" if pin else f"http://{ip}:{args.port}/"
    pair_url = f"http://127.0.0.1:{args.port}/pair"

    if sys.stdout is not None:
        print("=" * 56)
        print("  LanDeck v0.2 已启动 · 手机扫码秒连 Windows 电脑")
        print("=" * 56)
        print(f"  局域网地址 : http://{ip}:{args.port}")
        print(f"  安全配对码 : {pin or '未启用'}")
        print(f"  电脑配对页 : {pair_url}")
        print("-" * 56)
        try:
            print_terminal_qr(mobile_url)
        except Exception:
            print(f"  扫码直连链接: {mobile_url}")
        print("-" * 56)
        print("  系统托盘模式：可在右下角托盘右键打开配对页或退出。")
        print("=" * 56)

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

    try:
        from server.tray import LanDeckTray

        tray = LanDeckTray(
            pair_url=pair_url,
            mobile_url=mobile_url,
            lan_addr=f"{ip}:{args.port}",
            port=args.port,
            pin=pin,
            upload_dir=server_main.UPLOAD_DIR,
            config_path=server_main.CONFIG_PATH,
            get_update_cfg=lambda: server_main.load_deck_config().get("update"),
            on_quit=_shutdown,
        )
        tray_ref.append(tray)
        tray.run()
    except KeyboardInterrupt:
        _shutdown()
    finally:
        _shutdown()
        server_thread.join(timeout=3)


if __name__ == "__main__":
    main()
