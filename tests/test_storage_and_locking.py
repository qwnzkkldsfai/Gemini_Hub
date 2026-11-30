"""Tests for atomic writes, Windows lock retries, multi-PC registry, and PureAPIBackend."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from gemini_hub.storage import (
    HubRegistry,
    LocalSyncBackend,
    PureAPIBackend,
    RegistryManager,
    atomic_replace_with_retry,
    atomic_write_text,
    normalize_workspace_key,
    parse_inbox_note,
)


class FakeDriveExecutable:
    def __init__(self, result: Any) -> None:
        self._result = result

    def execute(self) -> Any:
        return self._result


class FakeDriveFilesResource:
    def __init__(self) -> None:
        self.store: dict[str, dict[str, Any]] = {}
        self._seq = 0
        self.changes_log: list[dict[str, Any]] = []

    def _next_id(self) -> str:
        self._seq += 1
        return f"drv_id_{self._seq}"

    def list(self, q: str = "", **kwargs: Any) -> FakeDriveExecutable:
        matched: list[dict[str, Any]] = []
        for fid, item in self.store.items():
            if item.get("trashed"):
                continue
            if "mimeType = 'application/vnd.google-apps.folder'" in q and item["mimeType"] != "application/vnd.google-apps.folder":
                continue
            if f"name = '{item['name']}'" not in q and "name =" in q:
                continue
            parent_check_ok = True
            for p_candidate in [p.split("'")[1] for p in q.split(" and ") if " in parents" in p]:
                if p_candidate not in item.get("parents", []):
                    parent_check_ok = False
            if parent_check_ok:
                matched.append({"id": fid, "name": item["name"], "parents": list(item.get("parents", []))})
        return FakeDriveExecutable({"files": matched})

    def create(self, body: dict[str, Any], media_body: Any = None, **kwargs: Any) -> FakeDriveExecutable:
        fid = self._next_id()
        raw_bytes = b""
        if media_body is not None:
            if hasattr(media_body, "_fd"):
                media_body._fd.seek(0)
                raw_bytes = media_body._fd.read()
            elif isinstance(media_body, bytes):
                raw_bytes = media_body
        entry = {
            "id": fid,
            "name": body["name"],
            "mimeType": body.get("mimeType", ""),
            "parents": list(body.get("parents", [])),
            "trashed": False,
            "bytes": raw_bytes,
        }
        self.store[fid] = entry
        self.changes_log.append({"fileId": fid, "removed": False, "file": entry})
        return FakeDriveExecutable({"id": fid})

    def update(
        self,
        fileId: str,
        body: dict[str, Any] | None = None,
        media_body: Any = None,
        addParents: str | None = None,
        removeParents: str | None = None,
        **kwargs: Any,
    ) -> FakeDriveExecutable:
        entry = self.store[fileId]
        if body and "trashed" in body:
            entry["trashed"] = bool(body["trashed"])
        if removeParents and removeParents in entry["parents"]:
            entry["parents"].remove(removeParents)
        if addParents and addParents not in entry["parents"]:
            entry["parents"].append(addParents)
        if media_body is not None:
            if hasattr(media_body, "_fd"):
                media_body._fd.seek(0)
                entry["bytes"] = media_body._fd.read()
            elif isinstance(media_body, bytes):
                entry["bytes"] = media_body
        self.changes_log.append({"fileId": fileId, "removed": entry["trashed"], "file": entry})
        return FakeDriveExecutable({"id": fileId, "parents": list(entry["parents"])})

    def get_media(self, fileId: str) -> FakeDriveExecutable:
        return FakeDriveExecutable(self.store[fileId]["bytes"])


class FakeDriveChangesResource:
    def __init__(self, files_res: FakeDriveFilesResource) -> None:
        self._files = files_res

    def getStartPageToken(self) -> FakeDriveExecutable:
        return FakeDriveExecutable({"startPageToken": str(len(self._files.changes_log))})

    def list(self, pageToken: str, **kwargs: Any) -> FakeDriveExecutable:
        idx = int(pageToken)
        new_changes = self._files.changes_log[idx:]
        new_token = str(len(self._files.changes_log))
        return FakeDriveExecutable({"changes": new_changes, "newStartPageToken": new_token})


class FakeDriveService:
    def __init__(self) -> None:
        self._files = FakeDriveFilesResource()
        self._changes = FakeDriveChangesResource(self._files)

    def files(self) -> FakeDriveFilesResource:
        return self._files

    def changes(self) -> FakeDriveChangesResource:
        return self._changes


def test_atomic_write_and_frontmatter_roundtrip(tmp_path: Path) -> None:
    backend = LocalSyncBackend(tmp_path / "GeminiHub")
    pushed = backend.push_note(
        "Use batchUpdate with fixed File ID!\nSecond line.",
        source_device="Workstation-Win11",
        source_surface="chrome_extension",
        source_url="https://gemini.google.com/app/abc123",
        workspace_hint="Gemini_Hub",
    )
    assert pushed.file_path is not None and pushed.file_path.exists()
    # Ensure no leftover .tmp files exist
    assert not [p for p in backend.inbox_dir.iterdir() if p.name.startswith(".")]

    parsed = parse_inbox_note(pushed.file_path.read_text(encoding="utf-8"), pushed.file_path)
    assert parsed.note_id == pushed.note_id
    assert parsed.source_device == "Workstation-Win11"
    assert parsed.source_surface == "chrome_extension"
    assert parsed.source_url == "https://gemini.google.com/app/abc123"
    assert parsed.workspace_hint == "Gemini_Hub"
    assert "Use batchUpdate with fixed File ID!" in parsed.content


def test_windows_file_lock_exponential_backoff_retry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src = tmp_path / "note.tmp"
    dst = tmp_path / "note.md"
    src.write_text("hello", encoding="utf-8")

    attempts = {"count": 0}
    delays: list[float] = []
    real_replace = __import__("os").replace

    def flaky_replace(a: Path, b: Path) -> None:
        attempts["count"] += 1
        if attempts["count"] < 4:
            raise PermissionError(32, "The process cannot access the file because it is being used by Google Drive")
        real_replace(a, b)

    monkeypatch.setattr("gemini_hub.storage.local_sync.os.replace", flaky_replace)
    atomic_replace_with_retry(src, dst, max_attempts=5, base_delay=0.01, sleep_fn=delays.append)

    assert attempts["count"] == 4
    assert delays == [0.01, 0.02, 0.04]
    assert dst.read_text(encoding="utf-8") == "hello"


def test_windows_file_lock_exhaustion_cleans_up_tmp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def always_locked(a: Path, b: Path) -> None:
        raise PermissionError("Locked permanently")

    monkeypatch.setattr("gemini_hub.storage.local_sync.os.replace", always_locked)
    with pytest.raises(PermissionError):
        atomic_write_text(tmp_path / "fail.md", "secret", max_attempts=3, sleep_fn=lambda _: None)

    # Hidden .tmp file must be cleaned up on failure
    assert list(tmp_path.iterdir()) == []


def test_consume_and_recall_notes(tmp_path: Path) -> None:
    backend = LocalSyncBackend(tmp_path / "GeminiHub")
    n1 = backend.push_note("First note", source_device="MacBook", workspace_hint="Gemini_Hub")
    n2 = backend.push_note("Accidental second note", source_device="MacBook")

    recalled = backend.recall_latest_note()
    assert recalled is not None
    assert recalled.note_id == n2.note_id
    assert recalled.content == "Accidental second note"

    # Non-matching workspace does not consume Gemini_Hub-targeted note
    assert backend.consume_unread_notes(workspace_paths=["/Users/dev/OtherProject"]) == []

    # Matching workspace consumes n1 and moves it into archive/inbox/
    consumed = backend.consume_unread_notes(workspace_paths=["C:\\Projects\\Gemini_Hub"])
    assert len(consumed) == 1
    assert consumed[0].note_id == n1.note_id
    assert backend.list_unread_notes() == []
    assert (backend.archive_inbox_dir / f"{n1.note_id}.md").is_file()

    # Plain .txt file dropped from mobile Share-to-Drive (no frontmatter) is also consumed cleanly
    mobile_txt = backend.inbox_dir / "commute_idea.txt"
    mobile_txt.write_text("Idea from phone Gemini App while away from PC", encoding="utf-8")
    mobile_consumed = backend.consume_unread_notes()
    assert len(mobile_consumed) == 1
    assert mobile_consumed[0].content == "Idea from phone Gemini App while away from PC"
    assert (backend.archive_inbox_dir / "commute_idea.txt").is_file()


def test_multi_machine_registry_reuse_and_merge(tmp_path: Path) -> None:
    assert normalize_workspace_key(r"C:\Projects\Gemini_Hub\\") == "Gemini_Hub"
    assert normalize_workspace_key("/home/alice/code/my-app") == "my-app"

    state_dir = tmp_path / "state"
    mgr_pc1 = RegistryManager(state_dir)
    reg_pc1 = HubRegistry(now_doc_id="FIXED_NOW_DOC_123", now_doc_title="⚡ 刚刚 (Gemini Hub Now)")
    reg_pc1.set_project_doc(r"C:\Projects\Gemini_Hub", "PROJ_DOC_GH", "📁 Gemini_Hub", device_name="PC-1")
    mgr_pc1.save(reg_pc1)

    # Simulate PC-2 having created a different project while unaware of PC-1's latest project
    mgr_pc2 = RegistryManager(state_dir)
    reg_pc2 = HubRegistry()  # PC-2 didn't know now_doc_id yet in memory
    reg_pc2.set_project_doc("/Users/bob/AnotherRepo", "PROJ_DOC_AR", "📁 AnotherRepo", device_name="PC-2")
    merged = mgr_pc2.save(reg_pc2, merge_existing=True)

    assert merged.now_doc_id == "FIXED_NOW_DOC_123"
    assert merged.now_doc_url == "https://docs.google.com/document/d/FIXED_NOW_DOC_123/edit"
    assert merged.get_project_doc_id("Gemini_Hub") == "PROJ_DOC_GH"
    assert merged.get_project_doc_id("AnotherRepo") == "PROJ_DOC_AR"


def test_pure_api_backend_incremental_sync_between_two_machines(tmp_path: Path) -> None:
    fake_drive = FakeDriveService()
    pc1_mirror = tmp_path / "pc1_mirror"
    pc2_mirror = tmp_path / "pc2_mirror"

    pc1 = PureAPIBackend(pc1_mirror, drive_service=fake_drive)
    pc2 = PureAPIBackend(pc2_mirror, drive_service=fake_drive)

    # PC1 initializes registry and pushes a note
    reg1 = RegistryManager(pc1.state_dir).load()
    reg1.now_doc_id = "SHARED_DOC_999"
    RegistryManager(pc1.state_dir).save(reg1)
    pc1.sync_registry()
    pc1.push_note("Hello from Linux Wayland PC1!", source_device="Arch-PC1", source_surface="cli")

    # PC2 bootstraps registry & pulls unread inbox notes from remote Drive
    synced_reg2 = pc2.sync_registry()
    assert synced_reg2.now_doc_id == "SHARED_DOC_999"
    downloaded = pc2.sync_from_remote()
    assert downloaded == 1

    # PC2 Hook consumes note locally (<50ms local path), then daemon syncs archival back to Drive
    consumed = pc2.consume_unread_notes()
    assert len(consumed) == 1
    assert "Hello from Linux Wayland PC1!" in consumed[0].content
    pc2.sync_from_remote()

    # Incremental changes.list on PC1 sees remote archival and removes stale local unread copy
    pc1.sync_from_remote()
    assert pc1.list_unread_notes() == []
    # Push second note on PC2 and pull via incremental changes.list token on PC1
    pc2.push_note("Reply from PC2!", source_device="Ubuntu-PC2")
    assert pc1.sync_from_remote() == 1
    notes_on_pc1 = pc1.list_unread_notes()
    assert len(notes_on_pc1) == 1
    assert notes_on_pc1[0].content == "Reply from PC2!"
    assert json.loads(pc1.sync_state_path.read_text(encoding="utf-8"))["changes_page_token"] is not None
