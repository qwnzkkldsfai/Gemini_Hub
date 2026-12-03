"""Tests for Antigravity Hooks stdin/stdout contract, idempotency, path spaces, and <100ms benchmark."""

from __future__ import annotations

import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

from gemini_hub.cli import main as cli_main
from gemini_hub.config import HubConfig
from gemini_hub.hooks import (
    WINDOWS_CREATE_NO_WINDOW,
    WINDOWS_DETACHED_PROCESS,
    build_stop_worker_popen_kwargs,
    format_hook_command,
    handle_read_hook,
    handle_stop_hook,
    merge_antigravity_hooks_file,
)
from gemini_hub.storage import LocalSyncBackend


def test_hooks_json_merge_preserves_existing_user_hooks_and_quotes_spaces(tmp_path: Path) -> None:
    hooks_file = tmp_path / "hooks.json"
    hooks_file.write_text(
        json.dumps(
            {
                "my-custom-linter": {
                    "enabled": True,
                    "Stop": [{"type": "command", "command": "echo custom", "timeout": 5}],
                }
            }
        ),
        encoding="utf-8",
    )

    spaced_exe = r"C:\Users\My Name\AppData\Local\Programs\Python\Scripts\gemini-hub.exe"
    merged = merge_antigravity_hooks_file(str(hooks_file), spaced_exe)

    assert "my-custom-linter" in merged
    assert "gemini-hub-sync" in merged
    ghub = merged["gemini-hub-sync"]
    assert isinstance(ghub, dict)
    assert ghub["enabled"] is True
    assert ghub["PreInvocation"][0]["command"] == f'"{spaced_exe}" hook pre-invocation'
    assert ghub["SessionStart"][0]["command"] == f'"{spaced_exe}" hook session-start'
    assert ghub["Stop"][0]["command"] == f'"{spaced_exe}" hook stop'

    # Uninstall removes only gemini-hub-sync and preserves my-custom-linter
    after_remove = merge_antigravity_hooks_file(str(hooks_file), spaced_exe, uninstall=True)
    assert "gemini-hub-sync" not in after_remove
    assert "my-custom-linter" in after_remove

    # Direct Python interpreter paths bypass site.py/.pth via -S for deterministic fast startup
    py_cmd = format_hook_command(sys.executable, "pre-invocation")
    assert " -S " in py_cmd
    assert py_cmd.endswith(" pre-invocation")


def test_read_hook_contract_and_empty_queue_idempotency(isolated_hub_env: dict[str, Path]) -> None:
    hub_dir = isolated_hub_env["hub_dir"]
    cfg = HubConfig(language="zh-CN", storage_mode="local_sync", hub_dir=str(hub_dir))
    cfg.save()

    # 1. Empty inbox MUST return {"injectSteps": []}
    stdin_payload = {
        "conversationId": "conv-abc",
        "workspacePaths": [r"C:\Projects\Gemini_Hub"],
        "transcriptPath": "",
        "artifactDirectoryPath": "",
        "modelName": "gemini-2.5-pro",
        "lastUserInput": "Hello",
    }
    assert handle_read_hook(stdin_payload) == {"injectSteps": []}

    # 2. Push 2 notes; first pre-invocation injects them and moves them to archive/inbox/
    backend = LocalSyncBackend(hub_dir)
    backend.push_note("Architecture note #1", source_device="Laptop", source_surface="chrome_extension")
    backend.push_note("Follow-up note #2", source_device="Desktop", source_surface="clipboard_hotkey")

    out1 = handle_read_hook(stdin_payload)
    steps = out1["injectSteps"]
    assert isinstance(steps, list) and len(steps) == 1
    sys_msg = steps[0]["systemMessage"]
    assert "metadata" not in sys_msg  # protojson rejects unknown fields on SystemMessageMetadata
    assert "[Gemini Hub Context Handoff]" in sys_msg["systemMessage"]
    assert "Architecture note #1" in sys_msg["systemMessage"]
    assert "Follow-up note #2" in sys_msg["systemMessage"]

    # 3. Second invocation immediately afterward MUST return {"injectSteps": []} (never pollute context twice!)
    out2 = handle_read_hook(stdin_payload)
    assert out2 == {"injectSteps": []}
    assert len(list(backend.archive_inbox_dir.glob("*.md"))) == 2


def test_stop_hook_contract_and_windows_no_window_flags() -> None:
    spawned: list[dict[str, object]] = []

    # When fullyIdle is False, must NOT spawn worker, still returns {"decision": "allow"}
    res_busy = handle_stop_hook(
        {"conversationId": "c1", "fullyIdle": False, "terminationReason": "tool_call", "executionNum": 1},
        spawner=spawned.append,
    )
    assert res_busy == {"decision": "allow"}
    assert spawned == []

    # When fullyIdle is True, spawns worker asynchronously and immediately returns {"decision": "allow"}
    res_idle = handle_stop_hook(
        {"conversationId": "c1", "fullyIdle": True, "terminationReason": "completed", "executionNum": 2},
        spawner=spawned.append,
    )
    assert res_idle == {"decision": "allow"}
    assert len(spawned) == 1

    win_kwargs = build_stop_worker_popen_kwargs("win32")
    assert int(win_kwargs["creationflags"]) & WINDOWS_CREATE_NO_WINDOW  # type: ignore[arg-type]
    assert int(win_kwargs["creationflags"]) & WINDOWS_DETACHED_PROCESS  # type: ignore[arg-type]


def test_hook_command_executes_cleanly_when_path_contains_spaces(
    tmp_path: Path, isolated_hub_env: dict[str, Path]
) -> None:
    """Verify hooks.json command string actually runs via OS shell when directory path contains spaces."""
    spaced_dir = tmp_path / "Users" / "My Name" / "bin"
    spaced_dir.mkdir(parents=True)
    repo_src = Path(__file__).resolve().parents[1] / "src"

    if os.name == "nt":
        wrapper = spaced_dir / "gemini-hub.cmd"
        wrapper.write_text(
            f'@echo off\r\nset "PYTHONPATH={repo_src}"\r\n"{sys.executable}" -S -m gemini_hub.cli %*\r\n',
            encoding="utf-8",
        )
    else:
        wrapper = spaced_dir / "gemini-hub"
        wrapper.write_text(
            f'#!/bin/sh\nPYTHONPATH="{repo_src}" exec "{sys.executable}" -S -m gemini_hub.cli "$@"\n',
            encoding="utf-8",
        )
        wrapper.chmod(0o755)

    hooks_path = isolated_hub_env["hooks_file"]
    merged = merge_antigravity_hooks_file(str(hooks_path), str(wrapper))
    cmd_str = merged["gemini-hub-sync"]["PreInvocation"][0]["command"]  # type: ignore[index]
    assert "My Name" in cmd_str

    proc = subprocess.run(
        cmd_str,
        input='{"conversationId":"space-test","workspacePaths":[]}',
        capture_output=True,
        text=True,
        shell=True,
        timeout=10,
    )
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout) == {"injectSteps": []}


def test_hook_pre_invocation_end_to_end_latency_under_100ms(
    tmp_path: Path, isolated_hub_env: dict[str, Path]
) -> None:
    """DoD #3: Pure-stdlib read path (<10ms) and subprocess `python -S` hook fast-path (<100ms)
    both with an empty inbox AND when consuming 3 unread notes."""
    hub_dir = isolated_hub_env["hub_dir"]
    cfg = HubConfig(language="en", storage_mode="local_sync", hub_dir=str(hub_dir))
    cfg.save()
    backend = LocalSyncBackend(hub_dir)
    backend.ensure_layout()

    repo_src = str(Path(__file__).resolve().parents[1] / "src")
    bench_env = os.environ.copy()
    existing_pp = bench_env.get("PYTHONPATH", "")
    bench_env["PYTHONPATH"] = f"{repo_src}{os.pathsep}{existing_pp}" if existing_pp else repo_src

    # Always benchmark the repository code under test using the -S stdlib fast-path,
    # avoiding Windows console-script trampoline (.exe) site.py/.pth startup jitter.
    launcher_cmd = [sys.executable, "-S", "-m", "gemini_hub.cli", "hook", "pre-invocation"]
    stdin_bytes = b'{"conversationId":"bench","workspacePaths":["E:/Gemini_Hub"]}'
    stdin_payload: dict[str, object] = {"conversationId": "bench", "workspacePaths": ["E:/Gemini_Hub"]}

    # 1. Direct in-process pure-stdlib read path must stay well under 10ms
    t_direct = time.perf_counter()
    assert handle_read_hook(stdin_payload) == {"injectSteps": []}
    assert (time.perf_counter() - t_direct) * 1000.0 < 10.0

    # Warm up interpreter & OS caches
    for _ in range(3):
        warmup = subprocess.run(
            launcher_cmd, input=stdin_bytes, capture_output=True, env=bench_env, timeout=5
        )
        assert warmup.returncode == 0

    # 2. Subprocess empty inbox (< 100ms)
    empty_durations_ms: list[float] = []
    for _ in range(5):
        t0 = time.perf_counter()
        proc = subprocess.run(
            launcher_cmd, input=stdin_bytes, capture_output=True, env=bench_env, timeout=5
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        assert proc.returncode == 0
        assert json.loads(proc.stdout.decode("utf-8")) == {"injectSteps": []}
        empty_durations_ms.append(elapsed_ms)

    assert statistics.median(empty_durations_ms) < 100.0, f"Empty inbox too slow: {empty_durations_ms}ms"

    # 3. Subprocess consuming 3 unread inbox notes end-to-end (< 100ms)
    three_note_durations_ms: list[float] = []
    for run_idx in range(5):
        for n_idx in range(3):
            backend.push_note(
                f"Note {run_idx}-{n_idx}: context payload from Gemini Chrome sidebar.",
                source_device="Bench-PC",
                source_surface="chrome_extension",
            )
        t0 = time.perf_counter()
        proc = subprocess.run(
            launcher_cmd, input=stdin_bytes, capture_output=True, env=bench_env, timeout=5
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        assert proc.returncode == 0
        parsed = json.loads(proc.stdout.decode("utf-8"))
        assert len(parsed["injectSteps"]) == 1
        assert f"Note {run_idx}-2" in parsed["injectSteps"][0]["systemMessage"]["systemMessage"]
        three_note_durations_ms.append(elapsed_ms)

    assert statistics.median(three_note_durations_ms) < 100.0, (
        f"3-note consumption too slow: {three_note_durations_ms}ms"
    )

    # 4. If an installed console script wrapper exists alongside sys.executable, verify its CLI contract
    py_dir = Path(sys.executable).resolve().parent
    for cand in (
        py_dir / "gemini-hub.exe",
        py_dir / "gemini-hub",
        py_dir / "Scripts" / "gemini-hub.exe",
    ):
        if cand.is_file():
            exe_proc = subprocess.run(
                [str(cand), "hook", "pre-invocation"],
                input=stdin_bytes,
                capture_output=True,
                env=bench_env,
                timeout=5,
            )
            assert exe_proc.returncode == 0
            assert json.loads(exe_proc.stdout.decode("utf-8")) == {"injectSteps": []}
            break


def test_cli_init_push_recall_and_doctor_workflow(
    isolated_hub_env: dict[str, Path], capsys: object
) -> None:
    hub_dir = isolated_hub_env["hub_dir"]
    rc_init = cli_main(
        [
            "init",
            "--lang",
            "zh-CN",
            "--mode",
            "local_sync",
            "--hub-dir",
            str(hub_dir),
            "--skip-auth",
            "--skip-service",
            "--non-interactive",
        ]
    )
    assert rc_init == 0
    assert isolated_hub_env["hooks_file"].is_file()

    rc_push = cli_main(["push", "Test CLI note", "--url", "https://gemini.google.com", "--quiet"])
    assert rc_push == 0

    rc_doc = cli_main(["doctor", "--json"])
    assert rc_doc == 0

    rc_rec = cli_main(["recall", "--json"])
    assert rc_rec == 0


def test_hooks_module_never_imports_heavy_packages() -> None:
    """Guarantee `gemini_hub.cli` hook fast-path never loads heavy SDKs or argparse."""
    repo_src = str(Path(__file__).resolve().parents[1] / "src")
    env = os.environ.copy()
    env["PYTHONPATH"] = repo_src
    probe_code = (
        "import sys, json; "
        "from gemini_hub.cli import main; "
        "main(['hook', 'pre-invocation']); "
        "sys.stderr.write(json.dumps(list(sys.modules.keys())))"
    )
    proc = subprocess.run(
        [sys.executable, "-c", probe_code],
        input=b"{}",
        capture_output=True,
        env=env,
        timeout=5,
    )
    assert proc.returncode == 0
    loaded_mods = set(json.loads(proc.stderr.decode("utf-8")))
    forbidden = {
        "googleapiclient",
        "google_auth_oauthlib",
        "platformdirs",
        "pyperclip",
        "pynput",
        "mcp",
        "argparse",
    }
    assert loaded_mods.isdisjoint(forbidden), f"Forbidden heavy modules imported: {loaded_mods & forbidden}"


def test_auth_auto_discovers_client_secret_in_downloads_or_placeholder(tmp_path: Path) -> None:
    from gemini_hub.cli import _discover_oauth_credentials_file

    dl_dir = tmp_path / "Downloads"
    dl_dir.mkdir()
    real_secret = dl_dir / "client_secret_987654321-abc.apps.googleusercontent.com.json"
    real_secret.write_text('{"installed":{}}', encoding="utf-8")

    # Even if user typed literal 'client_secret_xxx.json' placeholder, auto-discovers real file in same folder!
    found = _discover_oauth_credentials_file(str(dl_dir / "client_secret_xxx.json"))
    assert found == real_secret.resolve()


def test_hook_subprocess_emits_utf8_with_cjk_and_astral_emojis_on_windows_pipe(
    isolated_hub_env: dict[str, Path],
) -> None:
    """Regression test: ensure Chinese text + emojis (⚡, 🟢, 📁) never fail with cp936 GBK
    UnicodeEncodeError when Antigravity reads hook stdout over an OS pipe."""
    hub_dir = isolated_hub_env["hub_dir"]
    cfg = HubConfig(language="zh-CN", storage_mode="local_sync", hub_dir=str(hub_dir))
    cfg.save()

    backend = LocalSyncBackend(hub_dir)
    backend.push_note(
        "测试中文与 Emoji 管道编码：⚡ 刚刚 🟢 最新交接 📁 Gemini_Hub",
        source_device="Win11-PC",
        source_surface="gemini_web_button",
    )

    repo_src = str(Path(__file__).resolve().parents[1] / "src")
    env = os.environ.copy()
    env["PYTHONPATH"] = repo_src
    env.pop("PYTHONUTF8", None)
    env.pop("PYTHONIOENCODING", None)

    proc = subprocess.run(
        [sys.executable, "-S", "-m", "gemini_hub.cli", "hook", "pre-invocation"],
        input=b'{"conversationId":"utf8-pipe","workspacePaths":[]}',
        capture_output=True,
        env=env,
        timeout=5,
    )
    assert proc.returncode == 0, proc.stderr.decode("utf-8", errors="replace")
    decoded = json.loads(proc.stdout.decode("utf-8"))
    injected_msg = decoded["injectSteps"][0]["systemMessage"]["systemMessage"]
    assert "⚡ 刚刚 🟢 最新交接 📁 Gemini_Hub" in injected_msg


def test_background_agent_mid_turn_loop_does_not_steal_untargeted_notes(
    isolated_hub_env: dict[str, Path],
) -> None:
    """When multiple Antigravity windows are open, a background window mid-tool-loop
    (invocationNum > 1) must not steal an untargeted note meant for the user's next prompt."""
    hub_dir = isolated_hub_env["hub_dir"]
    cfg = HubConfig(language="zh-CN", storage_mode="local_sync", hub_dir=str(hub_dir))
    cfg.save()

    backend = LocalSyncBackend(hub_dir)
    backend.push_note("For whichever window I talk to next", source_device="PC", workspace_hint="")

    # Window A is in the middle of an autonomous tool loop (invocationNum = 8) -> must NOT steal!
    out_bg = handle_read_hook({"conversationId": "bg-goal", "invocationNum": 8, "workspacePaths": ["/other"]})
    assert out_bg == {"injectSteps": []}

    # Window B receives a fresh user prompt (invocationNum = 1) -> consumes & injects!
    out_fg = handle_read_hook({"conversationId": "fg-chat", "invocationNum": 1, "workspacePaths": ["/here"]})
    assert len(out_fg["injectSteps"]) == 1  # type: ignore[arg-type]




