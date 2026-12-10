"""Google Drive v3 / Docs v1 OAuth and Fixed-ID In-Place Rolling Whiteboard Writer."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from gemini_hub.config import HubConfig, ensure_secure_dir, set_secure_file_permissions
from gemini_hub.i18n import t
from gemini_hub.storage.local_sync import atomic_write_text, utc_now_iso
from gemini_hub.storage.registry import HubRegistry, RegistryManager, normalize_workspace_key

DRIVE_FILE_OAUTH_SCOPE = "https://www.googleapis.com/auth/drive.file"
DOCS_OAUTH_SCOPE = "https://www.googleapis.com/auth/documents"
TASKS_OAUTH_SCOPE = "https://www.googleapis.com/auth/tasks"
GOOGLE_OAUTH_SCOPES = [DRIVE_FILE_OAUTH_SCOPE, DOCS_OAUTH_SCOPE, TASKS_OAUTH_SCOPE]
GDOC_MIME = "application/vnd.google-apps.document"
_WHITEBOARD_HEADER_RE = re.compile(r"^(?:🟢|🕓)\s+.+?\s+—\s+\[(.+?)\]\s+\(([^)]+)\)\s*$")


def utf16_len(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def has_oauth_scope(creds: Any, scope: str) -> bool:
    granted = getattr(creds, "scopes", None)
    if not granted:
        return True
    return scope in granted or "https://www.googleapis.com/auth/drive" in granted


def has_tasks_oauth_scope(config: HubConfig) -> bool:
    if not config.token_path.is_file():
        return False
    try:
        raw = json.loads(config.token_path.read_text(encoding="utf-8"))
        scopes = raw.get("scopes") if isinstance(raw, dict) else None
        return True if not scopes else (TASKS_OAUTH_SCOPE in scopes)
    except Exception:
        return False


def load_or_refresh_credentials(config: HubConfig, interactive: bool = False) -> Any:
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow

    # Load token with its own granted scopes so pre-existing 2-scope (Drive+Docs) tokens
    # refresh cleanly during non-interactive MCP calls without `invalid_scope`, while
    # `gemini-hub login` (interactive=True) upgrades 2-scope tokens to add Google Tasks.
    creds: Any = Credentials.from_authorized_user_file(str(config.token_path)) if config.token_path.is_file() else None
    has_all_scopes = has_tasks_oauth_scope(config)
    if creds and creds.valid and (not interactive or has_all_scopes):
        return creds
    if creds and creds.expired and creds.refresh_token and (not interactive or has_all_scopes):
        creds.refresh(Request())
        ensure_secure_dir(config.config_dir)
        config.token_path.write_text(creds.to_json(), encoding="utf-8")
        set_secure_file_permissions(config.token_path)
        return creds
    if not interactive:
        raise RuntimeError(f"OAuth token missing or expired at {config.token_path}. Run `gemini-hub login` first.")
    if not config.credentials_path.is_file():
        raise FileNotFoundError(f"OAuth client secret file not found at {config.credentials_path}.")
    creds = InstalledAppFlow.from_client_secrets_file(str(config.credentials_path), GOOGLE_OAUTH_SCOPES).run_local_server(port=0)
    ensure_secure_dir(config.config_dir)
    config.token_path.write_text(creds.to_json(), encoding="utf-8")
    set_secure_file_permissions(config.token_path)
    return creds


def build_google_services(config: HubConfig, interactive: bool = False) -> tuple[Any, Any]:
    from googleapiclient.discovery import build

    creds = load_or_refresh_credentials(config, interactive=interactive)
    return build("drive", "v3", credentials=creds, cache_discovery=False), build("docs", "v1", credentials=creds, cache_discovery=False)


def build_tasks_service(config: HubConfig) -> Any | None:
    if not has_tasks_oauth_scope(config):
        return None
    from googleapiclient.discovery import build

    creds = load_or_refresh_credentials(config, interactive=False)
    return build("tasks", "v1", credentials=creds, cache_discovery=False)


@dataclass
class HandoffEntry:
    entry_id: str
    timestamp: str
    device_name: str
    workspace_name: str
    conversation_id: str
    model_name: str = ""
    user_goal: str = ""
    summary_points: list[str] = field(default_factory=list)
    modified_files: list[str] = field(default_factory=list)
    focus_points: list[str] = field(default_factory=list)
    used_llm: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> HandoffEntry:
        return cls(
            entry_id=str(raw.get("entry_id") or ""),
            timestamp=str(raw.get("timestamp") or utc_now_iso()),
            device_name=str(raw.get("device_name") or "unknown-pc"),
            workspace_name=str(raw.get("workspace_name") or "Workspace"),
            conversation_id=str(raw.get("conversation_id") or ""),
            model_name=str(raw.get("model_name") or ""),
            user_goal=str(raw.get("user_goal") or ""),
            summary_points=[str(x) for x in raw.get("summary_points", [])],
            modified_files=[str(x) for x in raw.get("modified_files", [])],
            focus_points=[str(x) for x in raw.get("focus_points", [])],
            used_llm=bool(raw.get("used_llm", False)),
        )


def format_handoff_entry_markdown(entry: HandoffEntry, lang: str = "en") -> str:
    lines = [
        f"## {entry.workspace_name} — {entry.timestamp}",
        f"- **{t('label_device', lang=lang)}**: `{entry.device_name}`",
        f"- **{t('label_model', lang=lang)}**: `{entry.model_name}`",
    ]
    if entry.user_goal:
        lines.append(f"- **{t('label_user_goal', lang=lang)}**: {entry.user_goal}")
    if entry.modified_files:
        lines.append(f"- **{t('label_modified_files', lang=lang)}**: " + ", ".join(f"`{f}`" for f in entry.modified_files))
    lines.extend([f"\n### {t('label_summary', lang=lang)}", *(f"- {pt}" for pt in entry.summary_points)])
    if entry.focus_points:
        lines.extend([f"\n### {t('label_focus', lang=lang)}", *(f"- {fp}" for fp in entry.focus_points)])
    return "\n".join(lines) + "\n"


@dataclass
class StyledSpan:
    start_index: int
    end_index: int
    heading_style: str | None = None
    bold: bool = False


def render_whiteboard_document(title: str, entries: list[HandoffEntry], lang: str = "en") -> tuple[str, list[StyledSpan]]:
    chunks: list[str] = []
    spans: list[StyledSpan] = []
    cursor = 1

    def _append(text: str, heading: str | None = None, bold: bool = False) -> None:
        nonlocal cursor
        length = utf16_len(text)
        if not length:
            return
        chunks.append(text)
        if heading or bold:
            spans.append(StyledSpan(cursor, cursor + length, heading_style=heading, bold=bold))
        cursor += length

    def _append_kv(label: str, value: str) -> None:
        if value:
            _append(f"• {label}: ", bold=True)
            _append(f"{value}\n")

    _append(f"{title}\n", heading="HEADING_1")
    _append(f"{t('now_doc_banner', lang=lang)}\n")
    for idx, entry in enumerate(entries):
        tag = t("entry_latest_tag", lang=lang) if idx == 0 else t("entry_history_tag", lang=lang, index=idx)
        _append(f"{tag} — [{entry.workspace_name}] ({entry.timestamp})\n", heading="HEADING_2" if idx == 0 else "HEADING_3")
        _append_kv(t("label_device", lang=lang), f"{entry.device_name}  |  {t('label_model', lang=lang)}: {entry.model_name}")
        _append_kv(t("label_user_goal", lang=lang), entry.user_goal)
        if entry.modified_files:
            _append_kv(t("label_modified_files", lang=lang), ", ".join(entry.modified_files))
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
    content = (doc_payload.get("body") or {}).get("content") or []
    return max(1, int(content[-1].get("endIndex", 1))) if content else 1


def _walk_doc_elements(elements: list[dict[str, Any]], chunks: list[str]) -> None:
    for elem in elements:
        if not isinstance(elem, dict):
            continue
        if isinstance(elem.get("paragraph"), dict):
            for pe in elem["paragraph"].get("elements") or []:
                tr = pe.get("textRun") if isinstance(pe, dict) else None
                if isinstance(tr, dict) and isinstance(tr.get("content"), str):
                    chunks.append(tr["content"])
        elif isinstance(elem.get("table"), dict):
            for row in elem["table"].get("tableRows") or []:
                for cell in (row.get("tableCells") or []) if isinstance(row, dict) else []:
                    if isinstance(cell, dict):
                        _walk_doc_elements(cell.get("content") or [], chunks)
        elif isinstance(elem.get("tableOfContents"), dict):
            _walk_doc_elements(elem["tableOfContents"].get("content") or [], chunks)


def extract_google_doc_plain_text(doc_payload: dict[str, Any]) -> str:
    content = (doc_payload.get("body") or {}).get("content") or []
    chunks: list[str] = []
    if isinstance(content, list):
        _walk_doc_elements(content, chunks)
    return "".join(chunks)


def parse_whiteboard_document(raw_text: str, default_workspace: str = "Remote_Whiteboard") -> list[HandoffEntry]:
    normalized = raw_text.replace("\r\n", "\n").strip()
    if not normalized:
        return []
    device_labels = {t("label_device", lang="en"), t("label_device", lang="zh-CN")}
    model_labels = {t("label_model", lang="en"), t("label_model", lang="zh-CN")}
    goal_labels = {t("label_user_goal", lang="en"), t("label_user_goal", lang="zh-CN")}
    files_labels = {t("label_modified_files", lang="en"), t("label_modified_files", lang="zh-CN")}
    summary_hdrs = {f"{t('label_summary', lang='en')}:", f"{t('label_summary', lang='zh-CN')}:"}
    focus_hdrs = {f"{t('label_focus', lang='en')}:", f"{t('label_focus', lang='zh-CN')}:"}

    entries: list[HandoffEntry] = []
    current: HandoffEntry | None = None
    active_list: str | None = None

    for idx, raw_line in enumerate(normalized.split("\n")):
        line = raw_line.strip()
        if not line:
            continue
        m = _WHITEBOARD_HEADER_RE.match(line)
        if m:
            if current is not None:
                entries.append(current)
            current = HandoffEntry(f"{m.group(2).strip()}_remote_{idx}", m.group(2).strip(), "remote", m.group(1).strip(), "remote")
            active_list = None
        elif current is not None:
            if line in summary_hdrs:
                active_list = "summary"
            elif line in focus_hdrs:
                active_list = "focus"
            elif line.startswith("• ") and ":" in line:
                active_list = None
                k, v = line[2:].split(":", 1)
                key, val = k.strip(), v.strip()
                if key in device_labels:
                    dev_val, model_val = val, ""
                    if "  |  " in val:
                        left, right = val.split("  |  ", 1)
                        dev_val = left.strip()
                        if ":" in right and right.split(":", 1)[0].strip() in model_labels:
                            model_val = right.split(":", 1)[1].strip()
                    current.device_name, current.model_name = dev_val or "remote", model_val
                elif key in goal_labels:
                    current.user_goal = val
                elif key in files_labels:
                    current.modified_files = [f.strip() for f in val.split(",") if f.strip()]
            elif line.startswith("- ") and line[2:].strip():
                (current.focus_points if active_list == "focus" else current.summary_points).append(line[2:].strip())

    if current is not None:
        entries.append(current)
    if entries:
        return entries

    banner_lines = {
        t("now_doc_title", lang="en"),
        t("now_doc_title", lang="zh-CN"),
        *(ln.strip() for ln in t("now_doc_banner", lang="en").splitlines() if ln.strip()),
        *(ln.strip() for ln in t("now_doc_banner", lang="zh-CN").splitlines() if ln.strip()),
    }
    free_lines = [ln.strip() for ln in normalized.split("\n") if ln.strip() and ln.strip() not in banner_lines]
    if not free_lines:
        return []
    now_iso = utc_now_iso()
    return [HandoffEntry(f"{now_iso}_remote_doc", now_iso, "google-docs", default_workspace, "remote", "gdocs", summary_points=free_lines[:10])]


def build_in_place_overwrite_requests(existing_end_index: int, new_text: str, spans: list[StyledSpan]) -> list[dict[str, Any]]:
    requests: list[dict[str, Any]] = []
    if existing_end_index > 2:
        requests.append({"deleteContentRange": {"range": {"startIndex": 1, "endIndex": existing_end_index - 1}}})
    if not new_text:
        return requests
    requests.append({"insertText": {"location": {"index": 1}, "text": new_text}})
    for sp in spans:
        rng = {"startIndex": sp.start_index, "endIndex": sp.end_index}
        if sp.heading_style:
            requests.append({"updateParagraphStyle": {"range": rng, "paragraphStyle": {"namedStyleType": sp.heading_style}, "fields": "namedStyleType"}})
        if sp.bold:
            requests.append({"updateTextStyle": {"range": rng, "textStyle": {"bold": True}, "fields": "bold"}})
    return requests


class GDocsWhiteboardWriter:
    """Manages fixed-File-ID 'Now' and per-project Google Docs with a rolling N-entry window."""

    def __init__(self, state_dir: Path, drive_service: Any = None, docs_service: Any = None, rolling_window_size: int = 3, lang: str = "en") -> None:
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
        if wfile.is_file():
            try:
                raw = json.loads(wfile.read_text(encoding="utf-8"))
                if isinstance(raw, list):
                    return [HandoffEntry.from_dict(item) for item in raw if isinstance(item, dict)]
            except Exception:
                pass
        return []

    def push_window_entry(self, entry: HandoffEntry, window_key: str = "__now__") -> list[HandoffEntry]:
        trimmed = ([entry] + [e for e in self.load_window_entries(window_key) if e.entry_id != entry.entry_id])[: self.rolling_window_size]
        self.windows_dir.mkdir(parents=True, exist_ok=True)
        atomic_write_text(self._window_file(window_key), json.dumps([e.to_dict() for e in trimmed], indent=2, ensure_ascii=False) + "\n")
        return trimmed

    def _find_or_create_gdoc(self, title: str, parent_folder_id: str | None = None) -> str:
        if self.drive_service is None:
            raise RuntimeError("Google Drive service is not initialized.")
        escaped = title.replace("'", "\\'")
        q_parts = [f"name = '{escaped}'", f"mimeType = '{GDOC_MIME}'", "trashed = false"]
        if parent_folder_id:
            q_parts.append(f"'{parent_folder_id}' in parents")
        found = self.drive_service.files().list(q=" and ".join(q_parts), spaces="drive", fields="files(id, name)", pageSize=5).execute().get("files", [])
        if found:
            return str(found[0]["id"])
        body: dict[str, Any] = {"name": title, "mimeType": GDOC_MIME, **({"parents": [parent_folder_id]} if parent_folder_id else {})}
        return str(self.drive_service.files().create(body=body, fields="id").execute()["id"])

    def ensure_now_doc(self) -> HubRegistry:
        reg = self.registry_mgr.load()
        title = t("now_doc_title", lang=self.lang)
        if reg.now_doc_id:
            if not reg.now_doc_title:
                reg.now_doc_title = title
                self.registry_mgr.save(reg)
            return reg
        reg.now_doc_id, reg.now_doc_title = self._find_or_create_gdoc(title, parent_folder_id=reg.hub_folder_id), title
        return self.registry_mgr.save(reg)

    def ensure_project_doc(self, workspace_name: str, device_name: str = "") -> tuple[HubRegistry, str]:
        reg = self.registry_mgr.load()
        proj_key = normalize_workspace_key(workspace_name)
        existing_id = reg.get_project_doc_id(proj_key)
        if existing_id:
            return reg, existing_id
        title = t("project_doc_title", lang=self.lang, workspace=proj_key)
        doc_id = self._find_or_create_gdoc(title, parent_folder_id=reg.hub_folder_id)
        reg.set_project_doc(proj_key, doc_id, title, device_name=device_name)
        return self.registry_mgr.save(reg), doc_id

    def _overwrite_doc_in_place(self, doc_id: str, title: str, entries: list[HandoffEntry]) -> list[dict[str, Any]]:
        if self.docs_service is None:
            return []
        end_index = extract_document_end_index(self.docs_service.documents().get(documentId=doc_id).execute())
        new_text, spans = render_whiteboard_document(title=title, entries=entries, lang=self.lang)
        requests = build_in_place_overwrite_requests(end_index, new_text, spans)
        if requests:
            self.docs_service.documents().batchUpdate(documentId=doc_id, body={"requests": requests}).execute()
        return requests

    def update_handoff(self, entry: HandoffEntry, update_project_doc: bool = True) -> dict[str, Any]:
        now_entries = self.push_window_entry(entry, window_key="__now__")
        proj_key = normalize_workspace_key(entry.workspace_name)
        proj_entries = self.push_window_entry(entry, window_key=f"proj_{proj_key}")
        reg = self.registry_mgr.load()
        now_title = reg.now_doc_title or t("now_doc_title", lang=self.lang)
        hub_root = self.state_dir.parent

        now_text, _ = render_whiteboard_document(title=now_title, entries=now_entries, lang=self.lang)
        local_now_md = atomic_write_text(hub_root / f"{now_title}.md", now_text)
        local_proj_md: Path | None = None
        if update_project_doc and proj_key:
            proj_title = t("project_doc_title", lang=self.lang, workspace=proj_key)
            proj_text, _ = render_whiteboard_document(title=proj_title, entries=proj_entries, lang=self.lang)
            local_proj_md = atomic_write_text(hub_root / "projects" / f"{proj_title}.md", proj_text)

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
        self._overwrite_doc_in_place(reg.now_doc_id, reg.now_doc_title or now_title, now_entries)
        result["now_doc_id"] = reg.now_doc_id
        if update_project_doc and proj_key:
            reg, proj_doc_id = self.ensure_project_doc(proj_key, device_name=entry.device_name)
            self._overwrite_doc_in_place(proj_doc_id, t("project_doc_title", lang=self.lang, workspace=proj_key), proj_entries)
            result["project_doc_id"] = proj_doc_id
        result["synced_remote"] = True
        return result

    def _search_drive_by_titles(self, titles: list[str], *, mime_type: str | None = None, parent_folder_id: str | None = None) -> tuple[str, str] | None:
        if self.drive_service is None:
            return None
        unique = list(dict.fromkeys(x for x in titles if x))
        for p_id in ([parent_folder_id, None] if parent_folder_id else [None]):
            for title in unique:
                q_parts = [f"name = '{title.replace(chr(39), chr(92) + chr(39))}'", "trashed = false"]
                if mime_type:
                    q_parts.append(f"mimeType = '{mime_type}'")
                if p_id:
                    q_parts.append(f"'{p_id}' in parents")
                try:
                    found = self.drive_service.files().list(q=" and ".join(q_parts), spaces="drive", fields="files(id, name)", pageSize=5).execute().get("files", [])
                    if found:
                        return str(found[0]["id"]), str(found[0].get("name") or title)
                except Exception:
                    continue
        return None

    def _read_remote_gdoc_text(self, doc_id: str) -> tuple[str, str]:
        title, text = "", ""
        if self.docs_service is not None:
            try:
                doc = self.docs_service.documents().get(documentId=doc_id).execute()
                if isinstance(doc, dict):
                    title, text = str(doc.get("title") or ""), extract_google_doc_plain_text(doc)
            except Exception:
                text = ""
        if not text.strip() and self.drive_service is not None and hasattr(self.drive_service.files(), "export"):
            try:
                raw = self.drive_service.files().export(fileId=doc_id, mimeType="text/plain").execute()
                text = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else ("" if raw is None else str(raw))
            except Exception:
                pass
        return text, title

    def pull_remote_whiteboard(self, workspace: str | None = None) -> tuple[HubRegistry, list[HandoffEntry], str]:
        reg = self.registry_mgr.load()
        if self.drive_service is None and self.docs_service is None:
            return reg, [], ""
        changed = False
        if workspace:
            default_ws = normalize_workspace_key(workspace)
            titles = [t("project_doc_title", lang=lg, workspace=default_ws) for lg in (self.lang, "en", "zh-CN")]
            doc_id = reg.get_project_doc_id(default_ws)
            if not doc_id:
                hit = self._search_drive_by_titles(titles, mime_type=GDOC_MIME, parent_folder_id=reg.hub_folder_id)
                if hit:
                    doc_id, changed = hit[0], True
                    reg.set_project_doc(default_ws, hit[0], hit[1])
        else:
            default_ws = "Gemini_Hub"
            titles = [reg.now_doc_title, *(t("now_doc_title", lang=lg) for lg in (self.lang, "zh-CN", "en"))]
            doc_id = reg.now_doc_id
            if not doc_id:
                hit = self._search_drive_by_titles(titles, mime_type=GDOC_MIME, parent_folder_id=reg.hub_folder_id)
                if hit:
                    doc_id, reg.now_doc_id, reg.now_doc_title, changed = hit[0], hit[0], hit[1], True

        raw_text = ""
        if doc_id:
            raw_text, doc_title = self._read_remote_gdoc_text(doc_id)
            if not workspace and doc_title and not reg.now_doc_title:
                reg.now_doc_title, changed = doc_title, True
        if not raw_text.strip() and self.drive_service is not None:
            md_hit = self._search_drive_by_titles([f"{ct}.md" for ct in titles if ct], parent_folder_id=reg.hub_folder_id)
            if md_hit:
                try:
                    data = self.drive_service.files().get_media(fileId=md_hit[0]).execute()
                    raw_text = data.decode("utf-8", errors="replace") if isinstance(data, bytes) else str(data)
                except Exception:
                    raw_text = ""
        if changed:
            reg = self.registry_mgr.save(reg)
        return reg, parse_whiteboard_document(raw_text, default_workspace=default_ws), raw_text

    def load_local_markdown_whiteboard(self, workspace: str | None = None) -> list[HandoffEntry]:
        hub_root, reg = self.state_dir.parent, self.registry_mgr.load()
        if workspace:
            default_ws = normalize_workspace_key(workspace)
            paths = [hub_root / "projects" / f"{t('project_doc_title', lang=lg, workspace=default_ws)}.md" for lg in (self.lang, "zh-CN", "en")]
        else:
            default_ws = "Gemini_Hub"
            paths = [hub_root / f"{ct}.md" for ct in [reg.now_doc_title, *(t("now_doc_title", lang=lg) for lg in (self.lang, "zh-CN", "en"))] if ct]
        for path in paths:
            if path.is_file():
                try:
                    parsed = parse_whiteboard_document(path.read_text(encoding="utf-8", errors="replace"), default_workspace=default_ws)
                    if parsed:
                        return parsed
                except OSError:
                    continue
        return []
