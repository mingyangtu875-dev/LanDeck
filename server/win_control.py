"""
Windows 原生系统控制与本机应用图标提取模块（零第三方 C 扩展依赖，基于 Win32 API + Pillow）
- 鼠标相对移动、点击、滚轮（低延迟触控板）
- 键盘快捷键、媒体键、音量控制、一键锁屏、老板键
- Unicode 直接打字（修复空文本 + Enter 逻辑，支持中文/语音输入）
- 剪贴板读写（支持中文与 Emoji）
- 10 款高频桌面应用智能探测启动（微信 / QQ / WorkBuddy / 飞书 / Steam / 网易云 / QQ音乐 / VS Code / WPS / Edge）
- Win32 SHGetFileInfoW + Pillow 提取本机真实官方透明 PNG 图标并内存缓存
"""

from __future__ import annotations

import ctypes
import io
import os
import subprocess
import sys
import threading
import time
import webbrowser
from ctypes import wintypes
from pathlib import Path
from typing import Iterable

from PIL import Image

if sys.platform == "win32":
    import winreg
else:
    winreg = None  # type: ignore[assignment]

IS_WINDOWS = sys.platform == "win32"

# Virtual-Key Codes
VK_MAP: dict[str, int] = {
    "backspace": 0x08,
    "tab": 0x09,
    "enter": 0x0D,
    "return": 0x0D,
    "shift": 0x10,
    "ctrl": 0x11,
    "alt": 0x12,
    "pause": 0x13,
    "capslock": 0x14,
    "esc": 0x1B,
    "escape": 0x1B,
    "space": 0x20,
    "pageup": 0x21,
    "pagedown": 0x22,
    "end": 0x23,
    "home": 0x24,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
    "printscreen": 0x2C,
    "insert": 0x2D,
    "delete": 0x2E,
    "win": 0x5B,
    "lwin": 0x5B,
    "rwin": 0x5C,
    "f1": 0x70,
    "f2": 0x71,
    "f3": 0x72,
    "f4": 0x73,
    "f5": 0x74,
    "f6": 0x75,
    "f7": 0x76,
    "f8": 0x77,
    "f9": 0x78,
    "f10": 0x79,
    "f11": 0x7A,
    "f12": 0x7B,
    "volume_mute": 0xAD,
    "volume_down": 0xAE,
    "volume_up": 0xAF,
    "media_next": 0xB0,
    "media_prev": 0xB1,
    "media_stop": 0xB2,
    "media_play_pause": 0xB3,
}

for _c in "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ":
    VK_MAP[_c.lower()] = ord(_c)

if IS_WINDOWS:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)

    INPUT_MOUSE = 0
    INPUT_KEYBOARD = 1

    MOUSEEVENTF_MOVE = 0x0001
    MOUSEEVENTF_LEFTDOWN = 0x0002
    MOUSEEVENTF_LEFTUP = 0x0004
    MOUSEEVENTF_RIGHTDOWN = 0x0008
    MOUSEEVENTF_RIGHTUP = 0x0010
    MOUSEEVENTF_MIDDLEDOWN = 0x0020
    MOUSEEVENTF_MIDDLEUP = 0x0040
    MOUSEEVENTF_WHEEL = 0x0800

    KEYEVENTF_EXTENDEDKEY = 0x0001
    KEYEVENTF_KEYUP = 0x0002
    KEYEVENTF_UNICODE = 0x0004

    EXTENDED_VKS = {
        0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28,
        0x2D, 0x2E, 0x5B, 0x5C, 0xAD, 0xAE, 0xAF, 0xB0, 0xB1, 0xB2, 0xB3,
    }

    CF_UNICODETEXT = 13
    GMEM_MOVEABLE = 0x0002

    ULONG_PTR = ctypes.c_ulonglong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_ulong

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG),
            ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [
            ("uMsg", wintypes.DWORD),
            ("wParamL", wintypes.WORD),
            ("wParamH", wintypes.WORD),
        ]

    class _INPUT_UNION(ctypes.Union):
        _fields_ = [
            ("mi", MOUSEINPUT),
            ("ki", KEYBDINPUT),
            ("hi", HARDWAREINPUT),
        ]

    class INPUT(ctypes.Structure):
        _anonymous_ = ("_union",)
        _fields_ = [
            ("type", wintypes.DWORD),
            ("_union", _INPUT_UNION),
        ]

    class ICONINFO(ctypes.Structure):
        _fields_ = [
            ("fIcon", wintypes.BOOL),
            ("xHotspot", wintypes.DWORD),
            ("yHotspot", wintypes.DWORD),
            ("hbmMask", wintypes.HBITMAP),
            ("hbmColor", wintypes.HBITMAP),
        ]

    class BITMAP(ctypes.Structure):
        _fields_ = [
            ("bmType", wintypes.LONG),
            ("bmWidth", wintypes.LONG),
            ("bmHeight", wintypes.LONG),
            ("bmWidthBytes", wintypes.LONG),
            ("bmPlanes", wintypes.WORD),
            ("bmBitsPixel", wintypes.WORD),
            ("bmBits", wintypes.LPVOID),
        ]

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD),
            ("biWidth", wintypes.LONG),
            ("biHeight", wintypes.LONG),
            ("biPlanes", wintypes.WORD),
            ("biBitCount", wintypes.WORD),
            ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD),
            ("biXPelsPerMeter", wintypes.LONG),
            ("biYPelsPerMeter", wintypes.LONG),
            ("biClrUsed", wintypes.DWORD),
            ("biClrImportant", wintypes.DWORD),
        ]

    class SHFILEINFOW(ctypes.Structure):
        _fields_ = [
            ("hIcon", wintypes.HICON),
            ("iIcon", ctypes.c_int),
            ("dwAttributes", wintypes.DWORD),
            ("szDisplayName", wintypes.WCHAR * 260),
            ("szTypeName", wintypes.WCHAR * 80),
        ]

    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = wintypes.LPVOID
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalUnlock.restype = wintypes.BOOL
    kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalFree.restype = wintypes.HGLOBAL

    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = wintypes.BOOL
    user32.EmptyClipboard.argtypes = []
    user32.EmptyClipboard.restype = wintypes.BOOL
    user32.GetClipboardData.argtypes = [wintypes.UINT]
    user32.GetClipboardData.restype = wintypes.HANDLE
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    user32.SetClipboardData.restype = wintypes.HANDLE
    user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
    user32.SendInput.restype = wintypes.UINT
    user32.GetIconInfo.argtypes = [wintypes.HICON, ctypes.POINTER(ICONINFO)]
    user32.GetIconInfo.restype = wintypes.BOOL
    user32.DestroyIcon.argtypes = [wintypes.HICON]
    user32.DestroyIcon.restype = wintypes.BOOL
    user32.GetDC.argtypes = [wintypes.HWND]
    user32.GetDC.restype = wintypes.HDC
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    user32.ReleaseDC.restype = ctypes.c_int

    gdi32.GetObjectW.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID]
    gdi32.GetObjectW.restype = ctypes.c_int
    gdi32.DeleteObject.argtypes = [wintypes.HANDLE]
    gdi32.DeleteObject.restype = wintypes.BOOL
    gdi32.GetDIBits.argtypes = [
        wintypes.HDC,
        wintypes.HBITMAP,
        wintypes.UINT,
        wintypes.UINT,
        wintypes.LPVOID,
        ctypes.POINTER(BITMAPINFOHEADER),
        wintypes.UINT,
    ]
    gdi32.GetDIBits.restype = ctypes.c_int

    shell32.SHGetFileInfoW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        ctypes.POINTER(SHFILEINFOW),
        wintypes.UINT,
        wintypes.UINT,
    ]
    shell32.SHGetFileInfoW.restype = ULONG_PTR

    def _send_inputs(inputs: list[INPUT]) -> None:
        """批量将 Win32 INPUT 事件数组原子注入系统输入队列。"""
        arr = (INPUT * len(inputs))(*inputs)
        user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))

    def move_mouse(dx: int, dy: int) -> None:
        """相对位移移动鼠标指针（不指定 MOUSEEVENTF_ABSOLUTE，原生兼容多显示器与 DPI 缩放）。"""
        if dx == 0 and dy == 0:
            return
        inp = INPUT(
            type=INPUT_MOUSE,
            mi=MOUSEINPUT(dx=int(dx), dy=int(dy), mouseData=0, dwFlags=MOUSEEVENTF_MOVE, time=0, dwExtraInfo=0),
        )
        _send_inputs([inp])

    def mouse_down(button: str = "left") -> None:
        """按下指定鼠标按键并保持（用于拖窗口、拖进度条、框选文字）。"""
        flag_map = {
            "left": MOUSEEVENTF_LEFTDOWN,
            "right": MOUSEEVENTF_RIGHTDOWN,
            "middle": MOUSEEVENTF_MIDDLEDOWN,
        }
        down_flag = flag_map.get(button, MOUSEEVENTF_LEFTDOWN)
        _send_inputs([INPUT(type=INPUT_MOUSE, mi=MOUSEINPUT(0, 0, 0, down_flag, 0, 0))])

    def mouse_up(button: str = "left") -> None:
        """释放指定鼠标按键（WebSocket 断开或异常退出时后端自动兜底调用，防止左键卡死）。"""
        flag_map = {
            "left": MOUSEEVENTF_LEFTUP,
            "right": MOUSEEVENTF_RIGHTUP,
            "middle": MOUSEEVENTF_MIDDLEUP,
        }
        up_flag = flag_map.get(button, MOUSEEVENTF_LEFTUP)
        _send_inputs([INPUT(type=INPUT_MOUSE, mi=MOUSEINPUT(0, 0, 0, up_flag, 0, 0))])

    def mouse_click(button: str = "left") -> None:
        """模拟一次完整的鼠标按下+抬起（支持 left / right / middle）。"""
        flag_map = {
            "left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
            "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
            "middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
        }
        down_flag, up_flag = flag_map.get(button, flag_map["left"])
        _send_inputs([
            INPUT(type=INPUT_MOUSE, mi=MOUSEINPUT(0, 0, 0, down_flag, 0, 0)),
            INPUT(type=INPUT_MOUSE, mi=MOUSEINPUT(0, 0, 0, up_flag, 0, 0)),
        ])

    def mouse_scroll(delta: int) -> None:
        """模拟垂直滚轮（标准一格为 ±120，正数向上滚、负数向下滚；需转无符号 DWORD 传入 Win32）。"""
        if delta == 0:
            return
        wheel_data = ctypes.c_uint32(int(delta)).value
        inp = INPUT(
            type=INPUT_MOUSE,
            mi=MOUSEINPUT(0, 0, wheel_data, MOUSEEVENTF_WHEEL, 0, 0),
        )
        _send_inputs([inp])

    def _key_event(vk: int, key_up: bool = False) -> INPUT:
        """构造单个虚拟键事件，对方向键/Win 键/媒体键自动附加 KEYEVENTF_EXTENDEDKEY。"""
        flags = KEYEVENTF_KEYUP if key_up else 0
        if vk in EXTENDED_VKS:
            flags |= KEYEVENTF_EXTENDEDKEY
        return INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=vk, wScan=0, dwFlags=flags, time=0, dwExtraInfo=0))

    def tap_key(key_name: str, repeat: int = 1) -> None:
        """点按指定按键（单次调用最多连发 20 次以防滥用）。"""
        vk = VK_MAP.get(key_name.lower())
        if vk is None:
            raise ValueError(f"Unsupported key: {key_name}")
        for _ in range(max(1, min(repeat, 20))):
            _send_inputs([_key_event(vk, False), _key_event(vk, True)])

    def press_hotkey(keys: Iterable[str]) -> None:
        """按顺序同时按下组合键、短暂停留 30ms 后逆序释放（确保系统/应用可靠识别修饰键）。"""
        vks = []
        for k in keys:
            vk = VK_MAP.get(k.lower())
            if vk is None:
                raise ValueError(f"Unsupported key in hotkey: {k}")
            vks.append(vk)
        if not vks:
            return
        downs = [_key_event(vk, False) for vk in vks]
        ups = [_key_event(vk, True) for vk in reversed(vks)]
        _send_inputs(downs)
        time.sleep(0.03)
        _send_inputs(ups)

    def type_text(text: str, press_enter: bool = False) -> None:
        """通过 KEYEVENTF_UNICODE 直接向当前焦点窗口输入任意字符（修复空文本 + Enter）。"""
        if text:
            inputs: list[INPUT] = []
            raw = text.encode("utf-16-le")
            for i in range(0, len(raw), 2):
                code_unit = int.from_bytes(raw[i : i + 2], "little")
                inputs.append(
                    INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(0, code_unit, KEYEVENTF_UNICODE, 0, 0))
                )
                inputs.append(
                    INPUT(
                        type=INPUT_KEYBOARD,
                        ki=KEYBDINPUT(0, code_unit, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, 0),
                    )
                )
            if inputs:
                _send_inputs(inputs)
        if press_enter:
            tap_key("enter")

    def boss_key() -> None:
        """防查寝/老板键：立刻静音 + 切回桌面（Win + D）。"""
        tap_key("volume_mute")
        time.sleep(0.04)
        press_hotkey(["win", "d"])

    def lock_screen() -> None:
        user32.LockWorkStation()

    def get_clipboard() -> str:
        """读取 Windows 系统 Unicode 文本剪贴板（最多重试 5 次，规避剪贴板被其他软件短暂占用的竞态）。"""
        for _ in range(5):
            if user32.OpenClipboard(None):
                break
            time.sleep(0.02)
        else:
            return ""
        try:
            handle = user32.GetClipboardData(CF_UNICODETEXT)
            if not handle:
                return ""
            ptr = kernel32.GlobalLock(handle)
            if not ptr:
                return ""
            try:
                return ctypes.wstring_at(ptr)
            finally:
                kernel32.GlobalUnlock(handle)
        finally:
            user32.CloseClipboard()

    def set_clipboard(text: str) -> None:
        """写入 UTF-16LE 文本到系统剪贴板；SetClipboardData 成功后内存所有权交由系统管理，勿重复释放。"""
        data = (text + "\x00").encode("utf-16-le")
        for _ in range(5):
            if user32.OpenClipboard(None):
                break
            time.sleep(0.02)
        else:
            raise RuntimeError("无法打开系统剪贴板（可能正被其他程序占用）")
        try:
            user32.EmptyClipboard()
            h_mem = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
            if not h_mem:
                raise MemoryError("GlobalAlloc failed")
            ptr = kernel32.GlobalLock(h_mem)
            if not ptr:
                kernel32.GlobalFree(h_mem)
                raise RuntimeError("GlobalLock failed")
            try:
                ctypes.memmove(ptr, data, len(data))
            finally:
                kernel32.GlobalUnlock(h_mem)
            if not user32.SetClipboardData(CF_UNICODETEXT, h_mem):
                kernel32.GlobalFree(h_mem)
                raise RuntimeError("SetClipboardData failed")
        finally:
            user32.CloseClipboard()

    def get_active_window_info() -> tuple[str, int]:
        """获取当前前台窗口标题与所属进程 PID（用于灵动岛精准识别应用场景）。"""
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return "", 0
        pid = wintypes.DWORD(0)
        try:
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        except Exception:
            pass
        length = user32.GetWindowTextLengthW(hwnd)
        title = ""
        if length > 0:
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value.strip()
        return title, int(pid.value)

    def get_active_window_title() -> str:
        return get_active_window_info()[0]

    def prompt_device_approval(
        device_name: str,
        client_ip: str,
        *,
        role: str = "owner",
        timeout_ms: int = 30000,
    ) -> bool:
        """弹出置顶 Windows 原生确认框让用户审批新设备连接，超时 30 秒自动拒绝关闭。"""
        role_label = "访客（仅弹幕与快传）" if role == "guest" else "主人（完全控制）"
        text = (
            f'设备 "{device_name}" ({client_ip}) 申请连接到你的电脑。\n'
            f"申请权限：{role_label}\n\n"
            "是否允许？（30 秒内未确认将自动拒绝）"
        )
        caption = "LanDeck · 新设备连接确认"
        # MB_YESNO (0x04) | MB_ICONQUESTION (0x20) | MB_SETFOREGROUND (0x10000) | MB_TOPMOST (0x40000)
        flags = 0x04 | 0x20 | 0x10000 | 0x40000
        try:
            msgbox_timeout = user32.MessageBoxTimeoutW
            msgbox_timeout.argtypes = [
                wintypes.HWND,
                wintypes.LPCWSTR,
                wintypes.LPCWSTR,
                wintypes.UINT,
                wintypes.WORD,
                wintypes.DWORD,
            ]
            msgbox_timeout.restype = ctypes.c_int
            rc = msgbox_timeout(0, text, caption, flags, 0, int(timeout_ms))
            return rc == 6  # IDYES = 6; IDNO = 7; IDTIMEOUT = 32000
        except Exception:
            rc = user32.MessageBoxW(0, text, caption, flags)
            return rc == 6

    def _extract_file_icon_png(file_path: str, out_size: int = 48) -> bytes | None:
        """从 Windows .exe / .lnk 文件中通过 SHGetFileInfoW + GetDIBits 提取透明 PNG 图标。"""
        shfi = SHFILEINFOW()
        SHGFI_ICON = 0x000000100
        SHGFI_LARGEICON = 0x000000000
        res = shell32.SHGetFileInfoW(
            file_path,
            0,
            ctypes.byref(shfi),
            ctypes.sizeof(shfi),
            SHGFI_ICON | SHGFI_LARGEICON,
        )
        if not res or not shfi.hIcon:
            return None

        hicon = shfi.hIcon
        info = ICONINFO()
        try:
            if not user32.GetIconInfo(hicon, ctypes.byref(info)):
                return None
            if not info.hbmColor:
                return None

            bm = BITMAP()
            if not gdi32.GetObjectW(info.hbmColor, ctypes.sizeof(bm), ctypes.byref(bm)):
                return None
            width, height = int(bm.bmWidth), int(bm.bmHeight)
            if width <= 0 or height <= 0:
                return None

            hdc = user32.GetDC(None)
            try:
                bmi = BITMAPINFOHEADER()
                bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
                bmi.biWidth = width
                bmi.biHeight = -height  # top-down DIB
                bmi.biPlanes = 1
                bmi.biBitCount = 32
                bmi.biCompression = 0  # BI_RGB

                color_buf = ctypes.create_string_buffer(width * height * 4)
                if not gdi32.GetDIBits(hdc, info.hbmColor, 0, height, color_buf, ctypes.byref(bmi), 0):
                    return None

                raw_bgra = bytearray(color_buf.raw)
                # 若整张图标 alpha 全为 0（传统无 alpha 位图），回退用 hbmMask 还原透明度
                has_alpha = any(raw_bgra[i] != 0 for i in range(3, len(raw_bgra), 4))
                if not has_alpha and info.hbmMask:
                    mask_buf = ctypes.create_string_buffer(width * height * 4)
                    if gdi32.GetDIBits(hdc, info.hbmMask, 0, height, mask_buf, ctypes.byref(bmi), 0):
                        m_raw = mask_buf.raw
                        for idx in range(0, len(raw_bgra), 4):
                            raw_bgra[idx + 3] = 0 if m_raw[idx] > 127 else 255
                elif not has_alpha:
                    for idx in range(3, len(raw_bgra), 4):
                        raw_bgra[idx] = 255

                img = Image.frombytes("RGBA", (width, height), bytes(raw_bgra), "raw", "BGRA")
                if (width, height) != (out_size, out_size):
                    img = img.resize((out_size, out_size), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                img.save(buf, format="PNG", optimize=True)
                return buf.getvalue()
            finally:
                if hdc:
                    user32.ReleaseDC(None, hdc)
        finally:
            # 严格释放 Win32 GDI 位图与图标句柄，防止长期运行发生 GDI 句柄泄漏
            if info.hbmColor:
                gdi32.DeleteObject(info.hbmColor)
            if info.hbmMask:
                gdi32.DeleteObject(info.hbmMask)
            user32.DestroyIcon(hicon)

else:
    def move_mouse(dx: int, dy: int) -> None:
        pass

    def mouse_down(button: str = "left") -> None:
        pass

    def mouse_up(button: str = "left") -> None:
        pass

    def mouse_click(button: str = "left") -> None:
        pass

    def mouse_scroll(delta: int) -> None:
        pass

    def tap_key(key_name: str, repeat: int = 1) -> None:
        pass

    def press_hotkey(keys: Iterable[str]) -> None:
        pass

    def type_text(text: str, press_enter: bool = False) -> None:
        pass

    def boss_key() -> None:
        pass

    def lock_screen() -> None:
        pass

    def get_clipboard() -> str:
        return ""

    def set_clipboard(text: str) -> None:
        pass

    def get_active_window_info() -> tuple[str, int]:
        return "Non-Windows Host", 0

    def get_active_window_title() -> str:
        return "Non-Windows Host"

    def prompt_device_approval(
        device_name: str,
        client_ip: str,
        *,
        role: str = "owner",
        timeout_ms: int = 30000,
    ) -> bool:
        return True

    def _extract_file_icon_png(file_path: str, out_size: int = 48) -> bytes | None:
        return None


def open_url(url: str) -> None:
    if not (url.startswith("http://") or url.startswith("https://")):
        raise ValueError("仅允许打开 http/https 链接")
    webbrowser.open(url)


def open_folder(path: str, select_file: str | None = None) -> None:
    """打开电脑目录；若指定了有效文件路径则调用 explorer /select 高亮定位该文件。"""
    if not IS_WINDOWS:
        return
    if select_file and os.path.isfile(select_file):
        try:
            subprocess.Popen(["explorer", f"/select,{os.path.normpath(select_file)}"])
            return
        except Exception:
            pass
    if os.path.isdir(path):
        os.startfile(path)


# ==========================================================================
# 10 款 Windows 高频桌面应用智能探测与启动 + 本机真实图标缓存
# ==========================================================================

APP_PROFILES: dict[str, dict] = {
    "wechat": {
        "display": "微信",
        "uninstall_names": ["微信", "wechat", "weixin"],
        "exe_candidates": ["Weixin.exe", "WeChat.exe"],
        "reg_keys": [
            (r"Software\Tencent\Weixin", "InstallPath", ["Weixin.exe"]),
            (r"Software\Tencent\WeChat", "InstallPath", ["WeChat.exe", "Weixin.exe"]),
        ],
        "shortcut_keywords": ["微信", "wechat", "weixin"],
        "exe_rel_paths": [
            r"Tencent\Weixin\Weixin.exe",
            r"Tencent\WeChat\WeChat.exe",
            r"Program Files\Tencent\Weixin\Weixin.exe",
            r"Program Files\Tencent\WeChat\WeChat.exe",
            r"Program Files (x86)\Tencent\WeChat\WeChat.exe",
        ],
        "uri": "weixin://",
    },
    "qq": {
        "display": "QQ",
        "uninstall_names": ["腾讯qq", "qq"],
        "uninstall_exclude": ["音乐", "music", "浏览器", "browser", "影音", "邮箱", "游戏", "拼音", "输入法"],
        "exe_candidates": ["QQ.exe", "QQScLauncher.exe"],
        "reg_keys": [
            (r"Software\Tencent\QQNT", "Install", ["QQ.exe"]),
            (r"Software\Tencent\bugReport\QQ", "InstallDir", [r"Bin\QQScLauncher.exe", "QQ.exe"]),
        ],
        "shortcut_keywords": ["qq"],
        "shortcut_exclude": ["qq音乐", "qqmusic", "qq浏览器", "qqbrowser", "qq影音", "qq邮箱", "qq游戏"],
        "exe_rel_paths": [
            r"Tencent\QQNT\QQ.exe",
            r"Program Files\Tencent\QQNT\QQ.exe",
            r"Program Files (x86)\Tencent\QQ\Bin\QQScLauncher.exe",
            r"Program Files (x86)\Tencent\QQ\Bin\QQ.exe",
        ],
        "uri": None,
    },
    "workbuddy": {
        "display": "WorkBuddy",
        "uninstall_names": ["workbuddy"],
        "exe_candidates": ["WorkBuddy.exe", "workbuddy.exe"],
        "reg_keys": [],
        "shortcut_keywords": ["workbuddy"],
        "local_rel_paths": [
            r"Programs\WorkBuddy\WorkBuddy.exe",
            r"WorkBuddy\WorkBuddy.exe",
        ],
        "exe_rel_paths": [
            r"WorkBuddy\WorkBuddy.exe",
            r"Program Files\WorkBuddy\WorkBuddy.exe",
            r"Program Files (x86)\WorkBuddy\WorkBuddy.exe",
        ],
        "uri": None,
    },
    "feishu": {
        "display": "飞书",
        "uninstall_names": ["飞书", "feishu", "lark"],
        "exe_candidates": ["Feishu.exe", "Lark.exe"],
        "reg_keys": [],
        "shortcut_keywords": ["飞书", "feishu", "lark"],
        "local_rel_paths": [
            r"Feishu\Feishu.exe",
            r"Programs\Feishu\Feishu.exe",
            r"Lark\Lark.exe",
        ],
        "exe_rel_paths": [
            r"Feishu\Feishu.exe",
            r"Program Files\Feishu\Feishu.exe",
            r"Program Files (x86)\Feishu\Feishu.exe",
        ],
        "uri": "feishu://",
    },
    "steam": {
        "display": "Steam",
        "uninstall_names": ["steam"],
        "uninstall_exclude": ["steam++", "watt", "steamvr"],
        "exe_candidates": ["steam.exe"],
        "reg_keys": [
            (r"Software\Valve\Steam", "SteamExe", [""]),
            (r"Software\Valve\Steam", "SteamPath", ["steam.exe"]),
        ],
        "shortcut_keywords": ["steam"],
        "shortcut_exclude": ["steam++", "watt"],
        "exe_rel_paths": [
            r"Steam\steam.exe",
            r"Program Files (x86)\Steam\steam.exe",
            r"Program Files\Steam\steam.exe",
        ],
        "uri": "steam://open/main",
    },
    "cloudmusic": {
        "display": "网易云音乐",
        "uninstall_names": ["网易云音乐", "cloudmusic", "netease"],
        "exe_candidates": ["cloudmusic.exe"],
        "reg_keys": [],
        "shortcut_keywords": ["网易云音乐", "cloudmusic"],
        "exe_rel_paths": [
            r"NetEase\CloudMusic\cloudmusic.exe",
            r"CloudMusic\cloudmusic.exe",
            r"Program Files (x86)\Netease\CloudMusic\cloudmusic.exe",
            r"Program Files\Netease\CloudMusic\cloudmusic.exe",
        ],
        "uri": "orpheus://",
    },
    "qqmusic": {
        "display": "QQ 音乐",
        "uninstall_names": ["qq音乐", "qqmusic"],
        "exe_candidates": ["QQMusic.exe"],
        "reg_keys": [],
        "shortcut_keywords": ["qq音乐", "qqmusic"],
        "exe_rel_paths": [
            r"Tencent\QQMusic\QQMusic.exe",
            r"QQMusic\QQMusic.exe",
            r"Program Files (x86)\Tencent\QQMusic\QQMusic.exe",
            r"Program Files\Tencent\QQMusic\QQMusic.exe",
        ],
        "uri": None,
    },
    "vscode": {
        "display": "VS Code",
        "uninstall_names": ["visual studio code"],
        "exe_candidates": ["Code.exe"],
        "reg_keys": [],
        "shortcut_keywords": ["visual studio code", "vs code", "vscode"],
        "local_rel_paths": [
            r"Programs\Microsoft VS Code\Code.exe",
        ],
        "exe_rel_paths": [
            r"Microsoft VS Code\Code.exe",
            r"Program Files\Microsoft VS Code\Code.exe",
        ],
        "uri": None,
    },
    "wps": {
        "display": "WPS Office",
        "uninstall_names": ["wps office", "wps"],
        "exe_candidates": ["ksolaunch.exe", "wps.exe"],
        "reg_keys": [],
        "shortcut_keywords": ["wps office", "wps"],
        "local_rel_paths": [
            r"Kingsoft\WPS Office\ksolaunch.exe",
            r"Kingsoft\WPS Office\office6\wps.exe",
        ],
        "exe_rel_paths": [
            r"Kingsoft\WPS Office\ksolaunch.exe",
            r"Program Files\Kingsoft\WPS Office\ksolaunch.exe",
            r"Program Files (x86)\Kingsoft\WPS Office\ksolaunch.exe",
        ],
        "uri": None,
    },
    "edge": {
        "display": "Edge 浏览器",
        "uninstall_names": ["microsoft edge"],
        "uninstall_exclude": ["webview", "update"],
        "exe_candidates": ["msedge.exe"],
        "reg_keys": [
            (r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe", "", [""]),
        ],
        "shortcut_keywords": ["microsoft edge", "edge"],
        "exe_rel_paths": [
            r"Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"Program Files\Microsoft\Edge\Application\msedge.exe",
        ],
        "uri": None,
    },
}

_ICON_CACHE_LOCK = threading.Lock()
_ICON_CACHE: dict[str, bytes | None] = {}


def _clean_reg_exe_path(raw: str) -> str:
    s = raw.strip().strip('"')
    if "," in s:
        s = s.split(",", 1)[0].strip().strip('"')
    return s


def _find_from_uninstall_registry(
    names: list[str],
    exe_candidates: list[str],
    excludes: list[str] | None = None,
) -> str | None:
    if not IS_WINDOWS or winreg is None:
        return None
    excludes_l = [e.lower() for e in (excludes or [])]
    names_l = [n.lower() for n in names]
    uninstall_paths = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    for hive, base_key in uninstall_paths:
        try:
            with winreg.OpenKey(hive, base_key) as root_k:
                sub_count = winreg.QueryInfoKey(root_k)[0]
                for idx in range(sub_count):
                    try:
                        sub_name = winreg.EnumKey(root_k, idx)
                        with winreg.OpenKey(root_k, sub_name) as app_k:
                            try:
                                disp, _ = winreg.QueryValueEx(app_k, "DisplayName")
                            except OSError:
                                continue
                            disp_l = str(disp).lower().strip()
                            if any(ex in disp_l for ex in excludes_l):
                                continue
                            if not any(n == disp_l or n in disp_l for n in names_l):
                                continue

                            try:
                                icon_raw, _ = winreg.QueryValueEx(app_k, "DisplayIcon")
                                icon_exe = Path(_clean_reg_exe_path(str(icon_raw)))
                                if icon_exe.is_file() and icon_exe.suffix.lower() == ".exe":
                                    if "uninst" not in icon_exe.stem.lower():
                                        return str(icon_exe)
                            except OSError:
                                pass

                            try:
                                loc_raw, _ = winreg.QueryValueEx(app_k, "InstallLocation")
                                loc = Path(str(loc_raw).strip().strip('"'))
                                if loc.is_dir():
                                    for exe_name in exe_candidates:
                                        cand = loc / exe_name
                                        if cand.is_file():
                                            return str(cand)
                            except OSError:
                                pass
                    except OSError:
                        continue
        except OSError:
            continue
    return None


def _find_from_registry(reg_keys: list[tuple[str, str, list[str]]]) -> str | None:
    if not IS_WINDOWS or winreg is None:
        return None
    hives = [winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE]
    for hive in hives:
        for subkey, value_name, exe_names in reg_keys:
            try:
                with winreg.OpenKey(hive, subkey) as k:
                    raw, _ = winreg.QueryValueEx(k, value_name)
                    if not raw:
                        continue
                    base = Path(str(raw).replace("/", "\\").strip('"'))
                    if base.is_file():
                        return str(base)
                    for name in exe_names:
                        cand = base / name if name else base
                        if cand.is_file():
                            return str(cand)
            except OSError:
                continue
    return None


GLOBAL_SHORTCUT_EXCLUDES = (
    "卸载", "uninstall", "修复", "repair", "帮助", "help", "更新", "update", "反馈", "安装", "setup",
)


def _find_from_shortcuts(keywords: list[str], excludes: list[str] | None = None) -> str | None:
    if not IS_WINDOWS:
        return None
    excludes_l = [e.lower() for e in (excludes or [])] + list(GLOBAL_SHORTCUT_EXCLUDES)
    keywords_l = [k.lower() for k in keywords]
    roots = [
        Path(os.environ.get("APPDATA", "")) / r"Microsoft\Windows\Start Menu\Programs",
        Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / r"Microsoft\Windows\Start Menu\Programs",
        Path.home() / "Desktop",
        Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "Desktop",
    ]
    fallback_match: str | None = None
    for root in roots:
        if not root.is_dir():
            continue
        try:
            for lnk in root.rglob("*.lnk"):
                stem = lnk.stem.lower().strip()
                if any(ex in stem for ex in excludes_l):
                    continue
                if any(kw == stem for kw in keywords_l):
                    return str(lnk)
                if fallback_match is None and any(kw in stem for kw in keywords_l):
                    fallback_match = str(lnk)
        except OSError:
            continue
    return fallback_match


def _find_from_local_appdata(local_rel_paths: list[str]) -> str | None:
    if not IS_WINDOWS or not local_rel_paths:
        return None
    local_app = os.environ.get("LOCALAPPDATA", "")
    if not local_app:
        return None
    base = Path(local_app)
    for rel in local_rel_paths:
        cand = base / rel
        if cand.is_file():
            return str(cand)
    return None


def _find_from_common_dirs(rel_paths: list[str]) -> str | None:
    if not IS_WINDOWS:
        return None
    for drive in ("C:\\", "D:\\", "E:\\", "F:\\"):
        if not os.path.isdir(drive):
            continue
        for rel in rel_paths:
            cand = Path(drive) / rel
            if cand.is_file():
                return str(cand)
    return None


def resolve_app_target(app_id: str, custom_path: str | None = None) -> tuple[str | None, str]:
    """
    多层探测桌面应用启动目标，返回 (目标路径或 URI, 模式)：
    优先级：用户自定义 path -> 应用专属注册表 -> LocalAppData -> 卸载注册表 -> 常见盘符目录 -> 开始菜单/桌面快捷方式 -> URI 协议
    """
    if custom_path and Path(custom_path).exists():
        return custom_path, "path"

    profile = APP_PROFILES.get(app_id.lower())
    if not profile:
        return None, "unknown"

    found = (
        _find_from_registry(profile.get("reg_keys", []))
        or _find_from_local_appdata(profile.get("local_rel_paths", []))
        or _find_from_uninstall_registry(
            profile.get("uninstall_names", []),
            profile.get("exe_candidates", []),
            profile.get("uninstall_exclude"),
        )
        or _find_from_common_dirs(profile.get("exe_rel_paths", []))
        or _find_from_shortcuts(profile.get("shortcut_keywords", []), profile.get("shortcut_exclude"))
    )
    if found:
        return found, "path"
    if profile.get("uri"):
        return profile["uri"], "uri"
    return None, "not_found"


def extract_app_icon_png(app_id: str, custom_path: str | None = None) -> bytes | None:
    """提取本机已安装应用的真实官方 PNG 图标（内存缓存，纯离线）。"""
    key = f"{app_id.lower()}:{custom_path or ''}"
    with _ICON_CACHE_LOCK:
        if key in _ICON_CACHE:
            return _ICON_CACHE[key]

    target, mode = resolve_app_target(app_id, custom_path=custom_path)
    png_bytes: bytes | None = None
    if target and mode == "path":
        try:
            png_bytes = _extract_file_icon_png(target, out_size=48)
        except Exception:
            png_bytes = None

    with _ICON_CACHE_LOCK:
        _ICON_CACHE[key] = png_bytes
    return png_bytes


def launch_app(app_id: str, custom_path: str | None = None) -> str:
    """安全启动 config.json 中声明的 Windows 桌面应用（兼容无控制台后台线程）。"""
    profile = APP_PROFILES.get(app_id.lower(), {})
    display = profile.get("display", app_id)
    if not IS_WINDOWS:
        return f"非 Windows 环境，已模拟启动 {display}"

    target, mode = resolve_app_target(app_id, custom_path=custom_path)
    if not target:
        raise FileNotFoundError(
            f"未自动找到 {display}，可在 config.json 为该按钮添加 \"path\": \"你的exe路径\""
        )

    if mode == "path" and target.lower().endswith(".exe"):
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        subprocess.Popen([target], cwd=str(Path(target).parent), creationflags=flags, close_fds=True)
        return f"正在启动 {display}"

    subprocess.Popen(["explorer.exe", target], close_fds=True)
    return f"正在启动 {display}"
