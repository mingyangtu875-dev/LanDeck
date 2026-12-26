"""
Windows 透明置顶桌面弹幕引擎（基于标准库 Tkinter + Win32 鼠标穿透）
手机端发送的吐槽/提醒弹幕会像 B 站一样从电脑屏幕右侧平滑飘过，且完全不遮挡鼠标点击。
"""

from __future__ import annotations

import ctypes
import queue
import random
import sys
import threading
from dataclasses import dataclass

try:
    import tkinter as tk
    HAS_TK = True
except Exception:
    HAS_TK = False


@dataclass
class DanmakuItem:
    text: str
    color: str = "#00F5D4"
    size: int = 28


class DesktopDanmakuEngine:
    """独立守护线程运行透明弹幕画布，主服务通过 send() 无阻塞投递弹幕。"""

    # 选用极暗近黑色作为 Windows ColorKey 透明色，避免与纯黑描边阴影 (#111111) 冲突
    TRANSPARENT_KEY = "#010101"

    def __init__(self) -> None:
        # 使用有界队列防止瞬间刷屏占满内存
        self._queue: queue.Queue[DanmakuItem] = queue.Queue(maxsize=50)
        self._started = False
        self._available = HAS_TK and sys.platform == "win32"
        self._thread: threading.Thread | None = None

    @property
    def available(self) -> bool:
        return self._available

    def start(self) -> None:
        """懒启动 Tkinter 弹幕线程（Tk 事件循环必须驻留在创建它的同一线程中）。"""
        if not self._available or self._started:
            return
        self._started = True
        self._thread = threading.Thread(target=self._run_loop, name="LanDeck-Danmaku", daemon=True)
        self._thread.start()

    def send(self, text: str, color: str = "#00F5D4", size: int = 28) -> bool:
        """清洗文本并无阻塞入队；空消息或队列已满时返回 False。"""
        clean = " ".join(text.strip().split())[:60]
        if not clean:
            return False
        if not self._available:
            return False
        if not self._started:
            self.start()
        try:
            self._queue.put_nowait(DanmakuItem(text=clean, color=color, size=max(18, min(size, 48))))
            return True
        except queue.Full:
            return False

    def _make_click_through(self, root: "tk.Tk") -> None:
        """设置 Win32 WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW 实现鼠标穿透且不出现在 Alt+Tab。"""
        try:
            hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
            if not hwnd:
                hwnd = root.winfo_id()
            GWL_EXSTYLE = -20
            WS_EX_LAYERED = 0x00080000
            WS_EX_TRANSPARENT = 0x00000020
            WS_EX_TOOLWINDOW = 0x00000080  # 隐藏任务栏与 Alt+Tab 缩略图
            style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            ctypes.windll.user32.SetWindowLongW(
                hwnd,
                GWL_EXSTYLE,
                style | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW,
            )
        except Exception:
            pass

    def _run_loop(self) -> None:
        """创建顶部 55% 屏高透明覆盖层，并以 ~60 FPS 逐帧驱动所有弹幕自右向左飘过。"""
        try:
            root = tk.Tk()
            root.overrideredirect(True)  # 去除系统标题栏与边框
            root.attributes("-topmost", True)  # 始终置顶覆盖其他应用窗口
            root.attributes("-transparentcolor", self.TRANSPARENT_KEY)
            root.configure(bg=self.TRANSPARENT_KEY)

            screen_w = root.winfo_screenwidth()
            screen_h = root.winfo_screenheight()
            overlay_h = int(screen_h * 0.55)
            root.geometry(f"{screen_w}x{overlay_h}+0+40")

            canvas = tk.Canvas(
                root,
                width=screen_w,
                height=overlay_h,
                bg=self.TRANSPARENT_KEY,
                highlightthickness=0,
            )
            canvas.pack(fill="both", expand=True)

            # 必须先完成窗口句柄初始化再注入 Win32 鼠标穿透样式
            root.update_idletasks()
            self._make_click_through(root)

            active: list[dict] = []
            lanes = max(4, overlay_h // 56)  # 按 56px 轨道高度划分弹幕泳道，减少重叠

            def tick() -> None:
                # 1. 拉取新弹幕
                while True:
                    try:
                        item = self._queue.get_nowait()
                    except queue.Empty:
                        break
                    lane = random.randint(0, lanes - 1)
                    y = 28 + lane * 52
                    font = ("Microsoft YaHei UI", item.size, "bold")
                    # 先画黑色描边阴影，再画彩色正文，在浅色/深色壁纸上都清晰
                    shadow_id = canvas.create_text(
                        screen_w + 12, y + 2, text=item.text, fill="#111111", font=font, anchor="w"
                    )
                    text_id = canvas.create_text(
                        screen_w + 10, y, text=item.text, fill=item.color, font=font, anchor="w"
                    )
                    speed = random.uniform(4.5, 7.2)
                    active.append({"shadow": shadow_id, "text": text_id, "speed": speed})

                # 2. 逐帧向左移动
                if active:
                    still_alive = []
                    for entry in active:
                        canvas.move(entry["shadow"], -entry["speed"], 0)
                        canvas.move(entry["text"], -entry["speed"], 0)
                        bbox = canvas.bbox(entry["text"])
                        if bbox and bbox[2] < -20:
                            canvas.delete(entry["shadow"])
                            canvas.delete(entry["text"])
                        else:
                            still_alive.append(entry)
                    active[:] = still_alive

                root.after(16, tick)  # ~60 FPS

            root.after(16, tick)
            root.mainloop()
        except Exception:
            self._available = False
