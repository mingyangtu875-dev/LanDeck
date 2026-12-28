"""
LanDeck 一键在线自动更新模块（支持 GitHub Releases + 国内免翻墙镜像自动回退）
- 支持通过 config.json 配置 update.repo ("owner/LanDeck") 或 update.manifest_url (如 Gitee/自建 version.json)
- 检查更新 -> 校验新版本 -> 流式下载 -> 校验 Windows PE ("MZ") 头 -> 替换重启
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

APP_VERSION = "1.2.0"

# 国内免翻墙 GitHub 加速镜像（按可用性自动轮询回退）
GITHUB_PROXIES = (
    "https://ghfast.top/",
    "https://gh-proxy.com/",
    "",  # 最后回退直连 GitHub
)


def parse_version(v: str) -> tuple[int, ...]:
    """将 'v1.1.1' 或 '1.2.0-beta' 解析为可比较的整数元组 (1, 1, 1)。"""
    clean = v.strip().lstrip("vV")
    parts = []
    for token in clean.split("."):
        num = "".join(ch for ch in token if ch.isdigit())
        parts.append(int(num) if num else 0)
    return tuple(parts or [0])


def _fetch_json(url: str, timeout: float = 8.0) -> dict[str, Any]:
    """使用标准库 urllib 请求 JSON 更新清单，附带 User-Agent 满足 GitHub API 要求。"""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": f"LanDeck/{APP_VERSION}",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def check_for_update(update_cfg: dict[str, Any] | None) -> dict[str, Any]:
    """检查是否有新版本，返回结构化结果。"""
    cfg = update_cfg or {}
    manifest_url = str(cfg.get("manifest_url") or "").strip()
    repo = str(cfg.get("repo") or "").strip()

    if not manifest_url and not repo:
        return {
            "ok": False,
            "configured": False,
            "current_version": APP_VERSION,
            "has_update": False,
            "message": "尚未配置更新仓库（发布到 GitHub 后在 config.json 填写 update.repo 即可启用一键在线更新）",
        }

    errors: list[str] = []
    latest_version = ""
    download_url = ""
    notes = ""
    page_url = ""

    # 1. 优先尝试自定义 manifest_url（如 Gitee / 腾讯云 / Cloudflare，国内直连最快）
    if manifest_url:
        try:
            data = _fetch_json(manifest_url)
            latest_version = str(data.get("version") or "").strip()
            download_url = str(data.get("download_url") or "").strip()
            notes = str(data.get("notes") or "").strip()
            page_url = str(data.get("page_url") or manifest_url).strip()
        except Exception as exc:
            errors.append(f"manifest: {exc}")

    # 2. 尝试 GitHub Releases API；若国内无梯子访问 API 超时，自动回退读取代理加速的 version.json
    if not latest_version and repo:
        try:
            api_data = _fetch_json(f"https://api.github.com/repos/{repo}/releases/latest", timeout=6.0)
            latest_version = str(api_data.get("tag_name") or "").strip()
            notes = str(api_data.get("body") or "").strip()
            page_url = str(api_data.get("html_url") or f"https://github.com/{repo}/releases").strip()
            for asset in api_data.get("assets", []):
                name = str(asset.get("name") or "").lower()
                if name.endswith(".exe"):
                    download_url = str(asset.get("browser_download_url") or "")
                    break
        except Exception as exc:
            errors.append(f"github-api: {exc}")

        if not latest_version:
            raw_url = f"https://raw.githubusercontent.com/{repo}/main/version.json"
            for prefix in GITHUB_PROXIES:
                try:
                    data = _fetch_json(f"{prefix}{raw_url}", timeout=7.0)
                    latest_version = str(data.get("version") or "").strip()
                    download_url = str(data.get("download_url") or "").strip()
                    notes = str(data.get("notes") or "").strip()
                    page_url = str(data.get("page_url") or f"https://github.com/{repo}/releases").strip()
                    if latest_version:
                        break
                except Exception as exc:
                    errors.append(f"proxy({prefix or 'direct'}): {exc}")

    if not latest_version:
        return {
            "ok": False,
            "configured": True,
            "current_version": APP_VERSION,
            "has_update": False,
            "message": f"暂时无法连接更新源，请稍后再试（{'; '.join(errors[:2])}）",
        }

    has_update = parse_version(latest_version) > parse_version(APP_VERSION)
    return {
        "ok": True,
        "configured": True,
        "current_version": APP_VERSION,
        "latest_version": latest_version.lstrip("vV"),
        "has_update": has_update,
        "download_url": download_url,
        "notes": notes[:500],
        "page_url": page_url,
        "message": (
            f"发现新版本 v{latest_version.lstrip('vV')}（当前 v{APP_VERSION}）"
            if has_update
            else f"当前已是最新版本 v{APP_VERSION}"
        ),
    }


def download_and_schedule_swap(download_url: str, runtime_dir: Path) -> tuple[bool, str]:
    """
    下载新版 LanDeck.exe 到本地并生成自替换脚本，随后由调用方退出当前进程完成无缝热升级。
    """
    if not getattr(sys, "frozen", False):
        return False, "当前为源码开发模式，请直接用 git pull 更新（单文件 .exe 模式支持一键覆盖升级）"

    if not download_url:
        return False, "新版本未提供 .exe 下载地址"

    current_exe = Path(sys.executable).resolve()
    staged_exe = runtime_dir / "LanDeck_update.exe"

    # 若是 GitHub 链接，自动尝试国内加速镜像 + 直连
    candidates = [download_url]
    if download_url.startswith("https://github.com/"):
        candidates = [f"{p}{download_url}" for p in GITHUB_PROXIES]

    last_err = ""
    downloaded = False
    for url in candidates:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": f"LanDeck/{APP_VERSION}"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                with staged_exe.open("wb") as out:
                    while chunk := resp.read(1024 * 128):
                        out.write(chunk)
            # 安全校验：确认是有效 Windows PE 可执行文件且大小合理（> 1 MB）
            if staged_exe.stat().st_size < 1_000_000:
                raise ValueError("下载文件体积异常，可能被镜像拦截")
            with staged_exe.open("rb") as f:
                if f.read(2) != b"MZ":
                    raise ValueError("下载文件不是有效的 Windows .exe 程序")
            downloaded = True
            break
        except Exception as exc:
            last_err = str(exc)
            try:
                staged_exe.unlink(missing_ok=True)
            except OSError:
                pass

    if not downloaded:
        return False, f"下载更新包失败：{last_err}"

    # 写入自替换重启脚本（等待旧进程释放文件锁 -> 替换 -> 自动重启 -> 删除脚本自身）
    swap_bat = runtime_dir / "_landeck_updater.bat"
    bat_content = (
        "@echo off\r\n"
        "chcp 65001 >nul\r\n"
        "timeout /t 2 /nobreak >nul\r\n"
        f':retry\r\n'
        f'move /Y "{staged_exe}" "{current_exe}" >nul 2>&1\r\n'
        f'if errorlevel 1 (\r\n'
        f'  timeout /t 1 /nobreak >nul\r\n'
        f'  goto retry\r\n'
        f')\r\n'
        f'start "" "{current_exe}"\r\n'
        f'del "%~f0"\r\n'
    )
    swap_bat.write_text(bat_content, encoding="utf-8")
    subprocess.Popen(
        ["cmd.exe", "/c", str(swap_bat)],
        cwd=str(runtime_dir),
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0),
        close_fds=True,
    )
    return True, "新版已下载完成，正在自动替换并重启 LanDeck..."
