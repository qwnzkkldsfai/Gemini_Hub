"use strict";

document.addEventListener("DOMContentLoaded", async () => {
  const isZh = (navigator.language || "").toLowerCase().startsWith("zh");
  const UI = isZh
    ? {
        checking: "正在连接本地守护进程…",
        online: (dev, mode) => `已连接 · ${dev} (${mode})`,
        offline: "未启动 · 请运行 gemini-hub daemon",
        inbox: (n) => `收件箱: ${n}`,
        copyNow: "📋 复制最新进展",
        fillClip: "📥 填入剪贴板",
        urlLabel: "当前网页 URL（随纸条附带）",
        contentLabel: "投递正文 / 边栏复制内容",
        contentPh: "网页选中文字会自动填入；若从右侧边栏复制了回复，点右上角「📥 填入剪贴板」即可（Ctrl+Enter 发送）…",
        noteLabel: "附加备注（可选）",
        notePh: "例如：按这个方案修改",
        wsLabel: "指定工程（可选）",
        wsPh: "留空投给下一活跃窗口",
        sendBtn: "⚡ 投递到 Hub",
        recallBtn: "↩ 撤回",
        settings: "守护进程端口设置",
        emptyErr: "请先输入、选中或从剪贴板填入内容。",
        sentOk: "✓ 已投递至 Antigravity 收件箱！",
        recalledOk: "✓ 已撤回最新一条未读纸条并放回编辑框。",
        recallEmpty: "收件箱中没有未读纸条可撤回。",
        copiedNowOk: "✓ 已复制最新 Antigravity 进展，直接粘贴即可！",
        copiedNowErr: "本地暂无已同步的 Antigravity 进展。",
        clipLoadedOk: "✓ 已填入剪贴板内容（同时保留上方网页 URL）！",
        clipEmptyErr: "当前系统剪贴板为空。",
      }
    : {
        checking: "Checking daemon…",
        online: (dev, mode) => `Connected · ${dev} (${mode})`,
        offline: "Offline · Run `gemini-hub daemon`",
        inbox: (n) => `Inbox: ${n}`,
        copyNow: "📋 Copy Now Context",
        fillClip: "📥 Paste Clipboard",
        urlLabel: "Current Tab URL",
        contentLabel: "Selected Context / Sidebar Reply",
        contentPh: "Selected text appears automatically — or click '📥 Paste Clipboard' after copying from Sidebar…",
        noteLabel: "Quick Note (Optional)",
        notePh: "e.g. Apply to auth.py",
        wsLabel: "Workspace Hint",
        wsPh: "Any workspace",
        sendBtn: "⚡ Send to Hub",
        recallBtn: "↩ Recall",
        settings: "Daemon Settings",
        emptyErr: "Enter, select, or paste some context first.",
        sentOk: "✓ Sent to Antigravity inbox!",
        recalledOk: "✓ Recalled latest unread note back into editor.",
        recallEmpty: "No unread notes left in inbox to recall.",
        copiedNowOk: "✓ Copied latest Antigravity context to clipboard!",
        copiedNowErr: "No synced Antigravity context available yet.",
        clipLoadedOk: "✓ Loaded clipboard text (+ current tab URL ready)!",
        clipEmptyErr: "Clipboard is empty.",
      };

  const statusDot = document.getElementById("statusDot");
  const statusText = document.getElementById("statusText");
  const unreadBadge = document.getElementById("unreadBadge");
  const copyNowBtn = document.getElementById("copyNowBtn");
  const fillClipBtn = document.getElementById("fillClipBtn");
  const nowDocLink = document.getElementById("nowDocLink");
  const urlInput = document.getElementById("urlInput");
  const contentInput = document.getElementById("contentInput");
  const noteInput = document.getElementById("noteInput");
  const workspaceInput = document.getElementById("workspaceInput");
  const sendBtn = document.getElementById("sendBtn");
  const recallBtn = document.getElementById("recallBtn");
  const feedbackMsg = document.getElementById("feedbackMsg");
  const apiBaseInput = document.getElementById("apiBaseInput");
  const saveSettingsBtn = document.getElementById("saveSettingsBtn");

  // Apply localization
  statusText.textContent = UI.checking;
  copyNowBtn.textContent = UI.copyNow;
  fillClipBtn.textContent = UI.fillClip;
  document.getElementById("urlLabel").textContent = UI.urlLabel;
  document.getElementById("contentLabel").textContent = UI.contentLabel;
  contentInput.placeholder = UI.contentPh;
  document.getElementById("noteLabel").textContent = UI.noteLabel;
  noteInput.placeholder = UI.notePh;
  document.getElementById("wsLabel").textContent = UI.wsLabel;
  workspaceInput.placeholder = UI.wsPh;
  sendBtn.textContent = UI.sendBtn;
  recallBtn.textContent = UI.recallBtn;
  document.getElementById("settingsSummary").textContent = UI.settings;

  let activeTabTitle = "";

  function setFeedback(msg, kind = "") {
    feedbackMsg.textContent = msg;
    feedbackMsg.className = `feedback ${kind}`.trim();
  }

  async function refreshHealth() {
    const res = await chrome.runtime.sendMessage({ type: "GHUB_HEALTH" });
    if (res && res.ok) {
      statusDot.className = "status-dot online";
      statusText.textContent = UI.online(res.device_name, res.storage_mode);
      unreadBadge.textContent = UI.inbox(res.unread_count);
      if (res.now_doc_url) {
        nowDocLink.href = res.now_doc_url;
        nowDocLink.classList.remove("hidden");
      }
    } else {
      statusDot.className = "status-dot offline";
      statusText.textContent = UI.offline;
    }
  }

  const stored = await chrome.storage.local.get(["apiBase", "workspaceHint"]);
  if (stored.apiBase) {
    apiBaseInput.value = stored.apiBase;
  }
  if (stored.workspaceHint) {
    workspaceInput.value = stored.workspaceHint;
  }

  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (tab) {
      urlInput.value = tab.url || "";
      activeTabTitle = tab.title || "";
      if (tab.id) {
        const injected = await chrome.scripting.executeScript({
          target: { tabId: tab.id },
          func: () => (window.getSelection ? String(window.getSelection()) : ""),
        });
        if (injected && injected[0] && injected[0].result) {
          contentInput.value = String(injected[0].result).trim();
        }
      }
    }
  } catch (_err) {
    // Restricted tab URL; user can still paste or type manually
  }

  await refreshHealth();

  workspaceInput.addEventListener("change", () => {
    chrome.storage.local.set({ workspaceHint: workspaceInput.value.trim() });
  });

  copyNowBtn.addEventListener("click", async () => {
    const res = await chrome.runtime.sendMessage({ type: "GHUB_GET_CONTEXT" });
    if (res && res.ok && res.entries && res.entries.length > 0) {
      const e = res.entries[0];
      const text = [
        "<antigravity_context>",
        `[Antigravity — ${e.workspace_name} (${e.timestamp})]`,
        e.user_goal ? `Recent Context: ${e.user_goal}` : "",
        e.modified_files && e.modified_files.length ? `Files: ${e.modified_files.join(", ")}` : "",
        e.summary_points && e.summary_points.length ? `Progress: ${e.summary_points.join(" | ")}` : "",
        "</antigravity_context>",
      ]
        .filter(Boolean)
        .join("\n");
      await navigator.clipboard.writeText(text);
      setFeedback(UI.copiedNowOk, "ok");
    } else {
      setFeedback(UI.copiedNowErr, "err");
    }
  });

  fillClipBtn.addEventListener("click", async () => {
    const res = await chrome.runtime.sendMessage({ type: "GHUB_GET_CLIPBOARD" });
    if (res && res.ok && res.text && res.text.trim()) {
      contentInput.value = res.text.trim();
      setFeedback(UI.clipLoadedOk, "ok");
    } else {
      setFeedback(UI.clipEmptyErr, "err");
    }
  });

  document.addEventListener("keydown", (ev) => {
    if ((ev.ctrlKey || ev.metaKey) && ev.key === "Enter" && !sendBtn.disabled) {
      ev.preventDefault();
      sendBtn.click();
    }
  });

  sendBtn.addEventListener("click", async () => {
    const content = contentInput.value.trim();
    const note = noteInput.value.trim();
    const sourceUrl = urlInput.value.trim();
    const workspaceHint = workspaceInput.value.trim();

    if (!content && !note && !sourceUrl) {
      setFeedback(UI.emptyErr, "err");
      return;
    }

    await chrome.storage.local.set({ workspaceHint });
    sendBtn.disabled = true;
    try {
      const res = await chrome.runtime.sendMessage({
        type: "GHUB_PUSH_INBOX",
        payload: {
          content: content || sourceUrl,
          note,
          title: activeTabTitle,
          source_url: sourceUrl,
          source_surface: "chrome_popup",
          workspace_hint: workspaceHint,
        },
      });
      if (res && res.ok) {
        unreadBadge.textContent = UI.inbox(res.unread_count);
        contentInput.value = "";
        noteInput.value = "";
        setFeedback(UI.sentOk, "ok");
      } else {
        setFeedback((res && res.error) || "Failed to send.", "err");
      }
    } finally {
      sendBtn.disabled = false;
    }
  });

  recallBtn.addEventListener("click", async () => {
    recallBtn.disabled = true;
    try {
      const res = await chrome.runtime.sendMessage({ type: "GHUB_RECALL" });
      if (res && res.ok && res.recalled && res.note) {
        contentInput.value = res.note.content || "";
        if (res.note.source_url) {
          urlInput.value = res.note.source_url;
        }
        unreadBadge.textContent = UI.inbox(res.unread_count);
        setFeedback(UI.recalledOk, "ok");
      } else if (res && res.ok) {
        setFeedback(UI.recallEmpty, "");
      } else {
        setFeedback((res && res.error) || "Recall failed.", "err");
      }
    } finally {
      recallBtn.disabled = false;
    }
  });

  saveSettingsBtn.addEventListener("click", async () => {
    const cleanBase = apiBaseInput.value.trim().replace(/\/+$/, "");
    await chrome.storage.local.set({ apiBase: cleanBase, authToken: "" });
    setFeedback("Endpoint updated; re-checking daemon…", "ok");
    await refreshHealth();
  });
});
