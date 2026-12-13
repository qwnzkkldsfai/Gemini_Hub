"""Windowless (<25ms) turn-end auto-sync Stop hook and global Antigravity zero-send skill."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

WINDOWS_CREATE_NO_WINDOW = 0x08000000
WINDOWS_CREATE_NEW_PROCESS_GROUP = 0x00000200
AUTO_SYNC_HOOK_NAME = "gemini-hub-auto-sync"

GLOBAL_SKILL_MARKDOWN = """---
name: gemini-hub
description: >-
  跨端免发送直读任何最新会话：当用户说「读一下 XXX 会话」「读一下最新会话」「看看 Gemini 里刚聊的」「把 Gemini 的 XXX 对话拉过来」「列出最近会话」时触发。无需用户先去对面点发送——本机 Antigravity 会话直接秒读，Gemini 网页/手机同账号会话自动通过内置 browser 子代理去 https://gemini.google.com/app 直抓并缓存。
---

# Gemini Hub · 免发送单边直读指南

用户无需先去另一端手动点「发送」。当用户要求读取某个会话（按大概话题词、会话标题、短 ID、链接，或「最新会话」）时，按以下两步零打扰直取：

## 1. 先查 `gemini-hub` MCP 的 `read_session`（毫秒级）

调用 `gemini-hub` MCP 工具 `read_session`（传入 `session="<话题词/ID/链接或 latest>"`；若用户明确指 Gemini 对话则传 `source="gemini"`，否则传 `source="auto"`）：
- 若返回结果已有最新对话内容且 `requires_browser_fetch` 不为 `true`，直接基于内容回答用户，结束。

## 2. 若需直抓同账号 Gemini 最新会话（`requires_browser_fetch: true` 或用户直接指定读 Gemini 对话）

不要让用户去 Gemini 手动点发送或导出！直接调用内置 **`browser`** 子代理（`invoke_subagent(TypeName="browser", ...)`）：
1. 打开 `target_url`（具体 `https://gemini.google.com/app/<id>` 链接，或 `https://gemini.google.com/app`）。
2. 若为 `https://gemini.google.com/app`：
   - 用户要「最新会话」时，直接点击左侧对话栏最顶部的第一条最新对话；
   - 用户给了话题词/会话名称时，在左侧近期对话列表（或点击搜索图标搜索该关键词）点开标题或内容最匹配的最新一条对话。
3. 提取该对话的**真实标题**、**当前浏览器 URL（含会话 ID）**，以及**最近几轮用户提问与 Gemini 回复的核心原文与结论**（严禁猜测未打开的内容；若遇到未登录 Google 账号则停止并提示用户登录）。
4. 拿到结果后，顺手调用 `gemini-hub` MCP 的 `sync_session(session=<chat_id或标题>, title=<真实标题>, source="gemini_web", content=<提取的对话原文>, also_update_now=False)` 缓存到本地会话库，然后直接回应用户诉求。
"""


def resolve_windowless_python(executable_hint: str | None = None) -> str:
    """Resolve `pythonw.exe` on Windows (kernel-level zero console popup) or `python` on POSIX."""
    candidates: list[Path] = []
    if executable_hint:
        hint_p = Path(executable_hint.strip().strip('"')).expanduser()
        candidates.append(hint_p.parent)
    sys_py = Path(sys.executable).resolve()
    candidates.append(sys_py.parent)

    if sys.platform == "win32":
        for d in candidates:
            pyw = d / "pythonw.exe"
            if pyw.is_file():
                return str(pyw)
        for d in candidates:
            py = d / "python.exe"
            if py.is_file():
                return str(py)
    else:
        for d in candidates:
            for name in ("python3", "python"):
                py = d / name
                if py.is_file():
                    return str(py)
    return str(sys_py)


def build_windowless_popen_kwargs(platform_str: str | None = None) -> dict[str, Any]:
    """Build detached windowless Popen kwargs (explicitly excluding conflicting DETACHED_PROCESS on Win32)."""
    plat = (platform_str or sys.platform).lower()
    if plat.startswith("win"):
        return {
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
            "creationflags": WINDOWS_CREATE_NO_WINDOW | WINDOWS_CREATE_NEW_PROCESS_GROUP,
            "close_fds": True,
        }
    return {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "start_new_session": True,
        "close_fds": True,
    }


def format_auto_sync_hook_command(executable_hint: str | None = None) -> str:
    py_exe = resolve_windowless_python(executable_hint)
    return f'"{py_exe}" -m gemini_hub.auto_sync --hook-stop'


def build_auto_sync_hook_entry(executable_hint: str | None = None) -> dict[str, Any]:
    return {
        "enabled": True,
        "Stop": [
            {
                "type": "command",
                "command": format_auto_sync_hook_command(executable_hint),
                "timeout": 15,
            }
        ],
    }


def merge_auto_sync_hook_data(
    existing: dict[str, Any],
    executable_hint: str | None = None,
    *,
    enable_auto_sync: bool = True,
) -> dict[str, Any]:
    """Remove legacy `gemini-hub-sync` and install/remove windowless `gemini-hub-auto-sync`."""
    merged = dict(existing)
    merged.pop("gemini-hub-sync", None)
    nested = merged.get("hooks")
    if isinstance(nested, dict) and "gemini-hub-sync" in nested:
        merged["hooks"] = {k: v for k, v in nested.items() if k != "gemini-hub-sync"}

    if enable_auto_sync:
        merged[AUTO_SYNC_HOOK_NAME] = build_auto_sync_hook_entry(executable_hint)
    else:
        merged.pop(AUTO_SYNC_HOOK_NAME, None)
    return merged


def install_global_antigravity_skill(skills_dir: Path | None = None) -> Path:
    from gemini_hub.config import get_antigravity_skills_dir
    from gemini_hub.storage.local_sync import atomic_write_text

    root = skills_dir or get_antigravity_skills_dir()
    skill_path = root / "gemini-hub" / "SKILL.md"
    return atomic_write_text(skill_path, GLOBAL_SKILL_MARKDOWN)


def sync_single_session_local_fast(conversation_id: str, *, also_update_now: bool = True) -> dict[str, Any] | None:
    """Write local Google Drive `.md` session & Now whiteboard in <25ms without importing googleapiclient."""
    from gemini_hub.config import HubConfig
    from gemini_hub.sessions import (
        SessionHubManager,
        SessionRecord,
        list_local_antigravity_sessions,
        make_session_key,
        read_antigravity_transcript,
    )
    from gemini_hub.storage import create_storage_backend

    cid = conversation_id.strip()
    if not cid:
        return None
    all_local = list_local_antigravity_sessions(include_subagents=True)
    matched = next((item for item in all_local if item["session_id"] == cid), None)
    if matched is None or matched.get("is_subagent"):
        return None

    turns, _ = read_antigravity_transcript(cid, max_turns=12)
    if not turns:
        return None

    cfg = HubConfig.load()
    backend = create_storage_backend(cfg, drive_service=None)
    backend.ensure_layout()
    mgr = SessionHubManager(
        backend,
        drive_service=None,
        docs_service=None,
        lang=cfg.language,
        device_name=cfg.device_name,
        rolling_window_size=cfg.rolling_window_size,
    )
    rec = SessionRecord(
        session_key=make_session_key("antigravity", cid, matched["title"]),
        session_id=cid,
        short_id=matched["short_id"],
        title=matched["title"],
        source="antigravity",
        workspace=matched.get("workspace", ""),
        updated_at=matched["updated_at"],
        device_name=cfg.device_name,
        turns=turns,
    )
    res = mgr.publish_session(rec, also_update_now=also_update_now)
    res["has_oauth_token"] = cfg.token_path.is_file()
    res["state_dir"] = str(backend.state_dir)
    return res


def backfill_recent_sessions(limit: int = 8) -> int:
    """Populate `GeminiHub/sessions/` with existing recent top-level Antigravity conversations."""
    from gemini_hub.config import HubConfig
    from gemini_hub.sessions import (
        SessionHubManager,
        SessionRecord,
        list_local_antigravity_sessions,
        make_session_key,
        read_antigravity_transcript,
    )
    from gemini_hub.storage import create_storage_backend

    cfg = HubConfig.load()
    backend = create_storage_backend(cfg, drive_service=None)
    backend.ensure_layout()
    mgr = SessionHubManager(
        backend,
        drive_service=None,
        docs_service=None,
        lang=cfg.language,
        device_name=cfg.device_name,
        rolling_window_size=cfg.rolling_window_size,
    )
    existing_by_key = {r.session_key: r.updated_at for r in mgr.load_saved_hub_sessions()}
    sessions = list_local_antigravity_sessions(include_subagents=False)[: max(1, limit)]
    synced_count = 0
    # Iterate oldest -> newest so idx == 0 (newest) lands on top of Now whiteboard if updated
    for idx, loc in enumerate(reversed(sessions)):
        cid = loc["session_id"]
        skey = make_session_key("antigravity", cid, loc["title"])
        is_newest = idx == len(sessions) - 1
        if existing_by_key.get(skey, "") >= loc["updated_at"] and not is_newest:
            continue
        turns, _ = read_antigravity_transcript(cid, max_turns=12)
        if not turns:
            continue
        rec = SessionRecord(
            session_key=skey,
            session_id=cid,
            short_id=loc["short_id"],
            title=loc["title"],
            source="antigravity",
            workspace=loc.get("workspace", ""),
            updated_at=loc["updated_at"],
            device_name=cfg.device_name,
            turns=turns,
        )
        mgr.publish_session(rec, also_update_now=is_newest)
        synced_count += 1
    return synced_count


def _maybe_spawn_cloud_worker(conversation_id: str, state_dir: Path) -> bool:
    """Coalesce and spawn at most 1 windowless cloud Google Docs worker so processes never accumulate."""
    state_dir.mkdir(parents=True, exist_ok=True)
    pending_path = state_dir / "auto_sync_pending.txt"
    lock_path = state_dir / "auto_sync.lock"
    pending_path.write_text(conversation_id.strip(), encoding="utf-8")

    now = time.time()
    if lock_path.is_file():
        try:
            info = json.loads(lock_path.read_text(encoding="utf-8"))
            if isinstance(info, dict) and (now - float(info.get("ts", 0))) < 25.0:
                return False
        except Exception:
            pass

    pyw = resolve_windowless_python()
    cmd = [pyw, "-m", "gemini_hub.auto_sync", "--cloud-worker"]
    subprocess.Popen(cmd, **build_windowless_popen_kwargs())
    return True


def run_cloud_worker() -> int:
    """Single-flight background worker syncing pending conversationId(s) to fixed-ID Google Docs."""
    from gemini_hub.config import HubConfig
    from gemini_hub.mcp_server import GeminiHubMCPHandler
    from gemini_hub.storage import create_storage_backend

    cfg = HubConfig.load()
    if not cfg.token_path.is_file():
        return 0
    backend = create_storage_backend(cfg, drive_service=None)
    state_dir = Path(backend.state_dir)
    state_dir.mkdir(parents=True, exist_ok=True)
    lock_path = state_dir / "auto_sync.lock"
    pending_path = state_dir / "auto_sync_pending.txt"

    now = time.time()
    if lock_path.is_file():
        try:
            info = json.loads(lock_path.read_text(encoding="utf-8"))
            if isinstance(info, dict) and (now - float(info.get("ts", 0))) < 25.0:
                return 0
        except Exception:
            pass

    lock_path.write_text(json.dumps({"pid": os.getpid(), "ts": now}), encoding="utf-8")
    try:
        handler = GeminiHubMCPHandler(config=cfg)
        processed: set[str] = set()
        for _ in range(3):
            if not pending_path.is_file():
                break
            cid = pending_path.read_text(encoding="utf-8").strip()
            try:
                pending_path.unlink(missing_ok=True)
            except OSError:
                pass
            if not cid or cid in processed:
                break
            processed.add(cid)
            try:
                handler.call_tool("sync_session", {"session": cid, "also_update_now": True})
            except Exception:
                pass
    finally:
        try:
            lock_path.unlink(missing_ok=True)
        except OSError:
            pass
    return 0


def handle_stop_hook_payload(
    payload: dict[str, Any],
    *,
    spawn_cloud: bool = True,
) -> dict[str, str]:
    """Handle Antigravity `Stop` hook stdin JSON: instant local `.md` sync + single-flight cloud worker."""
    try:
        fully_idle = payload.get("fullyIdle")
        if fully_idle is True or fully_idle is None:
            cid = str(payload.get("conversationId") or "").strip()
            if cid:
                local_res = sync_single_session_local_fast(cid, also_update_now=True)
                if local_res and spawn_cloud and local_res.get("has_oauth_token"):
                    _maybe_spawn_cloud_worker(cid, Path(str(local_res["state_dir"])))
    except Exception:
        pass
    return {"decision": "allow"}


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else list(argv)
    if "--cloud-worker" in args:
        return run_cloud_worker()

    raw_stdin = ""
    if not sys.stdin.isatty():
        try:
            raw_stdin = sys.stdin.buffer.read().decode("utf-8", errors="replace")
        except Exception:
            raw_stdin = ""
    payload: dict[str, Any] = {}
    if raw_stdin.strip():
        try:
            loaded = json.loads(raw_stdin)
            if isinstance(loaded, dict):
                payload = loaded
        except Exception:
            payload = {}

    out = handle_stop_hook_payload(payload)
    encoded = (json.dumps(out, ensure_ascii=False) + "\n").encode("utf-8")
    if hasattr(sys.stdout, "buffer"):
        sys.stdout.buffer.write(encoded)
        sys.stdout.buffer.flush()
    else:
        sys.stdout.write(encoded.decode("utf-8"))
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
