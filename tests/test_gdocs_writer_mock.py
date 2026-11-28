"""Tests for Google Docs batchUpdate in-place overwrite sequence and rolling window."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from gemini_hub.gdocs_writer import (
    GDocsWhiteboardWriter,
    build_in_place_overwrite_requests,
    render_whiteboard_document,
    utf16_len,
)
from gemini_hub.storage import RegistryManager
from gemini_hub.summarizer import HandoffEntry


class FakeExec:
    def __init__(self, data: Any) -> None:
        self._data = data

    def execute(self) -> Any:
        return self._data


class FakeDriveForDocs:
    def __init__(self) -> None:
        self.created_docs: list[dict[str, Any]] = []
        self._counter = 0

    def files(self) -> FakeDriveForDocs:
        return self

    def list(self, q: str = "", **kwargs: Any) -> FakeExec:
        for d in self.created_docs:
            if f"name = '{d['name']}'" in q:
                return FakeExec({"files": [d]})
        return FakeExec({"files": []})

    def create(self, body: dict[str, Any], **kwargs: Any) -> FakeExec:
        self._counter += 1
        doc = {"id": f"fixed_doc_{self._counter}", "name": body["name"]}
        self.created_docs.append(doc)
        return FakeExec(doc)


class FakeDocsService:
    def __init__(self) -> None:
        self.docs_text: dict[str, str] = {}
        self.batch_calls: list[dict[str, Any]] = []

    def documents(self) -> FakeDocsService:
        return self

    def get(self, documentId: str) -> FakeExec:
        cur_text = self.docs_text.get(documentId, "\n")
        # Simulate Google Docs UTF-16 endIndex (1 + utf16_len(cur_text))
        end_idx = 1 + utf16_len(cur_text)
        return FakeExec({"documentId": documentId, "body": {"content": [{"endIndex": end_idx}]}})

    def batchUpdate(self, documentId: str, body: dict[str, Any]) -> FakeExec:
        requests = body["requests"]
        self.batch_calls.append({"documentId": documentId, "requests": requests})

        cur = self.docs_text.get(documentId, "\n")
        cur_u16 = cur.encode("utf-16-le")
        for req in requests:
            if "deleteContentRange" in req:
                r = req["deleteContentRange"]["range"]
                s_byte = (r["startIndex"] - 1) * 2
                e_byte = (r["endIndex"] - 1) * 2
                cur_u16 = cur_u16[:s_byte] + cur_u16[e_byte:]
            elif "insertText" in req:
                ins = req["insertText"]
                idx_byte = (ins["location"]["index"] - 1) * 2
                ins_u16 = ins["text"].encode("utf-16-le")
                cur_u16 = cur_u16[:idx_byte] + ins_u16 + cur_u16[idx_byte:]
            elif "updateParagraphStyle" in req:
                r = req["updateParagraphStyle"]["range"]
                assert 1 <= r["startIndex"] < r["endIndex"] <= 1 + len(cur_u16) // 2
            elif "updateTextStyle" in req:
                r = req["updateTextStyle"]["range"]
                assert 1 <= r["startIndex"] < r["endIndex"] <= 1 + len(cur_u16) // 2

        self.docs_text[documentId] = cur_u16.decode("utf-16-le")
        return FakeExec({"documentId": documentId})


def _make_entry(num: int, workspace: str = "Gemini_Hub") -> HandoffEntry:
    return HandoffEntry(
        entry_id=f"entry-{num}",
        timestamp=f"2026-11-28T10:0{num}:00Z",
        device_name=f"PC-{num}",
        workspace_name=workspace,
        conversation_id=f"conv-{num}",
        model_name="gemini-2.5-pro",
        user_goal=f"Goal #{num}",
        summary_points=[f"Completed milestone #{num}"],
        modified_files=[f"src/mod_{num}.py"],
        focus_points=[f"Review item #{num}"],
    )


def test_utf16_emoji_indexing_and_batch_update_sequence() -> None:
    # Astral emoji '🟢' takes 2 UTF-16 code units while Python len('🟢') == 1
    assert len("🟢") == 1
    assert utf16_len("🟢") == 2

    text, spans = render_whiteboard_document(
        "⚡ 刚刚 (Gemini Hub Now)",
        [_make_entry(1)],
        lang="zh-CN",
    )
    reqs = build_in_place_overwrite_requests(existing_end_index=50, new_text=text, spans=spans)
    assert "deleteContentRange" in reqs[0]
    assert reqs[0]["deleteContentRange"]["range"] == {"startIndex": 1, "endIndex": 49}
    assert "insertText" in reqs[1]
    assert reqs[1]["insertText"]["location"] == {"index": 1}
    assert any(
        r.get("updateParagraphStyle", {}).get("paragraphStyle", {}).get("namedStyleType") == "HEADING_2"
        for r in reqs
    )


def test_fixed_file_id_preserved_and_rolling_window_capped_at_3(tmp_path: Path) -> None:
    state_dir = tmp_path / "state"
    fake_drive = FakeDriveForDocs()
    fake_docs = FakeDocsService()

    writer = GDocsWhiteboardWriter(
        state_dir=state_dir,
        drive_service=fake_drive,
        docs_service=fake_docs,
        rolling_window_size=3,
        lang="zh-CN",
    )

    # Push 4 consecutive session stops across projects; File ID must NEVER change!
    first_res = writer.update_handoff(_make_entry(1, "RepoA"))
    fixed_now_id = first_res["now_doc_id"]
    assert fixed_now_id == "fixed_doc_1"

    for i in (2, 3, 4):
        res = writer.update_handoff(_make_entry(i, "Gemini_Hub"))
        assert res["now_doc_id"] == fixed_now_id

    # Only 1 Now Doc + 2 Project Docs ('RepoA' and 'Gemini_Hub') should ever be created
    assert len(fake_drive.created_docs) == 3

    # Verify rolling window keeps latest (#4) at top + #3 and #2, dropping #1!
    final_doc_text = fake_docs.docs_text[fixed_now_id]
    assert "Goal #4" in final_doc_text
    assert "Goal #3" in final_doc_text
    assert "Goal #2" in final_doc_text
    assert "Goal #1" not in final_doc_text
    assert final_doc_text.index("Goal #4") < final_doc_text.index("Goal #3") < final_doc_text.index("Goal #2")

    # Verify registry persisted fixed Now Doc ID and both project Doc IDs
    reg = RegistryManager(state_dir).load()
    assert reg.now_doc_id == fixed_now_id
    assert reg.get_project_doc_id("RepoA") is not None
    assert reg.get_project_doc_id("Gemini_Hub") is not None


def test_zero_oauth_local_drive_markdown_whiteboard_sync(tmp_path: Path) -> None:
    """When Google Drive Desktop is mounted (local_sync) without OAuth tokens,
    update_handoff still atomically maintains the fixed .md whiteboard in hub_root."""
    hub_root = tmp_path / "GeminiHub"
    writer = GDocsWhiteboardWriter(
        state_dir=hub_root / "state",
        drive_service=None,
        docs_service=None,
        rolling_window_size=3,
        lang="zh-CN",
    )
    res = writer.update_handoff(_make_entry(1, "Gemini_Hub"))
    assert res["synced_remote"] is False
    now_md = Path(res["local_now_md"])
    proj_md = Path(res["local_project_md"])
    assert now_md.is_file()
    assert now_md.name == "⚡ 刚刚 (Gemini Hub Now).md"
    assert "Goal #1" in now_md.read_text(encoding="utf-8")
    assert proj_md.is_file()
    assert proj_md.name == "📁 Gemini_Hub.md"

