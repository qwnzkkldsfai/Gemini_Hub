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
        "init_skill_tip": "10-Second `/hub` Rule Setup (Web, Desktop, Mobile App & Sidebar):\n  Run `gemini-hub skill` to copy the rule and open https://gemini.google.com/saved-info , paste & save once!",
        "saved_info_hub_rule": "I keep my active coding progress notes in a file named Gemini Hub Now inside the GeminiHub folder of my Google Drive. When I type /hub or ask about my latest coding progress, please refer to the latest section of that file; when I say 'send to Hub' or ask to hand off conclusions back to my IDE, please use @Google Tasks to create a task whose title starts with [Hub] and place the full summary and key points in the task details/notes field (under 8,000 chars per task, splitting longer content into [Hub 1/2], [Hub 2/2]).",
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
        "init_skill_tip": "10 秒绑定全端通用 `/hub` 规则（网页版 + Desktop + 手机 App + 侧边栏）：\n  运行 `gemini-hub skill` 自动复制规则并打开 https://gemini.google.com/saved-info 粘贴保存一次即可！",
        "saved_info_hub_rule": "我在云端硬盘的 GeminiHub 文件夹中维护着一份名为 Gemini Hub Now 的开发进度笔记。当我输入 /hub 或询问最新开发进度时，请参考这份笔记里的最新内容；当我说「发到 Hub」或要把讨论结论传回开发环境时，请使用 @Google Tasks 新建一条标题以 [Hub] 开头的待办任务，并将整理好的完整方案与要点写入任务详情（details，单条控制在 8000 字以内，超长请按 [Hub 1/2]、[Hub 2/2] 分条记录）。",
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
