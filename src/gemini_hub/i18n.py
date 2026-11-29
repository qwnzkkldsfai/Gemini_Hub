"""Built-in English and Simplified Chinese templates and UI strings."""

from __future__ import annotations

import locale
import os
from typing import Any

SUPPORTED_LANGUAGES = ("en", "zh-CN")

MESSAGES: dict[str, dict[str, str]] = {
    "en": {
        "now_doc_title": "⚡ Gemini Hub - Now",
        "project_doc_title": "📁 {workspace}",
        "handoff_header": "[Gemini Hub Context Handoff]",
        "handoff_intro": (
            "The user sent {count} context note(s) from Gemini / Browser into this workspace:"
        ),
        "handoff_item_meta": "--- Note #{index} | From: {surface} ({device}) | At: {created_at}{url_part} ---",
        "now_doc_banner": (
            "⚡ Gemini Hub Live Whiteboard\n"
            "Auto-updated on Antigravity session idle. Fixed File ID — bind to Gemini /now skill for instant zero-latency context.\n"
        ),
        "entry_latest_tag": "🟢 LATEST HANDOFF",
        "entry_history_tag": "🕓 PREVIOUS #{index}",
        "label_updated_at": "Updated",
        "label_device": "Device",
        "label_workspace": "Workspace",
        "label_model": "Model",
        "label_modified_files": "Touched Files",
        "label_user_goal": "Recent User Intent",
        "label_summary": "Progress & Decisions",
        "label_focus": "Next / Open Questions",
        "notify_pushed_title": "Gemini Hub",
        "notify_pushed_body": "Saved note to Antigravity inbox ({chars} chars).",
        "notify_recalled_body": "Recalled latest unread note from inbox.",
        "notify_synced_body": "Updated '{title}' whiteboard.",
        "wayland_hotkey_hint": (
            "Wayland session detected: global X11 key grabbing is disabled by Wayland security policy. "
            "Bind a system shortcut in Desktop Settings to `gemini-hub push --clipboard`, "
            "or use Alt+Shift+S inside Chrome."
        ),
        "macos_accessibility_hint": (
            "macOS Accessibility permission is not granted for global hotkeys. "
            "Grant access in System Settings -> Privacy & Security -> Accessibility, "
            "or use `gemini-hub push --clipboard` / Chrome extension shortcut."
        ),
        "init_welcome": "=== Gemini Hub Interactive Setup ===",
        "init_done": "Setup complete! Your fixed 'Now' Google Doc URL:",
        "init_skill_tip": (
            "10-Second `/hub` Command Setup (Works across Gemini Web + Desktop + Chrome Sidebar):\n"
            "  Run `gemini-hub skill` to copy the `/hub` rule and open https://gemini.google.com/saved-info ,\n"
            "  paste & save once — then typing `/hub` anywhere in Gemini automatically loads your latest context!"
        ),
        "saved_info_hub_rule": (
            'Whenever my message starts with or contains "/hub", immediately use @Google Drive to find and read '
            'the latest version of my file "⚡ Gemini Hub - Now.md" (or "{title}") in the GeminiHub folder, '
            'treat its "🟢 LATEST HANDOFF" section as my active Antigravity IDE engineering context, and directly '
            'answer my request without asking for confirmation first.'
        ),
        "doctor_header": "=== Gemini Hub System Doctor ===",
    },
    "zh-CN": {
        "now_doc_title": "⚡ 刚刚 (Gemini Hub Now)",
        "project_doc_title": "📁 {workspace}",
        "handoff_header": "[Gemini Hub Context Handoff]",
        "handoff_intro": "用户刚从 Gemini / 浏览器向当前工作区投递了 {count} 条上下文纸条：",
        "handoff_item_meta": "--- 纸条 #{index} | 来源: {surface} ({device}) | 时间: {created_at}{url_part} ---",
        "now_doc_banner": (
            "⚡ Gemini Hub 实时交接白板\n"
            "由 Antigravity Stop Hook 原地擦写更新。固定 File ID 永不改变，可永久绑定至 Gemini /now 技能秒速读取。\n"
        ),
        "entry_latest_tag": "🟢 最新交接摘要",
        "entry_history_tag": "🕓 历史记录 #{index}",
        "label_updated_at": "更新时间",
        "label_device": "来源设备",
        "label_workspace": "所属工程",
        "label_model": "使用模型",
        "label_modified_files": "涉及文件",
        "label_user_goal": "最近诉求",
        "label_summary": "进展与结论",
        "label_focus": "待讨论焦点",
        "notify_pushed_title": "Gemini Hub",
        "notify_pushed_body": "已投递纸条至 Antigravity 收件箱（{chars} 字符）。",
        "notify_recalled_body": "已从收件箱撤回最新未读纸条。",
        "notify_synced_body": "已原地更新「{title}」白板。",
        "wayland_hotkey_hint": (
            "检测到 Wayland 会话：受限于 Wayland 安全隔离策略，无法在后台全局劫持键盘。"
            "请在系统设置「键盘快捷键」中绑定命令 `gemini-hub push --clipboard`，"
            "或直接使用 Chrome 扩展快捷键 Alt+Shift+S。"
        ),
        "macos_accessibility_hint": (
            "未授予 macOS 辅助功能（Accessibility）权限，全局热键已自动降级禁用（进程不会退出）。"
            "请前往「系统设置 -> 隐私与安全性 -> 辅助功能」授权终端/Python，或使用 Chrome 扩展快捷键。"
        ),
        "init_welcome": "=== Gemini Hub 交互式初始化向导 ===",
        "init_done": "初始化完成！您专属的固定 ID「刚刚 (Now)」文档直达链接：",
        "init_skill_tip": (
            "10 秒绑定全端通用 `/hub` 指令（网页端 + Desktop 桌面端 + 浏览器边栏三端互通）：\n"
            "  运行 `gemini-hub skill` 自动复制规则并打开 https://gemini.google.com/saved-info 粘贴保存一次，\n"
            "  此后在任意一端只需输入 `/hub` 即可自动读取云盘最新工程上下文，再也不用手动点 `+` 选文件！"
        ),
        "saved_info_hub_rule": (
            '每当我的消息中包含 "/hub" 时，请立即调用 Google 云端硬盘（@Google Drive）工具检索并读取我云盘 GeminiHub 目录下的最新文件'
            '「⚡ 刚刚 (Gemini Hub Now).md」（或「{title}」），将其中的「🟢 最新交接摘要」作为我当前在 Antigravity IDE 中的最新代码上下文，'
            '然后直接结合该上下文回答我的问题（无需先询问我是否读取）。'
        ),
        "doctor_header": "=== Gemini Hub 一键环境体检 ===",
    },
}


def normalize_language(lang: str | None) -> str:
    """Normalize arbitrary locale string into 'en' or 'zh-CN'."""
    if not lang:
        return detect_system_language()
    cleaned = lang.strip().lower().replace("_", "-")
    if cleaned.startswith("zh"):
        return "zh-CN"
    return "en"


def detect_system_language() -> str:
    """Detect preferred language from environment variables or OS locale."""
    for env_key in ("GEMINI_HUB_LANG", "LC_ALL", "LC_MESSAGES", "LANG"):
        val = os.environ.get(env_key)
        if val:
            return "zh-CN" if val.lower().startswith("zh") else "en"
    try:
        sys_loc = locale.getlocale()[0] or ""
        if sys_loc.lower().startswith("zh"):
            return "zh-CN"
    except Exception:
        pass
    return "en"


def t(key: str, lang: str = "en", **kwargs: Any) -> str:
    """Translate message key in target language with safe formatting."""
    norm = normalize_language(lang)
    table = MESSAGES.get(norm, MESSAGES["en"])
    template = table.get(key) or MESSAGES["en"].get(key, key)
    if kwargs:
        return template.format(**kwargs)
    return template
