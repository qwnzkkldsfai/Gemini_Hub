"""Validation tests for Chrome Manifest V3 extension schema, permissions, and JS syntax."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

EXT_DIR = Path(__file__).resolve().parents[1] / "extension"


def test_manifest_v3_fields_and_least_privilege_permissions() -> None:
    manifest_path = EXT_DIR / "manifest.json"
    assert manifest_path.is_file()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    assert manifest["manifest_version"] == 3
    assert manifest["name"] == "Gemini Hub Companion"
    assert manifest["background"]["service_worker"] == "background.js"
    assert manifest["action"]["default_popup"] == "popup.html"

    # Verify cross-platform keyboard shortcut Alt+Shift+S
    cmd = manifest["commands"]["send-selection-to-hub"]
    assert cmd["suggested_key"]["default"] == "Alt+Shift+S"
    assert cmd["suggested_key"]["mac"] == "Alt+Shift+S"

    # Verify least-privilege host permissions (only local daemon + gemini.google.com)
    host_perms = set(manifest["host_permissions"])
    assert host_perms == {"http://127.0.0.1:18765/*", "https://gemini.google.com/*"}
    assert "<all_urls>" not in host_perms
    assert "*://*/*" not in host_perms

    # Verify all referenced extension assets exist on disk
    for fname in ("background.js", "content_gemini.js", "popup.html", "popup.css", "popup.js"):
        assert (EXT_DIR / fname).is_file(), f"Missing extension asset: {fname}"


def test_extension_javascript_syntax_check() -> None:
    js_files = sorted(EXT_DIR.glob("*.js"))
    assert len(js_files) >= 3

    node_bin = shutil.which("node")
    for js_file in js_files:
        source = js_file.read_text(encoding="utf-8")
        assert source.strip(), f"Empty JS file: {js_file}"
        if node_bin:
            proc = subprocess.run(
                [node_bin, "--check", str(js_file)],
                capture_output=True,
                text=True,
                timeout=10,
            )
            assert proc.returncode == 0, f"Syntax error in {js_file.name}: {proc.stderr}"
