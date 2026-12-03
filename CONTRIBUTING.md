# Contributing to Gemini_Hub

Thank you for your interest in contributing to **Gemini_Hub**! Our goal is to maintain a fast, reliable, cross-platform context bridge across Windows 10/11, macOS 14+, and Linux (X11 & Wayland).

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

When modifying `src/gemini_hub/` or `extension/`, please follow these strict invariants:

1. **`< 50ms` Hook Read-Path Budget (`src/gemini_hub/hooks.py` & `cli.py`)**:
   - **Never** import heavy third-party libraries (`googleapiclient`, `google.genai`, `platformdirs`, `pyperclip`, `pynput`, `mcp`) at the top level of `hooks.py` or before the `hook` fast-path check in `cli.py`.
   - `gemini-hub hook pre-invocation` and `session-start` must execute using pure Python standard library (`< 100ms` subprocess end-to-end across all OSes).
2. **Zero Console Flash on Windows**:
   - Background processes spawned on Windows must always include `CREATE_NO_WINDOW | DETACHED_PROCESS`, and autostart scripts must prefer `pythonw.exe`.
3. **Path Spaces & Atomic Writes**:
   - Always handle file paths containing spaces (e.g., `C:\Users\My Name\...` or `/Users/My Name/...`).
   - All inbox and state writes must write to a hidden `.tmp` file first and atomically rename via `atomic_replace_with_retry()`.
4. **Google Docs UTF-16 Indexing**:
   - Google Docs API v1 indices are counted in UTF-16 code units (`utf16_len()`), not Python code points (`len()`), so surrogate-pair emojis (`🟢`, `🕓`, `📁`) never shift style ranges.
5. **Never Commit Credentials**:
   - All tests automatically isolate config and cache directories via `conftest.py` (`isolated_hub_env`). Never place real `credentials.json` or `token.json` files inside the repository.

## Running Quality Checks Before Opening a PR

All checks below run automatically in GitHub Actions across `ubuntu-latest`, `macos-latest`, and `windows-latest`:

```bash
# 1. Full test suite (8 test modules, including <100ms hook latency benchmark)
pytest -v

# 2. Ruff lint check (zero warnings)
ruff check .

# 3. Python bytecode compilation check
python -m compileall -q src tests

# 4. Chrome Manifest V3 JavaScript syntax validation
node --check extension/background.js
node --check extension/content_gemini.js
node --check extension/popup.js
```
