"""Bidirectional session discovery, transcript extraction, and named/ID session sync."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from gemini_hub.gdocs_writer import (
    GDOC_MIME,
    GDocsWhiteboardWriter,
    HandoffEntry,
    StyledSpan,
    build_in_place_overwrite_requests,
    extract_document_end_index,
    extract_google_doc_plain_text,
    utf16_len,
)
from gemini_hub.storage.local_sync import atomic_write_text, utc_now_iso
from gemini_hub.storage.registry import (
    HubRegistry,
    RegistryManager,
    format_google_doc_url,
    normalize_workspace_key,
)

_PBTXT_TITLE_RE = re.compile(r'title:\s*"((?:[^"\\]|\\.)*)"')
_USER_REQ_RE = re.compile(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", re.DOTALL)
_STRIP_XML_BLOCKS_RE = re.compile(
    r"<(?:ADDITIONAL_METADATA|CONTEXT_SUMMARY|SYSTEM_MESSAGE)>.*?</(?:ADDITIONAL_METADATA|CONTEXT_SUMMARY|SYSTEM_MESSAGE)>",
    re.DOTALL,
)
_FILENAME_UNSAFE_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
_SESSION_BRACKET_ID_RE = re.compile(r"\[([A-Za-z0-9_-]{4,36})\]\s*$")
_TASK_SESSION_TAG_RE = re.compile(
    r"^(?:[\[\【\(]\s*([^\[\]\【\】\(\)]{1,60})\s*[\]\】\)]\s*(?:[:：\-—|]\s*)?)(.*)$"
)
_SESSION_TURN_HDR_RE = re.compile(r"^###\s+(?:🧑|🤖|📌)\s+(User|Assistant|用户|助手|Summary|摘要)(?:\s+\(([^)]+)\))?\s*$", re.IGNORECASE)


def get_antigravity_data_dir() -> Path:
    override = os.environ.get("GEMINI_HUB_ANTIGRAVITY_DIR", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    return Path.home() / ".gemini" / "antigravity"


def _unescape_pbtxt_string(raw: str) -> str:
    if "\\" not in raw:
        return raw.strip()
    out = bytearray()
    i = 0
    n = len(raw)
    while i < n:
        ch = raw[i]
        if ch != "\\" or i + 1 >= n:
            out.extend(ch.encode("utf-8"))
            i += 1
            continue
        nxt = raw[i + 1]
        if nxt in "01234567":
            oct_digits = nxt
            j = i + 2
            while j < n and len(oct_digits) < 3 and raw[j] in "01234567":
                oct_digits += raw[j]
                j += 1
            out.append(int(oct_digits, 8) & 0xFF)
            i = j
        elif nxt == "x" and i + 3 < n:
            try:
                out.append(int(raw[i + 2 : i + 4], 16))
                i += 4
            except ValueError:
                out.extend(nxt.encode("utf-8"))
                i += 2
        else:
            escapes = {"n": b"\n", "r": b"\r", "t": b"\t", '"': b'"', "'": b"'", "\\": b"\\"}
            out.extend(escapes.get(nxt, nxt.encode("utf-8")))
            i += 2
    return out.decode("utf-8", errors="replace").strip()


def _normalize_iso_timestamp(raw: Any, fallback_mtime: float | None = None) -> str:
    text = str(raw or "").strip()
    if text:
        # Convert SQLite "2026-12-12 14:57:38.3294075+00:00" or epoch nanos into ISO-8601 UTC
        if text.isdigit() and len(text) >= 13:
            try:
                val = int(text)
                sec = val / 1e9 if val > 1e15 else (val / 1e3 if val > 1e11 else float(val))
                return datetime.fromtimestamp(sec, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            except Exception:
                pass
        cleaned = text.replace(" ", "T")
        if "+" in cleaned[10:]:
            base = cleaned.split("+", 1)[0]
            if "." in base:
                base = base.split(".", 1)[0]
            return f"{base}Z"
        if cleaned.endswith("Z") and "." in cleaned:
            return f"{cleaned.split('.', 1)[0]}Z"
        if len(cleaned) >= 19 and cleaned[4] == "-" and cleaned[10] == "T":
            return f"{cleaned[:19]}Z"
    if fallback_mtime is not None:
        return datetime.fromtimestamp(fallback_mtime, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return utc_now_iso()


def _parse_workspace_from_uris(raw_uris: str) -> str:
    text = (raw_uris or "").strip()
    if not text:
        return ""
    try:
        uris = json.loads(text)
        if isinstance(uris, list) and uris:
            first = str(uris[0] or "")
            parsed = urlparse(first)
            path_part = unquote(parsed.path or first).rstrip("/\\")
            if path_part:
                return Path(path_part).name
    except Exception:
        pass
    unq = unquote(text).rstrip("/\\")
    return Path(unq).name if ("/" in unq or "\\" in unq) else unq


def make_short_session_id(session_id_or_title: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]", "", session_id_or_title.strip())
    if len(cleaned) >= 8 and all(c in "0123456789abcdefABCDEF" for c in cleaned[:8]):
        return cleaned[:8].lower()
    if len(cleaned) >= 8 and session_id_or_title.startswith(("1", "gtask_")):
        return cleaned[-8:].lower()
    digest = hashlib.sha1(session_id_or_title.strip().lower().encode("utf-8")).hexdigest()
    return digest[:8]


def make_session_key(source: str, session_id: str, title: str = "") -> str:
    if source == "antigravity" and session_id:
        return f"agy_{make_short_session_id(session_id)}"
    basis = title.strip().lower() or session_id.strip().lower() or "session"
    slug = hashlib.sha1(basis.encode("utf-8")).hexdigest()[:10]
    return f"gem_{slug}"


def sanitize_session_filename(title: str, short_id: str) -> str:
    clean_title = _FILENAME_UNSAFE_RE.sub(" ", title.strip())
    clean_title = re.sub(r"\s+", " ", clean_title).strip().strip(".") or "Session"
    if len(clean_title) > 64:
        clean_title = clean_title[:64].rstrip()
    return f"💬 {clean_title} [{short_id}]"


@dataclass
class SessionTurn:
    role: str
    content: str
    timestamp: str = ""

    def to_dict(self) -> dict[str, str]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> SessionTurn:
        return cls(
            role=str(raw.get("role") or "summary"),
            content=str(raw.get("content") or ""),
            timestamp=str(raw.get("timestamp") or ""),
        )


@dataclass
class SessionRecord:
    session_key: str
    session_id: str
    short_id: str
    title: str
    source: str
    workspace: str = ""
    updated_at: str = field(default_factory=utc_now_iso)
    device_name: str = ""
    doc_id: str = ""
    doc_url: str = ""
    turns: list[SessionTurn] = field(default_factory=list)
    content: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_key": self.session_key,
            "session_id": self.session_id,
            "short_id": self.short_id,
            "title": self.title,
            "source": self.source,
            "workspace": self.workspace,
            "updated_at": self.updated_at,
            "device_name": self.device_name,
            "doc_id": self.doc_id,
            "doc_url": self.doc_url or (format_google_doc_url(self.doc_id) if self.doc_id else ""),
            "turn_count": len(self.turns),
            "turns": [t.to_dict() for t in self.turns],
            "content": self.content,
        }

    def to_summary_item(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "short_id": self.short_id,
            "title": self.title,
            "source": self.source,
            "workspace": self.workspace,
            "updated_at": self.updated_at,
            "url": self.doc_url or (format_google_doc_url(self.doc_id) if self.doc_id else ""),
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> SessionRecord:
        turns_raw = raw.get("turns")
        turns = [SessionTurn.from_dict(x) for x in turns_raw if isinstance(x, dict)] if isinstance(turns_raw, list) else []
        doc_id = str(raw.get("doc_id") or "")
        return cls(
            session_key=str(raw.get("session_key") or ""),
            session_id=str(raw.get("session_id") or ""),
            short_id=str(raw.get("short_id") or ""),
            title=str(raw.get("title") or "Session"),
            source=str(raw.get("source") or "hub_session"),
            workspace=str(raw.get("workspace") or ""),
            updated_at=str(raw.get("updated_at") or utc_now_iso()),
            device_name=str(raw.get("device_name") or ""),
            doc_id=doc_id,
            doc_url=str(raw.get("doc_url") or (format_google_doc_url(doc_id) if doc_id else "")),
            turns=turns,
            content=str(raw.get("content") or ""),
        )


def _clean_user_turn_text(raw_content: str, has_media: bool = False) -> str:
    m = _USER_REQ_RE.search(raw_content)
    extracted = m.group(1).strip() if m else _STRIP_XML_BLOCKS_RE.sub("", raw_content).strip()
    if not extracted and has_media:
        return "[Uploaded attachment]"
    return extracted


def read_antigravity_transcript(
    conversation_id: str,
    *,
    max_turns: int = 10,
    max_chars: int = 24000,
    agy_dir: Path | None = None,
) -> tuple[list[SessionTurn], str]:
    """Read latest user/assistant dialogue turns from an Antigravity conversation's transcript.jsonl."""
    base_dir = agy_dir or get_antigravity_data_dir()
    logs_dir = base_dir / "brain" / conversation_id / ".system_generated" / "logs"
    tj_path = logs_dir / "transcript.jsonl"
    if not tj_path.is_file():
        return [], ""

    raw_lines = tj_path.read_text(encoding="utf-8", errors="replace").splitlines()
    parsed_entries: list[tuple[int, dict[str, Any]]] = []
    truncated_line_indices: set[int] = set()

    for idx, line in enumerate(raw_lines):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except Exception:
            continue
        if not isinstance(obj, dict):
            continue
        st_type = obj.get("type")
        if st_type in ("USER_INPUT", "PLANNER_RESPONSE"):
            parsed_entries.append((idx, obj))
            tfields = obj.get("truncated_fields")
            if isinstance(tfields, list) and "content" in tfields:
                truncated_line_indices.add(idx)

    if truncated_line_indices:
        tf_path = logs_dir / "transcript_full.jsonl"
        if tf_path.is_file():
            try:
                full_overrides: dict[int, dict[str, Any]] = {}
                with open(tf_path, encoding="utf-8", errors="replace") as fh:
                    for idx, fline in enumerate(fh):
                        if idx in truncated_line_indices and fline.strip():
                            try:
                                fobj = json.loads(fline)
                                if isinstance(fobj, dict):
                                    full_overrides[idx] = fobj
                            except Exception:
                                pass
                        if len(full_overrides) >= len(truncated_line_indices):
                            break
                if full_overrides:
                    parsed_entries = [(i, full_overrides.get(i, o)) for i, o in parsed_entries]
            except OSError:
                pass

    turns: list[SessionTurn] = []
    latest_model = ""
    for _, obj in parsed_entries:
        source = str(obj.get("source") or "")
        st_type = str(obj.get("type") or "")
        ts = _normalize_iso_timestamp(obj.get("created_at"))
        if obj.get("model"):
            latest_model = str(obj["model"])

        if source == "USER_EXPLICIT" and st_type == "USER_INPUT":
            txt = _clean_user_turn_text(str(obj.get("content") or ""), has_media=bool(obj.get("media")))
            if txt:
                turns.append(SessionTurn(role="user", content=txt, timestamp=ts))
        elif source == "MODEL" and st_type == "PLANNER_RESPONSE":
            txt = str(obj.get("content") or "").strip()
            if not txt:
                continue
            # If consecutive assistant messages occur within the same turn (e.g. brief status update
            # followed by the final comprehensive answer), keep the final substantive response
            # or merge cleanly when the earlier one was a short interim notice.
            if turns and turns[-1].role == "assistant":
                if len(turns[-1].content) < 140:
                    turns[-1] = SessionTurn(role="assistant", content=txt, timestamp=ts)
                else:
                    turns[-1] = SessionTurn(role="assistant", content=f"{turns[-1].content}\n\n{txt}", timestamp=ts)
            else:
                turns.append(SessionTurn(role="assistant", content=txt, timestamp=ts))

    cap_turns = max(1, min(int(max_turns or 10), 50))
    selected = turns[-cap_turns:]
    cap_chars = max(500, min(int(max_chars or 24000), 200000))
    per_turn_cap = max(400, cap_chars // max(1, len(selected)))
    trimmed: list[SessionTurn] = []
    for tr in selected:
        body = tr.content
        if len(body) > per_turn_cap and sum(len(x.content) for x in selected) > cap_chars:
            body = body[: per_turn_cap - 20].rstrip() + "\n...(truncated)"
        trimmed.append(SessionTurn(role=tr.role, content=body, timestamp=tr.timestamp))
    return trimmed, latest_model


def list_local_antigravity_sessions(
    *,
    include_subagents: bool = False,
    agy_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """Discover local Antigravity conversations (read-only) sorted by updated_at descending."""
    base_dir = agy_dir or get_antigravity_data_dir()
    if not base_dir.is_dir():
        return []

    annotation_titles: dict[str, str] = {}
    ann_dir = base_dir / "annotations"
    if ann_dir.is_dir():
        try:
            for p in ann_dir.glob("*.pbtxt"):
                try:
                    m = _PBTXT_TITLE_RE.search(p.read_text(encoding="utf-8", errors="replace"))
                    if m:
                        title_val = _unescape_pbtxt_string(m.group(1))
                        if title_val:
                            annotation_titles[p.stem] = title_val
                except OSError:
                    continue
        except OSError:
            pass

    by_id: dict[str, dict[str, Any]] = {}
    db_path = base_dir / "conversation_summaries.db"
    if db_path.is_file():
        conn: sqlite3.Connection | None = None
        try:
            conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True, timeout=1.5)
            fts_meta: dict[str, tuple[str, str, str]] = {}
            try:
                for cid, ftitle, fws, fproj in conn.execute(
                    "SELECT conversation_id, title, workspace, project FROM conversations_fts WHERE chunk_index = -1"
                ):
                    if cid:
                        fts_meta[str(cid)] = (str(ftitle or ""), unquote(str(fws or "")), str(fproj or ""))
            except sqlite3.Error:
                pass

            rows = conn.execute(
                "SELECT conversation_id, title, preview, step_count, last_modified_time, "
                "workspace_uris, parent_conversation_id, nesting_depth, killed "
                "FROM conversation_summaries"
            ).fetchall()
            for cid_raw, title_raw, preview_raw, step_cnt, last_mod, ws_uris, parent_id, depth, killed in rows:
                cid = str(cid_raw or "").strip()
                if not cid or bool(killed):
                    continue
                is_sub = bool(str(parent_id or "").strip()) or int(depth or 0) > 0
                fts_title, fts_ws, fts_proj = fts_meta.get(cid, ("", "", ""))
                title = (
                    annotation_titles.get(cid)
                    or str(title_raw or "").strip()
                    or fts_title.strip()
                    or str(preview_raw or "").strip()
                    or f"Conversation {cid[:8]}"
                )
                ws = _parse_workspace_from_uris(str(ws_uris or "")) or fts_proj or fts_ws
                by_id[cid] = {
                    "session_id": cid,
                    "short_id": make_short_session_id(cid),
                    "title": title,
                    "workspace": ws,
                    "project": fts_proj,
                    "updated_at": _normalize_iso_timestamp(last_mod),
                    "step_count": int(step_cnt or 0),
                    "is_subagent": is_sub,
                    "source": "antigravity",
                }
        except sqlite3.Error:
            pass
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

    brain_dir = base_dir / "brain"
    if brain_dir.is_dir():
        try:
            for bdir in brain_dir.iterdir():
                if not bdir.is_dir():
                    continue
                cid = bdir.name
                tj = bdir / ".system_generated" / "logs" / "transcript.jsonl"
                if cid in by_id:
                    continue
                if not tj.is_file():
                    continue
                st = tj.stat()
                title = annotation_titles.get(cid) or ""
                if not title:
                    turns, _ = read_antigravity_transcript(cid, max_turns=2, max_chars=600, agy_dir=base_dir)
                    first_user = next((t.content for t in turns if t.role == "user"), "")
                    first_line = first_user.splitlines()[0].strip() if first_user else ""
                    title = (first_line[:60] + ("…" if len(first_line) > 60 else "")) if first_line else f"Conversation {cid[:8]}"
                by_id[cid] = {
                    "session_id": cid,
                    "short_id": make_short_session_id(cid),
                    "title": title,
                    "workspace": "",
                    "project": "",
                    "updated_at": _normalize_iso_timestamp("", fallback_mtime=st.st_mtime),
                    "step_count": 0,
                    "is_subagent": False,
                    "source": "antigravity",
                }
        except OSError:
            pass

    items = [v for v in by_id.values() if include_subagents or not v.get("is_subagent")]
    items.sort(key=lambda x: str(x.get("updated_at") or ""), reverse=True)
    return items


def score_session_match(
    query: str,
    *,
    session_id: str,
    short_id: str,
    title: str,
    workspace: str = "",
    project: str = "",
) -> int:
    """Return match tier (0 = no match, 1..5 = weak..exact)."""
    q = query.strip().lower()
    if not q or q in ("latest", "最新", "最新会话", "recent", "current"):
        return 1
    sid_low = session_id.strip().lower()
    sh_low = short_id.strip().lower()
    title_low = title.strip().lower()
    ws_low = workspace.strip().lower()
    proj_low = project.strip().lower()

    if q == sid_low or (sh_low and q == sh_low):
        return 5
    if len(q) >= 4 and (sid_low.startswith(q) or (sh_low and sh_low.startswith(q))):
        return 4
    if q == title_low:
        return 4
    if title_low.startswith(q) or q in title_low:
        return 3
    # Space-insensitive match (e.g. "ocrerror" or "法考ocr" vs "法考 OCR")
    q_compact = re.sub(r"[\s\-_]+", "", q)
    title_compact = re.sub(r"[\s\-_]+", "", title_low)
    if q_compact and q_compact in title_compact:
        return 3
    if (ws_low and (q == ws_low or q in ws_low)) or (proj_low and (q == proj_low or q in proj_low)):
        return 2
    return 0


def render_session_document(record: SessionRecord, lang: str = "en") -> tuple[str, list[StyledSpan]]:
    """Render a SessionRecord into styled Google Docs / Markdown text."""
    is_zh = lang == "zh-CN"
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

    def _kv(label: str, val: str) -> None:
        if val:
            _append(f"• {label}: ", bold=True)
            _append(f"{val}\n")

    doc_heading = f"💬 {record.title} [{record.short_id}]\n"
    _append(doc_heading, heading="HEADING_1")
    _kv("会话 ID" if is_zh else "Session ID", record.session_id)
    _kv("短编号" if is_zh else "Short ID", record.short_id)
    _kv("会话来源" if is_zh else "Source", record.source)
    _kv("所属工程" if is_zh else "Workspace", record.workspace)
    _kv("更新时间" if is_zh else "Updated", record.updated_at)
    if record.device_name:
        _kv("来源设备" if is_zh else "Device", record.device_name)
    _append("\n")

    if record.turns:
        for turn in record.turns:
            if turn.role == "user":
                role_label = f"🧑 {'用户' if is_zh else 'User'}"
            elif turn.role == "assistant":
                role_label = f"🤖 {'助手' if is_zh else 'Assistant'}"
            else:
                role_label = f"📌 {'摘要' if is_zh else 'Summary'}"
            ts_part = f" ({turn.timestamp})" if turn.timestamp else ""
            _append(f"### {role_label}{ts_part}\n", heading="HEADING_3")
            _append(f"{turn.content.strip()}\n\n")
    elif record.content.strip():
        _append(f"{record.content.strip()}\n")

    return "".join(chunks), spans


def parse_session_document(raw_text: str, fallback_title: str = "Session", fallback_id: str = "") -> SessionRecord:
    """Parse a rendered session `.md` or Google Doc plain text back into a SessionRecord."""
    normalized = raw_text.replace("\r\n", "\n").strip()
    lines = normalized.split("\n") if normalized else []
    title = fallback_title
    short_id = make_short_session_id(fallback_id or fallback_title)
    session_id = fallback_id or short_id
    source = "hub_session"
    workspace = ""
    updated_at = ""
    device_name = ""

    idx = 0
    if lines and lines[0].strip().startswith("💬"):
        hdr = lines[0].strip().lstrip("💬").strip()
        bm = _SESSION_BRACKET_ID_RE.search(hdr)
        if bm:
            short_id = bm.group(1).strip()
            hdr = hdr[: bm.start()].strip()
        if hdr:
            title = hdr
        idx = 1

    while idx < len(lines):
        ln = lines[idx].strip()
        if not ln:
            idx += 1
            continue
        if ln.startswith("• ") and ":" in ln:
            k, v = ln[2:].split(":", 1)
            key, val = k.strip().lower(), v.strip()
            if key in ("session id", "会话 id"):
                session_id = val
            elif key in ("short id", "短编号"):
                short_id = val
            elif key in ("source", "会话来源"):
                source = val
            elif key in ("workspace", "所属工程"):
                workspace = val
            elif key in ("updated", "更新时间"):
                updated_at = val
            elif key in ("device", "来源设备"):
                device_name = val
            idx += 1
            continue
        break

    rem_lines = lines[idx:]
    turns: list[SessionTurn] = []
    cur_role = ""
    cur_ts = ""
    cur_buf: list[str] = []

    def _flush() -> None:
        if cur_role and cur_buf:
            body = "\n".join(cur_buf).strip()
            if body:
                turns.append(SessionTurn(role=cur_role, content=body, timestamp=cur_ts))

    for rln in rem_lines:
        hm = _SESSION_TURN_HDR_RE.match(rln.strip())
        if hm:
            _flush()
            r_tok = hm.group(1).lower()
            cur_role = "user" if r_tok in ("user", "用户") else ("assistant" if r_tok in ("assistant", "助手") else "summary")
            cur_ts = (hm.group(2) or "").strip()
            cur_buf = []
        else:
            if cur_role:
                cur_buf.append(rln)
    _flush()

    body_text = "\n".join(rem_lines).strip()
    skey = make_session_key(source, session_id, title)
    return SessionRecord(
        session_key=skey,
        session_id=session_id,
        short_id=short_id,
        title=title,
        source=source,
        workspace=workspace,
        updated_at=updated_at or utc_now_iso(),
        device_name=device_name,
        turns=turns,
        content=body_text,
    )


def extract_session_title_from_task(clean_title: str) -> tuple[str, str]:
    """Extract `(session_title, explicit_short_id)` from a Google Task title after removing `Hub` prefix."""
    text = clean_title.strip()
    if not text:
        return "Gemini Session", ""
    tm = _TASK_SESSION_TAG_RE.match(text)
    if tm:
        tag = tm.group(1).strip()
        rest = tm.group(2).strip()
        # e.g. "[a93a31d0] 法考方案" vs "[法考方案] 细节补充"
        if re.fullmatch(r"[0-9a-fA-F]{6,12}", tag) and rest:
            return rest, tag.lower()[:8]
        if rest:
            return tag, ""
        return tag, ""
    return text, ""


class SessionHubManager:
    """Coordinates named/ID-indexed session storage across local Drive, state index, and Google Docs."""

    def __init__(
        self,
        backend: Any,
        *,
        drive_service: Any = None,
        docs_service: Any = None,
        lang: str = "en",
        device_name: str = "",
        rolling_window_size: int = 3,
    ) -> None:
        self.backend = backend
        self.drive_service = drive_service
        self.docs_service = docs_service
        self.lang = lang
        self.device_name = device_name
        self.rolling_window_size = rolling_window_size
        self.sessions_md_dir = Path(backend.root_dir) / "sessions"
        self.sessions_state_dir = Path(backend.state_dir) / "sessions"
        self.registry_mgr = RegistryManager(backend.state_dir)

    def _find_or_create_session_gdoc(self, doc_title: str, reg: HubRegistry, session_key: str) -> tuple[HubRegistry, str]:
        assert self.drive_service is not None
        existing_id = reg.get_session_doc_id(session_key)
        if existing_id:
            try:
                cur_entry = reg.sessions.get(session_key, {})
                if cur_entry.get("title") != doc_title:
                    self.drive_service.files().update(fileId=existing_id, body={"name": doc_title}, fields="id").execute()
            except Exception:
                pass
            return reg, existing_id

        escaped = doc_title.replace("'", "\\'")
        q_parts = [f"name = '{escaped}'", f"mimeType = '{GDOC_MIME}'", "trashed = false"]
        if reg.hub_folder_id:
            q_parts.append(f"'{reg.hub_folder_id}' in parents")
        found = self.drive_service.files().list(q=" and ".join(q_parts), spaces="drive", fields="files(id, name)", pageSize=5).execute().get("files", [])
        if found:
            return reg, str(found[0]["id"])
        body: dict[str, Any] = {"name": doc_title, "mimeType": GDOC_MIME}
        if reg.hub_folder_id:
            body["parents"] = [reg.hub_folder_id]
        created_id = str(self.drive_service.files().create(body=body, fields="id").execute()["id"])
        return reg, created_id

    def publish_session(self, record: SessionRecord, *, also_update_now: bool = False) -> dict[str, Any]:
        """Persist SessionRecord locally (`sessions/*.md` + `state/sessions/*.json`) and to fixed-ID Google Doc."""
        self.sessions_md_dir.mkdir(parents=True, exist_ok=True)
        self.sessions_state_dir.mkdir(parents=True, exist_ok=True)

        doc_base = sanitize_session_filename(record.title, record.short_id)
        rendered_text, spans = render_session_document(record, lang=self.lang)
        record.content = rendered_text

        # Remove stale `.md` files with the same `[short_id]` if the session was renamed
        bracket_suffix = f"[{record.short_id}].md"
        target_md = self.sessions_md_dir / f"{doc_base}.md"
        try:
            for existing in self.sessions_md_dir.glob("*.md"):
                if existing.name.endswith(bracket_suffix) and existing != target_md:
                    existing.unlink(missing_ok=True)
        except OSError:
            pass

        atomic_write_text(target_md, rendered_text)
        synced_remote = False

        if self.drive_service is not None and self.docs_service is not None:
            reg = self.registry_mgr.load()
            reg, doc_id = self._find_or_create_session_gdoc(doc_base, reg, record.session_key)
            end_index = extract_document_end_index(self.docs_service.documents().get(documentId=doc_id).execute())
            reqs = build_in_place_overwrite_requests(end_index, rendered_text, spans)
            if reqs:
                self.docs_service.documents().batchUpdate(documentId=doc_id, body={"requests": reqs}).execute()
            record.doc_id = doc_id
            record.doc_url = format_google_doc_url(doc_id)
            reg.set_session_doc(
                record.session_key,
                doc_id,
                doc_base,
                session_id=record.session_id,
                short_id=record.short_id,
                source=record.source,
                workspace=record.workspace,
                device_name=self.device_name,
                updated_at=record.updated_at,
            )
            self.registry_mgr.save(reg)
            synced_remote = True

        atomic_write_text(
            self.sessions_state_dir / f"{record.session_key}.json",
            json.dumps(record.to_dict(), indent=2, ensure_ascii=False) + "\n",
        )

        now_doc_id: str | None = None
        if also_update_now:
            ws_name = normalize_workspace_key(record.workspace or record.title or "Session")
            last_user = next((t.content for t in reversed(record.turns) if t.role == "user"), "")
            last_asst = next((t.content for t in reversed(record.turns) if t.role != "user"), record.content)
            summary_lines = [f"[Session: {record.title} ({record.short_id})]"]
            for ln in (last_asst or "").splitlines():
                s = ln.strip()
                if s and not s.startswith("💬") and not s.startswith("• "):
                    summary_lines.append(s[:200])
                if len(summary_lines) >= 5:
                    break
            entry = HandoffEntry(
                entry_id=f"{record.updated_at}_{record.short_id}",
                timestamp=record.updated_at,
                device_name=self.device_name or "local-pc",
                workspace_name=ws_name,
                conversation_id=record.session_id,
                model_name=record.source,
                user_goal=(last_user.splitlines()[0][:160] if last_user else record.title),
                summary_points=summary_lines,
            )
            writer = GDocsWhiteboardWriter(
                self.backend.state_dir,
                self.drive_service,
                self.docs_service,
                self.rolling_window_size,
                self.lang,
            )
            wb_res = writer.update_handoff(entry)
            now_doc_id = wb_res.get("now_doc_id")

        return {
            "session_key": record.session_key,
            "session_id": record.session_id,
            "short_id": record.short_id,
            "title": record.title,
            "source": record.source,
            "workspace": record.workspace,
            "updated_at": record.updated_at,
            "turn_count": len(record.turns),
            "local_md": str(target_md),
            "doc_id": record.doc_id or None,
            "doc_url": record.doc_url or None,
            "now_doc_id": now_doc_id,
            "synced_remote": synced_remote,
        }

    def persist_inbox_task_session(
        self,
        *,
        task_id: str,
        clean_title: str,
        body: str,
        updated_at: str,
        workspace_hint: str = "",
    ) -> SessionRecord:
        """Save/update a named Gemini session snapshot whenever a Google Tasks `Hub` note is synced."""
        sess_title, explicit_short = extract_session_title_from_task(clean_title)
        skey = make_session_key("gemini_tasks", explicit_short or sess_title, sess_title)
        short_id = explicit_short or make_short_session_id(sess_title if sess_title != "Gemini Session" else task_id)
        record = SessionRecord(
            session_key=skey,
            session_id=f"gtask_{task_id}",
            short_id=short_id,
            title=sess_title,
            source="gemini_tasks",
            workspace=workspace_hint,
            updated_at=updated_at or utc_now_iso(),
            device_name="google-tasks",
            turns=[SessionTurn(role="summary", content=body.strip(), timestamp=updated_at)],
            content=body.strip(),
        )
        self.sessions_md_dir.mkdir(parents=True, exist_ok=True)
        self.sessions_state_dir.mkdir(parents=True, exist_ok=True)
        rendered, _ = render_session_document(record, lang=self.lang)
        record.content = rendered
        doc_base = sanitize_session_filename(record.title, record.short_id)
        atomic_write_text(self.sessions_md_dir / f"{doc_base}.md", rendered)
        atomic_write_text(
            self.sessions_state_dir / f"{record.session_key}.json",
            json.dumps(record.to_dict(), indent=2, ensure_ascii=False) + "\n",
        )
        return record

    def load_saved_hub_sessions(self) -> list[SessionRecord]:
        """Load persisted sessions from `state/sessions/*.json`, `sessions/*.md`, and `registry.sessions`."""
        by_key: dict[str, SessionRecord] = {}
        if self.sessions_state_dir.is_dir():
            for jp in self.sessions_state_dir.glob("*.json"):
                try:
                    raw = json.loads(jp.read_text(encoding="utf-8"))
                    if isinstance(raw, dict):
                        rec = SessionRecord.from_dict(raw)
                        if rec.session_key:
                            by_key[rec.session_key] = rec
                except Exception:
                    continue

        if self.sessions_md_dir.is_dir():
            for mp in self.sessions_md_dir.glob("*.md"):
                if mp.name.startswith("."):
                    continue
                try:
                    rec = parse_session_document(mp.read_text(encoding="utf-8", errors="replace"), fallback_title=mp.stem)
                    prev = by_key.get(rec.session_key)
                    if prev is None or rec.updated_at > prev.updated_at:
                        if prev and prev.doc_id and not rec.doc_id:
                            rec.doc_id, rec.doc_url = prev.doc_id, prev.doc_url
                        by_key[rec.session_key] = rec
                except OSError:
                    continue

        reg = self.registry_mgr.load()
        for skey, meta in reg.sessions.items():
            cur = by_key.get(skey)
            doc_id = str(meta.get("doc_id") or "")
            raw_title = str(meta.get("title") or "Session").lstrip("💬").strip()
            bm = _SESSION_BRACKET_ID_RE.search(raw_title)
            clean_t = raw_title[: bm.start()].strip() if bm else raw_title
            sh_id = str(meta.get("short_id") or (bm.group(1) if bm else make_short_session_id(doc_id)))
            if cur is None:
                by_key[skey] = SessionRecord(
                    session_key=skey,
                    session_id=str(meta.get("session_id") or doc_id),
                    short_id=sh_id,
                    title=clean_t or "Session",
                    source=str(meta.get("source") or "hub_session"),
                    workspace=str(meta.get("workspace") or ""),
                    updated_at=str(meta.get("updated_at") or reg.updated_at),
                    device_name=str(meta.get("last_device") or ""),
                    doc_id=doc_id,
                    doc_url=format_google_doc_url(doc_id) if doc_id else "",
                )
            elif doc_id and not cur.doc_id:
                cur.doc_id = doc_id
                cur.doc_url = format_google_doc_url(doc_id)

        out = list(by_key.values())
        out.sort(key=lambda r: r.updated_at, reverse=True)
        return out

    def fetch_remote_session_body(self, doc_id: str, fallback_title: str = "Session") -> SessionRecord | None:
        """Pull a session Google Doc on demand when local mirror content is empty."""
        text = ""
        doc_title = fallback_title
        if self.docs_service is not None:
            try:
                doc = self.docs_service.documents().get(documentId=doc_id).execute()
                if isinstance(doc, dict):
                    doc_title = str(doc.get("title") or fallback_title)
                    text = extract_google_doc_plain_text(doc)
            except Exception:
                text = ""
        if not text.strip() and self.drive_service is not None and hasattr(self.drive_service.files(), "export"):
            try:
                raw = self.drive_service.files().export(fileId=doc_id, mimeType="text/plain").execute()
                text = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else ("" if raw is None else str(raw))
            except Exception:
                text = ""
        if not text.strip():
            return None
        rec = parse_session_document(text, fallback_title=doc_title, fallback_id=doc_id)
        rec.doc_id = doc_id
        rec.doc_url = format_google_doc_url(doc_id)
        return rec
