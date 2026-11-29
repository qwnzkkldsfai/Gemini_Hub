"""Windows 10/11 platform adapter."""

from __future__ import annotations

import os
import string
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from gemini_hub.platform.base import PlatformAdapter, ServiceInstallResult

# Explicit Win32 process creation flags so unit tests can verify on any OS
WINDOWS_CREATE_NO_WINDOW = 0x08000000
WINDOWS_DETACHED_PROCESS = 0x00000008
WINDOWS_CREATE_NEW_PROCESS_GROUP = 0x00000200

DRIVE_SUBFOLDER_NAMES = (
    "My Drive",
    "我的云端硬盘",
    "我的雲端硬碟",
    "マイドライブ",
    "Mon Drive",
    "Mein Ablage",
    "Mi unidad",
)


def resolve_pythonw_command(executable_args: Sequence[str], python_exe: str | None = None) -> list[str]:
    """Prefer pythonw.exe on Windows for windowless startup daemon execution."""
    py_path = Path(python_exe or sys.executable)
    pythonw = py_path.with_name("pythonw.exe")
    if pythonw.exists() or py_path.name.lower() == "python.exe":
        target_pyw = str(pythonw) if pythonw.exists() else str(py_path.with_name("pythonw.exe"))
        # If caller passed ['gemini-hub', 'daemon'], run via pythonw -m gemini_hub.cli daemon
        if executable_args and not executable_args[0].lower().endswith("pythonw.exe"):
            sub_args = list(executable_args[1:]) if len(executable_args) > 1 else ["daemon"]
            return [target_pyw, "-m", "gemini_hub.cli", *sub_args]
    return list(executable_args)


def quote_windows_cmd_arg(arg: str) -> str:
    """Safely quote a Windows command-line argument preserving embedded spaces."""
    if not arg:
        return '""'
    if any(ch in arg for ch in (' ', '\t', '"', '&', '|', '(', ')', '^')):
        escaped = arg.replace('"', '\\"')
        return f'"{escaped}"'
    return arg


class WindowsPlatformAdapter(PlatformAdapter):
    """Windows 10/11 implementation."""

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

        roots = (
            self._candidate_roots
            if self._candidate_roots is not None
            else [Path(f"{letter}:\\") for letter in string.ascii_uppercase]
        )

        # 1. Check Google Drive for Desktop virtual drives (G:\My Drive, G:\我的云端硬盘, etc.)
        for root in roots:
            try:
                if not root.exists():
                    continue
                for sub in DRIVE_SUBFOLDER_NAMES:
                    _add(root / sub)
            except OSError:
                continue

        # 2. Check user profile mirror locations (%USERPROFILE%\Google Drive, My Drive)
        for name in ("Google Drive", *DRIVE_SUBFOLDER_NAMES):
            _add(self.home / name)

        return found

    def build_background_popen_kwargs(self) -> dict[str, Any]:
        creationflags = WINDOWS_CREATE_NO_WINDOW | WINDOWS_DETACHED_PROCESS | WINDOWS_CREATE_NEW_PROCESS_GROUP
        return {
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
            "creationflags": creationflags,
            "close_fds": True,
        }

    def get_clipboard_text(self) -> str:
        try:
            import pyperclip

            text = pyperclip.paste()
            if text:
                return str(text)
        except Exception:
            pass

        try:
            proc = subprocess.run(
                [
                    "powershell.exe",
                    "-NoProfile",
                    "-NonInteractive",
                    "-WindowStyle",
                    "Hidden",
                    "-Command",
                    "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; Get-Clipboard -Raw",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=4,
                creationflags=WINDOWS_CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            if proc.returncode == 0:
                return proc.stdout.rstrip("\r\n")
        except Exception:
            pass
        return ""

    def notify(self, title: str, message: str) -> bool:
        # 1. Lightweight winotify if installed
        try:
            from winotify import Notification  # type: ignore[import-not-found]

            toast = Notification(app_id="Gemini Hub", title=title, msg=message)
            toast.show()
            return True
        except Exception:
            pass

        # 2. Native PowerShell WinRT Toast notification (no third-party packages, no console flash)
        ps_script = (
            "$ErrorActionPreference = 'Stop'; "
            "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null; "
            "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] > $null; "
            "$template = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02); "
            "$textNodes = $template.GetElementsByTagName('text'); "
            "$textNodes.Item(0).AppendChild($template.CreateTextNode($env:GHUB_TITLE)) > $null; "
            "$textNodes.Item(1).AppendChild($template.CreateTextNode($env:GHUB_MSG)) > $null; "
            "$toast = [Windows.UI.Notifications.ToastNotification]::new($template); "
            "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('Gemini Hub').Show($toast)"
        )
        env = os.environ.copy()
        env["GHUB_TITLE"] = title
        env["GHUB_MSG"] = message
        try:
            proc = subprocess.run(
                [
                    "powershell.exe",
                    "-NoProfile",
                    "-NonInteractive",
                    "-WindowStyle",
                    "Hidden",
                    "-Command",
                    ps_script,
                ],
                capture_output=True,
                timeout=4,
                env=env,
                creationflags=WINDOWS_CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            return proc.returncode == 0
        except Exception:
            return False

    def _startup_dir(self) -> Path:
        appdata = os.environ.get("APPDATA")
        base = Path(appdata) if appdata and self._home_dir is None else (self.home / "AppData" / "Roaming")
        return base / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"

    def render_service_definition(
        self, executable_args: Sequence[str], python_exe: str | None = None
    ) -> tuple[Path, str]:
        """Generate a windowless VBScript launcher in Windows Startup folder invoking pythonw.exe."""
        cmd_parts = resolve_pythonw_command(executable_args, python_exe=python_exe)
        cmdline = " ".join(quote_windows_cmd_arg(p) for p in cmd_parts)
        vbs_escaped = cmdline.replace('"', '""')
        vbs_content = (
            "' Gemini Hub Autostart Windowless Launcher\n"
            'Set WshShell = CreateObject("WScript.Shell")\n'
            f'WshShell.Run "{vbs_escaped}", 0, False\n'
        )
        target_path = self._startup_dir() / "gemini-hub-daemon.vbs"
        return target_path, vbs_content

    def install_autostart_service(
        self, executable_args: Sequence[str], dry_run: bool = False
    ) -> ServiceInstallResult:
        service_path, content = self.render_service_definition(executable_args)
        if dry_run:
            return ServiceInstallResult(
                success=True,
                service_path=service_path,
                content=content,
                activated=False,
                message="Dry-run: Windows Startup launcher rendered.",
            )
        service_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            service_path.write_text(content, encoding="utf-8")
            return ServiceInstallResult(
                success=True,
                service_path=service_path,
                content=content,
                activated=True,
                message=f"Installed windowless Startup launcher at {service_path}",
            )
        except PermissionError:
            # Security software often write-protects Startup\*.vbs; fall back to Windows Task Scheduler
            cmd_parts = resolve_pythonw_command(executable_args)
            tr_cmd = " ".join(quote_windows_cmd_arg(p) for p in cmd_parts)
            proc = subprocess.run(
                [
                    "schtasks",
                    "/Create",
                    "/SC",
                    "ONLOGON",
                    "/TN",
                    "GeminiHubDaemon",
                    "/TR",
                    tr_cmd,
                    "/F",
                ],
                capture_output=True,
                text=True,
                creationflags=WINDOWS_CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            ok = proc.returncode == 0
            return ServiceInstallResult(
                success=ok,
                service_path=service_path,
                content=content,
                activated=ok,
                message=(
                    "Registered windowless Task Scheduler job 'GeminiHubDaemon' (ONLOGON)."
                    if ok
                    else f"Autostart blocked by OS security guard: {proc.stderr.strip()}"
                ),
            )

    def uninstall_autostart_service(self, dry_run: bool = False) -> bool:
        service_path, _ = self.render_service_definition(["gemini-hub", "daemon"])
        if dry_run:
            return True
        if service_path.exists():
            service_path.unlink()
        return True
