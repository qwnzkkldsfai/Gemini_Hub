"""Gemini_Hub Command-Line Interface (`gemini-hub`).

IMPORTANT: Keep module top-level imports minimal so `gemini-hub hook ...`
takes the zero-overhead fast path (<50ms) before loading argparse or heavy SDKs.
"""

from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else list(argv)
    # Ultra-fast <50ms bypass for Antigravity lifecycle hooks
    if len(args) >= 2 and args[0] == "hook":
        from gemini_hub.hooks import run_hook_cli

        return run_hook_cli(args[1:])
    return _main_full(args)


def _resolve_self_executable() -> str:
    """Determine absolute path to the installed `gemini-hub` executable (or python wrapper)."""
    import os
    import shutil

    argv0 = sys.argv[0] if sys.argv else ""
    if argv0:
        candidate = os.path.abspath(argv0)
        base_low = os.path.basename(candidate).lower()
        if base_low.startswith("gemini-hub") and os.path.isfile(candidate):
            return candidate

    # Check sibling Scripts / bin directory of active Python interpreter
    py_dir = os.path.dirname(os.path.abspath(sys.executable))
    for name in ("gemini-hub.exe", "gemini-hub"):
        for cand_dir in (py_dir, os.path.join(py_dir, "Scripts")):
            cand = os.path.join(cand_dir, name)
            if os.path.isfile(cand):
                return cand

    which_hit = shutil.which("gemini-hub")
    if which_hit:
        return os.path.abspath(which_hit)

    return os.path.abspath(sys.executable)


def _cmd_install_hooks(ns: object) -> int:
    from gemini_hub.config import get_antigravity_hooks_path
    from gemini_hub.hooks import merge_antigravity_hooks_file

    exe_override = getattr(ns, "executable", None)
    exe_path = exe_override if exe_override else _resolve_self_executable()
    uninstall = bool(getattr(ns, "uninstall", False))
    hooks_path = get_antigravity_hooks_path()
    merge_antigravity_hooks_file(str(hooks_path), exe_path, uninstall=uninstall)
    if uninstall:
        print(f"Removed gemini-hub-sync from {hooks_path}")
    else:
        print(f"Registered gemini-hub-sync hooks in {hooks_path} -> {exe_path}")
    return 0


def _cmd_push(ns: object) -> int:
    from pathlib import Path

    from gemini_hub.config import HubConfig
    from gemini_hub.i18n import t
    from gemini_hub.platform import get_platform_adapter
    from gemini_hub.storage import PureAPIBackend, create_storage_backend

    cfg = HubConfig.load()
    adapter = get_platform_adapter()

    text = getattr(ns, "text", None) or ""
    file_arg = getattr(ns, "file", None)
    use_clipboard = bool(getattr(ns, "clipboard", False))

    if file_arg:
        text = Path(file_arg).read_text(encoding="utf-8")
    elif use_clipboard:
        text = adapter.get_clipboard_text()
    elif not text and not sys.stdin.isatty():
        text = sys.stdin.read()

    if not text or not text.strip():
        sys.stderr.write("Error: No content to push (empty argument/clipboard/stdin).\n")
        return 1

    drive_service = None
    if cfg.storage_mode == "pure_api" and cfg.token_path.is_file():
        try:
            from gemini_hub.gdocs_writer import build_google_services

            drive_service, _ = build_google_services(cfg, interactive=False)
        except Exception:
            drive_service = None

    backend = create_storage_backend(cfg, drive_service=drive_service)
    surface = getattr(ns, "surface", None) or ("clipboard_hotkey" if use_clipboard else "cli")
    note = backend.push_note(
        text.strip(),
        source_device=cfg.device_name,
        source_surface=surface,
        source_url=getattr(ns, "url", "") or "",
        workspace_hint=getattr(ns, "workspace", "") or "",
    )
    if isinstance(backend, PureAPIBackend) and drive_service is not None:
        try:
            backend.sync_from_remote()
        except Exception:
            pass

    if not getattr(ns, "quiet", False):
        print(f"Pushed note {note.note_id} -> {note.file_path}")
        if cfg.notifications_enabled:
            adapter.notify(
                t("notify_pushed_title", lang=cfg.language),
                t("notify_pushed_body", lang=cfg.language, chars=len(note.content)),
            )
    return 0


def _cmd_recall(ns: object) -> int:
    import json

    from gemini_hub.config import HubConfig
    from gemini_hub.i18n import t
    from gemini_hub.platform import get_platform_adapter
    from gemini_hub.storage import create_storage_backend

    cfg = HubConfig.load()
    drive_service = None
    if cfg.storage_mode == "pure_api" and cfg.token_path.is_file():
        try:
            from gemini_hub.gdocs_writer import build_google_services

            drive_service, _ = build_google_services(cfg, interactive=False)
        except Exception:
            drive_service = None

    backend = create_storage_backend(cfg, drive_service=drive_service)
    note = backend.recall_latest_note()
    if note is None:
        if getattr(ns, "json", False):
            print(json.dumps({"recalled": False, "note": None}))
        else:
            print("No unread notes in inbox to recall.")
        return 0

    if getattr(ns, "json", False):
        print(
            json.dumps(
                {
                    "recalled": True,
                    "note": {
                        "id": note.note_id,
                        "created_at": note.created_at,
                        "source_surface": note.source_surface,
                        "source_url": note.source_url,
                        "content": note.content,
                    },
                },
                ensure_ascii=False,
            )
        )
    else:
        print(f"Recalled note {note.note_id}:\n{note.content}")

    if cfg.notifications_enabled:
        get_platform_adapter().notify(
            t("notify_pushed_title", lang=cfg.language),
            t("notify_recalled_body", lang=cfg.language),
        )
    return 0


def _cmd_sync_now(ns: object) -> int:
    import json
    from pathlib import Path

    from gemini_hub.config import HubConfig
    from gemini_hub.gdocs_writer import GDocsWhiteboardWriter, build_google_services
    from gemini_hub.storage import PureAPIBackend, create_storage_backend
    from gemini_hub.summarizer import (
        TranscriptCursorStore,
        TranscriptDelta,
        format_handoff_entry_markdown,
        infer_workspace_name,
        read_transcript_delta,
        summarize_delta,
    )

    cfg = HubConfig.load()
    payload: dict[str, object] = {}
    payload_file = getattr(ns, "payload_file", None)
    if payload_file:
        p_path = Path(payload_file)
        if p_path.is_file():
            try:
                loaded = json.loads(p_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    payload = loaded
            finally:
                if getattr(ns, "delete_payload", False):
                    p_path.unlink(missing_ok=True)

    conv_id = str(
        getattr(ns, "conversation_id", None) or payload.get("conversationId") or "manual-sync"
    )
    transcript_str = str(
        getattr(ns, "transcript", None) or payload.get("transcriptPath") or ""
    )
    raw_wps = payload.get("workspacePaths")
    workspace_paths: list[str] = (
        [str(x) for x in raw_wps] if isinstance(raw_wps, list) else []
    )
    ws_arg = getattr(ns, "workspace", None)
    if ws_arg:
        workspace_paths.insert(0, str(ws_arg))

    model_name = str(payload.get("modelName") or "")
    last_user_input = str(payload.get("lastUserInput") or getattr(ns, "summary", "") or "")

    cursor_store = TranscriptCursorStore(cfg.cursors_path)
    if transcript_str:
        delta = read_transcript_delta(
            Path(transcript_str),
            conv_id,
            cursor_store=cursor_store,
            workspace_paths=workspace_paths,
            last_user_input_fallback=last_user_input,
        )
    else:
        delta = TranscriptDelta(
            conversation_id=conv_id,
            new_offset=0,
            user_intents=[last_user_input] if last_user_input else ["Manual sync checkpoint"],
        )

    if not delta.has_meaningful_activity and not getattr(ns, "force", False):
        return 0

    workspace_name = infer_workspace_name(workspace_paths)
    entry = summarize_delta(
        delta,
        device_name=cfg.device_name,
        workspace_name=workspace_name,
        model_name=model_name,
        lang=cfg.language,
        llm_enabled=cfg.llm_enabled,
        llm_model=cfg.llm_model,
    )

    drive_service = None
    docs_service = None
    if cfg.token_path.is_file():
        try:
            drive_service, docs_service = build_google_services(cfg, interactive=False)
        except Exception:
            drive_service, docs_service = None, None

    backend = create_storage_backend(cfg, drive_service=drive_service)
    backend.ensure_layout()
    if isinstance(backend, PureAPIBackend) and drive_service is not None:
        try:
            backend.sync_registry()
        except Exception:
            pass

    md_archive = format_handoff_entry_markdown(entry, lang=cfg.language)
    backend.save_session_archive(conv_id, md_archive, workspace_name=workspace_name)

    writer = GDocsWhiteboardWriter(
        state_dir=backend.state_dir,
        drive_service=drive_service,
        docs_service=docs_service,
        rolling_window_size=cfg.rolling_window_size,
        lang=cfg.language,
    )
    res = writer.update_handoff(entry)

    if isinstance(backend, PureAPIBackend) and drive_service is not None:
        try:
            backend.sync_registry()
        except Exception:
            pass

    if not payload_file:
        print(
            f"Synced workspace '{workspace_name}' (Now Doc ID: {res['now_doc_id'] or 'local-only'})"
        )
    return 0


def _discover_oauth_credentials_file(explicit_arg: str | None):
    """Resolve explicit path, glob pattern, or auto-discover newest client_secret*.json in ~/Downloads."""
    import glob
    from pathlib import Path

    if explicit_arg:
        expanded_str = explicit_arg.strip()
        direct = Path(expanded_str).expanduser()
        if direct.is_file():
            return direct.resolve()
        # Support wildcard globs or accidental 'client_secret_xxx.json' placeholder
        glob_matches = [Path(p) for p in glob.glob(str(direct)) if Path(p).is_file()]
        if glob_matches:
            glob_matches.sort(key=lambda p: p.stat().st_mtime, reverse=True)
            return glob_matches[0].resolve()
        if "xxx" in direct.name.lower() and direct.parent.is_dir():
            siblings = sorted(
                direct.parent.glob("client_secret*.json"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            if siblings:
                return siblings[0].resolve()
        return None

    # Auto-scan ~/Downloads and current working directory when --credentials-file is omitted
    search_dirs = [Path.cwd(), Path.home() / "Downloads"]
    candidates: list[Path] = []
    for d in search_dirs:
        if not d.is_dir():
            continue
        candidates.extend(p for p in d.glob("client_secret*.json") if p.is_file())
        cand_cred = d / "credentials.json"
        if cand_cred.is_file():
            candidates.append(cand_cred)
    if candidates:
        candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        return candidates[0].resolve()
    return None


def _cmd_auth(ns: object) -> int:
    import shutil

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
            if cfg.language == "zh-CN":
                sys.stderr.write(
                    "未找到 Google OAuth 桌面客户端凭据文件（client_secret_*.json）。\n"
                    "请先在 Google Cloud Console 创建「桌面应用 (Desktop app)」OAuth 客户端并下载 JSON 到「下载 (Downloads)」文件夹，\n"
                    f"随后直接运行 `gemini-hub auth`（它会自动从 Downloads 识别），或手动放入：{cfg.credentials_path}\n"
                )
            else:
                sys.stderr.write(
                    "Google OAuth Desktop client JSON (client_secret_*.json) not found.\n"
                    "Download a 'Desktop app' OAuth client JSON from Google Cloud Console into ~/Downloads,\n"
                    f"then simply run `gemini-hub auth` (auto-detected), or place it at: {cfg.credentials_path}\n"
                )
            return 1

    drive_service, docs_service = build_google_services(cfg, interactive=True)
    backend = create_storage_backend(cfg, drive_service=drive_service)
    backend.ensure_layout()
    if isinstance(backend, PureAPIBackend):
        backend.sync_registry()

    writer = GDocsWhiteboardWriter(
        state_dir=backend.state_dir,
        drive_service=drive_service,
        docs_service=docs_service,
        rolling_window_size=cfg.rolling_window_size,
        lang=cfg.language,
    )
    reg = writer.ensure_now_doc()
    if isinstance(backend, PureAPIBackend):
        backend.sync_registry()

    print(t("init_done", lang=cfg.language))
    print(f"  {reg.now_doc_url}\n")
    doc_title = reg.now_doc_title or t("now_doc_title", lang=cfg.language)
    print(t("init_skill_tip", lang=cfg.language, title=doc_title, url=reg.now_doc_url))
    return 0


def _cmd_doctor(ns: object) -> int:
    import json
    import urllib.request

    from gemini_hub.config import HubConfig, get_antigravity_hooks_path
    from gemini_hub.i18n import t
    from gemini_hub.platform import get_platform_adapter
    from gemini_hub.storage import RegistryManager, create_storage_backend

    cfg = HubConfig.load()
    adapter = get_platform_adapter()
    backend = create_storage_backend(cfg)
    hooks_path = get_antigravity_hooks_path()

    checks: list[dict[str, object]] = []

    # 1. Storage check
    try:
        backend.ensure_layout()
        storage_ok = backend.inbox_dir.is_dir()
    except Exception:
        storage_ok = False
    checks.append(
        {
            "name": "storage_backend",
            "ok": storage_ok,
            "detail": f"mode={backend.mode_name}, inbox={backend.inbox_dir}",
        }
    )

    # 2. Whiteboard & OAuth status (in local_sync mode, Google Drive Desktop syncs .md whiteboards zero-OAuth!)
    reg = RegistryManager(backend.state_dir).load()
    has_token = cfg.token_path.is_file()
    is_local_sync = backend.mode_name == "local_sync"
    checks.append(
        {
            "name": "whiteboard_and_oauth",
            "ok": is_local_sync or (has_token and bool(reg.now_doc_id)),
            "detail": (
                f"local_drive_md={'enabled (zero-OAuth)' if is_local_sync else 'no'}, "
                f"oauth_token={has_token}, gdoc_id={reg.now_doc_id or 'optional_in_local_sync'}"
            ),
        }
    )

    # 3. Antigravity Hooks check
    hooks_ok = False
    if hooks_path.is_file():
        try:
            hdata = json.loads(hooks_path.read_text(encoding="utf-8"))
            hooks_ok = isinstance(hdata, dict) and "gemini-hub-sync" in hdata
        except Exception:
            hooks_ok = False
    checks.append(
        {
            "name": "antigravity_hooks",
            "ok": hooks_ok,
            "detail": str(hooks_path),
        }
    )

    # 4. Local Daemon HTTP check
    daemon_url = f"http://{cfg.daemon_host}:{cfg.daemon_port}/api/v1/health"
    daemon_ok = False
    try:
        with urllib.request.urlopen(daemon_url, timeout=1.0) as resp:
            daemon_ok = resp.status == 200
    except Exception:
        daemon_ok = False
    checks.append(
        {
            "name": "local_daemon",
            "ok": daemon_ok,
            "detail": daemon_url,
        }
    )

    # 5. Platform & Clipboard check
    wayland_info = " (Wayland)" if adapter.is_wayland() else ""
    checks.append(
        {
            "name": "platform_adapter",
            "ok": True,
            "detail": f"os={adapter.name}{wayland_info}, drive_mounts={len(adapter.detect_google_drive_paths())}",
        }
    )

    if getattr(ns, "json", False):
        print(json.dumps({"checks": checks}, indent=2, ensure_ascii=False))
        return 0

    print(t("doctor_header", lang=cfg.language))
    for item in checks:
        icon = "[OK]" if item["ok"] else "[WARN]"
        print(f"  {icon} {item['name']}: {item['detail']}")
    if adapter.is_wayland():
        print(f"\n  Tip: {t('wayland_hotkey_hint', lang=cfg.language)}")
    return 0


def _cmd_service(ns: object) -> int:
    from gemini_hub.platform import get_platform_adapter

    adapter = get_platform_adapter()
    action = getattr(ns, "service_action", "print")
    dry_run = bool(getattr(ns, "dry_run", False))
    exe_args = [_resolve_self_executable(), "daemon", "run"]

    if action == "print":
        path, content = adapter.render_service_definition(exe_args)
        print(f"# Target path: {path}\n{content}")
        return 0
    if action == "install":
        res = adapter.install_autostart_service(exe_args, dry_run=dry_run)
        print(res.message)
        return 0 if res.success else 1
    if action == "uninstall":
        ok = adapter.uninstall_autostart_service(dry_run=dry_run)
        print("Service uninstalled." if ok else "Failed to uninstall service.")
        return 0 if ok else 1
    if action == "status":
        path, _ = adapter.render_service_definition(exe_args)
        exists = path.is_file()
        print(f"Autostart service file ({path}): {'INSTALLED' if exists else 'NOT INSTALLED'}")
        return 0
    return 1


def _cmd_init(ns: object) -> int:
    from pathlib import Path

    from gemini_hub.config import HubConfig, get_antigravity_hooks_path
    from gemini_hub.hooks import merge_antigravity_hooks_file
    from gemini_hub.i18n import normalize_language, t
    from gemini_hub.platform import get_platform_adapter
    from gemini_hub.storage import RegistryManager, create_storage_backend

    cfg = HubConfig.load()
    non_interactive = bool(getattr(ns, "non_interactive", False)) or not sys.stdin.isatty()

    lang_arg = getattr(ns, "lang", None)
    if lang_arg:
        cfg.language = normalize_language(lang_arg)
    elif not non_interactive:
        ans = input("Select language / 选择语言 [1=English, 2=简体中文] (default: auto): ").strip()
        if ans == "1":
            cfg.language = "en"
        elif ans == "2":
            cfg.language = "zh-CN"

    print(t("init_welcome", lang=cfg.language))

    adapter = get_platform_adapter()
    detected_drives = adapter.detect_google_drive_paths()
    mode_arg = getattr(ns, "mode", None)
    hub_dir_arg = getattr(ns, "hub_dir", None)

    if hub_dir_arg:
        cfg.hub_dir = str(Path(hub_dir_arg).expanduser().resolve())
        cfg.storage_mode = mode_arg or "local_sync"
    elif mode_arg in ("local_sync", "pure_api"):
        cfg.storage_mode = mode_arg
        if mode_arg == "local_sync" and detected_drives:
            cfg.hub_dir = str(detected_drives[0] / "GeminiHub")
    elif detected_drives:
        cfg.storage_mode = "local_sync"
        cfg.hub_dir = str(detected_drives[0] / "GeminiHub")
    else:
        cfg.storage_mode = "pure_api"

    cfg_path = cfg.save()
    backend = create_storage_backend(cfg)
    backend.ensure_layout()
    print(f"  [1/4] Config saved -> {cfg_path} (mode={cfg.storage_mode}, hub={backend.root_dir})")

    # Register Antigravity lifecycle hooks
    hooks_path = get_antigravity_hooks_path()
    exe_path = _resolve_self_executable()
    merge_antigravity_hooks_file(str(hooks_path), exe_path)
    print(f"  [2/4] Antigravity hooks registered -> {hooks_path}")

    # Optional OAuth & fixed Now Doc creation
    reg = RegistryManager(backend.state_dir).load()
    if not getattr(ns, "skip_auth", False) and cfg.credentials_path.is_file():
        try:
            from gemini_hub.gdocs_writer import GDocsWhiteboardWriter, build_google_services

            drive_svc, docs_svc = build_google_services(cfg, interactive=not non_interactive)
            writer = GDocsWhiteboardWriter(
                state_dir=backend.state_dir,
                drive_service=drive_svc,
                docs_service=docs_svc,
                rolling_window_size=cfg.rolling_window_size,
                lang=cfg.language,
            )
            reg = writer.ensure_now_doc()
            print(f"  [3/4] Google Docs verified -> {reg.now_doc_title}")
        except Exception as exc:
            print(f"  [3/4] OAuth skipped/deferred ({exc}). Run `gemini-hub auth` once credentials.json is ready.")
    else:
        print(
            f"  [3/4] Place Google OAuth Desktop client JSON at {cfg.credentials_path} and run `gemini-hub auth`."
        )

    # Optional autostart service
    if not getattr(ns, "skip_service", False) and not non_interactive:
        ans_svc = input("Install background daemon on login? [Y/n]: ").strip().lower()
        if ans_svc in ("", "y", "yes"):
            svc_res = adapter.install_autostart_service([exe_path, "daemon", "run"])
            print(f"  [4/4] {svc_res.message}")
        else:
            print("  [4/4] Skipped autostart service (install anytime via `gemini-hub service install`).")
    else:
        print("  [4/4] Autostart ready (`gemini-hub service install` to enable on login).")

    if reg.now_doc_url:
        doc_title = reg.now_doc_title or t("now_doc_title", lang=cfg.language)
        print(f"\n{t('init_done', lang=cfg.language)}\n  {reg.now_doc_url}\n")
        print(t("init_skill_tip", lang=cfg.language, title=doc_title, url=reg.now_doc_url))
    elif cfg.storage_mode == "local_sync":
        now_md_name = f"{t('now_doc_title', lang=cfg.language)}.md"
        if cfg.language == "zh-CN":
            print(
                f"\n✓ 已启用「本地同步盘免鉴权模式」({backend.root_dir}) — 无需配置 Google Cloud OAuth！\n"
                f"  每次对话结束将自动原地更新：{backend.root_dir / now_md_name}\n"
                f"  在 Gemini 中直接输入 `@Google Drive Gemini Hub Now`（或点击 `+` 从云端硬盘选择该文件）即可秒读最新进展！"
            )
        else:
            print(
                f"\n✓ Zero-OAuth Local Drive Sync enabled ({backend.root_dir}) — No Google Cloud setup needed!\n"
                f"  Auto-updated whiteboard: {backend.root_dir / now_md_name}\n"
                "  In Gemini, simply type `@Google Drive Gemini Hub Now` (or attach it from Drive) to read instant context!"
            )
    elif cfg.language == "zh-CN":
        print(
            "\n本地初始化已完成！下一步只需把从 Google Cloud Console 下载的 OAuth JSON 放入系统「下载 (Downloads)」文件夹，\n"
            "然后直接运行：\n"
            "  gemini-hub auth\n"
            "即可自动生成并打印《⚡ 刚刚 (Gemini Hub Now)》专属云端白板链接。"
        )
    else:
        print(
            "\nLocal setup complete! Next, download your Google Cloud Desktop OAuth JSON into ~/Downloads and run:\n"
            "  gemini-hub auth\n"
            "to create and print your dedicated '⚡ Gemini Hub - Now' Google Doc URL."
        )
    return 0


def _cmd_daemon(ns: object) -> int:
    from gemini_hub.config import HubConfig
    from gemini_hub.daemon import (
        probe_running_daemon,
        run_daemon_blocking,
        start_daemon_detached,
        stop_running_daemon,
    )

    cfg = HubConfig.load()
    host = getattr(ns, "host", None) or cfg.daemon_host
    port = int(getattr(ns, "port", None) or cfg.daemon_port)
    enable_hotkey = not bool(getattr(ns, "no_hotkey", False))
    enable_poll = not bool(getattr(ns, "no_poll", False))
    foreground = bool(getattr(ns, "foreground", False))
    action = getattr(ns, "daemon_action", None)

    # Default: `gemini-hub daemon` always detaches invisibly (`start`) unless `--foreground` or `run` is given.
    if action is None:
        action = "run" if foreground else "start"
    elif foreground and action == "start":
        action = "run"

    if action == "run":
        return run_daemon_blocking(
            cfg,
            host=host,
            port=port,
            enable_hotkey=enable_hotkey,
            enable_poll=enable_poll,
        )

    if action == "stop":
        stopped = stop_running_daemon(cfg, host=host, port=port)
        if cfg.language == "zh-CN":
            print("✓ 守护进程已停止。" if stopped else "守护进程当前未运行。")
        else:
            print("✓ Daemon stopped." if stopped else "Daemon is not running.")
        return 0

    if action == "status":
        health = probe_running_daemon(host, port)
        if health is None:
            if cfg.language == "zh-CN":
                print(f"[OFFLINE] 守护进程未运行 (http://{host}:{port})。可执行 `gemini-hub daemon` 后台启动。")
            else:
                print(f"[OFFLINE] Daemon not running on http://{host}:{port}. Run `gemini-hub daemon` to start.")
            return 1
        print(
            f"[ONLINE] pid={health.get('pid')} url=http://{host}:{port} "
            f"mode={health.get('storage_mode')} inbox={health.get('unread_count')}"
        )
        return 0

    if action == "restart":
        stop_running_daemon(cfg, host=host, port=port)
        action = "start"

    if action == "start":
        info = start_daemon_detached(
            cfg,
            host=host,
            port=port,
            enable_hotkey=enable_hotkey,
            enable_poll=enable_poll,
        )
        pid = info.get("pid")
        log_p = info.get("log_path")
        if cfg.language == "zh-CN":
            state_str = "已在后台运行中" if info.get("already_running") else "已在后台无窗口启动"
            print(
                f"✓ Gemini Hub 守护进程{state_str} (PID: {pid})\n"
                f"  监听地址: http://{host}:{port}\n"
                f"  全局热键: 投递剪贴板={cfg.hotkey}  |  一键粘贴最新进展={cfg.paste_hotkey}\n"
                f"  日志文件: {log_p}\n"
                "  当前终端可继续操作或直接关闭！（查看状态: `gemini-hub daemon status` | 停止: `gemini-hub daemon stop`）"
            )
        else:
            state_str = "already running" if info.get("already_running") else "started in background"
            print(
                f"✓ Gemini Hub daemon {state_str} (PID: {pid})\n"
                f"  Listening: http://{host}:{port}  |  Hotkey: {cfg.hotkey}\n"
                f"  Log file:  {log_p}\n"
                "  You may safely close this terminal! (`gemini-hub daemon status` | `gemini-hub daemon stop`)"
            )
        return 0

    return 1


def _cmd_mcp(_ns: object) -> int:
    from gemini_hub.mcp_server import run_mcp_stdio_server

    return run_mcp_stdio_server()


def _cmd_skill(ns: object) -> int:
    import webbrowser

    from gemini_hub.config import HubConfig
    from gemini_hub.i18n import t
    from gemini_hub.platform import get_platform_adapter

    cfg = HubConfig.load()
    doc_title = t("now_doc_title", lang=cfg.language)
    rule_text = t("saved_info_hub_rule", lang=cfg.language, title=doc_title)
    copied = get_platform_adapter().set_clipboard_text(rule_text)

    saved_info_url = "https://gemini.google.com/saved-info"
    if cfg.language == "zh-CN":
        print("=== 全端通用 `/hub` 技能一键配置（网页端 + Desktop + 浏览器边栏） ===\n")
        print(f"规则内容（{'已自动复制到你的剪贴板 ✓' if copied else '请复制以下文字'}）：\n")
        print(f"  {rule_text}\n")
        print(
            "配置步骤（仅需一次，账号云端自动同步至三端）：\n"
            f"  1. 打开 Gemini「已保存的信息」页面：{saved_info_url}\n"
            "  2. 点击「添加（Add）」，直接按 Ctrl+V 粘贴上方规则并保存；\n"
            "  3. 完成！以后无论在 Gemini 网页版、Gemini Desktop 桌面端，还是 Chrome 右侧边栏，\n"
            "     直接在聊天框输入 `/hub 你的问题` 即可自动读取最新白板（网页端敲 `/hub` 还可按 Tab 零延迟本地展开）！"
        )
    else:
        print("=== Universal `/hub` Command Setup (Web + Desktop + Chrome Sidebar) ===\n")
        print(f"Rule text ({'copied to clipboard ✓' if copied else 'copy below'}):\n")
        print(f"  {rule_text}\n")
        print(
            "One-time setup (syncs across your Google account):\n"
            f"  1. Open Gemini Saved Info: {saved_info_url}\n"
            "  2. Click 'Add', press Ctrl+V / Cmd+V to paste the rule above, and Save.\n"
            "  3. Done! Type `/hub <your question>` in Gemini Web, Desktop, or Chrome Sidebar anytime!"
        )

    if not getattr(ns, "no_open", False):
        try:
            webbrowser.open(saved_info_url)
        except Exception:
            pass
    return 0


def _main_full(args: list[str]) -> int:
    import argparse

    from gemini_hub import __version__

    parser = argparse.ArgumentParser(
        prog="gemini-hub",
        description="Cross-platform zero-latency context bridge between Antigravity and Gemini.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command")

    # init
    p_init = sub.add_parser("init", help="Interactive setup wizard")
    p_init.add_argument("--lang", choices=["en", "zh-CN"], help="Interface & document language")
    p_init.add_argument("--mode", choices=["auto", "local_sync", "pure_api"], help="Storage backend mode")
    p_init.add_argument("--hub-dir", help="Custom Google Drive sync directory path")
    p_init.add_argument("--skip-auth", action="store_true", help="Skip OAuth browser authorization")
    p_init.add_argument("--skip-service", action="store_true", help="Skip autostart service prompt")
    p_init.add_argument("--non-interactive", action="store_true", help="Run without interactive prompts")
    p_init.set_defaults(func=_cmd_init)

    # auth
    p_auth = sub.add_parser("auth", help="Authorize Google Drive/Docs OAuth & create fixed Now Doc")
    p_auth.add_argument("--credentials-file", help="Path to downloaded OAuth client_secret.json")
    p_auth.set_defaults(func=_cmd_auth)

    # doctor
    p_doc = sub.add_parser("doctor", help="Diagnose storage, OAuth, hooks, daemon & clipboard")
    p_doc.add_argument("--json", action="store_true", help="Output machine-readable JSON")
    p_doc.set_defaults(func=_cmd_doctor)

    # push
    p_push = sub.add_parser("push", help="Push a context note into Antigravity inbox")
    p_push.add_argument("text", nargs="?", default="", help="Note text to push")
    p_push.add_argument("--clipboard", "-c", action="store_true", help="Read note content from system clipboard")
    p_push.add_argument("--file", "-f", help="Read note content from file")
    p_push.add_argument("--url", default="", help="Source webpage URL")
    p_push.add_argument("--workspace", "-w", default="", help="Target workspace name hint")
    p_push.add_argument("--surface", default="", help="Source surface identifier")
    p_push.add_argument("--quiet", "-q", action="store_true", help="Suppress output and desktop notifications")
    p_push.set_defaults(func=_cmd_push)

    # recall
    p_rec = sub.add_parser("recall", help="Withdraw the latest unread note from inbox")
    p_rec.add_argument("--json", action="store_true", help="Output JSON")
    p_rec.set_defaults(func=_cmd_recall)

    # sync-now
    p_sync = sub.add_parser("sync-now", help="Summarize session delta & overwrite fixed Google Doc")
    p_sync.add_argument("--transcript", help="Path to Antigravity transcript.jsonl")
    p_sync.add_argument("--conversation-id", help="Conversation ID")
    p_sync.add_argument("--workspace", help="Workspace path or name")
    p_sync.add_argument("--summary", help="Manual summary fallback text")
    p_sync.add_argument("--payload-file", help="Internal JSON payload path from Stop hook")
    p_sync.add_argument("--delete-payload", action="store_true", help="Remove payload file after reading")
    p_sync.add_argument("--force", action="store_true", help="Sync even if transcript delta is empty")
    p_sync.set_defaults(func=_cmd_sync_now)

    # install-hooks
    p_hooks = sub.add_parser("install-hooks", help="Register or remove Antigravity lifecycle hooks")
    p_hooks.add_argument("--executable", help="Override path to gemini-hub executable")
    p_hooks.add_argument("--uninstall", action="store_true", help="Remove gemini-hub-sync from hooks.json")
    p_hooks.set_defaults(func=_cmd_install_hooks)

    # service
    p_svc = sub.add_parser("service", help="Manage OS login autostart daemon")
    p_svc.add_argument("service_action", choices=["install", "uninstall", "status", "print"], nargs="?", default="status")
    p_svc.add_argument("--dry-run", action="store_true", help="Render without writing or activating")
    p_svc.set_defaults(func=_cmd_service)

    # daemon
    p_daemon = sub.add_parser("daemon", help="Manage background daemon (start/stop/restart/status/run)")
    p_daemon.add_argument(
        "daemon_action",
        choices=["start", "stop", "restart", "status", "run"],
        nargs="?",
        default=None,
        help="Lifecycle action (defaults to detached background `start` in interactive terminals)",
    )
    p_daemon.add_argument("--foreground", "-f", action="store_true", help="Run in foreground instead of detaching")
    p_daemon.add_argument("--host", help="Bind host (default: 127.0.0.1)")
    p_daemon.add_argument("--port", type=int, help="Bind port (default: 18765)")
    p_daemon.add_argument("--no-hotkey", action="store_true", help="Disable global hotkey listener")
    p_daemon.add_argument("--no-poll", action="store_true", help="Disable PureAPIBackend background polling")
    p_daemon.set_defaults(func=_cmd_daemon)

    # mcp
    p_mcp = sub.add_parser("mcp", help="Start Model Context Protocol (MCP) server over stdio")
    p_mcp.set_defaults(func=_cmd_mcp)

    # skill
    p_skill = sub.add_parser(
        "skill",
        help="Copy universal `/hub` Saved Info rule to clipboard & open Gemini settings",
    )
    p_skill.add_argument("--no-open", action="store_true", help="Do not open browser automatically")
    p_skill.set_defaults(func=_cmd_skill)

    # hook (fallback help if called as `gemini-hub hook` without event arg)
    p_hook = sub.add_parser("hook", help="Antigravity lifecycle hook bridge")
    p_hook.add_argument("event", choices=["session-start", "pre-invocation", "stop"])

    parsed = parser.parse_args(args)
    func = getattr(parsed, "func", None)
    if func is None:
        parser.print_help()
        return 0
    return int(func(parsed))


if __name__ == "__main__":
    raise SystemExit(main())
