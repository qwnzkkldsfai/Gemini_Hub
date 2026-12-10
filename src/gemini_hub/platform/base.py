"""Abstract base class for OS-specific Google Drive detection and clipboard access."""

from __future__ import annotations

import abc
from pathlib import Path

DRIVE_SUBFOLDER_NAMES = (
    "My Drive",
    "我的云端硬盘",
    "我的雲端硬碟",
    "マイドライブ",
    "Mon Drive",
    "Mein Ablage",
    "Mi unidad",
)


class PlatformAdapter(abc.ABC):
    """OS-specific adapter for Google Drive mount detection and clipboard helpers."""

    name: str = "generic"

    @abc.abstractmethod
    def detect_google_drive_paths(self) -> list[Path]:
        """Return existing local Google Drive root directories ordered by preference."""

    @abc.abstractmethod
    def get_clipboard_text(self) -> str:
        """Read plain text from system clipboard with native + pyperclip fallbacks."""

    def set_clipboard_text(self, text: str) -> bool:
        try:
            import pyperclip

            pyperclip.copy(text)
            return True
        except Exception:
            return False

    def is_wayland(self) -> bool:
        return False
