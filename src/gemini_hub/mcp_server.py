"""Standard Model Context Protocol (MCP) Server over stdio (JSON-RPC 2.0, MCP 2024-11-05+)."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

from gemini_hub import __version__
from gemini_hub.config import HubConfig
from gemini_hub.gdocs_writer import (
    GDOC_MIME,
    GDocsWhiteboardWriter,
    HandoffEntry,
    build_google_services,
    build_tasks_service,
    extract_google_doc_plain_text,
    format_handoff_entry_markdown,
    has_tasks_oauth_scope,
)
from gemini_hub.platform import get_platform_adapter
from gemini_hub.storage import PureAPIBackend, RegistryManager, create_storage_backend
from gemini_hub.storage.drive_api_sync import FOLDER_MIME
from gemini_hub.storage.local_sync import (
    InboxNote,
    atomic_write_text,
    serialize_inbox_note,
    utc_now_iso,
)
from gemini_hub.storage.registry import format_google_doc_url, normalize_workspace_key

MCP_PROTOCOL_VERSION = "2024-11-05"
_GOOGLE_URL_ID_RE = re.compile(r"/(?:document|file)/+(?:u/\d+/+)?d/([A-Za-z0-9_-]+)")
_GOOGLE_QUERY_ID_RE = re.compile(r"[?&]id=([A-Za-z0-9_-]+)")
_HUB_TASK_TITLE_RE = re.compile(
    r"^\s*(?:⚡\s*)?(?:"
    r"[\[\【\(]\s*(?:gemini\s*[-_]?\s*)?hub(?:\s+(\d+)\s*/\s*(\d+))?\s*[\]\】\)]\s*(?:[:：\-—|]\s*)?"
    r"|"
    r"(?:gemini\s*[-_]?\s*)?hub"
    r"(?:\s*[\[\【\(]?\s*(\d+)\s*/\s*(\d+)\s*[\]\】\)]?)?"
    r"(?:\s*[:：\-—|]\s*|\s+|(?=$|[\u4e00-\u9fff]))"
    r")(.*)$",
    re.IGNORECASE,
)
_TASK_WS_PREFIX_RE = re.compile(r"^\[([^\[\]]+)\]\s*(.*)$")
_LOCAL_DOC_SUFFIXES = (".md", ".txt", ".gdoc")

def _tool_spec(name: str, description: str, properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    schema: dict[str, Any] = {"type": "object", "properties": properties}
    if required:
        schema["required"] = required
    return {"name": name, "description": description, "inputSchema": schema}


MCP_SERVER_INSTRUCTIONS = (
    "Gemini Hub bridges Antigravity and the 4 Gemini endpoints (Web, Mobile App, Desktop, Chrome Sidebar) on the same Google account.\n"
    "- When the user says '发送到 Gemini Hub' / 'Send to Gemini Hub': call `save_handoff` with `target='whiteboard'` to update the fixed Google Docs 'Now' whiteboard.\n"
    "- When the user says '从 Gemini Hub 接收' / 'Receive from Gemini Hub': call `list_inbox` with `consume=true` first to receive and auto-clean pending `Hub` notes from Google Tasks and Drive inbox; if `count` is 0, call `get_now_context` to load the latest whiteboard handoff.\n"
    "- When the user copied a Gemini reply on the same PC: call `pull_clipboard`."
)

MCP_TOOLS_SPEC: list[dict[str, Any]] = [
    _tool_spec(
        "save_handoff",
        "When the user says '发送到 Gemini Hub' / 'Send to Gemini Hub', call with `target='whiteboard'` to update the fixed Google Docs 'Now' whiteboard (or `target='inbox'` to queue an inbox note).",
        {
            "summary": {"type": "string", "description": "Main handoff summary or markdown note."},
            "workspace": {"type": "string", "description": "Optional workspace/repository name."},
            "user_goal": {"type": "string", "description": "Optional high-level user objective."},
            "source_url": {"type": "string", "description": "Optional reference URL."},
            "target": {"type": "string", "enum": ["inbox", "whiteboard"], "default": "inbox", "description": "Destination: pass 'whiteboard' for '发送到 Gemini Hub' / 'Send to Gemini Hub', or 'inbox' for unread inbox queue."},
        },
        required=["summary"],
    ),
    _tool_spec(
        "get_now_context",
        "Retrieve latest engineering context from the 'Now' rolling whiteboard (pulling on-demand from Google Docs/Drive if local cache is empty; also call as fallback for '从 Gemini Hub 接收' / 'Receive from Gemini Hub' when `list_inbox` returns 0 notes).",
        {"workspace": {"type": "string", "description": "Optional workspace name filter."}},
    ),
    _tool_spec(
        "list_inbox",
        "When the user says '从 Gemini Hub 接收' / 'Receive from Gemini Hub', call with `consume=true` to pull and auto-clean pending `Hub` notes from Google Tasks (created across Gemini Web/Desktop/Mobile/Sidebar) and Drive `.md`/`.txt` inbox.",
        {
            "consume": {"type": "boolean", "default": False, "description": "Pass true for '从 Gemini Hub 接收' to archive notes locally and delete consumed `Hub` Google Tasks."},
            "workspace": {"type": "string", "description": "Optional workspace path/name filter."},
        },
    ),
    _tool_spec(
        "pull_gemini_doc",
        "Pull plain text from a Gemini-exported Google Doc or Drive `.md`/`.txt` file by URL/ID/path, or list recent `limit` cloud docs and text files.",
        {
            "doc_url_or_id": {"type": "string", "description": "Optional URL, doc ID, or filename/path."},
            "query": {"type": "string", "description": "Optional keyword filter when listing."},
            "limit": {"type": "integer", "default": 10, "description": "Max items to list (1-50)."},
        },
    ),
    _tool_spec(
        "pull_clipboard",
        "Read text directly from the local system clipboard (1-click copy from Chrome Sidebar, Gemini Desktop, or Gemini Web on the same PC—no terminal needed), optionally saving it to inbox.",
        {
            "max_chars": {"type": "integer", "default": 100000, "description": "Safety character cap (100-500000)."},
            "save_to_inbox": {"type": "boolean", "default": False, "description": "Also queue clipboard content into Gemini Hub inbox."},
            "workspace": {"type": "string", "description": "Optional workspace hint when `save_to_inbox` is true."},
        },
    ),
]


def extract_drive_id_from_url(raw: str) -> str | None:
    text = raw.strip()
    if "://" not in text and not text.startswith(("docs.google.com", "drive.google.com")):
        return None
    m = _GOOGLE_URL_ID_RE.search(text)
    if m:
        return m.group(1)
    qm = _GOOGLE_QUERY_ID_RE.search(text) if "google.com" in text.lower() else None
    return qm.group(1) if qm else None


def parse_gdoc_shortcut(raw_text: str) -> str:
    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise ValueError("Invalid `.gdoc` shortcut JSON. Run `gemini-hub login`.") from exc
    if not isinstance(data, dict):
        raise ValueError("Invalid `.gdoc` shortcut structure. Run `gemini-hub login`.")
    doc_id = str(data.get("doc_id") or "").strip()
    if not doc_id and isinstance(data.get("url"), str):
        doc_id = extract_drive_id_from_url(data["url"]) or ""
    if not doc_id and isinstance(data.get("resource_id"), str):
        rid = data["resource_id"].strip()
        doc_id = rid.split(":", 1)[-1].strip() if ":" in rid else rid
    if not doc_id:
        raise ValueError("Missing `doc_id` in `.gdoc` shortcut. Run `gemini-hub login`.")
    return doc_id


def _doc_result(*, doc_id: str | None, title: str, source: str, content: str, url: str = "", requires_login: bool = False, hint: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {"mode": "document", "doc_id": doc_id, "title": title, "url": url, "source": source, "requires_login": requires_login, "content": content}
    if hint:
        out["hint"] = hint
    return out


def _gdoc_login_required(doc_id: str, title: str = "", filename: str = "") -> dict[str, Any]:
    label = f" ('{filename}')" if filename else ""
    hint = f"Google Doc shortcut{label} points to doc_id '{doc_id}' without local body text. Run `gemini-hub login` to authorize Google Docs/Drive API and pull plain text."
    return _doc_result(doc_id=doc_id, title=title or filename or doc_id, url=format_google_doc_url(doc_id), source="gdoc_shortcut", content="", requires_login=True, hint=hint)


def _local_text_result(path: Path) -> dict[str, Any]:
    return _doc_result(doc_id=None, title=path.name, source="local_filesystem", content=path.read_text(encoding="utf-8", errors="replace"))


def _iter_local_hub_docs(root_dir: Path) -> list[Path]:
    if not root_dir.is_dir():
        return []
    state_dir = (root_dir / "state").resolve()
    found: list[tuple[float, Path]] = []
    for path in root_dir.rglob("*"):
        try:
            if not path.is_file() or path.suffix.lower() not in _LOCAL_DOC_SUFFIXES:
                continue
            if any(part.startswith(".") for part in path.relative_to(root_dir).parts):
                continue
            resolved = path.resolve()
            if resolved == state_dir or state_dir in resolved.parents:
                continue
            found.append((path.stat().st_mtime, path))
        except OSError:
            continue
    found.sort(key=lambda item: (item[0], item[1].name), reverse=True)
    return [item[1] for item in found]


def _resolve_local_doc_path(root_dir: Path, ref: str) -> Path | None:
    cleaned = ref.strip()
    if not cleaned or extract_drive_id_from_url(cleaned):
        return None
    direct = Path(cleaned).expanduser()
    if direct.is_absolute() and direct.is_file() and direct.suffix.lower() in _LOCAL_DOC_SUFFIXES:
        return direct
    for base in (root_dir, root_dir / "inbox", root_dir / "projects"):
        cand = base / cleaned
        if cand.is_file() and cand.suffix.lower() in _LOCAL_DOC_SUFFIXES:
            return cand
    low = cleaned.lower()
    return next((p for p in _iter_local_hub_docs(root_dir) if p.name.lower() == low or p.stem.lower() == low), None)


def _decode_bytes(data: Any) -> str:
    return data.decode("utf-8", errors="replace") if isinstance(data, bytes) else ("" if data is None else str(data))


def _pull_remote_doc_by_id(file_id: str, *, drive_svc: Any, docs_svc: Any, fallback_title: str = "") -> dict[str, Any] | None:
    title, mime_type, web_url = fallback_title, "", ""
    if drive_svc is not None and hasattr(drive_svc.files(), "get"):
        try:
            meta = drive_svc.files().get(fileId=file_id, fields="id, name, mimeType, webViewLink").execute()
            if isinstance(meta, dict):
                title, mime_type, web_url = str(meta.get("name") or title), str(meta.get("mimeType") or ""), str(meta.get("webViewLink") or "")
        except Exception:
            pass

    if docs_svc is not None and mime_type in ("", GDOC_MIME):
        try:
            doc = docs_svc.documents().get(documentId=file_id).execute()
            if isinstance(doc, dict):
                title = str(doc.get("title") or title or file_id)
                text = extract_google_doc_plain_text(doc)
                if not text and drive_svc is not None and hasattr(drive_svc.files(), "export"):
                    try:
                        text = _decode_bytes(drive_svc.files().export(fileId=file_id, mimeType="text/plain").execute())
                    except Exception:
                        pass
                return _doc_result(doc_id=file_id, title=title, url=web_url or format_google_doc_url(file_id), source="google_api", content=text)
        except Exception:
            pass

    if drive_svc is not None:
        files_res = drive_svc.files()
        if hasattr(files_res, "export") and mime_type in ("", GDOC_MIME):
            try:
                raw = files_res.export(fileId=file_id, mimeType="text/plain").execute()
                return _doc_result(doc_id=file_id, title=title or file_id, url=web_url or format_google_doc_url(file_id), source="google_api", content=_decode_bytes(raw))
            except Exception:
                pass
        try:
            raw = files_res.get_media(fileId=file_id).execute()
            return _doc_result(doc_id=file_id, title=title or file_id, url=web_url, source="google_api", content=_decode_bytes(raw))
        except Exception:
            pass
    return None


def _sync_google_tasks_inbox(
    tasks_svc: Any,
    backend: Any,
    *,
    consume: bool,
    workspace_paths: list[str] | None,
) -> list[InboxNote]:
    if tasks_svc is None:
        return []
    try:
        tlists = tasks_svc.tasklists().list(maxResults=20).execute().get("items", [])
    except Exception:
        return []

    staged: list[tuple[int, str, str, str, InboxNote]] = []
    for tl in tlists:
        if not isinstance(tl, dict) or not tl.get("id"):
            continue
        tl_id = str(tl["id"])
        tl_norm = re.sub(r"[-_\s]+", " ", str(tl.get("title") or "").strip().lower())
        is_dedicated_hub_list = tl_norm in ("gemini hub", "geminihub")
        try:
            raw_tasks = (
                tasks_svc.tasks()
                .list(tasklist=tl_id, showCompleted=False, showHidden=False, maxResults=100)
                .execute()
                .get("items", [])
            )
        except Exception:
            continue

        for task in raw_tasks:
            if not isinstance(task, dict) or not task.get("id"):
                continue
            if task.get("deleted") or str(task.get("status") or "") == "completed":
                continue
            raw_title = str(task.get("title") or "").strip()
            raw_notes = str(task.get("notes") or "").strip()
            m = _HUB_TASK_TITLE_RE.match(raw_title)
            if not is_dedicated_hub_list and m is None:
                continue

            raw_p1 = (m.group(1) or m.group(3)) if m else None
            raw_p2 = (m.group(2) or m.group(4)) if m else None
            part_num = int(raw_p1) if raw_p1 else 0
            part_total = int(raw_p2) if raw_p2 else 0
            clean_title = (m.group(5) or "").strip() if m else raw_title
            ws_hint = ""
            ws_m = _TASK_WS_PREFIX_RE.match(clean_title)
            if ws_m:
                ws_hint, clean_title = ws_m.group(1).strip(), ws_m.group(2).strip()

            part_tag = f" ({part_num}/{part_total})" if (part_num and part_total) else ""
            if clean_title and raw_notes:
                body = f"### {clean_title}{part_tag}\n\n{raw_notes}"
            elif raw_notes:
                body = f"### Gemini Hub Note{part_tag}\n\n{raw_notes}" if part_tag else raw_notes
            else:
                body = f"{clean_title}{part_tag}".strip()
            if not body:
                continue

            task_id = str(task["id"])
            updated_at = str(task.get("updated") or utc_now_iso())
            note = InboxNote(
                note_id=f"gtask_{task_id}",
                created_at=updated_at,
                source_device="google-tasks",
                source_surface="google_tasks",
                source_url=str(task.get("webViewLink") or ""),
                workspace_hint=ws_hint,
                content=body,
            )
            if note.matches_workspaces(workspace_paths):
                staged.append((part_num, updated_at, tl_id, task_id, note))

    staged.sort(key=lambda item: (item[1][:16], item[0], item[1]))
    results: list[InboxNote] = []
    for _, _, tl_id, task_id, note in staged:
        if consume:
            try:
                backend.archive_inbox_dir.mkdir(parents=True, exist_ok=True)
                safe_tid = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in task_id)[:32]
                arch_path = backend.archive_inbox_dir / f"gtask_{safe_tid}.md"
                atomic_write_text(arch_path, serialize_inbox_note(note))
            except Exception:
                pass
            try:
                tasks_svc.tasks().delete(tasklist=tl_id, task=task_id).execute()
            except Exception:
                try:
                    tasks_svc.tasks().patch(tasklist=tl_id, task=task_id, body={"status": "completed"}).execute()
                except Exception:
                    pass
        results.append(note)
    return results


def _try_sync_registry(backend: Any, drive_svc: Any) -> Any:
    if isinstance(backend, PureAPIBackend) and drive_svc is not None:
        try:
            return backend.sync_registry()
        except Exception:
            pass
    return RegistryManager(backend.state_dir).load()


class GeminiHubMCPHandler:
    """Stateless/config-driven MCP tool executor and JSON-RPC 2.0 dispatcher."""

    def __init__(self, config: HubConfig | None = None) -> None:
        self._explicit_config = config

    def _cfg(self) -> HubConfig:
        return self._explicit_config or HubConfig.load()

    def _load_services(self, cfg: HubConfig) -> tuple[Any, Any]:
        if not cfg.token_path.is_file():
            return None, None
        try:
            return build_google_services(cfg, interactive=False)
        except Exception:
            return None, None

    def _load_tasks_service(self, cfg: HubConfig) -> Any | None:
        if not cfg.token_path.is_file():
            return None
        try:
            return build_tasks_service(cfg)
        except Exception:
            return None

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        args = arguments or {}
        cfg = self._cfg()
        drive_svc, docs_svc = self._load_services(cfg)
        backend = create_storage_backend(cfg, drive_service=drive_svc)
        backend.ensure_layout()

        if name == "save_handoff":
            summary = str(args.get("summary") or "").strip()
            if not summary:
                raise ValueError("'summary' must not be empty")
            workspace = str(args.get("workspace") or "").strip()
            target = str(args.get("target") or "inbox").strip().lower()

            if target == "whiteboard":
                ws_name = normalize_workspace_key(workspace or "MCP_Session")
                now_iso = utc_now_iso()
                entry = HandoffEntry(
                    f"{now_iso}_mcp", now_iso, cfg.device_name, ws_name, "mcp",
                    model_name="mcp-client", user_goal=str(args.get("user_goal") or ""),
                    summary_points=[ln.strip() for ln in summary.splitlines() if ln.strip()][:5],
                )
                _try_sync_registry(backend, drive_svc)
                writer = GDocsWhiteboardWriter(backend.state_dir, drive_svc, docs_svc, cfg.rolling_window_size, cfg.language)
                res = writer.update_handoff(entry)
                backend.save_session_archive("mcp", format_handoff_entry_markdown(entry, lang=cfg.language), workspace_name=ws_name)
                _try_sync_registry(backend, drive_svc)
                return {"target": "whiteboard", "workspace": ws_name, "now_doc_id": res["now_doc_id"], "synced_remote": res["synced_remote"]}

            note = backend.push_note(summary, source_device=cfg.device_name, source_surface="mcp", source_url=str(args.get("source_url") or ""), workspace_hint=workspace)
            synced_remote = bool(isinstance(backend, PureAPIBackend) and note.file_path and note.file_path.name in backend._load_sync_state().get("remote_inbox_ids", {}))
            return {"target": "inbox", "note_id": note.note_id, "created_at": note.created_at, "workspace_hint": note.workspace_hint, "synced_remote": synced_remote}

        if name == "get_now_context":
            reg = _try_sync_registry(backend, drive_svc)
            writer = GDocsWhiteboardWriter(backend.state_dir, drive_svc, docs_svc, cfg.rolling_window_size, cfg.language)
            workspace = str(args.get("workspace") or "").strip()
            entries = writer.load_window_entries(f"proj_{normalize_workspace_key(workspace)}" if workspace else "__now__")
            if not entries:
                if drive_svc is not None or docs_svc is not None:
                    reg, entries, _ = writer.pull_remote_whiteboard(workspace=workspace or None)
                    reg = _try_sync_registry(backend, drive_svc) if isinstance(backend, PureAPIBackend) and drive_svc is not None else reg
                if not entries:
                    entries = writer.load_local_markdown_whiteboard(workspace=workspace or None)
            return {"now_doc_url": reg.now_doc_url, "now_doc_title": reg.now_doc_title, "entries": [e.to_dict() for e in entries]}

        if name == "list_inbox":
            backend.sync_from_remote()
            consume = bool(args.get("consume", False))
            ws = str(args.get("workspace") or "").strip()
            ws_list = [ws] if ws else None
            tasks_svc = self._load_tasks_service(cfg)
            task_notes = _sync_google_tasks_inbox(tasks_svc, backend, consume=consume, workspace_paths=ws_list)
            drive_notes = backend.consume_unread_notes(workspace_paths=ws_list) if consume else backend.list_unread_notes(workspace_paths=ws_list)
            notes = [*task_notes, *drive_notes]
            items = [
                {"id": n.note_id, "created_at": n.created_at, "source_device": n.source_device, "source_surface": n.source_surface, "source_url": n.source_url, "workspace_hint": n.workspace_hint, "content": n.content}
                for n in notes
            ]
            out: dict[str, Any] = {"consumed": consume, "count": len(notes), "tasks_oauth": has_tasks_oauth_scope(cfg), "notes": items}
            if cfg.token_path.is_file() and not out["tasks_oauth"]:
                out["hint"] = "Enable Google Tasks API and run `gemini-hub login` once to unlock zero-click `@Google Tasks` voice/chat handoff."
            return out

        if name == "pull_gemini_doc":
            return self._pull_doc(args=args, backend=backend, drive_svc=drive_svc, docs_svc=docs_svc)

        if name == "pull_clipboard":
            try:
                max_chars = max(100, min(int(args.get("max_chars", 100000) or 100000), 500000))
            except (TypeError, ValueError):
                max_chars = 100000
            raw_clip = get_platform_adapter().get_clipboard_text()
            if not raw_clip or not raw_clip.strip():
                return {"empty": True, "chars": 0, "truncated": False, "content": "", "saved_note_id": None}
            truncated = len(raw_clip) > max_chars
            content = raw_clip[:max_chars] if truncated else raw_clip
            saved_id: str | None = None
            if bool(args.get("save_to_inbox", False)):
                ws_hint = str(args.get("workspace") or "").strip()
                saved_note = backend.push_note(content.strip(), source_device=cfg.device_name, source_surface="clipboard_mcp", workspace_hint=ws_hint)
                saved_id = saved_note.note_id
            return {"empty": False, "chars": len(raw_clip), "truncated": truncated, "content": content, "saved_note_id": saved_id}

        raise ValueError(f"Unknown MCP tool: {name}")

    def _pull_doc(self, *, args: dict[str, Any], backend: Any, drive_svc: Any, docs_svc: Any) -> dict[str, Any]:
        raw_ref = str(args.get("doc_url_or_id") or args.get("url") or args.get("doc_id") or args.get("id") or args.get("path") or "").strip()

        if not raw_ref:
            try:
                limit = max(1, min(int(args.get("limit", 10) or 10), 50))
            except (TypeError, ValueError):
                limit = 10
            query = str(args.get("query") or "").strip().lower()

            if drive_svc is not None:
                resp = drive_svc.files().list(
                    q="trashed = false", spaces="drive", orderBy="modifiedTime desc", fields="files(id, name, mimeType, modifiedTime, webViewLink)", pageSize=max(limit * 3, 30)
                ).execute()
                raw_files = list(resp.get("files", []))
                if raw_files and not any(f.get("modifiedTime") for f in raw_files):
                    raw_files.reverse()
                else:
                    raw_files.sort(key=lambda f: str(f.get("modifiedTime") or ""), reverse=True)

                items: list[dict[str, Any]] = []
                for fobj in raw_files:
                    fname, mime, fid = str(fobj.get("name") or ""), str(fobj.get("mimeType") or ""), str(fobj.get("id") or "")
                    if not fid or not fname or mime == FOLDER_MIME or fname.lower().endswith(".json"):
                        continue
                    is_doc = mime == GDOC_MIME
                    if not (is_doc or mime.startswith("text/") or fname.lower().endswith((".md", ".txt"))):
                        continue
                    if query and query not in fname.lower():
                        continue
                    kind = "gdoc" if is_doc else ("markdown" if fname.lower().endswith(".md") else "text")
                    url = str(fobj.get("webViewLink") or (format_google_doc_url(fid) if is_doc else ""))
                    items.append({"id": fid, "doc_id": fid if is_doc else None, "title": fname, "kind": kind, "modified_at": str(fobj.get("modifiedTime") or ""), "url": url, "requires_login": False})
                    if len(items) >= limit:
                        break
                return {"mode": "list", "source": "google_api", "count": len(items), "documents": items}

            local_items: list[dict[str, Any]] = []
            for path in _iter_local_hub_docs(backend.root_dir):
                if query and query not in path.name.lower():
                    continue
                suffix = path.suffix.lower()
                if suffix == ".gdoc":
                    try:
                        doc_id = parse_gdoc_shortcut(path.read_text(encoding="utf-8", errors="replace"))
                    except ValueError:
                        doc_id = ""
                    local_items.append({"id": doc_id or path.name, "doc_id": doc_id or None, "title": path.stem, "filename": path.name, "kind": "gdoc_shortcut", "url": format_google_doc_url(doc_id) if doc_id else "", "requires_login": True, "hint": "Run `gemini-hub login` to authorize Google Docs API and pull body text."})
                else:
                    local_items.append({"id": path.name, "doc_id": None, "title": path.name, "filename": path.name, "kind": "markdown" if suffix == ".md" else "text", "url": "", "requires_login": False})
                if len(local_items) >= limit:
                    break
            return {"mode": "list", "source": "local_filesystem", "count": len(local_items), "documents": local_items}

        url_id = extract_drive_id_from_url(raw_ref)
        local_path = None if url_id else _resolve_local_doc_path(backend.root_dir, raw_ref)

        if local_path is not None and local_path.suffix.lower() == ".gdoc":
            doc_id = parse_gdoc_shortcut(local_path.read_text(encoding="utf-8", errors="replace"))
            if drive_svc is not None or docs_svc is not None:
                pulled = _pull_remote_doc_by_id(doc_id, drive_svc=drive_svc, docs_svc=docs_svc, fallback_title=local_path.stem)
                if pulled is not None:
                    return pulled
            return _gdoc_login_required(doc_id, title=local_path.stem, filename=local_path.name)

        if local_path is not None and ((drive_svc is None and docs_svc is None) or backend.mode_name == "local_sync"):
            return _local_text_result(local_path)

        target_id = url_id or raw_ref
        if drive_svc is not None or docs_svc is not None:
            pulled = _pull_remote_doc_by_id(target_id, drive_svc=drive_svc, docs_svc=docs_svc)
            if pulled is not None:
                return pulled
            if drive_svc is not None:
                resp = drive_svc.files().list(q="trashed = false", spaces="drive", fields="files(id, name, mimeType, webViewLink)", pageSize=50).execute()
                low_ref = raw_ref.lower()
                for fobj in resp.get("files", []):
                    fname = str(fobj.get("name") or "")
                    if fname.lower() == low_ref or Path(fname).stem.lower() == low_ref:
                        matched = _pull_remote_doc_by_id(str(fobj["id"]), drive_svc=drive_svc, docs_svc=docs_svc, fallback_title=fname)
                        if matched is not None:
                            return matched
            if local_path is not None:
                return _local_text_result(local_path)
            raise FileNotFoundError(f"Cloud document '{raw_ref}' not found.")

        for cand in _iter_local_hub_docs(backend.root_dir):
            if cand.suffix.lower() == ".gdoc":
                try:
                    cid = parse_gdoc_shortcut(cand.read_text(encoding="utf-8", errors="replace"))
                except ValueError:
                    continue
                if cid == target_id:
                    return _gdoc_login_required(cid, title=cand.stem, filename=cand.name)
        if url_id:
            return _gdoc_login_required(url_id)
        raise FileNotFoundError(f"Document '{raw_ref}' not found locally. Run `gemini-hub login` to pull cloud Google Docs.")

    def handle_jsonrpc(self, message: dict[str, Any]) -> dict[str, Any] | None:
        method = str(message.get("method") or "")
        msg_id = message.get("id")
        params = message.get("params") or {}
        if msg_id is None:
            return None
        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "gemini-hub", "version": __version__},
                    "instructions": MCP_SERVER_INSTRUCTIONS,
                },
            }
        if method == "ping":
            return {"jsonrpc": "2.0", "id": msg_id, "result": {}}
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": MCP_TOOLS_SPEC}}
        if method == "tools/call":
            tool_name = str(params.get("name") or "")
            tool_args = params.get("arguments") if isinstance(params, dict) else {}
            try:
                output = self.call_tool(tool_name, tool_args if isinstance(tool_args, dict) else {})
                txt = json.dumps(output, indent=2, ensure_ascii=False)
                return {"jsonrpc": "2.0", "id": msg_id, "result": {"content": [{"type": "text", "text": txt}], "isError": False}}
            except Exception as exc:
                return {"jsonrpc": "2.0", "id": msg_id, "result": {"content": [{"type": "text", "text": f"Error: {exc}"}], "isError": True}}
        return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}


def _configure_utf8_stdio() -> None:
    if sys.stdin is not None and hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="strict")


def _write_jsonrpc_line(payload: dict[str, Any]) -> None:
    try:
        sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    except UnicodeEncodeError:
        sys.stdout.write(json.dumps(payload, ensure_ascii=True) + "\n")
    sys.stdout.flush()


def run_mcp_stdio_server(config: HubConfig | None = None) -> int:
    _configure_utf8_stdio()
    handler = GeminiHubMCPHandler(config=config)
    for raw_line in sys.stdin:
        stripped = raw_line.strip()
        if not stripped:
            continue
        try:
            req = json.loads(stripped)
            if not isinstance(req, dict):
                continue
        except json.JSONDecodeError:
            _write_jsonrpc_line({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
            continue
        resp = handler.handle_jsonrpc(req)
        if resp is not None:
            _write_jsonrpc_line(resp)
    return 0
