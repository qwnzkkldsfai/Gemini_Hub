"""Isolated unit & subprocess tests for the v0.2.0 7-subcommand CLI and `init` config safety."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from gemini_hub.cli import main
from gemini_hub.config import (
    HubConfig,
    get_antigravity_hooks_path,
    get_antigravity_mcp_config_path,
)
from test_mcp_core_v020 import SharedMockDocsService, SharedMockDriveService

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_default_antigravity_config_paths_when_env_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_HUB_MCP_CONFIG_FILE", raising=False)
    monkeypatch.delenv("GEMINI_HUB_HOOKS_FILE", raising=False)
    expected_dir = Path.home() / ".gemini" / "config"
    assert get_antigravity_mcp_config_path() == expected_dir / "mcp_config.json"
    assert get_antigravity_hooks_path() == expected_dir / "hooks.json"


def _cli_subprocess(args: list[str], env_overrides: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    src_dir = str(REPO_ROOT / "src")
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{src_dir}{os.pathsep}{existing_pp}" if existing_pp else src_dir
    if env_overrides:
        env.update(env_overrides)
    return subprocess.run(
        [sys.executable, "-m", "gemini_hub", *args],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
    )


def test_cli_exposes_only_8_subcommands_plus_auth_alias() -> None:
    for subcmd in ("mcp", "init", "login", "auth", "doctor", "skill", "push", "recall", "session"):
        with pytest.raises(SystemExit) as exc_info:
            main([subcmd, "--help"])
        assert exc_info.value.code == 0

    for removed_cmd in ("hook", "install-hooks", "sync-now"):
        with pytest.raises(SystemExit) as exc_info:
            main([removed_cmd])
        assert exc_info.value.code != 0


def test_init_detects_drive_merges_mcp_config_and_cleans_legacy_hooks(
    isolated_hub_env: dict[str, Path],
) -> None:
    mcp_cfg_path = isolated_hub_env["mcp_config_file"]
    hooks_path = isolated_hub_env["hooks_file"]
    fake_drive_root = isolated_hub_env["tmp"] / "FakeGoogleDrive"
    fake_drive_root.mkdir(parents=True)

    # Pre-seed existing user MCP servers and top-level settings
    mcp_cfg_path.parent.mkdir(parents=True, exist_ok=True)
    mcp_cfg_path.write_text(
        json.dumps(
            {
                "theme": "dark",
                "mcpServers": {
                    "vaultgraph-core": {"command": "vaultgraph-core", "args": ["mcp"]},
                    "stitch": {"command": "npx", "args": ["-y", "stitch-mcp"]},
                },
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    # Pre-seed legacy `gemini-hub-sync` alongside another user hook in hooks.json
    hooks_path.parent.mkdir(parents=True, exist_ok=True)
    hooks_path.write_text(
        json.dumps(
            {
                "gemini-hub-sync": {"enabled": True, "Stop": [{"type": "command", "command": "old"}]},
                "user-custom-lint": {"enabled": True, "Stop": [{"type": "command", "command": "ruff"}]},
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    with patch("gemini_hub.platform.get_platform_adapter") as mock_get_adapter:
        mock_get_adapter.return_value.detect_google_drive_paths.return_value = [fake_drive_root]
        rc = main(["init", "--non-interactive", "--lang", "zh-CN", "--skip-auth"])

    assert rc == 0
    saved_cfg = HubConfig.load()
    assert saved_cfg.storage_mode == "local_sync"
    assert Path(saved_cfg.hub_dir) == fake_drive_root / "GeminiHub"
    assert (fake_drive_root / "GeminiHub" / "inbox").is_dir()

    merged_mcp = json.loads(mcp_cfg_path.read_text(encoding="utf-8"))
    assert merged_mcp["theme"] == "dark"
    assert "vaultgraph-core" in merged_mcp["mcpServers"]
    assert "stitch" in merged_mcp["mcpServers"]
    assert "gemini-hub" in merged_mcp["mcpServers"]
    assert "mcp" in merged_mcp["mcpServers"]["gemini-hub"]["args"]

    cleaned_hooks = json.loads(hooks_path.read_text(encoding="utf-8"))
    assert "gemini-hub-sync" not in cleaned_hooks
    assert "gemini-hub-auto-sync" in cleaned_hooks
    assert set(cleaned_hooks["gemini-hub-auto-sync"].keys()) == {"enabled", "Stop"}
    assert (isolated_hub_env["skills_dir"] / "gemini-hub" / "SKILL.md").is_file()
    assert cleaned_hooks["user-custom-lint"] == {
        "enabled": True,
        "Stop": [{"type": "command", "command": "ruff"}],
    }


def test_init_pure_api_fallback_guides_login_when_no_drive_detected(
    isolated_hub_env: dict[str, Path],
    capsys: pytest.CaptureFixture[str],
) -> None:
    with patch("gemini_hub.platform.get_platform_adapter") as mock_get_adapter:
        mock_get_adapter.return_value.detect_google_drive_paths.return_value = []
        rc = main(["init", "--non-interactive", "--lang", "en", "--skip-auth"])

    assert rc == 0
    out = capsys.readouterr().out
    assert "pure_api" in out
    assert "gemini-hub login" in out
    assert HubConfig.load().storage_mode == "pure_api"
    assert isolated_hub_env["mcp_config_file"].is_file()


def test_init_rejects_corrupted_mcp_config_json_preserving_original_file(
    isolated_hub_env: dict[str, Path],
) -> None:
    mcp_cfg_path = isolated_hub_env["mcp_config_file"]
    mcp_cfg_path.parent.mkdir(parents=True, exist_ok=True)
    corrupted_raw = '{"mcpServers": {"keep-me": {"command": "uvx"}, BROKEN_JSON'
    mcp_cfg_path.write_text(corrupted_raw, encoding="utf-8")

    proc = _cli_subprocess(["init", "--non-interactive", "--skip-auth"])
    assert proc.returncode != 0
    assert "Corrupted JSON" in proc.stderr or "Refusing to modify" in proc.stderr
    # Original corrupted file MUST NOT be wiped or altered
    assert mcp_cfg_path.read_text(encoding="utf-8") == corrupted_raw


def test_init_rejects_corrupted_hooks_json_preserving_original_files(
    isolated_hub_env: dict[str, Path],
) -> None:
    hooks_path = isolated_hub_env["hooks_file"]
    mcp_cfg_path = isolated_hub_env["mcp_config_file"]
    hooks_path.parent.mkdir(parents=True, exist_ok=True)
    corrupted_hooks = "{not valid json at all!!!"
    hooks_path.write_text(corrupted_hooks, encoding="utf-8")

    rc = main(["init", "--non-interactive", "--skip-auth"])
    assert rc != 0
    assert hooks_path.read_text(encoding="utf-8") == corrupted_hooks
    assert not mcp_cfg_path.exists()


def test_cli_subprocesses_emit_utf8_under_cp1252_windows_locale(
    isolated_hub_env: dict[str, Path],
) -> None:
    """Regression guard for GitHub Actions windows-latest (cp1252) subprocess stdout/stderr pipes."""
    cp1252_env = {"PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"}

    # 1. Corrupted JSON stderr contains em-dash `—` (\u2014 -> 0x97 in cp1252)
    mcp_cfg_path = isolated_hub_env["mcp_config_file"]
    mcp_cfg_path.parent.mkdir(parents=True, exist_ok=True)
    mcp_cfg_path.write_text('{"mcpServers": BROKEN', encoding="utf-8")
    err_proc = _cli_subprocess(["init", "--non-interactive", "--skip-auth"], env_overrides=cp1252_env)
    assert err_proc.returncode != 0
    assert err_proc.stderr is not None
    assert "Refusing to modify" in err_proc.stderr
    mcp_cfg_path.unlink()

    # 2. Normal `init --lang zh-CN` stdout contains Chinese + `✓` + `⚡`
    init_proc = _cli_subprocess(
        ["init", "--non-interactive", "--lang", "zh-CN", "--hub-dir", str(isolated_hub_env["hub_dir"]), "--skip-auth"],
        env_overrides=cp1252_env,
    )
    assert init_proc.returncode == 0, init_proc.stderr
    assert "初始化" in init_proc.stdout
    assert "✓" in init_proc.stdout

    # 3. `doctor`, `skill --no-open`, and `session list` (with CJK + em-dash) succeed under cp1252
    doc_proc = _cli_subprocess(["doctor"], env_overrides=cp1252_env)
    assert doc_proc.returncode == 0, doc_proc.stderr
    assert "[OK] mcp_config" in doc_proc.stdout

    sess_proc = _cli_subprocess(["session", "list"], env_overrides=cp1252_env)
    assert sess_proc.returncode == 0, sess_proc.stderr


def test_cli_login_and_auth_alias_flows(
    isolated_hub_env: dict[str, Path],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1. Missing credentials.json returns non-zero with `gemini-hub login` guidance
    monkeypatch.setattr(
        "gemini_hub.cli._discover_oauth_credentials_file",
        lambda explicit: Path(explicit).resolve() if explicit else None,
    )
    assert main(["login"]) == 1
    err_text = capsys.readouterr().err
    assert "gemini-hub login" in err_text

    # 2. Both `login` and `auth` alias complete OAuth & ensure fixed Now Google Doc
    cred_file = isolated_hub_env["tmp"] / "client_secret_test.json"
    cred_file.write_text('{"installed": {"client_id": "fake"}}', encoding="utf-8")
    mock_docs = SharedMockDocsService()
    mock_drive = SharedMockDriveService(mock_docs)
    monkeypatch.setattr(
        "gemini_hub.gdocs_writer.build_google_services",
        lambda cfg, interactive=False: (mock_drive, mock_docs),
    )

    HubConfig(language="en", storage_mode="pure_api").save()
    assert main(["login", "--credentials-file", str(cred_file)]) == 0
    login_out = capsys.readouterr().out
    assert "https://docs.google.com/document/d/" in login_out

    assert main(["auth", "--credentials-file", str(cred_file)]) == 0
    auth_out = capsys.readouterr().out
    assert "https://docs.google.com/document/d/" in auth_out


def test_cli_doctor_json_and_text_output(
    isolated_hub_env: dict[str, Path],
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["init", "--non-interactive", "--hub-dir", str(isolated_hub_env["hub_dir"]), "--skip-auth"]) == 0
    capsys.readouterr()

    assert main(["doctor", "--json"]) == 0
    doc_json = json.loads(capsys.readouterr().out)
    by_name = {item["name"]: item for item in doc_json["checks"]}
    assert by_name["storage_backend"]["ok"] is True
    assert by_name["mcp_config"]["ok"] is True
    assert by_name["legacy_hooks_clean"]["ok"] is True
    assert by_name["zero_send_auto_sync"]["ok"] is True

    assert main(["doctor"]) == 0
    doc_txt = capsys.readouterr().out
    assert "[OK] mcp_config" in doc_txt


def test_cli_skill_copies_rule_without_browser(capsys: pytest.CaptureFixture[str]) -> None:
    HubConfig(language="zh-CN").save()
    with patch("gemini_hub.platform.base.PlatformAdapter.set_clipboard_text", return_value=True) as mock_clip:
        assert main(["skill", "--no-open"]) == 0
        mock_clip.assert_called_once()
    out = capsys.readouterr().out
    assert "https://gemini.google.com/saved-info" in out
    assert "/hub" in out


def test_cli_push_and_recall_modes(
    isolated_hub_env: dict[str, Path],
    capsys: pytest.CaptureFixture[str],
) -> None:
    HubConfig(
        language="en",
        storage_mode="local_sync",
        hub_dir=str(isolated_hub_env["hub_dir"]),
    ).save()

    # Direct argument push
    assert main(["push", "First CLI note ⚡", "--workspace", "Gemini_Hub"]) == 0
    assert "Pushed note" in capsys.readouterr().out

    # File push
    note_file = isolated_hub_env["tmp"] / "from_file.md"
    note_file.write_text("Second note from file", encoding="utf-8")
    assert main(["push", "--file", str(note_file), "--quiet"]) == 0
    assert capsys.readouterr().out == ""

    # Clipboard push
    with patch("gemini_hub.platform.get_platform_adapter") as mock_get_adapter:
        mock_get_adapter.return_value.get_clipboard_text.return_value = "Third note from clipboard"
        assert main(["push", "--clipboard", "--quiet"]) == 0

    # Recall latest (--json and plain text)
    assert main(["recall", "--json"]) == 0
    rec1 = json.loads(capsys.readouterr().out)
    assert rec1["recalled"] is True
    assert rec1["note"]["content"] == "Third note from clipboard"

    assert main(["recall"]) == 0
    assert "Second note from file" in capsys.readouterr().out

    assert main(["recall"]) == 0
    assert "First CLI note ⚡" in capsys.readouterr().out

    # Empty inbox recall
    assert main(["recall", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["recalled"] is False


def test_cli_session_list_sync_and_read_by_name_and_id(
    isolated_hub_env: dict[str, Path],
    capsys: pytest.CaptureFixture[str],
) -> None:
    HubConfig(
        language="zh-CN",
        storage_mode="local_sync",
        hub_dir=str(isolated_hub_env["hub_dir"]),
    ).save()

    cid = "b200437b-596b-4937-87b4-e3e21283efa7"
    agy_dir = isolated_hub_env["agy_dir"]
    ann_dir = agy_dir / "annotations"
    ann_dir.mkdir(parents=True, exist_ok=True)
    (ann_dir / f"{cid}.pbtxt").write_text('title:"法考OCR纠错专项"\n', encoding="utf-8")

    logs_dir = agy_dir / "brain" / cid / ".system_generated" / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    (logs_dir / "transcript.jsonl").write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "source": "USER_EXPLICIT",
                        "type": "USER_INPUT",
                        "created_at": "2026-12-12T10:00:00Z",
                        "content": "<USER_REQUEST>\n请检查民法物权编 OCR 错字\n</USER_REQUEST>",
                    },
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "source": "MODEL",
                        "type": "PLANNER_RESPONSE",
                        "created_at": "2026-12-12T10:01:00Z",
                        "content": "已定位 3 处形近字错误并完成校对。",
                    },
                    ensure_ascii=False,
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    assert main(["session", "list"]) == 0
    list_out = capsys.readouterr().out
    assert "b200437b" in list_out
    assert "法考OCR纠错专项" in list_out

    assert main(["session", "sync", "法考OCR", "--json"]) == 0
    sync_json = json.loads(capsys.readouterr().out)
    assert sync_json["short_id"] == "b200437b"
    assert Path(sync_json["local_md"]).is_file()

    assert main(["session", "read", "b200437b"]) == 0
    read_out = capsys.readouterr().out
    assert "请检查民法物权编 OCR 错字" in read_out
    assert "已定位 3 处形近字错误并完成校对" in read_out

    assert main(["session", "read", "不存在的会话名"]) == 1
    capsys.readouterr()


def test_pyproject_drops_heavy_packages_and_preserves_all_extra() -> None:
    if sys.version_info >= (3, 11):
        import tomllib
    else:
        import tomli as tomllib  # type: ignore[import-not-found]

    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    raw_text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    for removed_dep in ("pynput", "winotify", "google-genai"):
        assert removed_dep not in raw_text
    opt_deps = pyproject["project"]["optional-dependencies"]
    assert "all" in opt_deps
    assert opt_deps["all"] == []


def test_workflows_and_bilingual_readmes_purge_legacy_tokens() -> None:
    forbidden_readme_tokens = ("18765", "chrome://extensions", "alt+shift+j", "daemon", "service")
    for doc_name in ("README.md", "README.zh-CN.md"):
        text_low = (REPO_ROOT / doc_name).read_text(encoding="utf-8").lower()
        for bad in forbidden_readme_tokens:
            assert bad not in text_low, f"Forbidden legacy token '{bad}' found in {doc_name}"

    for wf_name in ("ci.yml", "publish-mcp.yml"):
        wf_text = (REPO_ROOT / ".github" / "workflows" / wf_name).read_text(encoding="utf-8")
        assert "setup-node" not in wf_text
        assert "extension/" not in wf_text

    publish_wf = (REPO_ROOT / ".github" / "workflows" / "publish-mcp.yml").read_text(encoding="utf-8")
    for tool_name in ("save_handoff", "get_now_context", "list_inbox", "pull_gemini_doc"):
        assert tool_name in publish_wf

