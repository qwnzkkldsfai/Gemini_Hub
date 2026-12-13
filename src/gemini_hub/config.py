"""Cross-platform path resolution and configuration management."""

from __future__ import annotations

import json
import os
import socket
import stat
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from platformdirs import user_cache_dir, user_config_dir

from gemini_hub.i18n import detect_system_language, normalize_language

APP_NAME = "gemini-hub"


def get_config_dir() -> Path:
    override = os.environ.get("GEMINI_HUB_CONFIG_DIR")
    return Path(override).expanduser().resolve() if override else Path(user_config_dir(APP_NAME, appauthor=False, roaming=True))


def get_cache_dir() -> Path:
    override = os.environ.get("GEMINI_HUB_CACHE_DIR")
    return Path(override).expanduser().resolve() if override else Path(user_cache_dir(APP_NAME, appauthor=False))


def get_antigravity_mcp_config_path() -> Path:
    override = os.environ.get("GEMINI_HUB_MCP_CONFIG_FILE")
    return Path(override).expanduser().resolve() if override else (Path.home() / ".gemini" / "config" / "mcp_config.json")


def get_antigravity_hooks_path() -> Path:
    override = os.environ.get("GEMINI_HUB_HOOKS_FILE")
    return Path(override).expanduser().resolve() if override else (Path.home() / ".gemini" / "config" / "hooks.json")


def get_antigravity_skills_dir() -> Path:
    override = os.environ.get("GEMINI_HUB_SKILLS_DIR")
    return Path(override).expanduser().resolve() if override else (Path.home() / ".gemini" / "config" / "skills")


def _load_toml_bytes(raw: bytes) -> dict[str, Any]:
    if sys.version_info >= (3, 11):
        import tomllib

        return tomllib.loads(raw.decode("utf-8"))
    import tomli  # type: ignore[import-not-found]

    return tomli.loads(raw.decode("utf-8"))


def _try_chmod(path: Path, mode: int) -> None:
    if os.name != "nt" and path.exists():
        try:
            os.chmod(path, mode)
        except OSError:
            pass


def ensure_secure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    _try_chmod(path, stat.S_IRWXU)
    return path


def set_secure_file_permissions(path: Path) -> None:
    _try_chmod(path, stat.S_IRUSR | stat.S_IWUSR)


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
    hub_dir: str = ""
    rolling_window_size: int = 3
    device_name: str = field(default_factory=_safe_hostname)

    def __post_init__(self) -> None:
        self.language = normalize_language(self.language)
        if self.storage_mode not in ("local_sync", "pure_api", "auto"):
            self.storage_mode = "auto"
        self.rolling_window_size = max(1, int(self.rolling_window_size))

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

    def resolve_active_root(self) -> Path:
        if self.storage_mode == "pure_api":
            return self.mirror_dir
        if self.hub_dir:
            cand = Path(self.hub_dir).expanduser()
            if self.storage_mode == "local_sync" or cand.exists() or cand.parent.exists():
                return cand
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
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> HubConfig:
        valid = {f.name for f in cls.__dataclass_fields__.values()}
        return cls(**{k: v for k, v in raw.items() if k in valid})

    def save(self, config_dir: Path | None = None) -> Path:
        target_dir = ensure_secure_dir(config_dir or get_config_dir())
        json_path = target_dir / "config.json"
        tmp_path = target_dir / f".config.json.tmp.{os.getpid()}"
        tmp_path.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        set_secure_file_permissions(tmp_path)
        os.replace(tmp_path, json_path)
        set_secure_file_permissions(json_path)
        return json_path

    @classmethod
    def load(cls, config_dir: Path | None = None) -> HubConfig:
        target_dir = config_dir or get_config_dir()
        for path, loader in (
            (target_dir / "config.json", lambda p: json.loads(p.read_text(encoding="utf-8"))),
            (target_dir / "config.toml", lambda p: _load_toml_bytes(p.read_bytes())),
        ):
            if path.is_file():
                try:
                    data = loader(path)
                    if isinstance(data, dict):
                        return cls.from_dict(data)
                except Exception:
                    pass
        return cls()
