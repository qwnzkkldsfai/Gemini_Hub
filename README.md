# ⚡ Gemini_Hub

<p align="center">
  <strong>Zero-latency, cross-platform context bridge between Antigravity IDE, Gemini Desktop, and Gemini in Chrome.</strong>
</p>

<p align="center">
  <a href="./README.md"><img src="https://img.shields.io/badge/Lang-English-2563eb?style=flat-square" alt="English" /></a>
  <a href="./README.zh-CN.md"><img src="https://img.shields.io/badge/%E8%AF%AD%E8%A8%80-%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-10b981?style=flat-square" alt="简体中文" /></a>
  <a href="https://github.com/qwnzkkldsfai/Gemini_Hub/actions"><img src="https://img.shields.io/github/actions/workflow/status/qwnzkkldsfai/Gemini_Hub/ci.yml?branch=main&style=flat-square&label=CI%20%28Win%20%7C%20macOS%20%7C%20Linux%29" alt="CI Status" /></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-f59e0b?style=flat-square" alt="MIT License" /></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776ab?style=flat-square" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/Chrome_Extension-Manifest_V3-4285F4?style=flat-square" alt="Chrome MV3" />
</p>

> **Demo Preview Placeholder**: _[Insert 15-second screen recording GIF `docs/demo.gif` showing Antigravity Stop Hook updating `⚡ Gemini Hub - Now`, reading it instantly via `/now` in Gemini Chrome Sidebar, and clicking `⚡ Send to Hub` back into Antigravity.]_

---

## Why Gemini_Hub?

Developers constantly switch between **Antigravity** (across multiple workstations), **Gemini Desktop**, and **Gemini in Chrome (`gemini.google.com`)**. While Gemini Web and Desktop share cloud chat history, they are completely isolated from your local IDE engineering context:

| Approach | Read Latency in Gemini | File Pollution | Bidirectional Back to IDE? | Linux / Wayland Support |
| :--- | :--- | :--- | :--- | :--- |
| Manual Copy & Paste | Slow, repetitive | None | Manual | Manual |
| Creating a new Google Doc per turn | **1–3 min Drive search indexing lag** | Hundreds of duplicate files | No (`@Google Docs` is read-only) | Requires sync client |
| **⚡ Gemini_Hub** | **0 sec (Fixed File ID in-place overwrite)** | **Zero** (1 fixed `Now` Doc + 1 per repo) | **< 50ms** via local `inbox/*.md` Hook | **Native** (`PureAPIBackend` + Wayland ready) |

### Core Design: Fixed Whiteboard In-Place Overwrite + Ephemeral Note Inbox

```mermaid
flowchart LR
    subgraph AG["Antigravity (Windows / macOS / Linux)"]
        AG_In["SessionStart / PreInvocation Hook (<50ms)"]
        AG_Out["Stop Hook (Windowless Async Worker)"]
    end

    subgraph Hub["Google Drive Shared Hub (Local Sync Mount OR Pure Drive API Mirror)"]
        Inbox["inbox/*.md (Ephemeral Note Inbox)"]
        NowDoc["⚡ Gemini Hub - Now (Fixed File ID Google Doc)"]
        ProjDoc["📁 <Project> (Per-Repo Archive Google Doc)"]
        Archive["archive/ (Session Logs & Consumed Notes)"]
        Reg["state/registry.json (Multi-PC Fixed Doc ID Map)"]
    end

    subgraph Gem["Gemini Ecosystem"]
        GDesk["Gemini Desktop (Global Hotkey / System Shortcut)"]
        GChrome["Chrome Sidebar & Web (MV3 Companion Extension)"]
    end

    AG_Out -->|"1. Incremental delta + batchUpdate overwrite"| NowDoc
    AG_Out -->|"2. Per-workspace rolling history"| ProjDoc
    AG_Out -->|"3. Full markdown archive"| Archive
    NowDoc -->|"@Google Docs or /now Gem instant read"| GDesk
    NowDoc -->|"@Google Docs or /now Gem instant read"| GChrome
    GDesk -->|"One-hotkey clipboard push"| Inbox
    GChrome -->|"⚡ Send to Hub + Tab URL"| Inbox
    Inbox -->|"Injects once (<50ms), moves to archive"| AG_In
```

1. **Antigravity → Gemini (Fixed Shell, In-Place Overwrite)**:
   - Creates a single native Google Doc (`⚡ Gemini Hub - Now`) **once** and stores its permanent `now_doc_id` in `state/registry.json` (shared across all your PCs).
   - Whenever an Antigravity turn finishes (`Stop` hook with `fullyIdle == true`), a detached windowless worker parses only the new byte range of `transcript.jsonl`, summarizes progress (via Gemini Flash or a zero-cost deterministic rule engine), and rewrites the Doc in-place via `documents.batchUpdate` (keeping a rolling 3-entry collapsible window). Because the **File ID never changes**, Google Drive search indexing delay is completely bypassed!
2. **Gemini → Antigravity (Atomic `.md` Inbox Notes)**:
   - Clicking **⚡ Send to Hub** on `gemini.google.com`, pressing `Alt+Shift+S` in Chrome, or pressing your desktop hotkey writes an atomic `.tmp` → `.md` note into `inbox/`.
   - Antigravity's `SessionStart` / `PreInvocation` Hook uses pure Python standard library (`< 50ms`) to inject unread notes into your session and immediately archives them so they never pollute subsequent turns.
3. **Dual Storage Backends (`LocalSyncBackend` + `PureAPIBackend`)**:
   - **`LocalSyncBackend`**: Zero-latency local filesystem access when Google Drive for Desktop (`Windows` / `macOS`) or `rclone` / `gvfs` / `Insync` (`Linux`) is mounted.
   - **`PureAPIBackend`**: **No desktop Drive client required!** Ideal for Linux workstations—`gemini-hub daemon` incrementally mirrors `GeminiHub/inbox/` to `~/.cache/gemini-hub/mirror/` via Drive `changes.list`, keeping IDE Hooks 100% local and `< 50ms`.

---

## 3-Minute Quick Start

### 1. Install `gemini-hub`

Using **`uv`** (recommended):
```bash
uv tool install "git+https://github.com/qwnzkkldsfai/Gemini_Hub.git"
# Or with optional global hotkey, Gemini Flash LLM summarizer, and MCP extras:
uv tool install "gemini-hub[all] @ git+https://github.com/qwnzkkldsfai/Gemini_Hub.git"
```

Using **`pipx`** or **`pip`**:
```bash
pipx install "git+https://github.com/qwnzkkldsfai/Gemini_Hub.git"
```

### 2. Platform-Specific Setup Notes

- **Windows 10 / 11**:
  - Automatically detects Google Drive virtual drives (`G:\My Drive`, localized folders, or `%USERPROFILE%\Google Drive`).
  - Background `Stop` hooks use `CREATE_NO_WINDOW | DETACHED_PROCESS` and login autostart uses `pythonw.exe`—**zero black CMD console flashes**.
- **macOS 14+**:
  - Automatically detects `~/Library/CloudStorage/GoogleDrive-*`.
  - Installs a user LaunchAgent (`~/Library/LaunchAgents/io.github.qwnzkkldsfai.gemini-hub.plist`). If you enable global hotkeys, grant Terminal/Python access under *System Settings → Privacy & Security → Accessibility* (if not granted, the daemon logs a friendly hint and never crashes).
- **Linux (Ubuntu / Fedora / Arch — X11 & Wayland)**:
  - Works **with or without** `rclone` / `gvfs` / `Insync` thanks to `PureAPIBackend` (`--mode pure_api`).
  - Installs a user unit at `~/.config/systemd/user/gemini-hub.service`.
  - **Wayland Shortcut Setup**: Wayland isolates background X11 key grabbing by design. On GNOME / KDE / Hyprland / Sway, bind a custom desktop keyboard shortcut (e.g., `Alt+Shift+H`) to:
    ```bash
    gemini-hub push --clipboard
    ```
    Clipboard reading automatically probes `wl-paste` → `xclip` → `xsel` → `pyperclip`. Inside Chrome/Brave, the extension's built-in `Alt+Shift+S` shortcut works natively on Wayland!

### 3. Run Interactive Initialization

```bash
gemini-hub init
```

This wizard configures your preferred language (`en` / `zh-CN`), detects your storage backend, registers Antigravity lifecycle hooks in `~/.gemini/config/hooks.json` (preserving any existing hooks), and prints your dedicated **⚡ Gemini Hub - Now** Google Doc URL.

---

## Cloud Whiteboard Sync: Zero-OAuth Drive Sync (Recommended) vs Google Cloud OAuth

### Option A: Zero-OAuth Mode with Google Drive for Desktop (Recommended for Windows & macOS)

If you already have **Google Drive for Desktop** signed in and mounted (`G:\My Drive` on Windows or `~/Library/CloudStorage/GoogleDrive-*` on macOS), **you do NOT need Google Cloud Console or `gemini-hub auth` at all!**

- On every Antigravity turn completion, `Gemini_Hub` atomically updates **`GeminiHub/⚡ Gemini Hub - Now.md`** (and `GeminiHub/projects/📁 <Project>.md`) in-place inside your synced Drive folder.
- Google Drive Desktop automatically syncs the updated file using your existing Google login while preserving its Drive File ID.
- Gemini's `@Google Drive` extension natively reads `.md` files—just type `@Google Drive Gemini Hub Now` (or click `+` → *Add from Drive*) for instant context!

### Option B: Clientless Mode via Google Cloud OAuth (`pure_api` / Native `.gdoc`, \$0 Cost)

> [!IMPORTANT]
> Only needed on Linux machines without a Drive sync client (`pure_api` mode) or if you specifically want native `.gdoc` files via the Docs API. Note: **"Desktop app"** below refers to the OAuth Client Type dropdown option in the Google Cloud web console (not a downloadable app).

1. Open [Google Cloud Console](https://console.cloud.google.com/) and create a new project (e.g., `Gemini-Hub-Personal`).
2. Navigate to **APIs & Services → Library**, search for and **Enable** both:
   - **Google Drive API**
   - **Google Docs API**
3. Go to **APIs & Services → OAuth consent screen**:
   - Select **External** (for personal `@gmail.com`) or **Internal** (Google Workspace), fill in App Name `Gemini Hub`, and under **Test users**, add **your own Google email address**.
4. Go to **APIs & Services → Credentials → + Create Credentials → OAuth client ID**:
   - Application type: **Desktop app**
   - Click **Create** and click **Download JSON**.
5. Authorize `gemini-hub` (automatically detects the newest `client_secret_*.json` in `~/Downloads`, or pass `--credentials-file <path>`):
   ```bash
   gemini-hub auth
   ```
   A browser tab will open once to grant permission, save `token.json` with `0600` permissions in your OS config folder, create your fixed-ID `⚡ Gemini Hub - Now` Google Doc, and print its permanent URL!

---

## 10-Second Universal `/hub` Command (Gemini Web + Desktop + Chrome Sidebar)

Instead of manually clicking `+ → Add from Drive → ⚡ Gemini Hub - Now.md` every time, bind a universal **`/hub`** trigger once:

```bash
gemini-hub skill
```

1. This command copies the `/hub` rule to your clipboard and opens **[Gemini Saved Info](https://gemini.google.com/saved-info)** (which syncs across your Google account to Gemini Web, Gemini Desktop, and Gemini in Chrome Sidebar).
2. Click **Add**, press **`Ctrl+V` / `Cmd+V`**, and click **Save**.
3. From now on, in **Gemini Web**, **Gemini Desktop**, or **Chrome Sidebar**, simply type:
   > `/hub review my latest changes and suggest next steps`
   Gemini automatically invokes `@Google Drive` to read your live `⚡ Gemini Hub - Now.md` whiteboard—zero manual file picking!
4. **Bonus 0ms Local Expansion on Web**: When typing `/hub` on `gemini.google.com`, press **`Tab`** to expand the latest Antigravity context inline in `<10ms` directly from your local daemon (or just hit `Enter` to use the cloud rule)!

### Install the Chrome / Edge / Brave Companion Extension (Manifest V3)
1. Start the local daemon in the background (detaches invisibly and returns your shell prompt immediately; or run `gemini-hub service install` for login autostart):
   ```bash
   gemini-hub daemon          # Supports: start (default) | stop | restart | status | --foreground
   ```
2. Open `chrome://extensions`, toggle **Developer mode** ON (top right), click **Load unpacked**, and select the [`extension/`](./extension) folder in this repository.
3. Refresh `https://gemini.google.com`:
   - Every Gemini reply now features a native **⚡ Send to Hub** pill button (auto-adapts to Light/Dark theme and English/Chinese).
   - Press **`Alt+Shift+S`** on any webpage (GitHub PRs, StackOverflow, docs) to send selected text + URL straight into Antigravity.
   - Click the toolbar ⚡ icon to add a custom note, target a specific workspace, or click **↩ Recall** to undo an unread note back into the editor!

---

## MCP Server Integration (Gemini Desktop / Claude Code / Cursor)

`gemini-hub` includes a built-in stdio **Model Context Protocol (MCP)** server exposing `save_handoff`, `get_now_context`, and `list_inbox`:

```json
{
  "mcpServers": {
    "gemini-hub": {
      "command": "gemini-hub",
      "args": ["mcp"]
    }
  }
}
```

---

## CLI Reference & Troubleshooting (`gemini-hub doctor`)

```bash
gemini-hub init              # Interactive setup wizard
gemini-hub auth              # Run OAuth flow & ensure fixed Now Google Doc
gemini-hub doctor            # Run 5-point health check (storage, OAuth, hooks, daemon, OS)
gemini-hub push -c           # Push system clipboard into Antigravity inbox
gemini-hub push "Fix bug"    # Push inline text (--url, --workspace supported)
gemini-hub recall            # Withdraw the latest unread note from inbox
gemini-hub sync-now --force  # Manually trigger whiteboard summary & Docs overwrite
gemini-hub daemon            # Run loopback API (127.0.0.1:18765) + hotkey + Drive poller
gemini-hub service install   # Enable windowless background daemon at OS login
gemini-hub install-hooks     # Re-register Antigravity hooks in ~/.gemini/config/hooks.json
gemini-hub mcp               # Start stdio MCP server
```

### Common Troubleshooting
- **Run `gemini-hub doctor` first**: It inspects your storage backend, OAuth token, `now_doc_id`, `hooks.json` entry, daemon port `18765`, and Wayland/clipboard status in one command.
- **Extension says `Offline`**: Ensure `gemini-hub daemon` is running (or run `gemini-hub service install` so it starts automatically at login).
- **Multiple PCs**: Install `gemini-hub` on your second machine and point it to the same Google Drive account. `Gemini_Hub` automatically reads `state/registry.json` and reuses the **exact same `now_doc_id`**—zero duplicate whiteboards!

---

## Security & Privacy Architecture

- **Loopback-Only & Strict Origin Guard**: `daemon.py` binds exclusively to `127.0.0.1:18765`, enforces `Bearer` token authentication, and rejects requests from untrusted web `Origin` headers with `403 Forbidden` (preventing drive-by localhost CSRF).
- **Least-Privilege Permissions**: OAuth tokens and config files are stored outside your repository in OS-protected config directories (`0600` permissions on Linux/macOS). The Chrome extension requests only `127.0.0.1:18765` and `gemini.google.com`—never `<all_urls>`.

## License

Released under the [MIT License](./LICENSE). See [CONTRIBUTING.md](./CONTRIBUTING.md) for development and testing instructions.
