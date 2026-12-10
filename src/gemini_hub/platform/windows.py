"""Windows 10/11 platform adapter for Google Drive detection and clipboard access."""

from __future__ import annotations

import os
import string
import subprocess
from collections.abc import Sequence
from pathlib import Path

from gemini_hub.platform.base import DRIVE_SUBFOLDER_NAMES, PlatformAdapter

WINDOWS_CREATE_NO_WINDOW = 0x08000000


class WindowsPlatformAdapter(PlatformAdapter):
    name = "windows"

    def __init__(self, home_dir: Path | None = None, candidate_roots: Sequence[Path] | None = None) -> None:
        self._home_dir = home_dir
        self._candidate_roots = list(candidate_roots) if candidate_roots is not None else None

    @property
    def home(self) -> Path:
        return self._home_dir or Path.home()

    def detect_google_drive_paths(self) -> list[Path]:
        found: list[Path] = []
        seen: set[str] = set()

        def _add(p: Path) -> None:
            key = str(p).lower()
            if key not in seen and p.is_dir():
                seen.add(key)
                found.append(p)

        roots = self._candidate_roots if self._candidate_roots is not None else [Path(f"{c}:\\") for c in string.ascii_uppercase]
        for root in roots:
            try:
                if root.exists():
                    for sub in DRIVE_SUBFOLDER_NAMES:
                        _add(root / sub)
            except OSError:
                continue
        for name in ("Google Drive", *DRIVE_SUBFOLDER_NAMES):
            _add(self.home / name)
        return found

    def get_clipboard_text(self) -> str:
        try:
            import pyperclip

            text = pyperclip.paste()
            if text:
                return str(text)
        except Exception:
            pass
        try:
            cmd = [
                "powershell.exe", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden",
                "-Command", "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; Get-Clipboard -Raw",
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=4, creationflags=WINDOWS_CREATE_NO_WINDOW if os.name == "nt" else 0)
            if proc.returncode == 0:
                return proc.stdout.rstrip("\r\n")
        except Exception:
            pass
        return ""
