"""Unit tests for Windows, macOS, and Linux platform adapters, config, and permissions."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

from gemini_hub.config import (
    HubConfig,
    ensure_secure_dir,
    get_antigravity_hooks_path,
    get_antigravity_mcp_config_path,
    set_secure_file_permissions,
)
from gemini_hub.i18n import normalize_language, t
from gemini_hub.platform import (
    LinuxPlatformAdapter,
    MacOSPlatformAdapter,
    WindowsPlatformAdapter,
    get_platform_adapter,
)


def test_platform_routing() -> None:
    assert isinstance(get_platform_adapter("win32"), WindowsPlatformAdapter)
    assert isinstance(get_platform_adapter("darwin"), MacOSPlatformAdapter)
    assert isinstance(get_platform_adapter("linux"), LinuxPlatformAdapter)


def test_windows_drive_detection_multilingual(tmp_path: Path) -> None:
    fake_g = tmp_path / "G_Drive"
    (fake_g / "我的云端硬盘").mkdir(parents=True)
    fake_h = tmp_path / "H_Drive"
    (fake_h / "My Drive").mkdir(parents=True)
    fake_home = tmp_path / "Users" / "Alice"
    (fake_home / "Google Drive").mkdir(parents=True)

    adapter = WindowsPlatformAdapter(home_dir=fake_home, candidate_roots=[fake_g, fake_h])
    detected = adapter.detect_google_drive_paths()
    assert fake_g / "我的云端硬盘" in detected
    assert fake_h / "My Drive" in detected
    assert fake_home / "Google Drive" in detected


def test_macos_drive_detection_cloudstorage(tmp_path: Path) -> None:
    cloud_acct = tmp_path / "Library" / "CloudStorage" / "GoogleDrive-dev@example.com" / "My Drive"
    cloud_acct.mkdir(parents=True)
    adapter = MacOSPlatformAdapter(home_dir=tmp_path)
    detected = adapter.detect_google_drive_paths()
    assert cloud_acct in detected


def test_linux_drive_detection_rclone_and_insync(tmp_path: Path) -> None:
    rclone_dir = tmp_path / "GoogleDrive"
    rclone_dir.mkdir(parents=True)
    insync_dir = tmp_path / "Insync" / "dev@example.com" / "Google Drive"
    insync_dir.mkdir(parents=True)

    adapter = LinuxPlatformAdapter(home_dir=tmp_path, environ={}, uid=999999)
    detected = adapter.detect_google_drive_paths()
    assert rclone_dir in detected
    assert insync_dir in detected


def test_linux_wayland_and_x11_clipboard_fallback_order(tmp_path: Path) -> None:
    wayland_adapter = LinuxPlatformAdapter(
        home_dir=tmp_path,
        environ={"WAYLAND_DISPLAY": "wayland-0"},
    )
    assert wayland_adapter.is_wayland() is True
    assert wayland_adapter.get_clipboard_commands()[0][0] == "wl-paste"

    x11_adapter = LinuxPlatformAdapter(home_dir=tmp_path, environ={"XDG_SESSION_TYPE": "x11"})
    assert x11_adapter.is_wayland() is False
    cmds = x11_adapter.get_clipboard_commands()
    assert [c[0] for c in cmds[:2]] == ["xclip", "xsel"]

    mock_proc = MagicMock(returncode=0, stdout="copied from xclip")
    with (
        patch(
            "gemini_hub.platform.linux.shutil.which",
            side_effect=lambda name: "/usr/bin/xclip" if name == "xclip" else None,
        ),
        patch("gemini_hub.platform.linux.subprocess.run", return_value=mock_proc),
    ):
        assert x11_adapter.get_clipboard_text() == "copied from xclip"


def test_set_clipboard_text_graceful_handling() -> None:
    adapter = WindowsPlatformAdapter()
    with patch("pyperclip.copy") as mock_copy:
        assert adapter.set_clipboard_text("rule text") is True
        mock_copy.assert_called_once_with("rule text")

    with patch("pyperclip.copy", side_effect=RuntimeError("no clipboard")):
        assert adapter.set_clipboard_text("rule text") is False


def test_config_roundtrip_legacy_fields_compat_and_i18n(isolated_hub_env: dict[str, Path]) -> None:
    assert normalize_language("zh_CN.UTF-8") == "zh-CN"
    assert normalize_language("en_US") == "en"
    assert t("now_doc_title", lang="zh-CN") == "⚡ 刚刚 (Gemini Hub Now)"
    assert t("now_doc_title", lang="en") == "⚡ Gemini Hub - Now"
    assert get_antigravity_mcp_config_path() == isolated_hub_env["mcp_config_file"].resolve()
    assert get_antigravity_hooks_path() == isolated_hub_env["hooks_file"].resolve()

    cfg = HubConfig(language="zh-CN", storage_mode="pure_api")
    saved_path = cfg.save()
    assert saved_path.is_file()

    # Legacy v0.1.x keys in config.json must be ignored cleanly on load
    raw = json.loads(saved_path.read_text(encoding="utf-8"))
    raw["legacy_removed_key"] = True
    saved_path.write_text(json.dumps(raw), encoding="utf-8")

    loaded = HubConfig.load()
    assert loaded.language == "zh-CN"
    assert loaded.storage_mode == "pure_api"


def test_posix_0700_and_0600_secure_file_permissions(tmp_path: Path) -> None:
    secret_dir = tmp_path / "posix_cfg"
    secret_file = secret_dir / "token.json"
    secret_dir.mkdir()
    secret_file.write_text('{"token":"secret"}', encoding="utf-8")

    with patch("gemini_hub.config.os.name", "posix"), patch("gemini_hub.config.os.chmod") as mock_chmod:
        ensure_secure_dir(secret_dir)
        set_secure_file_permissions(secret_file)
        modes = [call.args[1] for call in mock_chmod.call_args_list]
        assert 0o700 in modes
        assert 0o600 in modes
