"""LanDeck v1.1 接口、免重扫 Token 认证、429 限流与静态资源冒烟测试（不触发真实键鼠动作）。"""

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


def request_json(
    url: str,
    headers: dict[str, str] | None = None,
    data: bytes | None = None,
    method: str | None = None,
):
    req = urllib.request.Request(url, headers=headers or {}, data=data, method=method)
    with NO_PROXY_OPENER.open(req, timeout=5) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def main() -> None:
    use_exe = len(sys.argv) > 1 and sys.argv[1] == "--exe"
    port = find_free_port()
    pin = "2468"
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"

    sys.path.insert(0, str(ROOT))
    from server.updater import APP_VERSION

    if use_exe:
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

        assert health["version"] == APP_VERSION, f"Expected v{APP_VERSION}, got {health['version']}"
        assert health.get("mdns_host", "").endswith(".local")
        print("[PASS] /api/health ->", health)

        # 1. Verify unauthorized access returns 401
        try:
            request_json(f"{base}/api/config")
            raise AssertionError("Expected 401 without credentials")
        except urllib.error.HTTPError as e:
            assert e.code == 401, f"Expected 401, got {e.code}"
            print("[PASS] /api/config without credentials -> 401 Unauthorized")

        # 2. Verify PIN-to-Token pairing flow (POST /api/auth/pair)
        status, paired = request_json(
            f"{base}/api/auth/pair",
            headers={"Content-Type": "application/json"},
            data=json.dumps({"pin": pin, "device_name": "SmokeTest iPhone"}).encode("utf-8"),
        )
        assert status == 200 and paired["ok"] is True and len(paired["token"]) >= 32
        token = paired["token"]
        device_id = paired["device_id"]
        print(f"[PASS] /api/auth/pair -> issued token for {device_id}")

        # 3. Verify token-authenticated /api/config & 32+ actions
        status, cfg = request_json(f"{base}/api/config", headers={"X-LanDeck-Token": token})
        total_btns = sum(len(c.get("buttons", [])) for c in cfg["categories"])
        assert status == 200 and cfg["auth_mode"] == "token" and len(cfg["categories"]) == 4 and total_btns >= 32
        print(f"[PASS] /api/config with Token -> auth_mode=token, buttons={total_btns}, mdns={cfg['mdns_host']}")

        # 3b. Verify native Windows .exe icon extraction (/api/app-icon/edge)
        req_icon = urllib.request.Request(f"{base}/api/app-icon/edge", headers={"X-LanDeck-Token": token})
        with NO_PROXY_OPENER.open(req_icon, timeout=5) as resp_icon:
            icon_bytes = resp_icon.read()
            assert resp_icon.status == 200 and icon_bytes.startswith(b"\x89PNG")
        print(f"[PASS] /api/app-icon/edge -> 200 OK ({len(icon_bytes)} bytes PNG)")

        # 4. Verify legacy PIN header compatibility
        status, cfg_pin = request_json(f"{base}/api/config", headers={"X-LanDeck-Pin": pin})
        assert status == 200 and cfg_pin["auth_mode"] == "pin"
        print("[PASS] /api/config with legacy PIN header -> 200 OK")

        # 5. Verify static PWA, /pair (mDNS & IP), and Pillow-generated PNG icons
        for path in (
            "/",
            "/pair",
            "/pair?mode=ip",
            "/manifest.json",
            "/static/app.js",
            "/static/style.css",
            "/static/icon.svg",
            "/static/apple-touch-icon.png",
            "/static/icon-192.png",
            "/static/icon-512.png",
        ):
            with NO_PROXY_OPENER.open(f"{base}{path}", timeout=5) as resp:
                assert resp.status == 200, f"{path} returned {resp.status}"
        print("[PASS] Static PWA, /pair (mDNS+IP) & PNG icons (180/192/512) -> 200 OK")

        # 6. Verify files, scroll (no-op), autostart read, and update check
        status, files = request_json(f"{base}/api/files", headers={"X-LanDeck-Token": token})
        assert status == 200 and files["ok"] is True
        status, sc = request_json(
            f"{base}/api/scroll",
            headers={"X-LanDeck-Token": token, "Content-Type": "application/json"},
            data=json.dumps({"delta": 0}).encode("utf-8"),
        )
        assert status == 200 and sc["ok"] is True
        status, auto = request_json(f"{base}/api/local/autostart")
        assert status == 200 and auto["ok"] is True
        status, upd = request_json(f"{base}/api/local/update/check")
        assert status == 200 and upd["current_version"] == APP_VERSION
        print(f"[PASS] /api/files, /api/scroll, /api/local/autostart, /api/local/update/check -> v{upd['current_version']}")

        # 7. Clean up test device so state.json stays spotless
        status, rev = request_json(
            f"{base}/api/devices/{device_id}",
            headers={"X-LanDeck-Token": token},
            method="DELETE",
        )
        assert status == 200 and rev["ok"] is True
        print(f"[PASS] DELETE /api/devices/{device_id} -> cleaned up")

        # 8. Verify 5-failure brute-force 429 lockout (with ZH + EN messages)
        got_429 = False
        for attempt in range(1, 6):
            try:
                request_json(
                    f"{base}/api/auth/pair",
                    headers={"Content-Type": "application/json"},
                    data=json.dumps({"pin": "0000", "device_name": "BadActor"}).encode("utf-8"),
                )
                raise AssertionError("Expected auth failure")
            except urllib.error.HTTPError as e:
                body = json.loads(e.read().decode("utf-8"))
                if attempt < 5:
                    assert e.code == 401, f"Attempt {attempt}: expected 401, got {e.code}"
                else:
                    assert e.code == 429, f"Attempt 5: expected 429, got {e.code}"
                    detail = body.get("detail", {})
                    assert "retry_after" in detail and "detail_en" in detail
                    got_429 = True
        assert got_429
        print("[PASS] 5 failed PIN attempts -> 429 Too Many Requests (ZH + EN)")

        print("\nALL SMOKE TESTS PASSED!")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    main()
