# ⚡ Gemini_Hub `v0.2.0`

<p align="center">
  <strong>Zero-background, pure <code>stdio</code> MCP context bridge connecting Antigravity with Gemini Web, Gemini Desktop, Gemini Mobile App, and Chrome Sidebar under one shared Google account.</strong>
</p>

<p align="center">
  <a href="./README.md"><img src="https://img.shields.io/badge/Lang-English-2563eb?style=flat-square" alt="English" /></a>
  <a href="./README.zh-CN.md"><img src="https://img.shields.io/badge/%E8%AF%AD%E8%A8%80-%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-10b981?style=flat-square" alt="简体中文" /></a>
  <a href="https://github.com/qwnzkkldsfai/Gemini_Hub/actions"><img src="https://img.shields.io/github/actions/workflow/status/qwnzkkldsfai/Gemini_Hub/ci.yml?branch=main&style=flat-square&label=CI%20%28Win%20%7C%20macOS%20%7C%20Linux%29" alt="CI Status" /></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-f59e0b?style=flat-square" alt="MIT License" /></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776ab?style=flat-square" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/MCP-v0.2.0_Pure_Stdio-7c3aed?style=flat-square" alt="MCP v0.2.0" />
  <a href="https://registry.modelcontextprotocol.io/?q=io.github.qwnzkkldsfai%2Fgemini-hub"><img src="https://img.shields.io/badge/MCP_Registry-io.github.qwnzkkldsfai%2Fgemini--hub-0f766e?style=flat-square" alt="Official MCP Registry" /></a>
  <a href="https://github.com/qwnzkkldsfai/vaultgraph-core"><img src="https://img.shields.io/badge/Sibling_MCP-VaultGraph_Core_v0.1.6-059669?style=flat-square" alt="VaultGraph Core (MIT MCP)" /></a>
  <a href="https://qwnzkkldsfai.github.io/operation-self-sustain/"><img src="https://img.shields.io/badge/Telemetry_%26_Pro_Kits-Live-6366f1?style=flat-square" alt="Public Live Survival Telemetry & Pro Kits" /></a>
</p>

<p align="center">
  <sub>
    <a href="https://registry.modelcontextprotocol.io/?q=io.github.qwnzkkldsfai%2Fgemini-hub">Official MCP Registry</a> ·
    <a href="#related-open-core--pro-companion-tools">Related Open-Core &amp; Pro Companion Tools</a> ·
    <a href="https://github.com/qwnzkkldsfai/vaultgraph-core">VaultGraph Core (MIT MCP)</a> ·
    <a href="https://qwnzkkldsfai.github.io/operation-self-sustain/">Live Survival Telemetry &amp; Pro Kits</a> ·
    <a href="https://citizenjie.gumroad.com/l/vaultgraph-mcpguard-free-eval-pack">Free Eval Pack ($0+)</a> ·
    <a href="https://ko-fi.com/operation_self_sustain/shop">Ko-fi Shop</a> ·
    <a href="https://citizenjie.gumroad.com/">Gumroad</a>
  </sub>
</p>

---

## 1. Why `Gemini_Hub v0.2.0`?

**Gemini Web (`gemini.google.com`)**, **Gemini Desktop**, **Gemini Mobile App**, and **Chrome Sidebar** already share a single Google account in the cloud—yet remain isolated from your local **Antigravity** coding sessions.

`Gemini_Hub v0.2.0` removes resident background pollers, lifecycle hooks, global hotkey listeners, and unpacked browser add-ons in favor of a **pure, on-demand 8-tool `stdio` MCP package** with 0% idle CPU and zero Drive clutter:

| Dimension | Manual Copy & Paste | New Cloud Doc Every Turn | **⚡ Gemini_Hub `v0.2.0` (Pure MCP)** |
| :--- | :--- | :--- | :--- |
| **Antigravity → 4 Gemini Endpoints** | Constant tab switching | **1–3 min Drive search indexing lag** | **Zero manual send: every finished turn silently auto-syncs to Drive; ask Gemini to read any session directly** |
| **4 Gemini Endpoints → Antigravity** | Manual paste only | Read-only one-way | **Zero manual send: ask Antigravity to read any Gemini chat—auto-fetches straight from your signed-in browser** |
| **Idle System Overhead** | None | None | **0% idle CPU, zero open ports, zero console popups (`pythonw` windowless), zero Drive clutter** |
| **Google Account Setup** | None | Manual folder cleanup | **Zero-login for clipboard & Drive Desktop; 1-command `login` unlocks Google Tasks voice/chat mailbox** |

### Architecture Overview

```mermaid
flowchart LR
    subgraph AG["Antigravity (On-Demand Stdio MCP · Zero Background)"]
        T1["save_handoff / sync_session (Send progress or named session)"]
        T2["get_now_context / read_session (Read session by name or ID)"]
        T3["list_inbox / list_sessions (Mailbox cleanup & session catalog)"]
        T4["pull_clipboard (1-click copy direct read on same PC)"]
        T5["pull_gemini_doc (export long Google Doc URL/ID)"]
    end

    subgraph Cloud["Shared Google Account Hub"]
        NowDoc["⚡ Now Whiteboard & 💬 Fixed-ID Session Docs"]
        TasksBox["Google Tasks Mailbox (Hub + session name · auto-cleaned)"]
        Exported["Gemini 'Export to Docs' / Drive inbox"]
    end

    subgraph Gemini4["4 Gemini Endpoints on the Same Google Account"]
        GWeb["Gemini Web"]
        GDesk["Gemini Desktop"]
        GMob["Gemini Mobile App"]
        GSide["Chrome Sidebar"]
    end

    T1 -->|"In-place 3-entry rolling update"| NowDoc
    NowDoc -->|"Cross-PC 'Receive from Gemini Hub'"| T2
    NowDoc -->|"Say 'Receive from Gemini Hub'"| GWeb
    NowDoc -->|"Say 'Receive from Gemini Hub'"| GDesk
    NowDoc -->|"Say 'Receive from Gemini Hub'"| GMob
    NowDoc -->|"Say 'Receive from Gemini Hub'"| GSide

    GWeb -->|"Say 'Send to Gemini Hub'"| TasksBox
    GMob -->|"Voice/Chat 'Send to Gemini Hub'"| TasksBox
    GDesk -->|"Say 'Send to Gemini Hub' or Copy"| TasksBox
    GSide -->|"Click native Copy icon"| T4
    GWeb -->|"10k+ word 'Export to Docs'"| Exported

    TasksBox -->|"Pull full text, archive locally & delete temp task"| T3
    Exported -->|"Plain-text pull"| T5
```

---

## 2. 30-Second 2-Step Setup

### Step 1: Install `gemini-hub`

```bash
# Recommended via uv:
uv tool install "gemini-hub[all] @ git+https://github.com/qwnzkkldsfai/Gemini_Hub.git"

# Or from a local clone:
uv tool install "./Gemini_Hub[all]"

# Or via pipx:
pipx install "git+https://github.com/qwnzkkldsfai/Gemini_Hub.git"
```

### Step 2: Run `gemini-hub init`

```bash
gemini-hub init
```

One command handles everything safely:
1. **Adaptive Storage Detection**: Automatically detects your mounted Google Drive folder on Windows (`G:\My Drive` / localized Drive mounts), macOS (`~/Library/CloudStorage/GoogleDrive-*`), or Linux (`rclone` / `gvfs` / `Insync`) for zero-login `local_sync` mode—or selects clientless `pure_api` mode when no local mount is present.
2. **Non-Destructive `~/.gemini/config/mcp_config.json` Merge**: Registers `gemini-hub` into Antigravity's global MCP config while preserving all existing MCP entries (corrupted JSON is safely rejected without overwriting your file).
3. **Windowless Auto-Sync & Direct-Read Skill**: Cleans legacy `hooks.json` entries, registers the `<25ms` windowless `Stop` auto-sync + global `gemini-hub` direct-read skill, and backfills your recent active conversations into `GeminiHub/sessions/`.

### Do I Need `gemini-hub login`?

| Your Setup | `gemini-hub login` Needed? | Why |
| :--- | :---: | :--- |
| Same-PC 1-click Copy (`pull_clipboard`) + Google Drive Desktop `.md` whiteboard sync | **No (Zero-Login)** | Reads your local clipboard directly and syncs `GeminiHub/⚡ Gemini Hub - Now.md` via your signed-in Drive Desktop mount. |
| Zero-click **"Send to Gemini Hub"** voice/chat handoff via Google Tasks across Mobile/Web/Desktop + native Google Doc export | **Recommended once** | Enable **Google Tasks API**, **Drive API**, and **Docs API** in Cloud Console and run `gemini-hub login` once to unlock the Google Tasks mailbox and native `.gdoc` text export. |
| Linux / headless machines without a local Drive Desktop client | **Required once** | Syncs whiteboards, Google Tasks mailbox, `.md`/`.txt` inbox queues, and exported Docs directly via Google APIs. |

> **1-Time Bidirectional Rule Setup (Recommended)**:
> 1. **Bind `"Send to Gemini Hub"` / `"Receive from Gemini Hub"` (with named/ID session support) across all 4 Gemini endpoints**: run `gemini-hub skill` in your terminal to copy the filter-safe Saved Info rule below and open [Gemini Saved Info](https://gemini.google.com/saved-info) (or paste it directly on mobile once):
>    ```text
>    I keep my active coding progress notes in Gemini Hub Now and individual session transcripts inside the GeminiHub folder of my Google Drive. When I say receive from Gemini Hub (or specify a session name or short ID to receive), please read the matching session file or the latest section of Gemini Hub Now in that folder to continue our discussion; when I say send to Gemini Hub, I keep a new task in Google Tasks titled Hub followed by the current session name and record the latest conclusions and key points in the task notes.
>    ```
> 2. **Google OAuth sign-in (`$0` personal cost)**: enable **Google Drive API**, **Google Docs API**, and **Google Tasks API** in Google Cloud Console, download a **Desktop app** OAuth JSON into `~/Downloads`, and run `gemini-hub login` in your terminal (auto-discovered).

---

## 3. Everyday Zero-Send Workflow: Just Ask Where You Are

You **never** need to go to Side A and click "Send" before reading on Side B—just ask for the conversation directly from whichever side you are currently using:

| Where You Are | All You Say | What Happens Automatically (Zero Manual Send) |
| :--- | :--- | :--- |
| **In Gemini**<br>*(Web / Mobile / Desktop / Sidebar)* | **"Read my latest progress"**<br>or **"Read my `<topic>` session"** | Every finished Antigravity turn is already auto-synced silently (`<25ms` windowless `pythonw`) into `GeminiHub/⚡ Gemini Hub - Now` and `sessions/💬 <Title> [<short_id>]` in Google Drive. |
| **In Antigravity** | **"Read my latest Gemini chat"**<br>or **"Read my Gemini chat about `<topic>`"** | Even mobile Gemini chats appear automatically at the top of `gemini.google.com/app` under the same Google account—if uncached, Antigravity automatically dispatches its built-in `browser` subagent to read and cache the live chat! |
| **In Antigravity Window A**<br>*(reading local Window B)* | **"Read my `<topic or short ID>` session"** | `read_session` reads the latest clean turns straight from local Antigravity storage in ~10ms without switching windows. |

*(Explicit **"Send to Gemini Hub"** / **"Receive from Gemini Hub"** phrases and 1-click Copy `pull_clipboard` also remain available anytime.)*

### Bidirectional Read/Sync by Session Name or Short ID

- **Browse Recent Sessions on Both Sides**: Ask Antigravity to *"List recent sessions"* (or run `gemini-hub session list`) to view session titles, 8-char short IDs, sources, workspaces, and timestamps across local Antigravity and Gemini Hub.
- **Read Any Antigravity Conversation in Gemini**: Without even switching windows, tell Antigravity *"Send session `OCR Error` (or `b200437b`, or `latest`) to Gemini Hub"* → `sync_session` extracts the latest clean user/assistant turns from Antigravity's local store into a fixed-ID Google Doc `💬 <Title> [<short_id>]` (overwritten in-place); on Gemini Web/Mobile/Desktop/Sidebar, say *"Receive session `OCR Error` (or `b200437b`) from Gemini Hub"*.
- **Read Any Gemini Conversation in Antigravity**: Say *"Send to Gemini Hub"* inside any Gemini chat (or click **Export to Docs**); back in Antigravity, say *"Receive session `<name or ID>` from Gemini Hub"* → `read_session` pulls only that matching session (leaving unrelated tasks untouched) and keeps it indexed in `sessions/` for re-reading anytime.

### Three Return Channels Matched to Every Scenario

- **Channel A — Pure Voice/Chat `"Send to Gemini Hub"` via Google Tasks (Zero clicks across Mobile, Web & Desktop)**:
  1. In Gemini Mobile App (even hands-free by voice), Gemini Web, or Desktop, say: **"Send to Gemini Hub"**;
  2. Back in Antigravity, say: **"Receive from Gemini Hub"** (**strictly touches only `Hub`-prefixed tasks or tasks in a dedicated `Gemini Hub` list—never touching your personal to-do tasks and leaving zero clutter in Google Drive**).
- **Channel B — Same-PC 1-Second Copy → `pull_clipboard` (Fastest for Chrome Sidebar, Desktop & Web)**:
  1. Click the native **📋 Copy** icon beneath any reply in **Chrome Sidebar**, Gemini Desktop, or Gemini Web;
  2. Switch to Antigravity and say: *"Implement the plan I just copied"* → `pull_clipboard` reads your system clipboard directly—**zero terminal commands, zero intermediate files**.
- **Channel C — 10,000+ Word Long-Form Fallback ("Export to Docs" → `pull_gemini_doc`)**:
  For massive multi-page reports, click **Export to Docs** under a Gemini reply and ask Antigravity to *"Pull the Google Doc I just exported from Gemini"*.

---

## 4. MCP Tools & CLI Reference

### 8 MCP Tools (`gemini-hub mcp`)

| Tool | Behavior |
| :--- | :--- |
| `save_handoff` | Handles **"Send to Gemini Hub"**: updates the fixed `Now` whiteboard (`target="whiteboard"`) or queues a note in `inbox` (`target="inbox"`), pushing directly to Drive/Docs when `token.json` is present. |
| `get_now_context` | Returns the rolling `Now` (or `workspace`-filtered) whiteboard entries and Doc URL; automatically falls back to cloud Docs/Drive on a fresh machine or when **"Receive from Gemini Hub"** finds an empty inbox. |
| `list_inbox` | Handles **"Receive from Gemini Hub"**: pulls `Hub` / `[Hub]` notes from Google Tasks (reassembling `Hub 1/2` parts, indexing named sessions into `sessions/`, and deleting consumed `Hub` tasks while leaving personal tasks untouched) alongside Drive `.md` & `.txt` inbox notes. |
| `list_sessions` | Lists recent conversations across local Antigravity and Gemini Hub (Google Tasks sessions, `sessions/` store, and exported Google Docs) with titles, 8-char short IDs, sources, and timestamps. |
| `sync_session` | Extracts the latest clean dialogue turns from a local Antigravity conversation by **session name, short ID / UUID, or `latest`**, publishing in-place to `GeminiHub/sessions/💬 <Title> [<short_id>]` (local `.md` + fixed-ID Google Doc + optional `Now` whiteboard). |
| `read_session` | Reads the latest dialogue/content of any conversation by **session name, short ID / UUID, Google Doc URL, or `latest`** across Gemini (Google Tasks, synced `sessions/`, exported Google Docs) and local Antigravity. |
| `pull_clipboard` | Reads text directly from the local system clipboard after clicking Copy in Chrome Sidebar, Desktop, or Web (optional `save_to_inbox=true`). |
| `pull_gemini_doc` | Exports plain text from a Google Docs URL, File ID, or local `.md`/`.txt` file, or lists the latest `limit` modified cloud docs/files; safely extracts `doc_id` from `.gdoc` shortcuts when logged out. |

### 8 CLI Subcommands

| Command | Description |
| :--- | :--- |
| `gemini-hub init` | Detect Drive mount, safely merge `~/.gemini/config/mcp_config.json`, and remove legacy `hooks.json` entries. |
| `gemini-hub login` (`auth`) | Auto-detect `client_secret_*.json` in `~/Downloads`, authorize Google Drive / Docs / Tasks OAuth, and verify the fixed `Now` Google Doc. |
| `gemini-hub doctor` | Run 5 diagnostic checks (storage, whiteboard & Drive/Docs/Tasks OAuth, `mcp_config.json`, hooks cleanliness, Drive mounts); supports `--json`. |
| `gemini-hub skill` | Copy the symmetric `"Send to Gemini Hub / Receive from Gemini Hub"` (with named/ID session support) Saved Info rule to clipboard and open Gemini Saved Info (`--no-open` supported). |
| `gemini-hub session [list\|sync\|read] [name_or_id]` | List recent sessions across both sides, sync a local Antigravity session by name or short ID, or read any latest session by name or ID (`--json` supported). |
| `gemini-hub push [text] [-c]` | Push a note into `inbox/` from CLI text, `--file`, `--clipboard` (`-c`), or `stdin` (`-w` for workspace hint). |
| `gemini-hub recall` | Withdraw the latest unread note from `inbox/` (`--json` supported). |
| `gemini-hub mcp` | Start the zero-dependency JSON-RPC 2.0 `stdio` MCP server. |

---

## 5. Manual MCP Config, Docker & Security

- **Official MCP Registry**: [`io.github.qwnzkkldsfai/gemini-hub`](https://registry.modelcontextprotocol.io/?q=io.github.qwnzkkldsfai%2Fgemini-hub) (`v0.2.0`, OCI `ghcr.io/qwnzkkldsfai/gemini-hub:0.2.0`)

### Standard `mcpServers` Entry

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

### Docker MCP Quickstart (Zero Local Python Install)

```bash
docker run -i --rm \
  -e GEMINI_HUB_CONFIG_DIR=/data/config \
  -e GEMINI_HUB_CACHE_DIR=/data/cache \
  -v gemini-hub-data:/data \
  ghcr.io/qwnzkkldsfai/gemini-hub:0.2.0
```

Or configure the OCI container directly in `mcpServers`:

```json
{
  "mcpServers": {
    "gemini-hub": {
      "command": "docker",
      "args": [
        "run", "-i", "--rm",
        "-e", "GEMINI_HUB_CONFIG_DIR=/data/config",
        "-e", "GEMINI_HUB_CACHE_DIR=/data/cache",
        "-v", "gemini-hub-data:/data",
        "ghcr.io/qwnzkkldsfai/gemini-hub:0.2.0"
      ]
    }
  }
}
```

### Security & Privacy
- **Zero Open Ports & Zero Background Polling**: Executes strictly over `stdio` when invoked by your MCP client or CLI—nothing listens on localhost or external ports.
- **Least-Privilege Local Storage**: Configs and optional OAuth tokens live outside the repo in OS-standard user config directories (`0700`/`0600` on POSIX) using only `drive.file`, `documents`, and `tasks` scopes.

---

## Related Open-Core & Pro Companion Tools

`Gemini_Hub` stays scoped to MIT-licensed local and Google Drive/Docs MCP context bridging. Related open-core tools and optional companion packages:

| Project / Channel | Scope & Technical Details | Links |
| :--- | :--- | :--- |
| **[VaultGraph Core](https://github.com/qwnzkkldsfai/vaultgraph-core)** *(MIT Sibling MCP)* | AGPL-free static dependency/AST license scanner (`license-audit`), local Graph+RRF sample retrieval harness (`eval --golden --corpus sample`), and zero-dependency JSON-RPC 2.0 `stdio` MCP server (`mcp-stdio`). Official MCP Registry: `io.github.qwnzkkldsfai/vaultgraph-core` (`v0.1.6`, `active`). | [GitHub Repo](https://github.com/qwnzkkldsfai/vaultgraph-core) |
| **[mcpguard-core](https://github.com/qwnzkkldsfai/mcpguard-core)** *(MIT Sibling MCP)* | Zero-dependency pre-flight MCP tool-poisoning & secret-leak scanner (`scan-text`, `scan-tools`), signed `.mcpb` desktop bundle builder, and JSON-RPC 2.0 `stdio` server (`mcp-stdio`). Official MCP Registry: `io.github.qwnzkkldsfai/mcpguard-core` (`v0.1.5`, `active`). | [GitHub Repo](https://github.com/qwnzkkldsfai/mcpguard-core) |
| **[Public Live Survival Telemetry & Pro Kits](https://qwnzkkldsfai.github.io/operation-self-sustain/)** | Public operational telemetry ledger, [19 Live Client Demos](https://qwnzkkldsfai.github.io/operation-self-sustain/demos/), and optional Pro companion kits, including the Connect-RPC awakener (`--auto-wake`), Sidecar permission compiler, git-worktree branch isolation and circuit-breaker kits, plus turnkey VaultGraph appliances. | [Telemetry & Pro Kits](https://qwnzkkldsfai.github.io/operation-self-sustain/) · [19 Live Client Demos](https://qwnzkkldsfai.github.io/operation-self-sustain/demos/) |
| **Storefronts** | Instant **$0+ Free Clean-Room Eval Pack** tryout plus optional packaged Pro kits (`Gemini Hub Pro Kit`, `War-Room Blueprint`, `VaultGraph Appliance / Pro`, and bundle tiers). | [$0+ Free Clean-Room Eval Pack](https://citizenjie.gumroad.com/l/vaultgraph-mcpguard-free-eval-pack) · [Ko-fi Shop](https://ko-fi.com/operation_self_sustain/shop) · [Tier A $79](https://ko-fi.com/s/a5413ebffe) · [Gumroad](https://citizenjie.gumroad.com/) |

1-line `uvx` quickstart for `VaultGraph Core` (no local clone required; replace `self-check` with `mcp-stdio` for MCP clients):

```bash
uvx --from "git+https://github.com/qwnzkkldsfai/vaultgraph-core" vaultgraph-core self-check
```

### MIT Open-Core vs Optional Pro Companion Kits

All core `Gemini_Hub`, `VaultGraph Core`, and `mcpguard-core` source code in these repositories remains **MIT-licensed (`$0`)**. Optional packaged kits below fund ongoing maintenance under **[Operation Self-Sustain](https://qwnzkkldsfai.github.io/operation-self-sustain/)**:

| Package / Tier | License & Pricing | What Is Included | Direct Checkout / Tryout |
| :--- | :--- | :--- | :--- |
| **`Gemini_Hub` + Sibling MCPs** | **MIT Open-Source** (`$0`) | On-demand Drive/Docs/Tasks 8-tool stdio MCP bridge, `VaultGraph Core` (`v0.1.6`), `mcpguard-core` (`v0.1.5`), plus [19 Live Client Demos](https://qwnzkkldsfai.github.io/operation-self-sustain/demos/) | [MIT License](./LICENSE) · [Operation Self-Sustain](https://qwnzkkldsfai.github.io/operation-self-sustain/) |
| **$0+ Free Clean-Room Eval Pack** | **Free Tryout** (`$0+`) | Instant clean-room evaluation bundle for local `VaultGraph` + `mcpguard` verification workflows | [Gumroad ($0+)](https://citizenjie.gumroad.com/l/vaultgraph-mcpguard-free-eval-pack) |
| **Gemini Hub Pro Kit v1.0** | **Optional Pro** (`$29` Early-Bird · std `$39`) | Offline `.whl` package + local 24/7 git-worktree branch isolation, circuit-breaker & Connect-RPC awakener (`--auto-wake`) orchestration | [Ko-fi](https://ko-fi.com/s/02f5e3bf94) · [Gumroad](https://citizenjie.gumroad.com/l/kbqhtf) |
| **All-Access Survivor Pass v1.0** | **Optional Bundle** (`$49`) | Bundles **Gemini Hub Pro Kit v1.0** + **Autonomous AI Engineering Blueprint / AI War-Room Blueprint** + **Cloud GPU & Drive Studio Pro v1.0** + **Genesis Survivors Wall** attribution | [Ko-fi](https://ko-fi.com/s/3fe7714d7c) · [Gumroad](https://citizenjie.gumroad.com/l/tyaap) |

---

## License

Released under the [MIT License](./LICENSE). See [CONTRIBUTING.md](./CONTRIBUTING.md) for development and testing guidelines.

---

Need **Custom MCP Integration** for your team's IDE workflows, Google Drive pipelines, or private tooling?
Start with the [$0+ Free Clean-Room Eval Pack](https://citizenjie.gumroad.com/l/vaultgraph-mcpguard-free-eval-pack), browse live kits on [Ko-fi Shop](https://ko-fi.com/operation_self_sustain/shop) or [Gumroad](https://citizenjie.gumroad.com/), support ongoing maintenance via [Ko-fi](https://ko-fi.com/operation_self_sustain), or submit an optional custom request on [Ko-fi Commissions](https://ko-fi.com/operation_self_sustain/commissions).
