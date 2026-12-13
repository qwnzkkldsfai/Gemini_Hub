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
from gemini_hub.sessions import (
    SessionHubManager,
    SessionRecord,
    SessionTurn,
    extract_session_title_from_task,
    list_local_antigravity_sessions,
    make_session_key,
    make_short_session_id,
    read_antigravity_transcript,
    render_session_document,
    score_session_match,
)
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
_GEMINI_WEB_URL_RE = re.compile(
    r"(?:gemini\.google\.com/(?:u/\d+/)?(app|share)|g\.co/gemini/(share))/([A-Za-z0-9_-]+)",
    re.IGNORECASE,
)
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
_TASK_WS_PREFIX_RE = re.compile(r"^\[([^\[\]]+)\]\s+(?![:：])(.*)$")
_LOCAL_DOC_SUFFIXES = (".md", ".txt", ".gdoc")

def _tool_spec(name: str, description: str, properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    schema: dict[str, Any] = {"type": "object", "properties": properties}
    if required:
        schema["required"] = required
    return {"name": name, "description": description, "inputSchema": schema}


MCP_SERVER_INSTRUCTIONS = (
    "Gemini Hub provides zero-send, 1-step mutual conversation reading between Antigravity and Gemini (Web, Mobile App, Desktop, Chrome Sidebar) on the same Google account.\n"
    "- Antigravity conversations are auto-synced silently on every turn end into `GeminiHub/sessions/` and `Gemini Hub Now`—the user NEVER needs to manually send from Antigravity first.\n"
    "- When the user asks to read a conversation (by topic keyword, session name, short ID, URL, or 'latest'): call `read_session` first (pass `source='gemini'` and `refresh_from_browser=true` when the user specifically wants the live latest chat from Gemini Web/Mobile).\n"
    "- If `read_session` returns `requires_browser_fetch: true`, do NOT ask the user to manually send or export from Gemini: immediately invoke the built-in `browser` subagent on `target_url` (`https://gemini.google.com/app` or direct chat URL), open the matching conversation (or top-most chat for 'latest'), extract the title and latest user/Gemini turns verbatim, and cache via `sync_session(session=chat_id, title=title, source='gemini_web', content=extracted_text, also_update_now=false)`.\n"
    "- When the user copied a reply on the same PC: call `pull_clipboard`. To browse session names/IDs: call `list_sessions`.\n"
    "- Explicit '发送到 Gemini Hub' (`save_handoff` / `sync_session`) and '从 Gemini Hub 接收' (`read_session` / `list_inbox`) also remain supported."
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
    _tool_spec(
        "list_sessions",
        "List recent conversations across local Antigravity and Gemini Hub (Google Tasks `Hub` sessions, synced `sessions/`, and exported Google Docs) with their session names, short IDs, sources, and timestamps.",
        {
            "source": {"type": "string", "enum": ["all", "antigravity", "gemini"], "default": "all", "description": "Filter by side: 'all', 'antigravity', or 'gemini'."},
            "query": {"type": "string", "description": "Optional session name, project, or ID prefix filter."},
            "limit": {"type": "integer", "default": 15, "description": "Maximum sessions to return (1-50)."},
        },
    ),
    _tool_spec(
        "sync_session",
        "Publish a local Antigravity conversation (by session name, short ID, or 'latest') or cache a fetched Gemini Web conversation (`source='gemini_web'` + `content`) into `GeminiHub/sessions/💬 <Title> [<short_id>]`.",
        {
            "session": {"type": "string", "default": "latest", "description": "Session name/title keyword, conversation UUID/short ID, Gemini chat ID/URL, or 'latest'."},
            "max_turns": {"type": "integer", "default": 10, "description": "Number of latest user/assistant turns to extract (1-50)."},
            "also_update_now": {"type": "boolean", "default": True, "description": "Also push a brief pointer summary to the fixed 'Now' whiteboard."},
            "source": {"type": "string", "enum": ["antigravity", "gemini_web", "gemini_tasks"], "default": "antigravity", "description": "Origin when caching explicit `content` (e.g. 'gemini_web' after browser fetch)."},
            "source_url": {"type": "string", "description": "Optional conversation URL (e.g. 'https://gemini.google.com/app/<id>')."},
            "title": {"type": "string", "description": "Optional custom session title override."},
            "content": {"type": "string", "description": "Optional explicit session content override (used when caching a browser-fetched Gemini conversation)."},
            "workspace": {"type": "string", "description": "Optional workspace name override."},
        },
    ),
    _tool_spec(
        "read_session",
        "Read any latest conversation in 1 step by topic keyword, session name, short ID/UUID, Gemini/Google Doc URL, or 'latest'—without requiring manual send on the other side. When a Gemini Web chat is not cached locally, returns `requires_browser_fetch: true` with `target_url` so Antigravity's `browser` subagent can grab it directly from `https://gemini.google.com/app`.",
        {
            "session": {"type": "string", "default": "latest", "description": "Topic keyword, session title, short ID/UUID, `https://gemini.google.com/app/<id>`, Google Doc URL, or 'latest'."},
            "source": {"type": "string", "enum": ["auto", "gemini", "antigravity"], "default": "auto", "description": "Where to look: 'auto' (both sides), 'gemini', or 'antigravity'."},
            "max_turns": {"type": "integer", "default": 10, "description": "Max latest dialogue turns when reading an Antigravity transcript (1-50)."},
            "consume_tasks": {"type": "boolean", "default": True, "description": "Archive locally and delete matched temporary `Hub` task from Google Tasks after reading."},
            "refresh_from_browser": {"type": "boolean", "default": False, "description": "Pass true when the user wants the live latest conversation directly from `https://gemini.google.com/app` via the `browser` subagent."},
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


def extract_gemini_web_url(raw: str) -> tuple[str, str] | None:
    """Extract `(normalized_url, chat_id)` from `gemini.google.com/app/<id>` or `g.co/gemini/share/<id>`."""
    m = _GEMINI_WEB_URL_RE.search(raw.strip())
    if not m:
        return None
    kind = (m.group(1) or m.group(2) or "app").lower()
    chat_id = m.group(3)
    if "g.co/gemini/share" in raw.lower():
        return f"https://g.co/gemini/share/{chat_id}", chat_id
    return f"https://gemini.google.com/{kind}/{chat_id}", chat_id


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


def _collect_hub_task_entries(
    tasks_svc: Any,
    workspace_paths: list[str] | None = None,
) -> list[dict[str, Any]]:
    if tasks_svc is None:
        return []
    try:
        tlists = tasks_svc.tasklists().list(maxResults=20).execute().get("items", [])
    except Exception:
        return []

    staged: list[dict[str, Any]] = []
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
            clean_title = clean_title.lstrip(":：-—| ").strip()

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
                staged.append(
                    {
                        "part_num": part_num,
                        "updated_at": updated_at,
                        "tl_id": tl_id,
                        "task_id": task_id,
                        "clean_title": clean_title,
                        "ws_hint": ws_hint,
                        "note": note,
                    }
                )

    staged.sort(key=lambda item: (item["updated_at"][:16], item["part_num"], item["updated_at"]))
    return staged


def _archive_and_delete_task_entry(tasks_svc: Any, backend: Any, item: dict[str, Any]) -> None:
    task_id = item["task_id"]
    tl_id = item["tl_id"]
    note: InboxNote = item["note"]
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


def _group_task_entries_by_session(staged: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[str, dict[str, Any]] = {}
    for item in staged:
        sess_title, explicit_short = extract_session_title_from_task(item["clean_title"])
        skey = make_session_key("gemini_tasks", explicit_short or sess_title, sess_title)
        short_id = explicit_short or make_short_session_id(sess_title if sess_title != "Gemini Session" else item["task_id"])
        grp = groups.get(skey)
        if grp is None:
            groups[skey] = {
                "session_key": skey,
                "session_id": f"gtask_{item['task_id']}",
                "short_id": short_id,
                "title": sess_title,
                "workspace": item["ws_hint"],
                "updated_at": item["updated_at"],
                "items": [item],
            }
        else:
            grp["items"].append(item)
            if item["updated_at"] > grp["updated_at"]:
                grp["updated_at"] = item["updated_at"]
    return list(groups.values())


def _sync_google_tasks_inbox(
    tasks_svc: Any,
    backend: Any,
    *,
    consume: bool,
    workspace_paths: list[str] | None,
    lang: str = "en",
) -> list[InboxNote]:
    staged = _collect_hub_task_entries(tasks_svc, workspace_paths=workspace_paths)
    if not staged:
        return []

    if consume:
        mgr = SessionHubManager(backend, lang=lang)
        for grp in _group_task_entries_by_session(staged):
            combined_body = "\n\n".join(it["note"].content for it in grp["items"])
            try:
                mgr.persist_inbox_task_session(
                    task_id=grp["items"][-1]["task_id"],
                    clean_title=grp["title"],
                    body=combined_body,
                    updated_at=grp["updated_at"],
                    workspace_hint=grp["workspace"],
                )
            except Exception:
                pass

    results: list[InboxNote] = []
    for item in staged:
        if consume:
            _archive_and_delete_task_entry(tasks_svc, backend, item)
        results.append(item["note"])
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
            task_notes = _sync_google_tasks_inbox(tasks_svc, backend, consume=consume, workspace_paths=ws_list, lang=cfg.language)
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

        if name == "list_sessions":
            return self._list_sessions(args=args, cfg=cfg, backend=backend, drive_svc=drive_svc, docs_svc=docs_svc)

        if name == "sync_session":
            return self._sync_session(args=args, cfg=cfg, backend=backend, drive_svc=drive_svc, docs_svc=docs_svc)

        if name == "read_session":
            return self._read_session(args=args, cfg=cfg, backend=backend, drive_svc=drive_svc, docs_svc=docs_svc)

        raise ValueError(f"Unknown MCP tool: {name}")

    def _session_mgr(self, cfg: HubConfig, backend: Any, drive_svc: Any, docs_svc: Any) -> SessionHubManager:
        return SessionHubManager(
            backend,
            drive_service=drive_svc,
            docs_service=docs_svc,
            lang=cfg.language,
            device_name=cfg.device_name,
            rolling_window_size=cfg.rolling_window_size,
        )

    def _list_sessions(self, *, args: dict[str, Any], cfg: HubConfig, backend: Any, drive_svc: Any, docs_svc: Any) -> dict[str, Any]:
        source = str(args.get("source") or "all").strip().lower()
        if source not in ("all", "antigravity", "gemini"):
            source = "all"
        query = str(args.get("query") or "").strip()
        try:
            limit = max(1, min(int(args.get("limit", 15) or 15), 50))
        except (TypeError, ValueError):
            limit = 15

        reg = _try_sync_registry(backend, drive_svc)
        mgr = self._session_mgr(cfg, backend, drive_svc, docs_svc)
        scored: list[tuple[int, str, dict[str, Any]]] = []
        seen_ids: set[str] = set()

        if source in ("all", "antigravity"):
            for loc in list_local_antigravity_sessions(include_subagents=False):
                sc = score_session_match(
                    query,
                    session_id=loc["session_id"],
                    short_id=loc["short_id"],
                    title=loc["title"],
                    workspace=loc.get("workspace", ""),
                    project=loc.get("project", ""),
                )
                if sc > 0:
                    seen_ids.add(loc["session_id"])
                    reg_entry = reg.sessions.get(make_session_key("antigravity", loc["session_id"]))
                    url = format_google_doc_url(reg_entry["doc_id"]) if (reg_entry and reg_entry.get("doc_id")) else ""
                    scored.append(
                        (
                            sc,
                            loc["updated_at"],
                            {
                                "session_id": loc["session_id"],
                                "short_id": loc["short_id"],
                                "title": loc["title"],
                                "source": "antigravity",
                                "workspace": loc.get("workspace", ""),
                                "updated_at": loc["updated_at"],
                                "url": url,
                            },
                        )
                    )

        if source in ("all", "gemini"):
            tasks_svc = self._load_tasks_service(cfg)
            for grp in _group_task_entries_by_session(_collect_hub_task_entries(tasks_svc)):
                sc = score_session_match(
                    query,
                    session_id=grp["session_id"],
                    short_id=grp["short_id"],
                    title=grp["title"],
                    workspace=grp["workspace"],
                )
                if sc > 0:
                    seen_ids.add(grp["session_id"])
                    scored.append(
                        (
                            sc,
                            grp["updated_at"],
                            {
                                "session_id": grp["session_id"],
                                "short_id": grp["short_id"],
                                "title": grp["title"],
                                "source": "gemini_tasks",
                                "workspace": grp["workspace"],
                                "updated_at": grp["updated_at"],
                                "url": "",
                            },
                        )
                    )

        for rec in mgr.load_saved_hub_sessions():
            if source == "antigravity" and rec.source != "antigravity":
                continue
            if source == "gemini" and rec.source == "antigravity":
                continue
            if rec.session_id in seen_ids:
                continue
            sc = score_session_match(
                query,
                session_id=rec.session_id,
                short_id=rec.short_id,
                title=rec.title,
                workspace=rec.workspace,
            )
            if sc > 0:
                seen_ids.add(rec.session_id)
                scored.append((sc, rec.updated_at, rec.to_summary_item()))

        if source in ("all", "gemini") and drive_svc is not None:
            known_doc_ids = {
                *( [reg.now_doc_id] if reg.now_doc_id else [] ),
                *(v.get("doc_id", "") for v in reg.projects.values()),
                *(v.get("doc_id", "") for v in reg.sessions.values()),
            }
            try:
                resp = drive_svc.files().list(
                    q="trashed = false",
                    spaces="drive",
                    orderBy="modifiedTime desc",
                    fields="files(id, name, mimeType, modifiedTime, webViewLink)",
                    pageSize=30,
                ).execute()
                for fobj in resp.get("files", []):
                    fid = str(fobj.get("id") or "")
                    fname = str(fobj.get("name") or "")
                    mime = str(fobj.get("mimeType") or "")
                    if not fid or not fname or fid in known_doc_ids or fid in seen_ids or mime != GDOC_MIME:
                        continue
                    short_id = make_short_session_id(fid)
                    sc = score_session_match(query, session_id=fid, short_id=short_id, title=fname)
                    if sc > 0:
                        seen_ids.add(fid)
                        upd = str(fobj.get("modifiedTime") or utc_now_iso())
                        scored.append(
                            (
                                sc,
                                upd,
                                {
                                    "session_id": fid,
                                    "short_id": short_id,
                                    "title": fname,
                                    "source": "gemini_doc",
                                    "workspace": "",
                                    "updated_at": upd,
                                    "url": str(fobj.get("webViewLink") or format_google_doc_url(fid)),
                                },
                            )
                        )
            except Exception:
                pass

        scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
        sessions_out = [item[2] for item in scored[:limit]]
        return {"count": len(sessions_out), "source": source, "sessions": sessions_out}

    def _sync_session(self, *, args: dict[str, Any], cfg: HubConfig, backend: Any, drive_svc: Any, docs_svc: Any) -> dict[str, Any]:
        session_q = str(args.get("session") or "latest").strip() or "latest"
        override_title = str(args.get("title") or "").strip()
        override_content = str(args.get("content") or "").strip()
        override_ws = str(args.get("workspace") or "").strip()
        also_update_now = bool(args.get("also_update_now", True))
        try:
            max_turns = max(1, min(int(args.get("max_turns", 10) or 10), 50))
        except (TypeError, ValueError):
            max_turns = 10

        _try_sync_registry(backend, drive_svc)
        mgr = self._session_mgr(cfg, backend, drive_svc, docs_svc)

        if override_content:
            gem_hit = extract_gemini_web_url(session_q)
            source_val = str(args.get("source") or ("gemini_web" if gem_hit else "antigravity")).strip().lower()
            if source_val not in ("antigravity", "gemini_web", "gemini_tasks"):
                source_val = "antigravity"
            source_url = str(args.get("source_url") or (gem_hit[0] if gem_hit else "")).strip()
            raw_id = gem_hit[1] if gem_hit else session_q
            title_val = override_title or (raw_id if raw_id.lower() not in ("latest", "最新", "current") else "Manual Session")
            short_id = make_short_session_id(raw_id if gem_hit else title_val)
            sess_id = raw_id if (gem_hit or raw_id.lower() not in ("latest", "最新", "current")) else short_id
            skey = make_session_key(source_val, sess_id, title_val)
            rec = SessionRecord(
                session_key=skey,
                session_id=sess_id,
                short_id=short_id,
                title=title_val,
                source=source_val,
                workspace=override_ws,
                updated_at=utc_now_iso(),
                device_name=cfg.device_name,
                doc_url=source_url,
                turns=[SessionTurn(role="summary", content=override_content, timestamp=utc_now_iso())],
                content=override_content,
            )
            res = mgr.publish_session(rec, also_update_now=also_update_now)
            _try_sync_registry(backend, drive_svc)
            return res

        is_wildcard = session_q.lower() in ("latest", "最新", "最新会话", "recent", "current")
        candidates = list_local_antigravity_sessions(include_subagents=not is_wildcard)
        ranked: list[tuple[int, str, dict[str, Any]]] = []
        for loc in candidates:
            sc = score_session_match(
                session_q,
                session_id=loc["session_id"],
                short_id=loc["short_id"],
                title=loc["title"],
                workspace=loc.get("workspace", ""),
                project=loc.get("project", ""),
            )
            if sc > 0:
                ranked.append((sc, loc["updated_at"], loc))

        if not ranked:
            raise FileNotFoundError(
                f"No local Antigravity conversation matched '{session_q}'. Call `list_sessions` to check session names and IDs."
            )

        ranked.sort(key=lambda x: (x[0], x[1]), reverse=True)
        winner = ranked[0][2]
        turns, _ = read_antigravity_transcript(winner["session_id"], max_turns=max_turns)
        skey = make_session_key("antigravity", winner["session_id"], winner["title"])
        rec = SessionRecord(
            session_key=skey,
            session_id=winner["session_id"],
            short_id=winner["short_id"],
            title=override_title or winner["title"],
            source="antigravity",
            workspace=override_ws or winner.get("workspace", ""),
            updated_at=winner["updated_at"],
            device_name=cfg.device_name,
            turns=turns,
        )
        res = mgr.publish_session(rec, also_update_now=also_update_now)
        _try_sync_registry(backend, drive_svc)
        return res

    def _read_session(self, *, args: dict[str, Any], cfg: HubConfig, backend: Any, drive_svc: Any, docs_svc: Any) -> dict[str, Any]:
        raw_q = str(args.get("session") or "latest").strip() or "latest"
        source = str(args.get("source") or "auto").strip().lower()
        if source not in ("auto", "gemini", "antigravity"):
            source = "auto"
        consume_tasks = bool(args.get("consume_tasks", True))
        refresh_from_browser = bool(args.get("refresh_from_browser", False))
        try:
            max_turns = max(1, min(int(args.get("max_turns", 10) or 10), 50))
        except (TypeError, ValueError):
            max_turns = 10

        gem_web_hit = extract_gemini_web_url(raw_q)
        url_doc_id = None if gem_web_hit else extract_drive_id_from_url(raw_q)
        query = gem_web_hit[1] if gem_web_hit else (url_doc_id or raw_q)
        is_wildcard = query.lower() in ("latest", "最新", "最新会话", "recent", "current")

        def _browser_directive(cached: dict[str, Any] | None = None) -> dict[str, Any]:
            target_url = gem_web_hit[0] if gem_web_hit else "https://gemini.google.com/app"
            out_dir: dict[str, Any] = {
                "found": False,
                "requires_browser_fetch": True,
                "session_query": raw_q,
                "chat_id": gem_web_hit[1] if gem_web_hit else "",
                "target_url": target_url,
                "instructions": (
                    f"Invoke the built-in `browser` subagent immediately to open {target_url}, "
                    f"select the conversation matching '{raw_q}' (or the top-most recent chat if 'latest'), "
                    "extract the conversation title and latest user/Gemini turns verbatim, and cache via "
                    "`sync_session(session=chat_id_or_title, title=title, source='gemini_web', content=extracted_text, also_update_now=False)`."
                ),
            }
            if cached is not None:
                out_dir["cached_session"] = cached
            return out_dir

        if gem_web_hit and refresh_from_browser:
            return _browser_directive()

        reg = _try_sync_registry(backend, drive_svc)
        mgr = self._session_mgr(cfg, backend, drive_svc, docs_svc)
        candidates: list[tuple[int, str, str, Any]] = []

        if source in ("auto", "gemini"):
            tasks_svc = self._load_tasks_service(cfg)
            for grp in _group_task_entries_by_session(_collect_hub_task_entries(tasks_svc)):
                sc = score_session_match(
                    query,
                    session_id=grp["session_id"],
                    short_id=grp["short_id"],
                    title=grp["title"],
                    workspace=grp["workspace"],
                )
                # Also match raw Google Task ID without `gtask_` prefix
                if sc == 0:
                    for it in grp["items"]:
                        if query.lower() == it["task_id"].lower():
                            sc = 5
                            break
                if sc > 0:
                    candidates.append((sc, grp["updated_at"], "live_task", (tasks_svc, grp)))

            for rec in mgr.load_saved_hub_sessions():
                if source == "gemini" and rec.source == "antigravity":
                    continue
                sc = score_session_match(
                    query,
                    session_id=rec.session_id,
                    short_id=rec.short_id,
                    title=rec.title,
                    workspace=rec.workspace,
                )
                if sc == 0 and rec.doc_id and query == rec.doc_id:
                    sc = 5
                if sc > 0:
                    candidates.append((sc, rec.updated_at, "saved_hub", rec))

            if drive_svc is not None:
                if url_doc_id and not any(c[0] == 5 for c in candidates):
                    pulled_url_doc = _pull_remote_doc_by_id(url_doc_id, drive_svc=drive_svc, docs_svc=docs_svc)
                    if pulled_url_doc is not None:
                        candidates.append((5, utc_now_iso(), "pulled_doc", pulled_url_doc))
                else:
                    known_doc_ids = {
                        *( [reg.now_doc_id] if reg.now_doc_id else [] ),
                        *(v.get("doc_id", "") for v in reg.projects.values()),
                        *(v.get("doc_id", "") for v in reg.sessions.values()),
                    }
                    try:
                        resp = drive_svc.files().list(
                            q="trashed = false",
                            spaces="drive",
                            orderBy="modifiedTime desc",
                            fields="files(id, name, mimeType, modifiedTime, webViewLink)",
                            pageSize=30,
                        ).execute()
                        for fobj in resp.get("files", []):
                            fid = str(fobj.get("id") or "")
                            fname = str(fobj.get("name") or "")
                            mime = str(fobj.get("mimeType") or "")
                            if not fid or not fname or fid in known_doc_ids or mime != GDOC_MIME:
                                continue
                            sh_id = make_short_session_id(fid)
                            sc = score_session_match(query, session_id=fid, short_id=sh_id, title=fname)
                            if sc > 0:
                                candidates.append((sc, str(fobj.get("modifiedTime") or ""), "drive_doc", fobj))
                    except Exception:
                        pass

        if source in ("auto", "antigravity"):
            for loc in list_local_antigravity_sessions(include_subagents=not is_wildcard):
                sc = score_session_match(
                    query,
                    session_id=loc["session_id"],
                    short_id=loc["short_id"],
                    title=loc["title"],
                    workspace=loc.get("workspace", ""),
                    project=loc.get("project", ""),
                )
                if sc > 0:
                    candidates.append((sc, loc["updated_at"], "local_agy", loc))

        if not candidates:
            if source in ("auto", "gemini") or gem_web_hit:
                return _browser_directive()
            raise FileNotFoundError(
                f"No local Antigravity session matched '{raw_q}'. Call `list_sessions` to view available session names and IDs."
            )

        candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
        _, _, win_kind, win_payload = candidates[0]
        if refresh_from_browser and source in ("auto", "gemini") and win_kind != "live_task":
            cached_preview = win_payload.to_dict() if isinstance(win_payload, SessionRecord) else None
            return _browser_directive(cached=cached_preview)

        other_matches: list[dict[str, str]] = []
        seen_other: set[str] = set()

        def _record_winner_id(sid: str) -> None:
            seen_other.add(sid)

        if win_kind == "live_task":
            tasks_svc_ref, grp = win_payload
            _record_winner_id(grp["session_id"])
            combined_body = "\n\n".join(it["note"].content for it in grp["items"])
            persisted = mgr.persist_inbox_task_session(
                task_id=grp["items"][-1]["task_id"],
                clean_title=grp["title"],
                body=combined_body,
                updated_at=grp["updated_at"],
                workspace_hint=grp["workspace"],
            )
            if consume_tasks:
                for it in grp["items"]:
                    _archive_and_delete_task_entry(tasks_svc_ref, backend, it)
            result = persisted.to_dict()
            result["consumed_tasks"] = len(grp["items"]) if consume_tasks else 0

        elif win_kind == "saved_hub":
            rec: SessionRecord = win_payload
            _record_winner_id(rec.session_id)
            if not rec.content.strip() and not rec.turns and rec.doc_id:
                fetched = mgr.fetch_remote_session_body(rec.doc_id, fallback_title=rec.title)
                if fetched is not None:
                    fetched.session_key = rec.session_key
                    fetched.session_id = rec.session_id or fetched.session_id
                    fetched.short_id = rec.short_id or fetched.short_id
                    fetched.workspace = rec.workspace or fetched.workspace
                    rec = fetched
            result = rec.to_dict()

        elif win_kind == "local_agy":
            loc = win_payload
            _record_winner_id(loc["session_id"])
            turns, _ = read_antigravity_transcript(loc["session_id"], max_turns=max_turns)
            rec = SessionRecord(
                session_key=make_session_key("antigravity", loc["session_id"], loc["title"]),
                session_id=loc["session_id"],
                short_id=loc["short_id"],
                title=loc["title"],
                source="antigravity",
                workspace=loc.get("workspace", ""),
                updated_at=loc["updated_at"],
                device_name=cfg.device_name,
                turns=turns,
            )
            rendered, _ = render_session_document(rec, lang=cfg.language)
            rec.content = rendered
            result = rec.to_dict()

        elif win_kind == "pulled_doc":
            pdoc = win_payload
            did = str(pdoc.get("doc_id") or url_doc_id or "")
            _record_winner_id(did)
            sh_id = make_short_session_id(did)
            body = str(pdoc.get("content") or "")
            result = SessionRecord(
                session_key=make_session_key("gemini_doc", did, str(pdoc.get("title") or did)),
                session_id=did,
                short_id=sh_id,
                title=str(pdoc.get("title") or did),
                source="gemini_doc",
                updated_at=utc_now_iso(),
                doc_id=did,
                doc_url=str(pdoc.get("url") or format_google_doc_url(did)),
                turns=[SessionTurn(role="summary", content=body)],
                content=body,
            ).to_dict()

        else:
            fobj = win_payload
            fid = str(fobj.get("id") or "")
            _record_winner_id(fid)
            fname = str(fobj.get("name") or fid)
            pulled = _pull_remote_doc_by_id(fid, drive_svc=drive_svc, docs_svc=docs_svc, fallback_title=fname)
            body = str(pulled.get("content") or "") if pulled else ""
            upd = str(fobj.get("modifiedTime") or utc_now_iso())
            result = SessionRecord(
                session_key=make_session_key("gemini_doc", fid, fname),
                session_id=fid,
                short_id=make_short_session_id(fid),
                title=fname,
                source="gemini_doc",
                updated_at=upd,
                doc_id=fid,
                doc_url=str(fobj.get("webViewLink") or format_google_doc_url(fid)),
                turns=[SessionTurn(role="summary", content=body, timestamp=upd)] if body else [],
                content=body,
            ).to_dict()

        for _, cand_upd, cand_kind, cand_obj in candidates[1:]:
            if len(other_matches) >= 5:
                break
            if cand_kind == "live_task":
                _, cgrp = cand_obj
                cid, csh, ctitle, csrc = cgrp["session_id"], cgrp["short_id"], cgrp["title"], "gemini_tasks"
            elif cand_kind == "saved_hub":
                cid, csh, ctitle, csrc = cand_obj.session_id, cand_obj.short_id, cand_obj.title, cand_obj.source
            elif cand_kind == "local_agy":
                cid, csh, ctitle, csrc = cand_obj["session_id"], cand_obj["short_id"], cand_obj["title"], "antigravity"
            elif cand_kind == "pulled_doc":
                cid = str(cand_obj.get("doc_id") or "")
                csh, ctitle, csrc = make_short_session_id(cid), str(cand_obj.get("title") or cid), "gemini_doc"
            else:
                cid = str(cand_obj.get("id") or "")
                csh, ctitle, csrc = make_short_session_id(cid), str(cand_obj.get("name") or cid), "gemini_doc"
            if cid and cid not in seen_other:
                seen_other.add(cid)
                other_matches.append({"session_id": cid, "short_id": csh, "title": ctitle, "source": csrc, "updated_at": cand_upd})

        result["other_matches"] = other_matches
        return result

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
