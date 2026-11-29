"use strict";

(() => {
  const BTN_ATTR = "data-gemini-hub-injected";
  const STYLE_ID = "gemini-hub-companion-styles";
  const isZh = (document.documentElement.lang || navigator.language || "")
    .toLowerCase()
    .startsWith("zh");

  const LABELS = isZh
    ? {
        send: "⚡ 投递到 Hub",
        sending: "⏳ 投递中…",
        sent: "✓ 已送达 Antigravity",
        failed: "⚠ 守护进程未启动",
        reloadTab: "↻ 扩展已更新，请按 F5 刷新本页",
        fabTitle: "将该条 Gemini 回复投递至本地 Antigravity 收件箱",
        slashHint: "⚡ 按 Tab 将 /hub 本地秒级展开为最新 Antigravity 进展",
        slashEmpty: "⚠ 本地暂无已同步进展（可先在 Antigravity 完成一轮对话）",
      }
    : {
        send: "⚡ Send to Hub",
        sending: "⏳ Sending…",
        sent: "✓ Sent to Antigravity",
        failed: "⚠ Daemon offline",
        reloadTab: "↻ Extension reloaded — refresh tab (F5)",
        fabTitle: "Send this Gemini response to local Antigravity inbox",
        slashHint: "⚡ Press Tab to expand /hub with latest Antigravity context (0ms)",
        slashEmpty: "⚠ No synced Antigravity context yet",
      };

  function injectStyles() {
    if (document.getElementById(STYLE_ID)) {
      return;
    }
    const style = document.createElement("style");
    style.id = STYLE_ID;
    style.textContent = `
      .ghub-inline-btn {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        gap: 4px;
        height: 28px;
        margin-left: auto;
        padding: 0 11px;
        border-radius: 999px;
        border: 1px solid rgba(128, 134, 139, 0.34);
        background: rgba(26, 115, 232, 0.08);
        color: inherit;
        font-family: inherit;
        font-size: 12px;
        font-weight: 500;
        line-height: 1;
        white-space: nowrap;
        flex-shrink: 0;
        align-self: center;
        cursor: pointer;
        transition: background 0.16s ease, border-color 0.16s ease, transform 0.1s ease;
      }
      .ghub-inline-btn:hover {
        background: rgba(26, 115, 232, 0.18);
        border-color: rgba(26, 115, 232, 0.55);
      }
      .ghub-inline-btn:active {
        transform: scale(0.97);
      }
      .ghub-inline-btn[data-state="sent"] {
        background: rgba(16, 185, 129, 0.16);
        border-color: rgba(16, 185, 129, 0.55);
      }
      .ghub-inline-btn[data-state="error"] {
        background: rgba(239, 68, 68, 0.15);
        border-color: rgba(239, 68, 68, 0.55);
      }
      @media (prefers-color-scheme: dark) {
        .ghub-inline-btn {
          background: rgba(138, 180, 248, 0.12);
          border-color: rgba(138, 180, 248, 0.3);
        }
        .ghub-inline-btn:hover {
          background: rgba(138, 180, 248, 0.24);
        }
      }
      .ghub-slash-toast {
        position: fixed;
        bottom: 96px;
        left: 50%;
        transform: translateX(-50%);
        z-index: 99999;
        display: inline-flex;
        align-items: center;
        gap: 6px;
        padding: 6px 14px;
        border-radius: 999px;
        border: 1px solid rgba(37, 99, 235, 0.45);
        background: rgba(15, 23, 42, 0.9);
        color: #f8fafc;
        font-size: 12px;
        font-weight: 500;
        cursor: pointer;
        box-shadow: 0 4px 16px rgba(0, 0, 0, 0.2);
      }
      .ghub-slash-toast.hidden {
        display: none;
      }
    `;
    (document.head || document.documentElement).appendChild(style);
  }

  function extractMarkdownFromNode(container) {
    if (!container) {
      return "";
    }
    const clone = container.cloneNode(true);
    clone
      .querySelectorAll(
        `[${BTN_ATTR}], message-actions, .message-actions, .response-container-footer, .ghub-inline-btn, button, mat-icon`
      )
      .forEach((el) => el.remove());

    clone.querySelectorAll("pre").forEach((pre) => {
      const code = pre.querySelector("code");
      const rawCode = (code ? code.innerText : pre.innerText) || "";
      pre.textContent = `\n\`\`\`\n${rawCode.trim()}\n\`\`\`\n`;
    });

    return (clone.innerText || clone.textContent || "").replace(/\n{3,}/g, "\n\n").trim();
  }

  function findResponseContainer(node) {
    const selectors = [
      "model-response",
      "[data-message-author-role='model']",
      ".response-container",
      "article",
    ];
    for (const sel of selectors) {
      const match = node.closest(sel);
      if (match) {
        return match;
      }
    }
    return node.parentElement || document.body;
  }

  function isElementVisible(el) {
    if (!el || el.hidden) {
      return false;
    }
    const cs = window.getComputedStyle(el);
    if (cs.display === "none" || cs.visibility === "hidden" || cs.opacity === "0") {
      return false;
    }
    return el.getClientRects().length > 0;
  }

  function getVisibleNativeActionButtons(scopeEl) {
    if (!scopeEl) {
      return [];
    }
    return Array.from(scopeEl.querySelectorAll(`button:not([${BTN_ATTR}])`)).filter(
      isElementVisible
    );
  }

  function isHorizontalActionRow(el) {
    if (!el || el.nodeType !== 1) {
      return false;
    }
    if (getVisibleNativeActionButtons(el).length < 2) {
      return false;
    }
    const cs = window.getComputedStyle(el);
    const isFlex = cs.display === "flex" || cs.display === "inline-flex";
    const isRow = !cs.flexDirection || cs.flexDirection.startsWith("row");
    return isFlex && isRow;
  }

  function pickCompletedToolbarRow(respNode) {
    // Strictly inspect the footer / <message-actions> zone — NEVER thought-toggle headers
    // or inline citation chips inside the streaming body.
    // While Gemini is still thinking/streaming, native action buttons (Thumb/Copy/More)
    // are not rendered or visible yet; returning null prevents premature left-aligned pills!
    const footerZone =
      respNode.querySelector("message-actions, .message-actions") ||
      respNode.querySelector(".response-container-footer");

    if (!footerZone) {
      // Fallback if DOM tags change in future: require an explicit visible Copy button
      const copyFallback = respNode.querySelector(
        "button[data-test-id='copy-button'], button[aria-label*='Copy' i], button[aria-label*='复制']"
      );
      if (!copyFallback || !isElementVisible(copyFallback)) {
        return null;
      }
      let cur = copyFallback.parentElement;
      while (cur && cur !== respNode) {
        if (isHorizontalActionRow(cur)) {
          return cur;
        }
        cur = cur.parentElement;
      }
      return null;
    }

    const visibleBtns = getVisibleNativeActionButtons(footerZone);
    if (visibleBtns.length < 2) {
      // Streaming / thinking in progress — wait until Gemini renders its action toolbar
      return null;
    }

    // Prefer the outer horizontal flex bar inside <message-actions> / footer so `margin-left: auto`
    // docks the pill all the way to the far right edge (matching completed responses).
    let bestRow = null;
    let cur = visibleBtns[0].parentElement;
    const stopAt = footerZone.parentElement || respNode;
    while (cur && cur !== stopAt) {
      if (isHorizontalActionRow(cur)) {
        bestRow = cur;
      }
      cur = cur.parentElement;
    }
    return bestRow;
  }

  function createSendButton(getResponseText) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "ghub-inline-btn";
    btn.setAttribute(BTN_ATTR, "1");
    btn.textContent = LABELS.send;
    btn.title = LABELS.fabTitle;

    btn.addEventListener("click", async (ev) => {
      ev.preventDefault();
      ev.stopPropagation();
      const text = getResponseText();
      if (!text) {
        return;
      }
      btn.disabled = true;
      btn.textContent = LABELS.sending;

      try {
        const stored = await chrome.storage.local.get(["workspaceHint"]);
        const resp = await chrome.runtime.sendMessage({
          type: "GHUB_PUSH_INBOX",
          payload: {
            content: text,
            title: document.title || "Gemini Web",
            source_url: window.location.href,
            source_surface: "gemini_web_button",
            workspace_hint: stored.workspaceHint || "",
          },
        });
        if (resp && resp.ok) {
          btn.dataset.state = "sent";
          btn.textContent = LABELS.sent;
        } else {
          btn.dataset.state = "error";
          btn.textContent = LABELS.failed;
        }
      } catch (err) {
        btn.dataset.state = "error";
        const msg = err && err.message ? String(err.message) : "";
        if (!chrome.runtime || !chrome.runtime.id || msg.includes("Extension context invalidated")) {
          btn.textContent = LABELS.reloadTab;
        } else {
          btn.textContent = LABELS.failed;
        }
      } finally {
        setTimeout(() => {
          btn.disabled = false;
          delete btn.dataset.state;
          btn.textContent = LABELS.send;
        }, 2200);
      }
    });

    return btn;
  }

  function scanAndInject() {
    try {
      injectStyles();
      const responseBlocks = new Set();
      document
        .querySelectorAll("model-response, [data-message-author-role='model'], .response-container")
        .forEach((el) => responseBlocks.add(findResponseContainer(el)));

      if (responseBlocks.size === 0) {
        document
          .querySelectorAll("message-actions, button[aria-label*='Copy' i], button[aria-label*='复制']")
          .forEach((el) => responseBlocks.add(findResponseContainer(el)));
      }

      responseBlocks.forEach((respNode) => {
        if (!respNode) {
          return;
        }
        const targetRow = pickCompletedToolbarRow(respNode);
        const existingBtns = respNode.querySelectorAll(`[${BTN_ATTR}]`);

        // If response is currently thinking/streaming (no completed toolbar yet),
        // ensure no premature or stale pill is shown.
        if (!targetRow) {
          existingBtns.forEach((b) => b.remove());
          return;
        }

        if (existingBtns.length === 1 && existingBtns[0].parentElement === targetRow) {
          return;
        }
        existingBtns.forEach((b) => b.remove());

        const btn = createSendButton(() => extractMarkdownFromNode(respNode));
        targetRow.appendChild(btn);
      });
    } catch (_err) {
      // Never break host page even if Gemini DOM undergoes major changes
    }
  }

  let rafScheduled = false;
  const observer = new MutationObserver(() => {
    if (rafScheduled) {
      return;
    }
    rafScheduled = true;
    requestAnimationFrame(() => {
      rafScheduled = false;
      scanAndInject();
    });
  });

  // `/hub` zero-latency local expander inside Gemini prompt input box (`Tab` or click chip)
  let slashToastEl = null;

  function formatContextBlock(entries) {
    if (!entries || entries.length === 0) {
      return "";
    }
    const latest = entries[0];
    const lines = [
      "<antigravity_context>",
      `[Antigravity Context — ${latest.workspace_name} @ ${latest.timestamp}]`,
    ];
    if (latest.user_goal) {
      lines.push(`Recent Context: ${latest.user_goal}`);
    }
    if (latest.modified_files && latest.modified_files.length) {
      lines.push(`Files: ${latest.modified_files.join(", ")}`);
    }
    if (latest.summary_points && latest.summary_points.length) {
      lines.push(`Progress: ${latest.summary_points.join(" | ")}`);
    }
    if (latest.focus_points && latest.focus_points.length) {
      lines.push(`Focus: ${latest.focus_points.join(" | ")}`);
    }
    lines.push("</antigravity_context>");
    return lines.join("\n") + "\n\n";
  }

  function findActiveEditor() {
    const active = document.activeElement;
    if (active && (active.isContentEditable || active.tagName === "TEXTAREA")) {
      return active;
    }
    return document.querySelector(
      "rich-textarea [contenteditable='true'], div.ql-editor[contenteditable='true'], [role='textbox'][contenteditable='true']"
    );
  }

  function ensureSlashToast() {
    if (slashToastEl) {
      return slashToastEl;
    }
    slashToastEl = document.createElement("div");
    slashToastEl.className = "ghub-slash-toast hidden";
    slashToastEl.textContent = LABELS.slashHint;
    slashToastEl.addEventListener("mousedown", (ev) => {
      ev.preventDefault();
      expandSlashHubInEditor();
    });
    (document.body || document.documentElement).appendChild(slashToastEl);
    return slashToastEl;
  }

  async function expandSlashHubInEditor() {
    const editor = findActiveEditor();
    if (!editor) {
      return false;
    }
    const res = await chrome.runtime.sendMessage({ type: "GHUB_GET_CONTEXT" });
    if (!res || !res.ok || !res.entries || res.entries.length === 0) {
      const toast = ensureSlashToast();
      toast.textContent = LABELS.slashEmpty;
      setTimeout(() => toast.classList.add("hidden"), 2000);
      return false;
    }
    const block = formatContextBlock(res.entries);
    const currentText = (editor.innerText || editor.value || "").replace(/(^|\s)\/hub(\s|$)/i, "$1");
    const nextText = `${block}${currentText.trimStart()}`;

    editor.focus();
    if (editor.tagName === "TEXTAREA") {
      editor.value = nextText;
      editor.dispatchEvent(new Event("input", { bubbles: true }));
    } else {
      // Preserve Undo stack & Angular Quill state via execCommand fallback to textContent
      document.execCommand("selectAll", false, null);
      if (!document.execCommand("insertText", false, nextText)) {
        editor.textContent = nextText;
        editor.dispatchEvent(new InputEvent("input", { bubbles: true, data: nextText }));
      }
    }
    if (slashToastEl) {
      slashToastEl.classList.add("hidden");
    }
    return true;
  }

  document.addEventListener(
    "input",
    () => {
      const editor = findActiveEditor();
      if (!editor) {
        return;
      }
      const txt = editor.innerText || editor.value || "";
      const toast = ensureSlashToast();
      if (/(^|\s)\/hub(\s|$)/i.test(txt)) {
        toast.textContent = LABELS.slashHint;
        toast.classList.remove("hidden");
      } else {
        toast.classList.add("hidden");
      }
    },
    true
  );

  document.addEventListener(
    "keydown",
    (ev) => {
      if (ev.key !== "Tab" || !slashToastEl || slashToastEl.classList.contains("hidden")) {
        return;
      }
      const editor = findActiveEditor();
      if (!editor) {
        return;
      }
      const txt = editor.innerText || editor.value || "";
      if (/(^|\s)\/hub(\s|$)/i.test(txt)) {
        ev.preventDefault();
        ev.stopPropagation();
        expandSlashHubInEditor();
      }
    },
    true
  );

  if (document.body) {
    scanAndInject();
    observer.observe(document.body, { childList: true, subtree: true });
  } else {
    window.addEventListener("DOMContentLoaded", () => {
      scanAndInject();
      if (document.body) {
        observer.observe(document.body, { childList: true, subtree: true });
      }
    });
  }
})();
