"""Multi-machine shared state/registry.json management for fixed Google Doc IDs."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from gemini_hub.storage.local_sync import atomic_write_text, utc_now_iso


def normalize_workspace_key(workspace_path_or_name: str) -> str:
    cleaned = workspace_path_or_name.strip().rstrip("/\\")
    if not cleaned:
        return "Default_Workspace"
    parts = [p for p in cleaned.replace("\\", "/").split("/") if p]
    return parts[-1] if parts else "Default_Workspace"


def format_google_doc_url(doc_id: str) -> str:
    return f"https://docs.google.com/document/d/{doc_id}/edit"


@dataclass
class HubRegistry:
    schema_version: int = 1
    updated_at: str = field(default_factory=utc_now_iso)
    now_doc_id: str | None = None
    now_doc_title: str = ""
    hub_folder_id: str | None = None
    inbox_folder_id: str | None = None
    archive_folder_id: str | None = None
    state_folder_id: str | None = None
    projects: dict[str, dict[str, str]] = field(default_factory=dict)
    sessions: dict[str, dict[str, str]] = field(default_factory=dict)

    @property
    def now_doc_url(self) -> str | None:
        return format_google_doc_url(self.now_doc_id) if self.now_doc_id else None

    def get_project_doc_id(self, workspace: str) -> str | None:
        entry = self.projects.get(normalize_workspace_key(workspace))
        return entry.get("doc_id") if isinstance(entry, dict) else None

    def set_project_doc(self, workspace: str, doc_id: str, title: str, device_name: str = "") -> str:
        key = normalize_workspace_key(workspace)
        now = utc_now_iso()
        self.projects[key] = {"doc_id": doc_id, "title": title, "updated_at": now, "last_device": device_name}
        self.updated_at = now
        return key

    def get_session_doc_id(self, session_key: str) -> str | None:
        entry = self.sessions.get(session_key.strip())
        return entry.get("doc_id") if isinstance(entry, dict) else None

    def set_session_doc(
        self,
        session_key: str,
        doc_id: str,
        title: str,
        *,
        session_id: str = "",
        short_id: str = "",
        source: str = "",
        workspace: str = "",
        device_name: str = "",
        updated_at: str = "",
    ) -> str:
        key = session_key.strip()
        stamp = updated_at or utc_now_iso()
        self.sessions[key] = {
            "doc_id": doc_id,
            "title": title,
            "session_id": session_id,
            "short_id": short_id,
            "source": source,
            "workspace": workspace,
            "updated_at": stamp,
            "last_device": device_name,
        }
        self.updated_at = utc_now_iso()
        return key

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> HubRegistry:
        projects_raw = raw.get("projects")
        projects = {
            str(k): {str(ik): str(iv) for ik, iv in v.items() if iv is not None}
            for k, v in (projects_raw.items() if isinstance(projects_raw, dict) else ())
            if isinstance(v, dict) and v.get("doc_id")
        }
        sessions_raw = raw.get("sessions")
        sessions = {
            str(k): {str(ik): str(iv) for ik, iv in v.items() if iv is not None}
            for k, v in (sessions_raw.items() if isinstance(sessions_raw, dict) else ())
            if isinstance(v, dict) and v.get("doc_id")
        }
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
            sessions=sessions,
        )

    def merge_from(self, other: HubRegistry) -> None:
        if not self.now_doc_id and other.now_doc_id:
            self.now_doc_id = other.now_doc_id
            self.now_doc_title = other.now_doc_title or self.now_doc_title
        for attr in ("hub_folder_id", "inbox_folder_id", "archive_folder_id", "state_folder_id"):
            if not getattr(self, attr) and getattr(other, attr):
                setattr(self, attr, getattr(other, attr))
        for proj_key, other_entry in other.projects.items():
            cur_entry = self.projects.get(proj_key)
            if cur_entry is None or (not cur_entry.get("doc_id") and other_entry.get("doc_id")):
                self.projects[proj_key] = dict(other_entry)
            elif other_entry.get("updated_at", "") > cur_entry.get("updated_at", ""):
                merged = dict(other_entry)
                merged["doc_id"] = cur_entry.get("doc_id") or other_entry["doc_id"]
                self.projects[proj_key] = merged
        for sess_key, other_sess in other.sessions.items():
            cur_sess = self.sessions.get(sess_key)
            if cur_sess is None or (not cur_sess.get("doc_id") and other_sess.get("doc_id")):
                self.sessions[sess_key] = dict(other_sess)
            elif other_sess.get("updated_at", "") > cur_sess.get("updated_at", ""):
                merged_s = dict(other_sess)
                merged_s["doc_id"] = cur_sess.get("doc_id") or other_sess["doc_id"]
                self.sessions[sess_key] = merged_s


class RegistryManager:
    def __init__(self, state_dir: Path) -> None:
        self.state_dir = Path(state_dir)
        self.registry_path = self.state_dir / "registry.json"

    def load(self) -> HubRegistry:
        if self.registry_path.is_file():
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
            registry.merge_from(self.load())
        registry.updated_at = utc_now_iso()
        atomic_write_text(self.registry_path, json.dumps(registry.to_dict(), indent=2, ensure_ascii=False) + "\n")
        return registry
