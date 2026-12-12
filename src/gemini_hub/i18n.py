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
        "now_doc_banner": "⚡ Gemini Hub Live Whiteboard\nUpdated on-demand via MCP (`save_handoff`). Fixed File ID — bind to Gemini Saved Info for instant context.\n",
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
        "init_welcome": "=== Gemini Hub v0.2.0 Zero-Daemon MCP Setup ===",
        "init_done": "Setup complete! Your fixed 'Now' Google Doc URL:",
        "init_skill_tip": "10-Second Bidirectional Rule Setup (Web, Desktop, Mobile App & Sidebar):\n  Run `gemini-hub skill` to copy the 'Send to Gemini Hub / Receive from Gemini Hub' rule (supports named/ID sessions) and open https://gemini.google.com/saved-info , paste & save once!",
        "saved_info_hub_rule": "I keep my active coding progress notes in Gemini Hub Now and individual session transcripts inside the GeminiHub folder of my Google Drive. When I say receive from Gemini Hub (or specify a session name or short ID to receive), please read the matching session file or the latest section of Gemini Hub Now in that folder to continue our discussion; when I say send to Gemini Hub, I keep a new task in Google Tasks titled Hub followed by the current session name and record the latest conclusions and key points in the task notes.",
        "doctor_header": "=== Gemini Hub System Doctor ===",
    },
    "zh-CN": {
        "now_doc_title": "⚡ 刚刚 (Gemini Hub Now)",
        "project_doc_title": "📁 {workspace}",
        "now_doc_banner": "⚡ Gemini Hub 实时交接白板\n由 MCP 工具（`save_handoff`）零后台按需原地更新。固定文档 ID 不变，同账号四端秒读最新进展。\n",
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
        "init_welcome": "=== Gemini Hub v0.2.0 零后台 MCP 初始化向导 ===",
        "init_done": "初始化完成！您专属的固定 ID「刚刚 (Now)」云文档链接：",
        "init_skill_tip": "10 秒绑定四端通用「发送到 Gemini Hub / 从 Gemini Hub 接收」规则（支持按会话名称或 ID 互读）：\n  运行 `gemini-hub skill` 自动复制规则并打开 https://gemini.google.com/saved-info 粘贴保存一次即可！",
        "saved_info_hub_rule": "我在云端硬盘的 GeminiHub 文件夹中保存着名为 Gemini Hub Now 的开发进度笔记以及各独立会话记录。当我说从 Gemini Hub 接收（或带会话名称、会话编号接收）时，指的是在 GeminiHub 文件夹中读取对应名称或编号的最新会话记录（未指定时读取 Gemini Hub Now）并接着聊；当我说发送到 Gemini Hub 时，我习惯在 Google Tasks 中新建一条标题为 Hub 加当前会话名称的待办，并把最新对话结论与要点记在待办详情里。",
        "doctor_header": "=== Gemini Hub 一键环境体检 ===",
    },
}


def normalize_language(lang: str | None) -> str:
    if not lang:
        return detect_system_language()
    return "zh-CN" if lang.strip().lower().replace("_", "-").startswith("zh") else "en"


def detect_system_language() -> str:
    for env_key in ("GEMINI_HUB_LANG", "LC_ALL", "LC_MESSAGES", "LANG"):
        val = os.environ.get(env_key)
        if val:
            return "zh-CN" if val.lower().startswith("zh") else "en"
    try:
        if (locale.getlocale()[0] or "").lower().startswith("zh"):
            return "zh-CN"
    except Exception:
        pass
    return "en"


def t(key: str, lang: str = "en", **kwargs: Any) -> str:
    table = MESSAGES.get(normalize_language(lang), MESSAGES["en"])
    template = table.get(key) or MESSAGES["en"].get(key, key)
    return template.format(**kwargs) if kwargs else template
