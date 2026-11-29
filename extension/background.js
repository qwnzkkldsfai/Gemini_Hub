"use strict";

const DEFAULT_API_BASE = "http://127.0.0.1:18765";
const MENU_ID = "gemini-hub-send-selection";

async function getSettings() {
  const stored = await chrome.storage.local.get(["apiBase", "authToken", "workspaceHint"]);
  return {
    apiBase: (stored.apiBase || DEFAULT_API_BASE).replace(/\/+$/, ""),
    authToken: stored.authToken || "",
    workspaceHint: stored.workspaceHint || "",
  };
}

async function fetchWithTimeout(url, options = {}, timeoutMs = 2500) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(url, { ...options, signal: controller.signal });
  } finally {
    clearTimeout(timer);
  }
}

async function ensureHandshakeToken(apiBase, forceRefresh = false) {
  const stored = await chrome.storage.local.get(["authToken"]);
  if (stored.authToken && !forceRefresh) {
    return stored.authToken;
  }
  const resp = await fetchWithTimeout(`${apiBase}/api/v1/handshake`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Gemini-Hub-Client": "mv3-extension",
    },
    body: "{}",
  });
  if (!resp.ok) {
    throw new Error(`Daemon handshake failed (HTTP ${resp.status})`);
  }
  const data = await resp.json();
  if (data && data.token) {
    await chrome.storage.local.set({ authToken: data.token });
    return data.token;
  }
  throw new Error("Daemon did not return an auth token");
}

async function callDaemon(path, method = "GET", payload = null) {
  const { apiBase } = await getSettings();
  if (path === "/api/v1/health") {
    const resp = await fetchWithTimeout(`${apiBase}${path}`, { method: "GET" }, 1500);
    return await resp.json();
  }

  let token = await ensureHandshakeToken(apiBase, false);
  const doFetch = async (bearer) =>
    fetchWithTimeout(`${apiBase}${path}`, {
      method,
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${bearer}`,
        "X-Gemini-Hub-Client": "mv3-extension",
      },
      body: payload ? JSON.stringify(payload) : undefined,
    });

  let resp = await doFetch(token);
  if (resp.status === 401) {
    token = await ensureHandshakeToken(apiBase, true);
    resp = await doFetch(token);
  }
  const data = await resp.json();
  if (!resp.ok) {
    throw new Error(data.error || `HTTP ${resp.status}`);
  }
  return data;
}

function flashBadge(text, color) {
  chrome.action.setBadgeText({ text });
  chrome.action.setBadgeBackgroundColor({ color });
  setTimeout(() => {
    chrome.action.setBadgeText({ text: "" });
  }, 2400);
}

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.removeAll(() => {
    chrome.contextMenus.create({
      id: MENU_ID,
      title: "⚡ Send to Gemini Hub (Antigravity)",
      contexts: ["selection", "page"],
    });
  });
});

chrome.contextMenus.onClicked.addListener(async (info, tab) => {
  if (info.menuItemId !== MENU_ID) {
    return;
  }
  try {
    const { workspaceHint } = await getSettings();
    const content = (info.selectionText || (tab && tab.title) || info.pageUrl || "").trim();
    await callDaemon("/api/v1/inbox", "POST", {
      content,
      title: tab ? tab.title || "" : "",
      source_url: info.pageUrl || (tab ? tab.url || "" : ""),
      source_surface: "chrome_context_menu",
      workspace_hint: workspaceHint,
    });
    flashBadge("✓", "#10b981");
  } catch (_err) {
    flashBadge("!", "#ef4444");
  }
});

chrome.commands.onCommand.addListener(async (command) => {
  if (command !== "send-selection-to-hub") {
    return;
  }
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    const clipRes = await callDaemon("/api/v1/clipboard", "GET");
    const clipText = (clipRes && clipRes.text ? String(clipRes.text) : "").trim();
    const tabUrl = tab ? tab.url || "" : "";
    const tabTitle = tab ? tab.title || "" : "";
    const { workspaceHint } = await getSettings();
    const content = clipText || tabUrl;
    if (!content) {
      return;
    }
    await callDaemon("/api/v1/inbox", "POST", {
      content,
      title: tabTitle,
      source_url: tabUrl,
      source_surface: "chrome_hotkey",
      workspace_hint: workspaceHint,
    });
    flashBadge("✓", "#10b981");
  } catch (_err) {
    flashBadge("!", "#ef4444");
  }
});

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  (async () => {
    try {
      if (!msg || !msg.type) {
        sendResponse({ ok: false, error: "Invalid message" });
        return;
      }
      if (msg.type === "GHUB_HEALTH") {
        const res = await callDaemon("/api/v1/health", "GET");
        sendResponse(res);
        return;
      }
      if (msg.type === "GHUB_PUSH_INBOX") {
        const res = await callDaemon("/api/v1/inbox", "POST", msg.payload || {});
        flashBadge("✓", "#10b981");
        sendResponse(res);
        return;
      }
      if (msg.type === "GHUB_RECALL") {
        const res = await callDaemon("/api/v1/recall", "POST", {});
        sendResponse(res);
        return;
      }
      if (msg.type === "GHUB_GET_CONTEXT") {
        const res = await callDaemon("/api/v1/context", "GET");
        sendResponse(res);
        return;
      }
      if (msg.type === "GHUB_GET_CLIPBOARD") {
        const res = await callDaemon("/api/v1/clipboard", "GET");
        sendResponse(res);
        return;
      }
      sendResponse({ ok: false, error: `Unknown message type: ${msg.type}` });
    } catch (err) {
      sendResponse({ ok: false, error: err && err.message ? err.message : String(err) });
    }
  })();
  return true;
});
