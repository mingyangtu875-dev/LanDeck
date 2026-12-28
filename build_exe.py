"""
LanDeck 单文件 .exe 一键打包脚本 (PyInstaller)
生成产物：dist/LanDeck-v{APP_VERSION}.exe（双击即可后台挂起系统托盘运行，无需安装 Python）
同时使用 Pillow 自动导出 PWA 图标（180 / 192 / 512 PNG）打入 web/ 目录。
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ASSETS_DIR = ROOT / "assets"
WEB_DIR = ROOT / "web"
ICO_PATH = ASSETS_DIR / "landeck.ico"


def main() -> None:
    sys.path.insert(0, str(ROOT))
    from server.tray import export_pwa_icons, save_ico
    from server.updater import APP_VERSION

    exe_name = f"LanDeck-v{APP_VERSION}"
    print("[1/3] 正在生成深石墨精密触控多尺寸 .ico 图标 ->", ICO_PATH)
    save_ico(ICO_PATH)

    print("[2/3] 正在使用 Pillow 导出 PWA PNG 图标 (180 / 192 / 512) ->", WEB_DIR)
    for icon_path in export_pwa_icons(WEB_DIR):
        print("      +", icon_path.name)

    # PyInstaller 路径分隔符：Windows 用分号 ';'，类 Unix 用冒号 ':'
    sep = ";" if sys.platform == "win32" else ":"
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",          # 打包为单文件绿色 .exe
        "--noconsole",        # 隐藏黑色命令行窗口，通过系统托盘运行
        "--name",
        exe_name,
        "--icon",
        str(ICO_PATH),
        "--add-data",
        f"{WEB_DIR}{sep}web",
        "--add-data",
        f"{ROOT / 'server' / 'config.json'}{sep}server",
        # Uvicorn 动态按字符串加载协议/事件循环实现，需显式声明 hidden-import 防止打包遗漏
        "--hidden-import",
        "uvicorn.logging",
        "--hidden-import",
        "uvicorn.loops",
        "--hidden-import",
        "uvicorn.loops.auto",
        "--hidden-import",
        "uvicorn.protocols",
        "--hidden-import",
        "uvicorn.protocols.http",
        "--hidden-import",
        "uvicorn.protocols.http.auto",
        "--hidden-import",
        "uvicorn.protocols.http.h11_impl",
        "--hidden-import",
        "uvicorn.protocols.websockets",
        "--hidden-import",
        "uvicorn.protocols.websockets.auto",
        "--hidden-import",
        "uvicorn.protocols.websockets.websockets_impl",
        "--hidden-import",
        "uvicorn.lifespan",
        "--hidden-import",
        "uvicorn.lifespan.on",
        "--hidden-import",
        "pystray._win32",
        "--hidden-import",
        "psutil",
        "--hidden-import",
        "pycaw",
        "--hidden-import",
        "pycaw.pycaw",
        "--hidden-import",
        "comtypes",
        "--hidden-import",
        "comtypes.client",
        "--hidden-import",
        "winrt.windows.media.control",
        "--hidden-import",
        "winrt.windows.storage.streams",
        "--hidden-import",
        "winrt.windows.foundation",
        "--hidden-import",
        "winrt.windows.foundation.collections",
        str(ROOT / "run.py"),
    ]

    print(f"[3/3] 正在使用 PyInstaller 打包单文件 {exe_name}.exe ...")
    subprocess.run(cmd, cwd=str(ROOT), check=True)
    exe_path = ROOT / "dist" / f"{exe_name}.exe"
    size_mb = exe_path.stat().st_size / (1024 * 1024)
    print(f"\n打包成功！输出文件：{exe_path} ({size_mb:.2f} MB)")


if __name__ == "__main__":
    main()
