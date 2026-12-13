"""Shared pytest fixtures ensuring complete isolation from real user directories."""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def isolated_hub_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """Redirect config, cache, MCP config, and hooks paths into tmp_path for every test."""
    config_dir = tmp_path / "config"
    cache_dir = tmp_path / "cache"
    mcp_config_file = tmp_path / "dot_gemini" / "config" / "mcp_config.json"
    hooks_file = tmp_path / "dot_gemini" / "config" / "hooks.json"
    skills_dir = tmp_path / "dot_gemini" / "config" / "skills"
    hub_dir = tmp_path / "drive" / "GeminiHub"
    agy_dir = tmp_path / "antigravity"

    monkeypatch.setenv("GEMINI_HUB_CONFIG_DIR", str(config_dir))
    monkeypatch.setenv("GEMINI_HUB_CACHE_DIR", str(cache_dir))
    monkeypatch.setenv("GEMINI_HUB_MCP_CONFIG_FILE", str(mcp_config_file))
    monkeypatch.setenv("GEMINI_HUB_HOOKS_FILE", str(hooks_file))
    monkeypatch.setenv("GEMINI_HUB_SKILLS_DIR", str(skills_dir))
    monkeypatch.setenv("GEMINI_HUB_ANTIGRAVITY_DIR", str(agy_dir))
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    return {
        "tmp": tmp_path,
        "config_dir": config_dir,
        "cache_dir": cache_dir,
        "mcp_config_file": mcp_config_file,
        "hooks_file": hooks_file,
        "skills_dir": skills_dir,
        "hub_dir": hub_dir,
        "agy_dir": agy_dir,
    }
