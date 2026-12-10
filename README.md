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

`Gemini_Hub v0.2.0` removes resident background pollers, lifecycle hooks, global hotkey listeners, and unpacked browser add-ons in favor of a **pure, on-demand 4-tool `stdio` MCP package** with 0% idle CPU and zero Drive clutter:

| Dimension | Manual Copy & Paste | New Cloud Doc Every Turn | **⚡ Gemini_Hub `v0.2.0` (Pure MCP)** |
| :--- | :--- | :--- | :--- |
| **Antigravity → 4 Gemini Endpoints** | Constant tab switching | **1–3 min Drive search indexing lag** | **Fixed-ID `Now` whiteboard overwritten in-place (rolling 3 entries)** |
| **4 Gemini Endpoints → Antigravity** | Manual paste only | Read-only one-way | **Native "Export to Docs" plain-text pull + queued `inbox` notes** |
| **Idle System Overhead** | None | None | **0% idle CPU, zero open ports, zero hooks, zero browser add-ons** |
| **Google Account Setup** | None | Manual folder cleanup | **Zero-login when Drive Desktop is mounted; 1-command `login` for pure API** |

### Architecture Overview

```mermaid
flowchart LR
    subgraph AG["Antigravity (On-Demand Stdio MCP · Zero Background)"]
        T1["save_handoff (whiteboard | inbox)"]
        T2["get_now_context (auto-pulls cloud whiteboard)"]
        T3["list_inbox (on-demand sync .md & .txt)"]
        T4["pull_gemini_doc (export Doc URL/ID or list recent)"]
    end

    subgraph Cloud["Shared Google Account Hub (Local Sync + Optional Drive/Docs API)"]
        NowDoc["⚡ Gemini Hub - Now (Fixed Whiteboard)"]
        Inbox["GeminiHub/inbox/*.md & *.txt"]
        Exported["Gemini Native 'Export to Docs'"]
    end

    subgraph Gemini4["4 Gemini Endpoints on the Same Google Account"]
        GWeb["Gemini Web"]
        GDesk["Gemini Desktop"]
        GMob["Gemini Mobile App"]
        GSide["Chrome Sidebar"]
    end

    T1 -->|"In-place 3-entry rolling update"| NowDoc
    NowDoc -->|"Cross-PC on-demand pull"| T2
    NowDoc -->|"/hub Saved Info rule or @Google Drive"| GWeb
    NowDoc -->|"/hub rule, @Google Drive, or MCP"| GDesk
    NowDoc -->|"/hub rule or @Google Drive"| GMob
    NowDoc -->|"/hub rule"| GSide

    GWeb -->|"One-click Export to Docs"| Exported
    GMob -->|"Export to Docs"| Exported
    GMob -->|"Share Sheet -> GeminiHub/inbox/*.txt"| Inbox
    GDesk -->|"MCP save_handoff or push -c"| Inbox
    GSide -->|"Copy + gemini-hub push -c"| Inbox

    Exported -->|"Plain-text pull"| T4
    Inbox -->|"On-demand sync & archive"| T3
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
3. **Automatic Legacy Hook Cleanup**: Removes any old `gemini-hub-sync` entry from `~/.gemini/config/hooks.json` while keeping all other user hooks untouched.

### Do I Need `gemini-hub login`?

| Your Setup | `gemini-hub login` Needed? | Why |
| :--- | :---: | :--- |
| Google Drive for Desktop is mounted and you exchange `.md` / `.txt` whiteboards & inbox notes | **No (Zero-Login)** | Reuses your signed-in Drive Desktop mount to sync `GeminiHub/⚡ Gemini Hub - Now.md` and `inbox/`. |
| You click Gemini's native **"Export to Docs"** button and want Antigravity to pull full native Google Doc text directly | **Recommended once** | Local `.gdoc` files on Drive Desktop are JSON shortcuts containing `doc_id`; 1-time OAuth unlocks direct Docs/Drive API text export. |
| Linux / headless machines without a local Drive Desktop client | **Required once** | Syncs whiteboards, `.md`/`.txt` inbox queues, and exported Docs directly via Google Drive v3 & Docs v1 APIs. |

> **Optional 1-time cloud helpers**:
> - **Universal `/hub` shortcut across all 4 Gemini endpoints**: run `gemini-hub skill`, paste the copied rule into [Gemini Saved Info](https://gemini.google.com/saved-info), and save once.
> - **Google OAuth sign-in (`$0` personal cost)**: enable Drive API & Docs API in Google Cloud Console, download a **Desktop app** OAuth JSON into `~/Downloads`, and run `gemini-hub login` (auto-discovered).

---

## 3. Everyday Natural-Language Workflow

Open a new Antigravity conversation (or refresh MCP servers) and ask in plain language—no need to memorize tool arguments:

### A. Antigravity → Gemini Web, Desktop, Mobile App & Sidebar

- **In Antigravity, simply say**:
  - *"Save our current architecture progress and open questions to the Gemini Hub whiteboard."* → Invokes `save_handoff` (`target="whiteboard"`), updating the fixed `⚡ Gemini Hub - Now` whiteboard in-place (latest 3 entries + `projects/📁 <Workspace>.md`).
- **Pick up immediately on any Gemini endpoint**:
  - **Gemini Web / Mobile App / Chrome Sidebar**: Type `/hub Compare the two approaches from my latest progress` (or `@Google Drive Gemini Hub Now`).
  - **Gemini Desktop / Second Workstation**: Ask *"Read my latest Gemini Hub context"*—even on a fresh machine with an empty cache, `get_now_context` pulls the cloud whiteboard on demand.

### B. Gemini Web, Desktop, Mobile App & Sidebar → Antigravity

- **Workflow 1 — Native "Export to Docs" → `pull_gemini_doc` (Best for Web & Mobile App)**:
  1. Click **Share & export → Export to Docs** under any Gemini response;
  2. Back in Antigravity, ask: *"Pull the Google Doc I just exported from Gemini"* (or paste the Google Docs URL directly) → `pull_gemini_doc` lists recent docs and exports clean plain text.
- **Workflow 2 — Mobile Share Sheet → `list_inbox` (Capture ideas on the go)**:
  1. Share any mobile Gemini reply as `.txt` or `.md` into `Google Drive/GeminiHub/inbox/`;
  2. In Antigravity, ask: *"Check and archive my unread Gemini Hub inbox notes"* → `list_inbox(consume=true)` syncs from Drive and delivers all queued notes in chronological order.
- **Workflow 3 — Sidebar Clipboard Push**:
  Copy any Chrome Sidebar snippet and run `gemini-hub push -c` (withdraw mistakes anytime with `gemini-hub recall`).

---

## 4. MCP Tools & CLI Reference

### 4 MCP Tools (`gemini-hub mcp`)

| Tool | Behavior |
| :--- | :--- |
| `save_handoff` | Updates the fixed `Now` whiteboard (`target="whiteboard"`) or queues a note in `inbox` (`target="inbox"`), pushing directly to Drive/Docs when `token.json` is present. |
| `get_now_context` | Returns the rolling `Now` (or `workspace`-filtered) whiteboard entries and Doc URL; automatically falls back to cloud Docs/Drive when local cache is empty. |
| `list_inbox` | Runs on-demand `sync_from_remote()` for `.md` & `.txt` notes and lists or archives (`consume=true`) unread items. |
| `pull_gemini_doc` | Exports plain text from a Google Docs URL, File ID, or local `.md`/`.txt` file, or lists the latest `limit` modified cloud docs/files; safely extracts `doc_id` from `.gdoc` shortcuts when logged out. |

### 7 CLI Subcommands

| Command | Description |
| :--- | :--- |
| `gemini-hub init` | Detect Drive mount, safely merge `~/.gemini/config/mcp_config.json`, and remove legacy `hooks.json` entries. |
| `gemini-hub login` (`auth`) | Auto-detect `client_secret_*.json` in `~/Downloads`, authorize Google OAuth, and verify the fixed `Now` Google Doc. |
| `gemini-hub doctor` | Run 5 diagnostic checks (storage, whiteboard/OAuth, `mcp_config.json`, hooks cleanliness, Drive mounts); supports `--json`. |
| `gemini-hub skill` | Copy the universal `/hub` Saved Info rule to clipboard and open Gemini Saved Info (`--no-open` supported). |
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
- **Least-Privilege Local Storage**: Configs and optional OAuth tokens live outside the repo in OS-standard user config directories (`0700`/`0600` on POSIX) using only `drive.file` and `documents` scopes.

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
| **`Gemini_Hub` + Sibling MCPs** | **MIT Open-Source** (`$0`) | On-demand Drive/Docs 4-tool stdio MCP bridge, `VaultGraph Core` (`v0.1.6`), `mcpguard-core` (`v0.1.5`), plus [19 Live Client Demos](https://qwnzkkldsfai.github.io/operation-self-sustain/demos/) | [MIT License](./LICENSE) · [Operation Self-Sustain](https://qwnzkkldsfai.github.io/operation-self-sustain/) |
| **$0+ Free Clean-Room Eval Pack** | **Free Tryout** (`$0+`) | Instant clean-room evaluation bundle for local `VaultGraph` + `mcpguard` verification workflows | [Gumroad ($0+)](https://citizenjie.gumroad.com/l/vaultgraph-mcpguard-free-eval-pack) |
| **Gemini Hub Pro Kit v1.0** | **Optional Pro** (`$29` Early-Bird · std `$39`) | Offline `.whl` package + local 24/7 git-worktree branch isolation, circuit-breaker & Connect-RPC awakener (`--auto-wake`) orchestration | [Ko-fi](https://ko-fi.com/s/02f5e3bf94) · [Gumroad](https://citizenjie.gumroad.com/l/kbqhtf) |
| **All-Access Survivor Pass v1.0** | **Optional Bundle** (`$49`) | Bundles **Gemini Hub Pro Kit v1.0** + **Autonomous AI Engineering Blueprint / AI War-Room Blueprint** + **Cloud GPU & Drive Studio Pro v1.0** + **Genesis Survivors Wall** attribution | [Ko-fi](https://ko-fi.com/s/3fe7714d7c) · [Gumroad](https://citizenjie.gumroad.com/l/tyaap) |

---

## License

Released under the [MIT License](./LICENSE). See [CONTRIBUTING.md](./CONTRIBUTING.md) for development and testing guidelines.

---

Need **Custom MCP Integration** for your team's IDE workflows, Google Drive pipelines, or private tooling?
Start with the [$0+ Free Clean-Room Eval Pack](https://citizenjie.gumroad.com/l/vaultgraph-mcpguard-free-eval-pack), browse live kits on [Ko-fi Shop](https://ko-fi.com/operation_self_sustain/shop) or [Gumroad](https://citizenjie.gumroad.com/), support ongoing maintenance via [Ko-fi](https://ko-fi.com/operation_self_sustain), or submit an optional custom request on [Ko-fi Commissions](https://ko-fi.com/operation_self_sustain/commissions).
