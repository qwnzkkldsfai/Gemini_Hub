"""Ultra-lightweight Antigravity Lifecycle Hooks entrypoint (<50ms read path).

CRITICAL PERFORMANCE CONSTRAINT:
Never import heavy third-party packages (`googleapiclient`, `platformdirs`,
`pyperclip`, `pynput`, `google.genai`, `mcp`) at module top level.
`session-start` and `pre-invocation` execute purely with minimal C-backed Python stdlib.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time

WINDOWS_CREATE_NO_WINDOW = 0x08000000
WINDOWS_DETACHED_PROCESS = 0x00000008
WINDOWS_CREATE_NEW_PROCESS_GROUP = 0x00000200


def _fast_config_dir() -> str:
    override = os.environ.get("GEMINI_HUB_CONFIG_DIR")
    if override:
        return os.path.abspath(os.path.expanduser(override))
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA") or os.path.expanduser("~\\AppData\\Roaming")
        return os.path.join(appdata, "gemini-hub")
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/Application Support/gemini-hub")
    xdg = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(xdg, "gemini-hub")


def _fast_cache_dir() -> str:
    override = os.environ.get("GEMINI_HUB_CACHE_DIR")
    if override:
        return os.path.abspath(os.path.expanduser(override))
    if sys.platform == "win32":
        local_app = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~\\AppData\\Local")
        return os.path.join(local_app, "gemini-hub", "Cache")
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/Caches/gemini-hub")
    xdg = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return os.path.join(xdg, "gemini-hub")


def _load_fast_paths() -> tuple[str, str, str]:
    """Return (inbox_dir, archive_inbox_dir, language) in <0.2ms without heavy imports."""
    cfg_file = os.path.join(_fast_config_dir(), "config.json")
    lang = "en"
    if os.path.isfile(cfg_file):
        try:
            with open(cfg_file, encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                lang = "zh-CN" if str(data.get("language", "")).lower().startswith("zh") else "en"
                inbox = data.get("_resolved_inbox_dir")
                arch = data.get("_resolved_archive_inbox_dir")
                if inbox and arch:
                    return str(inbox), str(arch), lang
                hub_dir = str(data.get("hub_dir") or "").strip()
                mode = str(data.get("storage_mode") or "auto")
                if mode != "pure_api" and hub_dir:
                    root = os.path.expanduser(hub_dir)
                    return (
                        os.path.join(root, "inbox"),
                        os.path.join(root, "archive", "inbox"),
                        lang,
                    )
        except Exception:
            pass

    mirror_root = os.path.join(_fast_cache_dir(), "mirror")
    return (
        os.path.join(mirror_root, "inbox"),
        os.path.join(mirror_root, "archive", "inbox"),
        lang,
    )


def _fast_parse_frontmatter(raw: str) -> tuple[dict[str, str], str]:
    text = raw.replace("\r\n", "\n")
    meta: dict[str, str] = {}
    body = text.strip()
    if text.startswith("---\n"):
        end_idx = text.find("\n---\n", 4)
        if end_idx != -1:
            header = text[4:end_idx]
            body = text[end_idx + 5 :].strip()
            for line in header.split("\n"):
                sep = line.find(":")
                if sep != -1:
                    k = line[:sep].strip()
                    v = line[sep + 1 :].strip()
                    if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
                        try:
                            v = json.loads(v)
                        except Exception:
                            v = v[1:-1]
                    elif len(v) >= 2 and v[0] == "'" and v[-1] == "'":
                        v = v[1:-1]
                    meta[k] = str(v)
    return meta, body


def _matches_workspace(hint: str, workspace_paths: list[str]) -> bool:
    hint_clean = hint.strip()
    if not hint_clean or not workspace_paths:
        return True
    hint_low = hint_clean.lower()
    for wp in workspace_paths:
        if not isinstance(wp, str):
            continue
        wp_norm = wp.rstrip("/\\")
        base = os.path.basename(wp_norm).lower()
        if hint_low == base or hint_low in wp_norm.lower():
            return True
    return False


def _replace_with_retry(src: str, dst: str) -> bool:
    for attempt in range(5):
        try:
            os.replace(src, dst)
            return True
        except OSError:
            if attempt == 4:
                return False
            time.sleep(0.015 * (2**attempt))
    return False


def _format_handoff_message(items: list[tuple[dict[str, str], str]], lang: str) -> str:
    count = len(items)
    if lang == "zh-CN":
        intro = f"用户刚从 Gemini / 浏览器向当前工作区投递了 {count} 条上下文纸条："
    else:
        intro = f"The user sent {count} context note(s) from Gemini / Browser into this workspace:"

    blocks = ["[Gemini Hub Context Handoff]", intro]
    for idx, (meta, body) in enumerate(items, start=1):
        surface = meta.get("source_surface") or "gemini"
        device = meta.get("source_device") or "unknown"
        created = meta.get("created_at") or ""
        url = meta.get("source_url") or ""
        url_part = f" | URL: {url}" if url else ""
        if lang == "zh-CN":
            hdr = f"--- 纸条 #{idx} | 来源: {surface} ({device}) | 时间: {created}{url_part} ---"
        else:
            hdr = f"--- Note #{idx} | From: {surface} ({device}) | At: {created}{url_part} ---"
        blocks.append(f"{hdr}\n{body}")
    return "\n\n".join(blocks)


def handle_read_hook(stdin_payload: dict[str, object]) -> dict[str, object]:
    """Process `session-start` or `pre-invocation` in <5ms pure stdlib."""
    inbox_dir, archive_dir, lang = _load_fast_paths()
    if not os.path.isdir(inbox_dir):
        return {"injectSteps": []}

    md_names: list[str] = []
    try:
        with os.scandir(inbox_dir) as it:
            for entry in it:
                name = entry.name
                if (
                    not name.startswith(".")
                    and name.lower().endswith((".md", ".txt"))
                    and entry.is_file()
                ):
                    md_names.append(name)
    except OSError:
        return {"injectSteps": []}

    if not md_names:
        return {"injectSteps": []}

    md_names.sort()
    raw_wps = stdin_payload.get("workspacePaths")
    workspace_paths = [str(p) for p in raw_wps] if isinstance(raw_wps, list) else []
    inv_num = stdin_payload.get("invocationNum")
    is_mid_turn_loop = isinstance(inv_num, int) and inv_num > 1

    consumed_items: list[tuple[dict[str, str], str]] = []
    archive_created = False

    for name in md_names:
        full_src = os.path.join(inbox_dir, name)
        try:
            with open(full_src, encoding="utf-8", errors="replace") as fh:
                raw_text = fh.read()
        except OSError:
            continue

        meta, body = _fast_parse_frontmatter(raw_text)
        ws_hint = meta.get("workspace_hint", "").strip()
        # Prevent background windows mid-tool-loop (invocationNum > 1) from stealing
        # untargeted notes meant for the window where the user next submits a prompt.
        if is_mid_turn_loop and not ws_hint:
            continue
        if not _matches_workspace(ws_hint, workspace_paths):
            continue

        if not archive_created:
            os.makedirs(archive_dir, exist_ok=True)
            archive_created = True

        full_dst = os.path.join(archive_dir, name)
        if _replace_with_retry(full_src, full_dst):
            consumed_items.append((meta, body))

    if not consumed_items:
        return {"injectSteps": []}

    msg_text = _format_handoff_message(consumed_items, lang)
    return {
        "injectSteps": [
            {
                "systemMessage": {
                    "systemMessage": msg_text,
                }
            }
        ]
    }


def build_stop_worker_popen_kwargs(platform_str: str | None = None) -> dict[str, object]:
    """Build detached windowless Popen kwargs for Stop hook background worker."""
    plat = (platform_str or sys.platform).lower()
    if plat.startswith("win"):
        return {
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
            "creationflags": (
                WINDOWS_CREATE_NO_WINDOW
                | WINDOWS_DETACHED_PROCESS
                | WINDOWS_CREATE_NEW_PROCESS_GROUP
            ),
            "close_fds": True,
        }
    return {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "start_new_session": True,
        "close_fds": True,
    }


def _spawn_stop_sync_worker(stdin_payload: dict[str, object]) -> None:
    cache_dir = _fast_cache_dir()
    pending_dir = os.path.join(cache_dir, "pending_stops")
    os.makedirs(pending_dir, exist_ok=True)
    payload_file = os.path.join(
        pending_dir, f"stop_{os.getpid()}_{time.time_ns()}.json"
    )
    with open(payload_file, "w", encoding="utf-8") as fh:
        json.dump(stdin_payload, fh, ensure_ascii=False)

    cmd = [
        sys.executable,
        "-m",
        "gemini_hub.cli",
        "sync-now",
        "--payload-file",
        payload_file,
        "--delete-payload",
    ]
    kwargs = build_stop_worker_popen_kwargs()
    subprocess.Popen(cmd, **kwargs)  # type: ignore[arg-type]


def handle_stop_hook(
    stdin_payload: dict[str, object],
    spawner: object | None = None,
) -> dict[str, str]:
    """Process `stop` hook: spawn background sync ONLY when fullyIdle is True; always return allow."""
    if stdin_payload.get("fullyIdle") is True:
        try:
            if callable(spawner):
                spawner(stdin_payload)
            else:
                _spawn_stop_sync_worker(stdin_payload)
        except Exception:
            # Never fail or block Antigravity session termination
            pass
    return {"decision": "allow"}


def format_hook_command(executable_path: str, hook_subcommand: str) -> str:
    """Format shell-safe hook command quoting executable paths that may contain spaces.

    When passed a Python interpreter path directly, bypass `site.py`/`.pth` startup
    overhead via `-S` and execute this self-contained stdlib module directly.
    """
    clean_exe = executable_path.strip().strip('"')
    base_low = os.path.basename(clean_exe).lower()
    if base_low.startswith("python"):
        return f'"{clean_exe}" -S "{os.path.abspath(__file__)}" {hook_subcommand}'
    return f'"{clean_exe}" hook {hook_subcommand}'


def build_hooks_config_entry(executable_path: str) -> dict[str, object]:
    """Build exact Antigravity hooks.json entry per PLAN.md Section 三."""
    return {
        "enabled": True,
        "SessionStart": [
            {
                "type": "command",
                "command": format_hook_command(executable_path, "session-start"),
                "timeout": 10,
            }
        ],
        "PreInvocation": [
            {
                "type": "command",
                "command": format_hook_command(executable_path, "pre-invocation"),
                "timeout": 10,
            }
        ],
        "Stop": [
            {
                "type": "command",
                "command": format_hook_command(executable_path, "stop"),
                "timeout": 15,
            }
        ],
    }


def merge_antigravity_hooks_file(
    hooks_file_path: str,
    executable_path: str,
    uninstall: bool = False,
) -> dict[str, object]:
    """Safely merge or remove `gemini-hub-sync` in ~/.gemini/config/hooks.json preserving user hooks."""
    existing: dict[str, object] = {}
    if os.path.isfile(hooks_file_path):
        try:
            with open(hooks_file_path, encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                existing = loaded
        except Exception:
            existing = {}

    if uninstall:
        existing.pop("gemini-hub-sync", None)
    else:
        existing["gemini-hub-sync"] = build_hooks_config_entry(executable_path)

    parent = os.path.dirname(hooks_file_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp_path = f"{hooks_file_path}.tmp.{os.getpid()}"
    with open(tmp_path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(existing, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp_path, hooks_file_path)
    return existing


def run_hook_cli(hook_args: list[str]) -> int:
    """Fast CLI dispatcher for `gemini-hub hook <event>`."""
    args = hook_args[1:] if hook_args and hook_args[0].lower() == "hook" else hook_args
    event = args[0].lower() if args else ""
    raw_stdin = ""
    if not sys.stdin.isatty():
        try:
            if hasattr(sys.stdin, "buffer"):
                raw_stdin = sys.stdin.buffer.read().decode("utf-8", errors="replace")
            else:
                raw_stdin = sys.stdin.read()
        except Exception:
            raw_stdin = ""

    payload: dict[str, object] = {}
    if raw_stdin.strip():
        try:
            parsed = json.loads(raw_stdin)
            if isinstance(parsed, dict):
                payload = parsed
        except Exception:
            payload = {}

    if event in ("session-start", "pre-invocation"):
        out = handle_read_hook(payload)
    elif event == "stop":
        out = handle_stop_hook(payload)
    else:
        sys.stderr.write(f"Unknown hook event: {event}\n")
        return 2

    json_line = json.dumps(out, ensure_ascii=False) + "\n"
    if hasattr(sys.stdout, "buffer"):
        # Always emit strict UTF-8 bytes on Windows pipes (prevents cp936 GBK UnicodeEncodeError on emojis/CJK)
        sys.stdout.buffer.write(json_line.encode("utf-8"))
        sys.stdout.buffer.flush()
    else:
        sys.stdout.write(json_line)
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(run_hook_cli(sys.argv[1:]))
