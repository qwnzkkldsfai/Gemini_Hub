"""Gemini_Hub v0.2.0 CLI (`mcp`, `init`, `login`/`auth`, `doctor`, `skill`, `push`, `recall`)."""

from __future__ import annotations

import argparse
import glob
import json
import os
import shutil
import sys
import webbrowser
from pathlib import Path
from typing import Any


def _configure_cli_utf8_stdio() -> None:
    """Ensure CLI stdin/stdout/stderr emit UTF-8 on Windows cp1252/cp936 runners and pipes."""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                enc = (getattr(stream, "encoding", "") or "").lower().replace("_", "-")
                if enc != "utf-8":
                    stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def main(argv: list[str] | None = None) -> int:
    _configure_cli_utf8_stdio()
    return _main_full(sys.argv[1:] if argv is None else list(argv))


def _resolve_self_executable() -> str:
    argv0 = sys.argv[0] if sys.argv else ""
    if argv0:
        cand = os.path.abspath(argv0)
        if os.path.basename(cand).lower().startswith("gemini-hub") and os.path.isfile(cand):
            return cand
    py_dir = os.path.dirname(os.path.abspath(sys.executable))
    for name in ("gemini-hub.exe", "gemini-hub"):
        for cand_dir in (py_dir, os.path.join(py_dir, "Scripts")):
            cand = os.path.join(cand_dir, name)
            if os.path.isfile(cand):
                return cand
    which_hit = shutil.which("gemini-hub")
    return os.path.abspath(which_hit) if which_hit else os.path.abspath(sys.executable)


def build_mcp_server_entry(executable_path: str | None = None) -> dict[str, Any]:
    exe = executable_path or _resolve_self_executable()
    return {"command": exe, "args": ["mcp"] if os.path.basename(exe).lower().startswith("gemini-hub") else ["-m", "gemini_hub", "mcp"]}


def load_strict_json_object(path: Path) -> dict[str, Any]:
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"Failed to read JSON file {path}: {exc}") from exc
    try:
        loaded = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Corrupted JSON in {path} (line {exc.lineno}, col {exc.colno}): {exc.msg}") from exc
    if not isinstance(loaded, dict):
        raise ValueError(f"Expected a JSON object at top level in {path}, got {type(loaded).__name__}.")
    return loaded


def merge_mcp_config_data(existing: dict[str, Any], server_entry: dict[str, Any]) -> dict[str, Any]:
    if "mcpServers" in existing and not isinstance(existing["mcpServers"], dict):
        raise ValueError("Existing `mcpServers` field in mcp_config.json is not a JSON object.")
    merged = dict(existing)
    merged["mcpServers"] = {**(merged.get("mcpServers") or {}), "gemini-hub": server_entry}
    return merged


def remove_legacy_hook_data(existing: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    cleaned = dict(existing)
    removed = "gemini-hub-sync" in cleaned
    cleaned.pop("gemini-hub-sync", None)
    nested = cleaned.get("hooks")
    if isinstance(nested, dict) and "gemini-hub-sync" in nested:
        cleaned["hooks"] = {k: v for k, v in nested.items() if k != "gemini-hub-sync"}
        removed = True
    return cleaned, removed


def _optional_drive_service(cfg: Any) -> Any:
    if not cfg.token_path.is_file():
        return None
    try:
        from gemini_hub.gdocs_writer import build_google_services

        return build_google_services(cfg, interactive=False)[0]
    except Exception:
        return None


def _cmd_mcp(_ns: object) -> int:
    from gemini_hub.mcp_server import run_mcp_stdio_server

    return run_mcp_stdio_server()


def _cmd_push(ns: object) -> int:
    from gemini_hub.config import HubConfig
    from gemini_hub.platform import get_platform_adapter
    from gemini_hub.storage import create_storage_backend

    cfg = HubConfig.load()
    text, file_arg, use_clip = getattr(ns, "text", None) or "", getattr(ns, "file", None), bool(getattr(ns, "clipboard", False))
    if file_arg:
        text = Path(file_arg).read_text(encoding="utf-8")
    elif use_clip:
        text = get_platform_adapter().get_clipboard_text()
    elif not text and not sys.stdin.isatty():
        text = sys.stdin.read()
    if not text or not text.strip():
        sys.stderr.write("Error: No content to push (empty argument/clipboard/stdin).\n")
        return 1

    backend = create_storage_backend(cfg, drive_service=_optional_drive_service(cfg))
    surface = getattr(ns, "surface", None) or ("clipboard" if use_clip else "cli")
    note = backend.push_note(text.strip(), source_device=cfg.device_name, source_surface=surface, source_url=getattr(ns, "url", "") or "", workspace_hint=getattr(ns, "workspace", "") or "")
    if not getattr(ns, "quiet", False):
        print(f"Pushed note {note.note_id} -> {note.file_path}")
    return 0


def _cmd_recall(ns: object) -> int:
    from gemini_hub.config import HubConfig
    from gemini_hub.storage import PureAPIBackend, create_storage_backend

    cfg = HubConfig.load()
    drive_svc = _optional_drive_service(cfg)
    backend = create_storage_backend(cfg, drive_service=drive_svc)
    if isinstance(backend, PureAPIBackend) and drive_svc is not None:
        try:
            backend.sync_from_remote()
        except Exception:
            pass
    note = backend.recall_latest_note()
    if note is None:
        print(json.dumps({"recalled": False, "note": None}) if getattr(ns, "json", False) else "No unread notes in inbox to recall.")
        return 0
    if getattr(ns, "json", False):
        print(json.dumps({"recalled": True, "note": {"id": note.note_id, "created_at": note.created_at, "source_surface": note.source_surface, "source_url": note.source_url, "content": note.content}}, ensure_ascii=False))
    else:
        print(f"Recalled note {note.note_id}:\n{note.content}")
    return 0


def _discover_oauth_credentials_file(explicit_arg: str | None) -> Path | None:
    if explicit_arg:
        direct = Path(explicit_arg.strip()).expanduser()
        if direct.is_file():
            return direct.resolve()
        matches = sorted((Path(p) for p in glob.glob(str(direct)) if Path(p).is_file()), key=lambda p: p.stat().st_mtime, reverse=True)
        if matches:
            return matches[0].resolve()
        if "xxx" in direct.name.lower() and direct.parent.is_dir():
            siblings = sorted(direct.parent.glob("client_secret*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
            if siblings:
                return siblings[0].resolve()
        return None
    candidates: list[Path] = []
    for d in (Path.cwd(), Path.home() / "Downloads"):
        if d.is_dir():
            candidates.extend(p for p in d.glob("client_secret*.json") if p.is_file())
            if (d / "credentials.json").is_file():
                candidates.append(d / "credentials.json")
    return sorted(candidates, key=lambda p: p.stat().st_mtime, reverse=True)[0].resolve() if candidates else None


def _cmd_login(ns: object) -> int:
    from gemini_hub.config import HubConfig, ensure_secure_dir, set_secure_file_permissions
    from gemini_hub.gdocs_writer import GDocsWhiteboardWriter, build_google_services
    from gemini_hub.i18n import t
    from gemini_hub.storage import PureAPIBackend, create_storage_backend

    cfg = HubConfig.load()
    ensure_secure_dir(cfg.config_dir)
    cred_src = getattr(ns, "credentials_file", None)
    if cred_src or not cfg.credentials_path.is_file():
        discovered = _discover_oauth_credentials_file(cred_src)
        if discovered is not None:
            if discovered.resolve() != cfg.credentials_path.resolve():
                shutil.copy2(discovered, cfg.credentials_path)
                set_secure_file_permissions(cfg.credentials_path)
            print(f"Using OAuth client secret: {discovered}")
        elif not cfg.credentials_path.is_file():
            msg = (
                f"未找到 Google OAuth 客户端凭据（client_secret_*.json）。请下载到 Downloads 后运行 `gemini-hub login`，或保存至：{cfg.credentials_path}\n"
                if cfg.language == "zh-CN"
                else f"Google OAuth Desktop client JSON (client_secret_*.json) not found. Download into ~/Downloads and run `gemini-hub login`, or place at: {cfg.credentials_path}\n"
            )
            sys.stderr.write(msg)
            return 1

    drive_svc, docs_svc = build_google_services(cfg, interactive=True)
    backend = create_storage_backend(cfg, drive_service=drive_svc)
    backend.ensure_layout()
    if isinstance(backend, PureAPIBackend):
        backend.sync_registry()
    reg = GDocsWhiteboardWriter(backend.state_dir, drive_svc, docs_svc, cfg.rolling_window_size, cfg.language).ensure_now_doc()
    if isinstance(backend, PureAPIBackend):
        backend.sync_registry()

    print(f"{t('init_done', lang=cfg.language)}\n  {reg.now_doc_url}\n")
    print(t("init_skill_tip", lang=cfg.language, title=reg.now_doc_title or t("now_doc_title", lang=cfg.language), url=reg.now_doc_url))
    return 0


def _cmd_doctor(ns: object) -> int:
    from gemini_hub.auto_sync import AUTO_SYNC_HOOK_NAME
    from gemini_hub.config import (
        HubConfig,
        get_antigravity_hooks_path,
        get_antigravity_mcp_config_path,
        get_antigravity_skills_dir,
    )
    from gemini_hub.gdocs_writer import has_tasks_oauth_scope
    from gemini_hub.i18n import t
    from gemini_hub.platform import get_platform_adapter
    from gemini_hub.storage import RegistryManager, create_storage_backend

    cfg, adapter = HubConfig.load(), get_platform_adapter()
    backend = create_storage_backend(cfg)
    mcp_path, hooks_path = get_antigravity_mcp_config_path(), get_antigravity_hooks_path()
    try:
        backend.ensure_layout()
        storage_ok = backend.inbox_dir.is_dir()
    except Exception:
        storage_ok = False

    reg, has_token, tasks_ok, is_local = RegistryManager(backend.state_dir).load(), cfg.token_path.is_file(), has_tasks_oauth_scope(cfg), backend.mode_name == "local_sync"
    mcp_ok = False
    if mcp_path.is_file():
        try:
            servers = load_strict_json_object(mcp_path).get("mcpServers")
            mcp_ok = isinstance(servers, dict) and "gemini-hub" in servers
        except ValueError:
            pass
    hooks_clean = True
    auto_sync_ok = False
    if hooks_path.is_file():
        try:
            hooks_obj = load_strict_json_object(hooks_path)
            hooks_clean = not remove_legacy_hook_data(hooks_obj)[1]
            auto_entry = hooks_obj.get(AUTO_SYNC_HOOK_NAME)
            auto_sync_ok = isinstance(auto_entry, dict) and auto_entry.get("enabled", True) is not False
        except ValueError:
            hooks_clean = False
    skill_path = get_antigravity_skills_dir() / "gemini-hub" / "SKILL.md"
    skill_ok = skill_path.is_file()

    wayland = " (Wayland)" if adapter.is_wayland() else ""
    checks = [
        {"name": "storage_backend", "ok": storage_ok, "detail": f"mode={backend.mode_name}, inbox={backend.inbox_dir}"},
        {"name": "whiteboard_and_oauth", "ok": is_local or has_token, "detail": f"local_drive_md={'enabled' if is_local else 'no'}, oauth_token={has_token}, tasks_oauth={tasks_ok}, gdoc_id={reg.now_doc_id or 'on_demand'}"},
        {"name": "mcp_config", "ok": mcp_ok, "detail": str(mcp_path)},
        {"name": "legacy_hooks_clean", "ok": hooks_clean, "detail": str(hooks_path)},
        {"name": "zero_send_auto_sync", "ok": auto_sync_ok and skill_ok, "detail": f"auto_sync_hook={auto_sync_ok}, global_skill={skill_ok}"},
        {"name": "platform_adapter", "ok": True, "detail": f"os={adapter.name}{wayland}, drive_mounts={len(adapter.detect_google_drive_paths())}"},
    ]
    if getattr(ns, "json", False):
        print(json.dumps({"checks": checks}, indent=2, ensure_ascii=False))
        return 0
    print(t("doctor_header", lang=cfg.language))
    for item in checks:
        print(f"  {'[OK]' if item['ok'] else '[WARN]'} {item['name']}: {item['detail']}")
    return 0


def _cmd_init(ns: object) -> int:
    from gemini_hub.auto_sync import (
        backfill_recent_sessions,
        install_global_antigravity_skill,
        merge_auto_sync_hook_data,
    )
    from gemini_hub.config import (
        HubConfig,
        get_antigravity_hooks_path,
        get_antigravity_mcp_config_path,
    )
    from gemini_hub.i18n import normalize_language, t
    from gemini_hub.platform import get_platform_adapter
    from gemini_hub.storage import RegistryManager, atomic_write_text, create_storage_backend

    mcp_path, hooks_path = get_antigravity_mcp_config_path(), get_antigravity_hooks_path()
    server_entry = build_mcp_server_entry(getattr(ns, "executable", None))

    if mcp_path.exists():
        try:
            merged_mcp = merge_mcp_config_data(load_strict_json_object(mcp_path), server_entry)
        except ValueError as exc:
            sys.stderr.write(f"Error: Refusing to modify {mcp_path} — {exc}\n")
            return 1
    else:
        merged_mcp = merge_mcp_config_data({}, server_entry)

    existing_hooks: dict[str, Any] | None = None
    if hooks_path.exists():
        try:
            existing_hooks = load_strict_json_object(hooks_path)
        except ValueError as exc:
            sys.stderr.write(f"Error: Refusing to modify {hooks_path} — {exc}\n")
            return 1

    cfg = HubConfig.load()
    non_interactive = bool(getattr(ns, "non_interactive", False)) or not sys.stdin.isatty()
    if getattr(ns, "lang", None):
        cfg.language = normalize_language(getattr(ns, "lang", None))
    elif not non_interactive:
        ans = input("Select language / 选择语言 [1=English, 2=简体中文] (default: auto): ").strip()
        if ans in ("1", "2"):
            cfg.language = "en" if ans == "1" else "zh-CN"

    print(t("init_welcome", lang=cfg.language))
    detected_drives = get_platform_adapter().detect_google_drive_paths()
    mode_arg, hub_dir_arg = getattr(ns, "mode", None), getattr(ns, "hub_dir", None)
    if hub_dir_arg:
        cfg.hub_dir = str(Path(hub_dir_arg).expanduser().resolve())
        cfg.storage_mode = mode_arg if mode_arg in ("local_sync", "pure_api") else "local_sync"
    elif mode_arg in ("local_sync", "pure_api"):
        cfg.storage_mode = mode_arg
        cfg.hub_dir = str(detected_drives[0] / "GeminiHub") if (mode_arg == "local_sync" and detected_drives) else ""
    elif detected_drives:
        cfg.storage_mode, cfg.hub_dir = "local_sync", str(detected_drives[0] / "GeminiHub")
    else:
        cfg.storage_mode, cfg.hub_dir = "pure_api", ""

    cfg_path = cfg.save()
    backend = create_storage_backend(cfg)
    backend.ensure_layout()
    print(f"  [1/3] Config saved -> {cfg_path} (mode={cfg.storage_mode}, hub={backend.root_dir})")
    atomic_write_text(mcp_path, json.dumps(merged_mcp, indent=2, ensure_ascii=False) + "\n")
    print(f"  [2/3] MCP server registered -> {mcp_path}")

    enable_auto = not bool(getattr(ns, "no_auto_sync", False))
    merged_hooks = merge_auto_sync_hook_data(
        existing_hooks or {},
        getattr(ns, "executable", None),
        enable_auto_sync=enable_auto,
    )
    atomic_write_text(hooks_path, json.dumps(merged_hooks, indent=2, ensure_ascii=False) + "\n")
    skill_file = install_global_antigravity_skill()
    try:
        backfilled = backfill_recent_sessions(limit=8)
    except Exception:
        backfilled = 0
    print(f"  [3/3] Windowless auto-sync & direct-read skill active -> {hooks_path}, {skill_file} (backfilled={backfilled})")

    reg = RegistryManager(backend.state_dir).load()
    if not getattr(ns, "skip_auth", False) and cfg.credentials_path.is_file():
        try:
            from gemini_hub.gdocs_writer import GDocsWhiteboardWriter, build_google_services

            drive_svc, docs_svc = build_google_services(cfg, interactive=not non_interactive)
            reg = GDocsWhiteboardWriter(backend.state_dir, drive_svc, docs_svc, cfg.rolling_window_size, cfg.language).ensure_now_doc()
        except Exception:
            pass

    if reg.now_doc_url:
        print(f"\n{t('init_done', lang=cfg.language)}\n  {reg.now_doc_url}\n")
        print(t("init_skill_tip", lang=cfg.language, title=reg.now_doc_title or t("now_doc_title", lang=cfg.language), url=reg.now_doc_url))
    elif cfg.storage_mode == "local_sync":
        now_md = backend.root_dir / f"{t('now_doc_title', lang=cfg.language)}.md"
        print(f"\n✓ {'已启用本地云盘同步目录' if cfg.language == 'zh-CN' else 'Local Google Drive sync enabled'} ({backend.root_dir}) -> {now_md}\n  Optional Docs API auth: `gemini-hub login`")
    else:
        print("\n未检测到本地同步盘，已设为 `pure_api` 模式。请运行 `gemini-hub login` 完成同账号授权。" if cfg.language == "zh-CN" else "\nNo local Google Drive mount detected; configured `pure_api` mode. Run `gemini-hub login` to connect your Google account.")
    return 0


def _cmd_skill(ns: object) -> int:
    from gemini_hub.config import HubConfig
    from gemini_hub.i18n import t
    from gemini_hub.platform import get_platform_adapter

    cfg = HubConfig.load()
    rule_text = t("saved_info_hub_rule", lang=cfg.language, title=t("now_doc_title", lang=cfg.language))
    copied = get_platform_adapter().set_clipboard_text(rule_text)
    saved_info_url = "https://gemini.google.com/saved-info"
    print(f"=== `/hub` Saved Info Rule ({'copied ✓' if copied else 'copy below'}) ===\n  {rule_text}\nSave once at: {saved_info_url}")
    if not getattr(ns, "no_open", False):
        try:
            webbrowser.open(saved_info_url)
        except Exception:
            pass
    return 0


def _cmd_session(ns: object) -> int:
    from gemini_hub.mcp_server import GeminiHubMCPHandler

    action = str(getattr(ns, "action", None) or "list").strip().lower()
    target = str(getattr(ns, "target", None) or "").strip()
    as_json = bool(getattr(ns, "json", False))
    handler = GeminiHubMCPHandler()

    try:
        if action == "list":
            res = handler.call_tool(
                "list_sessions",
                {
                    "source": getattr(ns, "source", "all") or "all",
                    "query": target or getattr(ns, "query", "") or "",
                    "limit": getattr(ns, "limit", 15) or 15,
                },
            )
            if as_json:
                print(json.dumps(res, indent=2, ensure_ascii=False))
            else:
                print(f"=== Sessions ({res['count']}) ===")
                for item in res["sessions"]:
                    ws_part = f" [{item['workspace']}]" if item.get("workspace") else ""
                    print(f"  [{item['short_id']}] ({item['source']}) {item['title']}{ws_part} — {item['updated_at']}")
            return 0

        if action in ("sync", "push"):
            res = handler.call_tool(
                "sync_session",
                {
                    "session": target or "latest",
                    "max_turns": getattr(ns, "turns", 10) or 10,
                    "also_update_now": not bool(getattr(ns, "no_now", False)),
                    "title": getattr(ns, "title", "") or "",
                    "workspace": getattr(ns, "workspace", "") or "",
                },
            )
            if as_json:
                print(json.dumps(res, indent=2, ensure_ascii=False))
            else:
                url_part = f" -> {res['doc_url']}" if res.get("doc_url") else f" -> {res['local_md']}"
                print(f"Synced session [{res['short_id']}] '{res['title']}' ({res['turn_count']} turns){url_part}")
            return 0

        if action in ("read", "get"):
            src_arg = getattr(ns, "source", "auto") or "auto"
            if src_arg == "all":
                src_arg = "auto"
            res = handler.call_tool(
                "read_session",
                {
                    "session": target or "latest",
                    "source": src_arg,
                    "max_turns": getattr(ns, "turns", 10) or 10,
                    "consume_tasks": not bool(getattr(ns, "no_consume", False)),
                },
            )
            if res.get("found") is False:
                if as_json:
                    print(json.dumps(res, indent=2, ensure_ascii=False))
                else:
                    sys.stderr.write(f"Error: No local/synced session matched '{target or 'latest'}'.\n")
                return 1
            if as_json:
                print(json.dumps(res, indent=2, ensure_ascii=False))
            else:
                print(res["content"])
            return 0

        sys.stderr.write(f"Error: Unknown session action '{action}'. Use list, sync, or read.\n")
        return 1
    except Exception as exc:
        sys.stderr.write(f"Error: {exc}\n")
        return 1


def _main_full(args: list[str]) -> int:
    from gemini_hub import __version__

    parser = argparse.ArgumentParser(prog="gemini-hub", description="Zero-daemon on-demand MCP context bridge across Antigravity and Gemini.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("mcp", help="Start MCP server over stdio").set_defaults(func=_cmd_mcp)

    p_init = sub.add_parser("init", help="Configure storage, register MCP server & clean legacy hooks")
    p_init.add_argument("--lang", choices=["en", "zh-CN"])
    p_init.add_argument("--mode", choices=["auto", "local_sync", "pure_api"])
    p_init.add_argument("--hub-dir")
    p_init.add_argument("--executable")
    p_init.add_argument("--skip-auth", action="store_true")
    p_init.add_argument("--no-auto-sync", action="store_true")
    p_init.add_argument("--non-interactive", action="store_true")
    p_init.set_defaults(func=_cmd_init)

    p_login = sub.add_parser("login", aliases=["auth"], help="Authorize Google Drive/Docs OAuth & create fixed Now Doc")
    p_login.add_argument("--credentials-file")
    p_login.set_defaults(func=_cmd_login)

    p_doc = sub.add_parser("doctor", help="Diagnose storage, OAuth, MCP registration & Drive mounts")
    p_doc.add_argument("--json", action="store_true")
    p_doc.set_defaults(func=_cmd_doctor)

    p_skill = sub.add_parser("skill", help="Copy universal `/hub` Saved Info rule & open Gemini settings")
    p_skill.add_argument("--no-open", action="store_true")
    p_skill.set_defaults(func=_cmd_skill)

    p_push = sub.add_parser("push", help="Push a context note into Gemini Hub inbox")
    p_push.add_argument("text", nargs="?", default="")
    p_push.add_argument("--clipboard", "-c", action="store_true")
    p_push.add_argument("--file", "-f")
    p_push.add_argument("--url", default="")
    p_push.add_argument("--workspace", "-w", default="")
    p_push.add_argument("--surface", default="")
    p_push.add_argument("--quiet", "-q", action="store_true")
    p_push.set_defaults(func=_cmd_push)

    p_rec = sub.add_parser("recall", help="Withdraw the latest unread note from inbox")
    p_rec.add_argument("--json", action="store_true")
    p_rec.set_defaults(func=_cmd_recall)

    p_sess = sub.add_parser("session", help="List, sync, or read latest conversations by session name or ID")
    p_sess.add_argument("action", nargs="?", default="list", choices=["list", "sync", "push", "read", "get"])
    p_sess.add_argument("target", nargs="?", default="", help="Session name, short ID/UUID, Doc URL, or 'latest'")
    p_sess.add_argument("--source", "-s", choices=["auto", "all", "antigravity", "gemini"], default="")
    p_sess.add_argument("--query", "-q", default="")
    p_sess.add_argument("--limit", "-n", type=int, default=15)
    p_sess.add_argument("--turns", "-t", type=int, default=10)
    p_sess.add_argument("--title", default="")
    p_sess.add_argument("--workspace", "-w", default="")
    p_sess.add_argument("--no-now", action="store_true")
    p_sess.add_argument("--no-consume", action="store_true")
    p_sess.add_argument("--json", action="store_true")
    p_sess.set_defaults(func=_cmd_session)

    parsed = parser.parse_args(args)
    func = getattr(parsed, "func", None)
    if func is None:
        parser.print_help()
        return 0
    return int(func(parsed))


if __name__ == "__main__":
    raise SystemExit(main())
