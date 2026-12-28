"""LanDeck v1.2.0 全量接口、活体灵动岛、电源定时关机 mock、剪贴板防回声/权限隔离、Tailscale/ZeroTier 识别与安全冒烟测试。"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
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


def upload_multipart(url: str, filename: str, content: bytes, headers: dict[str, str] | None = None):
    boundary = "----LanDeckSmokeBoundary99112"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: text/plain\r\n\r\n"
    ).encode("utf-8") + content + f"\r\n--{boundary}--\r\n".encode("utf-8")
    req_headers = dict(headers or {})
    req_headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
    return request_json(url, headers=req_headers, data=body, method="POST")


def test_network_classification_unit() -> None:
    """验证 Tailscale (100.64.0.0/10) 与 ZeroTier 虚拟网卡精准识别，并排斥 198.18.* 代理 TUN。"""
    from types import SimpleNamespace
    from server.system_bridge import classify_network_interfaces

    fake_addrs = {
        "WLAN": [SimpleNamespace(family=2, address="192.168.31.88")],
        "Tailscale": [SimpleNamespace(family=2, address="100.98.12.34")],
        "ZeroTier One [abcd]": [SimpleNamespace(family=2, address="10.147.17.9")],
        "FlClash TUN": [SimpleNamespace(family=2, address="198.18.0.1")],
        "Clash Meta": [SimpleNamespace(family=2, address="198.19.0.5")],
        "APIPA": [SimpleNamespace(family=2, address="169.254.12.34")],
        "DownAdapter": [SimpleNamespace(family=2, address="192.168.99.9")],
    }
    fake_stats = {
        "WLAN": SimpleNamespace(isup=True),
        "Tailscale": SimpleNamespace(isup=True),
        "ZeroTier One [abcd]": SimpleNamespace(isup=True),
        "FlClash TUN": SimpleNamespace(isup=True),
        "Clash Meta": SimpleNamespace(isup=True),
        "APIPA": SimpleNamespace(isup=True),
        "DownAdapter": SimpleNamespace(isup=False),
    }
    res = classify_network_interfaces(fake_addrs, fake_stats)
    assert [x["host"] for x in res["tailscale"]] == ["100.98.12.34"]
    assert [x["host"] for x in res["zerotier"]] == ["10.147.17.9"]
    assert [x["host"] for x in res["lan"]] == ["192.168.31.88"]
    all_hosts = [x["host"] for g in res.values() for x in g]
    assert "198.18.0.1" not in all_hosts and "198.19.0.5" not in all_hosts and "169.254.12.34" not in all_hosts
    print("[PASS] Unit: Tailscale (100.64..127.*) / ZeroTier detection & proxy 198.18.* exclusion")


def test_ws_drag_auto_release_unit() -> None:
    """用同进程 Uvicorn + 真实 WebSocket 验证：断线自动释放防卡死、Guest 弹幕 200、定时关机 mock、剪贴板仅推 owner 且防回声。"""
    import threading
    from types import SimpleNamespace
    import uvicorn
    import websockets
    from server import main as sm
    from server import win_control as wc
    from server.system_bridge import system_bridge as sb

    events: list[tuple[str, str]] = []
    power_cmds: list[list[str]] = []
    orig_down, orig_up = wc.mouse_down, wc.mouse_up
    orig_pin = sm.SERVER_PIN
    orig_danmaku_avail = sm.danmaku_engine._available
    orig_danmaku_send = sm.danmaku_engine.send
    orig_run_power = sb._run_power_command
    orig_read_seq = sb._read_clipboard_seq
    orig_get_clip = wc.get_clipboard

    u_port = find_free_port()
    config = uvicorn.Config(sm.app, host="127.0.0.1", port=u_port, log_level="error", log_config=None)
    server = uvicorn.Server(config)

    try:
        wc.mouse_down = lambda button="left": events.append(("down", button))
        wc.mouse_up = lambda button="left": events.append(("up", button))
        sm.SERVER_PIN = "2468"
        sm.danmaku_engine._available = True
        sm.danmaku_engine.send = lambda text, color="#2878E5", size=30: bool(str(text).strip())

        def _fake_power_cmd(cmd: list[str]):
            power_cmds.append(list(cmd))
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        sb._run_power_command = _fake_power_cmd  # type: ignore[method-assign]

        th = threading.Thread(target=server.run, daemon=True)
        th.start()
        u_base = f"http://127.0.0.1:{u_port}"
        for _ in range(40):
            try:
                st, _ = request_json(f"{u_base}/api/health")
                if st == 200:
                    break
            except Exception:
                time.sleep(0.1)

        async def _run_ws_checks() -> None:
            # 1) 验证 mouse_down 后直接断开 WS，后端自动补发 mouse_up("left")
            async with websockets.connect(f"ws://127.0.0.1:{u_port}/ws?pin=2468", proxy=None) as ws:
                info_msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=4))
                assert info_msg["type"] == "server_info" and len(info_msg.get("asset_hash", "")) == 10
                first_msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=4))
                assert first_msg["type"] == "sys_status"
                await ws.send(json.dumps({"type": "mouse_down", "button": "left"}))
                await ws.send(json.dumps({"type": "ping"}))
                pong = json.loads(await asyncio.wait_for(ws.recv(), timeout=4))
                assert pong["type"] == "pong"
            await asyncio.sleep(0.15)
            assert events == [("down", "left"), ("up", "left")], f"Unexpected mouse events: {events}"

            # 2) 验证显式 mouse_down + mouse_up 不会重复补发
            events.clear()
            async with websockets.connect(f"ws://127.0.0.1:{u_port}/ws?pin=2468", proxy=None) as ws:
                await asyncio.wait_for(ws.recv(), timeout=4)  # server_info
                await asyncio.wait_for(ws.recv(), timeout=4)  # sys_status
                await ws.send(json.dumps({"type": "mouse_down", "button": "left"}))
                await ws.send(json.dumps({"type": "mouse_up", "button": "left"}))
                await ws.send(json.dumps({"type": "ping"}))
                await asyncio.wait_for(ws.recv(), timeout=4)
            await asyncio.sleep(0.15)
            assert events == [("down", "left"), ("up", "left")], f"Unexpected explicit events: {events}"

            # 3) 验证定时关机 (mock shutdown) 正确设置/清除 shutdown_at，以及非法参数返回 400
            st_o, o_pair = request_json(
                f"{u_base}/api/auth/pair",
                headers={"Content-Type": "application/json"},
                data=json.dumps({"pin": "2468", "role": "owner", "device_name": "OwnerUnit"}).encode("utf-8"),
            )
            assert st_o == 200 and o_pair["role"] == "owner"
            o_tok, o_id = o_pair["token"], o_pair["device_id"]

            st_sch, r_sch = request_json(
                f"{u_base}/api/system/power",
                headers={"X-LanDeck-Token": o_tok, "Content-Type": "application/json"},
                data=json.dumps({"action": "schedule_shutdown", "minutes": 30}).encode("utf-8"),
            )
            assert st_sch == 200 and r_sch["ok"] is True and isinstance(r_sch["shutdown_at"], int)
            assert sb.get_shutdown_at() == r_sch["shutdown_at"]
            assert any(c[:3] == ["shutdown", "/s", "/t"] and c[3] == "1800" for c in power_cmds)

            st_can, r_can = request_json(
                f"{u_base}/api/system/power",
                headers={"X-LanDeck-Token": o_tok, "Content-Type": "application/json"},
                data=json.dumps({"action": "cancel_shutdown"}).encode("utf-8"),
            )
            assert st_can == 200 and r_can["shutdown_at"] is None and sb.get_shutdown_at() is None
            assert any(c == ["shutdown", "/a"] for c in power_cmds)

            # 4) 验证剪贴板自动推送：防回声过滤 + 严格仅推送给 owner，绝不推给 guest
            st_p, r_pair = request_json(
                f"{u_base}/api/auth/pair",
                headers={"Content-Type": "application/json"},
                data=json.dumps({"pin": "2468", "role": "guest", "device_name": "GuestUnit"}).encode("utf-8"),
            )
            assert st_p == 200 and r_pair["role"] == "guest"
            g_tok, g_id = r_pair["token"], r_pair["device_id"]

            fake_seq = [100]
            fake_clip = ["phone echo text"]
            sb._read_clipboard_seq = lambda: fake_seq[0]  # type: ignore[method-assign]
            wc.get_clipboard = lambda: fake_clip[0]
            sb.mark_phone_clipboard("phone echo text")
            # 模拟手机写入后序号变了但内容相同 -> 必须被回声过滤
            fake_seq[0] = 101
            assert sb.poll_clipboard_change() is None, "Phone echo clipboard was not filtered!"

            # 模拟电脑端新复制内容 -> 必须产出事件，且仅推送给 owner WS
            fake_seq[0] = 102
            fake_clip[0] = "secret pc clipboard token 123"
            evt = sb.poll_clipboard_change()
            assert evt is not None and evt["text"] == "secret pc clipboard token 123"

            async with (
                websockets.connect(f"ws://127.0.0.1:{u_port}/ws?token={o_tok}", proxy=None) as ows,
                websockets.connect(f"ws://127.0.0.1:{u_port}/ws?token={g_tok}", proxy=None) as gws,
            ):
                for sock in (ows, gws):
                    await asyncio.wait_for(sock.recv(), timeout=4)  # server_info
                    await asyncio.wait_for(sock.recv(), timeout=4)  # sys_status
                sent_cnt = await sm._broadcast_owner_ws({"type": "clipboard_update", **evt})
                assert sent_cnt == 1
                o_msg = json.loads(await asyncio.wait_for(ows.recv(), timeout=4))
                assert o_msg["type"] == "clipboard_update" and o_msg["text"] == "secret pc clipboard token 123"
                # 验证 guest 侧发送 ping 后立刻收到 pong，中间没有夹带任何 clipboard_update
                await gws.send(json.dumps({"type": "ping"}))
                g_next = json.loads(await asyncio.wait_for(gws.recv(), timeout=4))
                assert g_next["type"] == "pong", f"Guest unexpectedly received: {g_next}"

                # 5) 验证 guest 调用 /api/danmaku 返回 200，WS mouse_down 返回 403
                events.clear()
                st_dm, r_dm = request_json(
                    f"{u_base}/api/danmaku",
                    headers={"X-LanDeck-Token": g_tok, "Content-Type": "application/json"},
                    data=json.dumps({"text": "smoke guest ok"}).encode("utf-8"),
                )
                assert st_dm == 200 and r_dm["ok"] is True

                await gws.send(json.dumps({"type": "mouse_down", "button": "left"}))
                err_msg = json.loads(await asyncio.wait_for(gws.recv(), timeout=4))
                assert err_msg.get("type") == "error" and err_msg.get("code") == 403
            assert events == [], f"Guest triggered mouse events: {events}"
            sm.state_store.revoke_device(o_id)
            sm.state_store.revoke_device(g_id)

        asyncio.run(_run_ws_checks())
        print("[PASS] Unit: WS drag release, mocked schedule/cancel shutdown, owner-only clipboard push & echo filter, Guest 403")
    finally:
        server.should_exit = True
        wc.mouse_down, wc.mouse_up = orig_down, orig_up
        sm.SERVER_PIN = orig_pin
        sm.danmaku_engine._available = orig_danmaku_avail
        sm.danmaku_engine.send = orig_danmaku_send
        sb._run_power_command = orig_run_power  # type: ignore[method-assign]
        sb._read_clipboard_seq = orig_read_seq  # type: ignore[method-assign]
        wc.get_clipboard = orig_get_clip


async def check_live_ws_telemetry(port: int, owner_token: str, guest_token: str) -> None:
    import websockets

    async with websockets.connect(f"ws://127.0.0.1:{port}/ws?token={owner_token}", proxy=None) as ws:
        info = json.loads(await asyncio.wait_for(ws.recv(), timeout=4))
        assert info["type"] == "server_info" and len(info.get("asset_hash", "")) == 10
        raw = await asyncio.wait_for(ws.recv(), timeout=4)
        msg = json.loads(raw)
        assert msg["type"] == "sys_status"
        data = msg["data"]
        for k in ("cpu_pct", "mem_pct", "mem_used_gb", "mem_total_gb", "battery_pct", "battery_plugged", "active_window", "media_active"):
            assert k in data, f"Missing sys_status key: {k}"

    async with websockets.connect(f"ws://127.0.0.1:{port}/ws?token={guest_token}", proxy=None) as gws:
        await asyncio.wait_for(gws.recv(), timeout=4)  # server_info
        await asyncio.wait_for(gws.recv(), timeout=4)  # sys_status
        await gws.send(json.dumps({"type": "move", "dx": 5, "dy": 5}))
        resp = json.loads(await asyncio.wait_for(gws.recv(), timeout=4))
        assert resp.get("type") == "error" and resp.get("code") == 403


def main() -> None:
    use_exe = len(sys.argv) > 1 and sys.argv[1] == "--exe"
    sys.path.insert(0, str(ROOT))
    from server.updater import APP_VERSION

    assert APP_VERSION == "1.2.0", f"Expected APP_VERSION 1.2.0, got {APP_VERSION}"

    tmp_dir = Path(tempfile.mkdtemp(prefix="landeck_smoke_"))
    tmp_state = tmp_dir / "state.json"
    tmp_uploads = tmp_dir / "uploads"
    tmp_uploads.mkdir(parents=True, exist_ok=True)

    # 先跑内存单元测试（Tailscale/ZeroTier 识别 + WS 防卡死 + 定时关机 mock + 剪贴板仅推 owner）
    os.environ["LANDECK_STATE_PATH"] = str(tmp_state)
    os.environ["LANDECK_UPLOAD_DIR"] = str(tmp_uploads)
    if not use_exe:
        test_network_classification_unit()
        test_ws_drag_auto_release_unit()

    port = find_free_port()
    pin = "2468"
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["LANDECK_STATE_PATH"] = str(tmp_state)
    env["LANDECK_UPLOAD_DIR"] = str(tmp_uploads)

    if use_exe:
        exe_path = ROOT / "dist" / f"LanDeck-v{APP_VERSION}.exe"
        cmd = [
            str(exe_path),
            "--host", "127.0.0.1",
            "--port", str(port),
            "--pin", pin,
            "--no-browser",
            "--no-danmaku",
            "--no-tray",
        ]
        cwd = str(exe_path.parent)
    else:
        cmd = [
            sys.executable,
            str(ROOT / "run.py"),
            "--host", "127.0.0.1",
            "--port", str(port),
            "--pin", pin,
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

        # 1. Verify /api/health v1.2.0, asset_hash, brightness_supported, network_profiles & extended system_status
        assert health["version"] == APP_VERSION, f"Expected v{APP_VERSION}, got {health['version']}"
        asset_hash = health.get("asset_hash", "")
        assert len(asset_hash) == 10, f"Expected 10-char asset_hash, got {asset_hash!r}"
        assert health.get("mdns_host", "").endswith(".local")
        assert isinstance(health.get("brightness_supported"), bool)
        assert isinstance(health.get("network_profiles"), list) and len(health["network_profiles"]) >= 1
        sys_st = health.get("system_status") or {}
        for k in (
            "cpu_pct", "mem_pct", "mem_used_gb", "mem_total_gb", "battery_pct", "battery_plugged",
            "net_down_mbps", "volume_pct", "muted", "mic_active", "mic_app", "mic_muted",
            "brightness_supported", "media", "shutdown_at", "active_window", "media_active",
        ):
            assert k in sys_st, f"Missing /api/health system_status.{k}"
        assert health.get("upload_dir_display") == r"Downloads\LanDeck"
        print(f"[PASS] /api/health v{health['version']} (build {asset_hash}) + system_status & {len(health['network_profiles'])} net profiles")

        # 2. Unauthorized -> 401
        try:
            request_json(f"{base}/api/config")
            raise AssertionError("Expected 401 without credentials")
        except urllib.error.HTTPError as e:
            assert e.code == 401
            print("[PASS] /api/config without credentials -> 401 Unauthorized")

        # 3. Pair Owner
        status, paired = request_json(
            f"{base}/api/auth/pair",
            headers={"Content-Type": "application/json"},
            data=json.dumps({"pin": pin, "device_name": "SmokeTest Owner"}).encode("utf-8"),
        )
        assert status == 200 and paired["ok"] is True and paired["role"] == "owner" and len(paired["token"]) >= 32
        owner_token = paired["token"]
        owner_id = paired["device_id"]
        print(f"[PASS] /api/auth/pair (owner) -> {owner_id}")

        # 4. Pair Guest via /pair?role=guest ticket (verifies QR guest_code never exposes Owner PIN!)
        with NO_PROXY_OPENER.open(f"{base}/pair?role=guest", timeout=5) as resp_gpair:
            pair_guest_html = resp_gpair.read().decode("utf-8")
            assert resp_gpair.status == 200
        m = re.search(r"guest_code=([A-Za-z0-9_\-]+)", pair_guest_html)
        assert m, "Expected guest_code ticket in /pair?role=guest"
        guest_code = m.group(1)

        status, g_paired = request_json(
            f"{base}/api/auth/pair",
            headers={"Content-Type": "application/json"},
            data=json.dumps({"guest_code": guest_code, "device_name": "Roommate iPhone"}).encode("utf-8"),
        )
        assert status == 200 and g_paired["ok"] is True and g_paired["role"] == "guest"
        guest_token = g_paired["token"]
        guest_id = g_paired["device_id"]
        print(f"[PASS] /pair?role=guest -> guest_code paired as role=guest ({guest_id})")

        # 5. Verify Guest RBAC: allowed (/api/config, /api/files, /api/danmaku non-403), blocked (403 on action/clipboard/type/scroll/devices)
        status, g_cfg = request_json(f"{base}/api/config", headers={"X-LanDeck-Token": guest_token})
        assert status == 200 and g_cfg["role"] == "guest" and g_cfg["categories"] == []
        for method, path, payload in (
            ("POST", "/api/action", {"quick": "volume_mute"}),
            ("GET", "/api/clipboard", None),
            ("POST", "/api/clipboard", {"text": "hack"}),
            ("POST", "/api/type", {"text": "hack"}),
            ("POST", "/api/scroll", {"delta": 40}),
            ("GET", "/api/devices", None),
            ("POST", "/api/system/power", {"action": "lock"}),
            ("POST", "/api/system/volume", {"level": 50}),
            ("POST", "/api/system/mic-mute", {"muted": True}),
            ("POST", "/api/system/brightness", {"level": 50}),
            ("POST", "/api/media/control", {"action": "play_pause"}),
        ):
            try:
                request_json(
                    f"{base}{path}",
                    headers={"X-LanDeck-Token": guest_token, "Content-Type": "application/json"},
                    data=json.dumps(payload).encode("utf-8") if payload is not None else None,
                    method=method,
                )
                raise AssertionError(f"Guest should get 403 on {method} {path}")
            except urllib.error.HTTPError as e:
                assert e.code == 403, f"Expected 403 for guest on {method} {path}, got {e.code}"
        print("[PASS] Guest RBAC strictly blocks all owner endpoints (incl. power/volume/mic/brightness/media) with 403")

        # 5B. Verify Owner invalid parameters -> 400/422 on v1.2.0 hardware & power endpoints
        for path, bad_payload in (
            ("/api/system/volume", {"level": 150}),
            ("/api/system/brightness", {"level": 120}),
            ("/api/system/power", {"action": "schedule_shutdown", "minutes": 0}),
            ("/api/system/power", {"action": "illegal_cmd"}),
            ("/api/media/control", {"action": "invalid_media_cmd"}),
        ):
            try:
                request_json(
                    f"{base}{path}",
                    headers={"X-LanDeck-Token": owner_token, "Content-Type": "application/json"},
                    data=json.dumps(bad_payload).encode("utf-8"),
                    method="POST",
                )
                raise AssertionError(f"Expected 400/422 on {path} with {bad_payload}")
            except urllib.error.HTTPError as e:
                assert e.code in (400, 422), f"Expected 400/422 on {path}, got {e.code}"
        print("[PASS] Owner input validation rejects out-of-range volume/brightness/power/media params (400/422)")

        # 6. Verify Live WS sys_status push & Guest WS 403 block
        asyncio.run(check_live_ws_telemetry(port, owner_token, guest_token))
        print("[PASS] Live WebSocket sys_status push & Guest WS 403 interception")

        # 7. Verify path-traversal upload sanitization (../../evil.txt -> UPLOAD_DIR/evil.txt)
        status, up_res = upload_multipart(
            f"{base}/api/upload",
            "../../evil.txt",
            b"safe payload",
            headers={"X-LanDeck-Token": guest_token},
        )
        assert status == 200 and up_res["ok"] is True and up_res["filename"] == "evil.txt"
        saved_file = tmp_uploads / "evil.txt"
        assert saved_file.is_file() and saved_file.read_bytes() == b"safe payload"
        assert not (tmp_uploads.parent / "evil.txt").exists()
        assert not (tmp_uploads.parent.parent / "evil.txt").exists()
        print("[PASS] /api/upload '../../evil.txt' sanitized safely into UPLOAD_DIR/evil.txt")

        # 8. Verify owner /api/config, native icon, anti-cache headers & dynamic asset_hash injection
        status, cfg = request_json(f"{base}/api/config", headers={"X-LanDeck-Token": owner_token})
        total_btns = sum(len(c.get("buttons", [])) for c in cfg["categories"])
        assert status == 200 and cfg["role"] == "owner" and total_btns >= 32 and cfg.get("asset_hash") == asset_hash

        req_icon = urllib.request.Request(f"{base}/api/app-icon/edge", headers={"X-LanDeck-Token": owner_token})
        with NO_PROXY_OPENER.open(req_icon, timeout=5) as resp_icon:
            assert resp_icon.status == 200 and resp_icon.read().startswith(b"\x89PNG")

        with NO_PROXY_OPENER.open(f"{base}/", timeout=5) as resp_idx:
            idx_html = resp_idx.read().decode("utf-8")
            assert resp_idx.status == 200
            assert f'content="{asset_hash}"' in idx_html
            assert f"/static/app.js?v={asset_hash}" in idx_html
            assert f"/static/style.css?v={asset_hash}" in idx_html
            assert "no-store" in (resp_idx.headers.get("Cache-Control") or "")
            assert not resp_idx.headers.get("ETag") and not resp_idx.headers.get("Last-Modified")

        with NO_PROXY_OPENER.open(f"{base}/static/app.js", timeout=5) as resp_js:
            assert resp_js.status == 200
            assert "no-store" in (resp_js.headers.get("Cache-Control") or "")
            assert not resp_js.headers.get("ETag") and not resp_js.headers.get("Last-Modified")

        with NO_PROXY_OPENER.open(f"{base}/manifest.json", timeout=5) as resp_mf:
            mf_data = json.loads(resp_mf.read().decode("utf-8"))
            assert resp_mf.status == 200 and mf_data.get("start_url") == f"/?v={asset_hash}"

        for path in ("/pair", "/pair?mode=ip", "/static/style.css", "/static/icon.svg"):
            with NO_PROXY_OPENER.open(f"{base}{path}", timeout=5) as resp:
                assert resp.status == 200, f"{path} returned {resp.status}"

        status, role_res = request_json(
            f"{base}/api/local/devices/{guest_id}/role",
            headers={"Content-Type": "application/json"},
            data=json.dumps({"role": "owner"}).encode("utf-8"),
        )
        assert status == 200 and role_res["device"]["role"] == "owner"

        status, sec_res = request_json(
            f"{base}/api/local/security-settings",
            headers={"Content-Type": "application/json"},
            data=json.dumps({"auto_open_upload_dir": True}).encode("utf-8"),
        )
        assert status == 200 and sec_res["settings"]["auto_open_upload_dir"] is True

        status, logs_res = request_json(f"{base}/api/local/security-logs")
        assert status == 200 and len(logs_res["logs"]) >= 3
        print(f"[PASS] Owner config, icon, static assets, role switch & {len(logs_res['logs'])} security logs")

        # 9. Verify POST /api/local/revoke-all clears devices, rotates PIN & immediately invalidates old tokens (401)
        status, rev_all = request_json(f"{base}/api/local/revoke-all", method="POST")
        assert status == 200 and rev_all["ok"] is True and rev_all["pin"] != pin and len(rev_all["pin"]) == 4

        for old_tok in (owner_token, guest_token):
            try:
                request_json(f"{base}/api/config", headers={"X-LanDeck-Token": old_tok})
                raise AssertionError("Old token should return 401 after revoke-all")
            except urllib.error.HTTPError as e:
                assert e.code == 401

        # Verify rotated PIN works cleanly (and resets 127.0.0.1 failure count before 429 test)
        status, re_paired = request_json(
            f"{base}/api/auth/pair",
            headers={"Content-Type": "application/json"},
            data=json.dumps({"pin": rev_all["pin"], "device_name": "PostResetOwner"}).encode("utf-8"),
        )
        assert status == 200 and re_paired["ok"] is True
        print(f"[PASS] POST /api/local/revoke-all -> new PIN {rev_all['pin']} works, old tokens immediately 401")

        # 10. Verify 5-failure 429 lockout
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
                    assert e.code == 401
                else:
                    assert e.code == 429 and "retry_after" in body.get("detail", {})
                    got_429 = True
        assert got_429
        print("[PASS] 5 failed PIN attempts -> 429 Too Many Requests")

        print("\nALL v1.2.0 SMOKE TESTS PASSED!")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
