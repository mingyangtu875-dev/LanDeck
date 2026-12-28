"""
LanDeck Windows 系统托盘与精密硬件风应用图标生成模块
- 使用 Pillow 4× 超采样绘制深石墨精密触控板图标（同步生成 .ico 与 PWA 180/192/512 PNG）
- 右键托盘菜单：打开配对页、复制链接、开机静默自启、重置配对码（含确认）、防火墙放行、检查更新、打开目录、编辑配置、退出
"""

from __future__ import annotations

import ctypes
import os
import sys
import threading
import webbrowser
from pathlib import Path
from typing import Callable

from PIL import Image, ImageDraw
import pystray

from . import firewall, updater, win_control


def create_app_icon_image(size: int = 256, *, full_bleed: bool = False) -> Image.Image:
    """
    绘制深石墨精密触控板图标（严格对应 v1.1 锁定 512×512 SVG 规范）：
    - 满幅或圆角渐变底：#232429 -> #101114
    - 居中安全区（18% 边距）精密触控板轮廓：#F5F5F7
    - 细线分隔：#F5F5F7 @ 26%
    - 中央精密蓝色状态指示点：#5B9BFF
    """
    ss = max(256, size * 4)
    scale = ss / 512.0

    def sc(v: float) -> float:
        return v * scale

    # 1. 对角深石墨线性渐变（#232429 -> #101114）
    base_grad = Image.new("RGBA", (64, 64), (16, 17, 20, 255))
    px = base_grad.load()
    for y in range(64):
        for x in range(64):
            t = max(0.0, min(1.0, (x * 0.45 + y * 0.55) / 63.0))
            r = int(round(35 + (16 - 35) * t))
            g = int(round(36 + (17 - 36) * t))
            b = int(round(41 + (20 - 41) * t))
            px[x, y] = (r, g, b, 255)
    grad = base_grad.resize((ss, ss), Image.Resampling.BILINEAR)

    if full_bleed:
        canvas = grad
    else:
        canvas = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
        mask = Image.new("L", (ss, ss), 0)
        m_draw = ImageDraw.Draw(mask)
        pad = sc(16)
        m_draw.rounded_rectangle([pad, pad, ss - pad, ss - pad], radius=sc(112), fill=255)
        canvas.paste(grad, (0, 0), mask)
        # 极细外轮廓高光
        border_layer = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
        b_draw = ImageDraw.Draw(border_layer)
        b_draw.rounded_rectangle(
            [pad, pad, ss - pad, ss - pad],
            radius=sc(112),
            outline=(255, 255, 255, 32),
            width=max(2, int(round(sc(4)))),
        )
        canvas = Image.alpha_composite(canvas, border_layer)

    # 2. 矢量精密线条层（支持半透明 alpha 合成）
    overlay = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    # 细线分隔（26% 透明白）
    div_w = max(2, int(round(sc(14))))
    div_col = (245, 245, 247, 66)
    draw.line([(sc(96), sc(292)), (sc(416), sc(292))], fill=div_col, width=div_w)
    draw.line([(sc(256), sc(292)), (sc(256), sc(360))], fill=div_col, width=div_w)

    # 触控板主轮廓（#F5F5F7, stroke-width 18）
    stroke_w = max(3, int(round(sc(18))))
    draw.rounded_rectangle(
        [sc(96), sc(120), sc(416), sc(360)],
        radius=sc(44),
        outline=(245, 245, 247, 255),
        width=stroke_w,
    )

    # 中央精密蓝色状态指示点（#5B9BFF, r=22）
    cx, cy, r_dot = sc(256), sc(206), sc(22)
    draw.ellipse([cx - r_dot, cy - r_dot, cx + r_dot, cy + r_dot], fill=(91, 155, 255, 255))

    composed = Image.alpha_composite(canvas, overlay)
    return composed.resize((size, size), Image.Resampling.LANCZOS)


def save_ico(target_path: Path) -> Path:
    """导出包含 16px–256px 全套分辨率的 Windows .ico 应用图标。"""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    base = create_app_icon_image(256, full_bleed=False)
    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    base.save(target_path, format="ICO", sizes=sizes)
    return target_path


def export_pwa_icons(web_dir: Path) -> list[Path]:
    """用 Pillow 导出 PWA 所需的 180 / 192 / 512 满幅 PNG 图标（含 18% 安全边距）。"""
    web_dir.mkdir(parents=True, exist_ok=True)
    specs = [
        ("apple-touch-icon.png", 180),
        ("icon-192.png", 192),
        ("icon-512.png", 512),
    ]
    written: list[Path] = []
    for filename, sz in specs:
        out_path = web_dir / filename
        img = create_app_icon_image(sz, full_bleed=True).convert("RGB")
        img.save(out_path, format="PNG", optimize=True)
        written.append(out_path)
    return written


class LanDeckTray:
    def __init__(
        self,
        *,
        pair_url: str,
        get_mobile_url: Callable[[], str],
        lan_addr: str,
        port: int,
        get_pin: Callable[[], str],
        upload_dir: Path,
        upload_dir_display: str = "Downloads\\LanDeck",
        config_path: Path,
        get_update_cfg: Callable[[], dict | None],
        get_autostart: Callable[[], bool],
        on_toggle_autostart: Callable[[], tuple[bool, str]],
        on_reset_pin: Callable[[], str],
        on_quit: Callable[[], None],
    ) -> None:
        self.pair_url = pair_url
        self.get_mobile_url = get_mobile_url
        self.lan_addr = lan_addr
        self.port = port
        self.get_pin = get_pin
        self.upload_dir = upload_dir
        self.upload_dir_display = upload_dir_display
        self.config_path = config_path
        self.get_update_cfg = get_update_cfg
        self.get_autostart = get_autostart
        self.on_toggle_autostart = on_toggle_autostart
        self.on_reset_pin = on_reset_pin
        self.on_quit = on_quit
        self._icon: pystray.Icon | None = None

    def notify(self, msg: str, title: str = "LanDeck") -> None:
        """对外暴露的线程安全托盘气泡提醒入口（供收到新文件等事件调用）。"""
        self._notify(msg, title)

    def _notify(self, msg: str, title: str = "LanDeck") -> None:
        if self._icon:
            try:
                self._icon.notify(msg, title)
            except Exception:
                pass

    def _open_pair(self, icon=None, item=None) -> None:
        webbrowser.open(self.pair_url)

    def _copy_link(self, icon=None, item=None) -> None:
        try:
            win_control.set_clipboard(self.get_mobile_url())
            self._notify("已复制手机直连地址到剪贴板")
        except Exception:
            pass

    def _toggle_autostart(self, icon=None, item=None) -> None:
        ok, msg = self.on_toggle_autostart()
        self._notify(msg, "LanDeck 开机自启")
        if self._icon:
            try:
                self._icon.update_menu()
            except Exception:
                pass

    def _reset_pin(self, icon=None, item=None) -> None:
        """在独立线程弹出 Windows 原生二次确认框，避免阻塞系统托盘消息循环。"""
        def _confirm_and_reset() -> None:
            if sys.platform == "win32":
                # MB_YESNO (0x04) | MB_ICONWARNING (0x30) | MB_TOPMOST (0x40000)
                rc = ctypes.windll.user32.MessageBoxW(
                    0,
                    "确定要一键踢出所有设备并重置密钥吗？\n\n"
                    "将立即断开所有在线手机连接、清空全部已信任设备与访客授权，并生成新的 4 位固定配对码。",
                    "LanDeck · 一键全踢并重置密钥",
                    0x04 | 0x30 | 0x40000,
                )
                if rc != 6:  # IDYES = 6
                    return
            new_pin = self.on_reset_pin()
            if self._icon:
                self._icon.title = f"LanDeck v{updater.APP_VERSION} · {self.lan_addr} (PIN: {new_pin or '无'})"
                try:
                    self._icon.update_menu()
                except Exception:
                    pass
            self._notify(f"已踢出全部设备，新配对码为 {new_pin}", "LanDeck 安全提示")

        threading.Thread(target=_confirm_and_reset, daemon=True).start()

    def _allow_firewall(self, icon=None, item=None) -> None:
        ok, msg = firewall.request_firewall_allow(self.port)
        self._notify(msg, "LanDeck 防火墙")

    def _check_update(self, icon=None, item=None) -> None:
        def _worker() -> None:
            res = updater.check_for_update(self.get_update_cfg())
            self._notify(res.get("message", "检查完成"), "LanDeck 在线更新")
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
        """构建动态托盘右键菜单并进入 pystray 主事件循环（须在主线程调用）。"""
        image = create_app_icon_image(64, full_bleed=False)
        # 使用 lambda 动态文本与 checked 回调，保证重置 PIN 或切换自启后菜单即时刷新
        menu = pystray.Menu(
            pystray.MenuItem(f"LanDeck v{updater.APP_VERSION} · {self.lan_addr}", None, enabled=False),
            pystray.MenuItem(lambda item: f"固定配对码：{self.get_pin() or '未启用'}", None, enabled=False),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("打开扫码配对页", self._open_pair, default=True),
            pystray.MenuItem("复制手机直连链接", self._copy_link),
            pystray.MenuItem("开机静默自启", self._toggle_autostart, checked=lambda item: self.get_autostart()),
            pystray.MenuItem("一键踢出所有设备并重置密钥…", self._reset_pin),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("一键放行防火墙（无需关闭防火墙）", self._allow_firewall),
            pystray.MenuItem("检查在线更新", self._check_update),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(f"打开快传目录 ({self.upload_dir_display})", self._open_uploads),
            pystray.MenuItem("编辑按键配置 (config.json)", self._edit_config),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("退出 LanDeck", self._quit),
        )
        cur_pin = self.get_pin()
        self._icon = pystray.Icon(
            "LanDeck",
            image,
            f"LanDeck v{updater.APP_VERSION} · {self.lan_addr} (PIN: {cur_pin or '无'})",
            menu,
        )

        def _setup(ic: pystray.Icon) -> None:
            ic.visible = True
            self._notify(f"服务已在后台运行 · 固定配对码 {self.get_pin() or '未启用'}", "LanDeck 已就绪")

        self._icon.run(setup=_setup)
