"""
LanDeck 独立状态持久化、权限角色、安全配置与开机自启模块（state.json）
- 持久化 4 位配对码（重启不失效，支持一键全踢并重置配对码与密钥）
- 永久设备信任 Token（32 字节安全随机串 + 常量时间比对 + owner/guest 角色 + last_seen 节流）
- 安全与文件接收开关（require_pc_approval / auto_open_upload_dir）
- 最近 20 条安全与连接审计日志（配对、拒绝、429 锁定、文件上传、一键全踢、角色变更）
- Windows 免 UAC 开机静默自启（HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run）
"""

from __future__ import annotations

import datetime
import json
import os
import random
import secrets
import sys
import threading
import time
from pathlib import Path
from typing import Any

if sys.platform == "win32":
    import winreg
else:
    winreg = None  # type: ignore[assignment]

AUTOSTART_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
AUTOSTART_VALUE_NAME = "LanDeck"
MAX_TRUSTED_DEVICES = 50
MAX_SECURITY_LOGS = 20
VALID_ROLES = ("owner", "guest")


def _now_iso() -> str:
    """返回精确到秒的本地 ISO 时间字符串，用于记录设备活跃与审计事件。"""
    return datetime.datetime.now().replace(microsecond=0).isoformat()


def _generate_pin(exclude: str = "") -> str:
    """使用密码学安全随机源生成 4 位数字配对码，尽量避免与旧码重复。"""
    for _ in range(20):
        candidate = f"{random.SystemRandom().randint(1000, 9999)}"
        if candidate != exclude:
            return candidate
    return f"{random.SystemRandom().randint(1000, 9999)}"


def _get_autostart_command(root_dir: Path) -> str:
    """构建当前运行形态对应的开机静默启动命令行（不自动弹浏览器）。"""
    if getattr(sys, "frozen", False):
        exe_path = Path(sys.executable).resolve()
        return f'"{exe_path}" --no-browser'

    py_exe = Path(sys.executable).resolve()
    pyw_exe = py_exe.with_name("pythonw.exe")
    runner = pyw_exe if pyw_exe.is_file() else py_exe
    run_py = (root_dir / "run.py").resolve()
    return f'"{runner}" "{run_py}" --no-browser'


def _read_registry_autostart() -> str | None:
    """读取当前用户注册表 Run 项中的 LanDeck 启动命令（无需管理员权限）。"""
    if sys.platform != "win32" or winreg is None:
        return None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_REG_PATH, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, AUTOSTART_VALUE_NAME)
            return str(val) if val else None
    except OSError:
        return None


def _write_registry_autostart(enabled: bool, command: str) -> tuple[bool, str]:
    """写入或移除 HKCU 开机自启项，完全免 UAC 弹窗。"""
    if sys.platform != "win32" or winreg is None:
        return False, "仅 Windows 系统支持开机自启"
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            AUTOSTART_REG_PATH,
            0,
            winreg.KEY_SET_VALUE | winreg.KEY_READ,
        ) as key:
            if enabled:
                winreg.SetValueEx(key, AUTOSTART_VALUE_NAME, 0, winreg.REG_SZ, command)
                return True, "已开启开机静默自启（免管理员权限）"
            try:
                winreg.DeleteValue(key, AUTOSTART_VALUE_NAME)
            except FileNotFoundError:
                pass
            return True, "已关闭开机自启"
    except OSError as exc:
        return False, f"修改开机自启失败：{exc}"


def _normalize_role(role: str | None) -> str:
    r = str(role or "owner").strip().lower()
    return r if r in VALID_ROLES else "owner"


class StateStore:
    """线程安全的 state.json 持久化仓库。"""

    def __init__(self, state_path: Path, root_dir: Path) -> None:
        self.path = state_path
        self.root_dir = root_dir
        self._lock = threading.RLock()
        self._last_seen_flush: dict[str, float] = {}
        self._data: dict[str, Any] = self._load_unlocked()

    def _default_state(self) -> dict[str, Any]:
        return {
            "pin": _generate_pin(),
            "autostart": bool(_read_registry_autostart()),
            "require_pc_approval": False,
            "auto_open_upload_dir": False,
            "enable_notif_mirror": False,
            "trusted_devices": [],
            "security_logs": [],
        }

    def _load_unlocked(self) -> dict[str, Any]:
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    pin = str(raw.get("pin") or "").strip() or _generate_pin()
                    raw_devices = raw.get("trusted_devices")
                    devices: list[dict[str, Any]] = []
                    if isinstance(raw_devices, list):
                        for d in raw_devices:
                            if isinstance(d, dict) and d.get("token"):
                                item = dict(d)
                                item["role"] = _normalize_role(item.get("role"))
                                item.setdefault("ip", "")
                                devices.append(item)
                    raw_logs = raw.get("security_logs")
                    logs = [x for x in raw_logs if isinstance(x, dict)][-MAX_SECURITY_LOGS:] if isinstance(raw_logs, list) else []
                    return {
                        "pin": pin,
                        "autostart": bool(raw.get("autostart", False)),
                        "require_pc_approval": bool(raw.get("require_pc_approval", False)),
                        "auto_open_upload_dir": bool(raw.get("auto_open_upload_dir", False)),
                        "enable_notif_mirror": bool(raw.get("enable_notif_mirror", False)),
                        "trusted_devices": devices,
                        "security_logs": logs,
                    }
            except Exception:
                pass
        data = self._default_state()
        self._save_unlocked(data)
        return data

    def _save_unlocked(self, data: dict[str, Any] | None = None) -> None:
        """原子写盘：先写入临时文件再 os.replace 覆盖，防止异常断电导致 state.json 损坏。"""
        payload = data if data is not None else self._data
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, self.path)

    def get_pin(self) -> str:
        with self._lock:
            pin = str(self._data.get("pin") or "").strip()
            if not pin:
                pin = _generate_pin()
                self._data["pin"] = pin
                self._save_unlocked()
            return pin

    def reset_pin(self) -> str:
        """一键全踢：重新生成 4 位配对码并清空全部已信任设备。"""
        with self._lock:
            old_pin = str(self._data.get("pin") or "")
            new_pin = _generate_pin(exclude=old_pin)
            self._data["pin"] = new_pin
            self._data["trusted_devices"] = []
            self._last_seen_flush.clear()
            self._save_unlocked()
            return new_pin

    def issue_token(
        self,
        device_name: str = "Mobile Browser",
        *,
        role: str = "owner",
        ip: str = "",
    ) -> dict[str, Any]:
        """为新配对设备签发 32 字节加密随机 Token，支持 owner / guest 角色。"""
        clean_name = (device_name or "Mobile Browser").strip()[:60] or "Mobile Browser"
        clean_role = _normalize_role(role)
        now = _now_iso()
        entry = {
            "id": f"dev_{secrets.token_hex(4)}",
            "token": secrets.token_urlsafe(32),
            "name": clean_name,
            "role": clean_role,
            "ip": (ip or "").strip()[:64],
            "created_at": now,
            "last_seen": now,
        }
        with self._lock:
            devices: list[dict[str, Any]] = self._data.setdefault("trusted_devices", [])
            devices.append(entry)
            if len(devices) > MAX_TRUSTED_DEVICES:
                self._data["trusted_devices"] = devices[-MAX_TRUSTED_DEVICES:]
            self._save_unlocked()
        return dict(entry)

    def verify_token(self, candidate: str) -> dict[str, Any] | None:
        """常量时间比对校验 Token，按 60 秒节流刷新 last_seen 并返回设备信息与角色。"""
        if not candidate or len(candidate) < 16:
            return None
        with self._lock:
            for dev in self._data.get("trusted_devices", []):
                stored = str(dev.get("token") or "")
                if stored and secrets.compare_digest(stored, candidate):
                    dev_id = str(dev.get("id") or "")
                    now_mono = time.monotonic()
                    if now_mono - self._last_seen_flush.get(dev_id, 0.0) >= 60.0:
                        dev["last_seen"] = _now_iso()
                        self._last_seen_flush[dev_id] = now_mono
                        try:
                            self._save_unlocked()
                        except OSError:
                            pass
                    return {
                        "id": dev.get("id", ""),
                        "name": dev.get("name", "Device"),
                        "role": _normalize_role(dev.get("role")),
                        "ip": str(dev.get("ip", "")),
                        "created_at": dev.get("created_at", ""),
                        "last_seen": dev.get("last_seen", ""),
                    }
        return None

    def list_devices(self) -> list[dict[str, Any]]:
        """返回脱敏后的已授权设备列表（绝不暴露原始 token 字段）。"""
        with self._lock:
            return [
                {
                    "id": str(d.get("id", "")),
                    "name": str(d.get("name", "Device")),
                    "role": _normalize_role(d.get("role")),
                    "ip": str(d.get("ip", "")),
                    "created_at": str(d.get("created_at", "")),
                    "last_seen": str(d.get("last_seen", "")),
                }
                for d in reversed(self._data.get("trusted_devices", []))
            ]

    def set_device_role(self, device_id: str, role: str) -> dict[str, Any] | None:
        """在 owner / guest 之间切换已信任设备的权限角色。"""
        clean_role = _normalize_role(role)
        with self._lock:
            for dev in self._data.get("trusted_devices", []):
                if dev.get("id") == device_id:
                    dev["role"] = clean_role
                    self._save_unlocked()
                    return {
                        "id": str(dev.get("id", "")),
                        "name": str(dev.get("name", "Device")),
                        "role": clean_role,
                        "ip": str(dev.get("ip", "")),
                        "created_at": str(dev.get("created_at", "")),
                        "last_seen": str(dev.get("last_seen", "")),
                    }
        return None

    def revoke_device(self, device_id: str) -> bool:
        with self._lock:
            devices = self._data.get("trusted_devices", [])
            before = len(devices)
            self._data["trusted_devices"] = [d for d in devices if d.get("id") != device_id]
            if len(self._data["trusted_devices"]) != before:
                self._save_unlocked()
                return True
            return False

    # ---------------- 安全与文件接收开关 ----------------

    def get_security_settings(self) -> dict[str, bool]:
        with self._lock:
            return {
                "require_pc_approval": bool(self._data.get("require_pc_approval", False)),
                "auto_open_upload_dir": bool(self._data.get("auto_open_upload_dir", False)),
                "enable_notif_mirror": bool(self._data.get("enable_notif_mirror", False)),
            }

    def update_security_settings(
        self,
        *,
        require_pc_approval: bool | None = None,
        auto_open_upload_dir: bool | None = None,
        enable_notif_mirror: bool | None = None,
    ) -> dict[str, bool]:
        with self._lock:
            if require_pc_approval is not None:
                self._data["require_pc_approval"] = bool(require_pc_approval)
            if auto_open_upload_dir is not None:
                self._data["auto_open_upload_dir"] = bool(auto_open_upload_dir)
            if enable_notif_mirror is not None:
                self._data["enable_notif_mirror"] = bool(enable_notif_mirror)
            self._save_unlocked()
            return self.get_security_settings()

    # ---------------- 最近 20 条安全连接审计日志 ----------------

    def add_security_log(
        self,
        event: str,
        *,
        ip: str = "",
        device: str = "",
        detail: str = "",
    ) -> dict[str, str]:
        entry = {
            "time": _now_iso().replace("T", " "),
            "ip": (ip or "-").strip()[:64],
            "device": (device or "-").strip()[:60],
            "event": str(event or "info")[:32],
            "detail": str(detail or "").strip()[:160],
        }
        with self._lock:
            logs: list[dict[str, Any]] = self._data.setdefault("security_logs", [])
            logs.append(entry)
            if len(logs) > MAX_SECURITY_LOGS:
                self._data["security_logs"] = logs[-MAX_SECURITY_LOGS:]
            try:
                self._save_unlocked()
            except OSError:
                pass
        return entry

    def list_security_logs(self, limit: int = MAX_SECURITY_LOGS) -> list[dict[str, Any]]:
        with self._lock:
            logs = self._data.get("security_logs", [])
            return list(reversed(logs[-max(1, min(limit, MAX_SECURITY_LOGS)):]))

    # ---------------- 开机静默自启 ----------------

    def get_autostart(self) -> bool:
        with self._lock:
            reg_val = _read_registry_autostart()
            if sys.platform == "win32" and reg_val is not None:
                return True
            return bool(self._data.get("autostart", False))

    def set_autostart(self, enabled: bool) -> tuple[bool, str]:
        cmd = _get_autostart_command(self.root_dir)
        ok, msg = _write_registry_autostart(enabled, cmd)
        with self._lock:
            if ok:
                self._data["autostart"] = bool(enabled)
                self._save_unlocked()
        return ok, msg

    def sync_autostart_on_boot(self) -> None:
        """若已开启开机自启，启动时自动校准注册表路径（防止绿色单文件移动目录后失效）。"""
        if sys.platform != "win32":
            return
        with self._lock:
            reg_val = _read_registry_autostart()
            wanted = bool(self._data.get("autostart", False)) or (reg_val is not None)
            if not wanted:
                return
            expected_cmd = _get_autostart_command(self.root_dir)
            if reg_val != expected_cmd:
                ok, _ = _write_registry_autostart(True, expected_cmd)
                if ok and not self._data.get("autostart"):
                    self._data["autostart"] = True
                    self._save_unlocked()
