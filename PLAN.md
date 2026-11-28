# Gemini_Hub 开源跨平台完整实施计划（自包含执行版）

- **目标仓库**：https://github.com/qwnzkkldsfai/Gemini_Hub
- **支持平台**：Windows 10/11、macOS 14+、Linux（X11 & Wayland，Ubuntu / Fedora / Arch 等）
- **开源协议**：MIT License（中英双语文档，支持 `uv tool install` / `pipx` 一键安装）

> [!TIP]
> **主力 PC 新会话启动方式**：将本文件下载并保存到本地仓库根目录命名为 `PLAN.md`，在主力 PC 的 Antigravity 打开该仓库目录，直接复制下方指令发起 `/goal`：
> ```text
> /goal 请严格按照仓库根目录下的 PLAN.md 完整开发并交付开源项目 Gemini_Hub（https://github.com/qwnzkkldsfai/Gemini_Hub）。要求按阶段完成全部跨平台（Windows/macOS/Linux）代码实现、Chrome Manifest V3 扩展、中英双语文档、GitHub Actions 三端 CI 配置以及 pytest 全量自动化测试，确保所有验收标准 100% 通过。
> ```

---

## 一、 项目背景与核心设计原理（供新会话 Agent 对齐上下文）

### 1. 要解决的核心痛点
用户日常在 **Antigravity（多台 PC 本地 IDE/App/CLI）**、**Gemini Desktop（桌面客户端）** 与 **Gemini 浏览器边栏（`Gemini in Chrome` / `gemini.google.com`）** 之间频繁切换：
- Gemini Desktop、网页版与 Chrome 原生边栏同属账号云端历史，本身互通；但它们与 **Antigravity 的工程会话上下文**完全隔离。
- Gemini 自带的 `@Google Drive` / `@Google Docs` 扩展是**只读（Read-Only）**的，无法通过自然语言原地修改已有云盘文件。
- 如果每次从 Antigravity 向 Google Drive **新建临时 Google Doc**，会撞上 Google Drive 搜索索引 **1～3 分钟的“新文件隐身延迟”**，且会产生大量重名文件导致 Gemini 抓错上下文、无法绑定固定 File ID 的 Gemini `/skill`。

### 2. 核心架构巧思：「固定白板原地擦写 + 临时纸条收件箱 + 双存储后端」

```mermaid
flowchart LR
    subgraph AG["Antigravity (Windows / macOS / Linux)"]
        AG_In["SessionStart / PreInvocation Hook (<50ms)"]
        AG_Out["Stop Hook (无窗口异步后台进程)"]
    end

    subgraph Hub["Google Drive 共享中枢 (本地同步盘 或 纯 Drive API 缓存)"]
        Inbox["inbox/*.md (临时小纸条收件箱)"]
        NowDoc["⚡ 刚刚 / Now (固定 File ID 的 Google Doc)"]
        ProjDoc["📁 项目档案 (按工程目录名自动维护 Doc)"]
        Archive["archive/ (全量会话日志与已读纸条)"]
        Reg["state/registry.json (多机共享 Doc ID 映射)"]
    end

    subgraph Gem["Gemini 家族"]
        GDesk["Gemini Desktop (全局热键 / 系统快捷键)"]
        GChrome["Chrome 边栏与网页版 (MV3 伴侣扩展)"]
    end

    AG_Out -->|"1. 提炼增量摘要并原地擦写"| NowDoc
    AG_Out -->|"2. 按工程目录自动留底"| ProjDoc
    AG_Out -->|"3. 原始会话落盘"| Archive
    NowDoc -->|"@Google Docs 或绑定 /now 秒读"| GDesk
    NowDoc -->|"@Google Docs 或绑定 /now 秒读"| GChrome
    GDesk -->|"捕获剪贴板一键投递"| Inbox
    GChrome -->|"提取 AI 回复 + 当前网页 URL"| Inbox
    Inbox -->|"毫秒级注入上下文后移入 archive"| AG_In
```

1. **Antigravity $\rightarrow$ Gemini（固定壳子、原地擦写）**：
   - 在 Google Drive 中首次创建一篇**固定 File ID** 的原生 Google Doc（中文模式默认标题 `⚡ 刚刚 (Gemini Hub Now)`，英文模式 `⚡ Gemini Hub - Now`），ID 记入共享的 `state/registry.json`。
   - 每次 Antigravity `Stop` Hook 触发，后台通过 Google Docs API `documents.batchUpdate` **原地重写该文档内容**（置顶最新一条交接摘要，折叠保留前 2 条历史记录，兼顾随时临时跨项目跳跃）。因为 File ID 永不改变，彻底绕开新建文档索引延迟，且用户可在 Gemini 中创建 `/now` Skill 永久绑定该文档。
   - 同时按当前工程目录名自动维护 `📁 <WorkspaceName>` 文档作为长线归档。
2. **Gemini $\rightarrow$ Antigravity（临时生成 `.md` 小纸条）**：
   - 从 Chrome 伴侣扩展或桌面热键投递内容时，在 `inbox/` 生成带时间戳的临时 `.md` 文件（写 `.tmp` 后原子重命名，防同步撕裂）。
   - Antigravity 的 `SessionStart` / `PreInvocation` Hook 仅用 Python 标准库扫描本地 `inbox/*.md`（耗时 `< 50ms`），注入上下文后立即移入 `archive/inbox/`。
3. **跨平台双存储后端（解决 Linux 无官方 Google Drive 客户端痛点）**：
   - **`LocalSyncBackend`（首选，零延迟）**：自动探测 Windows（DriveFS `G:\My Drive` 等）、macOS（`~/Library/CloudStorage/GoogleDrive-*`）、Linux（`rclone` 挂载目录、`gvfs`、`insync` 或自定义同步目录）。
   - **`PureAPIBackend`（免装客户端兜底，对 Linux 开源用户极友好）**：即使未安装任何同步盘客户端，`daemon` 也在后台通过 Google Drive API `changes.list` 增量同步远端 `GeminiHub/inbox/` 到本地缓存目录 `~/.cache/gemini-hub/mirror/`，保证 Hook 依然毫秒级纯本地读取！

---

## 二、 跨平台（Windows / macOS / Linux）关键工程规范

作为面向全球开发者的开源项目，必须逐一解决以下跨平台兼容性陷阱：

| 维度 | Windows 10/11 | macOS 14+ | Linux (X11 & Wayland) |
| :--- | :--- | :--- | :--- |
| **配置与凭据目录** | `%APPDATA%\gemini-hub` | `~/Library/Application Support/gemini-hub` | `~/.config/gemini-hub`（权限 `0600`） |
| **本地缓存与日志** | `%LOCALAPPDATA%\gemini-hub\Cache` | `~/Library/Caches/gemini-hub` | `~/.cache/gemini-hub` |
| **Stop Hook 后台派生** | `subprocess.Popen(..., creationflags=CREATE_NO_WINDOW \| DETACHED_PROCESS)`，**严禁弹出黑色 CMD 闪窗** | `subprocess.Popen(..., start_new_session=True)`，重定向 `stdin/stdout/stderr` 至 `DEVNULL` | 同 macOS，避免产生僵尸进程或阻塞 Hook 管道关闭 |
| **剪贴板读取** | `pyperclip` + PowerShell `Get-Clipboard` 兜底 | `pbpaste` 原生命令优先 | 自动按序探测 Wayland (`wl-paste`) $\rightarrow$ X11 (`xclip` / `xsel`) $\rightarrow$ `pyperclip` |
| **桌面轻量通知** | PowerShell 原生 Toast / `winotify`（无重型 GUI 依赖） | `osascript -e 'display notification ...'` | `notify-send`（不存在时静默降级） |
| **全局热键与容错** | `pynput` 全局监听 | `pynput`（未授予辅助功能权限时捕获异常并给出清晰引导，**绝不崩溃退出**） | X11 下启用 `pynput`；检测到 `WAYLAND_DISPLAY` 时自动提示绑定系统快捷键到 `gemini-hub push --clipboard`（同时 Chrome 扩展内置快捷键在 Wayland 下原生可用） |
| **开机自启服务** (`service install`) | Windows 计划任务或 Startup 目录无窗口启动（使用 `pythonw.exe`） | `~/Library/LaunchAgents/io.github.qwnzkkldsfai.gemini-hub.plist` | `~/.config/systemd/user/gemini-hub.service` |
| **文件路径与原子操作** | 全程使用 `pathlib.Path`；`os.replace` 遇到同步盘文件占用锁时内置指数退避重试（最多 5 次） | 全程 `pathlib.Path`，处理路径空格转义 | 全程 `pathlib.Path`，遵守 XDG Base Directory 规范 |

---

## 三、 Antigravity Lifecycle Hooks 精确协议契约（内置参考）

新会话实现 `src/gemini_hub/hooks.py` 与 `install-hooks` 时，必须严格遵循以下 Antigravity 官方契约：

1. **配置文件路径**：`~/.gemini/config/hooks.json`（Windows 下为 `%USERPROFILE%\.gemini\config\hooks.json`）。安装时必须读取并合并现有 JSON，保留用户的其他 Hook。
2. **推荐注册结构**：
   ```json
   {
     "gemini-hub-sync": {
       "enabled": true,
       "SessionStart": [
         { "type": "command", "command": "\"<abs_path_to_executable>\" hook session-start", "timeout": 10 }
       ],
       "PreInvocation": [
         { "type": "command", "command": "\"<abs_path_to_executable>\" hook pre-invocation", "timeout": 10 }
       ],
       "Stop": [
         { "type": "command", "command": "\"<abs_path_to_executable>\" hook stop", "timeout": 15 }
       ]
     }
   }
   ```
3. **Stdin 公共字段（驼峰命名）**：
   `conversationId` (string), `workspacePaths` (array of strings), `transcriptPath` (string), `artifactDirectoryPath` (string), `modelName` (string), `lastUserInput` (string)。
   - `Stop` 额外包含：`fullyIdle` (boolean), `terminationReason` (string), `executionNum` (int)。
4. **Stdout 返回契约**：
   - `SessionStart` / `PreInvocation`：
     - 有未读收件箱纸条时返回：
       ```json
       {
         "injectSteps": [
           {
             "systemMessage": {
               "systemMessage": "[Gemini Hub Context Handoff]\n...",
               "metadata": { "source": "gemini-hub" }
             }
           }
         ]
       }
       ```
     - **重要**：无新纸条时必须返回 `{"injectSteps": []}`（严禁每轮重复注入相同内容污染上下文窗口）。
   - `Stop`：
     - 仅当 `fullyIdle == true` 时在后台异步触发同步；无论是否触发，主进程立即向 stdout 输出：`{"decision": "allow"}`（注：任何非 `"continue"` 的 `decision` 值均允许 Antigravity 正常结束本轮）。

---

## 四、 仓库目录结构（`Gemini_Hub`）

```text
Gemini_Hub/
├── .github/
│   └── workflows/
│       └── ci.yml                     # Ubuntu + macOS + Windows 三端矩阵测试与 Ruff 检查
├── .gitignore                         # 严格排除 credentials.json / token.json / .env / 缓存
├── LICENSE                            # MIT License
├── pyproject.toml                     # Hatchling/Setuptools 构建，暴露 `gemini-hub` CLI 入口
├── README.md                          # 英文主文档（面向全球 GitHub 用户，含架构图与动图占位）
├── README.zh-CN.md                    # 简体中文完整文档（顶部双语互跳徽章）
├── CONTRIBUTING.md                    # 贡献指南与本地开发说明
├── src/gemini_hub/
│   ├── __init__.py
│   ├── i18n.py                        # 内置 en / zh-CN 模板文案（文档标题、注入提示词、CLI 提示）
│   ├── config.py                      # 跨平台路径解析（platformdirs）与 TOML/JSON 配置管理
│   ├── platform/                      # 操作系统适配层
│   │   ├── __init__.py                # 自动路由 Windows / macOS / Linux 实现
│   │   ├── base.py                    # 抽象基类：剪贴板、通知、后台进程派生、自启服务、同步盘探测
│   │   ├── windows.py
│   │   ├── macos.py
│   │   └── linux.py
│   ├── storage/                       # 双模存储层
│   │   ├── __init__.py
│   │   ├── local_sync.py              # 本地挂载同步盘读写（含 Windows 文件锁重试与原子替换）
│   │   ├── drive_api_sync.py          # 纯 Google Drive API 增量镜像模式（免安装桌面同步客户端）
│   │   └── registry.py                # 多机共享 registry.json 读写与 Doc ID 映射
│   ├── summarizer.py                  # transcript.jsonl 增量字节游标解析 + Gemini Flash API 提炼 + 离线规则提取器
│   ├── gdocs_writer.py                # Google Drive v3 / Docs v1 OAuth 与固定 ID 文档原地擦写（最近 3 条滚动窗口）
│   ├── hooks.py                       # 极速轻量化 Hook 入口（重要：延迟导入重型模块，保证读路径 <50ms）
│   ├── daemon.py                      # 127.0.0.1:18765 HTTP API + 容错热键监听 + 纯 API 模式定时轮询
│   ├── mcp_server.py                  # 标准 MCP Server 模式（stdio），支持 `save_handoff` / `get_now_context` / `list_inbox`
│   └── cli.py                         # CLI：init / auth / doctor / push / recall / sync-now / daemon / service / install-hooks / mcp
├── extension/                         # Chrome / Edge / Brave 伴侣扩展（Manifest V3）
│   ├── manifest.json                  # 内置跨平台快捷键 Alt+Shift+S，最小化权限声明
│   ├── background.js                  # Service Worker：快捷键与右键菜单投递至 127.0.0.1:18765
│   ├── content_gemini.js              # 在 gemini.google.com 回复操作栏注入「⚡ Send to Hub」按钮（自适应深浅色主题與中英文）
│   ├── popup.html                     # 精致轻量弹窗：显示守护进程连接状态、一键附带当前标签页 URL+选中文本+备注投递、一键 Recall
│   ├── popup.css
│   └── popup.js
└── tests/
    ├── conftest.py
    ├── test_platform_adapters.py      # 三大系统命令拼装、路径转义与无窗口标志单元测试
    ├── test_storage_and_locking.py    # 原子写入、多机 registry 复用、Windows 文件锁重试测试
    ├── test_summarizer.py             # transcript.jsonl 增量游标与双模摘要（Mock LLM + 离线降级）测试
    ├── test_gdocs_writer_mock.py      # Google Docs batchUpdate 请求序列与滚动窗口结构测试
    ├── test_hooks_contract.py         # Stdin/Stdout 协议合规性、空队列幂等性、耗时基准（<100ms）测试
    ├── test_daemon_and_mcp.py         # 本地 HTTP API 鉴权、CORS、投递与撤回接口测试
    └── test_extension_manifest.py     # 校验 Manifest V3 字段合法性与 JS 语法检查（若有 node 则 `node --check`）
```

---

## 五、 分阶段开发路线图（供 `/goal` 逐步执行与自检）

### Phase 1：工程初始化与跨平台基础设施（`config` + `i18n` + `platform/`）
- 初始化 `pyproject.toml`（依赖精简克制：`platformdirs`、`google-api-python-client`、`google-auth-oauthlib`、`pyperclip`，可选依赖 `[hotkey]` 含 `pynput`、`[llm]` 含 `google-genai`、`[mcp]` 含 `mcp`，核心功能在最小依赖下亦可运行）。
- 实现 `platform/` 三系统适配器：自动探测 Google Drive 挂载目录（Windows 各盘符 `My Drive`/`我的云端硬盘`、macOS `CloudStorage`、Linux `rclone`/`gvfs`）、剪贴板、系统通知、无黑框进程派生与开机自启服务生成。
- 编写 `test_platform_adapters.py` 并在当前系统跑通。

### Phase 2：双模存储层与多机注册表（`storage/`）
- 实现 `inbox/` 的 Markdown Frontmatter 标准格式（记录 `created_at`、`source_device`、`source_surface`、`source_url`、`workspace_hint`）。
- 实现 `LocalSyncBackend`（原子写入 + 文件占用重试）与 `PureAPIBackend`（基于 Drive API 同步远端 `GeminiHub` 目录到本地镜像缓存）。
- 实现 `registry.json` 管理，确保多台 PC 共享同一个 `now_doc_id` 和各项目的 `doc_id`。
- 编写并通过 `test_storage_and_locking.py`。

### Phase 3：增量摘要器与 Google Docs 原地擦写引擎（`summarizer` + `gdocs_writer`）
- 实现对 Antigravity `transcript.jsonl` 的容错增量读取（记录 `conversationId -> byte_offset`，优雅跳过截断行或超大二进制输出）。
- 实现智能提炼（支持 `GEMINI_API_KEY` 调用 Gemini Flash 模型）与零 API 成本的确定性规则提炼双引擎，自动过滤无关噪音，生成结构清晰的交接摘要。
- 实现 Google Docs API `batchUpdate` 原地擦写器：支持保留最近 `N`（默认 3）条动态滚动窗口，自动格式化标题、时间戳、来源设备名、改动文件列表与待讨论焦点。
- 编写并通过 `test_summarizer.py` 与 `test_gdocs_writer_mock.py`。

### Phase 4：极速 Hooks 桥接器与 CLI 工具链（`hooks` + `cli`）
- 实现 `hooks.py`：**严禁在模块顶层导入 `googleapiclient` 等重型包**，确保 `session-start` 和 `pre-invocation` 纯标准库启动耗时 `< 50ms`。
- 实现交互式向导 `gemini-hub init`（引导语言选择、存储模式探测、OAuth 授权指引、Hooks 自动注册、守护进程自启配置，并在最后打印出该用户专属 `⚡ 刚刚 (Now)` 文档的直达 URL，教用户 10 秒绑定到 Gemini `/now` Skill）。
- 实现 `gemini-hub doctor` 一键体检命令（逐项检查同步盘/API 连通性、OAuth 令牌、Hooks 配置、守护进程端口、剪贴板工具可用性）。
- 编写并通过 `test_hooks_contract.py`。

### Phase 5：本地守护服务、MCP Server 与 Chrome 伴侣扩展（`daemon` + `mcp_server` + `extension/`）
- 实现 `daemon.py`（使用 Python 标准库 `ThreadingHTTPServer` 监听 `127.0.0.1:18765`，零额外 Web 框架膨胀），支持扩展握手机制、`POST /api/v1/inbox`、`POST /api/v1/recall`、`GET /api/v1/health`。
- 实现 `mcp_server.py`，让支持自定义 MCP 的 Gemini Desktop 或其他 Agent（Claude Code / Cursor 等）也能直接接入 `Gemini_Hub`。
- 开发 `extension/` Chrome Manifest V3 扩展：精致现代的 Popup UI（支持深色模式）、一键抓取当前页面上下文 + 剪贴板投递，以及 `gemini.google.com` 回复底部的原生感「⚡ Hub」投递按钮（使用稳健的 DOM 选择器 + 回退机制，页面改版也不报错）。
- 编写并通过 `test_daemon_and_mcp.py` 与 `test_extension_manifest.py`。

### Phase 6：开源打磨、双语文档与 GitHub Actions CI
- 编写 `.github/workflows/ci.yml`：配置 `os: [ubuntu-latest, macos-latest, windows-latest]` 矩阵运行 `ruff check` 与 `pytest`。
- 编写高质量开源级 `README.md`（英文）与 `README.zh-CN.md`（中文），包含：
  - 痛点对比与原理图解
  - 3 分钟快速上手（Windows / macOS / Linux 分平台指引，含 Linux 无客户端 API 模式与 Wayland 快捷键设置）
  - Google Cloud OAuth 桌面客户端凭据 5 步创建图文级说明（注明仅个人自用、零费用、数据 100% 留在用户自己的 Google Drive）
  - Gemini `/now` Skill 绑定方法与日常最丝滑工作流演示
  - 常见问题排查（`gemini-hub doctor`）与安全隐私说明

---

## 六、 最终完成验收清单（Definition of Done）

> [!WARNING]
> `/goal` 结束前，Agent 必须逐条运行命令验证以下所有标准，任何一条未达标不得提前终止：

1. **全量测试通过**：`pytest -v` 100% 通过，覆盖全部 7 个测试模块，无跳过或报错。
2. **代码质量合规**：若环境存在 `ruff` 则 `ruff check .` 零警告；所有 Python 文件通过语法编译检查，所有扩展 JS 文件通过 `node --check` 语法校验。
3. **性能红线验证**：自动化基准测试实测 `gemini-hub hook pre-invocation` 在空收件箱与有 3 条纸条两种场景下的子进程端到端耗时均 `< 100ms`。
4. **跨平台无黑框与路径安全验证**：测试断言 Windows 下 `Stop` Hook 派生参数包含 `CREATE_NO_WINDOW`，且生成的 `hooks.json` 命令在路径含空格（如 `C:\Users\My Name\...`）时能正确引用执行。
5. **安全审计**：执行 `git status` 与 `.gitignore` 检查，确认无任何凭据、缓存、临时文件残留，仓库处于干净可提交状态。
