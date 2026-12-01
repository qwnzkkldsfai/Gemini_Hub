"""Packaging consistency and stdio MCP JSON-RPC contract tests."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import gemini_hub

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib  # type: ignore[import-not-found]

REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_pyproject() -> dict[str, Any]:
    return tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def test_pyproject_init_and_server_json_version_alignment() -> None:
    pyproject = _load_pyproject()
    py_version = pyproject["project"]["version"]
    assert py_version == "0.1.1"
    assert gemini_hub.__version__ == py_version
    assert pyproject["project"]["scripts"]["gemini-hub"] == "gemini_hub.cli:main"

    server = json.loads((REPO_ROOT / "server.json").read_text(encoding="utf-8"))
    assert server["version"] == py_version


def test_server_json_matches_official_mcp_schema_contract() -> None:
    server = json.loads((REPO_ROOT / "server.json").read_text(encoding="utf-8"))

    assert (
        server["$schema"]
        == "https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json"
    )
    assert server["name"] == "io.github.qwnzkkldsfai/gemini-hub"
    assert re.fullmatch(r"^[a-zA-Z0-9.-]+/[a-zA-Z0-9._-]+$", server["name"])

    description = server["description"]
    assert isinstance(description, str) and 1 <= len(description) <= 100

    assert server["websiteUrl"] == "https://qwnzkkldsfai.github.io/operation-self-sustain/"
    assert server["repository"] == {
        "url": "https://github.com/qwnzkkldsfai/Gemini_Hub",
        "source": "github",
        "id": "1475709854",
    }

    packages = server["packages"]
    assert isinstance(packages, list) and len(packages) >= 1
    oci_pkg = next(p for p in packages if p.get("registryType") == "oci")
    assert oci_pkg["identifier"] == f"ghcr.io/qwnzkkldsfai/gemini-hub:{server['version']}"
    assert oci_pkg["transport"] == {"type": "stdio"}
    # Official MCP Registry OCI validator forbids version, registryBaseUrl, and fileSha256
    for forbidden in ("version", "registryBaseUrl", "fileSha256"):
        assert forbidden not in oci_pkg


def test_glama_json_matches_official_schema() -> None:
    glama = json.loads((REPO_ROOT / "glama.json").read_text(encoding="utf-8"))
    assert glama["$schema"] == "https://glama.ai/mcp/schemas/server.json"
    maintainers = glama["maintainers"]
    assert isinstance(maintainers, list)
    assert maintainers == ["qwnzkkldsfai"]
    assert len(set(maintainers)) == len(maintainers)


def test_dockerfile_packaging_and_mcp_label_consistency() -> None:
    dockerfile = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    server = json.loads((REPO_ROOT / "server.json").read_text(encoding="utf-8"))

    assert "FROM python:3.12-slim" in dockerfile
    assert f'LABEL io.modelcontextprotocol.server.name="{server["name"]}"' in dockerfile
    assert "RUN pip install --no-cache-dir ." in dockerfile
    assert 'ENTRYPOINT ["gemini-hub", "mcp"]' in dockerfile

    for rel_path in ("pyproject.toml", "README.md", "README.zh-CN.md", "LICENSE", "src"):
        assert rel_path in dockerfile
        assert (REPO_ROOT / rel_path).exists(), f"Missing path referenced by Dockerfile: {rel_path}"

    # Ensure COPY preserves src/ directory rather than flattening src alongside root files
    assert "COPY src ./src" in dockerfile


def test_publish_workflow_and_readmes_consistency() -> None:
    workflow = (REPO_ROOT / ".github" / "workflows" / "publish-mcp.yml").read_text(encoding="utf-8")
    for expected_token in (
        '"v*"',
        "workflow_dispatch",
        "contents: write",
        "packages: write",
        "id-token: write",
        "ruff check .",
        "python -m compileall -q src tests",
        "node --check extension/background.js",
        "pytest -v",
        "ghcr.io/qwnzkkldsfai/gemini-hub",
        "https://registry.modelcontextprotocol.io/v0/validate",
        "v1.8.21",
        "cosign verify-blob",
        "mcp-publisher login github-oidc",
        "mcp-publisher publish",
        "https://registry.modelcontextprotocol.io/v0/servers?search=gemini-hub",
    ):
        assert expected_token in workflow

    for doc_name in ("README.md", "README.zh-CN.md"):
        doc = (REPO_ROOT / doc_name).read_text(encoding="utf-8")
        assert "io.github.qwnzkkldsfai/gemini-hub" in doc
        assert "https://glama.ai/mcp/servers/@qwnzkkldsfai/Gemini_Hub" in doc
        assert "ghcr.io/qwnzkkldsfai/gemini-hub:0.1.1" in doc


def test_mcp_stdio_subprocess_initialize_and_tools_list(isolated_hub_env: dict[str, Path]) -> None:
    env = os.environ.copy()
    existing_pp = env.get("PYTHONPATH", "")
    src_dir = str(REPO_ROOT / "src")
    env["PYTHONPATH"] = f"{src_dir}{os.pathsep}{existing_pp}" if existing_pp else src_dir
    env["PYTHONIOENCODING"] = "utf-8"

    requests = "\n".join(
        [
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {},
                        "clientInfo": {"name": "pytest-mcp-check", "version": "1.0.0"},
                    },
                }
            ),
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}),
        ]
    ) + "\n"

    proc = subprocess.run(
        [sys.executable, "-m", "gemini_hub", "mcp"],
        cwd=str(REPO_ROOT),
        env=env,
        input=requests,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
    )
    assert proc.returncode == 0, f"stderr: {proc.stderr}"
    assert proc.stderr == ""

    responses = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
    assert len(responses) == 2

    init_resp, tools_resp = responses
    assert init_resp["id"] == 1
    assert init_resp["result"]["protocolVersion"] == "2024-11-05"
    assert init_resp["result"]["capabilities"] == {"tools": {}}
    assert init_resp["result"]["serverInfo"] == {"name": "gemini-hub", "version": "0.1.1"}

    assert tools_resp["id"] == 2
    tools = tools_resp["result"]["tools"]
    tool_names = {tool["name"] for tool in tools}
    assert tool_names == {"save_handoff", "get_now_context", "list_inbox"}
    for tool in tools:
        assert tool["inputSchema"]["type"] == "object"
