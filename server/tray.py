"""
LanDeck Windows 系统托盘与苹果风应用图标生成模块
- 使用 Pillow 矢量绘制高分辨率圆角渐变图标（同时用于系统托盘与 .exe 图标）
- 右键托盘菜单：打开扫码配对页、复制连接链接、打开 uploads 文件夹、编辑配置、优雅退出
"""

from __future__ import annotations

import os
import threading
import webbrowser
from pathlib import Path
from typing import Callable

from PIL import Image, ImageDraw
import pystray

from . import firewall, updater, win_control


def create_app_icon_image(size: int = 256) -> Image.Image:
    """绘制苹果风格蓝紫渐变圆角矩形 + 控制中心磁贴图标。"""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # 1. 绘制平滑蓝紫渐变底板，再套圆角矩形蒙版
    grad = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    g_px = grad.load()
    for y in range(size):
        ty = y / max(1, size - 1)
        for x in range(size):
            tx = x / max(1, size - 1)
            t = 0.55 * tx + 0.45 * ty
            # Apple Blue (#38A3FF) -> (#007AFF) -> Indigo (#5856D6)
            if t < 0.5:
                k = t * 2.0
                r = int(56 + (0 - 56) * k)
                g = int(163 + (122 - 163) * k)
                b = int(255)
            else:
                k = (t - 0.5) * 2.0
                r = int(0 + (88 - 0) * k)
                g = int(122 + (86 - 122) * k)
                b = int(255 + (214 - 255) * k)
            g_px[x, y] = (r, g, b, 255)

    mask = Image.new("L", (size, size), 0)
    m_draw = ImageDraw.Draw(mask)
    pad = max(1, int(size * 0.04))
    radius = int(size * 0.23)
    m_draw.rounded_rectangle([pad, pad, size - pad, size - pad], radius=radius, fill=255)
    img.paste(grad, (0, 0), mask)

    # 2. 绘制极简控制中心磁贴
    def s(ratio: float) -> int:
        return int(round(size * ratio))

    tile_r = max(2, s(0.07))
    # 左上实心磁贴
    draw.rounded_rectangle([s(0.20), s(0.22), s(0.46), s(0.48)], radius=tile_r, fill=(255, 255, 255, 240))
    # 右上半透磁贴
    draw.rounded_rectangle([s(0.54), s(0.22), s(0.80), s(0.48)], radius=tile_r, fill=(255, 255, 255, 95))
    # 底部触控板宽磁贴
    draw.rounded_rectangle([s(0.20), s(0.55), s(0.80), s(0.78)], radius=tile_r, fill=(255, 255, 255, 240))

    # 左上播放三角形
    draw.polygon(
        [(s(0.30), s(0.29)), (s(0.40), s(0.35)), (s(0.30), s(0.41))],
        fill=(0, 122, 255, 255),
    )
    # 右上无线小圆点
    dot_r = max(2, s(0.032))
    cx, cy = s(0.67), s(0.35)
    draw.ellipse([cx - dot_r, cy - dot_r, cx + dot_r, cy + dot_r], fill=(255, 255, 255, 240))
    # 底部指示条
    draw.rounded_rectangle(
        [s(0.38), s(0.64), s(0.62), s(0.69)],
        radius=max(1, s(0.025)),
        fill=(0, 122, 255, 220),
    )
    return img


def save_ico(target_path: Path) -> Path:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    base = create_app_icon_image(256)
    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    base.save(target_path, format="ICO", sizes=sizes)
    return target_path


class LanDeckTray:
    def __init__(
        self,
        *,
        pair_url: str,
        mobile_url: str,
        lan_addr: str,
        port: int,
        pin: str,
        upload_dir: Path,
        config_path: Path,
        get_update_cfg: Callable[[], dict | None],
        on_quit: Callable[[], None],
    ) -> None:
        self.pair_url = pair_url
        self.mobile_url = mobile_url
        self.lan_addr = lan_addr
        self.port = port
        self.pin = pin
        self.upload_dir = upload_dir
        self.config_path = config_path
        self.get_update_cfg = get_update_cfg
        self.on_quit = on_quit
        self._icon: pystray.Icon | None = None

    def _open_pair(self, icon=None, item=None) -> None:
        webbrowser.open(self.pair_url)

    def _copy_link(self, icon=None, item=None) -> None:
        try:
            win_control.set_clipboard(self.mobile_url)
            if self._icon:
                self._icon.notify("已复制手机直连地址到剪贴板", "LanDeck")
        except Exception:
            pass

    def _allow_firewall(self, icon=None, item=None) -> None:
        ok, msg = firewall.request_firewall_allow(self.port)
        if self._icon:
            try:
                self._icon.notify(msg, "LanDeck 防火墙")
            except Exception:
                pass

    def _check_update(self, icon=None, item=None) -> None:
        def _worker() -> None:
            res = updater.check_for_update(self.get_update_cfg())
            if self._icon:
                try:
                    self._icon.notify(res.get("message", "检查完成"), "LanDeck 在线更新")
                except Exception:
                    pass
            if res.get("has_update"):
                webbrowser.open(self.pair_url)

        threading.Thread(target=_worker, daemon=True).start()

    def _open_uploads(self, icon=None, item=None) -> None:
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        win_control.open_folder(str(self.upload_dir))

    def _edit_config(self, icon=None, item=None) -> None:
        try:
            if self.config_path.exists():
                os.startfile(str(self.config_path))
        except Exception:
            pass

    def stop(self) -> None:
        if self._icon:
            try:
                self._icon.stop()
            except Exception:
                pass

    def _quit(self, icon=None, item=None) -> None:
        try:
            self.on_quit()
        finally:
            self.stop()

    def run(self) -> None:
        image = create_app_icon_image(64)
        pin_text = f"配对码：{self.pin}" if self.pin else "配对码：未启用"
        menu = pystray.Menu(
            pystray.MenuItem(f"LanDeck v{updater.APP_VERSION} · {self.lan_addr}", None, enabled=False),
            pystray.MenuItem(pin_text, None, enabled=False),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("打开扫码配对页", self._open_pair, default=True),
            pystray.MenuItem("复制手机直连链接", self._copy_link),
            pystray.MenuItem("一键放行防火墙（无需关闭防火墙）", self._allow_firewall),
            pystray.MenuItem("检查在线更新", self._check_update),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("打开快传目录 (uploads)", self._open_uploads),
            pystray.MenuItem("编辑按键配置 (config.json)", self._edit_config),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("退出 LanDeck", self._quit),
        )
        self._icon = pystray.Icon(
            "LanDeck",
            image,
            f"LanDeck v{updater.APP_VERSION} · {self.lan_addr} (PIN: {self.pin or '无'})",
            menu,
        )

        def _setup(ic: pystray.Icon) -> None:
            ic.visible = True
            try:
                ic.notify(f"服务已在后台运行 · 配对码 {self.pin or '未启用'}", "LanDeck 已就绪")
            except Exception:
                pass

        self._icon.run(setup=_setup)
