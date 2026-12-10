"""Clientless Google Drive v3 API mirror backend (~/.cache/gemini-hub/mirror/)."""

from __future__ import annotations

import io
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from gemini_hub.storage.local_sync import InboxNote, LocalSyncBackend, atomic_write_text
from gemini_hub.storage.registry import HubRegistry, RegistryManager

FOLDER_MIME = "application/vnd.google-apps.folder"
MARKDOWN_MIME = "text/markdown; charset=utf-8"
TEXT_MIME = "text/plain; charset=utf-8"
JSON_MIME = "application/json; charset=utf-8"
INBOX_SUFFIXES = (".md", ".txt")


class PureAPIBackend(LocalSyncBackend):
    """Pure Google Drive API backend maintaining a fast local mirror cache."""

    mode_name: str = "pure_api"

    def __init__(self, mirror_dir: Path, drive_service: Any = None, hub_folder_name: str = "GeminiHub") -> None:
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
            "remote_inbox_ids": {},
            "pending_uploads": [],
            "archived_filenames": [],
            "registry_file_id": None,
        }

    def _save_sync_state(self, state: dict[str, Any]) -> None:
        self.ensure_layout()
        atomic_write_text(self.sync_state_path, json.dumps(state, indent=2, ensure_ascii=False) + "\n")

    def _find_or_create_folder(self, name: str, parent_id: str | None = None) -> str:
        assert self._drive is not None
        escaped = name.replace("'", "\\'")
        q_parts = [f"name = '{escaped}'", f"mimeType = '{FOLDER_MIME}'", "trashed = false"]
        if parent_id:
            q_parts.append(f"'{parent_id}' in parents")
        resp = self._drive.files().list(q=" and ".join(q_parts), spaces="drive", fields="files(id, name)", pageSize=5).execute()
        files = resp.get("files", [])
        if files:
            return str(files[0]["id"])
        body: dict[str, Any] = {"name": name, "mimeType": FOLDER_MIME}
        if parent_id:
            body["parents"] = [parent_id]
        return str(self._drive.files().create(body=body, fields="id").execute()["id"])

    def ensure_remote_folders(self) -> HubRegistry:
        reg_mgr = RegistryManager(self.state_dir)
        reg = reg_mgr.load()
        if self._drive is None:
            return reg
        changed = False
        if not reg.hub_folder_id:
            reg.hub_folder_id, changed = self._find_or_create_folder(self.hub_folder_name), True
        for attr, folder_name in (("inbox_folder_id", "inbox"), ("archive_folder_id", "archive"), ("state_folder_id", "state")):
            if not getattr(reg, attr):
                setattr(reg, attr, self._find_or_create_folder(folder_name, reg.hub_folder_id))
                changed = True
        return reg_mgr.save(reg) if changed else reg

    def _upload_bytes_file(
        self, name: str, parent_id: str, raw_bytes: bytes, mime_type: str, existing_file_id: str | None = None
    ) -> str:
        assert self._drive is not None
        try:
            from googleapiclient.http import MediaIoBaseUpload

            media: Any = MediaIoBaseUpload(io.BytesIO(raw_bytes), mimetype=mime_type, resumable=False)
        except ImportError:
            media = raw_bytes
        if existing_file_id:
            return str(self._drive.files().update(fileId=existing_file_id, media_body=media, fields="id").execute()["id"])
        body = {"name": name, "parents": [parent_id], "mimeType": mime_type}
        return str(self._drive.files().create(body=body, media_body=media, fields="id").execute()["id"])

    def _download_file_text(self, file_id: str) -> str:
        assert self._drive is not None
        data = self._drive.files().get_media(fileId=file_id).execute()
        return data.decode("utf-8", errors="replace") if isinstance(data, bytes) else str(data)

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
                fid = self._upload_bytes_file(fname, reg.inbox_folder_id, note.file_path.read_bytes(), MARKDOWN_MIME)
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

    def consume_unread_notes(self, workspace_paths: Sequence[str] | None = None) -> list[InboxNote]:
        consumed = super().consume_unread_notes(workspace_paths=workspace_paths)
        if not consumed or self._drive is None:
            return consumed
        try:
            reg = self.ensure_remote_folders()
            if not reg.inbox_folder_id or not reg.archive_folder_id:
                return consumed
            state = self._load_sync_state()
            remote_ids: dict[str, str] = state.setdefault("remote_inbox_ids", {})
            archived_set: set[str] = set(state.get("archived_filenames", []))
            for note in consumed:
                if note.file_path is None:
                    continue
                fname = note.file_path.name
                archived_set.add(fname)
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
            state["archived_filenames"] = sorted(archived_set)[-500:]
            self._save_sync_state(state)
        except Exception:
            pass
        return consumed

    def recall_latest_note(self) -> InboxNote | None:
        files = self._iter_inbox_files()
        target_name = files[-1].name if files else None
        note = super().recall_latest_note()
        if note is None or target_name is None:
            return None
        state = self._load_sync_state()
        fid = state.get("remote_inbox_ids", {}).pop(target_name, None)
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
        reg_mgr = RegistryManager(self.state_dir)
        local_reg = reg_mgr.load()
        if self._drive is None:
            return local_reg
        local_reg.merge_from(self.ensure_remote_folders())
        assert local_reg.state_folder_id is not None

        state = self._load_sync_state()
        reg_fid = state.get("registry_file_id")
        if not reg_fid:
            q = f"name = 'registry.json' and '{local_reg.state_folder_id}' in parents and trashed = false"
            found = self._drive.files().list(q=q, spaces="drive", fields="files(id, name)", pageSize=3).execute().get("files", [])
            if found:
                reg_fid = str(found[0]["id"])
        if reg_fid:
            try:
                remote_raw = json.loads(self._download_file_text(reg_fid))
                if isinstance(remote_raw, dict):
                    local_reg.merge_from(HubRegistry.from_dict(remote_raw))
            except Exception:
                pass

        saved = reg_mgr.save(local_reg)
        payload = self.state_dir.joinpath("registry.json").read_bytes()
        state["registry_file_id"] = self._upload_bytes_file(
            "registry.json", saved.state_folder_id, payload, JSON_MIME, existing_file_id=reg_fid  # type: ignore[arg-type]
        )
        self._save_sync_state(state)
        return saved

    def sync_from_remote(self) -> int:
        if self._drive is None:
            return 0
        self.ensure_layout()
        reg = self.ensure_remote_folders()
        assert reg.inbox_folder_id is not None and reg.archive_folder_id is not None

        state = self._load_sync_state()
        remote_ids: dict[str, str] = state.setdefault("remote_inbox_ids", {})
        archived_set: set[str] = set(state.get("archived_filenames", []))
        if self.archive_inbox_dir.is_dir():
            archived_set.update(p.name for p in self.archive_inbox_dir.iterdir() if p.is_file() and p.suffix.lower() in INBOX_SUFFIXES)

        still_pending: list[str] = []
        for fname in state.get("pending_uploads", []):
            local_path = self.inbox_dir / fname
            if not local_path.is_file():
                continue
            try:
                mime = TEXT_MIME if fname.lower().endswith(".txt") else MARKDOWN_MIME
                remote_ids[fname] = self._upload_bytes_file(fname, reg.inbox_folder_id, local_path.read_bytes(), mime)
            except Exception:
                still_pending.append(fname)
        state["pending_uploads"] = still_pending

        for fname in list(archived_set):
            fid = remote_ids.get(fname)
            if fid:
                try:
                    self._drive.files().update(
                        fileId=fid, addParents=reg.archive_folder_id, removeParents=reg.inbox_folder_id, fields="id, parents"
                    ).execute()
                    remote_ids.pop(fname, None)
                except Exception:
                    pass

        downloaded = 0
        page_token: str | None = state.get("changes_page_token")
        candidates: list[dict[str, Any]] = []

        if not page_token:
            q = f"'{reg.inbox_folder_id}' in parents and trashed = false"
            remote_files = self._drive.files().list(q=q, spaces="drive", fields="files(id, name, parents)", pageSize=100).execute().get("files", [])
            remote_names = {str(f.get("name", "")) for f in remote_files}
            for tracked in list(remote_ids.keys()):
                if tracked not in remote_names and tracked not in still_pending:
                    (self.inbox_dir / tracked).unlink(missing_ok=True)
                    remote_ids.pop(tracked, None)
            candidates.extend(remote_files)
            page_token = self._drive.changes().getStartPageToken().execute().get("startPageToken")
        else:
            cur_token: str | None = page_token
            while cur_token:
                chg_resp = self._drive.changes().list(
                    pageToken=cur_token,
                    spaces="drive",
                    fields="newStartPageToken, nextPageToken, changes(fileId, removed, file(id, name, parents, trashed))",
                ).execute()
                for chg in chg_resp.get("changes", []):
                    fobj = chg.get("file") or {}
                    fname, parents = fobj.get("name", ""), fobj.get("parents") or []
                    if chg.get("removed") or fobj.get("trashed") or reg.inbox_folder_id not in parents:
                        if fname and (self.inbox_dir / fname).is_file():
                            (self.inbox_dir / fname).unlink(missing_ok=True)
                        remote_ids.pop(fname, None)
                    elif fname.lower().endswith(INBOX_SUFFIXES):
                        candidates.append(fobj)
                if chg_resp.get("newStartPageToken"):
                    page_token = chg_resp["newStartPageToken"]
                cur_token = chg_resp.get("nextPageToken")

        for fobj in candidates:
            fid, fname = str(fobj["id"]), str(fobj["name"])
            if not fname.lower().endswith(INBOX_SUFFIXES) or fname.startswith(".") or fname in archived_set:
                continue
            local_target = self.inbox_dir / fname
            remote_ids[fname] = fid
            if not local_target.exists():
                atomic_write_text(local_target, self._download_file_text(fid))
                downloaded += 1

        state["changes_page_token"] = page_token
        state["archived_filenames"] = sorted(archived_set)[-500:]
        self._save_sync_state(state)
        return downloaded
