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

**Gemini 网页版（`gemini.google.com`）**、**Gemini Desktop 桌面端**、**手机端 Gemini App** 与 **Chrome 浏览器侧边栏**本身共享同一个 Google 账号的云端生态（Google Drive / Google Docs / Google Tasks / 已保存的信息），唯独与本地 **Antigravity** 代码会话隔着一堵墙。

`Gemini_Hub v0.2.0` 做了一次彻底减法——砍掉旧版所有常驻后台轮询进程、生命周期自动钩子、全局快捷键拦截与未打包浏览器插件，收敛为一个**平时 0% CPU、仅在对话点名时按需读写的标准 8 工具 `stdio` MCP**：

| 维度 | 手动复制粘贴 | 每轮新建临时云文档 | **⚡ Gemini_Hub `v0.2.0`（纯 MCP）** |
| :--- | :--- | :--- | :--- |
| **Antigravity → Gemini 四端** | 反复切窗粘贴，打断思路 | **卡在 1～3 分钟新文档搜索索引延迟** | **完全免手动发送：每轮结束无窗静默同步云盘，在 Gemini 直接说「读一下 XXX 会话」即刻读最新** |
| **Gemini 四端 → Antigravity** | 纯手动搬运 | 单向只读，无法回传 | **完全免手动发送：在 Antigravity 直接说「读一下 Gemini 里的 XXX / 最新会话」，自动去同账号浏览器直抓** |
| **平时后台占用与打扰** | 无 | 无 | **0% 常驻 CPU、零监听端口、零弹窗闪烁（`pythonw` 内核级无窗）、零云盘垃圾文件** |
| **Google 账号接入成本** | 无 | 每次手动整理目录 | **同机剪贴板与桌面云盘零登录秒通；开启跨端一句话投递仅需一次 `login`** |

### 工作流全景图

```mermaid
flowchart LR
    subgraph AG["Antigravity (按需 Stdio MCP · 零后台)"]
        T1["save_handoff / sync_session (发送进展或指定会话)"]
        T2["get_now_context / read_session (按名称或 ID 读最新会话)"]
        T3["list_inbox / list_sessions (收件箱清理 & 列出会话清单)"]
        T4["pull_clipboard (同机点复制 1 秒直读剪贴板)"]
        T5["pull_gemini_doc (超长万字云文档导出直拉)"]
    end

    subgraph Cloud["同一 Google 账号云端中枢"]
        NowDoc["⚡ 刚刚 (Now) 白板 & 💬 指定会话固定文档"]
        TasksBox["Google Tasks 隐形邮筒 (Hub + 会话名 · 阅后自动清理)"]
        Exported["Gemini「导出到 Google 文档」/ 云盘 inbox"]
    end

    subgraph Gemini4["共用同一 Google 账号的 Gemini 四端"]
        GWeb["Gemini 网页版"]
        GDesk["Gemini Desktop"]
        GMob["手机端 Gemini App"]
        GSide["Chrome 浏览器侧边栏"]
    end

    T1 -->|"原地滚动更新最近 3 条"| NowDoc
    NowDoc -->|"换电脑说「从 Gemini Hub 接收」"| T2
    NowDoc -->|"说「从 Gemini Hub 接收」"| GWeb
    NowDoc -->|"说「从 Gemini Hub 接收」"| GDesk
    NowDoc -->|"说「从 Gemini Hub 接收」"| GMob
    NowDoc -->|"说「从 Gemini Hub 接收」"| GSide

    GWeb -->|"说「发送到 Gemini Hub」"| TasksBox
    GMob -->|"语音/打字「发送到 Gemini Hub」"| TasksBox
    GDesk -->|"说「发送到 Gemini Hub」或点复制"| TasksBox
    GSide -->|"点原生「复制」图标"| T4
    GWeb -->|"万字长文「导出到文档」"| Exported

    TasksBox -->|"拉回全文、本地留底并自动删临时任务"| T3
    Exported -->|"直拉纯文本正文"| T5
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
3. **启用无窗自动同步与免发送直读技能**：自动清理历史旧钩子，挂载纯 `pythonw` 内核级无窗 `Stop` 同步与全局 `gemini-hub` 直读技能，并立即将本机近期活跃会话铺底写入 `GeminiHub/sessions/`。

### 双通道对照：我需要运行 `gemini-hub login` 吗？

| 你的使用场景 | 是否需要 `gemini-hub login` | 说明 |
| :--- | :---: | :--- |
| 同台电脑点「复制」用 `pull_clipboard` 直读 + 桌面同步盘 `.md` 白板同步 | **不需要（零登录即通）** | 直接复用本机剪贴板与桌面同步盘已登录的 Google 账号同步 `GeminiHub/⚡ 刚刚 (Gemini Hub Now).md`。 |
| 在手机 / 网页 / Desktop 对 Gemini 说一句 **「发送到 Gemini Hub」** 零点击回传 + 直拉「导出到 Google 文档」正文 | **推荐运行一次** | 启用 Google Cloud 中的 **Google Tasks API**、**Drive API** 与 **Docs API** 后运行一次 `gemini-hub login`，即可打通 Google Tasks 隐形邮筒与原生 `.gdoc` 正文直拉。 |
| Linux / 无桌面同步盘电脑，或多台无盘设备纯云端互通 | **需要运行一次** | 全程通过 Google Drive / Docs / Tasks API 按需读写同一账号云端数据。 |

> **一次性双向口令绑定（强烈推荐）**：
> 1. **绑定四端对称口令「发送到 Gemini Hub / 从 Gemini Hub 接收」（支持按会话名称或 ID 互读）**：在本地终端运行 `gemini-hub skill`，会自动将下方过审记忆文本复制到剪贴板并打开 [Gemini 已保存的信息](https://gemini.google.com/saved-info)（手机端也可直接复制下方纯文本粘入保存一次）：
>    ```text
>    我在云端硬盘的 GeminiHub 文件夹中保存着名为 Gemini Hub Now 的开发进度笔记以及各独立会话记录。当我说从 Gemini Hub 接收（或带会话名称、会话编号接收）时，指的是在 GeminiHub 文件夹中读取对应名称或编号的最新会话记录（未指定时读取 Gemini Hub Now）并接着聊；当我说发送到 Gemini Hub 时，我习惯在 Google Tasks 中新建一条标题为 Hub 加当前会话名称的待办，并把最新对话结论与要点记在待办详情里。
>    ```
> 2. **完成 Google OAuth 授权（免费 `$0`）**：在 Google Cloud Console 启用 **Google Drive API**、**Google Docs API** 与 **Google Tasks API**，创建类型为 **桌面应用（Desktop app）** 的 OAuth 凭据并下载 JSON 到系统 `Downloads` 文件夹，在本地终端运行 `gemini-hub login` 即可自动识别并弹窗完成授权。

---

## 三、 日常最简用法：免掉「先去对面点发送」，人在哪边就直接读！

配置完成后，**你再也不需要先跑去 A 端说「发送」、再去 B 端说「接收」**——人在哪边，直接开口点名要读哪个会话即可：

| 你当前在哪边 | 你只需直接说这一句 | 背后自动发生什么（全程零手动发送） |
| :--- | :--- | :--- |
| **人在 Gemini 四端**<br>*(网页 / 手机 / Desktop / 侧边栏)* | **「读一下刚聊的最新进展」**<br>或 **「读一下 `教材表格规整` 会话」** | Antigravity 每轮回答结束时已通过无窗 `pythonw`（`<25ms`）静默把最新对话同步进云盘 `GeminiHub/⚡ 刚刚 (Gemini Hub Now)` 与 `sessions/💬 <会话名> [<短ID>]`，Gemini 直接在云盘读到最新一轮！ |
| **人在 Antigravity** | **「读一下 Gemini 最新会话」**<br>或 **「读一下 Gemini 里的 `XXX` 会话」** | 连手机 Gemini 刚聊完的对话也会自动出现在同账号 `gemini.google.com/app` 顶部——若本地未缓存，Antigravity 自动唤起内置 `browser` 子代理去已登录浏览器打开对应对话抓回最新原文并缓存！ |
| **人在 Antigravity A 窗口**<br>*(想看本机 B 窗口)* | **「读一下 `法考OCR`（或 `b200437b`）会话」** | `read_session` 直接从本机只读会话库 10 毫秒提取最新真实对话轮次，无需切窗口。 |

*(注：若在无浏览器的纯命令行环境下，也依然完全兼容主动口令 **「发送到 Gemini Hub」** / **「从 Gemini Hub 接收」** 以及同机点复制调 `pull_clipboard`。)*

### 指定会话名称或 ID 双向互读（多任务并行不串台）

- **查两边有哪些最新会话**：在 Antigravity 说 *「列出最近会话」*（或终端 `gemini-hub session list`），一键列出本机 Antigravity 与 Gemini 四端的最新会话名称、8 位短 ID、所属工程与更新时间。
- **让 Gemini 四端读 Antigravity 的指定会话**：甚至不用切回旧窗口，在任意 Antigravity 会话里直接说 *「把会话 `法考OCR`（或短 ID `b200437b`，或最新会话）发送到 Gemini Hub」* → 自动只读提取该会话最近真实对话轮次，原地写入固定云文档 `💬 <会话标题> [<短ID>]`；切到手机或网页 Gemini 说 *「从 Gemini Hub 接收会话 `法考OCR`（或 `b200437b`）」* 即可无缝续聊。
- **让 Antigravity 读 Gemini 四端（或另一窗口 / 另一台电脑）的指定会话**：在 Gemini 聊完说 *「发送到 Gemini Hub」*（自动带上当前会话名）或点「导出到 Google 文档」；回到 Antigravity 直接说 *「从 Gemini Hub 接收会话 `民诉管辖`」* → `read_session` 只精准拉取并清理该名称/ID 对应的待办（保留其他会话待办不动），并永久沉淀在 `sessions/` 中支持随时复读最新一版。

### 三种回传通道按场景随手选

- **入口 A — 全四端纯靠说话（网页版 / 手机语音 / Desktop 零点击首选）**：
  1. 在手机 Gemini App（哪怕走路纯语音）、网页版或 Desktop 里说：**「发送到 Gemini Hub」**；
  2. 回到 Antigravity 只说：**「从 Gemini Hub 接收」**（**严格只处理 `Hub` 前缀或 `Gemini Hub` 专用列表待办，绝不触碰你自己的日常待办事项，云盘也不留零散垃圾文件**）。
- **入口 B — 同台电脑 1 秒直达：点一下原生「复制」图标（Chrome 侧边栏 / Desktop / 网页版同屏最快）**：
  1. 在右侧 **Chrome 浏览器侧边栏**（或同机的网页版 / Desktop）点一下回复底部的原生 **📋 复制** 图标；
  2. 切回左侧 Antigravity 直接说：*「按我刚复制的方案改」* → 自动调用 `pull_clipboard` 直接读取本机剪贴板全文，**零终端命令、零中间文件**。
- **入口 C — 万字超长报告兜底：原生「导出到 Google 文档」→ `pull_gemini_doc`**：
  遇到上万字的完整调研报告，点 Gemini 底部的 **导出到 Google 文档**，回到 Antigravity 说 *「拉一下我刚在 Gemini 导出的那篇云文档」* 即可直导纯文本正文。

---

## 四、 MCP 工具与 CLI 命令速查

### 8 个 MCP 工具（`gemini-hub mcp`）

| 工具名 | 作用与触发行为 |
| :--- | :--- |
| `save_handoff` | 响应 **「发送到 Gemini Hub」**：`target="whiteboard"` 原地更新固定 `Now` 白板与项目留底；`target="inbox"` 向收件箱投递纸条。存在 `token.json` 时当场直推云端。 |
| `get_now_context` | 读取最新 `Now`（或指定 `workspace`）滚动白板摘要及云文档直达链接；本地缓存为空或跨电脑说 **「从 Gemini Hub 接收」** 且收件箱为空时自动按需拉取云端白板。 |
| `list_inbox` | 响应 **「从 Gemini Hub 接收」**：按需拉取 Google Tasks 中的 `Hub` / `[Hub]` 隐形邮筒（支持 `Hub 1/2` 分片还原，自动同步进 `sessions/` 会话库并删云端临时任务，绝不动个人日常待办）及云盘 `.md`/`.txt` 收件箱。 |
| `list_sessions` | 一键列出本机 Antigravity 与 Gemini 四端（Google Tasks 会话、`sessions/` 会话库、导出云文档）的最新会话名称、8 位短 ID、来源与更新时间。 |
| `sync_session` | 按**会话名称、短 ID / UUID 或 `latest`** 只读提取本机 Antigravity 真实最新对话轮次，原地发布到 `GeminiHub/sessions/💬 <标题> [<短ID>]` 固定云文档与本地 `.md`（可选同步刷新 `Now` 白板）。 |
| `read_session` | 按**会话名称、短 ID / UUID、Google Docs 链接或 `latest`** 跨 Gemini（Google Tasks、已同步会话库、导出云文档）与本机 Antigravity 精准读取对应会话的最新内容。 |
| `pull_clipboard` | 直接读取本机系统剪贴板文本（同机在侧边栏 / 网页版 / Desktop 点一下「复制」即可直读，可选 `save_to_inbox=true` 顺手入箱）。 |
| `pull_gemini_doc` | 传入 Google Docs 链接 / ID / 本地文件名直接导出纯文本正文，或不传参列出最近修改的前 `limit` 篇云文档与文本；安全解析 `.gdoc` 快捷方式。 |

### 8 个 CLI 子命令

| 命令 | 说明 |
| :--- | :--- |
| `gemini-hub init` | 探测同步盘、无损合并 `~/.gemini/config/mcp_config.json` 并清理 `hooks.json` 历史钩子。 |
| `gemini-hub login`（别名 `auth`） | 自动扫描 `Downloads` 下最新的 `client_secret_*.json`，浏览器授权 Google Drive / Docs / Tasks OAuth 并确保固定白板就绪。 |
| `gemini-hub doctor` | 一键输出 5 项环境体检（存储后端、白板与 Drive/Docs/Tasks OAuth、MCP 注册、历史钩子清理、系统云盘挂载），支持 `--json`。 |
| `gemini-hub skill` | 复制四端通用「发送到 Gemini Hub / 从 Gemini Hub 接收」（含按会话名/ID 互读）记忆说明到剪贴板并打开 Gemini 设置页（支持 `--no-open`）。 |
| `gemini-hub session [list\|sync\|read] [名称或ID]` | 在命令行列出两边最新会话、按名称或短 ID 推送本机会话上云、或按名称/ID 读取任意一边最新会话（支持 `--json`）。 |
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
- **最小授权范围与本地权限隔离**：配置与可选 OAuth 令牌均保存在代码仓之外的系统用户配置目录（POSIX 强制 `0700`/`0600` 权限），OAuth 仅申请 `drive.file`、`documents` 与 `tasks` 最小必要范围，数据 100% 存储在你自己的 Google 账号名下。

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
| **`Gemini_Hub` + 兄弟 MCP** | **MIT 开源**（`$0`） | 按需同步 Drive/Docs/Tasks 八工具 stdio MCP 中枢、`VaultGraph Core`（`v0.1.6`）、`mcpguard-core`（`v0.1.5`）及 [19 个实测演示案例](https://qwnzkkldsfai.github.io/operation-self-sustain/demos/) | [MIT License](./LICENSE) · [Operation Self-Sustain](https://qwnzkkldsfai.github.io/operation-self-sustain/) |
| **$0+ 免费洁净室评测包（Free Clean-Room Eval Pack）** | **免费试用**（`$0+`） | 开箱即用的洁净室评测包，用于本地验证 `VaultGraph` + `mcpguard` 检测基线 | [Gumroad ($0+)](https://citizenjie.gumroad.com/l/vaultgraph-mcpguard-free-eval-pack) |
| **Gemini Hub Pro Kit v1.0** | **可选 Pro 套件**（早鸟 `$29` · 原价 `$39`） | 离线 `.whl` 安装包 + 本地 24/7 Git Worktree 分支隔离、熔断器与 Connect-RPC 自动唤醒（`--auto-wake`）编排套件 | [Ko-fi](https://ko-fi.com/s/02f5e3bf94) · [Gumroad](https://citizenjie.gumroad.com/l/kbqhtf) |
| **All-Access Survivor Pass v1.0** | **可选全家桶**（`$49`） | 打包包含 **Gemini Hub Pro Kit v1.0** + **Autonomous AI Engineering Blueprint / AI War-Room Blueprint** + **Cloud GPU & Drive Studio Pro v1.0** + **Genesis Survivors Wall** 致谢署名 | [Ko-fi](https://ko-fi.com/s/3fe7714d7c) · [Gumroad](https://citizenjie.gumroad.com/l/tyaap) |

---

## 开源协议

本项目基于 [MIT License](./LICENSE) 开源，欢迎参阅 [CONTRIBUTING.md](./CONTRIBUTING.md) 参与贡献与本地测试。

---

需要面向团队工程环境的 **Custom MCP Integration（定制 MCP 集成）**、Google Drive 工作流对接或专属自动化？
可先体验 [$0+ 免费洁净室评测包](https://citizenjie.gumroad.com/l/vaultgraph-mcpguard-free-eval-pack)，前往 [Ko-fi 商店](https://ko-fi.com/operation_self_sustain/shop) 或 [Gumroad](https://citizenjie.gumroad.com/) 获取现成套件，通过 [Ko-fi](https://ko-fi.com/operation_self_sustain) 支持项目持续维护，或前往 [Ko-fi Commissions](https://ko-fi.com/operation_self_sustain/commissions) 提交可选定制集成需求。
