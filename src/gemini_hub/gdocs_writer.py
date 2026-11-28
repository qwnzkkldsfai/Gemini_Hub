"""Google Drive v3 / Docs v1 OAuth and Fixed-ID In-Place Rolling Whiteboard Writer."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from gemini_hub.config import HubConfig, ensure_secure_dir, set_secure_file_permissions
from gemini_hub.i18n import t
from gemini_hub.storage.local_sync import atomic_write_text
from gemini_hub.storage.registry import HubRegistry, RegistryManager, normalize_workspace_key
from gemini_hub.summarizer import HandoffEntry

GOOGLE_OAUTH_SCOPES = [
    "https://www.googleapis.com/auth/drive.file",
    "https://www.googleapis.com/auth/documents",
]
GDOC_MIME = "application/vnd.google-apps.document"


def utf16_len(text: str) -> int:
    """Return string length in UTF-16 code units (required by Google Docs API v1 indices)."""
    return len(text.encode("utf-16-le")) // 2


def load_or_refresh_credentials(config: HubConfig, interactive: bool = False) -> Any:
    """Load OAuth user token from token.json, refreshing or running browser flow if requested."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow

    creds: Any = None
    if config.token_path.is_file():
        creds = Credentials.from_authorized_user_file(str(config.token_path), GOOGLE_OAUTH_SCOPES)

    if creds and creds.valid:
        return creds

    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
        ensure_secure_dir(config.config_dir)
        config.token_path.write_text(creds.to_json(), encoding="utf-8")
        set_secure_file_permissions(config.token_path)
        return creds

    if not interactive:
        raise RuntimeError(
            f"OAuth token missing or expired at {config.token_path}. Run `gemini-hub auth` first."
        )

    if not config.credentials_path.is_file():
        raise FileNotFoundError(
            f"OAuth client secret file not found at {config.credentials_path}. "
            "Download Desktop OAuth client JSON from Google Cloud Console and save it there."
        )

    flow = InstalledAppFlow.from_client_secrets_file(
        str(config.credentials_path), GOOGLE_OAUTH_SCOPES
    )
    creds = flow.run_local_server(port=0)
    ensure_secure_dir(config.config_dir)
    config.token_path.write_text(creds.to_json(), encoding="utf-8")
    set_secure_file_permissions(config.token_path)
    return creds


def build_google_services(config: HubConfig, interactive: bool = False) -> tuple[Any, Any]:
    """Return (drive_v3_service, docs_v1_service) authenticated with user's OAuth token."""
    from googleapiclient.discovery import build

    creds = load_or_refresh_credentials(config, interactive=interactive)
    drive_service = build("drive", "v3", credentials=creds, cache_discovery=False)
    docs_service = build("docs", "v1", credentials=creds, cache_discovery=False)
    return drive_service, docs_service


@dataclass
class StyledSpan:
    """UTF-16 range inside the generated Google Doc text for heading or bold styling."""

    start_index: int
    end_index: int
    heading_style: str | None = None  # e.g. "HEADING_1", "HEADING_2", "HEADING_3"
    bold: bool = False


def render_whiteboard_document(
    title: str,
    entries: list[HandoffEntry],
    lang: str = "en",
) -> tuple[str, list[StyledSpan]]:
    """Compose complete Google Doc text and exact UTF-16 styling spans for batchUpdate."""
    chunks: list[str] = []
    spans: list[StyledSpan] = []
    cursor = 1  # Google Docs body text always begins at index 1

    def _append(text: str, heading: str | None = None, bold: bool = False) -> None:
        nonlocal cursor
        length = utf16_len(text)
        if length == 0:
            return
        start = cursor
        end = cursor + length
        chunks.append(text)
        cursor = end
        if heading or bold:
            spans.append(
                StyledSpan(start_index=start, end_index=end, heading_style=heading, bold=bold)
            )

    def _append_kv_line(label: str, value: str) -> None:
        if not value:
            return
        prefix = f"• {label}: "
        _append(prefix, bold=True)
        _append(f"{value}\n")

    # Document banner
    _append(f"{title}\n", heading="HEADING_1")
    _append(f"{t('now_doc_banner', lang=lang)}\n")

    for idx, entry in enumerate(entries):
        if idx == 0:
            section_header = (
                f"{t('entry_latest_tag', lang=lang)} — [{entry.workspace_name}] ({entry.timestamp})\n"
            )
            _append(section_header, heading="HEADING_2")
        else:
            section_header = (
                f"{t('entry_history_tag', lang=lang, index=idx)} — [{entry.workspace_name}] ({entry.timestamp})\n"
            )
            _append(section_header, heading="HEADING_3")

        _append_kv_line(
            t("label_device", lang=lang),
            f"{entry.device_name}  |  {t('label_model', lang=lang)}: {entry.model_name}",
        )
        _append_kv_line(t("label_user_goal", lang=lang), entry.user_goal)
        if entry.modified_files:
            _append_kv_line(
                t("label_modified_files", lang=lang), ", ".join(entry.modified_files)
            )

        _append(f"{t('label_summary', lang=lang)}:\n", bold=True)
        for pt in entry.summary_points:
            _append(f"  - {pt}\n")

        if entry.focus_points:
            _append(f"{t('label_focus', lang=lang)}:\n", bold=True)
            for fp in entry.focus_points:
                _append(f"  - {fp}\n")

        _append("\n")

    return "".join(chunks), spans


def extract_document_end_index(doc_payload: dict[str, Any]) -> int:
    """Extract trailing endIndex from a Google Docs documents.get() response."""
    body = doc_payload.get("body") or {}
    content = body.get("content") or []
    if not content:
        return 1
    last_elem = content[-1]
    return max(1, int(last_elem.get("endIndex", 1)))


def build_in_place_overwrite_requests(
    existing_end_index: int,
    new_text: str,
    spans: list[StyledSpan],
) -> list[dict[str, Any]]:
    """Construct atomic Google Docs batchUpdate requests to wipe & rewrite a fixed Doc in-place."""
    requests: list[dict[str, Any]] = []

    # 1. Clear previous body content (Google Docs forbids deleting the final newline at endIndex - 1)
    if existing_end_index > 2:
        requests.append(
            {
                "deleteContentRange": {
                    "range": {
                        "startIndex": 1,
                        "endIndex": existing_end_index - 1,
                    }
                }
            }
        )

    if not new_text:
        return requests

    # 2. Insert fresh rolling-window content at index 1
    requests.append(
        {
            "insertText": {
                "location": {"index": 1},
                "text": new_text,
            }
        }
    )

    # 3. Apply native headings (collapsible in Google Docs!) and bold metadata spans
    for sp in spans:
        if sp.heading_style:
            requests.append(
                {
                    "updateParagraphStyle": {
                        "range": {"startIndex": sp.start_index, "endIndex": sp.end_index},
                        "paragraphStyle": {"namedStyleType": sp.heading_style},
                        "fields": "namedStyleType",
                    }
                }
            )
        if sp.bold:
            requests.append(
                {
                    "updateTextStyle": {
                        "range": {"startIndex": sp.start_index, "endIndex": sp.end_index},
                        "textStyle": {"bold": True},
                        "fields": "bold",
                    }
                }
            )

    return requests


class GDocsWhiteboardWriter:
    """Manages fixed-File-ID 'Now' and per-project Google Docs with a rolling N-entry window."""

    def __init__(
        self,
        state_dir: Path,
        drive_service: Any = None,
        docs_service: Any = None,
        rolling_window_size: int = 3,
        lang: str = "en",
    ) -> None:
        self.state_dir = Path(state_dir)
        self.drive_service = drive_service
        self.docs_service = docs_service
        self.rolling_window_size = max(1, int(rolling_window_size))
        self.lang = lang
        self.registry_mgr = RegistryManager(self.state_dir)
        self.windows_dir = self.state_dir / "windows"

    def _window_file(self, key: str) -> Path:
        safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in key) or "default"
        return self.windows_dir / f"{safe}.json"

    def load_window_entries(self, window_key: str = "__now__") -> list[HandoffEntry]:
        wfile = self._window_file(window_key)
        if not wfile.is_file():
            return []
        try:
            raw = json.loads(wfile.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                return [HandoffEntry.from_dict(item) for item in raw if isinstance(item, dict)]
        except Exception:
            pass
        return []

    def push_window_entry(
        self, entry: HandoffEntry, window_key: str = "__now__"
    ) -> list[HandoffEntry]:
        existing = self.load_window_entries(window_key)
        # Prepend latest entry and deduplicate by entry_id
        updated = [entry] + [e for e in existing if e.entry_id != entry.entry_id]
        trimmed = updated[: self.rolling_window_size]
        self.windows_dir.mkdir(parents=True, exist_ok=True)
        atomic_write_text(
            self._window_file(window_key),
            json.dumps([e.to_dict() for e in trimmed], indent=2, ensure_ascii=False) + "\n",
        )
        return trimmed

    def _find_or_create_gdoc(self, title: str, parent_folder_id: str | None = None) -> str:
        if self.drive_service is None:
            raise RuntimeError("Google Drive service is not initialized.")

        escaped = title.replace("'", "\\'")
        q_parts = [
            f"name = '{escaped}'",
            f"mimeType = '{GDOC_MIME}'",
            "trashed = false",
        ]
        if parent_folder_id:
            q_parts.append(f"'{parent_folder_id}' in parents")
        resp = (
            self.drive_service.files()
            .list(q=" and ".join(q_parts), spaces="drive", fields="files(id, name)", pageSize=5)
            .execute()
        )
        found = resp.get("files", [])
        if found:
            return str(found[0]["id"])

        body: dict[str, Any] = {"name": title, "mimeType": GDOC_MIME}
        if parent_folder_id:
            body["parents"] = [parent_folder_id]
        created = self.drive_service.files().create(body=body, fields="id").execute()
        return str(created["id"])

    def ensure_now_doc(self) -> HubRegistry:
        """Return registry guaranteed to hold a fixed now_doc_id (creating once if needed)."""
        reg = self.registry_mgr.load()
        title = t("now_doc_title", lang=self.lang)
        if reg.now_doc_id:
            if not reg.now_doc_title:
                reg.now_doc_title = title
                self.registry_mgr.save(reg)
            return reg

        doc_id = self._find_or_create_gdoc(title, parent_folder_id=reg.hub_folder_id)
        reg.now_doc_id = doc_id
        reg.now_doc_title = title
        return self.registry_mgr.save(reg)

    def ensure_project_doc(self, workspace_name: str, device_name: str = "") -> tuple[HubRegistry, str]:
        """Ensure per-workspace Google Doc exists and return (registry, project_doc_id)."""
        reg = self.registry_mgr.load()
        proj_key = normalize_workspace_key(workspace_name)
        existing_id = reg.get_project_doc_id(proj_key)
        title = t("project_doc_title", lang=self.lang, workspace=proj_key)
        if existing_id:
            return reg, existing_id

        doc_id = self._find_or_create_gdoc(title, parent_folder_id=reg.hub_folder_id)
        reg.set_project_doc(proj_key, doc_id, title, device_name=device_name)
        saved = self.registry_mgr.save(reg)
        return saved, doc_id

    def _overwrite_doc_in_place(
        self, doc_id: str, title: str, entries: list[HandoffEntry]
    ) -> list[dict[str, Any]]:
        if self.docs_service is None:
            return []
        current_doc = self.docs_service.documents().get(documentId=doc_id).execute()
        end_index = extract_document_end_index(current_doc)
        new_text, spans = render_whiteboard_document(title=title, entries=entries, lang=self.lang)
        requests = build_in_place_overwrite_requests(end_index, new_text, spans)
        if requests:
            self.docs_service.documents().batchUpdate(
                documentId=doc_id,
                body={"requests": requests},
            ).execute()
        return requests

    def update_handoff(self, entry: HandoffEntry, update_project_doc: bool = True) -> dict[str, Any]:
        """Update local rolling windows, write synced Drive .md whiteboards, and overwrite Google Docs if OAuth is configured."""
        now_entries = self.push_window_entry(entry, window_key="__now__")
        proj_key = normalize_workspace_key(entry.workspace_name)
        proj_entries = self.push_window_entry(entry, window_key=f"proj_{proj_key}")

        reg = self.registry_mgr.load()
        now_title = reg.now_doc_title or t("now_doc_title", lang=self.lang)
        hub_root = self.state_dir.parent

        # Zero-OAuth native sync path: always atomically overwrite fixed .md whiteboards inside hub_root
        # (e.g. `G:\我的云端硬盘\GeminiHub\⚡ 刚刚 (Gemini Hub Now).md`). When Google Drive for Desktop
        # is mounted, it syncs this fixed file in-place using the user's existing Drive login, and
        # Gemini's `@Google Drive` extension reads `.md` files natively with zero Google Cloud setup!
        now_text, _ = render_whiteboard_document(title=now_title, entries=now_entries, lang=self.lang)
        local_now_md = hub_root / f"{now_title}.md"
        atomic_write_text(local_now_md, now_text)

        local_proj_md: Path | None = None
        if update_project_doc and proj_key:
            proj_title = t("project_doc_title", lang=self.lang, workspace=proj_key)
            proj_text, _ = render_whiteboard_document(
                title=proj_title, entries=proj_entries, lang=self.lang
            )
            local_proj_md = hub_root / "projects" / f"{proj_title}.md"
            atomic_write_text(local_proj_md, proj_text)

        result: dict[str, Any] = {
            "now_entries_count": len(now_entries),
            "now_doc_id": reg.now_doc_id,
            "project_doc_id": reg.get_project_doc_id(proj_key),
            "local_now_md": str(local_now_md),
            "local_project_md": str(local_proj_md) if local_proj_md else None,
            "synced_remote": False,
        }

        if self.drive_service is None or self.docs_service is None:
            return result

        reg = self.ensure_now_doc()
        assert reg.now_doc_id is not None
        now_title = reg.now_doc_title or t("now_doc_title", lang=self.lang)
        self._overwrite_doc_in_place(reg.now_doc_id, now_title, now_entries)
        result["now_doc_id"] = reg.now_doc_id

        if update_project_doc and proj_key:
            reg, proj_doc_id = self.ensure_project_doc(proj_key, device_name=entry.device_name)
            proj_title = t("project_doc_title", lang=self.lang, workspace=proj_key)
            self._overwrite_doc_in_place(proj_doc_id, proj_title, proj_entries)
            result["project_doc_id"] = proj_doc_id

        result["synced_remote"] = True
        return result
