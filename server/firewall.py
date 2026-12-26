"""
Windows 防火墙一键放行助手（无需关闭系统防火墙！）
通过标准 Windows UAC 提权执行 netsh，仅为 LanDeck 的指定 TCP 端口添加一条精准入站规则。
"""

from __future__ import annotations

import ctypes
import subprocess
import sys

RULE_NAME = "LanDeck LAN Access"


def is_firewall_rule_installed() -> bool:
    """检查是否已经存在 LanDeck 的防火墙放行规则（只读，不需要管理员权限）。"""
    if sys.platform != "win32":
        return True
    try:
        res = subprocess.run(
            ["netsh", "advfirewall", "firewall", "show", "rule", f"name={RULE_NAME}"],
            capture_output=True,
            text=True,
            timeout=3,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return res.returncode == 0
    except Exception:
        return False


def request_firewall_allow(port: int) -> tuple[bool, str]:
    """
    弹出标准 Windows UAC 窗口，添加（或更新）LanDeck 端口的入站放行规则。
    同时允许专用网络与公用网络，让朋友不必关闭整个 Windows 防火墙！
    """
    if sys.platform != "win32":
        return False, "仅 Windows 系统需要配置防火墙规则"

    cmd = (
        f'netsh advfirewall firewall delete rule name="{RULE_NAME}" >nul 2>&1 & '
        f'netsh advfirewall firewall add rule name="{RULE_NAME}" '
        f'dir=in action=allow protocol=TCP localport={int(port)} profile=any'
    )
    try:
        # ShellExecuteW 返回值 > 32 表示成功拉起 UAC
        rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", "cmd.exe", f"/c {cmd}", None, 0)
        if rc > 32:
            return True, f"已请求放行端口 {port}（请在弹出的系统窗口点击「是」确认）"
        return False, "已取消管理员授权，防火墙规则未更改"
    except Exception as exc:
        return False, f"请求防火墙配置失败：{exc}"
