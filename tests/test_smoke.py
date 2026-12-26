"""LanDeck 接口与 WebSocket 冒烟测试（不触发真实键鼠动作）。"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def request_json(url: str, headers: dict[str, str] | None = None, data: bytes | None = None):
    req = urllib.request.Request(url, headers=headers or {}, data=data)
    with NO_PROXY_OPENER.open(req, timeout=5) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def main() -> None:
    use_exe = len(sys.argv) > 1 and sys.argv[1] == "--exe"
    port = find_free_port()
    pin = "2468"
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"

    if use_exe:
        sys.path.insert(0, str(ROOT))
        from server.updater import APP_VERSION
        exe_path = ROOT / "dist" / f"LanDeck-v{APP_VERSION}.exe"
        cmd = [
            str(exe_path),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--pin",
            pin,
            "--no-browser",
            "--no-danmaku",
            "--no-tray",
        ]
        cwd = str(exe_path.parent)
    else:
        cmd = [
            sys.executable,
            str(ROOT / "run.py"),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--pin",
            pin,
            "--no-browser",
            "--no-danmaku",
            "--no-tray",
        ]
        cwd = str(ROOT)

    proc = subprocess.Popen(
        cmd,
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    try:
        base = f"http://127.0.0.1:{port}"
        # Wait for server startup
        for _ in range(40):
            if proc.poll() is not None:
                out, err = proc.communicate(timeout=2)
                raise RuntimeError(f"Server exited early ({proc.returncode}):\nSTDOUT:\n{out}\nSTDERR:\n{err}")
            try:
                status, health = request_json(f"{base}/api/health")
                if status == 200 and health.get("status") == "ok":
                    break
            except Exception:
                time.sleep(0.2)
        else:
            proc.terminate()
            out, err = proc.communicate(timeout=3)
            raise RuntimeError(f"Server failed to respond:\nSTDOUT:\n{out}\nSTDERR:\n{err}")

        print("[PASS] /api/health ->", health)

        # Verify PIN enforcement
        try:
            request_json(f"{base}/api/config")
            raise AssertionError("Expected 401 without PIN")
        except urllib.error.HTTPError as e:
            assert e.code == 401, f"Expected 401, got {e.code}"
            print("[PASS] /api/config without PIN -> 401 Unauthorized")

        # Verify authorized config
        status, cfg = request_json(f"{base}/api/config", headers={"X-LanDeck-Pin": pin})
        assert status == 200 and len(cfg["categories"]) == 4
        print(f"[PASS] /api/config with PIN -> {len(cfg['categories'])} categories, host={cfg['hostname']}")

        # Verify static pages
        for path in ("/", "/pair", "/manifest.json", "/static/app.js", "/static/style.css"):
            with NO_PROXY_OPENER.open(f"{base}{path}", timeout=5) as resp:
                assert resp.status == 200
        print("[PASS] Static PWA & /pair QR page -> 200 OK")

        # Verify file listing
        status, files = request_json(f"{base}/api/files", headers={"X-LanDeck-Pin": pin})
        assert status == 200 and files["ok"] is True
        print("[PASS] /api/files -> 200 OK")

        # Verify scroll fallback API (delta=0 no-op)
        status, sc = request_json(
            f"{base}/api/scroll",
            headers={"X-LanDeck-Pin": pin, "Content-Type": "application/json"},
            data=json.dumps({"delta": 0}).encode("utf-8"),
        )
        assert status == 200 and sc["ok"] is True
        print("[PASS] /api/scroll -> 200 OK")

        # Verify local update check endpoint
        status, upd = request_json(f"{base}/api/local/update/check")
        assert status == 200 and "current_version" in upd
        print(f"[PASS] /api/local/update/check -> v{upd['current_version']}")

        print("\nALL SMOKE TESTS PASSED!")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    main()
