"""
LanDeck v1.2.0 Windows 原生系统桥接模块 (server/system_bridge.py)
统一封装 6 大底层能力，所有外部依赖均采用 try/except 优雅降级，确保任一能力在特定机器不可用时绝不阻塞主程序：
1. Windows SMTC 全局媒体直读（真实歌名 / 歌手 / 进度条 / 128x128 缩略图内存缓存 + 切歌控制）
2. WASAPI 底层主音量 + 麦克风占用探测与一键闭麦（独立单线程 COM 执行器防跨线程冲突）
3. WMI 笔记本内屏亮度探测与无级调节（台式机外接屏自动标记 brightness_supported=False 并隐藏）
4. GetClipboardSequenceNumber 零锁剪贴板变更监听（带手机写入防回声过滤）
5. 实验性 Windows 系统通知穿透（只读 wpndatabase.db，默认关闭）
6. 电源管理与定时关机状态机（息屏 / 亮屏 / 锁屏 / 睡眠 / 重启 / 关机 / 定时关机与取消）
"""

from __future__ import annotations

import asyncio
import ctypes
import hashlib
import io
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from PIL import Image

from . import win_control

try:
    import psutil  # type: ignore[import-untyped]
except Exception:
    psutil = None  # type: ignore[assignment]

IS_WINDOWS = sys.platform == "win32"

if IS_WINDOWS:
    import winreg
else:
    winreg = None  # type: ignore[assignment]

# 常见 Windows AUMID / 进程名 -> 简洁易读应用名映射
_APP_FRIENDLY_MAP: tuple[tuple[str, str], ...] = (
    ("cloudmusic", "网易云音乐"),
    ("qqmusic", "QQ音乐"),
    ("spotify", "Spotify"),
    ("applemusic", "Apple Music"),
    ("kugou", "酷狗音乐"),
    ("kwmusic", "酷我音乐"),
    ("foobar2000", "foobar2000"),
    ("potplayer", "PotPlayer"),
    ("vlc", "VLC"),
    ("bilibili", "Bilibili"),
    ("douyin", "抖音"),
    ("msedge", "Edge"),
    ("chrome", "Chrome"),
    ("firefox", "Firefox"),
    ("wemeet", "腾讯会议"),
    ("weixin", "微信"),
    ("wechat", "微信"),
    ("qq.exe", "QQ"),
    ("tencent.qq", "QQ"),
    ("feishu", "飞书"),
    ("lark", "飞书"),
    ("dingtalk", "钉钉"),
    ("discord", "Discord"),
    ("teams", "Teams"),
    ("obs64", "OBS"),
    ("steam", "Steam"),
)

_MAX_THUMB_CACHE = 16
_MAX_CLIPBOARD_BYTES = 200 * 1024


def map_friendly_app_name(raw_id: str) -> str:
    """将 Windows AUMID、路径或进程名转换为简洁易读的应用显示名称。"""
    text = str(raw_id or "").strip()
    if not text:
        return "媒体"
    low = text.lower()
    for key, label in _APP_FRIENDLY_MAP:
        if key in low:
            return label
    # 处理类似 "AppUserModelId!App" 或 "C:\...\foo.exe"
    tail = text.replace("\\", "/").split("/")[-1]
    if "!" in tail:
        tail = tail.split("!")[0]
    if "_" in tail and len(tail) > 20:
        tail = tail.split("_")[0]
    tail = tail.removesuffix(".exe").removesuffix(".EXE").strip(" .")
    return (tail[:24] or "应用")


# ==========================================================================
# 1. 虚拟局域网 / Tailscale / ZeroTier 网卡分类（纯函数，便于单测）
# ==========================================================================

def _is_tailscale_ip(ip: str) -> bool:
    """判断 IPv4 是否位于 Tailscale CGNAT 网段 100.64.0.0/10 (100.64.* ~ 100.127.*)。"""
    parts = ip.split(".")
    if len(parts) != 4:
        return False
    try:
        a, b = int(parts[0]), int(parts[1])
    except ValueError:
        return False
    return a == 100 and 64 <= b <= 127


def _is_proxy_tun_ip(ip: str) -> bool:
    """排斥常见代理软件假网卡 TUN 网段 (198.18.0.0/15) 与链路本地 (169.254.0.0/16)。"""
    return ip.startswith("198.18.") or ip.startswith("198.19.") or ip.startswith("169.254.") or ip.startswith("127.")


def _lan_ip_sort_key(ip: str) -> tuple[int, str]:
    if ip.startswith("192.168."):
        return (0, ip)
    if ip.startswith("10."):
        return (1, ip)
    if ip.startswith("172."):
        try:
            second = int(ip.split(".")[1])
            if 16 <= second <= 31:
                return (2, ip)
        except ValueError:
            pass
    return (5, ip)


def classify_network_interfaces(
    if_addrs: dict[str, list[Any]],
    if_stats: dict[str, Any] | None = None,
) -> dict[str, list[dict[str, str]]]:
    """
    将本机活跃 IPv4 网卡划分为 lan / tailscale / zerotier 三类，
    严格排斥 198.18.* / 198.19.* 代理 TUN 与 169.254.* 链路本地地址。
    """
    lan_items: list[dict[str, str]] = []
    ts_items: list[dict[str, str]] = []
    zt_items: list[dict[str, str]] = []
    seen_ips: set[str] = set()

    for if_name, addrs in (if_addrs or {}).items():
        if if_stats is not None:
            st = if_stats.get(if_name)
            if st is not None and not getattr(st, "isup", True):
                continue
        name_low = str(if_name or "").lower()
        for addr in addrs or []:
            family = getattr(addr, "family", None)
            ip = str(getattr(addr, "address", "") or "").strip()
            # 仅处理 IPv4（兼容 socket.AF_INET 或测试中传入的 2）
            if family not in (2, None):
                fam_name = getattr(family, "name", "")
                if fam_name != "AF_INET":
                    continue
            if not ip or ":" in ip or ip in seen_ips:
                continue
            if _is_proxy_tun_ip(ip):
                continue

            seen_ips.add(ip)
            if _is_tailscale_ip(ip) or "tailscale" in name_low:
                ts_items.append({"kind": "tailscale", "label": f"Tailscale · {ip}", "host": ip, "iface": if_name})
            elif "zerotier" in name_low:
                zt_items.append({"kind": "zerotier", "label": f"ZeroTier · {ip}", "host": ip, "iface": if_name})
            else:
                # 排除明显为代理 TUN 的虚拟适配器名（非 Tailscale / ZeroTier）
                if any(k in name_low for k in ("clash", "mihomo", "sing-box", "v2ray", "nekoray", "flclash", "loopback")):
                    continue
                lan_items.append({"kind": "lan", "label": f"IP · {ip}", "host": ip, "iface": if_name})

    lan_items.sort(key=lambda x: _lan_ip_sort_key(x["host"]))
    return {"lan": lan_items, "tailscale": ts_items, "zerotier": zt_items}


def detect_network_profiles(
    mdns_host: str,
    port: int,
    fallback_ips: list[str] | None = None,
) -> list[dict[str, str]]:
    """探测并返回完整网络配置列表（mDNS / LAN / Tailscale / ZeroTier）。"""
    profiles: list[dict[str, str]] = [
        {
            "kind": "mdns",
            "label": f"mDNS · {mdns_host}",
            "host": mdns_host,
            "url": f"http://{mdns_host}:{port}/",
        }
    ]
    classified = {"lan": [], "tailscale": [], "zerotier": []}
    if psutil is not None:
        try:
            classified = classify_network_interfaces(psutil.net_if_addrs(), psutil.net_if_stats())
        except Exception:
            pass

    if not classified["lan"] and fallback_ips:
        for ip in fallback_ips:
            if not _is_proxy_tun_ip(ip) and not _is_tailscale_ip(ip):
                classified["lan"].append({"kind": "lan", "label": f"IP · {ip}", "host": ip, "iface": ""})

    for group in ("lan", "tailscale", "zerotier"):
        for item in classified[group]:
            profiles.append({
                "kind": item["kind"],
                "label": item["label"],
                "host": item["host"],
                "url": f"http://{item['host']}:{port}/",
            })
    return profiles


# ==========================================================================
# 2. 核心系统桥接单例（SMTC + WASAPI + WMI 亮度 + 剪贴板监听 + 通知穿透 + 电源）
# ==========================================================================

class SystemBridge:
    """线程安全的 Windows 底层能力聚合桥接器，所有调用自动隔离异常并优雅降级。"""

    def __init__(self) -> None:
        # 独立单线程 COM 执行器：集中处理 pycaw / WMI 调用，杜绝多线程 COM 公寓冲突
        self._com_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="landeck-com")
        self._lock = threading.RLock()

        # SMTC 缩略图 LRU 缓存 (hash -> jpeg bytes)
        self._thumb_cache: OrderedDict[str, bytes] = OrderedDict()
        self._last_media_key: tuple[str, str, str] | None = None
        self._last_thumb_hash: str = ""
        self._smtc_available: bool = IS_WINDOWS

        # WMI 屏幕亮度探测结果（启动测一次，台式机外接屏自动标记 False 零开销）
        self._brightness_probed: bool = False
        self._brightness_supported: bool = False
        self._cached_brightness: int | None = None

        # 定时关机时间戳（Unix 秒，None 表示未计划）
        self._shutdown_at: int | None = None

        # 剪贴板零锁轮询状态 + 手机写入防回声记录
        self._last_clip_seq: int = self._read_clipboard_seq()
        self._last_phone_clip_text: str = ""
        self._last_phone_clip_ts: float = 0.0

        # 实验性系统通知数据库游标
        self._notif_cursor_id: int | None = None
        self._notif_initialized: bool = False

        # 启动时异步预探测 WMI 亮度能力
        if IS_WINDOWS:
            try:
                self._com_executor.submit(self._probe_brightness_com)
            except Exception:
                pass

    # ---------------- A. SMTC 全局媒体直读与缩略图缓存 ----------------

    def _put_thumb(self, raw_bytes: bytes) -> str:
        """将原始封面压缩为最大 128x128 JPEG 并按 SHA-256 前 12 位缓存，防止 WS/HTTP 带宽膨胀。"""
        if not raw_bytes:
            return ""
        try:
            with Image.open(io.BytesIO(raw_bytes)) as img:
                rgb = img.convert("RGB")
                rgb.thumbnail((128, 128), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                rgb.save(buf, format="JPEG", quality=82, optimize=True)
                jpeg_bytes = buf.getvalue()
        except Exception:
            return ""
        digest = hashlib.sha256(jpeg_bytes).hexdigest()[:12]
        with self._lock:
            self._thumb_cache[digest] = jpeg_bytes
            self._thumb_cache.move_to_end(digest)
            while len(self._thumb_cache) > _MAX_THUMB_CACHE:
                self._thumb_cache.popitem(last=False)
        return digest

    def get_thumbnail_bytes(self, thumb_hash: str) -> bytes | None:
        if not thumb_hash:
            return None
        with self._lock:
            return self._thumb_cache.get(str(thumb_hash).strip())

    def _read_smtc_sync(self) -> dict[str, Any] | None:
        if not IS_WINDOWS or not self._smtc_available:
            return None
        try:
            from winrt.windows.media.control import (  # type: ignore[import-not-found]
                GlobalSystemMediaTransportControlsSessionManager as SMTCManager,
                GlobalSystemMediaTransportControlsSessionPlaybackStatus as PlaybackStatus,
            )
            from winrt.windows.storage.streams import DataReader  # type: ignore[import-not-found]
        except Exception:
            self._smtc_available = False
            return None

        async def _query() -> dict[str, Any] | None:
            mgr = await SMTCManager.request_async()
            session = mgr.get_current_session()
            if session is None:
                return None

            pb = session.get_playback_info()
            status_val = pb.playback_status if pb is not None else PlaybackStatus.STOPPED
            if status_val == PlaybackStatus.PLAYING:
                status_str = "playing"
            elif status_val == PlaybackStatus.PAUSED:
                status_str = "paused"
            else:
                status_str = "stopped"

            aumid = str(getattr(session, "source_app_user_model_id", "") or "")
            app_name = map_friendly_app_name(aumid)

            mp = await session.try_get_media_properties_async()
            title = str(getattr(mp, "title", "") or "").strip() if mp else ""
            artist = str(getattr(mp, "artist", "") or "").strip() if mp else ""

            if not title and status_str == "stopped":
                return None

            # 时间轴（timedelta -> 秒）
            pos_s = 0.0
            dur_s = 0.0
            try:
                tl = session.get_timeline_properties()
                if tl is not None:
                    pos_td = getattr(tl, "position", None)
                    end_td = getattr(tl, "end_time", None)
                    if pos_td is not None:
                        pos_s = max(0.0, float(pos_td.total_seconds()))
                    if end_td is not None:
                        dur_s = max(0.0, float(end_td.total_seconds()))
                    if dur_s > 0 and pos_s > dur_s:
                        pos_s = dur_s
            except Exception:
                pass

            # 仅在曲目变化时读取封面，避免每 2 秒重复解码大图
            media_key = (aumid, title, artist)
            thumb_hash = self._last_thumb_hash if media_key == self._last_media_key else ""
            if media_key != self._last_media_key:
                thumb_hash = ""
                try:
                    thumb_ref = getattr(mp, "thumbnail", None) if mp else None
                    if thumb_ref is not None:
                        stream = await thumb_ref.open_read_async()
                        size = int(getattr(stream, "size", 0) or 0)
                        if 0 < size <= 5 * 1024 * 1024:
                            reader = DataReader(stream)
                            loaded = await reader.load_async(size)
                            if loaded > 0:
                                raw_buf = bytearray(loaded)
                                reader.read_bytes(raw_buf)
                                thumb_hash = self._put_thumb(bytes(raw_buf))
                            try:
                                reader.close()
                            except Exception:
                                pass
                        try:
                            stream.close()
                        except Exception:
                            pass
                except Exception:
                    thumb_hash = ""
                self._last_media_key = media_key
                self._last_thumb_hash = thumb_hash

            return {
                "title": title[:80],
                "artist": artist[:60],
                "app_name": app_name,
                "status": status_str,
                "position_s": round(pos_s, 1),
                "duration_s": round(dur_s, 1),
                "thumbnail_hash": thumb_hash,
            }

        try:
            return asyncio.run(_query())
        except Exception:
            return None

    def get_media_state(self) -> dict[str, Any] | None:
        return self._read_smtc_sync()

    def media_control(self, action: str) -> tuple[bool, str]:
        """优先通过 SMTC 原生控制播放/切歌，失败时无缝回退 Win32 全局媒体键。"""
        act = str(action or "").strip().lower()
        if act not in ("play_pause", "prev", "next"):
            raise ValueError(f"不支持的媒体操作: {act}")

        used_smtc = False
        if IS_WINDOWS and self._smtc_available:
            try:
                from winrt.windows.media.control import (  # type: ignore[import-not-found]
                    GlobalSystemMediaTransportControlsSessionManager as SMTCManager,
                )

                async def _ctrl() -> bool:
                    mgr = await SMTCManager.request_async()
                    sess = mgr.get_current_session()
                    if sess is None:
                        return False
                    if act == "play_pause":
                        return bool(await sess.try_toggle_play_pause_async())
                    if act == "prev":
                        return bool(await sess.try_skip_previous_async())
                    return bool(await sess.try_skip_next_async())

                used_smtc = asyncio.run(_ctrl())
            except Exception:
                used_smtc = False

        if not used_smtc:
            fallback_map = {
                "play_pause": "media_play_pause",
                "prev": "media_prev",
                "next": "media_next",
            }
            win_control.tap_key(fallback_map[act])

        label_map = {"play_pause": "播放 / 暂停", "prev": "上一首", "next": "下一首"}
        return True, label_map[act]

    # ---------------- B. WASAPI 主音量 + 麦克风占用探测与闭麦 ----------------

    @staticmethod
    def _detect_mic_app_from_registry() -> str:
        """零 COM 兜底方案：从 Windows 隐私注册表读取正在录音的应用名（LastUsedTimeStop == 0）。"""
        if not IS_WINDOWS or winreg is None:
            return ""
        base_paths = (
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone\NonPackaged",
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone",
        )
        for base in base_paths:
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, base, 0, winreg.KEY_READ) as root:
                    count = winreg.QueryInfoKey(root)[0]
                    for idx in range(count):
                        sub_name = winreg.EnumKey(root, idx)
                        if sub_name == "NonPackaged":
                            continue
                        try:
                            with winreg.OpenKey(root, sub_name, 0, winreg.KEY_READ) as sub:
                                start_t, _ = winreg.QueryValueEx(sub, "LastUsedTimeStart")
                                stop_t, _ = winreg.QueryValueEx(sub, "LastUsedTimeStop")
                                if int(start_t) > 0 and int(stop_t) == 0:
                                    # NonPackaged 键名用 # 代替路径分隔符
                                    clean = sub_name.replace("#", "\\")
                                    return map_friendly_app_name(clean)
                        except OSError:
                            continue
            except OSError:
                continue
        return ""

    def _get_audio_state_com(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "volume_pct": None,
            "muted": False,
            "mic_active": False,
            "mic_app": "",
            "mic_muted": False,
        }
        if not IS_WINDOWS:
            return result
        try:
            import comtypes  # type: ignore[import-untyped]
            from pycaw.pycaw import (  # type: ignore[import-untyped]
                AudioUtilities,
                IAudioEndpointVolume,
                IAudioSessionControl2,
                IAudioSessionManager2,
            )
        except Exception:
            return result

        co_inited = False
        try:
            comtypes.CoInitialize()
            co_inited = True

            # 1) 主输出音量与静音状态
            try:
                spk = AudioUtilities.GetSpeakers()
                if spk is not None:
                    ep = getattr(spk, "EndpointVolume", None)
                    if ep is None:
                        ep = spk.Activate(IAudioEndpointVolume._iid_, comtypes.CLSCTX_ALL, None).QueryInterface(IAudioEndpointVolume)
                    result["volume_pct"] = int(round(float(ep.GetMasterVolumeLevelScalar()) * 100.0))
                    result["muted"] = bool(ep.GetMute())
            except Exception:
                pass

            # 2) 默认麦克风静音状态 + 活跃录音会话探测
            try:
                mic = AudioUtilities.GetMicrophone()
                if mic is not None:
                    try:
                        mep = getattr(mic, "EndpointVolume", None)
                        if mep is None:
                            mep = mic.Activate(IAudioEndpointVolume._iid_, comtypes.CLSCTX_ALL, None).QueryInterface(IAudioEndpointVolume)
                        result["mic_muted"] = bool(mep.GetMute())
                    except Exception:
                        pass

                    try:
                        smgr = mic.Activate(IAudioSessionManager2._iid_, comtypes.CLSCTX_ALL, None).QueryInterface(IAudioSessionManager2)
                        enum = smgr.GetSessionEnumerator()
                        for i in range(enum.GetCount()):
                            ctrl = enum.GetSession(i)
                            if ctrl.GetState() == 1:  # AudioSessionStateActive
                                c2 = ctrl.QueryInterface(IAudioSessionControl2)
                                pid = int(c2.GetProcessId() or 0)
                                app_name = "麦克风"
                                if pid > 0 and psutil is not None:
                                    try:
                                        app_name = map_friendly_app_name(psutil.Process(pid).name())
                                    except Exception:
                                        pass
                                result["mic_active"] = True
                                result["mic_app"] = app_name
                                break
                    except Exception:
                        pass
            except Exception:
                pass

            # 若 WASAPI 录音会话受权限限制未能枚举，回退 Windows 隐私注册表精准识别
            if not result["mic_active"]:
                reg_app = self._detect_mic_app_from_registry()
                if reg_app:
                    result["mic_active"] = True
                    result["mic_app"] = reg_app
        finally:
            if co_inited:
                try:
                    comtypes.CoUninitialize()
                except Exception:
                    pass
        return result

    def get_audio_state(self) -> dict[str, Any]:
        if not IS_WINDOWS:
            return {"volume_pct": None, "muted": False, "mic_active": False, "mic_app": "", "mic_muted": False}
        try:
            return self._com_executor.submit(self._get_audio_state_com).result(timeout=2.5)
        except Exception:
            return {"volume_pct": None, "muted": False, "mic_active": False, "mic_app": "", "mic_muted": False}

    def _set_volume_com(self, level: int | None, muted: bool | None) -> dict[str, Any]:
        import comtypes  # type: ignore[import-untyped]
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume  # type: ignore[import-untyped]

        comtypes.CoInitialize()
        try:
            spk = AudioUtilities.GetSpeakers()
            if spk is None:
                raise RuntimeError("未检测到系统默认音频输出设备")
            ep = getattr(spk, "EndpointVolume", None)
            if ep is None:
                ep = spk.Activate(IAudioEndpointVolume._iid_, comtypes.CLSCTX_ALL, None).QueryInterface(IAudioEndpointVolume)
            if level is not None:
                scalar = max(0.0, min(1.0, float(level) / 100.0))
                ep.SetMasterVolumeLevelScalar(scalar, None)
                if level > 0 and muted is None and bool(ep.GetMute()):
                    ep.SetMute(0, None)
            if muted is not None:
                ep.SetMute(1 if muted else 0, None)
            return {
                "volume_pct": int(round(float(ep.GetMasterVolumeLevelScalar()) * 100.0)),
                "muted": bool(ep.GetMute()),
            }
        finally:
            try:
                comtypes.CoUninitialize()
            except Exception:
                pass

    def set_volume(self, level: int | None = None, muted: bool | None = None) -> dict[str, Any]:
        if level is not None and not (0 <= int(level) <= 100):
            raise ValueError("音量范围必须为 0 ~ 100")
        if not IS_WINDOWS:
            return {"volume_pct": int(level) if level is not None else 50, "muted": bool(muted)}
        return self._com_executor.submit(self._set_volume_com, level, muted).result(timeout=3.0)

    def _set_mic_mute_com(self, muted: bool | None) -> dict[str, Any]:
        import comtypes  # type: ignore[import-untyped]
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume  # type: ignore[import-untyped]

        comtypes.CoInitialize()
        try:
            mic = AudioUtilities.GetMicrophone()
            if mic is None:
                raise RuntimeError("未检测到系统默认麦克风设备")
            mep = getattr(mic, "EndpointVolume", None)
            if mep is None:
                mep = mic.Activate(IAudioEndpointVolume._iid_, comtypes.CLSCTX_ALL, None).QueryInterface(IAudioEndpointVolume)
            target = (not bool(mep.GetMute())) if muted is None else bool(muted)
            mep.SetMute(1 if target else 0, None)
            return {"mic_muted": bool(mep.GetMute())}
        finally:
            try:
                comtypes.CoUninitialize()
            except Exception:
                pass

    def set_mic_mute(self, muted: bool | None = None) -> dict[str, Any]:
        if not IS_WINDOWS:
            return {"mic_muted": bool(muted) if muted is not None else True}
        return self._com_executor.submit(self._set_mic_mute_com, muted).result(timeout=3.0)

    # ---------------- C. WMI 屏幕亮度探测与无级调节 ----------------

    def _probe_brightness_com(self) -> tuple[bool, int | None]:
        if not IS_WINDOWS:
            self._brightness_probed = True
            self._brightness_supported = False
            self._cached_brightness = None
            return False, None
        try:
            import comtypes  # type: ignore[import-untyped]
            import comtypes.client  # type: ignore[import-untyped]
        except Exception:
            self._brightness_probed = True
            self._brightness_supported = False
            return False, None

        co_inited = False
        try:
            comtypes.CoInitialize()
            co_inited = True
            locator = comtypes.client.CreateObject("WbemScripting.SWbemLocator")
            svc = locator.ConnectServer(".", r"root\WMI")
            items = list(svc.ExecQuery("SELECT CurrentBrightness FROM WmiMonitorBrightness"))
            methods = list(svc.ExecQuery("SELECT * FROM WmiMonitorBrightnessMethods"))
            if items and methods:
                val = int(items[0].CurrentBrightness)
                self._brightness_probed = True
                self._brightness_supported = True
                self._cached_brightness = max(0, min(100, val))
                return True, self._cached_brightness
        except Exception:
            pass
        finally:
            if co_inited:
                try:
                    comtypes.CoUninitialize()
                except Exception:
                    pass
        self._brightness_probed = True
        self._brightness_supported = False
        self._cached_brightness = None
        return False, None

    def get_brightness_info(self, *, refresh: bool = False) -> tuple[bool, int | None]:
        if not IS_WINDOWS:
            return False, None
        if not self._brightness_probed or (refresh and self._brightness_supported):
            try:
                return self._com_executor.submit(self._probe_brightness_com).result(timeout=2.0)
            except Exception:
                return self._brightness_supported, self._cached_brightness
        return self._brightness_supported, self._cached_brightness

    def _set_brightness_com(self, level: int) -> int:
        import comtypes  # type: ignore[import-untyped]
        import comtypes.client  # type: ignore[import-untyped]

        comtypes.CoInitialize()
        try:
            locator = comtypes.client.CreateObject("WbemScripting.SWbemLocator")
            svc = locator.ConnectServer(".", r"root\WMI")
            methods = list(svc.ExecQuery("SELECT * FROM WmiMonitorBrightnessMethods"))
            if not methods:
                self._brightness_supported = False
                raise RuntimeError("当前显示器不支持 WMI 亮度调节")
            lvl = max(0, min(100, int(level)))
            methods[0].WmiSetBrightness(1, lvl)
            self._cached_brightness = lvl
            return lvl
        finally:
            try:
                comtypes.CoUninitialize()
            except Exception:
                pass

    def set_brightness(self, level: int) -> int:
        if not (0 <= int(level) <= 100):
            raise ValueError("亮度范围必须为 0 ~ 100")
        supported, _ = self.get_brightness_info()
        if not supported:
            raise RuntimeError("当前显示器不支持系统亮度调节（台式机外接屏常见）")
        return self._com_executor.submit(self._set_brightness_com, int(level)).result(timeout=3.0)

    # ---------------- D. 零锁剪贴板变更监听（防回声） ----------------

    @staticmethod
    def _read_clipboard_seq() -> int:
        if not IS_WINDOWS:
            return 0
        try:
            return int(ctypes.windll.user32.GetClipboardSequenceNumber())
        except Exception:
            return 0

    def mark_phone_clipboard(self, text: str) -> None:
        """记录刚由手机写入电脑的剪贴板文本，防止 2.5s 内被监听循环当成电脑新复制内容回推。"""
        with self._lock:
            self._last_phone_clip_text = str(text or "")
            self._last_phone_clip_ts = time.monotonic()
            self._last_clip_seq = self._read_clipboard_seq()

    def poll_clipboard_change(self) -> dict[str, str] | None:
        """
        极低开销检测电脑剪贴板变化：
        - 仅调用 GetClipboardSequenceNumber()，序号未变化时绝不 OpenClipboard（零抢锁风险）。
        - 过滤空文本、超过 200KB 超大内容与刚由手机写入的回声文本。
        """
        if not IS_WINDOWS:
            return None
        seq = self._read_clipboard_seq()
        with self._lock:
            if seq == self._last_clip_seq:
                return None
            self._last_clip_seq = seq

        try:
            text = win_control.get_clipboard()
        except Exception:
            return None

        if not text or not text.strip():
            return None
        if len(text.encode("utf-8", errors="ignore")) > _MAX_CLIPBOARD_BYTES:
            return None

        with self._lock:
            if (
                text == self._last_phone_clip_text
                and (time.monotonic() - self._last_phone_clip_ts) < 3.0
            ):
                return None

        preview = " ".join(text.strip().split())[:80]
        return {"preview": preview, "text": text}

    # ---------------- E. 实验性 Windows 系统通知穿透 ----------------

    def poll_windows_notifications(self) -> list[dict[str, str]]:
        """
        只读监听 %LOCALAPPDATA%\\Microsoft\\Windows\\Notifications\\wpndatabase.db 的新增 Toast 通知。
        首次调用仅记录当前最大 ID，绝不回放历史旧通知；任何权限/锁/结构异常静默降级返回空列表。
        """
        if not IS_WINDOWS:
            return []
        local_app = os.environ.get("LOCALAPPDATA", "")
        if not local_app:
            return []
        db_path = Path(local_app) / "Microsoft" / "Windows" / "Notifications" / "wpndatabase.db"
        if not db_path.is_file():
            return []

        tmp_dir: Path | None = None
        conn: sqlite3.Connection | None = None
        try:
            # 拷贝数据库快照到临时目录再只读解析，避免任何可能锁定系统 WPN 通知服务的风险
            tmp_dir = Path(tempfile.mkdtemp(prefix="landeck_wpn_"))
            dst = tmp_dir / "wpndatabase.db"
            shutil.copy2(db_path, dst)
            for suffix in ("-wal", "-shm"):
                aux = Path(str(db_path) + suffix)
                if aux.is_file():
                    try:
                        shutil.copy2(aux, Path(str(dst) + suffix))
                    except OSError:
                        pass

            conn = sqlite3.connect(f"file:{dst.as_posix()}?mode=ro", uri=True, timeout=1.0)
            cur = conn.cursor()

            if not self._notif_initialized:
                row = cur.execute("SELECT COALESCE(MAX(Id), 0) FROM Notification").fetchone()
                self._notif_cursor_id = int(row[0] or 0) if row else 0
                self._notif_initialized = True
                return []

            last_id = int(self._notif_cursor_id or 0)
            rows = cur.execute(
                """
                SELECT n.Id, COALESCE(h.PrimaryId, ''), n.Payload
                FROM Notification n
                LEFT JOIN NotificationHandler h ON n.HandlerId = h.RecordId
                WHERE n.Id > ? AND LOWER(COALESCE(n.Type, '')) = 'toast'
                ORDER BY n.Id ASC
                LIMIT 5
                """,
                (last_id,),
            ).fetchall()

            results: list[dict[str, str]] = []
            for rec_id, primary_id, payload in rows:
                self._notif_cursor_id = max(int(self._notif_cursor_id or 0), int(rec_id or 0))
                if not payload:
                    continue
                xml_text = payload.decode("utf-8", errors="ignore") if isinstance(payload, (bytes, bytearray)) else str(payload)
                texts: list[str] = []
                try:
                    root = ET.fromstring(xml_text)
                    for el in root.iter():
                        if el.tag.endswith("text") and el.text and el.text.strip():
                            texts.append(el.text.strip())
                except Exception:
                    continue
                if not texts:
                    continue
                title = texts[0][:60]
                body = " ".join(texts[1:])[:120] if len(texts) > 1 else ""
                results.append({
                    "app": map_friendly_app_name(str(primary_id or "")),
                    "title": title,
                    "body": body,
                })
            return results
        except Exception:
            return []
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
            if tmp_dir is not None:
                shutil.rmtree(tmp_dir, ignore_errors=True)

    def reset_notification_cursor(self) -> None:
        self._notif_initialized = False
        self._notif_cursor_id = None

    # ---------------- F. 电源管理与定时关机状态机 ----------------

    def get_shutdown_at(self) -> int | None:
        with self._lock:
            if self._shutdown_at is not None and time.time() >= self._shutdown_at:
                self._shutdown_at = None
            return self._shutdown_at

    @staticmethod
    def _run_power_command(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        """独立命令执行入口，便于单元测试 mock 而不触发真实关机/重启。"""
        kwargs: dict[str, Any] = {"capture_output": True, "text": True, "timeout": 8}
        if IS_WINDOWS:
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        return subprocess.run(cmd, **kwargs)

    def execute_power_action(self, action: str, minutes: int | None = None) -> dict[str, Any]:
        """执行白名单电源指令（严格校验参数，绝不拼接任意 Shell 命令）。"""
        act = str(action or "").strip().lower()
        allowed = {
            "screen_off",
            "screen_wake",
            "lock",
            "sleep",
            "restart",
            "shutdown",
            "schedule_shutdown",
            "cancel_shutdown",
        }
        if act not in allowed:
            raise ValueError(f"不支持的电源指令: {act}")

        if act == "screen_off":
            if IS_WINDOWS:
                def _turn_off() -> None:
                    try:
                        # HWND_BROADCAST=0xFFFF, WM_SYSCOMMAND=0x0112, SC_MONITORPOWER=0xF170, PowerOff=2
                        ctypes.windll.user32.SendNotifyMessageW(0xFFFF, 0x0112, 0xF170, 2)
                    except Exception:
                        pass
                threading.Timer(0.15, _turn_off).start()
            return {"ok": True, "action": act, "message": "已息屏（电脑保持在线，随时可点亮）", "shutdown_at": self.get_shutdown_at()}

        if act == "screen_wake":
            if IS_WINDOWS:
                try:
                    # ES_DISPLAY_REQUIRED=0x00000002 | ES_SYSTEM_REQUIRED=0x00000001
                    ctypes.windll.kernel32.SetThreadExecutionState(0x00000003)
                except Exception:
                    pass
                win_control.move_mouse(1, 0)
                win_control.move_mouse(-1, 0)
            return {"ok": True, "action": act, "message": "已唤醒电脑屏幕", "shutdown_at": self.get_shutdown_at()}

        if act == "lock":
            win_control.lock_screen()
            return {"ok": True, "action": act, "message": "已锁屏", "shutdown_at": self.get_shutdown_at()}

        if act == "sleep":
            if IS_WINDOWS:
                def _do_sleep() -> None:
                    try:
                        ctypes.windll.powrprof.SetSuspendState(False, True, False)
                    except Exception:
                        pass
                threading.Timer(0.25, _do_sleep).start()
            return {"ok": True, "action": act, "message": "电脑即将进入睡眠状态", "shutdown_at": self.get_shutdown_at()}

        if act == "restart":
            if IS_WINDOWS:
                self._run_power_command(["shutdown", "/r", "/t", "0"])
            return {"ok": True, "action": act, "message": "电脑正在重启", "shutdown_at": None}

        if act == "shutdown":
            if IS_WINDOWS:
                self._run_power_command(["shutdown", "/s", "/t", "0"])
            with self._lock:
                self._shutdown_at = None
            return {"ok": True, "action": act, "message": "电脑正在关机", "shutdown_at": None}

        if act == "schedule_shutdown":
            if minutes is None or not (1 <= int(minutes) <= 720):
                raise ValueError("定时关机分钟数必须在 1 ~ 720 分钟之间")
            mins = int(minutes)
            sec = mins * 60
            if IS_WINDOWS:
                # 先清理可能存在的旧计划，再重新定时避免 Windows 报错 1190
                try:
                    self._run_power_command(["shutdown", "/a"])
                except Exception:
                    pass
                res = self._run_power_command(["shutdown", "/s", "/t", str(sec)])
                if res.returncode != 0:
                    err = (res.stderr or res.stdout or "").strip()
                    raise RuntimeError(f"设置定时关机失败: {err or res.returncode}")
            target_ts = int(time.time()) + sec
            with self._lock:
                self._shutdown_at = target_ts
            return {
                "ok": True,
                "action": act,
                "message": f"已设定 {mins} 分钟后关机",
                "shutdown_at": target_ts,
            }

        # cancel_shutdown
        if IS_WINDOWS:
            try:
                self._run_power_command(["shutdown", "/a"])
            except Exception:
                pass
        with self._lock:
            self._shutdown_at = None
        return {"ok": True, "action": act, "message": "已取消定时关机", "shutdown_at": None}


system_bridge = SystemBridge()
