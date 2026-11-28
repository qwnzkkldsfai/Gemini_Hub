"""Abstract base class and shared models for OS-specific platform adapters."""

from __future__ import annotations

import abc
import os
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ServiceInstallResult:
    """Result of installing or rendering an OS autostart service."""

    success: bool
    service_path: Path
    content: str
    activated: bool = False
    message: str = ""


@dataclass
class HotkeyStatus:
    """Result of starting a global hotkey listener (never crashes on missing perms/Wayland)."""

    active: bool
    hotkey: str
    reason: str = ""
    guidance: str = ""
    _stop_fn: Callable[[], None] | None = None

    def stop(self) -> None:
        if self._stop_fn is not None:
            try:
                self._stop_fn()
            except Exception:
                pass


def normalize_pynput_hotkey(hotkey: str) -> str:
    """Normalize human hotkey strings like 'Alt+Shift+H' into pynput format '<alt>+<shift>+h'."""
    parts = [p.strip().lower() for p in hotkey.split("+") if p.strip()]
    modifiers = {"ctrl", "control", "alt", "shift", "cmd", "super", "win"}
    normalized: list[str] = []
    for part in parts:
        clean = part.strip("<>")
        if clean == "control":
            clean = "ctrl"
        elif clean in ("super", "win"):
            clean = "cmd"
        if clean in modifiers or len(clean) > 1:
            normalized.append(f"<{clean}>")
        else:
            normalized.append(clean)
    return "+".join(normalized) if normalized else "<alt>+<shift>+h"


class PlatformAdapter(abc.ABC):
    """OS-specific adapter for Drive detection, clipboard, notifications, processes & services."""

    name: str = "generic"

    @abc.abstractmethod
    def detect_google_drive_paths(self) -> list[Path]:
        """Return existing local Google Drive root directories ordered by preference."""

    @abc.abstractmethod
    def get_clipboard_text(self) -> str:
        """Read plain text from system clipboard with native + pyperclip fallbacks."""

    def set_clipboard_text(self, text: str) -> bool:
        """Copy plain text to system clipboard."""
        try:
            import pyperclip

            pyperclip.copy(text)
            return True
        except Exception:
            return False

    @abc.abstractmethod
    def notify(self, title: str, message: str) -> bool:
        """Send lightweight non-blocking desktop notification; return False if unavailable."""

    @abc.abstractmethod
    def build_background_popen_kwargs(self) -> dict[str, Any]:
        """Return OS-specific subprocess.Popen kwargs for detached windowless execution."""

    def spawn_background(
        self,
        args: Sequence[str],
        env: Mapping[str, str] | None = None,
        cwd: Path | None = None,
    ) -> subprocess.Popen[Any]:
        """Spawn a detached, windowless background child process that never blocks stdio."""
        kwargs = self.build_background_popen_kwargs()
        if env is not None:
            merged_env = os.environ.copy()
            merged_env.update(env)
            kwargs["env"] = merged_env
        if cwd is not None:
            kwargs["cwd"] = str(cwd)
        return subprocess.Popen(list(args), **kwargs)

    @abc.abstractmethod
    def render_service_definition(self, executable_args: Sequence[str]) -> tuple[Path, str]:
        """Return (target_file_path, file_contents) for OS user-level autostart service."""

    @abc.abstractmethod
    def install_autostart_service(
        self, executable_args: Sequence[str], dry_run: bool = False
    ) -> ServiceInstallResult:
        """Write and register OS autostart service."""

    @abc.abstractmethod
    def uninstall_autostart_service(self, dry_run: bool = False) -> bool:
        """Disable and remove OS autostart service."""

    def is_wayland(self) -> bool:
        return False

    def start_hotkey_listener(
        self, hotkey: str, callback: Callable[[], None], lang: str = "en"
    ) -> HotkeyStatus:
        """Start pynput global hotkey listener with full fault tolerance."""
        norm_hotkey = normalize_pynput_hotkey(hotkey)
        try:
            from pynput import keyboard  # type: ignore[import-not-found]

            listener = keyboard.GlobalHotKeys({norm_hotkey: callback})
            listener.daemon = True
            listener.start()
            return HotkeyStatus(
                active=True,
                hotkey=norm_hotkey,
                reason="listening",
                _stop_fn=listener.stop,
            )
        except ImportError:
            return HotkeyStatus(
                active=False,
                hotkey=norm_hotkey,
                reason="pynput_not_installed",
                guidance="Install optional hotkey extras: `pip install 'gemini-hub[hotkey]'`.",
            )
        except Exception as exc:
            return HotkeyStatus(
                active=False,
                hotkey=norm_hotkey,
                reason=f"listener_error:{type(exc).__name__}",
                guidance=str(exc),
            )
