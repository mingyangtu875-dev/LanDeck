"""
Windows 原生系统控制模块（零第三方 C 扩展依赖，基于 Win32 SendInput / Clipboard API）
- 鼠标相对移动、点击、滚轮（低延迟触控板）
- 键盘快捷键、媒体键、音量控制、一键锁屏、老板键
- Unicode 直接打字（支持手机语音/输入法发送中文到电脑光标处）
- 剪贴板读写（支持中文与 Emoji）
- 获取当前前台活动窗口标题
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import time
import webbrowser
from ctypes import wintypes
from pathlib import Path
from typing import Iterable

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

# Add 0-9 and A-Z
for _c in "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ":
    VK_MAP[_c.lower()] = ord(_c)

if IS_WINDOWS:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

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

    # Configure ctypes signatures for clipboard safety on 64-bit Windows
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

    def _send_inputs(inputs: list[INPUT]) -> None:
        arr = (INPUT * len(inputs))(*inputs)
        user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))

    def move_mouse(dx: int, dy: int) -> None:
        if dx == 0 and dy == 0:
            return
        inp = INPUT(
            type=INPUT_MOUSE,
            mi=MOUSEINPUT(dx=int(dx), dy=int(dy), mouseData=0, dwFlags=MOUSEEVENTF_MOVE, time=0, dwExtraInfo=0),
        )
        _send_inputs([inp])

    def mouse_click(button: str = "left") -> None:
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
        if delta == 0:
            return
        # Win32 mouseData is unsigned DWORD representing signed wheel delta
        wheel_data = ctypes.c_uint32(int(delta)).value
        inp = INPUT(
            type=INPUT_MOUSE,
            mi=MOUSEINPUT(0, 0, wheel_data, MOUSEEVENTF_WHEEL, 0, 0),
        )
        _send_inputs([inp])

    def _key_event(vk: int, key_up: bool = False) -> INPUT:
        flags = KEYEVENTF_KEYUP if key_up else 0
        if vk in EXTENDED_VKS:
            flags |= KEYEVENTF_EXTENDEDKEY
        return INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=vk, wScan=0, dwFlags=flags, time=0, dwExtraInfo=0))

    def tap_key(key_name: str, repeat: int = 1) -> None:
        vk = VK_MAP.get(key_name.lower())
        if vk is None:
            raise ValueError(f"Unsupported key: {key_name}")
        for _ in range(max(1, min(repeat, 20))):
            _send_inputs([_key_event(vk, False), _key_event(vk, True)])

    def press_hotkey(keys: Iterable[str]) -> None:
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
        """通过 KEYEVENTF_UNICODE 直接向当前焦点窗口输入任意字符（含中文/Emoji）。"""
        if not text:
            return
        inputs: list[INPUT] = []
        # Encode as UTF-16LE code units so surrogate pairs (emoji) also work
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

    def get_active_window_title() -> str:
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return ""
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        return buf.value.strip()

else:
    # Non-Windows fallback stubs so the codebase stays importable on Linux/macOS
    def move_mouse(dx: int, dy: int) -> None:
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

    def get_active_window_title() -> str:
        return "Non-Windows Host"


def open_url(url: str) -> None:
    if not (url.startswith("http://") or url.startswith("https://")):
        raise ValueError("仅允许打开 http/https 链接")
    webbrowser.open(url)


def open_folder(path: str) -> None:
    if IS_WINDOWS and os.path.isdir(path):
        os.startfile(path)


# ==========================================================================
# Windows 常用桌面应用智能探测与启动（支持微信 / QQ / Steam 及自定义路径）
# 探测顺序：用户显式路径 -> 注册表安装目录 -> 开始菜单/桌面快捷方式 -> 常见盘符目录 -> URI 协议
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
}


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
    """从 Windows 安装程序注册表直接提取真实 .exe 路径（不依赖快捷方式，100% 无 COM 问题）。"""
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

                            # 1) 尝试 DisplayIcon 里的真实 .exe
                            try:
                                icon_raw, _ = winreg.QueryValueEx(app_k, "DisplayIcon")
                                icon_exe = Path(_clean_reg_exe_path(str(icon_raw)))
                                if icon_exe.is_file() and icon_exe.suffix.lower() == ".exe":
                                    if "uninst" not in icon_exe.stem.lower():
                                        return str(icon_exe)
                            except OSError:
                                pass

                            # 2) 尝试 InstallLocation 拼接候选 exe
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
                    base = Path(str(raw).replace("/", "\\"))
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
    """解析应用可执行文件/快捷方式/URI，优先返回真实 .exe 路径。"""
    if custom_path and Path(custom_path).exists():
        return custom_path, "path"

    profile = APP_PROFILES.get(app_id.lower())
    if not profile:
        return None, "unknown"

    found = (
        _find_from_registry(profile["reg_keys"])
        or _find_from_uninstall_registry(
            profile.get("uninstall_names", []),
            profile.get("exe_candidates", []),
            profile.get("uninstall_exclude"),
        )
        or _find_from_common_dirs(profile["exe_rel_paths"])
        or _find_from_shortcuts(profile["shortcut_keywords"], profile.get("shortcut_exclude"))
    )
    if found:
        return found, "path"
    if profile.get("uri"):
        return profile["uri"], "uri"
    return None, "not_found"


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

    # 1) 真实 .exe：直接独立进程启动（零 COM 依赖，最稳定）
    if mode == "path" and target.lower().endswith(".exe"):
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        subprocess.Popen([target], cwd=str(Path(target).parent), creationflags=flags, close_fds=True)
        return f"正在启动 {display}"

    # 2) .lnk 快捷方式或 URI 协议：交给 explorer.exe 桌面壳进程打开，避免后台线程 COM 报错
    subprocess.Popen(["explorer.exe", target], close_fds=True)
    return f"正在启动 {display}"

