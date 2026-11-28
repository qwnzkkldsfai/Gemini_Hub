"""Multi-machine shared state/registry.json management for fixed Google Doc IDs."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from gemini_hub.storage.local_sync import atomic_write_text, utc_now_iso


def normalize_workspace_key(workspace_path_or_name: str) -> str:
    """Extract canonical project key from a workspace directory path or name."""
    cleaned = workspace_path_or_name.strip().rstrip("/\\")
    if not cleaned:
        return "Default_Workspace"
    # Handle both Windows backslashes and POSIX forward slashes regardless of host OS
    parts = [p for p in cleaned.replace("\\", "/").split("/") if p]
    return parts[-1] if parts else "Default_Workspace"


def format_google_doc_url(doc_id: str) -> str:
    return f"https://docs.google.com/document/d/{doc_id}/edit"


@dataclass
class HubRegistry:
    """Shared registry mapping fixed Google Doc IDs across multiple machines."""

    schema_version: int = 1
    updated_at: str = field(default_factory=utc_now_iso)
    now_doc_id: str | None = None
    now_doc_title: str = ""
    hub_folder_id: str | None = None
    inbox_folder_id: str | None = None
    archive_folder_id: str | None = None
    state_folder_id: str | None = None
    projects: dict[str, dict[str, str]] = field(default_factory=dict)

    @property
    def now_doc_url(self) -> str | None:
        if not self.now_doc_id:
            return None
        return format_google_doc_url(self.now_doc_id)

    def get_project_doc_id(self, workspace: str) -> str | None:
        key = normalize_workspace_key(workspace)
        entry = self.projects.get(key)
        return entry.get("doc_id") if isinstance(entry, dict) else None

    def set_project_doc(
        self,
        workspace: str,
        doc_id: str,
        title: str,
        device_name: str = "",
    ) -> str:
        key = normalize_workspace_key(workspace)
        self.projects[key] = {
            "doc_id": doc_id,
            "title": title,
            "updated_at": utc_now_iso(),
            "last_device": device_name,
        }
        self.updated_at = utc_now_iso()
        return key

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "updated_at": self.updated_at,
            "now_doc_id": self.now_doc_id,
            "now_doc_title": self.now_doc_title,
            "hub_folder_id": self.hub_folder_id,
            "inbox_folder_id": self.inbox_folder_id,
            "archive_folder_id": self.archive_folder_id,
            "state_folder_id": self.state_folder_id,
            "projects": dict(self.projects),
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> HubRegistry:
        projects_raw = raw.get("projects")
        projects: dict[str, dict[str, str]] = {}
        if isinstance(projects_raw, dict):
            for k, v in projects_raw.items():
                if isinstance(v, dict) and v.get("doc_id"):
                    projects[str(k)] = {str(ik): str(iv) for ik, iv in v.items() if iv is not None}
        return cls(
            schema_version=int(raw.get("schema_version", 1)),
            updated_at=str(raw.get("updated_at") or utc_now_iso()),
            now_doc_id=raw.get("now_doc_id") or None,
            now_doc_title=str(raw.get("now_doc_title") or ""),
            hub_folder_id=raw.get("hub_folder_id") or None,
            inbox_folder_id=raw.get("inbox_folder_id") or None,
            archive_folder_id=raw.get("archive_folder_id") or None,
            state_folder_id=raw.get("state_folder_id") or None,
            projects=projects,
        )

    def merge_from(self, other: HubRegistry) -> None:
        """Non-destructively merge remote/existing registry so multi-PC sync never drops IDs."""
        if not self.now_doc_id and other.now_doc_id:
            self.now_doc_id = other.now_doc_id
            self.now_doc_title = other.now_doc_title or self.now_doc_title
        for attr in ("hub_folder_id", "inbox_folder_id", "archive_folder_id", "state_folder_id"):
            if not getattr(self, attr) and getattr(other, attr):
                setattr(self, attr, getattr(other, attr))

        for proj_key, other_entry in other.projects.items():
            cur_entry = self.projects.get(proj_key)
            if cur_entry is None:
                self.projects[proj_key] = dict(other_entry)
            else:
                # Keep existing fixed doc_id unless missing, update metadata if newer
                if not cur_entry.get("doc_id") and other_entry.get("doc_id"):
                    self.projects[proj_key] = dict(other_entry)
                elif other_entry.get("updated_at", "") > cur_entry.get("updated_at", ""):
                    merged = dict(other_entry)
                    merged["doc_id"] = cur_entry.get("doc_id") or other_entry["doc_id"]
                    self.projects[proj_key] = merged


class RegistryManager:
    """Loads and atomically updates <state_dir>/registry.json with merge protection."""

    def __init__(self, state_dir: Path) -> None:
        self.state_dir = Path(state_dir)
        self.registry_path = self.state_dir / "registry.json"

    def load(self) -> HubRegistry:
        if not self.registry_path.is_file():
            return HubRegistry()
        try:
            data = json.loads(self.registry_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return HubRegistry.from_dict(data)
        except Exception:
            pass
        return HubRegistry()

    def save(self, registry: HubRegistry, merge_existing: bool = True) -> HubRegistry:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        if merge_existing and self.registry_path.is_file():
            on_disk = self.load()
            registry.merge_from(on_disk)
        registry.updated_at = utc_now_iso()
        payload = json.dumps(registry.to_dict(), indent=2, ensure_ascii=False) + "\n"
        atomic_write_text(self.registry_path, payload)
        return registry
