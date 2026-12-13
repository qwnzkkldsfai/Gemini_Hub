"""End-to-end tests for v0.2.0 zero-daemon on-demand 4-tool MCP core."""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from gemini_hub.config import HubConfig
from gemini_hub.gdocs_writer import GDOC_MIME, utf16_len
from gemini_hub.mcp_server import GeminiHubMCPHandler
from gemini_hub.storage.drive_api_sync import FOLDER_MIME

REPO_ROOT = Path(__file__).resolve().parents[1]


class _MockExec:
    def __init__(self, payload: Any) -> None:
        self._payload = payload

    def execute(self) -> Any:
        return self._payload


class SharedMockDocsService:
    """In-memory Google Docs v1 service shared across isolated client directories."""

    def __init__(self) -> None:
        self.docs_text: dict[str, str] = {}
        self.docs_titles: dict[str, str] = {}

    def register_doc(self, doc_id: str, title: str, initial_text: str = "\n") -> None:
        self.docs_titles[doc_id] = title
        self.docs_text.setdefault(doc_id, initial_text if initial_text.endswith("\n") else initial_text + "\n")

    def documents(self) -> SharedMockDocsService:
        return self

    def get(self, documentId: str) -> _MockExec:
        if documentId not in self.docs_text and documentId not in self.docs_titles:
            raise FileNotFoundError(f"404 Google Doc not found: {documentId}")
        cur_text = self.docs_text.get(documentId, "\n")
        end_idx = 1 + utf16_len(cur_text)
        return _MockExec(
            {
                "documentId": documentId,
                "title": self.docs_titles.get(documentId, documentId),
                "body": {
                    "content": [
                        {
                            "startIndex": 1,
                            "endIndex": end_idx,
                            "paragraph": {
                                "elements": [
                                    {
                                        "startIndex": 1,
                                        "endIndex": end_idx,
                                        "textRun": {"content": cur_text},
                                    }
                                ]
                            },
                        }
                    ]
                },
            }
        )

    def batchUpdate(self, documentId: str, body: dict[str, Any]) -> _MockExec:
        cur = self.docs_text.get(documentId, "\n")
        cur_u16 = cur.encode("utf-16-le")
        for req in body.get("requests", []):
            if "deleteContentRange" in req:
                rng = req["deleteContentRange"]["range"]
                s_byte = (rng["startIndex"] - 1) * 2
                e_byte = (rng["endIndex"] - 1) * 2
                cur_u16 = cur_u16[:s_byte] + cur_u16[e_byte:]
            elif "insertText" in req:
                ins = req["insertText"]
                idx_byte = (ins["location"]["index"] - 1) * 2
                cur_u16 = cur_u16[:idx_byte] + ins["text"].encode("utf-16-le") + cur_u16[idx_byte:]
        self.docs_text[documentId] = cur_u16.decode("utf-16-le")
        return _MockExec({"documentId": documentId})


class SharedMockDriveFiles:
    def __init__(self, docs_svc: SharedMockDocsService) -> None:
        self._docs = docs_svc
        self.store: dict[str, dict[str, Any]] = {}
        self.changes_log: list[dict[str, Any]] = []
        self._seq = 0

    def _next_id(self) -> str:
        self._seq += 1
        return f"cloud_id_{self._seq:03d}"

    def _read_media(self, media_body: Any) -> bytes:
        if media_body is None:
            return b""
        if hasattr(media_body, "_fd"):
            media_body._fd.seek(0)
            return media_body._fd.read()
        if isinstance(media_body, bytes):
            return media_body
        return str(media_body).encode("utf-8")

    def list(self, q: str = "", **kwargs: Any) -> _MockExec:
        matched: list[dict[str, Any]] = []
        for fid, item in self.store.items():
            if "trashed = false" in q and item.get("trashed"):
                continue
            if f"mimeType = '{FOLDER_MIME}'" in q and item["mimeType"] != FOLDER_MIME:
                continue
            if f"mimeType = '{GDOC_MIME}'" in q and item["mimeType"] != GDOC_MIME:
                continue
            if "name = '" in q:
                # Extract name = '...' literal (unescaping \')
                name_ok = False
                for part in q.split(" and "):
                    part_s = part.strip()
                    if part_s.startswith("name = '") and part_s.endswith("'"):
                        expected = part_s[len("name = '") : -1].replace("\\'", "'")
                        name_ok = item["name"] == expected
                if not name_ok:
                    continue
            parent_ok = True
            for part in q.split(" and "):
                if " in parents" in part:
                    pid = part.strip().split("'")[1]
                    if pid not in item.get("parents", []):
                        parent_ok = False
            if parent_ok:
                matched.append(
                    {
                        "id": fid,
                        "name": item["name"],
                        "mimeType": item["mimeType"],
                        "modifiedTime": item["modifiedTime"],
                        "parents": list(item.get("parents", [])),
                        "webViewLink": item.get("webViewLink", ""),
                    }
                )
        return _MockExec({"files": matched})

    def get(self, fileId: str, **kwargs: Any) -> _MockExec:
        if fileId not in self.store or self.store[fileId].get("trashed"):
            raise FileNotFoundError(f"404 Drive file not found: {fileId}")
        item = self.store[fileId]
        return _MockExec(
            {
                "id": fileId,
                "name": item["name"],
                "mimeType": item["mimeType"],
                "modifiedTime": item["modifiedTime"],
                "webViewLink": item.get("webViewLink", ""),
            }
        )

    def create(self, body: dict[str, Any], media_body: Any = None, **kwargs: Any) -> _MockExec:
        fid = self._next_id()
        mime = body.get("mimeType", "application/octet-stream")
        raw = self._read_media(media_body)
        mod_ts = f"2026-12-10T12:00:{self._seq:02d}Z"
        web_link = f"https://docs.google.com/document/d/{fid}/edit" if mime == GDOC_MIME else ""
        entry = {
            "id": fid,
            "name": body["name"],
            "mimeType": mime,
            "parents": list(body.get("parents", [])),
            "trashed": False,
            "bytes": raw,
            "modifiedTime": mod_ts,
            "webViewLink": web_link,
        }
        self.store[fid] = entry
        if mime == GDOC_MIME:
            initial = raw.decode("utf-8", errors="replace") if raw else "\n"
            self._docs.register_doc(fid, body["name"], initial_text=initial)
        self.changes_log.append({"fileId": fid, "removed": False, "file": entry})
        return _MockExec({"id": fid})

    def update(
        self,
        fileId: str,
        body: dict[str, Any] | None = None,
        media_body: Any = None,
        addParents: str | None = None,
        removeParents: str | None = None,
        **kwargs: Any,
    ) -> _MockExec:
        entry = self.store[fileId]
        if body and "trashed" in body:
            entry["trashed"] = bool(body["trashed"])
        if removeParents and removeParents in entry["parents"]:
            entry["parents"].remove(removeParents)
        if addParents and addParents not in entry["parents"]:
            entry["parents"].append(addParents)
        if media_body is not None:
            entry["bytes"] = self._read_media(media_body)
        self._seq += 1
        entry["modifiedTime"] = f"2026-12-10T12:00:{self._seq:02d}Z"
        self.changes_log.append({"fileId": fileId, "removed": entry["trashed"], "file": entry})
        return _MockExec({"id": fileId, "parents": list(entry["parents"])})

    def get_media(self, fileId: str) -> _MockExec:
        if fileId not in self.store:
            raise FileNotFoundError(f"404 media not found: {fileId}")
        return _MockExec(self.store[fileId]["bytes"])

    def export(self, fileId: str, mimeType: str = "text/plain") -> _MockExec:
        if fileId not in self.store or self.store[fileId]["mimeType"] != GDOC_MIME:
            raise FileNotFoundError(f"Cannot export non-Doc: {fileId}")
        return _MockExec(self._docs.docs_text.get(fileId, "").encode("utf-8"))


class SharedMockDriveChanges:
    def __init__(self, files_res: SharedMockDriveFiles) -> None:
        self._files = files_res

    def getStartPageToken(self) -> _MockExec:
        return _MockExec({"startPageToken": str(len(self._files.changes_log))})

    def list(self, pageToken: str, **kwargs: Any) -> _MockExec:
        idx = int(pageToken)
        return _MockExec(
            {
                "changes": self._files.changes_log[idx:],
                "newStartPageToken": str(len(self._files.changes_log)),
            }
        )


class SharedMockDriveService:
    def __init__(self, docs_svc: SharedMockDocsService) -> None:
        self._files = SharedMockDriveFiles(docs_svc)
        self._changes = SharedMockDriveChanges(self._files)

    def files(self) -> SharedMockDriveFiles:
        return self._files

    def changes(self) -> SharedMockDriveChanges:
        return self._changes


def _run_mcp_subprocess(env: dict[str, str], requests: list[dict[str, Any]]) -> list[dict[str, Any]]:
    raw_in = ("\n".join(json.dumps(r, ensure_ascii=False) for r in requests) + "\n").encode("utf-8")
    proc = subprocess.run(
        [sys.executable, "-m", "gemini_hub", "mcp"],
        cwd=str(REPO_ROOT),
        env=env,
        input=raw_in,
        capture_output=True,
        timeout=15,
    )
    assert proc.returncode == 0, proc.stderr.decode("utf-8", errors="replace")
    assert proc.stderr == b""
    out_text = proc.stdout.decode("utf-8")
    return [json.loads(line) for line in out_text.splitlines() if line.strip()]


def test_subprocess_4_tools_roundtrip_cjk_emoji_and_gdoc_shortcut(tmp_path: Path) -> None:
    """Real `python -m gemini_hub mcp` subprocess roundtrip across two isolated client configs."""
    shared_drive = tmp_path / "shared_google_drive" / "GeminiHub"
    pc1_cfg_dir = tmp_path / "pc1_cfg"
    pc1_cache_dir = tmp_path / "pc1_cache"
    pc2_cfg_dir = tmp_path / "pc2_cfg"
    pc2_cache_dir = tmp_path / "pc2_cache"

    for c_dir, dev in ((pc1_cfg_dir, "Desktop-Win11"), (pc2_cfg_dir, "Laptop-Mac")):
        HubConfig(
            language="zh-CN",
            storage_mode="local_sync",
            hub_dir=str(shared_drive),
            device_name=dev,
        ).save(config_dir=c_dir)

    src_dir = str(REPO_ROOT / "src")
    base_env = os.environ.copy()
    existing_pp = base_env.get("PYTHONPATH", "")
    base_env["PYTHONPATH"] = f"{src_dir}{os.pathsep}{existing_pp}" if existing_pp else src_dir
    base_env.pop("PYTHONIOENCODING", None)
    base_env.pop("PYTHONUTF8", None)

    env_pc1 = {
        **base_env,
        "GEMINI_HUB_CONFIG_DIR": str(pc1_cfg_dir),
        "GEMINI_HUB_CACHE_DIR": str(pc1_cache_dir),
    }
    env_pc2 = {
        **base_env,
        "GEMINI_HUB_CONFIG_DIR": str(pc2_cfg_dir),
        "GEMINI_HUB_CACHE_DIR": str(pc2_cache_dir),
    }

    # Seed exported files in synced Drive folder: plain .txt, .md, and a .gdoc JSON shortcut
    shared_drive.mkdir(parents=True, exist_ok=True)
    (shared_drive / "手机灵感.txt").write_text("地铁上从 Gemini App 导出的架构笔记 ⚡", encoding="utf-8")
    raw_gdoc_json = json.dumps(
        {
            "doc_id": "1GeminiExportedDocId_XYZ987",
            "url": "https://docs.google.com/open?id=1GeminiExportedDocId_XYZ987",
            "email": "user@example.com",
        }
    )
    (shared_drive / "Gemini 方案评审.gdoc").write_text(raw_gdoc_json, encoding="utf-8")

    # PC1 pushes inbox handoff + updates Now whiteboard via real subprocess
    pc1_resps = _run_mcp_subprocess(
        env_pc1,
        [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "save_handoff",
                    "arguments": {
                        "summary": "请把 MCP 精简成零后台四工具 ⚡",
                        "workspace": "Gemini_Hub",
                        "target": "inbox",
                    },
                },
            },
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "save_handoff",
                    "arguments": {
                        "summary": "已完成双通道按需同步核心 ⚡",
                        "workspace": "Gemini_Hub",
                        "user_goal": "零后台重构 v0.2.0",
                        "target": "whiteboard",
                    },
                },
            },
        ],
    )
    assert len(pc1_resps) == 4
    listed_tools = {t["name"] for t in pc1_resps[1]["result"]["tools"]}
    assert listed_tools == {
        "save_handoff",
        "get_now_context",
        "list_inbox",
        "pull_gemini_doc",
        "pull_clipboard",
        "list_sessions",
        "sync_session",
        "read_session",
    }
    assert pc1_resps[2]["result"]["isError"] is False
    assert pc1_resps[3]["result"]["isError"] is False

    # Simulate fresh local_sync peer where windows/*.json was deleted so get_now_context reads .md whiteboard
    for wf in (shared_drive / "state" / "windows").glob("*.json"):
        wf.unlink()

    # PC2 reads whiteboard, consumes inbox, lists exported docs, reads .txt, and inspects .gdoc
    pc2_resps = _run_mcp_subprocess(
        env_pc2,
        [
            {
                "jsonrpc": "2.0",
                "id": 10,
                "method": "tools/call",
                "params": {"name": "get_now_context", "arguments": {}},
            },
            {
                "jsonrpc": "2.0",
                "id": 11,
                "method": "tools/call",
                "params": {"name": "list_inbox", "arguments": {"consume": True}},
            },
            {
                "jsonrpc": "2.0",
                "id": 12,
                "method": "tools/call",
                "params": {"name": "pull_gemini_doc", "arguments": {"limit": 5}},
            },
            {
                "jsonrpc": "2.0",
                "id": 13,
                "method": "tools/call",
                "params": {"name": "pull_gemini_doc", "arguments": {"doc_url_or_id": "手机灵感.txt"}},
            },
            {
                "jsonrpc": "2.0",
                "id": 14,
                "method": "tools/call",
                "params": {
                    "name": "pull_gemini_doc",
                    "arguments": {"doc_url_or_id": "Gemini 方案评审.gdoc"},
                },
            },
        ],
    )
    assert len(pc2_resps) == 5

    now_ctx = json.loads(pc2_resps[0]["result"]["content"][0]["text"])
    assert len(now_ctx["entries"]) == 1
    assert "已完成双通道按需同步核心 ⚡" in now_ctx["entries"][0]["summary_points"]
    assert now_ctx["entries"][0]["user_goal"] == "零后台重构 v0.2.0"

    inbox_res = json.loads(pc2_resps[1]["result"]["content"][0]["text"])
    assert inbox_res["count"] == 1
    assert inbox_res["consumed"] is True
    assert inbox_res["notes"][0]["content"] == "请把 MCP 精简成零后台四工具 ⚡"

    doc_list = json.loads(pc2_resps[2]["result"]["content"][0]["text"])
    assert doc_list["mode"] == "list"
    assert doc_list["count"] >= 2

    txt_doc = json.loads(pc2_resps[3]["result"]["content"][0]["text"])
    assert txt_doc["requires_login"] is False
    assert txt_doc["content"] == "地铁上从 Gemini App 导出的架构笔记 ⚡"

    gdoc_res = json.loads(pc2_resps[4]["result"]["content"][0]["text"])
    assert gdoc_res["doc_id"] == "1GeminiExportedDocId_XYZ987"
    assert gdoc_res["requires_login"] is True
    assert "gemini-hub login" in gdoc_res["hint"]
    assert gdoc_res["content"] == ""
    assert raw_gdoc_json not in json.dumps(gdoc_res, ensure_ascii=False)
    assert "user@example.com" not in json.dumps(gdoc_res, ensure_ascii=False)


def test_two_isolated_dirs_pure_api_oauth_4_tools_sync(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Two completely isolated pure_api directories with token.json sharing Mock Drive/Docs."""
    mock_docs = SharedMockDocsService()
    mock_drive = SharedMockDriveService(mock_docs)

    monkeypatch.setattr(
        "gemini_hub.mcp_server.build_google_services",
        lambda cfg, interactive=False: (mock_drive, mock_docs),
    )

    def _make_isolated_peer(name: str) -> tuple[HubConfig, Path]:
        cfg_dir = tmp_path / f"{name}_config"
        cache_dir = tmp_path / f"{name}_cache"
        cfg_dir.mkdir(parents=True, exist_ok=True)
        (cfg_dir / "token.json").write_text('{"token": "fake-oauth-token"}', encoding="utf-8")
        cfg = HubConfig(
            language="zh-CN",
            storage_mode="pure_api",
            device_name=name,
        )
        cfg.save(config_dir=cfg_dir)
        return cfg, cache_dir

    cfg_a, cache_a = _make_isolated_peer("Workstation-A")
    cfg_b, cache_b = _make_isolated_peer("Laptop-B")

    # 1. Peer A pushes both an inbox note and a whiteboard update directly to cloud
    monkeypatch.setenv("GEMINI_HUB_CONFIG_DIR", str(tmp_path / "Workstation-A_config"))
    monkeypatch.setenv("GEMINI_HUB_CACHE_DIR", str(cache_a))
    handler_a = GeminiHubMCPHandler(config=cfg_a)

    res_inbox_a = handler_a.call_tool(
        "save_handoff",
        {
            "summary": "来自 A 端的云端待办：检查 OAuth 按需同步 ⚡",
            "workspace": "Gemini_Hub",
            "target": "inbox",
        },
    )
    assert res_inbox_a["synced_remote"] is True

    res_wb_a = handler_a.call_tool(
        "save_handoff",
        {
            "summary": "A 端已打通零后台白板写入 ⚡\n支持跨机器按需拉取",
            "workspace": "Gemini_Hub",
            "user_goal": "验证跨端无空读",
            "target": "whiteboard",
        },
    )
    assert res_wb_a["synced_remote"] is True
    fixed_now_id = res_wb_a["now_doc_id"]
    assert fixed_now_id

    # Simulate mobile user also dropping a plain `.txt` into remote GeminiHub/inbox/ and exporting a Gemini Doc
    reg_a = json.loads((cache_a / "mirror" / "state" / "registry.json").read_text(encoding="utf-8"))
    inbox_folder_id = reg_a["inbox_folder_id"]
    mock_drive.files().create(
        body={"name": "mobile_share.txt", "mimeType": "text/plain", "parents": [inbox_folder_id]},
        media_body="手机端直接分享到 Drive 的纯文本 ⚡".encode(),
    )
    exported_doc = mock_drive.files().create(
        body={"name": "Gemini 深度调研导出", "mimeType": GDOC_MIME},
        media_body="这是从 Gemini 网页端一键导出的完整设计正文 ⚡".encode(),
    ).execute()
    exported_doc_id = exported_doc["id"]

    # 2. Switch environment completely to isolated Peer B (empty local cache/mirror!)
    monkeypatch.setenv("GEMINI_HUB_CONFIG_DIR", str(tmp_path / "Laptop-B_config"))
    monkeypatch.setenv("GEMINI_HUB_CACHE_DIR", str(cache_b))
    handler_b = GeminiHubMCPHandler(config=cfg_b)
    assert not (cache_b / "mirror" / "state" / "windows").exists()

    # Peer B `get_now_context`: local window is empty -> MUST pull remote whiteboard!
    ctx_b = handler_b.call_tool("get_now_context", {})
    assert ctx_b["now_doc_url"] == f"https://docs.google.com/document/d/{fixed_now_id}/edit"
    assert ctx_b["now_doc_title"] == "⚡ 刚刚 (Gemini Hub Now)"
    assert len(ctx_b["entries"]) == 1
    assert ctx_b["entries"][0]["user_goal"] == "验证跨端无空读"
    assert "A 端已打通零后台白板写入 ⚡" in ctx_b["entries"][0]["summary_points"]

    # Project-filtered `get_now_context` on empty local cache also pulls remote project Doc
    proj_ctx_b = handler_b.call_tool("get_now_context", {"workspace": "Gemini_Hub"})
    assert len(proj_ctx_b["entries"]) == 1
    assert "支持跨机器按需拉取" in proj_ctx_b["entries"][0]["summary_points"]

    # Peer B `list_inbox`: MUST call sync_from_remote() and receive BOTH .md and .txt notes!
    inbox_b = handler_b.call_tool("list_inbox", {"consume": True})
    assert inbox_b["count"] == 2
    contents = [n["content"] for n in inbox_b["notes"]]
    assert any("来自 A 端的云端待办：检查 OAuth 按需同步 ⚡" in c for c in contents)
    assert any("手机端直接分享到 Drive 的纯文本 ⚡" in c for c in contents)

    # Peer A subsequently calling `list_inbox` sees 0 unread notes because Peer B consumed & archived remotely
    monkeypatch.setenv("GEMINI_HUB_CONFIG_DIR", str(tmp_path / "Workstation-A_config"))
    monkeypatch.setenv("GEMINI_HUB_CACHE_DIR", str(cache_a))
    assert handler_a.call_tool("list_inbox", {"consume": False})["count"] == 0

    # Peer B `pull_gemini_doc`: list recent cloud docs & pull exported Gemini Doc by URL
    monkeypatch.setenv("GEMINI_HUB_CONFIG_DIR", str(tmp_path / "Laptop-B_config"))
    monkeypatch.setenv("GEMINI_HUB_CACHE_DIR", str(cache_b))
    listed_b = handler_b.call_tool("pull_gemini_doc", {"limit": 3})
    assert listed_b["mode"] == "list"
    assert listed_b["source"] == "google_api"
    assert 1 <= listed_b["count"] <= 3
    assert any(d["title"] == "Gemini 深度调研导出" for d in listed_b["documents"])

    pulled_b = handler_b.call_tool(
        "pull_gemini_doc",
        {"doc_url_or_id": f"https://docs.google.com/document/d/{exported_doc_id}/edit?usp=sharing"},
    )
    assert pulled_b["doc_id"] == exported_doc_id
    assert pulled_b["requires_login"] is False
    assert "这是从 Gemini 网页端一键导出的完整设计正文 ⚡" in pulled_b["content"]


def test_mcp_jsonrpc_protocol_methods_and_error_handling(isolated_hub_env: dict[str, Path]) -> None:
    cfg = HubConfig(language="en", storage_mode="local_sync", hub_dir=str(isolated_hub_env["hub_dir"]))
    cfg.save()
    mcp = GeminiHubMCPHandler(config=cfg)

    assert mcp.handle_jsonrpc({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    ping_resp = mcp.handle_jsonrpc({"jsonrpc": "2.0", "id": 99, "method": "ping"})
    assert ping_resp == {"jsonrpc": "2.0", "id": 99, "result": {}}

    unknown_method = mcp.handle_jsonrpc({"jsonrpc": "2.0", "id": 100, "method": "resources/list"})
    assert unknown_method is not None and unknown_method["error"]["code"] == -32601

    err_tool = mcp.handle_jsonrpc(
        {
            "jsonrpc": "2.0",
            "id": 101,
            "method": "tools/call",
            "params": {"name": "save_handoff", "arguments": {"summary": "   "}},
        }
    )
    assert err_tool is not None and err_tool["result"]["isError"] is True

    with pytest.raises(ValueError, match="Unknown MCP tool"):
        mcp.call_tool("non_existent_tool", {})


def test_pull_gemini_doc_url_variants_and_gdoc_resource_id_formats(
    isolated_hub_env: dict[str, Path],
) -> None:
    from gemini_hub.mcp_server import extract_drive_id_from_url, parse_gdoc_shortcut

    assert (
        extract_drive_id_from_url("https://docs.google.com/document/u/0/d/Doc_123-abc/mobilebasic")
        == "Doc_123-abc"
    )
    assert (
        extract_drive_id_from_url("https://drive.google.com/open?id=DriveFile_999&usp=drive_fs")
        == "DriveFile_999"
    )
    assert parse_gdoc_shortcut('{"resource_id": "document:ResId_456"}') == "ResId_456"
    assert (
        parse_gdoc_shortcut('{"url": "https://docs.google.com/document/d/UrlOnly_789/edit"}')
        == "UrlOnly_789"
    )

    hub_dir = isolated_hub_env["hub_dir"]
    cfg = HubConfig(language="en", storage_mode="local_sync", hub_dir=str(hub_dir))
    cfg.save()
    mcp = GeminiHubMCPHandler(config=cfg)

    # Without token.json, passing a Google Docs URL still extracts doc_id and prompts `gemini-hub login`
    res = mcp.call_tool(
        "pull_gemini_doc",
        {"doc_url_or_id": "https://docs.google.com/document/d/CloudDoc_NoToken/edit"},
    )
    assert res["doc_id"] == "CloudDoc_NoToken"
    assert res["requires_login"] is True
    assert res["content"] == ""
    assert "gemini-hub login" in res["hint"]


def test_whiteboard_render_and_parse_roundtrip_en_and_zh() -> None:
    from gemini_hub.gdocs_writer import (
        HandoffEntry,
        parse_whiteboard_document,
        render_whiteboard_document,
    )

    sample = HandoffEntry(
        entry_id="e1",
        timestamp="2026-12-10T10:00:00Z",
        device_name="Dev-PC",
        workspace_name="Gemini_Hub",
        conversation_id="c1",
        model_name="gemini-2.5-pro",
        user_goal="Ship v0.2.0 ⚡",
        summary_points=["Implemented 4 MCP tools", "Removed background processes"],
        modified_files=["src/gemini_hub/mcp_server.py"],
        focus_points=["Verify real Google account sync"],
    )
    for lang, title in (("en", "⚡ Gemini Hub - Now"), ("zh-CN", "⚡ 刚刚 (Gemini Hub Now)")):
        rendered, _ = render_whiteboard_document(title, [sample], lang=lang)
        parsed = parse_whiteboard_document(rendered)
        assert len(parsed) == 1
        assert parsed[0].workspace_name == "Gemini_Hub"
        assert parsed[0].device_name == "Dev-PC"
        assert parsed[0].model_name == "gemini-2.5-pro"
        assert parsed[0].user_goal == "Ship v0.2.0 ⚡"
        assert parsed[0].modified_files == ["src/gemini_hub/mcp_server.py"]
        assert parsed[0].summary_points == ["Implemented 4 MCP tools", "Removed background processes"]
        assert parsed[0].focus_points == ["Verify real Google account sync"]


class SharedMockTasksService:
    """In-memory Google Tasks v1 service verifying `[Hub]` mailbox isolation and auto-cleanup."""

    def __init__(self) -> None:
        self.lists: dict[str, dict[str, Any]] = {
            "default_list": {"id": "default_list", "title": "我的任务"},
            "hub_list": {"id": "hub_list", "title": "Gemini Hub"},
        }
        self.tasks_by_list: dict[str, dict[str, dict[str, Any]]] = {
            "default_list": {},
            "hub_list": {},
        }
        self._seq = 0

    def add_task(
        self,
        list_id: str,
        title: str,
        notes: str = "",
        updated: str = "2026-12-10T12:30:00Z",
        status: str = "needsAction",
    ) -> str:
        self._seq += 1
        tid = f"task_{self._seq:03d}"
        self.tasks_by_list.setdefault(list_id, {})[tid] = {
            "id": tid,
            "title": title,
            "notes": notes,
            "updated": updated,
            "status": status,
        }
        return tid

    def tasklists(self) -> Any:
        outer = self

        class _TL:
            def list(self, **kwargs: Any) -> _MockExec:
                return _MockExec({"items": list(outer.lists.values())})

        return _TL()

    def tasks(self) -> Any:
        outer = self

        class _T:
            def list(self, tasklist: str, showCompleted: bool = False, **kwargs: Any) -> _MockExec:
                items = [
                    dict(t)
                    for t in outer.tasks_by_list.get(tasklist, {}).values()
                    if showCompleted or t.get("status") != "completed"
                ]
                return _MockExec({"items": items})

            def delete(self, tasklist: str, task: str) -> _MockExec:
                outer.tasks_by_list.get(tasklist, {}).pop(task, None)
                return _MockExec({})

            def patch(self, tasklist: str, task: str, body: dict[str, Any]) -> _MockExec:
                if task in outer.tasks_by_list.get(tasklist, {}):
                    outer.tasks_by_list[tasklist][task].update(body)
                return _MockExec(outer.tasks_by_list.get(tasklist, {}).get(task, {}))

        return _T()


def test_google_tasks_mailbox_isolates_personal_todos_and_reassembles_multipart(
    isolated_hub_env: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hub_dir = isolated_hub_env["hub_dir"]
    cfg = HubConfig(language="zh-CN", storage_mode="local_sync", hub_dir=str(hub_dir))
    cfg.save()
    cfg.token_path.write_text(
        json.dumps(
            {
                "token": "fake",
                "scopes": [
                    "https://www.googleapis.com/auth/drive.file",
                    "https://www.googleapis.com/auth/documents",
                    "https://www.googleapis.com/auth/tasks",
                ],
            }
        ),
        encoding="utf-8",
    )

    mock_tasks = SharedMockTasksService()
    # 1. Personal to-do tasks (including words starting with "Hub" like "HubSpot") MUST NEVER be returned or deleted
    personal_id = mock_tasks.add_task("default_list", "买牛奶和鸡蛋", "下班顺路去超市", "2026-12-10T09:00:00Z")
    hubspot_id = mock_tasks.add_task("default_list", "HubSpot renewal review", "Personal sales task", "2026-12-10T09:05:00Z")
    # 2. Targeted to another workspace -> must stay untouched when filtering for Gemini_Hub
    other_ws_id = mock_tasks.add_task(
        "default_list",
        "[Hub] [OtherProject] 另一个仓库的改造项",
        "不要被 Gemini_Hub 消费",
        "2026-12-10T10:00:00Z",
    )
    # 3. Multi-part [Hub 2/2] created slightly out-of-order in same minute as [Hub 1/2]
    part2_id = mock_tasks.add_task(
        "default_list",
        "[Hub 2/2] 跨四端回传方案",
        "下半部分：消费后自动删掉云端任务并本地归档。",
        "2026-12-10T11:15:09Z",
    )
    part1_id = mock_tasks.add_task(
        "default_list",
        "[Hub 1/2] 跨四端回传方案",
        "上半部分：语音对手机说『发到 Hub』写入 @Google Tasks。",
        "2026-12-10T11:15:10Z",
    )
    # 4. Natural unbracketed "Hub：..." prefix produced by Saved-Info-safe phrasing
    plain_hub_id = mock_tasks.add_task(
        "default_list",
        "Hub：无方括号自然前缀方案",
        "兼容 Gemini Saved Info 安全措辞生成的 Hub 开头待办",
        "2026-12-10T11:18:00Z",
    )
    # 5. Unprefixed task inside dedicated "Gemini Hub" task list
    ded_id = mock_tasks.add_task(
        "hub_list",
        "侧边栏补充想法 ⚡",
        "专用 Gemini Hub 列表里的任务无需前缀也能识别",
        "2026-12-10T11:20:00Z",
    )

    monkeypatch.setattr("gemini_hub.mcp_server.build_google_services", lambda c, interactive=False: (None, None))
    monkeypatch.setattr("gemini_hub.mcp_server.build_tasks_service", lambda c: mock_tasks)

    mcp = GeminiHubMCPHandler(config=cfg)

    # Peek (consume=False) returns 4 matching tasks in exact 1/2 -> 2/2 -> plain Hub -> dedicated order without deleting
    peek = mcp.call_tool("list_inbox", {"consume": False, "workspace": "Gemini_Hub"})
    assert peek["count"] == 4
    assert peek["tasks_oauth"] is True
    assert "上半部分" in peek["notes"][0]["content"]
    assert "(1/2)" in peek["notes"][0]["content"]
    assert "下半部分" in peek["notes"][1]["content"]
    assert "(2/2)" in peek["notes"][1]["content"]
    assert "无方括号自然前缀方案" in peek["notes"][2]["content"]
    assert "专用 Gemini Hub 列表" in peek["notes"][3]["content"]
    assert part1_id in mock_tasks.tasks_by_list["default_list"]

    # Consume (consume=True) archives locally to archive/inbox/gtask_*.md and deletes ONLY matched Hub tasks
    consumed = mcp.call_tool("list_inbox", {"consume": True, "workspace": "Gemini_Hub"})
    assert consumed["count"] == 4
    assert part1_id not in mock_tasks.tasks_by_list["default_list"]
    assert part2_id not in mock_tasks.tasks_by_list["default_list"]
    assert plain_hub_id not in mock_tasks.tasks_by_list["default_list"]
    assert ded_id not in mock_tasks.tasks_by_list["hub_list"]

    # Personal tasks & other-workspace task remain 100% untouched!
    assert personal_id in mock_tasks.tasks_by_list["default_list"]
    assert hubspot_id in mock_tasks.tasks_by_list["default_list"]
    assert other_ws_id in mock_tasks.tasks_by_list["default_list"]
    archived_files = list((hub_dir / "archive" / "inbox").glob("gtask_*.md"))
    assert len(archived_files) == 4


def test_legacy_2_scope_token_degrades_gracefully_and_interactive_login_upgrades_scopes(
    isolated_hub_env: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from gemini_hub.gdocs_writer import (
        GOOGLE_OAUTH_SCOPES,
        TASKS_OAUTH_SCOPE,
        has_tasks_oauth_scope,
    )

    assert TASKS_OAUTH_SCOPE in GOOGLE_OAUTH_SCOPES
    cfg = HubConfig(language="zh-CN", storage_mode="local_sync", hub_dir=str(isolated_hub_env["hub_dir"]))
    cfg.save()
    cfg.token_path.write_text(
        json.dumps(
            {
                "token": "legacy_2_scope",
                "scopes": [
                    "https://www.googleapis.com/auth/drive.file",
                    "https://www.googleapis.com/auth/documents",
                ],
            }
        ),
        encoding="utf-8",
    )
    assert has_tasks_oauth_scope(cfg) is False

    monkeypatch.setattr("gemini_hub.mcp_server.build_google_services", lambda c, interactive=False: (None, None))
    mcp = GeminiHubMCPHandler(config=cfg)
    inbox_res = mcp.call_tool("list_inbox", {"consume": False})
    assert inbox_res["tasks_oauth"] is False
    assert "gemini-hub login" in inbox_res["hint"]


def test_pull_clipboard_direct_read_truncation_and_optional_inbox_save(
    isolated_hub_env: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = HubConfig(language="zh-CN", storage_mode="local_sync", hub_dir=str(isolated_hub_env["hub_dir"]))
    cfg.save()
    mcp = GeminiHubMCPHandler(config=cfg)

    # 1. Empty clipboard
    monkeypatch.setattr("gemini_hub.mcp_server.get_platform_adapter", lambda: type("A", (), {"get_clipboard_text": lambda self: "   "})())
    empty_res = mcp.call_tool("pull_clipboard", {})
    assert empty_res == {"empty": True, "chars": 0, "truncated": False, "content": "", "saved_note_id": None}

    # 2. Chrome Sidebar copied text + optional save_to_inbox
    sidebar_reply = "这是刚在 Chrome 侧边栏点『复制』拿到的重构方案 ⚡\n1. 零终端命令\n2. 秒进 Antigravity"
    monkeypatch.setattr(
        "gemini_hub.mcp_server.get_platform_adapter",
        lambda: type("A", (), {"get_clipboard_text": lambda self: sidebar_reply})(),
    )
    clip_res = mcp.call_tool("pull_clipboard", {"save_to_inbox": True, "workspace": "Gemini_Hub"})
    assert clip_res["empty"] is False
    assert clip_res["truncated"] is False
    assert clip_res["content"] == sidebar_reply
    assert clip_res["saved_note_id"] is not None

    inbox_after = mcp.call_tool("list_inbox", {"consume": True, "workspace": "Gemini_Hub"})
    assert inbox_after["count"] == 1
    assert "Chrome 侧边栏" in inbox_after["notes"][0]["content"]

    # 3. Oversized clipboard truncation guard
    huge_text = "X" * 250
    monkeypatch.setattr(
        "gemini_hub.mcp_server.get_platform_adapter",
        lambda: type("A", (), {"get_clipboard_text": lambda self: huge_text})(),
    )
    trunc_res = mcp.call_tool("pull_clipboard", {"max_chars": 120})
    assert trunc_res["truncated"] is True
    assert trunc_res["chars"] == 250
    assert len(trunc_res["content"]) == 120


def test_bidirectional_saved_info_rule_is_filter_safe_and_covers_drive_and_tasks() -> None:
    from gemini_hub.i18n import t
    from gemini_hub.mcp_server import MCP_SERVER_INSTRUCTIONS, MCP_TOOLS_SPEC

    zh_rule = t("saved_info_hub_rule", lang="zh-CN", title=t("now_doc_title", lang="zh-CN"))
    en_rule = t("saved_info_hub_rule", lang="en", title=t("now_doc_title", lang="en"))
    assert "发送到 Gemini Hub" in zh_rule
    assert "从 Gemini Hub 接收" in zh_rule
    assert "send to Gemini Hub" in en_rule
    assert "receive from Gemini Hub" in en_rule

    for rule in (zh_rule, en_rule):
        assert "Gemini Hub Now" in rule
        assert "Google Tasks" in rule
        # Must stay free of @Extension / slash-command / bracket tokens blocked by Gemini Saved Info filter
        assert "@" not in rule
        assert "/hub" not in rule.lower()
        assert "[" not in rule and "]" not in rule

    assert "发送到 Gemini Hub" in MCP_SERVER_INSTRUCTIONS
    assert "从 Gemini Hub 接收" in MCP_SERVER_INSTRUCTIONS
    by_tool = {spec["name"]: spec["description"] for spec in MCP_TOOLS_SPEC}
    assert "发送到 Gemini Hub" in by_tool["save_handoff"]
    assert "从 Gemini Hub 接收" in by_tool["list_inbox"]


def _seed_mock_antigravity_store(agy_dir: Path) -> tuple[str, str]:
    """Create a realistic local Antigravity SQLite + pbtxt + truncated transcript store."""
    agy_dir.mkdir(parents=True, exist_ok=True)
    db_path = agy_dir / "conversation_summaries.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE conversation_summaries ("
        "conversation_id text PRIMARY KEY, title text, preview text, step_count integer, "
        "last_modified_time datetime, workspace_uris text, parent_conversation_id text, "
        "nesting_depth integer, killed numeric)"
    )
    conn.execute(
        "CREATE TABLE conversations_fts ("
        "conversation_id text, chunk_index integer, title text, workspace text, project text)"
    )

    cid_older = "6e830781-2d1c-48af-b0ec-3518cc9d235e"
    cid_newer = "b200437b-596b-4937-87b4-e3e21283efa7"
    cid_subagent = "deadbeef-1111-2222-3333-444455556666"

    conn.execute(
        "INSERT INTO conversation_summaries VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            cid_older,
            "Craft Outreach Pipeline",
            "Outreach",
            25,
            "2026-12-12 09:30:00+00:00",
            '["file:///E:/Projects/Outreach_Lab"]',
            "",
            0,
            0,
        ),
    )
    conn.execute(
        "INSERT INTO conversation_summaries VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            cid_newer,
            "Auto Generated OCR Title",
            "OCR",
            42,
            "2026-12-12 11:45:00+00:00",
            '["file:///E:/%E5%B0%8F%E5%BC%80%E5%8F%91/%E6%B3%95%E8%80%83%E5%BF%85%E8%BF%87"]',
            "",
            0,
            0,
        ),
    )
    # Child subagent is newer by timestamp, but MUST NOT hijack `latest` top-level lookup!
    conn.execute(
        "INSERT INTO conversation_summaries VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            cid_subagent,
            "Internal Subagent Worker",
            "Sub",
            5,
            "2026-12-12 12:30:00+00:00",
            '["file:///E:/Projects/Sub"]',
            cid_newer,
            1,
            0,
        ),
    )
    conn.execute(
        "INSERT INTO conversations_fts VALUES (?, -1, ?, ?, ?)",
        (cid_newer, "Auto Generated OCR Title", "%E6%B3%95%E8%80%83%E5%BF%85%E8%BF%87", "法考必过"),
    )
    conn.commit()
    conn.close()

    # User renamed cid_newer in annotations/<cid>.pbtxt -> custom title takes precedence!
    ann_dir = agy_dir / "annotations"
    ann_dir.mkdir(parents=True, exist_ok=True)
    (ann_dir / f"{cid_newer}.pbtxt").write_text('title:"法考物权编OCR校对"\n', encoding="utf-8")

    for cid, user_msg, full_model_msg in (
        (cid_older, "帮我检查出海邮件漏斗转化率", "已完成漏斗转化率诊断，建议简化首封 CTA。"),
        (
            cid_newer,
            "请核对善意取得条款里的形近字错误 ⚡",
            "已完整核对第 311 条善意取得全部段落：共修正『受让人/授让人』等 4 处 OCR 识别偏差，全文复核无误。",
        ),
        (cid_subagent, "Subagent prompt", "Subagent internal output"),
    ):
        logs_dir = agy_dir / "brain" / cid / ".system_generated" / "logs"
        logs_dir.mkdir(parents=True, exist_ok=True)
        compact_lines = [
            json.dumps(
                {
                    "source": "USER_EXPLICIT",
                    "type": "USER_INPUT",
                    "created_at": "2026-12-12T11:40:00Z",
                    "content": f"<USER_REQUEST>\n{user_msg}\n</USER_REQUEST>\n<ADDITIONAL_METADATA>\nlocal time\n</ADDITIONAL_METADATA>",
                },
                ensure_ascii=False,
            ),
            json.dumps(
                {
                    "source": "MODEL",
                    "type": "PLANNER_RESPONSE",
                    "created_at": "2026-12-12T11:44:00Z",
                    "content": full_model_msg[:12] + "<truncated>",
                    "truncated_fields": ["content"],
                },
                ensure_ascii=False,
            ),
        ]
        full_lines = [
            compact_lines[0],
            json.dumps(
                {
                    "source": "MODEL",
                    "type": "PLANNER_RESPONSE",
                    "created_at": "2026-12-12T11:44:00Z",
                    "content": full_model_msg,
                },
                ensure_ascii=False,
            ),
        ]
        (logs_dir / "transcript.jsonl").write_text("\n".join(compact_lines) + "\n", encoding="utf-8")
        (logs_dir / "transcript_full.jsonl").write_text("\n".join(full_lines) + "\n", encoding="utf-8")

    return cid_older, cid_newer


def test_antigravity_sqlite_discovery_truncated_transcript_and_fixed_doc_session_sync(
    isolated_hub_env: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cid_older, cid_newer = _seed_mock_antigravity_store(isolated_hub_env["agy_dir"])
    hub_dir = isolated_hub_env["hub_dir"]
    cfg = HubConfig(language="zh-CN", storage_mode="local_sync", hub_dir=str(hub_dir))
    cfg.save()
    cfg.token_path.write_text('{"token": "mock"}', encoding="utf-8")

    mock_docs = SharedMockDocsService()
    mock_drive = SharedMockDriveService(mock_docs)
    monkeypatch.setattr("gemini_hub.mcp_server.build_google_services", lambda c, interactive=False: (mock_drive, mock_docs))
    monkeypatch.setattr("gemini_hub.mcp_server.build_tasks_service", lambda c: None)

    mcp = GeminiHubMCPHandler(config=cfg)

    # 1. list_sessions lists top-level sessions (subagent excluded, pbtxt custom title wins)
    listed = mcp.call_tool("list_sessions", {"source": "antigravity"})
    assert listed["count"] == 2
    assert listed["sessions"][0]["short_id"] == "b200437b"
    assert listed["sessions"][0]["title"] == "法考物权编OCR校对"
    assert listed["sessions"][0]["workspace"] == "法考必过"

    # 2. sync_session("latest") picks top-level b200437b (NOT child subagent!) and recovers untruncated text
    synced1 = mcp.call_tool("sync_session", {"session": "latest"})
    assert synced1["session_id"] == cid_newer
    assert synced1["short_id"] == "b200437b"
    assert synced1["synced_remote"] is True
    fixed_session_doc_id = synced1["doc_id"]
    assert fixed_session_doc_id

    md_text = Path(synced1["local_md"]).read_text(encoding="utf-8")
    assert "请核对善意取得条款里的形近字错误 ⚡" in md_text
    assert "全文复核无误" in md_text
    assert "<ADDITIONAL_METADATA>" not in md_text

    # 3. Re-syncing same session by 8-char short ID with new title overwrites SAME Google Doc ID & cleans old .md
    synced2 = mcp.call_tool("sync_session", {"session": "b200437b", "title": "物权编终版定稿"})
    assert synced2["doc_id"] == fixed_session_doc_id
    md_files = list((hub_dir / "sessions").glob("*[[]b200437b[]].md"))
    assert len(md_files) == 1
    assert "物权编终版定稿" in md_files[0].name

    # 4. Reading older local session by name keyword ("Outreach") works directly
    read_older = mcp.call_tool("read_session", {"session": "Outreach", "source": "antigravity"})
    assert read_older["session_id"] == cid_older
    assert "出海邮件漏斗转化率" in read_older["content"]


def test_gemini_tasks_docs_and_cross_machine_bidirectional_session_read_by_name_or_id(
    tmp_path: Path,
    isolated_hub_env: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed_mock_antigravity_store(isolated_hub_env["agy_dir"])
    mock_docs = SharedMockDocsService()
    mock_drive = SharedMockDriveService(mock_docs)
    mock_tasks = SharedMockTasksService()

    # Two distinct Gemini conversations sent via Google Tasks ("发送到 Gemini Hub")
    t_law_1 = mock_tasks.add_task(
        "default_list",
        "Hub 1/2 [民诉管辖异议]：级别管辖与地域管辖衔接",
        "第一部分：合同履行地约定不明时的被告住所地规则。",
        "2026-12-12T12:10:01Z",
    )
    t_law_2 = mock_tasks.add_task(
        "default_list",
        "Hub 2/2 [民诉管辖异议]：级别管辖与地域管辖衔接",
        "第二部分：移送管辖不得再行移送的例外情形。",
        "2026-12-12T12:10:02Z",
    )
    t_pricing = mock_tasks.add_task(
        "default_list",
        "Hub：SaaS定价分层讨论",
        "保留免费洁净室评测层 + $29 专业包。",
        "2026-12-12T12:05:00Z",
    )

    # Also a Gemini conversation exported directly to Google Docs
    exported_gdoc = mock_drive.files().create(
        body={"name": "刑法因果关系深度复盘", "mimeType": GDOC_MIME, "modifiedTime": "2026-12-12T11:50:00Z"},
        fields="id",
    ).execute()
    exported_gdoc_id = exported_gdoc["id"]
    mock_docs.documents().batchUpdate(
        documentId=exported_gdoc_id,
        body={"requests": [{"insertText": {"location": {"index": 1}, "text": "相当因果关系说与客观归责理论对比 ⚡\n"}}]},
    ).execute()

    monkeypatch.setattr("gemini_hub.mcp_server.build_google_services", lambda c, interactive=False: (mock_drive, mock_docs))
    monkeypatch.setattr("gemini_hub.mcp_server.build_tasks_service", lambda c: mock_tasks)

    # Workstation A (pure_api)
    cfg_a_dir = tmp_path / "pc_a_cfg"
    cache_a_dir = tmp_path / "pc_a_cache"
    cfg_a_dir.mkdir(parents=True)
    (cfg_a_dir / "token.json").write_text('{"token": "ok"}', encoding="utf-8")
    monkeypatch.setenv("GEMINI_HUB_CONFIG_DIR", str(cfg_a_dir))
    monkeypatch.setenv("GEMINI_HUB_CACHE_DIR", str(cache_a_dir))
    cfg_a = HubConfig(language="zh-CN", storage_mode="pure_api", device_name="PC-A")
    cfg_a.save()
    mcp_a = GeminiHubMCPHandler(config=cfg_a)

    # 1. Reading Gemini session "民诉管辖" consumes ONLY its 2 tasks, leaving "SaaS定价分层讨论" intact!
    law_sess = mcp_a.call_tool("read_session", {"session": "民诉管辖", "source": "gemini"})
    assert law_sess["title"] == "民诉管辖异议"
    assert "第一部分" in law_sess["content"] and "第二部分" in law_sess["content"]
    assert t_law_1 not in mock_tasks.tasks_by_list["default_list"]
    assert t_law_2 not in mock_tasks.tasks_by_list["default_list"]
    assert t_pricing in mock_tasks.tasks_by_list["default_list"]

    # 2. Re-reading "民诉管辖" (or by its short_id) AFTER task deletion still succeeds from persisted sessions!
    law_again = mcp_a.call_tool("read_session", {"session": law_sess["short_id"], "source": "gemini"})
    assert law_again["title"] == "民诉管辖异议"
    assert "第二部分" in law_again["content"]

    # 3. Reading exported Gemini Google Doc by session name ("刑法因果关系") works seamlessly
    crim_sess = mcp_a.call_tool("read_session", {"session": "刑法因果关系", "source": "gemini"})
    assert crim_sess["session_id"] == exported_gdoc_id
    assert "客观归责理论对比 ⚡" in crim_sess["content"]

    # 4. Sync PC-A's Antigravity session "法考物权编OCR校对" (b200437b) to cloud, then read it on PC-B (empty local brain!)
    synced_a = mcp_a.call_tool("sync_session", {"session": "法考物权编"})
    assert synced_a["synced_remote"] is True

    empty_agy_b = tmp_path / "empty_agy_b"
    empty_agy_b.mkdir(parents=True)
    monkeypatch.setenv("GEMINI_HUB_ANTIGRAVITY_DIR", str(empty_agy_b))

    cfg_b_dir = tmp_path / "pc_b_cfg"
    cache_b_dir = tmp_path / "pc_b_cache"
    cfg_b_dir.mkdir(parents=True)
    (cfg_b_dir / "token.json").write_text('{"token": "ok"}', encoding="utf-8")
    monkeypatch.setenv("GEMINI_HUB_CONFIG_DIR", str(cfg_b_dir))
    monkeypatch.setenv("GEMINI_HUB_CACHE_DIR", str(cache_b_dir))
    cfg_b = HubConfig(language="zh-CN", storage_mode="pure_api", device_name="PC-B")
    cfg_b.save()
    mcp_b = GeminiHubMCPHandler(config=cfg_b)

    # PC-B reads PC-A's session both by session name AND by 8-char short ID!
    pulled_on_b = mcp_b.call_tool("read_session", {"session": "b200437b"})
    assert pulled_on_b["title"] == "法考物权编OCR校对"
    assert "善意取得" in pulled_on_b["content"]


def test_windowless_auto_sync_stop_hook_flags_subagent_skip_and_single_flight_lock(
    isolated_hub_env: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from gemini_hub.auto_sync import (
        WINDOWS_CREATE_NEW_PROCESS_GROUP,
        WINDOWS_CREATE_NO_WINDOW,
        _maybe_spawn_cloud_worker,
        backfill_recent_sessions,
        build_windowless_popen_kwargs,
        handle_stop_hook_payload,
    )

    # 1. Verify Windows creationflags NEVER include conflicting DETACHED_PROCESS (0x08) -> zero console popup!
    win_kwargs = build_windowless_popen_kwargs("win32")
    assert win_kwargs["creationflags"] == (WINDOWS_CREATE_NO_WINDOW | WINDOWS_CREATE_NEW_PROCESS_GROUP)
    assert (win_kwargs["creationflags"] & 0x00000008) == 0

    _, cid_newer = _seed_mock_antigravity_store(isolated_hub_env["agy_dir"])
    hub_dir = isolated_hub_env["hub_dir"]
    HubConfig(language="zh-CN", storage_mode="local_sync", hub_dir=str(hub_dir)).save()

    # 2. Subagent Stop hook event MUST be ignored (no session file created)
    sub_out = handle_stop_hook_payload(
        {"conversationId": "deadbeef-1111-2222-3333-444455556666", "fullyIdle": True},
        spawn_cloud=False,
    )
    assert sub_out == {"decision": "allow"}
    assert not (hub_dir / "sessions").exists() or not list((hub_dir / "sessions").glob("*deadbeef*"))

    # 3. Top-level Stop hook writes both `sessions/💬 ... [b200437b].md` AND `⚡ 刚刚 (Gemini Hub Now).md`
    top_out = handle_stop_hook_payload({"conversationId": cid_newer, "fullyIdle": True}, spawn_cloud=False)
    assert top_out == {"decision": "allow"}
    sess_files = list((hub_dir / "sessions").glob("*[[]b200437b[]].md"))
    assert len(sess_files) == 1
    assert "善意取得" in sess_files[0].read_text(encoding="utf-8")
    assert (hub_dir / "⚡ 刚刚 (Gemini Hub Now).md").is_file()

    # 4. Backfill populates older missing top-level conversations idempotently
    bf_count = backfill_recent_sessions(limit=5)
    assert bf_count >= 1
    assert len(list((hub_dir / "sessions").glob("*.md"))) == 2

    # 5. Single-flight lock prevents duplicate background worker spawning when an active lock (<25s) exists
    spawned_calls: list[list[str]] = []
    monkeypatch.setattr(
        "gemini_hub.auto_sync.subprocess.Popen",
        lambda cmd, **kw: spawned_calls.append(list(cmd)),
    )
    state_dir = hub_dir / "state"
    assert _maybe_spawn_cloud_worker(cid_newer, state_dir) is True
    assert len(spawned_calls) == 1

    import time

    (state_dir / "auto_sync.lock").write_text(json.dumps({"pid": 99999, "ts": time.time()}), encoding="utf-8")
    assert _maybe_spawn_cloud_worker("6e830781-2d1c-48af-b0ec-3518cc9d235e", state_dir) is False
    assert len(spawned_calls) == 1
    assert (state_dir / "auto_sync_pending.txt").read_text(encoding="utf-8") == "6e830781-2d1c-48af-b0ec-3518cc9d235e"


def test_zero_send_gemini_web_browser_fetch_directive_and_cache_roundtrip(
    isolated_hub_env: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hub_dir = isolated_hub_env["hub_dir"]
    cfg = HubConfig(language="zh-CN", storage_mode="local_sync", hub_dir=str(hub_dir))
    cfg.save()
    monkeypatch.setattr("gemini_hub.mcp_server.build_google_services", lambda c, interactive=False: (None, None))
    monkeypatch.setattr("gemini_hub.mcp_server.build_tasks_service", lambda c: None)

    mcp = GeminiHubMCPHandler(config=cfg)

    # 1. Unsynced topic returns `requires_browser_fetch: True` pointing to https://gemini.google.com/app
    miss = mcp.call_tool("read_session", {"session": "合同法违约金调整", "source": "gemini"})
    assert miss["found"] is False
    assert miss["requires_browser_fetch"] is True
    assert miss["target_url"] == "https://gemini.google.com/app"

    # 2. Direct Gemini Web URL returns exact chat URL & chat_id for 1-jump browser extraction
    url_dir = mcp.call_tool("read_session", {"session": "https://gemini.google.com/u/0/app/9f8e7d6c5b4a"})
    assert url_dir["found"] is False
    assert url_dir["requires_browser_fetch"] is True
    assert url_dir["chat_id"] == "9f8e7d6c5b4a"
    assert url_dir["target_url"] == "https://gemini.google.com/app/9f8e7d6c5b4a"

    # 3. Once browser subagent caches the extracted Gemini chat via `sync_session`, future reads hit local cache in <5ms
    cached = mcp.call_tool(
        "sync_session",
        {
            "session": "https://gemini.google.com/app/9f8e7d6c5b4a",
            "title": "合同法违约金调整标准",
            "source": "gemini_web",
            "content": "用户：违约金过高怎么调？\nGemini：一般以实际损失的 130% 为上限综合衡量。",
            "also_update_now": False,
        },
    )
    assert cached["source"] == "gemini_web"

    hit_by_topic = mcp.call_tool("read_session", {"session": "违约金调整"})
    assert hit_by_topic["title"] == "合同法违约金调整标准"
    assert "130%" in hit_by_topic["content"]

    # 4. Requesting `refresh_from_browser=True` re-triggers live browser fetch while attaching cached fallback
    live_refresh = mcp.call_tool(
        "read_session",
        {"session": "违约金调整", "source": "gemini", "refresh_from_browser": True},
    )
    assert live_refresh["requires_browser_fetch"] is True
    assert live_refresh["cached_session"]["title"] == "合同法违约金调整标准"


