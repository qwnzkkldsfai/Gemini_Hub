"""macOS 14+ platform adapter."""

from __future__ import annotations

import os
import plistlib
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from gemini_hub.config import get_cache_dir
from gemini_hub.i18n import t
from gemini_hub.platform.base import (
    HotkeyStatus,
    PlatformAdapter,
    ServiceInstallResult,
    normalize_pynput_hotkey,
)

LAUNCH_AGENT_LABEL = "io.github.qwnzkkldsfai.gemini-hub"
MACOS_DRIVE_SUBFOLDERS = (
    "My Drive",
    "我的云端硬盘",
    "我的雲端硬碟",
    "マイドライブ",
    "Mon Drive",
    "Mein Ablage",
    "Mi unidad",
)


class MacOSPlatformAdapter(PlatformAdapter):
    """macOS 14+ implementation."""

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
            key = str(p)
            if key not in seen and p.is_dir():
                seen.add(key)
                found.append(p)

        # 1. Modern macOS FileProvider path: ~/Library/CloudStorage/GoogleDrive-<email>
        cloud_storage = self.home / "Library" / "CloudStorage"
        if cloud_storage.is_dir():
            try:
                entries = sorted(cloud_storage.iterdir(), key=lambda item: item.name)
            except OSError:
                entries = []
            for entry in entries:
                if not entry.name.startswith("GoogleDrive") or not entry.is_dir():
                    continue
                matched_sub = False
                for sub in MACOS_DRIVE_SUBFOLDERS:
                    sub_path = entry / sub
                    if sub_path.is_dir():
                        _add(sub_path)
                        matched_sub = True
                if not matched_sub:
                    _add(entry)

        # 2. Legacy macOS Google Drive locations
        for sub in MACOS_DRIVE_SUBFOLDERS:
            _add(Path("/Volumes/GoogleDrive") / sub)
        _add(self.home / "Google Drive")
        _add(self.home / "My Drive")
        return found

    def build_background_popen_kwargs(self) -> dict[str, Any]:
        return {
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
            "start_new_session": True,
            "close_fds": True,
        }

    def get_clipboard_text(self) -> str:
        env = os.environ.copy()
        env.setdefault("LANG", "en_US.UTF-8")
        try:
            proc = subprocess.run(
                ["pbpaste"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=3,
                env=env,
            )
            if proc.returncode == 0 and proc.stdout:
                return proc.stdout
        except Exception:
            pass

        try:
            import pyperclip

            return str(pyperclip.paste() or "")
        except Exception:
            return ""

    def build_osascript_notification_command(self, title: str, message: str) -> list[str]:
        """Build injection-safe AppleScript notification command passing strings via argv."""
        return [
            "osascript",
            "-e",
            "on run argv",
            "-e",
            "display notification (item 2 of argv) with title (item 1 of argv)",
            "-e",
            "end run",
            "--",
            title,
            message,
        ]

    def notify(self, title: str, message: str) -> bool:
        try:
            proc = subprocess.run(
                self.build_osascript_notification_command(title, message),
                capture_output=True,
                timeout=4,
            )
            return proc.returncode == 0
        except Exception:
            return False

    def start_hotkey_listener(
        self, hotkey: str, callback: Callable[[], None], lang: str = "en"
    ) -> HotkeyStatus:
        norm_hotkey = normalize_pynput_hotkey(hotkey)
        try:
            from pynput import keyboard  # type: ignore[import-not-found]

            # Check macOS Accessibility trust when HIServices is available
            if hasattr(keyboard._darwin, "HIServices"):  # type: ignore[attr-defined]
                trusted = keyboard._darwin.HIServices.AXIsProcessTrusted()  # type: ignore[attr-defined]
                if not trusted:
                    return HotkeyStatus(
                        active=False,
                        hotkey=norm_hotkey,
                        reason="macos_accessibility_denied",
                        guidance=t("macos_accessibility_hint", lang=lang),
                    )
        except ImportError:
            return HotkeyStatus(
                active=False,
                hotkey=norm_hotkey,
                reason="pynput_not_installed",
                guidance="Install optional hotkey extras: `pip install 'gemini-hub[hotkey]'`.",
            )
        except Exception:
            pass

        status = super().start_hotkey_listener(hotkey, callback, lang=lang)
        if not status.active and not status.guidance:
            status.guidance = t("macos_accessibility_hint", lang=lang)
        return status

    def _plist_path(self) -> Path:
        return self.home / "Library" / "LaunchAgents" / f"{LAUNCH_AGENT_LABEL}.plist"

    def render_service_definition(self, executable_args: Sequence[str]) -> tuple[Path, str]:
        log_dir = get_cache_dir() / "logs"
        plist_dict = {
            "Label": LAUNCH_AGENT_LABEL,
            "ProgramArguments": [str(a) for a in executable_args],
            "RunAtLoad": True,
            "KeepAlive": True,
            "StandardOutPath": str(log_dir / "daemon.out.log"),
            "StandardErrorPath": str(log_dir / "daemon.err.log"),
            "ProcessType": "Background",
        }
        plist_xml = plistlib.dumps(plist_dict, fmt=plistlib.FMT_XML).decode("utf-8")
        return self._plist_path(), plist_xml

    def install_autostart_service(
        self, executable_args: Sequence[str], dry_run: bool = False
    ) -> ServiceInstallResult:
        plist_path, content = self.render_service_definition(executable_args)
        if dry_run:
            return ServiceInstallResult(
                success=True,
                service_path=plist_path,
                content=content,
                activated=False,
                message="Dry-run: LaunchAgent plist rendered.",
            )
        plist_path.parent.mkdir(parents=True, exist_ok=True)
        (get_cache_dir() / "logs").mkdir(parents=True, exist_ok=True)
        plist_path.write_text(content, encoding="utf-8")
        activated = False
        try:
            subprocess.run(["launchctl", "unload", str(plist_path)], capture_output=True, timeout=5)
            res = subprocess.run(["launchctl", "load", str(plist_path)], capture_output=True, timeout=5)
            activated = res.returncode == 0
        except Exception:
            activated = False
        return ServiceInstallResult(
            success=True,
            service_path=plist_path,
            content=content,
            activated=activated,
            message=f"Installed LaunchAgent at {plist_path}",
        )

    def uninstall_autostart_service(self, dry_run: bool = False) -> bool:
        plist_path = self._plist_path()
        if dry_run:
            return True
        try:
            subprocess.run(["launchctl", "unload", str(plist_path)], capture_output=True, timeout=5)
        except Exception:
            pass
        if plist_path.exists():
            plist_path.unlink()
        return True
