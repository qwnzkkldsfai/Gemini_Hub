"""Dual-mode storage factory (LocalSyncBackend + PureAPIBackend) and shared registry."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from gemini_hub.config import HubConfig
from gemini_hub.platform import get_platform_adapter
from gemini_hub.storage.drive_api_sync import PureAPIBackend
from gemini_hub.storage.local_sync import (
    InboxNote,
    LocalSyncBackend,
    atomic_replace_with_retry,
    atomic_write_text,
    parse_inbox_note,
    serialize_inbox_note,
)
from gemini_hub.storage.registry import (
    HubRegistry,
    RegistryManager,
    format_google_doc_url,
    normalize_workspace_key,
)

__all__ = [
    "HubRegistry",
    "InboxNote",
    "LocalSyncBackend",
    "PureAPIBackend",
    "RegistryManager",
    "atomic_replace_with_retry",
    "atomic_write_text",
    "create_storage_backend",
    "format_google_doc_url",
    "normalize_workspace_key",
    "parse_inbox_note",
    "serialize_inbox_note",
]


def create_storage_backend(
    config: HubConfig,
    drive_service: Any = None,
) -> LocalSyncBackend:
    """Instantiate LocalSyncBackend or PureAPIBackend based on config & local Drive mounts."""
    if config.storage_mode == "pure_api":
        return PureAPIBackend(config.mirror_dir, drive_service=drive_service)

    if config.hub_dir:
        hub_path = Path(config.hub_dir).expanduser()
        if config.storage_mode == "local_sync" or hub_path.exists() or hub_path.parent.exists():
            return LocalSyncBackend(hub_path)

    if config.storage_mode == "auto":
        detected = get_platform_adapter().detect_google_drive_paths()
        if detected:
            return LocalSyncBackend(detected[0] / "GeminiHub")

    return PureAPIBackend(config.mirror_dir, drive_service=drive_service)
