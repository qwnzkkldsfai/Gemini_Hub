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
            "10-Second Gemini /now Skill Tip:\n"
            "  Open Gemini -> Gems / Saved Info (or type @Google Docs) -> reference '{title}' ({url})\n"
            "  so typing `/now` immediately loads your latest Antigravity engineering context!"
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
            "10 秒绑定 Gemini /now 技能指南：\n"
            "  在 Gemini 中引用 @Google Docs 选择「{title}」({url}) 并保存为常用指令 / Gem，\n"
            "  此后在桌面端或浏览器边栏只需输入 `/now` 即可零延迟衔接刚刚的工程上下文！"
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
