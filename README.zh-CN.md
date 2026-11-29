# ⚡ Gemini_Hub（跨平台零延迟上下文中枢）

<p align="center">
  <strong>打通多台 PC 的 Antigravity 本地工程会话、Gemini Desktop 与 Chrome 浏览器边栏的零延迟双向记忆中枢。</strong>
</p>

<p align="center">
  <a href="./README.md"><img src="https://img.shields.io/badge/Lang-English-2563eb?style=flat-square" alt="English" /></a>
  <a href="./README.zh-CN.md"><img src="https://img.shields.io/badge/%E8%AF%AD%E8%A8%80-%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-10b981?style=flat-square" alt="简体中文" /></a>
  <a href="https://github.com/qwnzkkldsfai/Gemini_Hub/actions"><img src="https://img.shields.io/github/actions/workflow/status/qwnzkkldsfai/Gemini_Hub/ci.yml?branch=main&style=flat-square&label=CI%20%28Win%20%7C%20macOS%20%7C%20Linux%29" alt="CI Status" /></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-f59e0b?style=flat-square" alt="MIT License" /></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776ab?style=flat-square" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/Chrome_Extension-Manifest_V3-4285F4?style=flat-square" alt="Chrome MV3" />
</p>

> **实机演示动图占位**：_[此处预留 `docs/demo.gif`：展示 Antigravity 结束对话后静默原地更新「⚡ 刚刚 (Gemini Hub Now)」，切到 Chrome 边栏输入 `/now` 秒级读取最新工程上下文，并点击回复下方的「⚡ 投递到 Hub」一键回传至 Antigravity 的丝滑闭环。]_

---

## 一、 为什么要做 Gemini_Hub？

日常开发中，我们经常在 **Antigravity（主力台式机 / 笔记本本地 IDE）**、**Gemini Desktop（桌面客户端）** 与 **Gemini 浏览器边栏（`Gemini in Chrome` / `gemini.google.com`）** 之间高频切换。虽然 Gemini 网页版与桌面端共享云端聊天记录，但它们与 Antigravity 的本地工程上下文完全割裂：

| 方案对比 | Gemini 端读取延迟 | 云盘文件污染 | 支持回传 Antigravity？ | Linux / Wayland 体验 |
| :--- | :--- | :--- | :--- | :--- |
| 手动复制粘贴 | 繁琐、打断心流 | 无 | 纯手动 | 纯手动 |
| 每轮新建临时 Google Doc | **卡在 1～3 分钟云盘新文件搜索索引延迟** | 产生大量重名垃圾文档、抓错上下文 | 不支持（`@Google Docs` 扩展只读） | 依赖第三方挂载 |
| **⚡ Gemini_Hub** | **0 秒（固定 File ID 原地擦写）** | **零污染**（全局仅 1 个固定 `刚刚` 白板 + 按仓库归档） | **< 50ms 毫秒级自动注入并归档** | **原生支持**（免客户端纯 API 镜像 + Wayland 友好） |

### 核心架构原理：「固定白板原地擦写 + 临时纸条收件箱 + 双存储后端」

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

1. **Antigravity → Gemini（固定壳子、原地擦写）**：
   - 首次初始化时在 Google Drive 创建一篇**固定 File ID** 的 Google Doc（中文默认标题 `⚡ 刚刚 (Gemini Hub Now)`），ID 写入多机共享的 `state/registry.json`。
   - 每次 Antigravity `Stop` Hook 触发（`fullyIdle == true`），后台无窗口子进程按字节游标增量读取 `transcript.jsonl`，通过 Gemini Flash 模型或零成本离线规则引擎提炼摘要，调用 `documents.batchUpdate` **原地重写文档内容**（置顶最新交接摘要，折叠保留前 2 条历史记录）。由于 File ID 永不改变，彻底绕开新建文档 1～3 分钟的索引盲区！
2. **Gemini → Antigravity（原子写入 `.md` 临时纸条）**：
   - 从 Chrome 扩展按钮、`Alt+Shift+S` 快捷键或桌面热键投递内容时，先写隐藏 `.tmp` 再通过带指数退避锁重试的原子重命名生成 `inbox/*.md`，杜绝同步半截文件。
   - Antigravity 的 `SessionStart` / `PreInvocation` Hook **严禁加载重型第三方库**，纯标准库扫描本地 `inbox/*.md`（实测 `< 50ms`），注入当前轮次后立即移入 `archive/inbox/`，绝不重复污染后续对话窗口。
3. **跨平台双存储后端（彻底解决 Linux 无官方 Google Drive 客户端痛点）**：
   - **`LocalSyncBackend`（首选零延迟）**：自动探测 Windows（`G:\My Drive`、`G:\我的云端硬盘` 等）、macOS（`~/Library/CloudStorage/GoogleDrive-*`）、Linux（`rclone`、`gvfs`、`Insync`）。
   - **`PureAPIBackend`（免安装客户端兜底）**：无需安装任何同步盘客户端，`daemon` 在后台通过 Google Drive API `changes.list` 增量同步远端 `GeminiHub/inbox/` 至本地 `~/.cache/gemini-hub/mirror/`，保证 IDE Hook 依旧毫秒级纯本地读取！

---

## 二、 3 分钟快速上手（Windows / macOS / Linux）

### 1. 一键安装 CLI

推荐使用 **`uv`**：
```bash
uv tool install "git+https://github.com/qwnzkkldsfai/Gemini_Hub.git"
# 如需启用桌面全局热键、Gemini Flash 智能摘要与 MCP 完整扩展：
uv tool install "gemini-hub[all] @ git+https://github.com/qwnzkkldsfai/Gemini_Hub.git"
```

或使用 **`pipx`** / **`pip`**：
```bash
pipx install "git+https://github.com/qwnzkkldsfai/Gemini_Hub.git"
```

### 2. 三大操作系统专属贴心适配说明

- **Windows 10 / 11**：
  - 自动扫描各盘符 `My Drive` / `我的云端硬盘` 挂载点；内置 Windows 同步盘文件锁 5 次指数退避重试。
  - `Stop` Hook 全程携带 `CREATE_NO_WINDOW | DETACHED_PROCESS`，开机自启采用 `pythonw.exe` 无窗口 VBScript 启动器，**严禁弹出任何黑色 CMD 闪窗**。
- **macOS 14+**：
  - 自动识别 `~/Library/CloudStorage/GoogleDrive-*` 目录，支持一键生成 `~/Library/LaunchAgents/io.github.qwnzkkldsfai.gemini-hub.plist` 自启服务。
  - 若开启全局热键但尚未授予终端/Python「辅助功能（Accessibility）」权限，守护进程会捕获异常并打印清晰指引，**绝不崩溃退出**。
- **Linux（Ubuntu / Fedora / Arch，支持 X11 与 Wayland）**：
  - **免客户端 API 模式**：未装 `rclone` 时自动切换至 `pure_api` 镜像模式（`~/.cache/gemini-hub/mirror/`），开箱即用。
  - **Wayland 快捷键设置**：检测到 `WAYLAND_DISPLAY` 时不会强行劫持 X11 键盘，只需在系统桌面设置（GNOME / KDE / Hyprland / Sway）「自定义快捷键」中将 `Alt+Shift+H` 绑定至：
    ```bash
    gemini-hub push --clipboard
    ```
    剪贴板读取自动按 `wl-paste` → `xclip` → `xsel` → `pyperclip` 顺序探测；同时 Chrome 伴侣扩展内置的 `Alt+Shift+S` 在 Wayland 下原生直接可用！

### 3. 运行交互式初始化向导

```bash
gemini-hub init --lang zh-CN
```

向导会自动完成存储后端配置、安全合并注册 `~/.gemini/config/hooks.json`（完整保留你原有的其他 Hook），并打印出专属「⚡ 刚刚 (Gemini Hub Now)」文档直达链接。

---

## 三、 云端白板同步方式：免鉴权直通（推荐） vs Google Cloud OAuth（无客户端可选）

### 方式 A：已安装 Google Drive 桌面版同步盘（Windows / macOS 强烈推荐 · **零配置免鉴权**）

只要你的电脑已经登录并挂载了 Google Drive 桌面客户端（例如 Windows 的 `G:\我的云端硬盘` 或 macOS 的 `~/Library/CloudStorage/GoogleDrive-*`），**你完全不需要去折腾 Google Cloud Console，也不需要运行 `gemini-hub auth`！**

- 每次 Antigravity 结束对话，`Gemini_Hub` 会直接在你的同步盘里原地覆盖更新固定文件 **`GeminiHub/⚡ 刚刚 (Gemini Hub Now).md`** 与 **`GeminiHub/projects/📁 <项目名>.md`**；
- Google Drive 桌面版会直接复用你现有的 Google 登录态，在 1～2 秒内将其同步至云端（保持同一文件 ID 不变，无新文件索引延迟）；
- Gemini 的 `@Google Drive` 扩展原生支持读取 `.md` 文件——你在 Gemini 里直接输入 `@Google Drive Gemini Hub Now`（或点 `+` 从云端硬盘添加该文件）即可秒读！

### 方式 B：未安装同步盘客户端（如纯命令行 Linux 机器 · 可选 Google Cloud OAuth 5 步配置）

> [!NOTE]
> 仅当你未安装 Google Drive 桌面客户端（使用 `pure_api` 模式）或希望生成原生 `.gdoc` 格式文档时才需要配置此项。此处“Desktop app（桌面应用）”指的是 Google Cloud 网页后台创建 OAuth 客户端时的**下拉类型选项**（并非下载桌面软件）。

1. 打开 [Google Cloud Console](https://console.cloud.google.com/)，新建一个个人项目（例如 `Gemini-Hub-Personal`）。
2. 进入 **APIs & Services（API 和服务）→ Library（库）**，依次搜索并点击 **Enable（启用）**：
   - **Google Drive API**
   - **Google Docs API**
3. 进入 **OAuth consent screen（OAuth 同意屏幕）**：
   - 选择 **External（外部）**，应用名称填 `Gemini Hub`；在 **Test users（测试用户）** 中添加**你自己的 Gmail 邮箱**并保存（个人自用无需提交审核！）。
4. 进入 **Credentials（凭据）→ + Create Credentials（创建凭据）→ OAuth client ID**：
   - Application type（应用类型）选择 **Desktop app（桌面应用）**。
   - 创建后点击 **Download JSON（下载 JSON）**。
5. 运行一行命令完成本地授权与白板建档（会自动从系统的 `Downloads` 下载目录识别刚下载的 `client_secret_*.json`，无需手动拼长文件名）：
   ```bash
   gemini-hub auth
   ```
   浏览器完成一次点击授权后，凭据与令牌将以 `0600` 权限安全保存在系统配置目录，自动创建固定 ID 的「⚡ 刚刚 (Gemini Hub Now)」文档并输出直达 URL！

---

## 四、 10 秒绑定全端通用 `/hub` 指令（网页端 + Desktop + 浏览器边栏三端丝滑互通）

不想每次手动点 `+ → 从云端硬盘添加 → 翻目录选文件`？只需执行一行命令，10 秒永久绑定 **`/hub`** 快捷指令：

```bash
gemini-hub skill
```

该命令会自动将调优好的 `/hub` 触发规则复制到你的剪贴板，并打开 Gemini 账号云端同步的 **[已保存的信息（Saved Info）](https://gemini.google.com/saved-info)** 页面：
1. 点击页面上的 **「添加（Add）」**，直接按 **`Ctrl + V`** 粘贴并保存（仅需操作一次，规则自动随你的 Google 账号跨端同步！）；
2. 从此在 **Gemini 网页端、Gemini Desktop 桌面端、Chrome 原生浏览器边栏** 任意一处的对话框里，直接敲：
   > `/hub 结合我刚才在 Antigravity 的改动，帮我推演下一步方案`
   Gemini 就会**自动调用 `@Google Drive` 检索并读取 `⚡ 刚刚 (Gemini Hub Now).md`**，再也不用手动点 `+` 选文件！
3. **网页端专属加速彩蛋**：在 `gemini.google.com` 输入框敲下 `/hub` 时，还会浮现提示条——按一下 **`Tab` 键**，即可绕过云端检索等待，在 **0.01 秒内直接从本机守护进程原地展开最新上下文**（直接按回车则走云端自动读取，两种姿势随心选）！

### 安装 Chrome / Edge / Brave 伴侣扩展（Manifest V3）
1. 一键在后台无窗口启动本地守护进程（启动后立即交还命令行，可直接关掉终端；或执行 `gemini-hub service install` 配置开机自启）：
   ```bash
   gemini-hub daemon          # 自动转入后台无窗口运行（支持 start / stop / restart / status）
   ```
2. 浏览器地址栏打开 `chrome://extensions`，开启右上角 **开发者模式（Developer mode）**，点击 **加载已解压的扩展程序（Load unpacked）**，选择本仓库下的 [`extension/`](./extension) 目录。
3. 刷新 `https://gemini.google.com` 即可看到自适应深浅色主题的 **「⚡ 投递到 Hub」** 按钮；点击浏览器工具栏 ⚡ 图标还可附加备注、指定目标工程，或点击 **「↩ Recall」** 一键撤回刚投递的未读纸条重新编辑！

---

## 五、 接入 MCP Server（Gemini Desktop / Claude Code / Cursor 通用）

`gemini-hub` 内置标准 stdio **MCP Server**，提供 `save_handoff`、`get_now_context`、`list_inbox` 三个工具，其他支持 MCP 的客户端可直接共享同一套上下文中枢：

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

## 六、 常见问题排查（`gemini-hub doctor`）与安全隐私说明

遇到任何连通性疑问时，首先运行一键体检命令：

```bash
gemini-hub doctor
```

它会逐项检查：
1. `storage_backend`：本地同步盘目录或 `PureAPIBackend` 镜像缓存读写状态；
2. `google_oauth_and_registry`：`credentials.json`、`token.json` 以及多机共享的 `now_doc_id` 状态；
3. `antigravity_hooks`：`~/.gemini/config/hooks.json` 注册完整性；
4. `local_daemon`：`http://127.0.0.1:18765/api/v1/health` 守护进程在线状态；
5. `platform_adapter`：当前系统、云盘挂载点与 Wayland 环境提示。

### 安全与隐私承诺
- **严格本地回环与防跨站保护**：本地 HTTP 服务仅监听 `127.0.0.1:18765`，启用 `Bearer` 随机令牌鉴权与 `Origin` 白名单校验，任何第三方恶意网页发起的跨站请求均直接返回 `403 Forbidden`。
- **凭据零泄漏隔离**：`credentials.json` 与 `token.json` 存放在系统级用户配置目录（POSIX 强制 `0600` 权限），并在 `.gitignore` 中严格排除；Chrome 扩展遵循最小权限原则，绝不申请 `<all_urls>`。

## 开源协议

本项目基于 [MIT License](./LICENSE) 开源，欢迎参阅 [CONTRIBUTING.md](./CONTRIBUTING.md) 参与贡献！
