"""Tests for local HTTP daemon auth, CORS, extension handshake, push/recall, and MCP server."""

from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from gemini_hub.config import HubConfig
from gemini_hub.daemon import GeminiHubDaemon
from gemini_hub.mcp_server import GeminiHubMCPHandler


def _http_request(
    url: str,
    method: str = "GET",
    body: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], dict[str, Any]]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req_headers = {"Content-Type": "application/json", **(headers or {})}
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=3) as resp:
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            payload = json.loads(resp.read().decode("utf-8") or "{}")
            return resp.status, resp_headers, payload
    except urllib.error.HTTPError as err:
        resp_headers = {k.lower(): v for k, v in err.headers.items()}
        raw = err.read().decode("utf-8") or "{}"
        return err.code, resp_headers, json.loads(raw)


def test_daemon_auth_cors_handshake_push_and_recall(isolated_hub_env: dict[str, Path]) -> None:
    hub_dir = isolated_hub_env["hub_dir"]
    cfg = HubConfig(
        language="zh-CN",
        storage_mode="local_sync",
        hub_dir=str(hub_dir),
        notifications_enabled=False,
    )
    cfg.save()

    daemon = GeminiHubDaemon(
        cfg,
        host="127.0.0.1",
        port=0,  # OS-assigned ephemeral free port
        enable_hotkey=False,
        enable_poll=False,
    )
    daemon.start_background()
    base_url = f"http://127.0.0.1:{daemon.bound_port}"

    try:
        # 1. Public health check
        code, hdrs, health = _http_request(
            f"{base_url}/api/v1/health",
            headers={"Origin": "chrome-extension://abcdefghijklmnop"},
        )
        assert code == 200
        assert health["ok"] is True
        assert health["unread_count"] == 0
        assert hdrs.get("access-control-allow-origin") == "chrome-extension://abcdefghijklmnop"

        # 2. CORS protection: untrusted web origin MUST be blocked with 403
        code_evil, hdrs_evil, _ = _http_request(
            f"{base_url}/api/v1/health",
            headers={"Origin": "https://malicious.example.com"},
        )
        assert code_evil == 403
        assert "access-control-allow-origin" not in hdrs_evil

        # 3. Unauthenticated POST /api/v1/inbox MUST return 401
        code_unauth, _, _ = _http_request(
            f"{base_url}/api/v1/inbox",
            method="POST",
            body={"content": "unauthorized attempt"},
        )
        assert code_unauth == 401

        # 4. Chrome MV3 extension handshake obtains valid Bearer token
        code_hs, _, hs_body = _http_request(
            f"{base_url}/api/v1/handshake",
            method="POST",
            body={},
            headers={
                "Origin": "chrome-extension://abcdefghijklmnop",
                "X-Gemini-Hub-Client": "mv3-extension",
            },
        )
        assert code_hs == 200
        token = hs_body["token"]
        assert token == cfg.auth_token

        # Non-extension origin cannot steal handshake token without auth
        code_bad_hs, _, _ = _http_request(
            f"{base_url}/api/v1/handshake",
            method="POST",
            body={},
            headers={"Origin": "https://gemini.google.com"},
        )
        assert code_bad_hs == 401

        # 5. Authenticated push to /api/v1/inbox
        auth_headers = {"Authorization": f"Bearer {token}"}
        code_push, _, push_res = _http_request(
            f"{base_url}/api/v1/inbox",
            method="POST",
            body={
                "content": "Use fixed Google Doc File ID to avoid Drive indexing lag.",
                "note": "Apply to Phase 3",
                "title": "Gemini Architecture Chat",
                "source_url": "https://gemini.google.com/app/xyz",
                "workspace_hint": "Gemini_Hub",
            },
            headers=auth_headers,
        )
        assert code_push == 201
        assert push_res["unread_count"] == 1

        # 6. Authenticated recall withdraws the unread note and returns its content
        code_rec, _, rec_res = _http_request(
            f"{base_url}/api/v1/recall",
            method="POST",
            body={},
            headers=auth_headers,
        )
        assert code_rec == 200
        assert rec_res["recalled"] is True
        assert "Use fixed Google Doc File ID" in rec_res["note"]["content"]
        assert rec_res["unread_count"] == 0

        # Second recall when inbox is empty returns recalled=False gracefully
        code_rec2, _, rec_res2 = _http_request(
            f"{base_url}/api/v1/recall",
            method="POST",
            body={},
            headers=auth_headers,
        )
        assert code_rec2 == 200
        assert rec_res2["recalled"] is False
    finally:
        daemon.stop()


def test_mcp_server_jsonrpc_tools_roundtrip(isolated_hub_env: dict[str, Path]) -> None:
    hub_dir = isolated_hub_env["hub_dir"]
    cfg = HubConfig(language="en", storage_mode="local_sync", hub_dir=str(hub_dir))
    cfg.save()

    mcp = GeminiHubMCPHandler(config=cfg)

    # 1. initialize & notification
    init_resp = mcp.handle_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init_resp is not None
    assert init_resp["result"]["serverInfo"]["name"] == "gemini-hub"
    assert mcp.handle_jsonrpc({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None

    # 2. tools/list exposes save_handoff, get_now_context, list_inbox
    list_resp = mcp.handle_jsonrpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert list_resp is not None
    tool_names = {t_spec["name"] for t_spec in list_resp["result"]["tools"]}
    assert {"save_handoff", "get_now_context", "list_inbox"}.issubset(tool_names)

    # 3. save_handoff -> whiteboard + get_now_context
    wb_resp = mcp.handle_jsonrpc(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "save_handoff",
                "arguments": {
                    "summary": "Completed MCP server implementation.",
                    "workspace": "Gemini_Hub",
                    "user_goal": "Support Claude Code & Gemini Desktop MCP",
                    "target": "whiteboard",
                },
            },
        }
    )
    assert wb_resp is not None and wb_resp["result"]["isError"] is False

    ctx_resp = mcp.handle_jsonrpc(
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "get_now_context", "arguments": {}},
        }
    )
    assert ctx_resp is not None
    ctx_data = json.loads(ctx_resp["result"]["content"][0]["text"])
    assert len(ctx_data["entries"]) == 1
    assert "Completed MCP server implementation." in ctx_data["entries"][0]["summary_points"]

    # 4. save_handoff -> inbox + list_inbox(consume=True)
    mcp.handle_jsonrpc(
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {
                "name": "save_handoff",
                "arguments": {
                    "summary": "Please check edge cases in hooks.py",
                    "workspace": "Gemini_Hub",
                    "target": "inbox",
                },
            },
        }
    )
    inbox_resp = mcp.handle_jsonrpc(
        {
            "jsonrpc": "2.0",
            "id": 6,
            "method": "tools/call",
            "params": {"name": "list_inbox", "arguments": {"consume": True}},
        }
    )
    assert inbox_resp is not None
    inbox_data = json.loads(inbox_resp["result"]["content"][0]["text"])
    assert inbox_data["count"] == 1
    assert inbox_data["consumed"] is True
    assert inbox_data["notes"][0]["content"] == "Please check edge cases in hooks.py"

    with pytest.raises(ValueError, match="Unknown MCP tool"):
        mcp.call_tool("non_existent_tool", {})


def test_daemon_authenticated_shutdown_and_browser_origin_block(
    isolated_hub_env: dict[str, Path],
) -> None:
    from gemini_hub.daemon import GeminiHubDaemon, probe_running_daemon, stop_running_daemon

    hub_dir = isolated_hub_env["hub_dir"]
    cfg = HubConfig(
        language="zh-CN",
        storage_mode="local_sync",
        hub_dir=str(hub_dir),
        notifications_enabled=False,
    )
    cfg.save()

    daemon = GeminiHubDaemon(cfg, host="127.0.0.1", port=0, enable_hotkey=False, enable_poll=False)
    daemon.start_background()
    port = daemon.bound_port
    base_url = f"http://127.0.0.1:{port}"

    try:
        health = probe_running_daemon("127.0.0.1", port)
        assert health is not None and isinstance(health["pid"], int)

        # Browser/extension Origin cannot trigger /api/v1/shutdown even with token
        code_forbid, _, _ = _http_request(
            f"{base_url}/api/v1/shutdown",
            method="POST",
            body={},
            headers={
                "Origin": "chrome-extension://abcdefghijklmnop",
                "Authorization": f"Bearer {cfg.auth_token}",
            },
        )
        assert code_forbid == 403

        # Local CLI stop_running_daemon shuts it down cleanly
        assert stop_running_daemon(cfg, host="127.0.0.1", port=port) is True
        assert probe_running_daemon("127.0.0.1", port, timeout=0.2) is None
    finally:
        daemon.stop()


def test_daemon_post_rejections_drain_multi_kb_body_without_winsock_rst(
    isolated_hub_env: dict[str, Path],
) -> None:
    """Regression test: repeated 401/403/200 POST requests with multi-KB bodies must drain
    bounded Content-Length bytes before closing so Windows Winsock never raises WinError 10053/10054."""
    hub_dir = isolated_hub_env["hub_dir"]
    cfg = HubConfig(
        language="en",
        storage_mode="local_sync",
        hub_dir=str(hub_dir),
        notifications_enabled=False,
    )
    cfg.save()

    daemon = GeminiHubDaemon(cfg, host="127.0.0.1", port=0, enable_hotkey=False, enable_poll=False)
    daemon.start_background()
    base_url = f"http://127.0.0.1:{daemon.bound_port}"
    multi_kb_body = {"content": "A" * 8192, "title": "Winsock RST Probe"}

    try:
        rejection_cases: list[tuple[str, dict[str, str] | None, int, bool, int]] = [
            # (route, headers, expected_status, expected_ok, repeat_count)
            ("/api/v1/inbox", None, 401, False, 50),
            ("/api/v1/handshake", {"Origin": "https://gemini.google.com"}, 401, False, 50),
            (
                "/api/v1/inbox",
                {
                    "Origin": "https://malicious.example.com",
                    "Authorization": f"Bearer {cfg.auth_token}",
                },
                403,
                False,
                50,
            ),
            ("/api/v1/recall", None, 401, False, 1),
            (
                "/api/v1/shutdown",
                {
                    "Origin": "chrome-extension://abcdefghijklmnop",
                    "Authorization": f"Bearer {cfg.auth_token}",
                },
                403,
                False,
                1,
            ),
            ("/api/v1/shutdown", None, 401, False, 1),
            (
                "/api/v1/handshake",
                {
                    "Origin": "chrome-extension://abcdefghijklmnop",
                    "X-Gemini-Hub-Client": "mv3-extension",
                },
                200,
                True,
                1,
            ),
            ("/api/v1/recall", {"Authorization": f"Bearer {cfg.auth_token}"}, 200, True, 1),
        ]

        for route, hdrs, expected_status, expected_ok, repeats in rejection_cases:
            for _ in range(repeats):
                code, _, payload = _http_request(
                    f"{base_url}{route}",
                    method="POST",
                    body=multi_kb_body,
                    headers=hdrs,
                )
                assert code == expected_status
                assert payload["ok"] is expected_ok
    finally:
        daemon.stop()


def _raw_http_exchange(port: int, raw_request: bytes, *, close_write: bool = False) -> bytes:
    with socket.create_connection(("127.0.0.1", port), timeout=3.0) as sock:
        sock.sendall(raw_request)
        if close_write:
            sock.shutdown(socket.SHUT_WR)
        chunks: list[bytes] = []
        while True:
            part = sock.recv(4096)
            if not part:
                break
            chunks.append(part)
        return b"".join(chunks)


def test_daemon_drain_handles_invalid_oversized_and_truncated_bodies(
    isolated_hub_env: dict[str, Path],
) -> None:
    """Verify bounded drain skips >MAX_BODY_BYTES or invalid Content-Length and survives early EOF."""
    hub_dir = isolated_hub_env["hub_dir"]
    cfg = HubConfig(
        language="en",
        storage_mode="local_sync",
        hub_dir=str(hub_dir),
        notifications_enabled=False,
    )
    cfg.save()

    daemon = GeminiHubDaemon(cfg, host="127.0.0.1", port=0, enable_hotkey=False, enable_poll=False)
    daemon.start_background()
    port = daemon.bound_port

    try:
        # 1. Oversized Content-Length (> MAX_BODY_BYTES) on unauthenticated POST returns 401 immediately
        raw_oversized = (
            b"POST /api/v1/inbox HTTP/1.0\r\n"
            b"Host: 127.0.0.1\r\n"
            b"Content-Length: 9999999\r\n"
            b"\r\n"
        )
        resp_oversized = _raw_http_exchange(port, raw_oversized)
        assert b"401 Unauthorized" in resp_oversized

        # 2. Negative or non-numeric Content-Length on authenticated POST returns 400 cleanly
        for bad_len in (b"-5", b"not-a-number"):
            raw_bad = (
                b"POST /api/v1/inbox HTTP/1.0\r\n"
                b"Host: 127.0.0.1\r\n"
                b"Authorization: Bearer " + cfg.auth_token.encode("ascii") + b"\r\n"
                b"Content-Length: " + bad_len + b"\r\n"
                b"\r\n"
            )
            resp_bad = _raw_http_exchange(port, raw_bad)
            assert b"400 Bad Request" in resp_bad
            assert b"Invalid Content-Length" in resp_bad

        # 3. Truncated body (EOF before declared Content-Length) returns 401 cleanly
        raw_trunc = (
            b"POST /api/v1/inbox HTTP/1.0\r\n"
            b"Host: 127.0.0.1\r\n"
            b"Content-Length: 8192\r\n"
            b"\r\n"
            + b"Z" * 128
        )
        resp_trunc = _raw_http_exchange(port, raw_trunc, close_write=True)
        assert b"401 Unauthorized" in resp_trunc
    finally:
        daemon.stop()

