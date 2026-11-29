"""Incremental transcript.jsonl byte-cursor reader and dual-engine handoff summarizer."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from gemini_hub.i18n import t
from gemini_hub.storage.local_sync import atomic_write_text, utc_now_iso
from gemini_hub.storage.registry import normalize_workspace_key

MAX_LINE_BYTES = 512 * 1024  # Safeguard against multi-MB binary/dump lines
USER_REQ_RE = re.compile(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", re.DOTALL)
METADATA_TAG_RE = re.compile(
    r"<(ADDITIONAL_METADATA|USER_SETTINGS_CHANGE|SYSTEM_MESSAGE)>.*?</\1>",
    re.DOTALL,
)
FILE_MUTATION_TOOLS = frozenset(
    {
        "write_file",
        "edit_file",
        "create_file",
        "replace_file_content",
        "multi_replace_file_content",
        "delete_file",
    }
)


@dataclass
class TranscriptDelta:
    """Extracted structured signals from newly appended transcript.jsonl lines."""

    conversation_id: str
    new_offset: int
    events_parsed: int = 0
    lines_skipped: int = 0
    model_name: str = ""
    user_intents: list[str] = field(default_factory=list)
    assistant_messages: list[str] = field(default_factory=list)
    modified_files: list[str] = field(default_factory=list)
    commands_summary: list[str] = field(default_factory=list)
    turn_pairs: list[tuple[str, str]] = field(default_factory=list)

    @property
    def has_meaningful_activity(self) -> bool:
        return bool(
            self.user_intents
            or self.assistant_messages
            or self.modified_files
            or self.commands_summary
        )


@dataclass
class HandoffEntry:
    """A single summarized engineering handoff item for the rolling Google Doc whiteboard."""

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


class TranscriptCursorStore:
    """Persists conversationId -> byte_offset for incremental transcript parsing."""

    def __init__(self, cursors_path: Path) -> None:
        self.cursors_path = Path(cursors_path)

    def _load_all(self) -> dict[str, dict[str, Any]]:
        if not self.cursors_path.is_file():
            return {}
        try:
            raw = json.loads(self.cursors_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return raw
        except Exception:
            pass
        return {}

    def get_offset(self, conversation_id: str, current_file_size: int) -> int:
        all_cursors = self._load_all()
        entry = all_cursors.get(conversation_id)
        if not isinstance(entry, dict):
            return 0
        saved_offset = int(entry.get("offset", 0))
        if saved_offset < 0 or saved_offset > current_file_size:
            return 0
        return saved_offset

    def set_offset(self, conversation_id: str, offset: int) -> None:
        all_cursors = self._load_all()
        all_cursors[conversation_id] = {
            "offset": max(0, int(offset)),
            "updated_at": utc_now_iso(),
        }
        # Prune oldest entries if exceeding 500 conversations
        if len(all_cursors) > 500:
            sorted_keys = sorted(
                all_cursors.keys(),
                key=lambda k: str(all_cursors[k].get("updated_at", "")),
            )
            for old_k in sorted_keys[:-500]:
                all_cursors.pop(old_k, None)
        atomic_write_text(
            self.cursors_path,
            json.dumps(all_cursors, indent=2, ensure_ascii=False) + "\n",
        )


def _unwrap_maybe_json_str(value: Any) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        return str(value)
    s = value.strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        try:
            unwrapped = json.loads(s)
            if isinstance(unwrapped, str):
                return unwrapped
        except Exception:
            return s[1:-1]
    return s


def _clean_user_text(raw: str) -> str:
    m = USER_REQ_RE.search(raw)
    if m:
        return m.group(1).strip()
    cleaned = METADATA_TAG_RE.sub("", raw).strip()
    return cleaned


def _shorten_path(raw_path: str, workspace_paths: Sequence[str] | None = None) -> str:
    norm_file = raw_path.replace("\\", "/")
    if workspace_paths:
        for wp in workspace_paths:
            norm_wp = wp.replace("\\", "/").rstrip("/")
            if norm_wp and norm_file.lower().startswith(norm_wp.lower() + "/"):
                return norm_file[len(norm_wp) + 1 :]
    parts = [p for p in norm_file.split("/") if p]
    return "/".join(parts[-3:]) if len(parts) > 3 else norm_file


def _is_noise_content(text: str) -> bool:
    stripped = text.strip()
    if not stripped:
        return True
    if stripped.startswith("Created At:") and ("Command output:" in stripped or stripped.endswith("\nOK")):
        return True
    if stripped.startswith("The following is a <SYSTEM_MESSAGE>"):
        return True
    return False


def read_transcript_delta(
    transcript_path: Path,
    conversation_id: str,
    cursor_store: TranscriptCursorStore | None = None,
    workspace_paths: Sequence[str] | None = None,
    last_user_input_fallback: str = "",
) -> TranscriptDelta:
    """Incrementally read new JSONL records from transcript.jsonl starting at saved byte cursor."""
    path = Path(transcript_path)
    if not path.is_file():
        delta = TranscriptDelta(conversation_id=conversation_id, new_offset=0)
        if last_user_input_fallback.strip():
            delta.user_intents.append(_clean_user_text(last_user_input_fallback))
        return delta

    file_size = path.stat().st_size
    start_offset = cursor_store.get_offset(conversation_id, file_size) if cursor_store else 0
    delta = TranscriptDelta(conversation_id=conversation_id, new_offset=start_offset)
    seen_files: set[str] = set()
    seen_cmds: set[str] = set()
    current_turn_user = ""
    current_turn_replies: list[str] = []

    with open(path, "rb") as fh:
        fh.seek(start_offset)
        while True:
            line_start = fh.tell()
            raw_line = fh.readline()
            if not raw_line:
                break

            has_newline = raw_line.endswith(b"\n")
            if len(raw_line) > MAX_LINE_BYTES:
                # Advance past huge binary/tool dump line without decoding full megabytes
                delta.lines_skipped += 1
                delta.new_offset = fh.tell()
                continue

            stripped_bytes = raw_line.strip()
            if not stripped_bytes:
                delta.new_offset = fh.tell()
                continue

            try:
                record = json.loads(stripped_bytes.decode("utf-8", errors="replace"))
            except json.JSONDecodeError:
                if not has_newline:
                    # Incomplete line currently being flushed at EOF — rewind to line_start!
                    delta.new_offset = line_start
                    break
                delta.lines_skipped += 1
                delta.new_offset = fh.tell()
                continue

            delta.new_offset = fh.tell()
            if not isinstance(record, dict):
                delta.lines_skipped += 1
                continue

            delta.events_parsed += 1
            rec_model = record.get("model") or record.get("modelName")
            if isinstance(rec_model, str) and rec_model.strip():
                delta.model_name = rec_model.strip()

            source = str(record.get("source") or "").upper()
            rec_type = str(record.get("type") or "").upper()
            role = str(record.get("role") or "").lower()
            content_raw = record.get("content") or record.get("response") or record.get("text") or ""
            content_str = content_raw if isinstance(content_raw, str) else ""

            # 1. User input extraction
            if rec_type == "USER_INPUT" or source == "USER_EXPLICIT" or role == "user":
                cleaned_u = _clean_user_text(content_str)
                if cleaned_u:
                    if current_turn_user or current_turn_replies:
                        delta.turn_pairs.append(
                            (current_turn_user, current_turn_replies[-1] if current_turn_replies else "")
                        )
                    current_turn_user = cleaned_u
                    current_turn_replies = []
                    delta.user_intents.append(cleaned_u)

            # 2. Tool call inspection (modified files & executed command summaries)
            tool_calls = record.get("tool_calls") or record.get("toolCalls") or []
            if isinstance(tool_calls, list):
                for tc in tool_calls:
                    if not isinstance(tc, dict):
                        continue
                    t_name = str(tc.get("name") or tc.get("function", {}).get("name") or "")
                    t_args = tc.get("args") or tc.get("arguments") or {}
                    if isinstance(t_args, str):
                        try:
                            t_args = json.loads(t_args)
                        except Exception:
                            t_args = {}
                    if not isinstance(t_args, dict):
                        continue

                    if t_name in FILE_MUTATION_TOOLS:
                        raw_p = (
                            t_args.get("Path")
                            or t_args.get("TargetFile")
                            or t_args.get("path")
                            or t_args.get("file_path")
                        )
                        unwrapped_p = _unwrap_maybe_json_str(raw_p)
                        if unwrapped_p:
                            short_p = _shorten_path(unwrapped_p, workspace_paths)
                            if short_p not in seen_files:
                                seen_files.add(short_p)
                                delta.modified_files.append(short_p)
                    elif t_name == "run_command":
                        summary = _unwrap_maybe_json_str(
                            t_args.get("toolSummary") or t_args.get("CommandLine")
                        )
                        if summary:
                            concise = summary.splitlines()[0][:80]
                            if concise not in seen_cmds:
                                seen_cmds.add(concise)
                                delta.commands_summary.append(concise)

            # 3. Assistant visible responses (skipping GENERIC tool outputs and SYSTEM messages)
            is_assistant = (
                rec_type in ("PLANNER_RESPONSE", "ASSISTANT_RESPONSE", "FINAL_RESPONSE")
                or role in ("assistant", "model")
            ) and rec_type != "GENERIC" and source != "SYSTEM"

            if is_assistant and content_str and not _is_noise_content(content_str):
                cleaned_reply = content_str.strip()
                delta.assistant_messages.append(cleaned_reply)
                current_turn_replies.append(cleaned_reply)

    if current_turn_user or current_turn_replies:
        delta.turn_pairs.append(
            (current_turn_user, current_turn_replies[-1] if current_turn_replies else "")
        )

    if not delta.user_intents and last_user_input_fallback.strip():
        delta.user_intents.append(_clean_user_text(last_user_input_fallback))

    if cursor_store is not None and delta.new_offset != start_offset:
        cursor_store.set_offset(conversation_id, delta.new_offset)

    return delta


def _truncate_clean(text: str, max_chars: int = 260) -> str:
    collapsed = re.sub(r"\s+", " ", text).strip()
    if len(collapsed) <= max_chars:
        return collapsed
    return collapsed[: max_chars - 1].rstrip() + "…"


def summarize_with_rules(
    delta: TranscriptDelta,
    *,
    device_name: str,
    workspace_name: str,
    model_name: str = "",
    lang: str = "en",
) -> HandoffEntry:
    """Zero-cost deterministic rule extractor keeping user intent & AI answer aligned by turn."""
    completed_pairs = [(u, a) for (u, a) in delta.turn_pairs if u and a]
    if completed_pairs:
        latest_goal = _truncate_clean(completed_pairs[-1][0], 500)
    elif delta.user_intents:
        latest_goal = _truncate_clean(delta.user_intents[-1], 500)
    else:
        latest_goal = ""

    summary_points: list[str] = []

    if len(completed_pairs) >= 2:
        # Preserve the last 3 turn pairs concisely so multi-turn context stays coherent
        for idx, (u_txt, a_txt) in enumerate(completed_pairs[-3:], start=1):
            clean_lines = [
                ln.strip("-*# ")
                for ln in a_txt.splitlines()
                if ln.strip() and not ln.strip().startswith("```") and "<!-- GOAL_" not in ln
            ]
            ans_summary = _truncate_clean(" ".join(clean_lines[:2]), 380) if clean_lines else ""
            q_short = _truncate_clean(u_txt, 120)
            label = f"[轮次 {idx}]" if lang == "zh-CN" else f"[Turn {idx}]"
            summary_points.append(f"{label} Q: {q_short} -> A: {ans_summary}")
    elif delta.assistant_messages:
        last_reply = delta.assistant_messages[-1]
        clean_lines = [
            ln.strip("-*# ")
            for ln in last_reply.splitlines()
            if ln.strip() and not ln.strip().startswith("```") and "<!-- GOAL_" not in ln
        ]
        for ln in clean_lines[:3]:
            summary_points.append(_truncate_clean(ln, 450))

    # Only fall back to internal command summaries when no visible assistant reply exists
    if not summary_points and delta.commands_summary:
        joined_cmds = "; ".join(delta.commands_summary[-4:])
        prefix = "执行步骤" if lang == "zh-CN" else "Executed"
        summary_points.append(f"{prefix} - {_truncate_clean(joined_cmds, 300)}")

    if not summary_points and delta.modified_files:
        prefix = "已更新工程文件" if lang == "zh-CN" else "Updated project files"
        summary_points.append(f"{prefix} ({len(delta.modified_files)})")

    if not summary_points:
        fallback = (
            "已完成当前会话轮次，等待下一步讨论。"
            if lang == "zh-CN"
            else "Completed current session turn; ready for follow-up."
        )
        summary_points.append(fallback)

    focus_points: list[str] = []
    if delta.assistant_messages:
        last_msg = delta.assistant_messages[-1]
        for line in last_msg.splitlines():
            s = line.strip()
            if s.endswith("?") or s.endswith("？") or "next" in s.lower() or "接下来" in s:
                focus_points.append(_truncate_clean(s.lstrip("-*0123456789. "), 200))
                if len(focus_points) >= 2:
                    break

    now_iso = utc_now_iso()
    return HandoffEntry(
        entry_id=f"{now_iso}_{delta.conversation_id[:8] or 'local'}",
        timestamp=now_iso,
        device_name=device_name,
        workspace_name=workspace_name,
        conversation_id=delta.conversation_id,
        model_name=model_name or delta.model_name or "antigravity",
        user_goal=latest_goal,
        summary_points=summary_points[:4],
        modified_files=delta.modified_files[:12],
        focus_points=focus_points[:3],
        used_llm=False,
    )


def summarize_delta(
    delta: TranscriptDelta,
    *,
    device_name: str,
    workspace_name: str,
    model_name: str = "",
    lang: str = "en",
    llm_enabled: bool = True,
    llm_model: str = "gemini-2.5-flash",
    api_key: str | None = None,
    llm_client: Any = None,
) -> HandoffEntry:
    """Summarize delta via Gemini Flash LLM if configured, gracefully degrading to rules."""
    base_entry = summarize_with_rules(
        delta,
        device_name=device_name,
        workspace_name=workspace_name,
        model_name=model_name,
        lang=lang,
    )

    resolved_key = api_key if api_key is not None else os.environ.get("GEMINI_API_KEY", "").strip()
    if not llm_enabled or (llm_client is None and not resolved_key):
        return base_entry

    try:
        if llm_client is None:
            from google import genai  # type: ignore[import-not-found]

            llm_client = genai.Client(api_key=resolved_key)

        target_lang_desc = "Simplified Chinese (简体中文)" if lang == "zh-CN" else "English"
        prompt = (
            f"Summarize this IDE coding session delta in {target_lang_desc} as strict JSON with keys "
            '`{"user_goal": str, "summary_points": [str], "focus_points": [str]}` (max 3 concise items each).\n'
            f"Workspace: {workspace_name}\n"
            f"User intents: {json.dumps(delta.user_intents[-3:], ensure_ascii=False)}\n"
            f"Modified files: {json.dumps(delta.modified_files[:15], ensure_ascii=False)}\n"
            f"Commands: {json.dumps(delta.commands_summary[-6:], ensure_ascii=False)}\n"
            f"Assistant replies: {json.dumps([m[:600] for m in delta.assistant_messages[-2:]], ensure_ascii=False)}\n"
        )
        resp = llm_client.models.generate_content(model=llm_model, contents=prompt)
        raw_text = getattr(resp, "text", "") or ""
        # Strip optional markdown code fences around JSON
        cleaned = raw_text.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.DOTALL).strip()
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            if isinstance(parsed.get("user_goal"), str) and parsed["user_goal"].strip():
                base_entry.user_goal = _truncate_clean(parsed["user_goal"], 240)
            if isinstance(parsed.get("summary_points"), list) and parsed["summary_points"]:
                base_entry.summary_points = [
                    _truncate_clean(str(x), 220) for x in parsed["summary_points"][:4] if str(x).strip()
                ]
            if isinstance(parsed.get("focus_points"), list):
                base_entry.focus_points = [
                    _truncate_clean(str(x), 200) for x in parsed["focus_points"][:3] if str(x).strip()
                ]
            base_entry.used_llm = True
    except Exception:
        # Seamless fallback to zero-cost deterministic rule summary
        pass

    return base_entry


def format_handoff_entry_markdown(entry: HandoffEntry, lang: str = "en") -> str:
    """Format a single HandoffEntry as clean Markdown for local session archiving and MCP."""
    lines = [
        f"## {entry.workspace_name} — {entry.timestamp}",
        f"- **{t('label_device', lang=lang)}**: `{entry.device_name}`",
        f"- **{t('label_model', lang=lang)}**: `{entry.model_name}`",
    ]
    if entry.user_goal:
        lines.append(f"- **{t('label_user_goal', lang=lang)}**: {entry.user_goal}")
    if entry.modified_files:
        files_str = ", ".join(f"`{f}`" for f in entry.modified_files)
        lines.append(f"- **{t('label_modified_files', lang=lang)}**: {files_str}")
    lines.append(f"\n### {t('label_summary', lang=lang)}")
    for pt in entry.summary_points:
        lines.append(f"- {pt}")
    if entry.focus_points:
        lines.append(f"\n### {t('label_focus', lang=lang)}")
        for fp in entry.focus_points:
            lines.append(f"- {fp}")
    return "\n".join(lines) + "\n"


def infer_workspace_name(workspace_paths: Sequence[str] | None) -> str:
    if workspace_paths:
        for wp in workspace_paths:
            if wp and wp.strip():
                return normalize_workspace_key(wp)
    return "Default_Workspace"
