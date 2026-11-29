"""Local synchronized folder storage backend with atomic writes and lock retries."""

from __future__ import annotations

import json
import os
import secrets
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def atomic_replace_with_retry(
    src: Path,
    dst: Path,
    max_attempts: int = 5,
    base_delay: float = 0.02,
    sleep_fn: Any = time.sleep,
) -> None:
    """Atomically replace dst with src, retrying with exponential backoff on sync file locks."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    last_exc: BaseException | None = None
    for attempt in range(max_attempts):
        try:
            os.replace(src, dst)
            return
        except (PermissionError, OSError) as exc:
            last_exc = exc
            if attempt + 1 >= max_attempts:
                break
            sleep_fn(base_delay * (2**attempt))
    assert last_exc is not None
    raise last_exc


def atomic_write_text(
    dst: Path,
    content: str,
    max_attempts: int = 5,
    base_delay: float = 0.02,
    sleep_fn: Any = time.sleep,
) -> Path:
    """Write text to a hidden .tmp sibling file, fsync, and atomically rename to dst."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dst.parent / f".{dst.name}.tmp.{os.getpid()}.{secrets.token_hex(4)}"
    try:
        with open(tmp_path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except OSError:
                pass
        atomic_replace_with_retry(
            tmp_path,
            dst,
            max_attempts=max_attempts,
            base_delay=base_delay,
            sleep_fn=sleep_fn,
        )
        return dst
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


@dataclass
class InboxNote:
    """Structured representation of a temporary inbox .md note."""

    note_id: str
    created_at: str
    source_device: str
    source_surface: str
    source_url: str = ""
    workspace_hint: str = ""
    content: str = ""
    file_path: Path | None = None

    def matches_workspaces(self, workspace_paths: Sequence[str] | None) -> bool:
        """Return True if note has no workspace restriction or matches any given workspace."""
        hint = self.workspace_hint.strip()
        if not hint or not workspace_paths:
            return True
        hint_lower = hint.lower()
        for wp in workspace_paths:
            wp_norm = wp.rstrip("/\\")
            base = os.path.basename(wp_norm).lower()
            if hint_lower == base or hint_lower in wp_norm.lower():
                return True
        return False


def _escape_fm_value(val: str) -> str:
    return json.dumps(val, ensure_ascii=False)


def _unescape_fm_value(raw: str) -> str:
    val = raw.strip()
    if len(val) >= 2 and val[0] == '"' and val[-1] == '"':
        try:
            parsed = json.loads(val)
            if isinstance(parsed, str):
                return parsed
        except Exception:
            return val[1:-1]
    if len(val) >= 2 and val[0] == "'" and val[-1] == "'":
        return val[1:-1]
    return val


def serialize_inbox_note(note: InboxNote) -> str:
    """Render InboxNote as Markdown with YAML-compatible frontmatter."""
    lines = [
        "---",
        f"id: {_escape_fm_value(note.note_id)}",
        f"created_at: {_escape_fm_value(note.created_at)}",
        f"source_device: {_escape_fm_value(note.source_device)}",
        f"source_surface: {_escape_fm_value(note.source_surface)}",
        f"source_url: {_escape_fm_value(note.source_url)}",
        f"workspace_hint: {_escape_fm_value(note.workspace_hint)}",
        "---",
        "",
        note.content.strip(),
        "",
    ]
    return "\n".join(lines)


def parse_inbox_note(raw: str, file_path: Path | None = None) -> InboxNote:
    """Parse Markdown note with frontmatter (gracefully handles plain Markdown without frontmatter)."""
    text = raw.replace("\r\n", "\n")
    meta: dict[str, str] = {}
    body = text.strip()

    if text.startswith("---\n"):
        end_idx = text.find("\n---\n", 4)
        if end_idx != -1:
            header_block = text[4:end_idx]
            body = text[end_idx + 5 :].strip()
            for line in header_block.split("\n"):
                if ":" in line:
                    k, v = line.split(":", 1)
                    meta[k.strip()] = _unescape_fm_value(v)

    fallback_id = file_path.stem if file_path is not None else f"note_{secrets.token_hex(4)}"
    return InboxNote(
        note_id=meta.get("id") or fallback_id,
        created_at=meta.get("created_at") or utc_now_iso(),
        source_device=meta.get("source_device") or "unknown",
        source_surface=meta.get("source_surface") or "manual",
        source_url=meta.get("source_url") or "",
        workspace_hint=meta.get("workspace_hint") or "",
        content=body,
        file_path=file_path,
    )


class LocalSyncBackend:
    """Zero-latency storage backend backed by a local Google Drive sync directory."""

    mode_name: str = "local_sync"

    def __init__(self, root_dir: Path) -> None:
        self.root_dir = Path(root_dir)
        self.inbox_dir = self.root_dir / "inbox"
        self.archive_inbox_dir = self.root_dir / "archive" / "inbox"
        self.archive_sessions_dir = self.root_dir / "archive" / "sessions"
        self.state_dir = self.root_dir / "state"

    def ensure_layout(self) -> None:
        for d in (
            self.inbox_dir,
            self.archive_inbox_dir,
            self.archive_sessions_dir,
            self.state_dir,
        ):
            d.mkdir(parents=True, exist_ok=True)

    def _iter_inbox_files(self) -> list[Path]:
        if not self.inbox_dir.is_dir():
            return []
        files: list[Path] = []
        try:
            for entry in self.inbox_dir.iterdir():
                if (
                    entry.is_file()
                    and not entry.name.startswith(".")
                    and entry.suffix.lower() in (".md", ".txt")
                ):
                    files.append(entry)
        except OSError:
            return []
        files.sort(key=lambda p: p.name)
        return files

    def push_note(
        self,
        content: str,
        *,
        source_device: str,
        source_surface: str = "cli",
        source_url: str = "",
        workspace_hint: str = "",
    ) -> InboxNote:
        """Atomically write a new note into inbox/*.md."""
        self.ensure_layout()
        now = datetime.now(timezone.utc)
        stamp = now.strftime("%Y%m%dT%H%M%S_%fZ")
        short_rand = secrets.token_hex(3)
        note_id = f"{stamp}_{short_rand}"
        filename = f"{note_id}.md"
        dst = self.inbox_dir / filename

        note = InboxNote(
            note_id=note_id,
            created_at=now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            source_device=source_device,
            source_surface=source_surface,
            source_url=source_url,
            workspace_hint=workspace_hint,
            content=content.strip(),
            file_path=dst,
        )
        atomic_write_text(dst, serialize_inbox_note(note))
        return note

    def list_unread_notes(self, workspace_paths: Sequence[str] | None = None) -> list[InboxNote]:
        notes: list[InboxNote] = []
        for path in self._iter_inbox_files():
            try:
                raw = path.read_text(encoding="utf-8", errors="replace")
                note = parse_inbox_note(raw, file_path=path)
                if note.matches_workspaces(workspace_paths):
                    notes.append(note)
            except OSError:
                continue
        return notes

    def consume_unread_notes(
        self, workspace_paths: Sequence[str] | None = None
    ) -> list[InboxNote]:
        """Read matching unread notes and move them atomically into archive/inbox/."""
        notes = self.list_unread_notes(workspace_paths=workspace_paths)
        if not notes:
            return []
        self.archive_inbox_dir.mkdir(parents=True, exist_ok=True)
        consumed: list[InboxNote] = []
        for note in notes:
            if note.file_path is None or not note.file_path.exists():
                continue
            archived_dst = self.archive_inbox_dir / note.file_path.name
            try:
                atomic_replace_with_retry(note.file_path, archived_dst)
                note.file_path = archived_dst
                consumed.append(note)
            except OSError:
                continue
        return consumed

    def recall_latest_note(self) -> InboxNote | None:
        """Withdraw the most recent unread note from inbox/ and return it."""
        files = self._iter_inbox_files()
        if not files:
            return None
        latest_path = files[-1]
        try:
            raw = latest_path.read_text(encoding="utf-8", errors="replace")
            note = parse_inbox_note(raw, file_path=latest_path)
            latest_path.unlink(missing_ok=True)
            note.file_path = None
            return note
        except OSError:
            return None

    def save_session_archive(
        self,
        conversation_id: str,
        summary_markdown: str,
        workspace_name: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> Path:
        """Persist session handoff record into archive/sessions/."""
        self.ensure_layout()
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        safe_conv = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in conversation_id)[:36]
        filename = f"{stamp}_{safe_conv or 'session'}.md"
        dst = self.archive_sessions_dir / filename
        header_meta = {
            "conversation_id": conversation_id,
            "workspace": workspace_name,
            "archived_at": utc_now_iso(),
            **(metadata or {}),
        }
        frontmatter_lines = ["---"]
        for k, v in header_meta.items():
            frontmatter_lines.append(f"{k}: {json.dumps(v, ensure_ascii=False)}")
        frontmatter_lines.extend(["---", "", summary_markdown.strip(), ""])
        return atomic_write_text(dst, "\n".join(frontmatter_lines))
