"""Unit tests for Windows, macOS, and Linux platform adapters, path escaping, and flags."""

from __future__ import annotations

import plistlib
import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

from gemini_hub.config import HubConfig
from gemini_hub.i18n import normalize_language, t
from gemini_hub.platform import (
    LinuxPlatformAdapter,
    MacOSPlatformAdapter,
    WindowsPlatformAdapter,
    get_platform_adapter,
)
from gemini_hub.platform.base import normalize_pynput_hotkey
from gemini_hub.platform.linux import format_systemd_exec_start
from gemini_hub.platform.windows import (
    WINDOWS_CREATE_NO_WINDOW,
    WINDOWS_DETACHED_PROCESS,
    quote_windows_cmd_arg,
    resolve_pythonw_command,
)


def test_platform_routing() -> None:
    assert isinstance(get_platform_adapter("win32"), WindowsPlatformAdapter)
    assert isinstance(get_platform_adapter("darwin"), MacOSPlatformAdapter)
    assert isinstance(get_platform_adapter("linux"), LinuxPlatformAdapter)


def test_windows_background_popen_flags_no_console_flash() -> None:
    adapter = WindowsPlatformAdapter()
    kwargs = adapter.build_background_popen_kwargs()
    assert kwargs["stdin"] is subprocess.DEVNULL
    assert kwargs["stdout"] is subprocess.DEVNULL
    assert kwargs["stderr"] is subprocess.DEVNULL
    assert kwargs["creationflags"] & WINDOWS_CREATE_NO_WINDOW
    assert kwargs["creationflags"] & WINDOWS_DETACHED_PROCESS


def test_macos_and_linux_background_popen_start_new_session() -> None:
    for adapter in (MacOSPlatformAdapter(), LinuxPlatformAdapter()):
        kwargs = adapter.build_background_popen_kwargs()
        assert kwargs["start_new_session"] is True
        assert kwargs["stdin"] is subprocess.DEVNULL
        assert kwargs["stdout"] is subprocess.DEVNULL
        assert kwargs["stderr"] is subprocess.DEVNULL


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


def test_windows_service_uses_pythonw_and_handles_spaces(tmp_path: Path) -> None:
    fake_home = tmp_path / "My Name"
    fake_py = fake_home / "AppData" / "Local" / "Programs" / "Python" / "python.exe"
    fake_pyw = fake_py.with_name("pythonw.exe")
    fake_pyw.parent.mkdir(parents=True)
    fake_pyw.write_text("", encoding="utf-8")

    cmd = resolve_pythonw_command(["C:\\Users\\My Name\\bin\\gemini-hub.exe", "daemon"], python_exe=str(fake_py))
    assert cmd[0].endswith("pythonw.exe")
    assert "My Name" in cmd[0]

    adapter = WindowsPlatformAdapter(home_dir=fake_home)
    vbs_path, content = adapter.render_service_definition(
        ["C:\\Users\\My Name\\Scripts\\gemini-hub.exe", "daemon"],
        python_exe=str(fake_py),
    )
    assert vbs_path.name == "gemini-hub-daemon.vbs"
    assert "pythonw.exe" in content
    assert "WScript.Shell" in content
    assert ", 0, False" in content  # 0 = hidden window


def test_macos_launch_agent_plist_valid_xml_with_spaces(tmp_path: Path) -> None:
    adapter = MacOSPlatformAdapter(home_dir=tmp_path)
    exe = "/Users/My Name/.local/bin/gemini-hub"
    plist_path, xml_text = adapter.render_service_definition([exe, "daemon"])
    assert plist_path == tmp_path / "Library" / "LaunchAgents" / "io.github.qwnzkkldsfai.gemini-hub.plist"
    parsed = plistlib.loads(xml_text.encode("utf-8"))
    assert parsed["Label"] == "io.github.qwnzkkldsfai.gemini-hub"
    assert parsed["ProgramArguments"] == [exe, "daemon"]
    assert parsed["RunAtLoad"] is True


def test_linux_systemd_service_escapes_spaces_and_wayland_detection(tmp_path: Path) -> None:
    wayland_adapter = LinuxPlatformAdapter(
        home_dir=tmp_path,
        environ={"WAYLAND_DISPLAY": "wayland-0", "XDG_CONFIG_HOME": str(tmp_path / ".config")},
    )
    assert wayland_adapter.is_wayland() is True
    cmds = wayland_adapter.get_clipboard_commands()
    assert cmds[0][0] == "wl-paste"

    # Wayland hotkey must degrade gracefully without crashing
    hk_status = wayland_adapter.start_hotkey_listener("Alt+Shift+H", lambda: None, lang="zh-CN")
    assert hk_status.active is False
    assert hk_status.reason == "wayland_session"
    assert "gemini-hub push --clipboard" in hk_status.guidance

    # systemd ExecStart path quoting
    exec_line = format_systemd_exec_start(["/home/my user/.local/bin/gemini-hub", "daemon"])
    assert exec_line == '"/home/my user/.local/bin/gemini-hub" daemon'
    unit_path, unit_body = wayland_adapter.render_service_definition(
        ["/home/my user/.local/bin/gemini-hub", "daemon"]
    )
    assert unit_path.name == "gemini-hub.service"
    assert 'ExecStart="/home/my user/.local/bin/gemini-hub" daemon' in unit_body


def test_macos_osascript_command_prevents_quote_injection() -> None:
    adapter = MacOSPlatformAdapter()
    tricky_title = 'Gemini "Hub" \'Test\''
    tricky_msg = 'Line 1 & $(whoami) "quoted"'
    cmd = adapter.build_osascript_notification_command(tricky_title, tricky_msg)
    assert cmd[0] == "osascript"
    assert cmd[-2] == tricky_title
    assert cmd[-1] == tricky_msg


def test_config_roundtrip_and_i18n(isolated_hub_env: dict[str, Path]) -> None:
    assert normalize_language("zh_CN.UTF-8") == "zh-CN"
    assert normalize_language("en_US") == "en"
    assert t("now_doc_title", lang="zh-CN") == "⚡ 刚刚 (Gemini Hub Now)"
    assert t("now_doc_title", lang="en") == "⚡ Gemini Hub - Now"
    assert quote_windows_cmd_arg("C:\\Users\\My Name\\gemini-hub.exe") == '"C:\\Users\\My Name\\gemini-hub.exe"'
    assert normalize_pynput_hotkey("Alt+Shift+S") == "<alt>+<shift>+s"

    cfg = HubConfig(language="zh-CN", storage_mode="pure_api", daemon_port=18765)
    saved_path = cfg.save()
    assert saved_path.is_file()

    loaded = HubConfig.load()
    assert loaded.language == "zh-CN"
    assert loaded.storage_mode == "pure_api"
    assert loaded.auth_token == cfg.auth_token


def test_linux_clipboard_fallback_order(tmp_path: Path) -> None:
    adapter = LinuxPlatformAdapter(home_dir=tmp_path, environ={"XDG_SESSION_TYPE": "x11"})
    assert adapter.is_wayland() is False
    cmds = adapter.get_clipboard_commands()
    assert [c[0] for c in cmds[:2]] == ["xclip", "xsel"]

    mock_proc = MagicMock(returncode=0, stdout="copied from xclip")
    with patch("gemini_hub.platform.linux.shutil.which", side_effect=lambda name: "/usr/bin/xclip" if name == "xclip" else None), patch(
        "gemini_hub.platform.linux.subprocess.run", return_value=mock_proc
    ):
        assert adapter.get_clipboard_text() == "copied from xclip"


def test_posix_0600_secure_file_permissions_and_macos_hotkey_graceful_fallback(tmp_path: Path) -> None:
    from gemini_hub.config import ensure_secure_dir, set_secure_file_permissions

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

    # macOS Accessibility permission error must degrade cleanly without crashing
    import types

    fake_pynput = types.ModuleType("pynput")
    fake_keyboard = types.ModuleType("pynput.keyboard")
    fake_darwin = types.SimpleNamespace(
        HIServices=types.SimpleNamespace(AXIsProcessTrusted=lambda: False)
    )
    fake_keyboard._darwin = fake_darwin  # type: ignore[attr-defined]
    fake_pynput.keyboard = fake_keyboard  # type: ignore[attr-defined]

    mac_adapter = MacOSPlatformAdapter(home_dir=tmp_path)
    with patch.dict("sys.modules", {"pynput": fake_pynput, "pynput.keyboard": fake_keyboard}):
        status = mac_adapter.start_hotkey_listener("Alt+Shift+H", lambda: None, lang="en")
        assert status.active is False
        assert status.reason == "macos_accessibility_denied"
        assert "Accessibility" in status.guidance

