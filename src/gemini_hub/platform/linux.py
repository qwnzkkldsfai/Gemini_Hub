"""Linux (X11 & Wayland) platform adapter."""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from gemini_hub.i18n import t
from gemini_hub.platform.base import (
    HotkeyStatus,
    PlatformAdapter,
    ServiceInstallResult,
    normalize_pynput_hotkey,
)


def format_systemd_exec_start(args: Sequence[str]) -> str:
    """Format ExecStart arguments safely escaping spaces, quotes, and backslashes per systemd spec."""
    formatted: list[str] = []
    for arg in args:
        if not arg:
            formatted.append('""')
        elif any(ch in arg for ch in (' ', '\t', '"', '\\', '$')):
            escaped = arg.replace("\\", "\\\\").replace('"', '\\"').replace("$", "$$")
            formatted.append(f'"{escaped}"')
        else:
            formatted.append(arg)
    return " ".join(formatted)


class LinuxPlatformAdapter(PlatformAdapter):
    """Linux (Ubuntu / Fedora / Arch, X11 & Wayland) implementation."""

    name = "linux"

    def __init__(
        self,
        home_dir: Path | None = None,
        environ: Mapping[str, str] | None = None,
        uid: int | None = None,
    ) -> None:
        self._home_dir = home_dir
        self._environ = environ
        self._uid = uid

    @property
    def home(self) -> Path:
        return self._home_dir or Path.home()

    @property
    def env(self) -> Mapping[str, str]:
        return self._environ if self._environ is not None else os.environ

    def is_wayland(self) -> bool:
        if self.env.get("WAYLAND_DISPLAY"):
            return True
        return self.env.get("XDG_SESSION_TYPE", "").strip().lower() == "wayland"

    def detect_google_drive_paths(self) -> list[Path]:
        found: list[Path] = []
        seen: set[str] = set()

        def _add(p: Path) -> None:
            key = str(p)
            if key not in seen and p.is_dir():
                seen.add(key)
                found.append(p)

        # 1. Common rclone / fuse mounts in user home or /mnt
        for rel in (
            "GoogleDrive",
            "Google Drive",
            "google-drive",
            "gdrive",
            "mnt/gdrive",
            "mnt/google-drive",
        ):
            _add(self.home / rel)

        # 2. GNOME / gvfs Google Drive mounts (/run/user/<uid>/gvfs/google-drive:host=gmail.com,user=...)
        uid = self._uid
        if uid is None and hasattr(os, "getuid"):
            uid = os.getuid()
        if uid is not None:
            gvfs_dir = Path(f"/run/user/{uid}/gvfs")
            if gvfs_dir.is_dir():
                try:
                    for entry in sorted(gvfs_dir.iterdir(), key=lambda x: x.name):
                        if entry.name.startswith("google-drive:") and entry.is_dir():
                            _add(entry)
                except OSError:
                    pass

        # 3. Insync mounts (~/Insync/<account>/Google Drive)
        insync_root = self.home / "Insync"
        if insync_root.is_dir():
            try:
                for acct in sorted(insync_root.iterdir(), key=lambda x: x.name):
                    if acct.is_dir():
                        _add(acct / "Google Drive")
                        _add(acct)
            except OSError:
                pass

        return found

    def build_background_popen_kwargs(self) -> dict[str, Any]:
        return {
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
            "start_new_session": True,
            "close_fds": True,
        }

    def get_clipboard_commands(self) -> list[list[str]]:
        """Return ordered native clipboard read commands: Wayland (wl-paste) -> X11 (xclip / xsel)."""
        cmds: list[list[str]] = []
        if self.is_wayland():
            cmds.append(["wl-paste", "--no-newline"])
        cmds.extend(
            [
                ["xclip", "-selection", "clipboard", "-o"],
                ["xsel", "--clipboard", "--output"],
            ]
        )
        if not self.is_wayland():
            cmds.append(["wl-paste", "--no-newline"])
        return cmds

    def get_clipboard_text(self) -> str:
        for cmd in self.get_clipboard_commands():
            if shutil.which(cmd[0]) is None:
                continue
            try:
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=3,
                )
                if proc.returncode == 0 and proc.stdout:
                    return proc.stdout
            except Exception:
                continue

        try:
            import pyperclip

            return str(pyperclip.paste() or "")
        except Exception:
            return ""

    def notify(self, title: str, message: str) -> bool:
        if shutil.which("notify-send") is None:
            return False
        try:
            proc = subprocess.run(
                ["notify-send", "--app-name=Gemini Hub", title, message],
                capture_output=True,
                timeout=3,
            )
            return proc.returncode == 0
        except Exception:
            return False

    def start_hotkey_listener(
        self, hotkey: str, callback: Callable[[], None], lang: str = "en"
    ) -> HotkeyStatus:
        norm_hotkey = normalize_pynput_hotkey(hotkey)
        if self.is_wayland():
            return HotkeyStatus(
                active=False,
                hotkey=norm_hotkey,
                reason="wayland_session",
                guidance=t("wayland_hotkey_hint", lang=lang),
            )
        return super().start_hotkey_listener(hotkey, callback, lang=lang)

    def _systemd_unit_path(self) -> Path:
        xdg_config = self.env.get("XDG_CONFIG_HOME")
        base = Path(xdg_config).expanduser() if xdg_config else (self.home / ".config")
        return base / "systemd" / "user" / "gemini-hub.service"

    def render_service_definition(self, executable_args: Sequence[str]) -> tuple[Path, str]:
        exec_start = format_systemd_exec_start(executable_args)
        unit_content = (
            "[Unit]\n"
            "Description=Gemini Hub Local Context Handoff Daemon\n"
            "After=network-online.target\n\n"
            "[Service]\n"
            "Type=simple\n"
            f"ExecStart={exec_start}\n"
            "Restart=on-failure\n"
            "RestartSec=5\n\n"
            "[Install]\n"
            "WantedBy=default.target\n"
        )
        return self._systemd_unit_path(), unit_content

    def install_autostart_service(
        self, executable_args: Sequence[str], dry_run: bool = False
    ) -> ServiceInstallResult:
        unit_path, content = self.render_service_definition(executable_args)
        if dry_run:
            return ServiceInstallResult(
                success=True,
                service_path=unit_path,
                content=content,
                activated=False,
                message="Dry-run: systemd user service rendered.",
            )
        unit_path.parent.mkdir(parents=True, exist_ok=True)
        unit_path.write_text(content, encoding="utf-8")
        activated = False
        if shutil.which("systemctl"):
            try:
                subprocess.run(["systemctl", "--user", "daemon-reload"], capture_output=True, timeout=5)
                res = subprocess.run(
                    ["systemctl", "--user", "enable", "--now", "gemini-hub.service"],
                    capture_output=True,
                    timeout=8,
                )
                activated = res.returncode == 0
            except Exception:
                activated = False
        return ServiceInstallResult(
            success=True,
            service_path=unit_path,
            content=content,
            activated=activated,
            message=f"Installed systemd user unit at {unit_path}",
        )

    def uninstall_autostart_service(self, dry_run: bool = False) -> bool:
        unit_path = self._systemd_unit_path()
        if dry_run:
            return True
        if shutil.which("systemctl"):
            try:
                subprocess.run(
                    ["systemctl", "--user", "disable", "--now", "gemini-hub.service"],
                    capture_output=True,
                    timeout=5,
                )
            except Exception:
                pass
        if unit_path.exists():
            unit_path.unlink()
        return True
