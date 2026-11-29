"""Clientless Google Drive v3 API mirror backend (~/.cache/gemini-hub/mirror/).

Ensures Linux / clientless users get the exact same <50ms pure-local Hook speed
while keeping `inbox/`, `archive/`, and `state/registry.json` incrementally synced
with Google Drive via `changes.list` and `files` APIs.
"""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

from gemini_hub.storage.local_sync import InboxNote, LocalSyncBackend, atomic_write_text
from gemini_hub.storage.registry import HubRegistry, RegistryManager

FOLDER_MIME = "application/vnd.google-apps.folder"
MARKDOWN_MIME = "text/markdown; charset=utf-8"
JSON_MIME = "application/json; charset=utf-8"


class PureAPIBackend(LocalSyncBackend):
    """Pure Google Drive API backend maintaining a fast local mirror cache."""

    mode_name: str = "pure_api"

    def __init__(
        self,
        mirror_dir: Path,
        drive_service: Any = None,
        hub_folder_name: str = "GeminiHub",
    ) -> None:
        super().__init__(mirror_dir)
        self._drive = drive_service
        self.hub_folder_name = hub_folder_name
        self.sync_state_path = self.state_dir / "api_sync_state.json"

    def attach_drive_service(self, drive_service: Any) -> None:
        self._drive = drive_service

    def _load_sync_state(self) -> dict[str, Any]:
        if self.sync_state_path.is_file():
            try:
                data = json.loads(self.sync_state_path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data
            except Exception:
                pass
        return {
            "changes_page_token": None,
            "remote_inbox_ids": {},  # filename -> drive_file_id
            "pending_uploads": [],  # filenames created while offline
            "archived_filenames": [],  # filenames consumed locally
            "registry_file_id": None,
        }

    def _save_sync_state(self, state: dict[str, Any]) -> None:
        self.ensure_layout()
        atomic_write_text(
            self.sync_state_path,
            json.dumps(state, indent=2, ensure_ascii=False) + "\n",
        )

    def _find_or_create_folder(self, name: str, parent_id: str | None = None) -> str:
        assert self._drive is not None
        escaped_name = name.replace("'", "\\'")
        q_parts = [
            f"name = '{escaped_name}'",
            f"mimeType = '{FOLDER_MIME}'",
            "trashed = false",
        ]
        if parent_id:
            q_parts.append(f"'{parent_id}' in parents")
        query = " and ".join(q_parts)
        resp = (
            self._drive.files()
            .list(q=query, spaces="drive", fields="files(id, name)", pageSize=5)
            .execute()
        )
        files = resp.get("files", [])
        if files:
            return str(files[0]["id"])

        body: dict[str, Any] = {"name": name, "mimeType": FOLDER_MIME}
        if parent_id:
            body["parents"] = [parent_id]
        created = self._drive.files().create(body=body, fields="id").execute()
        return str(created["id"])

    def ensure_remote_folders(self) -> HubRegistry:
        """Ensure GeminiHub/{inbox,archive,state} exist on Google Drive and save IDs in registry."""
        reg_mgr = RegistryManager(self.state_dir)
        reg = reg_mgr.load()
        if self._drive is None:
            return reg

        changed = False
        if not reg.hub_folder_id:
            reg.hub_folder_id = self._find_or_create_folder(self.hub_folder_name)
            changed = True
        if not reg.inbox_folder_id:
            reg.inbox_folder_id = self._find_or_create_folder("inbox", reg.hub_folder_id)
            changed = True
        if not reg.archive_folder_id:
            reg.archive_folder_id = self._find_or_create_folder("archive", reg.hub_folder_id)
            changed = True
        if not reg.state_folder_id:
            reg.state_folder_id = self._find_or_create_folder("state", reg.hub_folder_id)
            changed = True

        if changed:
            reg_mgr.save(reg)
        return reg

    def _upload_bytes_file(
        self,
        name: str,
        parent_id: str,
        raw_bytes: bytes,
        mime_type: str,
        existing_file_id: str | None = None,
    ) -> str:
        assert self._drive is not None
        try:
            from googleapiclient.http import MediaIoBaseUpload

            media = MediaIoBaseUpload(io.BytesIO(raw_bytes), mimetype=mime_type, resumable=False)
        except ImportError:
            # Allow lightweight mock testing when googleapiclient is stubbed
            media = raw_bytes  # type: ignore[assignment]

        if existing_file_id:
            res = (
                self._drive.files()
                .update(fileId=existing_file_id, media_body=media, fields="id")
                .execute()
            )
            return str(res["id"])

        body = {"name": name, "parents": [parent_id], "mimeType": mime_type}
        res = self._drive.files().create(body=body, media_body=media, fields="id").execute()
        return str(res["id"])

    def _download_file_text(self, file_id: str) -> str:
        assert self._drive is not None
        req = self._drive.files().get_media(fileId=file_id)
        data = req.execute()
        if isinstance(data, bytes):
            return data.decode("utf-8", errors="replace")
        return str(data)

    def push_note(
        self,
        content: str,
        *,
        source_device: str,
        source_surface: str = "cli",
        source_url: str = "",
        workspace_hint: str = "",
    ) -> InboxNote:
        note = super().push_note(
            content,
            source_device=source_device,
            source_surface=source_surface,
            source_url=source_url,
            workspace_hint=workspace_hint,
        )
        assert note.file_path is not None
        fname = note.file_path.name
        state = self._load_sync_state()

        if self._drive is not None:
            try:
                reg = self.ensure_remote_folders()
                assert reg.inbox_folder_id is not None
                fid = self._upload_bytes_file(
                    fname,
                    reg.inbox_folder_id,
                    note.file_path.read_bytes(),
                    MARKDOWN_MIME,
                )
                state.setdefault("remote_inbox_ids", {})[fname] = fid
                self._save_sync_state(state)
                return note
            except Exception:
                pass

        pending = state.setdefault("pending_uploads", [])
        if fname not in pending:
            pending.append(fname)
        self._save_sync_state(state)
        return note

    def recall_latest_note(self) -> InboxNote | None:
        files = self._iter_inbox_files()
        target_name = files[-1].name if files else None
        note = super().recall_latest_note()
        if note is None or target_name is None:
            return None

        state = self._load_sync_state()
        remote_ids: dict[str, str] = state.get("remote_inbox_ids", {})
        fid = remote_ids.pop(target_name, None)
        if target_name in state.get("pending_uploads", []):
            state["pending_uploads"].remove(target_name)
        if fid and self._drive is not None:
            try:
                self._drive.files().update(fileId=fid, body={"trashed": True}).execute()
            except Exception:
                pass
        self._save_sync_state(state)
        return note

    def sync_registry(self) -> HubRegistry:
        """Bidirectionally sync and merge state/registry.json with remote Drive state folder."""
        reg_mgr = RegistryManager(self.state_dir)
        local_reg = reg_mgr.load()
        if self._drive is None:
            return local_reg

        reg = self.ensure_remote_folders()
        local_reg.merge_from(reg)
        assert local_reg.state_folder_id is not None

        state = self._load_sync_state()
        reg_fid = state.get("registry_file_id")
        if not reg_fid:
            q = (
                f"name = 'registry.json' and '{local_reg.state_folder_id}' in parents "
                "and trashed = false"
            )
            resp = (
                self._drive.files()
                .list(q=q, spaces="drive", fields="files(id, name)", pageSize=3)
                .execute()
            )
            found = resp.get("files", [])
            if found:
                reg_fid = str(found[0]["id"])

        if reg_fid:
            try:
                remote_raw = json.loads(self._download_file_text(reg_fid))
                if isinstance(remote_raw, dict):
                    remote_reg = HubRegistry.from_dict(remote_raw)
                    local_reg.merge_from(remote_reg)
            except Exception:
                pass

        saved = reg_mgr.save(local_reg)
        payload_bytes = self.state_dir.joinpath("registry.json").read_bytes()
        reg_fid = self._upload_bytes_file(
            "registry.json",
            saved.state_folder_id,  # type: ignore[arg-type]
            payload_bytes,
            JSON_MIME,
            existing_file_id=reg_fid,
        )
        state["registry_file_id"] = reg_fid
        self._save_sync_state(state)
        return saved

    def sync_from_remote(self) -> int:
        """Incrementally sync remote GeminiHub/inbox/ to local mirror and archive consumed notes.

        Returns the number of newly downloaded unread inbox notes.
        """
        if self._drive is None:
            return 0

        self.ensure_layout()
        reg = self.ensure_remote_folders()
        assert reg.inbox_folder_id is not None
        assert reg.archive_folder_id is not None

        state = self._load_sync_state()
        remote_ids: dict[str, str] = state.setdefault("remote_inbox_ids", {})
        archived_set: set[str] = set(state.get("archived_filenames", []))
        if self.archive_inbox_dir.is_dir():
            for p in self.archive_inbox_dir.iterdir():
                if p.is_file() and p.suffix.lower() == ".md":
                    archived_set.add(p.name)

        # 1. Flush any pending offline uploads still unread locally
        still_pending: list[str] = []
        for fname in state.get("pending_uploads", []):
            local_path = self.inbox_dir / fname
            if not local_path.is_file():
                continue
            try:
                fid = self._upload_bytes_file(
                    fname,
                    reg.inbox_folder_id,
                    local_path.read_bytes(),
                    MARKDOWN_MIME,
                )
                remote_ids[fname] = fid
            except Exception:
                still_pending.append(fname)
        state["pending_uploads"] = still_pending

        # 2. Move locally consumed notes out of remote inbox/ into remote archive/
        for fname in list(archived_set):
            fid = remote_ids.get(fname)
            if fid:
                try:
                    self._drive.files().update(
                        fileId=fid,
                        addParents=reg.archive_folder_id,
                        removeParents=reg.inbox_folder_id,
                        fields="id, parents",
                    ).execute()
                    remote_ids.pop(fname, None)
                except Exception:
                    pass

        # 3. Incremental pull via Drive changes.list (or initial bootstrap via files.list)
        downloaded = 0
        page_token: str | None = state.get("changes_page_token")
        candidate_files: list[dict[str, Any]] = []

        if not page_token:
            q = f"'{reg.inbox_folder_id}' in parents and trashed = false"
            resp = (
                self._drive.files()
                .list(q=q, spaces="drive", fields="files(id, name, parents)", pageSize=100)
                .execute()
            )
            remote_inbox_files = resp.get("files", [])
            remote_inbox_names = {str(f.get("name", "")) for f in remote_inbox_files}
            # Any file previously uploaded from this mirror that is no longer in remote inbox
            # was already consumed or recalled on another machine.
            for tracked_name in list(remote_ids.keys()):
                if tracked_name not in remote_inbox_names and tracked_name not in still_pending:
                    (self.inbox_dir / tracked_name).unlink(missing_ok=True)
                    remote_ids.pop(tracked_name, None)
            candidate_files.extend(remote_inbox_files)
            token_resp = self._drive.changes().getStartPageToken().execute()
            page_token = token_resp.get("startPageToken")
        else:
            cur_token: str | None = page_token
            while cur_token:
                chg_resp = (
                    self._drive.changes()
                    .list(
                        pageToken=cur_token,
                        spaces="drive",
                        fields="newStartPageToken, nextPageToken, changes(fileId, removed, file(id, name, parents, trashed))",
                    )
                    .execute()
                )
                for chg in chg_resp.get("changes", []):
                    fobj = chg.get("file") or {}
                    fname = fobj.get("name", "")
                    parents = fobj.get("parents") or []
                    if chg.get("removed") or fobj.get("trashed") or reg.inbox_folder_id not in parents:
                        # If removed/archived on another machine, remove local unread copy
                        if fname and (self.inbox_dir / fname).is_file():
                            (self.inbox_dir / fname).unlink(missing_ok=True)
                        remote_ids.pop(fname, None)
                    elif fname.endswith(".md"):
                        candidate_files.append(fobj)

                if chg_resp.get("newStartPageToken"):
                    page_token = chg_resp["newStartPageToken"]
                cur_token = chg_resp.get("nextPageToken")

        for fobj in candidate_files:
            fid = str(fobj["id"])
            fname = str(fobj["name"])
            if not fname.endswith(".md") or fname.startswith("."):
                continue
            if fname in archived_set:
                continue
            local_target = self.inbox_dir / fname
            remote_ids[fname] = fid
            if not local_target.exists():
                text = self._download_file_text(fid)
                atomic_write_text(local_target, text)
                downloaded += 1

        state["changes_page_token"] = page_token
        state["archived_filenames"] = sorted(archived_set)[-500:]
        self._save_sync_state(state)
        return downloaded
