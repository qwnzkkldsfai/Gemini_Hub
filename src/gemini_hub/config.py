"""Cross-platform path resolution and configuration management."""

from __future__ import annotations

import json
import os
import secrets
import socket
import stat
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from platformdirs import user_cache_dir, user_config_dir

from gemini_hub.i18n import detect_system_language, normalize_language

APP_NAME = "gemini-hub"
DEFAULT_DAEMON_HOST = "127.0.0.1"
DEFAULT_DAEMON_PORT = 18765


def get_config_dir() -> Path:
    """Return OS-standard configuration directory matching PLAN.md specification:
    - Windows: %APPDATA%\\gemini-hub
    - macOS: ~/Library/Application Support/gemini-hub
    - Linux: ~/.config/gemini-hub (or $XDG_CONFIG_HOME/gemini-hub)
    """
    override = os.environ.get("GEMINI_HUB_CONFIG_DIR")
    if override:
        return Path(override).expanduser().resolve()
    return Path(user_config_dir(APP_NAME, appauthor=False, roaming=True))


def get_cache_dir() -> Path:
    """Return OS-standard cache & log directory matching PLAN.md specification:
    - Windows: %LOCALAPPDATA%\\gemini-hub\\Cache
    - macOS: ~/Library/Caches/gemini-hub
    - Linux: ~/.cache/gemini-hub (or $XDG_CACHE_HOME/gemini-hub)
    """
    override = os.environ.get("GEMINI_HUB_CACHE_DIR")
    if override:
        return Path(override).expanduser().resolve()
    return Path(user_cache_dir(APP_NAME, appauthor=False))


def get_antigravity_hooks_path() -> Path:
    """Return ~/.gemini/config/hooks.json (or override for testing)."""
    override = os.environ.get("GEMINI_HUB_HOOKS_FILE")
    if override:
        return Path(override).expanduser().resolve()
    return Path.home() / ".gemini" / "config" / "hooks.json"


def _load_toml_bytes(raw: bytes) -> dict[str, Any]:
    if sys.version_info >= (3, 11):
        import tomllib

        return tomllib.loads(raw.decode("utf-8"))
    import tomli  # type: ignore[import-not-found]

    return tomli.loads(raw.decode("utf-8"))


def ensure_secure_dir(path: Path) -> Path:
    """Create directory and restrict permissions to 0700 on POSIX systems."""
    path.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        try:
            os.chmod(path, stat.S_IRWXU)
        except OSError:
            pass
    return path


def set_secure_file_permissions(path: Path) -> None:
    """Set 0600 permissions on config and OAuth credential/token files on POSIX."""
    if os.name != "nt" and path.exists():
        try:
            os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
        except OSError:
            pass


def _safe_hostname() -> str:
    try:
        return socket.gethostname() or "unknown-pc"
    except Exception:
        return "unknown-pc"


@dataclass
class HubConfig:
    """User configuration persisted in config.json (with read support for config.toml)."""

    language: str = field(default_factory=detect_system_language)
    storage_mode: str = "auto"  # "local_sync" | "pure_api" | "auto"
    hub_dir: str = ""  # Resolved root directory for local_sync (e.g. G:\My Drive\GeminiHub)
    daemon_host: str = DEFAULT_DAEMON_HOST
    daemon_port: int = DEFAULT_DAEMON_PORT
    auth_token: str = field(default_factory=lambda: secrets.token_hex(24))
    hotkey: str = "<alt>+<shift>+h"
    paste_hotkey: str = "<alt>+<shift>+j"
    rolling_window_size: int = 3
    poll_interval_seconds: int = 30
    device_name: str = field(default_factory=_safe_hostname)
    llm_enabled: bool = True
    llm_model: str = "gemini-2.5-flash"
    notifications_enabled: bool = True

    def __post_init__(self) -> None:
        self.language = normalize_language(self.language)
        if self.storage_mode not in ("local_sync", "pure_api", "auto"):
            self.storage_mode = "auto"
        self.rolling_window_size = max(1, int(self.rolling_window_size))
        self.daemon_port = int(self.daemon_port)
        self.poll_interval_seconds = max(5, int(self.poll_interval_seconds))
        if not self.auth_token:
            self.auth_token = secrets.token_hex(24)

    @property
    def config_dir(self) -> Path:
        return get_config_dir()

    @property
    def cache_dir(self) -> Path:
        return get_cache_dir()

    @property
    def credentials_path(self) -> Path:
        return self.config_dir / "credentials.json"

    @property
    def token_path(self) -> Path:
        return self.config_dir / "token.json"

    @property
    def mirror_dir(self) -> Path:
        return self.cache_dir / "mirror"

    @property
    def cursors_path(self) -> Path:
        return self.cache_dir / "transcript_cursors.json"

    @property
    def log_dir(self) -> Path:
        return self.cache_dir / "logs"

    def resolve_active_root(self) -> Path:
        """Resolve local filesystem hub root (either synced Drive folder or local API mirror)."""
        if self.storage_mode == "pure_api":
            return self.mirror_dir
        if self.hub_dir:
            candidate = Path(self.hub_dir).expanduser()
            if self.storage_mode == "local_sync" or candidate.exists() or candidate.parent.exists():
                return candidate
        return self.mirror_dir

    @property
    def inbox_dir(self) -> Path:
        return self.resolve_active_root() / "inbox"

    @property
    def archive_inbox_dir(self) -> Path:
        return self.resolve_active_root() / "archive" / "inbox"

    @property
    def archive_sessions_dir(self) -> Path:
        return self.resolve_active_root() / "archive" / "sessions"

    @property
    def state_dir(self) -> Path:
        return self.resolve_active_root() / "state"

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        # Pre-compute fast paths for zero-import <50ms Hook reader
        active_root = self.resolve_active_root()
        data["_resolved_inbox_dir"] = str(active_root / "inbox")
        data["_resolved_archive_inbox_dir"] = str(active_root / "archive" / "inbox")
        return data

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> HubConfig:
        valid_fields = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in raw.items() if k in valid_fields}
        return cls(**filtered)

    def save(self, config_dir: Path | None = None) -> Path:
        target_dir = ensure_secure_dir(config_dir or get_config_dir())
        json_path = target_dir / "config.json"
        tmp_path = target_dir / f".config.json.tmp.{os.getpid()}"
        payload = json.dumps(self.to_dict(), indent=2, ensure_ascii=False) + "\n"
        tmp_path.write_text(payload, encoding="utf-8")
        set_secure_file_permissions(tmp_path)
        os.replace(tmp_path, json_path)
        set_secure_file_permissions(json_path)
        return json_path

    @classmethod
    def load(cls, config_dir: Path | None = None) -> HubConfig:
        target_dir = config_dir or get_config_dir()
        json_path = target_dir / "config.json"
        toml_path = target_dir / "config.toml"
        if json_path.is_file():
            try:
                data = json.loads(json_path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return cls.from_dict(data)
            except Exception:
                pass
        if toml_path.is_file():
            try:
                data = _load_toml_bytes(toml_path.read_bytes())
                if isinstance(data, dict):
                    return cls.from_dict(data)
            except Exception:
                pass
        return cls()
