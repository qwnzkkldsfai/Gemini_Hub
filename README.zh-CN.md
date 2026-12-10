# ⚡ Gemini_Hub `v0.2.0`（零后台纯 MCP 同账号上下文中枢）

<p align="center">
  <strong>零常驻进程、零浏览器插件、零生命周期钩子——仅凭一个按需唤醒的 <code>stdio</code> MCP，让 Antigravity 与共用同一 Google 账号的 Gemini 网页版、Desktop 桌面端、手机 App、Chrome 侧边栏丝滑双向互通。</strong>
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
  <a href="https://qwnzkkldsfai.github.io/operation-self-sustain/"><img src="https://img.shields.io/badge/Telemetry_%26_Pro_Kits-Live-6366f1?style=flat-square" alt="公开实时遥测与 Pro 进阶套件" /></a>
</p>

<p align="center">
  <sub>
    <a href="https://registry.modelcontextprotocol.io/?q=io.github.qwnzkkldsfai%2Fgemini-hub">Official MCP Registry</a> ·
    <a href="#关联开源生态与进阶工具">关联开源生态与进阶工具</a> ·
    <a href="https://github.com/qwnzkkldsfai/vaultgraph-core">VaultGraph Core (MIT MCP)</a> ·
    <a href="https://qwnzkkldsfai.github.io/operation-self-sustain/">公开实时遥测与 Pro 进阶套件</a> ·
    <a href="https://citizenjie.gumroad.com/l/vaultgraph-mcpguard-free-eval-pack">免费评测包 ($0+)</a> ·
    <a href="https://ko-fi.com/operation_self_sustain/shop">Ko-fi 商店</a> ·
    <a href="https://citizenjie.gumroad.com/">Gumroad</a>
  </sub>
</p>

---

## 一、 核心设计：只要同一个 Google 账号，四端与 IDE 天然互通

**Gemini 网页版（`gemini.google.com`）**、**Gemini Desktop 桌面端**、**手机端 Gemini App** 与 **Chrome 浏览器侧边栏**本身共享同一个 Google 账号的云端生态（Google Drive / Google Docs / 已保存的信息），唯独与本地 **Antigravity** 代码会话隔着一堵墙。

`Gemini_Hub v0.2.0` 做了一次彻底减法——砍掉旧版所有常驻后台轮询进程、生命周期自动钩子、全局快捷键拦截与未打包浏览器插件，收敛为一个**平时 0% CPU、仅在对话点名时按需读写的标准 4 工具 `stdio` MCP**：

| 维度 | 手动复制粘贴 | 每轮新建临时云文档 | **⚡ Gemini_Hub `v0.2.0`（纯 MCP）** |
| :--- | :--- | :--- | :--- |
| **Antigravity → Gemini 四端** | 反复切窗粘贴，打断思路 | **卡在 1～3 分钟新文档搜索索引延迟** | **固定 ID `Now` 白板原地滚动擦写（最近 3 条），秒读不丢历史** |
| **Gemini 四端 → Antigravity** | 纯手动搬运 | 单向只读，无法回传 | **原生「导出到 Google 文档」直拉正文 + 云盘 `inbox` 队列消费** |
| **平时后台占用与打扰** | 无 | 无 | **0% CPU、零监听端口、零弹窗钩子、无需装浏览器扩展** |
| **Google 账号接入成本** | 无 | 每次手动整理目录 | **有桌面云盘即零登录秒通；无客户端或读原生云文档仅需一次 `login`** |

### 工作流全景图

```mermaid
flowchart LR
    subgraph AG["Antigravity (按需 Stdio MCP · 零后台)"]
        T1["save_handoff (更新白板 | 投递收件箱)"]
        T2["get_now_context (读白板 · 本地空时自动拉云端)"]
        T3["list_inbox (按需同步并归档 .md / .txt)"]
        T4["pull_gemini_doc (按链接/ID 导正文或列最近云文档)"]
    end

    subgraph Cloud["同一 Google 账号云端中枢 (本地同步盘 + 可选 Drive/Docs API)"]
        NowDoc["⚡ 刚刚 (Gemini Hub Now) 固定白板"]
        Inbox["GeminiHub/inbox/*.md & *.txt"]
        Exported["Gemini 原生「导出到 Google 文档」"]
    end

    subgraph Gemini4["共用同一 Google 账号的 Gemini 四端"]
        GWeb["Gemini 网页版"]
        GDesk["Gemini Desktop"]
        GMob["手机端 Gemini App"]
        GSide["Chrome 浏览器侧边栏"]
    end

    T1 -->|"原地滚动更新最近 3 条"| NowDoc
    NowDoc -->|"换电脑按需拉取"| T2
    NowDoc -->|"/hub 记忆规则 或 @Google Drive"| GWeb
    NowDoc -->|"/hub 规则、@Google Drive 或 MCP"| GDesk
    NowDoc -->|"/hub 规则 或 @Google Drive"| GMob
    NowDoc -->|"/hub 规则"| GSide

    GWeb -->|"底部一键「导出到 Google 文档」"| Exported
    GMob -->|"导出到文档"| Exported
    GMob -->|"系统分享存至 GeminiHub/inbox/*.txt"| Inbox
    GDesk -->|"MCP save_handoff 或 push -c"| Inbox
    GSide -->|"复制后 gemini-hub push -c"| Inbox

    Exported -->|"直拉纯文本正文"| T4
    Inbox -->|"按需同步消费"| T3
```

---

## 二、 30 秒两步安装接入

### 第 1 步：安装 `gemini-hub`

```bash
# 推荐通过 uv 全局安装：
uv tool install "gemini-hub[all] @ git+https://github.com/qwnzkkldsfai/Gemini_Hub.git"

# 若从本地源码目录安装（Windows 路径含中文时请勿加 -e）：
uv tool install "E:\你的路径\Gemini_Hub[all]"

# 或通过 pipx 安装：
pipx install "git+https://github.com/qwnzkkldsfai/Gemini_Hub.git"
```

### 第 2 步：运行 `gemini-hub init` 自动挂载 MCP

```bash
gemini-hub init --lang zh-CN
```

这一条命令会自动办妥三件事：
1. **自适应探测存储通道**：自动识别本机已挂载的 Google Drive 同步盘（Windows `G:\我的云端硬盘` / `My Drive`、macOS `~/Library/CloudStorage/GoogleDrive-*`、Linux `rclone` / `gvfs` / `Insync`），存在即启用免登录 `local_sync` 模式；未安装桌面云盘时自动设为 `pure_api` 云端直连模式。
2. **无损合并写入 `~/.gemini/config/mcp_config.json`**：自动把 `gemini-hub` 注册进 Antigravity 全局 MCP 配置，完整保留你原有的其他 MCP 项（若原文件 JSON 语法损坏会直接报错拒写，绝不覆盖清空原文件）。
3. **自动清理历史遗留钩子**：若 `~/.gemini/config/hooks.json` 中残留旧版 `gemini-hub-sync`，会自动将其剔除并保留你的其他自定义钩子。

### 双通道对照：我需要运行 `gemini-hub login` 吗？

| 你的使用场景 | 是否需要 `gemini-hub login` | 说明 |
| :--- | :---: | :--- |
| 本机已装 Google Drive 桌面同步盘，且日常用 `.md`/`.txt` 白板与收件箱 | **不需要（零登录即通）** | 直接复用桌面同步盘已登录的 Google 账号同步 `GeminiHub/⚡ 刚刚 (Gemini Hub Now).md` 与 `inbox/`。 |
| 在 Gemini 点原生 **「导出到 Google 文档」** 后想在 Antigravity 直接拉取原生 Google Doc 正文 | **推荐运行一次** | 桌面同步盘中的 `.gdoc` 仅是含 `doc_id` 的快捷方式，授权一次 OAuth 即可通过 API 直接导出纯文本正文。 |
| Linux / 无桌面同步盘电脑，或多台无盘设备纯云端互通 | **需要运行一次** | 全程通过 Google Drive v3 / Docs v1 API 按需读写同一账号云端数据。 |

> **一次性可选配置**：
> - **绑定四端通用 `/hub` 快捷语义**：运行 `gemini-hub skill`，会自动把记忆说明复制到剪贴板并打开 [Gemini 已保存的信息](https://gemini.google.com/saved-info)，按 `Ctrl+V` 保存一次后，网页版、Desktop、手机 App、浏览器侧边栏四个端都能直接听懂 `/hub`。
> - **完成 Google OAuth 授权（免费 `$0`）**：在 Google Cloud Console 启用 Drive API 与 Docs API，创建类型为 **桌面应用（Desktop app）** 的 OAuth 凭据并下载 JSON 到系统 `Downloads` 文件夹，直接运行 `gemini-hub login` 即可自动识别并弹窗完成授权。

---

## 三、 日常丝滑对话用法（无需背工具参数）

接入完成后，新开一个 Antigravity 会话即可直接用自然语言指挥它读写上下文：

### 1. 从 Antigravity 同步进展到 Gemini 四端

- **在 Antigravity 里直接说**：
  - *「把刚才定位到的架构结论和待定问题同步到 Gemini Hub 白板」* → 自动调用 `save_handoff`（`target="whiteboard"`），原地更新固定白板 `⚡ 刚刚 (Gemini Hub Now)`（置顶最新一条、滚动保留最近 3 条，并同步归档到 `projects/📁 <项目名>.md`）。
- **切到任意一端 Gemini 接着聊**：
  - **Gemini 网页版 / 手机 App / Chrome 侧边栏**：输入 `/hub 帮我评估一下刚才白板里的两个备选方案`（或输入 `@Google Drive Gemini Hub Now`），即刻读到最新工程上下文。
  - **Gemini Desktop / 另一台电脑的 Antigravity**：直接说 *「读一下 Gemini Hub 最新白板」*，即使新电脑本地缓存为空，`get_now_context` 也会按需从云端拉回最新内容。

### 2. 从 Gemini 四端把讨论结论传回 Antigravity

- **方式 A — 原生「导出到 Google 文档」直拉（网页版 & 手机 App 最顺手）**：
  1. 在 Gemini 网页版或手机 App 回复底部点击 **分享与导出 → 导出到 Google 文档（Export to Docs）**；
  2. 回到 Antigravity 直接说：*「拉一下我刚在 Gemini 导出的那篇云文档」*（或直接把 Google Docs 链接贴进对话框）→ 自动调用 `pull_gemini_doc` 列出最近文档并导出纯文本正文。
- **方式 B — 手机离座分享存收件箱（通勤路上攒灵感）**：
  1. 在手机 Gemini App 点 **分享 → 保存到云端硬盘**，把 `.txt` 或 `.md` 存入 `GeminiHub/inbox/`（支持连投多条）；
  2. 回到电脑前对 Antigravity 说：*「看一下 Gemini Hub 收件箱里的未读纸条并归档」* → 自动调用 `list_inbox(consume=true)` 先同步云端再一次性读取归档。
- **方式 C — 桌面侧边栏剪贴板秒投**：
  在浏览器侧边栏或任意桌面窗口复制一段内容后，终端执行 `gemini-hub push -c`（投错可随时用 `gemini-hub recall` 撤回最新一条）。

---

## 四、 MCP 工具与 CLI 命令速查

### 4 个 MCP 工具（`gemini-hub mcp`）

| 工具名 | 作用与触发行为 |
| :--- | :--- |
| `save_handoff` | `target="whiteboard"` 原地更新固定 `Now` 白板与项目留底；`target="inbox"` 向收件箱投递待办纸条。存在 `token.json` 时当场直推云端。 |
| `get_now_context` | 读取最新 `Now`（或指定 `workspace`）滚动白板摘要及云文档直达链接；本地缓存为空时自动按需拉取云端白板。 |
| `list_inbox` | 先按需执行 `sync_from_remote()` 拉取云端 `.md` 与 `.txt` 纸条，再列出或消费归档（`consume=true`）未读项。 |
| `pull_gemini_doc` | 传入 Google Docs 链接 / ID / 本地文件名直接导出纯文本正文，或不传参列出最近修改的前 `limit` 篇云文档与文本；若未登录 OAuth 遇到本地 `.gdoc` 快捷方式，自动解析 `doc_id` 并给出 `gemini-hub login` 指引。 |

### 7 个 CLI 子命令

| 命令 | 说明 |
| :--- | :--- |
| `gemini-hub init` | 探测同步盘、无损合并 `~/.gemini/config/mcp_config.json` 并清理 `hooks.json` 历史钩子。 |
| `gemini-hub login`（别名 `auth`） | 自动扫描 `Downloads` 下最新的 `client_secret_*.json`，浏览器授权 Google OAuth 并确保固定白板就绪。 |
| `gemini-hub doctor` | 一键输出 5 项环境体检（存储后端、白板与 OAuth、MCP 注册、历史钩子清理、系统云盘挂载），支持 `--json`。 |
| `gemini-hub skill` | 复制四端通用 `/hub` 记忆说明到剪贴板并打开 Gemini「已保存的信息」设置页（支持 `--no-open`）。 |
| `gemini-hub push [文本] [-c]` | 从命令行文本、`--file`、剪贴板（`-c`）或标准输入向 `inbox/` 投递纸条（支持 `-w` 指定工作区）。 |
| `gemini-hub recall` | 撤回 `inbox/` 中最新一条尚未被消费的纸条（支持 `--json`）。 |
| `gemini-hub mcp` | 启动零第三方 SDK 依赖的标准 JSON-RPC 2.0 `stdio` MCP 进程。 |

---

## 五、 手动 MCP 配置、Docker 容器与安全隐私

- **Official MCP Registry**：[`io.github.qwnzkkldsfai/gemini-hub`](https://registry.modelcontextprotocol.io/?q=io.github.qwnzkkldsfai%2Fgemini-hub)（`v0.2.0`，OCI 镜像 `ghcr.io/qwnzkkldsfai/gemini-hub:0.2.0`）

### 标准 `mcpServers` 配置（Antigravity / Claude Code / Cursor / Gemini Desktop）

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

### Docker 免 Python 环境启动

```bash
docker run -i --rm \
  -e GEMINI_HUB_CONFIG_DIR=/data/config \
  -e GEMINI_HUB_CACHE_DIR=/data/cache \
  -v gemini-hub-data:/data \
  ghcr.io/qwnzkkldsfai/gemini-hub:0.2.0
```

在 `mcpServers` 中直接挂载 OCI 容器：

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

### 安全与隐私边界
- **零开放端口、零常驻轮询**：仅在宿主调用 MCP 工具或手动执行 CLI 时通过 `stdio` 管道运行，不监听任何本地或外网端口。
- **最小授权范围与本地权限隔离**：配置与可选 OAuth 令牌均保存在代码仓之外的系统用户配置目录（POSIX 强制 `0700`/`0600` 权限），OAuth 仅申请 `drive.file` 与 `documents` 最小必要范围，数据 100% 存储在你自己的 Google 账号名下。

---

## 关联开源生态与进阶工具

`Gemini_Hub` 本体始终保持轻量化 MIT 开源定位（聚焦本地与 Google Drive/Docs 按需 `stdio` MCP 上下文桥接）。关联开源项目与可选进阶套件如下：

| 项目 / 通道 | 技术定位与核心能力 | 访问入口 |
| :--- | :--- | :--- |
| **[VaultGraph Core](https://github.com/qwnzkkldsfai/vaultgraph-core)** *(MIT 兄弟 MCP 服务端)* | 零 AGPL 污染静态依赖/AST 许可证审计器（`license-audit`）、本地 Graph+RRF 样本召回评测框架（`eval --golden --corpus sample`）与零第三方依赖 JSON-RPC 2.0 `stdio` MCP 服务端（`mcp-stdio`）。已在 Official MCP Registry 激活：`io.github.qwnzkkldsfai/vaultgraph-core`（`v0.1.6`，`active`）。 | [GitHub 仓库](https://github.com/qwnzkkldsfai/vaultgraph-core) |
| **[mcpguard-core](https://github.com/qwnzkkldsfai/mcpguard-core)** *(MIT 兄弟 MCP 服务端)* | 零依赖 MCP 工具投毒与密钥泄漏预检扫描器（`scan-text`、`scan-tools`）、`.mcpb` 桌面一键扩展包构建器与 stdio JSON-RPC 2.0 服务端（`mcp-stdio`）。已在 Official MCP Registry 激活：`io.github.qwnzkkldsfai/mcpguard-core`（`v0.1.5`，`active`）。 | [GitHub 仓库](https://github.com/qwnzkkldsfai/mcpguard-core) |
| **[公开实时遥测与 Pro 进阶套件](https://qwnzkkldsfai.github.io/operation-self-sustain/)** | 公开实时运行遥测看板、[19 个实测演示案例（19 Live Client Demos）](https://qwnzkkldsfai.github.io/operation-self-sustain/demos/)与可选工程进阶套件目录，涵盖 Connect-RPC 自动唤醒调度器（`--auto-wake`）、Sidecar 权限编译器、Git Worktree 分支隔离与熔断器套件，以及开箱即用的 VaultGraph 一体化套件。 | [遥测看板与 Pro 套件](https://qwnzkkldsfai.github.io/operation-self-sustain/) · [19 Live Client Demos](https://qwnzkkldsfai.github.io/operation-self-sustain/demos/) |
| **分发商店** | 即时 **$0+ 免费洁净室评测包（Free Clean-Room Eval Pack）** 试用入口，以及可选封装进阶套件（`Gemini Hub Pro Kit`、`War-Room Blueprint`、`VaultGraph Appliance / Pro` 及组合档位）。 | [$0+ 免费洁净室评测包](https://citizenjie.gumroad.com/l/vaultgraph-mcpguard-free-eval-pack) · [Ko-fi 商店](https://ko-fi.com/operation_self_sustain/shop) · [$79 Tier A 直拍](https://ko-fi.com/s/a5413ebffe) · [Gumroad](https://citizenjie.gumroad.com/) |

`VaultGraph Core` 零克隆一行 `uvx` 快速体验（自检执行 `self-check`；接入 stdio MCP 客户端可替换为 `mcp-stdio`）：

```bash
uvx --from "git+https://github.com/qwnzkkldsfai/vaultgraph-core" vaultgraph-core self-check
```

### MIT 开源核心与可选 Pro 进阶套件对比

`Gemini_Hub`、`VaultGraph Core` 与 `mcpguard-core` 仓库本体代码始终遵循 **MIT 开源协议（`$0` 免费）**。以下可选商业封装套件隶属 **[Operation Self-Sustain](https://qwnzkkldsfai.github.io/operation-self-sustain/)**，用于支持项目长期维护：

| 套件 / 档位 | 协议与定价 | 核心包含内容与署名权益 | 直达入口 / 购买通道 |
| :--- | :--- | :--- | :--- |
| **`Gemini_Hub` + 兄弟 MCP** | **MIT 开源**（`$0`） | 按需同步 Drive/Docs 四工具 stdio MCP 中枢、`VaultGraph Core`（`v0.1.6`）、`mcpguard-core`（`v0.1.5`）及 [19 个实测演示案例](https://qwnzkkldsfai.github.io/operation-self-sustain/demos/) | [MIT License](./LICENSE) · [Operation Self-Sustain](https://qwnzkkldsfai.github.io/operation-self-sustain/) |
| **$0+ 免费洁净室评测包（Free Clean-Room Eval Pack）** | **免费试用**（`$0+`） | 开箱即用的洁净室评测包，用于本地验证 `VaultGraph` + `mcpguard` 检测基线 | [Gumroad ($0+)](https://citizenjie.gumroad.com/l/vaultgraph-mcpguard-free-eval-pack) |
| **Gemini Hub Pro Kit v1.0** | **可选 Pro 套件**（早鸟 `$29` · 原价 `$39`） | 离线 `.whl` 安装包 + 本地 24/7 Git Worktree 分支隔离、熔断器与 Connect-RPC 自动唤醒（`--auto-wake`）编排套件 | [Ko-fi](https://ko-fi.com/s/02f5e3bf94) · [Gumroad](https://citizenjie.gumroad.com/l/kbqhtf) |
| **All-Access Survivor Pass v1.0** | **可选全家桶**（`$49`） | 打包包含 **Gemini Hub Pro Kit v1.0** + **Autonomous AI Engineering Blueprint / AI War-Room Blueprint** + **Cloud GPU & Drive Studio Pro v1.0** + **Genesis Survivors Wall** 致谢署名 | [Ko-fi](https://ko-fi.com/s/3fe7714d7c) · [Gumroad](https://citizenjie.gumroad.com/l/tyaap) |

---

## 开源协议

本项目基于 [MIT License](./LICENSE) 开源，欢迎参阅 [CONTRIBUTING.md](./CONTRIBUTING.md) 参与贡献与本地测试。

---

需要面向团队工程环境的 **Custom MCP Integration（定制 MCP 集成）**、Google Drive 工作流对接或专属自动化？
可先体验 [$0+ 免费洁净室评测包](https://citizenjie.gumroad.com/l/vaultgraph-mcpguard-free-eval-pack)，前往 [Ko-fi 商店](https://ko-fi.com/operation_self_sustain/shop) 或 [Gumroad](https://citizenjie.gumroad.com/) 获取现成套件，通过 [Ko-fi](https://ko-fi.com/operation_self_sustain) 支持项目持续维护，或前往 [Ko-fi Commissions](https://ko-fi.com/operation_self_sustain/commissions) 提交可选定制集成需求。
