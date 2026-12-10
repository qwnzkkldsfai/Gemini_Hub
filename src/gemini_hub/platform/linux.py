"""Linux (X11 & Wayland) platform adapter for Google Drive detection and clipboard access."""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Mapping
from pathlib import Path

from gemini_hub.platform.base import PlatformAdapter


class LinuxPlatformAdapter(PlatformAdapter):
    name = "linux"

    def __init__(self, home_dir: Path | None = None, environ: Mapping[str, str] | None = None, uid: int | None = None) -> None:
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
        return bool(self.env.get("WAYLAND_DISPLAY")) or self.env.get("XDG_SESSION_TYPE", "").strip().lower() == "wayland"

    def detect_google_drive_paths(self) -> list[Path]:
        found: list[Path] = []
        seen: set[str] = set()

        def _add(p: Path) -> None:
            if str(p) not in seen and p.is_dir():
                seen.add(str(p))
                found.append(p)

        for rel in ("GoogleDrive", "Google Drive", "google-drive", "gdrive", "mnt/gdrive", "mnt/google-drive"):
            _add(self.home / rel)
        uid = self._uid if self._uid is not None else (os.getuid() if hasattr(os, "getuid") else None)
        if uid is not None and Path(f"/run/user/{uid}/gvfs").is_dir():
            try:
                for entry in sorted(Path(f"/run/user/{uid}/gvfs").iterdir(), key=lambda x: x.name):
                    if entry.name.startswith("google-drive:"):
                        _add(entry)
            except OSError:
                pass
        if (self.home / "Insync").is_dir():
            try:
                for acct in sorted((self.home / "Insync").iterdir(), key=lambda x: x.name):
                    if acct.is_dir():
                        _add(acct / "Google Drive")
                        _add(acct)
            except OSError:
                pass
        return found

    def get_clipboard_commands(self) -> list[list[str]]:
        x11 = [["xclip", "-selection", "clipboard", "-o"], ["xsel", "--clipboard", "--output"]]
        wl = [["wl-paste", "--no-newline"]]
        return (wl + x11) if self.is_wayland() else (x11 + wl)

    def get_clipboard_text(self) -> str:
        for cmd in self.get_clipboard_commands():
            if shutil.which(cmd[0]) is None:
                continue
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=3)
                if proc.returncode == 0 and proc.stdout:
                    return proc.stdout
            except Exception:
                continue
        try:
            import pyperclip

            return str(pyperclip.paste() or "")
        except Exception:
            return ""
