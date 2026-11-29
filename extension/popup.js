"use strict";

document.addEventListener("DOMContentLoaded", async () => {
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

  let activeTabTitle = "";

  function setFeedback(msg, kind = "") {
    feedbackMsg.textContent = msg;
    feedbackMsg.className = `feedback ${kind}`.trim();
  }

  async function refreshHealth() {
    const res = await chrome.runtime.sendMessage({ type: "GHUB_HEALTH" });
    if (res && res.ok) {
      statusDot.className = "status-dot online";
      statusText.textContent = `Connected · ${res.device_name} (${res.storage_mode})`;
      unreadBadge.textContent = `Inbox: ${res.unread_count}`;
      if (res.now_doc_url) {
        nowDocLink.href = res.now_doc_url;
        nowDocLink.classList.remove("hidden");
      }
    } else {
      statusDot.className = "status-dot offline";
      statusText.textContent = "Offline · Run `gemini-hub daemon`";
    }
  }

  // Load stored preferences
  const stored = await chrome.storage.local.get(["apiBase", "workspaceHint"]);
  if (stored.apiBase) {
    apiBaseInput.value = stored.apiBase;
  }
  if (stored.workspaceHint) {
    workspaceInput.value = stored.workspaceHint;
  }

  // Pre-fill active tab URL & selected text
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
    // Restricted tab URL; user can still type/paste manually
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
      setFeedback("Copied latest Antigravity context to clipboard!", "ok");
    } else {
      setFeedback("No synced Antigravity context available yet.", "err");
    }
  });

  fillClipBtn.addEventListener("click", async () => {
    const res = await chrome.runtime.sendMessage({ type: "GHUB_GET_CLIPBOARD" });
    if (res && res.ok && res.text && res.text.trim()) {
      contentInput.value = res.text.trim();
      setFeedback("Loaded copied Sidebar reply (+ current tab URL ready)!", "ok");
    } else {
      setFeedback("Clipboard is empty.", "err");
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
      setFeedback("Enter or select some context first.", "err");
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
        unreadBadge.textContent = `Inbox: ${res.unread_count}`;
        contentInput.value = "";
        noteInput.value = "";
        setFeedback("Sent to Antigravity inbox!", "ok");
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
        unreadBadge.textContent = `Inbox: ${res.unread_count}`;
        setFeedback("Recalled latest unread note back into editor.", "ok");
      } else if (res && res.ok) {
        setFeedback("No unread notes left in inbox to recall.", "");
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
