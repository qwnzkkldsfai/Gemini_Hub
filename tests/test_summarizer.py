"""Unit tests for transcript.jsonl incremental byte cursor and dual-engine summarizer."""

from __future__ import annotations

import json
from pathlib import Path

from gemini_hub.summarizer import (
    TranscriptCursorStore,
    format_handoff_entry_markdown,
    infer_workspace_name,
    read_transcript_delta,
    summarize_delta,
)


class FakeLLMModels:
    def __init__(self, payload: str, should_fail: bool = False) -> None:
        self._payload = payload
        self._should_fail = should_fail

    def generate_content(self, model: str, contents: str) -> object:
        if self._should_fail:
            raise RuntimeError("Quota exceeded")

        class Resp:
            text = self._payload

        return Resp()


class FakeLLMClient:
    def __init__(self, payload: str, should_fail: bool = False) -> None:
        self.models = FakeLLMModels(payload, should_fail=should_fail)


def test_incremental_byte_cursor_and_truncated_line_recovery(tmp_path: Path) -> None:
    transcript = tmp_path / "transcript.jsonl"
    cursors = TranscriptCursorStore(tmp_path / "cursors.json")
    conv_id = "conv-12345"

    line1 = json.dumps(
        {
            "step_index": 0,
            "source": "USER_EXPLICIT",
            "type": "USER_INPUT",
            "content": "<USER_REQUEST>\nImplement Windows windowless Stop hook.\n</USER_REQUEST>\n<ADDITIONAL_METADATA>noise</ADDITIONAL_METADATA>",
        }
    )
    line2 = json.dumps(
        {
            "step_index": 1,
            "source": "MODEL",
            "type": "PLANNER_RESPONSE",
            "model": "gemini-2.5-pro",
            "content": "Implemented CREATE_NO_WINDOW support in windows.py.\nShould we also add VBScript autostart?",
            "tool_calls": [
                {
                    "name": "write_file",
                    "args": {"Path": '"C:\\\\Projects\\\\Gemini_Hub\\\\src\\\\gemini_hub\\\\platform\\\\windows.py"'},
                },
                {
                    "name": "run_command",
                    "args": {"toolSummary": '"Run Windows adapter tests"'},
                },
            ],
        }
    )
    # Append an incomplete trailing line (no newline, half-written JSON)
    incomplete = '{"step_index": 2, "source": "MODEL", "content": "half written'
    transcript.write_text(f"{line1}\n{line2}\n{incomplete}", encoding="utf-8")

    delta1 = read_transcript_delta(
        transcript,
        conv_id,
        cursor_store=cursors,
        workspace_paths=[r"C:\Projects\Gemini_Hub"],
    )
    assert delta1.events_parsed == 2
    assert delta1.user_intents == ["Implement Windows windowless Stop hook."]
    assert delta1.modified_files == ["src/gemini_hub/platform/windows.py"]
    assert delta1.commands_summary == ["Run Windows adapter tests"]
    assert delta1.model_name == "gemini-2.5-pro"

    # Now finish writing line 3 and verify cursor resumes right at line 3 without re-reading lines 1-2
    completed_line3 = (
        '{"step_index": 2, "source": "USER_EXPLICIT", "type": "USER_INPUT", '
        '"content": "Yes, add VBScript autostart!"}\n'
    )
    with open(transcript, "rb") as fh:
        prefix = fh.read(delta1.new_offset)
    transcript.write_bytes(prefix + completed_line3.encode("utf-8"))

    delta2 = read_transcript_delta(transcript, conv_id, cursor_store=cursors)
    assert delta2.events_parsed == 1
    assert delta2.user_intents == ["Yes, add VBScript autostart!"]
    assert delta2.modified_files == []


def test_dual_summarizer_mock_llm_and_offline_fallback(tmp_path: Path) -> None:
    transcript = tmp_path / "transcript.jsonl"
    transcript.write_text(
        json.dumps(
            {
                "type": "USER_INPUT",
                "content": "<USER_REQUEST>Fix Drive sync retry backoff</USER_REQUEST>",
            }
        )
        + "\n"
        + json.dumps(
            {
                "type": "PLANNER_RESPONSE",
                "content": "Added 5-attempt exponential backoff around os.replace.\nNext step: verify on macOS?",
                "tool_calls": [{"name": "edit_file", "args": {"Path": "/repo/src/storage/local_sync.py"}}],
            }
        )
        + "\n",
        encoding="utf-8",
    )
    delta = read_transcript_delta(transcript, "conv-dual", workspace_paths=["/repo"])

    # 1. Mock Gemini Flash LLM engine
    llm_json = json.dumps(
        {
            "user_goal": "增强 Windows Drive 同步锁退避机制",
            "summary_points": ["在 os.replace 外层实现最多 5 次指数退避重试", "自动清理残留 .tmp 文件"],
            "focus_points": ["确认 macOS CloudStorage 目录表现"],
        },
        ensure_ascii=False,
    )
    entry_llm = summarize_delta(
        delta,
        device_name="Main-PC",
        workspace_name=infer_workspace_name(["/repo"]),
        lang="zh-CN",
        llm_enabled=True,
        llm_client=FakeLLMClient(f"```json\n{llm_json}\n```"),
    )
    assert entry_llm.used_llm is True
    assert entry_llm.user_goal == "增强 Windows Drive 同步锁退避机制"
    assert len(entry_llm.summary_points) == 2
    assert entry_llm.modified_files == ["src/storage/local_sync.py"]

    # 2. Offline / Quota failure automatic fallback to deterministic rules
    entry_offline = summarize_delta(
        delta,
        device_name="Main-PC",
        workspace_name="repo",
        lang="en",
        llm_enabled=True,
        llm_client=FakeLLMClient("", should_fail=True),
    )
    assert entry_offline.used_llm is False
    assert entry_offline.user_goal == "Fix Drive sync retry backoff"
    assert any("5-attempt exponential backoff" in s for s in entry_offline.summary_points)
    assert any("macOS?" in f for f in entry_offline.focus_points)

    md = format_handoff_entry_markdown(entry_offline, lang="en")
    assert "`src/storage/local_sync.py`" in md


def test_oversized_binary_line_and_corrupt_jsonl_line_skipped_gracefully(tmp_path: Path) -> None:
    transcript = tmp_path / "huge_transcript.jsonl"
    valid_first = json.dumps({"type": "USER_INPUT", "content": "Start audit"})
    corrupt_mid = "{not valid json at all}"
    oversized_dump = json.dumps({"type": "GENERIC", "content": "A" * (600 * 1024)})
    valid_last = json.dumps({"type": "PLANNER_RESPONSE", "content": "Audit finished cleanly."})

    transcript.write_text(
        f"{valid_first}\n{corrupt_mid}\n{oversized_dump}\n{valid_last}\n",
        encoding="utf-8",
    )
    delta = read_transcript_delta(transcript, "conv-huge")
    assert delta.events_parsed == 2
    assert delta.lines_skipped == 2
    assert delta.user_intents == ["Start audit"]
    assert delta.assistant_messages == ["Audit finished cleanly."]

