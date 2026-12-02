# ⚡ Gemini_Hub（跨平台全场景零延迟上下文中枢）

<p align="center">
  <strong>打通多台电脑 Antigravity 本地工程会话、Gemini 网页端、Gemini Desktop、Chrome 浏览器边栏与手机端 Gemini App 的双向记忆中枢。</strong>
</p>

<p align="center">
  <a href="./README.md"><img src="https://img.shields.io/badge/Lang-English-2563eb?style=flat-square" alt="English" /></a>
  <a href="./README.zh-CN.md"><img src="https://img.shields.io/badge/%E8%AF%AD%E8%A8%80-%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-10b981?style=flat-square" alt="简体中文" /></a>
  <a href="https://github.com/qwnzkkldsfai/Gemini_Hub/actions"><img src="https://img.shields.io/github/actions/workflow/status/qwnzkkldsfai/Gemini_Hub/ci.yml?branch=main&style=flat-square&label=CI%20%28Win%20%7C%20macOS%20%7C%20Linux%29" alt="CI Status" /></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-f59e0b?style=flat-square" alt="MIT License" /></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776ab?style=flat-square" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/Chrome_Extension-Manifest_V3-4285F4?style=flat-square" alt="Chrome MV3" />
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

## 一、 核心痛点与架构全景

日常开发中，我们经常在 **Antigravity（多台 PC 本地 IDE）**、**Gemini 网页版**、**Gemini Desktop 桌面端**、**Chrome 浏览器边栏** 乃至出门在外的 **手机端 Gemini App** 之间频繁切换。Gemini 家族内部共享云端历史，却与 Antigravity 的本地代码会话彻底割裂：

| 方案对比 | Antigravity → Gemini 延迟 | 云盘文件污染 | Gemini / 手机 → Antigravity 回传 | Google Cloud 配置门槛 |
| :--- | :--- | :--- | :--- | :--- |
| 手动复制粘贴 | 繁琐、频繁打断心流 | 无 | 纯手动粘贴 | 无 |
| 每轮新建临时云文档 | **卡在 1～3 分钟云盘新文件搜索索引延迟** | 堆积大量重名垃圾文件 | 不支持（`@Google Drive` 只读） | 需繁琐配置 OAuth |
| **⚡ Gemini_Hub** | **本地热键 `0.05s` 直贴 / 云盘固定文件原地擦写** | **零污染**（1 个固定实时白板 + 按项目归档） | **`< 50ms` 多纸条自动排队合并注入** | **装有云盘客户端时 100% 免鉴权零配置** |

### 核心架构图

```mermaid
flowchart LR
    subgraph AG["Antigravity (多窗口 / 多台 PC)"]
        AG_In["SessionStart / PreInvocation Hook (<50ms, 防后台抢食)"]
        AG_Out["Stop Hook (无窗口异步增量提炼)"]
    end

    subgraph Hub["Google Drive 共享中枢 (本地同步盘免鉴权 或 纯 API 镜像)"]
        Inbox["inbox/*.md & *.txt (支持多纸条排队与撤回)"]
        NowMD["⚡ 刚刚 (Gemini Hub Now).md (固定文件原地擦写)"]
        ProjMD["projects/📁 <项目名>.md (按工程自动留底)"]
        Archive["archive/ (全量会话归档与已消费纸条)"]
    end

    subgraph Gem["全端 Gemini 矩阵"]
        GChrome["Gemini 网页版 (右侧⚡胶囊 / 输入框 /hub+Tab)"]
        GDesk["Gemini Desktop & 浏览器边栏 (Alt+Shift+J / H 对称热键)"]
        GMobile["手机端 Gemini App (系统分享一键存 .txt 至 inbox)"]
    end

    AG_Out -->|"同轮 Q->A 对齐 + 最近3轮滚动擦写"| NowMD
    AG_Out -->|"按工程自动维护"| ProjMD
    NowMD -->|"Alt+Shift+J (0.05s直贴) / /hub+Tab / @Google Drive"| GChrome
    NowMD -->|"Alt+Shift+J (0.05s直贴) / @Google Drive"| GDesk
    GChrome -->|"右侧⚡胶囊 / Alt+Shift+S 划词"| Inbox
    GDesk -->|"复制后按 Alt+Shift+H"| Inbox
    GMobile -->|"iOS 快捷指令 / Android 分享存云盘"| Inbox
    Inbox -->|"毫秒级按序合并注入 System Message 后移入 archive"| AG_In
```

---

## 二、 核心功能亮点

1. **零配置免鉴权白板同步（`LocalSyncBackend`）**：
   - 自动探测 Windows（`G:\我的云端硬盘` / `My Drive`）、macOS（`~/Library/CloudStorage/GoogleDrive-*`）、Linux（`rclone` / `gvfs` / `Insync`）同步目录，**直接复用桌面云盘已登录的 Google 账号**，完全无需折腾 Google Cloud Console！
   - 同时也内置免客户端 `PureAPIBackend`（基于 Drive API `changes.list` 增量镜像至 `~/.cache/gemini-hub/mirror/`），照顾纯命令行 Linux 环境。
2. **多轮问答同轮对齐摘要（`summarizer.py`）**：
   - 按字节游标增量解析 `transcript.jsonl`，将每轮「用户诉求 → AI 结论」严格配对（自动保留最近 3 轮 `[轮次 1~3] Q -> A` 脉络），支持 `GEMINI_API_KEY` 调用 Gemini Flash 模型提炼，无 Key 时自动无缝降级为零成本确定性规则引擎。
   - 注入 Gemini 的上下文自动包裹 `<antigravity_context>...</antigravity_context>` 边界标签，防止模型将历史背景误认为当前轮提问。
3. **一对内核级零延迟对称快捷键（`Alt + Shift + J` 取进展 / `Alt + Shift + H` 回传）**：
   - Windows 端底层直接调用系统内核 **`user32.RegisterHotKey` 异步消息接口**（零低级键盘钩子拦截、零 CPU 占用，绝不拖慢系统键鼠响应）：
   - **`Alt + Shift + J`**：按下瞬间将最新 Antigravity 进展（包裹 `<antigravity_context>` 标签）写入系统剪贴板，在 **Gemini 网页端 / Desktop 端 / 浏览器边栏** 直接 **`Ctrl + V`** 即可秒贴！
   - **`Alt + Shift + H`**：在任意桌面软件或 Chrome 边栏复制文字后按下，一键打包投递进 Antigravity 收件箱并弹出轻量通知。
4. **多纸条连续排队、一键撤回（Recall）与多窗口防抢食保护**：
   - 支持连续投递多条纸条，按微秒级时间戳自动排队，回到 Antigravity 发话时按顺序合并为 `纸条 #1..#N` 一次性注入并移入 `archive/inbox/`；投错可随时在扩展弹窗点击 `↩ Recall` 撤回最新一条重编。
   - **多窗口防抢食锁**：当你同时开着多个 Antigravity 窗口跑后台 `/goal` 自动循环时（`invocationNum > 1`），后台循环绝不会半路截胡未指定项目的纸条，确保纸条精准落入你下一个手动发话的前台窗口（亦可在弹窗填写 `Workspace Hint` 定向投递）。
5. **真·无窗口静默守护进程**：
   - 执行 `gemini-hub daemon` 默认通过 `pythonw.exe`（Windows）或独立守护会话（macOS/Linux）自动转入后台无窗口运行，**0.5 秒立即交还命令行，直接关闭终端窗口也不会中断服务**，绝无黑色 CMD 闪窗。
6. **Chrome MV3 伴侣扩展 + 手机端离座投递 + 标准 MCP Server**：
   - 网页版回复流式结束后自动在操作栏最右侧整齐挂载 **「⚡ 投递到 Hub」** 胶囊（自适应深浅色主题，流式吐字期间不抢跑、不挤压原生按钮）；
   - 输入框支持 **`/hub` + `Tab`** 零延迟本地展开；
   - 收件箱原生兼容 `.md` 与纯文本 `.txt`，手机在外用系统「分享」存至云盘 `GeminiHub/inbox/` 即可自动同步回电脑；
   - 内置标准 stdio `MCP Server`（`gemini-hub mcp`），Claude Code / Cursor / Gemini Desktop 均可直接接入。

---

## 三、 最新部署与安装步骤（3 分钟完成）

### 第 1 步：一键安装 CLI

推荐使用 **`uv`**（包含热键、LLM 与桌面通知完整支持）：

```bash
# 从 GitHub 远程仓库一键安装：
uv tool install "gemini-hub[all] @ git+https://github.com/qwnzkkldsfai/Gemini_Hub.git"

# 若从本地克隆的源码目录安装（注意：Windows 若路径含中文请勿加 -e 参数，避免 Python .pth GBK 编码问题）：
uv tool install "E:\你的路径\Gemini_Hub[all]"
```

也可以通过 `pipx` 安装：`pipx install "git+https://github.com/qwnzkkldsfai/Gemini_Hub.git"`。

### 第 2 步：初始化并自动注册 Antigravity Hooks

```bash
gemini-hub init --lang zh-CN
```

该命令会自动完成以下配置：
- 自动探测本机 Google Drive 同步盘并创建 `GeminiHub/{inbox,archive,projects,state}` 目录结构；
- 安全合并写入 `~/.gemini/config/hooks.json`（Windows 为 `%USERPROFILE%\.gemini\config\hooks.json`，完整保留你原有的其他自定义 Hook）。

### 第 3 步：启动后台无窗口守护进程（并可选开启开机自启）

```bash
# 启动守护进程（自动转入后台无窗口运行，立即交还终端，可直接关掉命令行窗口！）
gemini-hub daemon

# 推荐：注册系统开机静默自启（Windows 自动写 Startup 或回退计划任务 schtasks；macOS 为 LaunchAgent；Linux 为 systemd）
gemini-hub service install
```

守护进程常用管理指令：
```bash
gemini-hub daemon status     # 查看在线状态、PID 与未读纸条数
gemini-hub daemon restart    # 热重启后台守护进程
gemini-hub daemon stop       # 优雅停止后台守护进程
gemini-hub doctor            # 一键运行 5 项全链路环境体检
```

### 第 4 步：加载并固定 Chrome / Edge / Brave 伴侣扩展（Manifest V3）

1. 浏览器地址栏打开 `chrome://extensions`（Edge 打开 `edge://extensions`）；
2. 开启右上角 **开发者模式（Developer mode）**；
3. 点击左上角 **加载已解压的扩展程序（Load unpacked）**，选择本仓库下的 `extension/` 文件夹；
4. 点击浏览器地址栏最右侧的 **🧩 拼图图标（扩展程序）**，找到蓝底金闪电图标的 **Gemini Hub Companion**，点击右侧 **📌 图钉固定到工具栏**；
5. 若之前已打开 `https://gemini.google.com` 标签页，按一次 **`F5`** 刷新页面即可激活（扩展全中文本地化，且不申请 `scripting` 动态注入权限，与 Chrome 实验性 `Auto Browse` 边栏 100% 零冲突兼容）。

---

## 四、 日常全场景操作指南

### 场景 1：把 Antigravity 的最新工程进展带进 Gemini（3 种方式任选）

每次 Antigravity 完成一轮回答停手时，`Stop` Hook 已经在后台静默更新好了本机缓存与云盘中的 `GeminiHub/⚡ 刚刚 (Gemini Hub Now).md`。切到 Gemini 时：

1. **方式 A — 全局快捷键 `Alt + Shift + J`（最推荐 · 网页端 / Desktop / 浏览器边栏三端通用）**：
   - 按下 **`Alt + Shift + J`** 将最新 `<antigravity_context>` 进展秒存至剪贴板（也可点右上角 ⚡ 弹窗顶部的 **`📋 复制最新进展`**）；
   - 在 **Gemini 网页版**、**Gemini Desktop** 或 **Chrome 浏览器边栏** 输入框按 **`Ctrl + V`** 粘贴并输入你的问题即可！
2. **方式 B — 网页版输入框敲 `/hub` + `Tab`**：
   - 在 `gemini.google.com` 输入框敲 `/hub` 会浮现深色提示胶囊，按一下 **`Tab` 键**即刻在输入框内 `0ms` 原地展开最新上下文。
3. **方式 C — 云盘 `@Google Drive` 跨设备读取（适合平板 / 手机 / 另一台设备）**：
   - 运行 `gemini-hub skill` 可一键将符合 Google 安全规范的进度文件记忆说明复制到剪贴板并打开 [Gemini 已保存的信息](https://gemini.google.com/saved-info)（粘贴保存一次即可，或在 [Gems](https://gemini.google.com/gems/create) 中创建专属助手）；
   - 在任意设备输入 `@Google Drive 读取 Gemini Hub Now`（或点 `+` 从云端硬盘选择 `⚡ 刚刚 (Gemini Hub Now).md`）即可直接读取。

### 场景 2：把 Gemini 的方案或网页资料投递回 Antigravity（5 大入口）

支持**单次或连续多次投递**（多张纸条自动排队合并，回 Antigravity 说任意一句话即在 `< 50ms` 内自动作为 `System Message` 注入当前前台窗口）：

1. **Gemini 网页版一键胶囊投递**：点击任意一条已生成完毕的 Gemini 回复右下角最右侧的 **「⚡ 投递到 Hub」** 按钮。
2. **Chrome 原生边栏（`Auto Browse` 专属会话）合体投递**：
   - Chrome 原生边栏调用 `Auto Browse` 自动操控网页后的会话通常不同步到网页版历史列表。此时直接在右侧边栏点回复底部的**原生「📋 复制」**，有两种当场回传方式：
     - **纯键盘盲投**：复制后直接按 **`Alt + Shift + H`**；
     - **连同左侧目标网页 URL + 备注合体投递**：点浏览器右上角 **⚡ 闪电图标** → 点 **`📥 填入剪贴板`** → 按 **`Ctrl + Enter`**（或点 `⚡ 投递到 Hub`），即可将边栏调研结论与左侧当前网页真实 URL 一并打包发回！
3. **任意技术网页划词投递**：在 GitHub Issue、文档页选中关键段落，**右键菜单选择 `⚡ Send to Gemini Hub`**（或 `Ctrl+C` 复制后按 **`Alt + Shift + S`**，自动附带当前标签页标题与 URL；投错可在 ⚡ 弹窗点 **`↩ 撤回`**）。
4. **Gemini Desktop 等电脑原生软件投递**：点击原生复制图标后，按 **`Alt + Shift + H`**。
5. **手机端 Gemini App 离座远程投递（iOS / Android）**：
   - **iPhone**：在系统自带「快捷指令（Shortcuts）」建一个 2 步共享表单动作（接收共享文本 → `存储文件` 到 `Google Drive/GeminiHub/inbox/mobile_日期.txt`）。在外用手机 Gemini App 聊完点 **分享 → 投递到 Gemini Hub**；
   - **Android**：在手机 Gemini App 点 **分享 → 保存到云端硬盘**（存入 `GeminiHub/inbox/` 目录下的 `.txt` 或 `.md`）。
   - 家里的电脑会通过云盘自动同步入箱，等你回到电脑前对 Antigravity 发话时，路上攒的所有灵感一次性全部自动注入！

---

## 五、 多台电脑（跨 PC）互通与 Linux 免客户端模式

- **多台 Windows / macOS 电脑互通（零额外配置）**：
  在第二台电脑登录同一个 Google Drive 桌面客户端，安装 `gemini-hub` 后执行 `gemini-hub init --lang zh-CN` 与 `gemini-hub daemon`。两台电脑会自动共享 `GeminiHub/` 下的实时白板、项目档案与收件箱（白板自动记录每条摘要的 `来源设备` 机器名），在公司电脑投递纸条、回家打开另一台电脑的 Antigravity 即可无缝接力！
- **Linux Wayland 与免同步盘客户端模式（可选 Google Cloud OAuth）**：
  - **Wayland 快捷键**：Wayland 会话下请在系统桌面设置「自定义快捷键」中将快捷键绑定至 `gemini-hub push --clipboard`（自动按 `wl-paste` → `xclip` → `xsel` 探测）；Chrome 内的 `Alt + Shift + S` 原生可用。
  - **无客户端 `pure_api` 模式**：若机器未挂载任何云盘目录，`init` 会自动启用 `pure_api` 镜像模式。此时可在 [Google Cloud Console](https://console.cloud.google.com/) 启用 Google Drive API 与 Google Docs API，创建一个类型为 `Desktop app`（OAuth 客户端下拉类型）的凭据并下载 JSON 到系统默认 `Downloads` 目录，然后直接运行无参命令：
    ```bash
    gemini-hub auth
    ```
    程序会自动从 `Downloads` 目录识别最新的 `client_secret_*.json` 完成浏览器授权（个人自用完全免费 \$0，数据 100% 存储在你自己的 Google Drive）。

---

## 六、 接入 MCP Server（Claude Code / Cursor / Gemini Desktop 通用）

- **Official MCP Registry**：[`io.github.qwnzkkldsfai/gemini-hub`](https://registry.modelcontextprotocol.io/?q=io.github.qwnzkkldsfai%2Fgemini-hub)（`v0.1.2`，OCI 镜像 `ghcr.io/qwnzkkldsfai/gemini-hub:0.1.2`）

### 方式 A：本地 CLI（`stdio`）

`gemini-hub` 内置标准 stdio **MCP Server**，暴露 `save_handoff`、`get_now_context`、`list_inbox` 三个工具：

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

### 方式 B：Docker MCP 快速启动（免本地 Python 环境）

```bash
docker run -i --rm \
  -e GEMINI_HUB_CONFIG_DIR=/data/config \
  -e GEMINI_HUB_CACHE_DIR=/data/cache \
  -v gemini-hub-data:/data \
  ghcr.io/qwnzkkldsfai/gemini-hub:0.1.2
```

也可直接在客户端 `mcpServers` 中配置 Docker 容器：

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
        "ghcr.io/qwnzkkldsfai/gemini-hub:0.1.2"
      ]
    }
  }
}
```

---

## 七、 CLI 命令速查与安全隐私设计

| 命令 | 说明 |
| :--- | :--- |
| `gemini-hub init` | 初始化配置、自动探测同步盘并合并注册 `~/.gemini/config/hooks.json` |
| `gemini-hub daemon [start\|stop\|restart\|status]` | 管理本地无窗口后台守护进程（`127.0.0.1:18765` + 全局热键 + 轮询） |
| `gemini-hub service [install\|uninstall\|status\|print]` | 配置系统登录开机无感自启服务 |
| `gemini-hub doctor` | 一键体检存储目录、白板状态、Hooks 注册、守护进程端口与系统适配 |
| `gemini-hub push [文本] [-c] [-w 项目名]` | 从命令行或剪贴板（`-c`）向收件箱投递纸条 |
| `gemini-hub recall` | 撤回收件箱中最新一条尚未消费的纸条 |
| `gemini-hub sync-now --force` | 手动触发一次增量摘要提炼与白板更新 |
| `gemini-hub skill` | 复制符合安全规范的云端记忆说明并打开 Gemini 设置页 |
| `gemini-hub auth` | （仅 `pure_api` 或原生 `.gdoc` 可选）自动识别 `Downloads` 下的 OAuth JSON 并授权 |
| `gemini-hub mcp` | 启动标准 stdio MCP 服务端 |

### 安全与隐私承诺
- **仅监听本地回环 + 严格跨站拦截**：守护进程仅绑定 `127.0.0.1:18765`，启用随机 `Bearer` 令牌握手鉴权与 `Origin` 白名单校验，任何第三方网页发起的跨站请求均直接返回 `403 Forbidden`，严防网页关闭守护进程。
- **凭据与隐私零泄漏**：所有本地状态与可选凭据均存储在代码仓之外的系统级配置目录（POSIX 强制 `0600` 权限），并在 `.gitignore` 中严格排除；Chrome 扩展遵循最小权限原则，仅声明本地守护端口与 `gemini.google.com`，绝不申请 `<all_urls>`。

---

## 关联开源生态与进阶工具

`Gemini_Hub` 本体始终保持轻量化 MIT 开源定位（聚焦本地与云盘上下文桥接、后台守护进程、Chrome MV3 扩展与 stdio MCP）。关联开源项目与可选进阶套件如下：

| 项目 / 通道 | 技术定位与核心能力 | 访问入口 |
| :--- | :--- | :--- |
| **[VaultGraph Core](https://github.com/qwnzkkldsfai/vaultgraph-core)** *(MIT 兄弟 MCP 服务端)* | 零 AGPL 污染静态依赖/AST 许可证审计器（`license-audit`）、本地 Graph+RRF 样本召回评测框架（`eval --golden --corpus sample`）与零第三方依赖 JSON-RPC 2.0 `stdio` MCP 服务端（`mcp-stdio`）。已在 Official MCP Registry 激活：`io.github.qwnzkkldsfai/vaultgraph-core`（`v0.1.6`，`active`）。 | [GitHub 仓库](https://github.com/qwnzkkldsfai/vaultgraph-core) |
| **[mcpguard-core](https://github.com/qwnzkkldsfai/mcpguard-core)** *(MIT 兄弟 MCP 服务端)* | 零依赖 MCP 工具投毒与密钥泄漏预检扫描器（`scan-text`、`scan-tools`）、`.mcpb` 桌面一键扩展构建器与 stdio JSON-RPC 2.0 服务端（`mcp-stdio`）。已在 Official MCP Registry 激活：`io.github.qwnzkkldsfai/mcpguard-core`（`v0.1.4`，`active`）。 | [GitHub 仓库](https://github.com/qwnzkkldsfai/mcpguard-core) |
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
| **`Gemini_Hub` + 兄弟 MCP** | **MIT 开源**（`$0`） | 本地与云盘桥接、Hooks、静默守护进程、Chrome MV3 扩展、stdio MCP、`VaultGraph Core`（`v0.1.6`）、`mcpguard-core`（`v0.1.4`）及 [19 个实测演示案例](https://qwnzkkldsfai.github.io/operation-self-sustain/demos/) | [MIT License](./LICENSE) · [Operation Self-Sustain](https://qwnzkkldsfai.github.io/operation-self-sustain/) |
| **$0+ 免费洁净室评测包（Free Clean-Room Eval Pack）** | **免费试用**（`$0+`） | 开箱即用的洁净室评测包，用于本地验证 `VaultGraph` + `mcpguard` 检测基线 | [Gumroad ($0+)](https://citizenjie.gumroad.com/l/vaultgraph-mcpguard-free-eval-pack) |
| **Gemini Hub Pro Kit v1.0** | **可选 Pro 套件**（早鸟 `$29` · 原价 `$39`） | 离线 `.whl` 安装包 + 本地 24/7 Git Worktree 分支隔离、熔断器与 Connect-RPC 自动唤醒（`--auto-wake`）编排套件 | [Ko-fi](https://ko-fi.com/s/02f5e3bf94) · [Gumroad](https://citizenjie.gumroad.com/l/kbqhtf) |
| **All-Access Survivor Pass v1.0** | **可选全家桶**（`$49`） | 打包包含 **Gemini Hub Pro Kit v1.0** + **Autonomous AI Engineering Blueprint / AI War-Room Blueprint** + **Cloud GPU & Drive Studio Pro v1.0** + **Genesis Survivors Wall** 致谢署名 | [Ko-fi](https://ko-fi.com/s/3fe7714d7c) · [Gumroad](https://citizenjie.gumroad.com/l/tyaap) |

---

## 开源协议

本项目基于 [MIT License](./LICENSE) 开源，欢迎参阅 [CONTRIBUTING.md](./CONTRIBUTING.md) 参与贡献与本地测试。

---

需要面向团队工程环境的 **Custom MCP Integration（定制 MCP 集成）**、Google Drive 工作流对接或专属自动化？
可先体验 [$0+ 免费洁净室评测包](https://citizenjie.gumroad.com/l/vaultgraph-mcpguard-free-eval-pack)，前往 [Ko-fi 商店](https://ko-fi.com/operation_self_sustain/shop) 或 [Gumroad](https://citizenjie.gumroad.com/) 获取现成套件，通过 [Ko-fi](https://ko-fi.com/operation_self_sustain) 支持项目持续维护，或前往 [Ko-fi Commissions](https://ko-fi.com/operation_self_sustain/commissions) 提交可选定制集成需求。
