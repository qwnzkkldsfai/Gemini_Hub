"""Automatic OS routing for Gemini Hub platform adapters."""

from __future__ import annotations

import sys

from gemini_hub.platform.base import HotkeyStatus, PlatformAdapter, ServiceInstallResult
from gemini_hub.platform.linux import LinuxPlatformAdapter
from gemini_hub.platform.macos import MacOSPlatformAdapter
from gemini_hub.platform.windows import WindowsPlatformAdapter

__all__ = [
    "HotkeyStatus",
    "LinuxPlatformAdapter",
    "MacOSPlatformAdapter",
    "PlatformAdapter",
    "ServiceInstallResult",
    "WindowsPlatformAdapter",
    "get_platform_adapter",
]


def get_platform_adapter(platform_name: str | None = None) -> PlatformAdapter:
    """Return the PlatformAdapter matching the current or specified OS."""
    plat = (platform_name or sys.platform).lower()
    if plat.startswith("win"):
        return WindowsPlatformAdapter()
    if plat == "darwin" or plat == "macos":
        return MacOSPlatformAdapter()
    return LinuxPlatformAdapter()
