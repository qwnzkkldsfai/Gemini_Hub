"""Local loopback HTTP API daemon (127.0.0.1:18765), hotkey listener & Drive API poller."""

from __future__ import annotations

import hmac
import json
import os
import signal
import sys
import threading
import time
import urllib.error
import urllib.request
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from gemini_hub import __version__
from gemini_hub.config import HubConfig
from gemini_hub.gdocs_writer import GDocsWhiteboardWriter, build_google_services
from gemini_hub.i18n import t
from gemini_hub.platform import HotkeyStatus, PlatformAdapter, get_platform_adapter
from gemini_hub.storage import PureAPIBackend, RegistryManager, create_storage_backend

MAX_BODY_BYTES = 2 * 1024 * 1024  # 2 MiB max payload
_DRAIN_CHUNK_BYTES = 64 * 1024
_DRAIN_SOCKET_TIMEOUT_SECONDS = 2.0


def is_origin_allowed(origin: str | None) -> bool:
    """Allow local CLI (no Origin), browser extensions, and gemini.google.com; block random sites."""
    if not origin:
        return True
    low = origin.strip().lower()
    if low.startswith("chrome-extension://") or low.startswith("moz-extension://"):
        return True
    if low == "https://gemini.google.com":
        return True
    return False


def is_extension_origin(origin: str | None) -> bool:
    if not origin:
        return False
    low = origin.strip().lower()
    return low.startswith("chrome-extension://") or low.startswith("moz-extension://")


class GeminiHubHTTPServer(ThreadingHTTPServer):
    """ThreadingHTTPServer carrying daemon runtime state."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        config: HubConfig,
        adapter: PlatformAdapter | None = None,
        drive_service: Any = None,
    ) -> None:
        self.hub_config = config
        self.adapter = adapter or get_platform_adapter()
        self.drive_service = drive_service
        self.backend = create_storage_backend(config, drive_service=drive_service)
        self.backend.ensure_layout()
        self._lock = threading.Lock()
        super().__init__(server_address, GeminiHubRequestHandler)


class GeminiHubRequestHandler(BaseHTTPRequestHandler):
    """REST handler for /api/v1/{health,handshake,inbox,recall,context}."""

    server: GeminiHubHTTPServer  # type: ignore[assignment]

    def parse_request(self) -> bool:
        self._body_consumed = False
        return super().parse_request()

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        # Silence default stderr access logs to keep daemon quiet
        return

    def _cors_headers(self) -> dict[str, str]:
        origin = self.headers.get("Origin")
        if origin and is_origin_allowed(origin):
            return {
                "Access-Control-Allow-Origin": origin,
                "Vary": "Origin",
                "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
                "Access-Control-Allow-Headers": "Content-Type, Authorization, X-Gemini-Hub-Token, X-Gemini-Hub-Client",
                "Access-Control-Max-Age": "3600",
            }
        return {}

    def _parse_content_length(self) -> int | None:
        """Return non-negative Content-Length, or None when malformed/conflicting."""
        get_all = getattr(self.headers, "get_all", None)
        if callable(get_all):
            raw_values = get_all("Content-Length") or []
        else:
            val = self.headers.get("Content-Length")
            raw_values = [val] if val is not None else []
        if not raw_values:
            return 0
        cleaned = {str(v).strip() for v in raw_values}
        if len(cleaned) != 1:
            return None
        raw = next(iter(cleaned))
        if not raw:
            return 0
        try:
            length = int(raw)
        except ValueError:
            return None
        if length < 0:
            return None
        return length

    def _drain_request_body(self) -> None:
        """Drain bounded unread request body bytes before closing/responding to prevent Winsock RST."""
        if getattr(self, "_body_consumed", False):
            return
        self._body_consumed = True

        if self.headers.get("Transfer-Encoding"):
            self.close_connection = True
            return

        length = self._parse_content_length()
        if length is None or length > MAX_BODY_BYTES:
            self.close_connection = True
            return
        if length == 0:
            return

        rfile = getattr(self, "rfile", None)
        if rfile is None:
            return

        conn = getattr(self, "connection", None)
        prev_timeout: float | None = None
        timeout_overridden = False
        if conn is not None and hasattr(conn, "gettimeout") and hasattr(conn, "settimeout"):
            try:
                prev_timeout = conn.gettimeout()
                if prev_timeout is None or prev_timeout > _DRAIN_SOCKET_TIMEOUT_SECONDS:
                    conn.settimeout(_DRAIN_SOCKET_TIMEOUT_SECONDS)
                    timeout_overridden = True
            except OSError:
                pass

        remaining = length
        try:
            while remaining > 0:
                chunk = rfile.read(min(remaining, _DRAIN_CHUNK_BYTES))
                if not chunk:
                    self.close_connection = True
                    break
                remaining -= len(chunk)
        except (TimeoutError, OSError):
            self.close_connection = True
        finally:
            if timeout_overridden and conn is not None:
                try:
                    conn.settimeout(prev_timeout)
                except OSError:
                    pass

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        self._drain_request_body()
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        for k, v in self._cors_headers().items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(raw)

    def _check_origin(self) -> bool:
        origin = self.headers.get("Origin")
        if not is_origin_allowed(origin):
            self._send_json(
                HTTPStatus.FORBIDDEN,
                {"ok": False, "error": "Origin not allowed"},
            )
            return False
        return True

    def _extract_token(self) -> str:
        auth = self.headers.get("Authorization", "").strip()
        if auth.lower().startswith("bearer "):
            return auth[7:].strip()
        return self.headers.get("X-Gemini-Hub-Token", "").strip()

    def _require_auth(self) -> bool:
        provided = self._extract_token()
        expected = self.server.hub_config.auth_token
        if not provided or not hmac.compare_digest(provided, expected):
            self._send_json(
                HTTPStatus.UNAUTHORIZED,
                {"ok": False, "error": "Unauthorized: missing or invalid token"},
            )
            return False
        return True

    def _read_json_body(self) -> dict[str, Any] | None:
        length = self._parse_content_length()
        if length is None:
            self.close_connection = True
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Invalid Content-Length"})
            return None

        if length > MAX_BODY_BYTES:
            self.close_connection = True
            self._send_json(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                {"ok": False, "error": "Payload too large"},
            )
            return None

        self._body_consumed = True
        raw = self.rfile.read(length) if length > 0 else b"{}"
        if length > 0 and len(raw) < length:
            self.close_connection = True
        try:
            parsed = json.loads(raw.decode("utf-8"))
            if not isinstance(parsed, dict):
                raise ValueError("JSON root must be object")
            return parsed
        except Exception:
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Invalid JSON body"})
            return None

    def do_OPTIONS(self) -> None:
        if not self._check_origin():
            return
        self._drain_request_body()
        self.send_response(HTTPStatus.NO_CONTENT)
        for k, v in self._cors_headers().items():
            self.send_header(k, v)
        self.end_headers()

    def do_GET(self) -> None:
        if not self._check_origin():
            return
        route = urlparse(self.path).path.rstrip("/")
        cfg = self.server.hub_config
        backend = self.server.backend

        if route == "/api/v1/health":
            reg = RegistryManager(backend.state_dir).load()
            unread = len(backend.list_unread_notes())
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "status": "ok",
                    "pid": os.getpid(),
                    "version": __version__,
                    "device_name": cfg.device_name,
                    "language": cfg.language,
                    "storage_mode": backend.mode_name,
                    "unread_count": unread,
                    "now_doc_url": reg.now_doc_url,
                    "now_doc_title": reg.now_doc_title or t("now_doc_title", lang=cfg.language),
                },
            )
            return

        if route == "/api/v1/context":
            if not self._require_auth():
                return
            reg = RegistryManager(backend.state_dir).load()
            writer = GDocsWhiteboardWriter(
                state_dir=backend.state_dir,
                rolling_window_size=cfg.rolling_window_size,
                lang=cfg.language,
            )
            entries = [e.to_dict() for e in writer.load_window_entries("__now__")]
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "now_doc_url": reg.now_doc_url,
                    "entries": entries,
                },
            )
            return

        if route == "/api/v1/clipboard":
            if not self._require_auth():
                return
            clip_text = self.server.adapter.get_clipboard_text()
            # Cap clipboard payload at 100k chars so massive clipboard dumps never stall popup UI
            if len(clip_text) > 100_000:
                clip_text = clip_text[:100_000] + "\n...[truncated at 100,000 chars]"
            self._send_json(
                HTTPStatus.OK,
                {"ok": True, "text": clip_text},
            )
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Not found"})

    def do_POST(self) -> None:
        if not self._check_origin():
            return
        route = urlparse(self.path).path.rstrip("/")
        cfg = self.server.hub_config
        backend = self.server.backend

        if route == "/api/v1/handshake":
            origin = self.headers.get("Origin")
            client_hdr = self.headers.get("X-Gemini-Hub-Client", "")
            # Only trusted browser extensions (chrome-extension:// / moz-extension://)
            # or already-authenticated local clients can perform automatic token handshake.
            if not (is_extension_origin(origin) and client_hdr == "mv3-extension"):
                if not self._require_auth():
                    return
            reg = RegistryManager(backend.state_dir).load()
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "token": cfg.auth_token,
                    "device_name": cfg.device_name,
                    "language": cfg.language,
                    "now_doc_url": reg.now_doc_url,
                },
            )
            return

        if route == "/api/v1/inbox":
            if not self._require_auth():
                return
            body = self._read_json_body()
            if body is None:
                return

            content = str(body.get("content") or "").strip()
            user_note = str(body.get("note") or "").strip()
            page_title = str(body.get("title") or "").strip()
            source_url = str(body.get("source_url") or body.get("url") or "").strip()
            surface = str(body.get("source_surface") or "chrome_extension").strip()
            workspace_hint = str(body.get("workspace_hint") or "").strip()

            sections: list[str] = []
            if page_title:
                sections.append(f"### {page_title}")
            if user_note:
                sections.append(f"> {user_note}")
            if content:
                sections.append(content)
            combined = "\n\n".join(sections).strip()

            if not combined:
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"ok": False, "error": "Note content must not be empty"},
                )
                return

            with self.server._lock:
                note = backend.push_note(
                    combined,
                    source_device=cfg.device_name,
                    source_surface=surface,
                    source_url=source_url,
                    workspace_hint=workspace_hint,
                )
                unread = len(backend.list_unread_notes())

            if cfg.notifications_enabled:
                self.server.adapter.notify(
                    t("notify_pushed_title", lang=cfg.language),
                    t("notify_pushed_body", lang=cfg.language, chars=len(note.content)),
                )

            self._send_json(
                HTTPStatus.CREATED,
                {
                    "ok": True,
                    "note": {
                        "id": note.note_id,
                        "created_at": note.created_at,
                        "chars": len(note.content),
                    },
                    "unread_count": unread,
                },
            )
            return

        if route == "/api/v1/recall":
            if not self._require_auth():
                return
            with self.server._lock:
                recalled = backend.recall_latest_note()
                unread = len(backend.list_unread_notes())

            if recalled is None:
                self._send_json(
                    HTTPStatus.OK,
                    {"ok": True, "recalled": False, "note": None, "unread_count": unread},
                )
                return

            if cfg.notifications_enabled:
                self.server.adapter.notify(
                    t("notify_pushed_title", lang=cfg.language),
                    t("notify_recalled_body", lang=cfg.language),
                )

            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "recalled": True,
                    "note": {
                        "id": recalled.note_id,
                        "created_at": recalled.created_at,
                        "source_url": recalled.source_url,
                        "workspace_hint": recalled.workspace_hint,
                        "content": recalled.content,
                    },
                    "unread_count": unread,
                },
            )
            return

        if route == "/api/v1/shutdown":
            # Disallow browser origins from shutting down the local daemon
            if self.headers.get("Origin"):
                self._send_json(HTTPStatus.FORBIDDEN, {"ok": False, "error": "Shutdown from browser forbidden"})
                return
            if not self._require_auth():
                return
            self._send_json(HTTPStatus.OK, {"ok": True, "status": "stopping", "pid": os.getpid()})
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Not found"})


class GeminiHubDaemon:
    """Lifecycle wrapper managing HTTP server, hotkey listener, and PureAPIBackend poller."""

    def __init__(
        self,
        config: HubConfig,
        host: str | None = None,
        port: int | None = None,
        adapter: PlatformAdapter | None = None,
        drive_service: Any = None,
        enable_hotkey: bool = True,
        enable_poll: bool = True,
    ) -> None:
        self.config = config
        self.host = host or config.daemon_host
        self.port = port if port is not None else config.daemon_port
        self.adapter = adapter or get_platform_adapter()
        self.enable_hotkey = enable_hotkey
        self.enable_poll = enable_poll

        if drive_service is None and config.storage_mode == "pure_api" and config.token_path.is_file():
            try:
                drive_service, _ = build_google_services(config, interactive=False)
            except Exception:
                drive_service = None

        self.httpd = GeminiHubHTTPServer(
            (self.host, self.port),
            config=config,
            adapter=self.adapter,
            drive_service=drive_service,
        )
        self.bound_port = int(self.httpd.server_address[1])
        self._stop_event = threading.Event()
        self._http_thread: threading.Thread | None = None
        self._poll_thread: threading.Thread | None = None
        self.hotkey_status: HotkeyStatus | None = None
        self.paste_hotkey_status: HotkeyStatus | None = None

    def _on_global_hotkey(self) -> None:
        clip = self.adapter.get_clipboard_text().strip()
        if not clip:
            return
        with self.httpd._lock:
            note = self.httpd.backend.push_note(
                clip,
                source_device=self.config.device_name,
                source_surface="clipboard_hotkey",
            )
        if self.config.notifications_enabled:
            self.adapter.notify(
                t("notify_pushed_title", lang=self.config.language),
                t("notify_pushed_body", lang=self.config.language, chars=len(note.content)),
            )

    def _on_paste_context_hotkey(self) -> None:
        """Copy latest Antigravity handoff context to clipboard and auto-paste into active input box."""
        writer = GDocsWhiteboardWriter(
            state_dir=self.httpd.backend.state_dir,
            rolling_window_size=self.config.rolling_window_size,
            lang=self.config.language,
        )
        entries = writer.load_window_entries("__now__")
        if not entries:
            return
        latest = entries[0]
        header = (
            f"[Antigravity 最新上下文 — {latest.workspace_name} ({latest.timestamp})]"
            if self.config.language == "zh-CN"
            else f"[Antigravity Context — {latest.workspace_name} ({latest.timestamp})]"
        )
        lines = ["<antigravity_context>", header]
        if latest.user_goal:
            lines.append(f"- Recent Context: {latest.user_goal}")
        if latest.modified_files:
            lines.append(f"- Files: {', '.join(latest.modified_files)}")
        if latest.summary_points:
            lines.append(f"- Progress: {' | '.join(latest.summary_points)}")
        if latest.focus_points:
            lines.append(f"- Focus: {' | '.join(latest.focus_points)}")
        lines.append("</antigravity_context>")
        text_block = "\n".join(lines) + "\n\n"

        self.adapter.set_clipboard_text(text_block)
        if self.config.notifications_enabled:
            msg = (
                "已复制最新 Antigravity 上下文到剪贴板，按 Ctrl+V 即可粘贴。"
                if self.config.language == "zh-CN"
                else "Copied latest Antigravity context to clipboard (Ctrl+V to paste)."
            )
            self.adapter.notify("Gemini Hub", msg)

    def _poll_loop(self) -> None:
        backend = self.httpd.backend
        if not isinstance(backend, PureAPIBackend):
            return
        while not self._stop_event.is_set():
            try:
                with self.httpd._lock:
                    backend.sync_from_remote()
            except Exception:
                pass
            self._stop_event.wait(self.config.poll_interval_seconds)

    def start_background(self) -> None:
        """Start daemon threads in non-blocking mode (ideal for embedding and tests)."""
        if self.enable_hotkey:
            self.hotkey_status = self.adapter.start_hotkey_listener(
                self.config.hotkey,
                self._on_global_hotkey,
                lang=self.config.language,
            )
            if self.config.paste_hotkey:
                self.paste_hotkey_status = self.adapter.start_hotkey_listener(
                    self.config.paste_hotkey,
                    self._on_paste_context_hotkey,
                    lang=self.config.language,
                )
        if self.enable_poll and isinstance(self.httpd.backend, PureAPIBackend):
            self._poll_thread = threading.Thread(target=self._poll_loop, daemon=True)
            self._poll_thread.start()

        self._http_thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self._http_thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self.hotkey_status is not None:
            self.hotkey_status.stop()
        if self.paste_hotkey_status is not None:
            self.paste_hotkey_status.stop()
        self.httpd.shutdown()
        self.httpd.server_close()
        if self._http_thread is not None:
            self._http_thread.join(timeout=3)
        if self._poll_thread is not None:
            self._poll_thread.join(timeout=2)


def run_daemon_blocking(
    config: HubConfig,
    *,
    host: str = "127.0.0.1",
    port: int = 18765,
    enable_hotkey: bool = True,
    enable_poll: bool = True,
) -> int:
    daemon = GeminiHubDaemon(
        config,
        host=host,
        port=port,
        enable_hotkey=enable_hotkey,
        enable_poll=enable_poll,
    )
    print(f"Gemini Hub daemon listening on http://{host}:{daemon.bound_port}")
    if enable_hotkey:
        daemon.hotkey_status = daemon.adapter.start_hotkey_listener(
            config.hotkey,
            daemon._on_global_hotkey,
            lang=config.language,
        )
        if config.paste_hotkey:
            daemon.paste_hotkey_status = daemon.adapter.start_hotkey_listener(
                config.paste_hotkey,
                daemon._on_paste_context_hotkey,
                lang=config.language,
            )
        if daemon.hotkey_status.active:
            print(
                f"Global hotkeys active: push={daemon.hotkey_status.hotkey}, "
                f"paste={config.paste_hotkey}"
            )
        elif daemon.hotkey_status.guidance:
            print(f"Hotkey note: {daemon.hotkey_status.guidance}")

    if enable_poll and isinstance(daemon.httpd.backend, PureAPIBackend):
        daemon._poll_thread = threading.Thread(target=daemon._poll_loop, daemon=True)
        daemon._poll_thread.start()

    try:
        daemon.httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Gemini Hub daemon...")
    finally:
        daemon.stop()
    return 0


def probe_running_daemon(
    host: str = "127.0.0.1", port: int = 18765, timeout: float = 0.8
) -> dict[str, Any] | None:
    """Return health payload dict if daemon is reachable on host:port, else None."""
    url = f"http://{host}:{port}/api/v1/health"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8") or "{}")
                if isinstance(data, dict) and data.get("ok"):
                    return data
    except Exception:
        pass
    return None


def stop_running_daemon(
    config: HubConfig,
    *,
    host: str | None = None,
    port: int | None = None,
) -> bool:
    """Gracefully stop a background daemon via authenticated /api/v1/shutdown (with PID fallback)."""
    target_host = host or config.daemon_host
    target_port = int(port if port is not None else config.daemon_port)
    pid_file = config.cache_dir / "daemon.pid"

    health = probe_running_daemon(target_host, target_port)
    if health is None:
        pid_file.unlink(missing_ok=True)
        return False

    target_pid = health.get("pid")
    shutdown_url = f"http://{target_host}:{target_port}/api/v1/shutdown"
    req = urllib.request.Request(
        shutdown_url,
        data=b"{}",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {config.auth_token}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=2.0):
            pass
    except Exception:
        pass

    for _ in range(20):
        if probe_running_daemon(target_host, target_port, timeout=0.3) is None:
            pid_file.unlink(missing_ok=True)
            return True
        time.sleep(0.1)

    if isinstance(target_pid, int) and target_pid > 0:
        try:
            os.kill(target_pid, signal.SIGTERM)
        except Exception:
            pass
    pid_file.unlink(missing_ok=True)
    return probe_running_daemon(target_host, target_port, timeout=0.3) is None


def start_daemon_detached(
    config: HubConfig,
    *,
    host: str | None = None,
    port: int | None = None,
    enable_hotkey: bool = True,
    enable_poll: bool = True,
) -> dict[str, Any]:
    """Spawn the daemon invisibly in the background (no console window) and wait until healthy."""
    import subprocess

    target_host = host or config.daemon_host
    target_port = int(port if port is not None else config.daemon_port)

    existing = probe_running_daemon(target_host, target_port)
    if existing is not None:
        return {"already_running": True, "log_path": str(config.log_dir / "daemon.log"), **existing}

    config.log_dir.mkdir(parents=True, exist_ok=True)
    log_path = config.log_dir / "daemon.log"
    pid_file = config.cache_dir / "daemon.pid"

    py_exe = Path(sys.executable)
    if os.name == "nt":
        pyw = py_exe.with_name("pythonw.exe")
        if pyw.is_file():
            py_exe = pyw

    cmd = [
        str(py_exe),
        "-m",
        "gemini_hub.cli",
        "daemon",
        "run",
        "--host",
        target_host,
        "--port",
        str(target_port),
    ]
    if not enable_hotkey:
        cmd.append("--no-hotkey")
    if not enable_poll:
        cmd.append("--no-poll")

    adapter = get_platform_adapter()
    popen_kwargs = adapter.build_background_popen_kwargs()
    child_env = os.environ.copy()
    child_env["PYTHONIOENCODING"] = "utf-8"
    child_env["PYTHONUTF8"] = "1"
    popen_kwargs["env"] = child_env
    log_fh = open(log_path, "a", encoding="utf-8")
    try:
        popen_kwargs["stdout"] = log_fh
        popen_kwargs["stderr"] = log_fh
        proc = subprocess.Popen(cmd, **popen_kwargs)
    finally:
        log_fh.close()

    pid_file.parent.mkdir(parents=True, exist_ok=True)
    pid_file.write_text(str(proc.pid), encoding="utf-8")

    for _ in range(25):
        health = probe_running_daemon(target_host, target_port, timeout=0.4)
        if health is not None:
            return {"already_running": False, "log_path": str(log_path), **health}
        if proc.poll() is not None:
            break
        time.sleep(0.12)

    raise RuntimeError(f"Daemon failed to start on {target_host}:{target_port}. Check log: {log_path}")
