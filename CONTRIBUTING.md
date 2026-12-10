# Contributing to Gemini_Hub

Thank you for contributing to **Gemini_Hub**! Our goal is to maintain a lightweight, reliable, zero-background MCP context bridge across Windows 10/11, macOS 14+, and Linux (X11 & Wayland).

## Local Development Setup

1. **Clone the repository**:
   ```bash
   git clone https://github.com/qwnzkkldsfai/Gemini_Hub.git
   cd Gemini_Hub
   ```

2. **Create a virtual environment and install in editable mode**:
   ```bash
   uv venv
   # Windows PowerShell:
   .venv\Scripts\Activate.ps1
   # macOS / Linux:
   source .venv/bin/activate

   uv pip install -e ".[dev,all]"
   ```

## Engineering Guardrails

When modifying `src/gemini_hub/` or `tests/`, please follow these invariants:

1. **Zero-Dependency `stdio` MCP Transport (`src/gemini_hub/mcp_server.py`)**:
   - Keep JSON-RPC 2.0 `stdio` handling pure Python stdlib (do not introduce external `mcp` SDK dependencies).
   - Always reconfigure `sys.stdin` and `sys.stdout` to UTF-8 so CJK text and astral/BMP symbols (`⚡`, `🟢`, `📁`) never hit Windows `CP936` encoding errors.
2. **Dual-Channel On-Demand Sync (`storage/` & `gdocs_writer.py`)**:
   - When `token.json` exists, attach Google Drive/Docs clients on demand so `save_handoff`, `get_now_context`, `list_inbox`, and `pull_gemini_doc` stay synchronized across machines without any background resident process.
   - Never return raw `.gdoc` shortcut JSON as document text; always parse `doc_id` and either export plain text via OAuth API or instruct the user to run `gemini-hub login`.
3. **Path Spaces & Atomic Writes**:
   - Always handle file paths containing spaces (e.g., `C:\Users\My Name\...` or `/Users/My Name/...`).
   - All inbox, config, and state writes must write to a hidden `.tmp` sibling file first and atomically rename via `atomic_replace_with_retry()`.
   - `gemini-hub init` must strictly validate existing `mcp_config.json` and `hooks.json` before modifying them—corrupted JSON must fail safely without truncating or overwriting user files.
4. **Google Docs UTF-16 Indexing**:
   - Google Docs API v1 indices are counted in UTF-16 code units (`utf16_len()`), not Python code points (`len()`), so surrogate-pair emojis (`🟢`, `🕓`, `📁`) never shift style ranges.
5. **Never Commit Credentials or Touch Host Configs in Tests**:
   - `tests/conftest.py` (`isolated_hub_env`) redirects `GEMINI_HUB_CONFIG_DIR`, `GEMINI_HUB_CACHE_DIR`, `GEMINI_HUB_MCP_CONFIG_FILE`, and `GEMINI_HUB_HOOKS_FILE` into `tmp_path`. Never place real `credentials.json` or `token.json` inside the repository.

## Running Quality Checks Before Opening a PR

All checks below run automatically in GitHub Actions across `ubuntu-latest`, `macos-latest`, and `windows-latest`:

```bash
# 1. Ruff lint check (zero warnings)
uvx ruff check .

# 2. Python bytecode compilation check
python -m compileall -q src tests

# 3. Full pytest suite
pytest -v
```
