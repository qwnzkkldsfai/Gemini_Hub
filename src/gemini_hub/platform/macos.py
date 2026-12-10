"""macOS 14+ platform adapter for Google Drive detection and clipboard access."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from gemini_hub.platform.base import DRIVE_SUBFOLDER_NAMES, PlatformAdapter


class MacOSPlatformAdapter(PlatformAdapter):
    name = "macos"

    def __init__(self, home_dir: Path | None = None) -> None:
        self._home_dir = home_dir

    @property
    def home(self) -> Path:
        return self._home_dir or Path.home()

    def detect_google_drive_paths(self) -> list[Path]:
        found: list[Path] = []
        seen: set[str] = set()

        def _add(p: Path) -> None:
            if str(p) not in seen and p.is_dir():
                seen.add(str(p))
                found.append(p)

        cloud_storage = self.home / "Library" / "CloudStorage"
        if cloud_storage.is_dir():
            try:
                entries = sorted(cloud_storage.iterdir(), key=lambda item: item.name)
            except OSError:
                entries = []
            for entry in entries:
                if entry.name.startswith("GoogleDrive") and entry.is_dir():
                    subs = [entry / s for s in DRIVE_SUBFOLDER_NAMES if (entry / s).is_dir()]
                    for sp in (subs or [entry]):
                        _add(sp)
        for sub in DRIVE_SUBFOLDER_NAMES:
            _add(Path("/Volumes/GoogleDrive") / sub)
        _add(self.home / "Google Drive")
        _add(self.home / "My Drive")
        return found

    def get_clipboard_text(self) -> str:
        env = {**os.environ, "LANG": os.environ.get("LANG", "en_US.UTF-8")}
        try:
            proc = subprocess.run(["pbpaste"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=3, env=env)
            if proc.returncode == 0 and proc.stdout:
                return proc.stdout
        except Exception:
            pass
        try:
            import pyperclip

            return str(pyperclip.paste() or "")
        except Exception:
            return ""
