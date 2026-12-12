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
    assert py_version == "0.2.0"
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
        assert "https://glama.ai/mcp/servers/@qwnzkkldsfai/Gemini_Hub" not in doc
        assert "ghcr.io/qwnzkkldsfai/gemini-hub:0.2.0" in doc
        assert "VaultGraph_Core_v0.1.6" in doc
        assert "io.github.qwnzkkldsfai/vaultgraph-core" in doc
        assert "io.github.qwnzkkldsfai/mcpguard-core" in doc
        assert "vaultgraph-core self-check" in doc
        assert "VaultGraph_Core_v0.1.1" not in doc
        assert "VaultGraph_Core_v0.1.2" not in doc
        assert "VaultGraph_Core_v0.1.3" not in doc
        assert "VaultGraph_Core_v0.1.5" not in doc
        assert "`v0.1.6`" in doc
        assert "`v0.1.5`" in doc
        assert "`v0.1.4`" not in doc
        assert "`v0.1.1`" not in doc
        assert "vaultgraph self-check" not in doc
        assert "https://qwnzkkldsfai.github.io/operation-self-sustain/demos/" in doc
        assert "19 Live Client Demos" in doc
        assert "16 Live Client Demos" not in doc
        assert "https://ko-fi.com/operation_self_sustain/shop" in doc
        assert "https://citizenjie.gumroad.com/l/vaultgraph-mcpguard-free-eval-pack" in doc
        assert "https://ko-fi.com/s/a5413ebffe" in doc
        assert "Operation Self-Sustain" in doc
        assert "Gemini Hub Pro Kit v1.0" in doc
        assert "https://ko-fi.com/s/02f5e3bf94" in doc
        assert "https://citizenjie.gumroad.com/l/kbqhtf" in doc
        assert "All-Access Survivor Pass v1.0" in doc
        assert "Genesis Survivors Wall" in doc
        assert "https://ko-fi.com/s/3fe7714d7c" in doc
        assert "https://citizenjie.gumroad.com/l/tyaap" in doc

    zh_doc = (REPO_ROOT / "README.zh-CN.md").read_text(encoding="utf-8")
    assert "19 个实测演示案例" in zh_doc
    assert "16 个实测演示案例" not in zh_doc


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
    assert init_resp["result"]["serverInfo"] == {"name": "gemini-hub", "version": "0.2.0"}

    assert tools_resp["id"] == 2
    tools = tools_resp["result"]["tools"]
    tool_names = {tool["name"] for tool in tools}
    assert tool_names == {
        "save_handoff",
        "get_now_context",
        "list_inbox",
        "pull_gemini_doc",
        "pull_clipboard",
        "list_sessions",
        "sync_session",
        "read_session",
    }
    for tool in tools:
        assert tool["inputSchema"]["type"] == "object"


def test_mcp_stdio_subprocess_utf8_without_pythonioencoding(
    isolated_hub_env: dict[str, Path],
) -> None:
    """Ensure MCP stdio frames handle CJK + astral emojis on Windows pipes without PYTHONIOENCODING."""
    from gemini_hub.config import HubConfig

    cfg = HubConfig(
        language="zh-CN",
        storage_mode="local_sync",
        hub_dir=str(isolated_hub_env["hub_dir"]),
    )
    cfg.save()

    env = os.environ.copy()
    existing_pp = env.get("PYTHONPATH", "")
    src_dir = str(REPO_ROOT / "src")
    env["PYTHONPATH"] = f"{src_dir}{os.pathsep}{existing_pp}" if existing_pp else src_dir
    env.pop("PYTHONUTF8", None)
    env.pop("PYTHONIOENCODING", None)

    sample_text = "测试中文与 Emoji 管道编码：⚡ 刚刚 🟢 最新交接 📁 Gemini_Hub"
    requests = (
        "\n".join(
            [
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "tools/call",
                        "params": {
                            "name": "save_handoff",
                            "arguments": {"summary": sample_text, "workspace": "Gemini_Hub"},
                        },
                    },
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 2,
                        "method": "tools/call",
                        "params": {
                            "name": "save_handoff",
                            "arguments": {
                                "summary": sample_text,
                                "workspace": "Gemini_Hub",
                                "target": "whiteboard",
                            },
                        },
                    },
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 3,
                        "method": "tools/call",
                        "params": {"name": "list_inbox", "arguments": {"consume": False}},
                    }
                ),
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 4,
                        "method": "tools/call",
                        "params": {"name": "get_now_context", "arguments": {}},
                    }
                ),
            ]
        )
        + "\n"
    ).encode("utf-8")

    proc = subprocess.run(
        [sys.executable, "-m", "gemini_hub", "mcp"],
        cwd=str(REPO_ROOT),
        env=env,
        input=requests,
        capture_output=True,
        timeout=15,
    )
    assert proc.returncode == 0, proc.stderr.decode("utf-8", errors="replace")
    assert proc.stderr == b""

    stdout_text = proc.stdout.decode("utf-8")
    responses = [json.loads(line) for line in stdout_text.splitlines() if line.strip()]
    assert len(responses) == 4
    assert responses[0]["result"]["isError"] is False
    assert responses[1]["result"]["isError"] is False

    inbox_payload = json.loads(responses[2]["result"]["content"][0]["text"])
    assert inbox_payload["count"] == 1
    assert inbox_payload["notes"][0]["content"] == sample_text

    now_payload = json.loads(responses[3]["result"]["content"][0]["text"])
    assert now_payload["entries"][0]["summary_points"] == [sample_text]


def test_run_mcp_stdio_server_reconfigures_cp936_streams_to_utf8(
    isolated_hub_env: dict[str, Path],
    monkeypatch: Any,
) -> None:
    """Cross-platform regression test: CP936 TextIOWrapper streams reconfigure to UTF-8."""
    import io

    from gemini_hub.config import HubConfig
    from gemini_hub.mcp_server import run_mcp_stdio_server

    cfg = HubConfig(
        language="zh-CN",
        storage_mode="local_sync",
        hub_dir=str(isolated_hub_env["hub_dir"]),
    )
    cfg.save()

    sample_text = "跨平台 CP936 重配置测试：⚡ 🟢 📁"
    req_bytes = (
        json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": "save_handoff",
                    "arguments": {"summary": sample_text, "workspace": "Gemini_Hub"},
                },
            },
            ensure_ascii=False,
        )
        + "\n"
        + json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "list_inbox", "arguments": {"consume": False}},
            }
        )
        + "\n"
    ).encode("utf-8")

    fake_in = io.TextIOWrapper(io.BytesIO(req_bytes), encoding="cp936", errors="strict")
    out_buf = io.BytesIO()
    fake_out = io.TextIOWrapper(out_buf, encoding="cp936", errors="strict")

    monkeypatch.setattr(sys, "stdin", fake_in)
    monkeypatch.setattr(sys, "stdout", fake_out)

    rc = run_mcp_stdio_server(config=cfg)
    assert rc == 0
    assert fake_in.encoding.lower() == "utf-8"
    assert fake_out.encoding.lower() == "utf-8"

    fake_out.flush()
    frames = [json.loads(line) for line in out_buf.getvalue().decode("utf-8").splitlines() if line.strip()]
    assert len(frames) == 2
    assert frames[0]["result"]["isError"] is False
    inbox_payload = json.loads(frames[1]["result"]["content"][0]["text"])
    assert inbox_payload["notes"][0]["content"] == sample_text
