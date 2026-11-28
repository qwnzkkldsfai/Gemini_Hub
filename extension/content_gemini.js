"use strict";

(() => {
  const BTN_ATTR = "data-gemini-hub-injected";
  const HOST_MARK_ATTR = "data-gemini-hub-bound";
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
        fabTitle: "将该条 Gemini 回复投递至本地 Antigravity 收件箱",
      }
    : {
        send: "⚡ Send to Hub",
        sending: "⏳ Sending…",
        sent: "✓ Sent to Antigravity",
        failed: "⚠ Daemon offline",
        fabTitle: "Send this Gemini response to local Antigravity inbox",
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
        margin-left: 8px;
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
    `;
    (document.head || document.documentElement).appendChild(style);
  }

  function extractMarkdownFromNode(container) {
    if (!container) {
      return "";
    }
    const clone = container.cloneNode(true);
    clone
      .querySelectorAll(`[${BTN_ATTR}], message-actions, .ghub-inline-btn, button, mat-icon`)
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

  function isHorizontalActionRow(el) {
    if (!el || el.nodeType !== 1) {
      return false;
    }
    // Must contain multiple native action buttons (skipping single-icon Angular wrappers like <copy-button>)
    const nativeButtons = el.querySelectorAll(`button:not([${BTN_ATTR}])`);
    if (nativeButtons.length < 2) {
      return false;
    }
    const cs = window.getComputedStyle(el);
    const isFlex = cs.display === "flex" || cs.display === "inline-flex";
    const isRow = !cs.flexDirection || cs.flexDirection.startsWith("row");
    return isFlex && isRow;
  }

  function pickRightmostToolbarRow(respNode) {
    // Walk up from Copy / More / Thumb buttons until we hit the shared horizontal flex toolbar row,
    // so appending places our button cleanly at the far right AFTER `...` without displacing any icon.
    const anchorBtn = respNode.querySelector(
      "message-actions button[data-test-id='copy-button'], " +
        "message-actions button[aria-label*='Copy' i], " +
        "message-actions button[aria-label*='复制'], " +
        "message-actions button"
    );
    if (anchorBtn) {
      let cur = anchorBtn.parentElement;
      while (cur && cur !== respNode) {
        if (isHorizontalActionRow(cur)) {
          return cur;
        }
        cur = cur.parentElement;
      }
    }

    // Fallback: explicit buttons container inside <message-actions>
    const explicitRow = respNode.querySelector(
      "message-actions .buttons-container-v2, message-actions [class*='buttons-container']"
    );
    if (explicitRow) {
      return explicitRow;
    }

    return respNode.querySelector("message-actions, .message-actions, .response-container-footer");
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
      } catch (_err) {
        btn.dataset.state = "error";
        btn.textContent = LABELS.failed;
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
        const targetRow = pickRightmostToolbarRow(respNode);
        if (!targetRow) {
          return;
        }
        const existingBtns = respNode.querySelectorAll(`[${BTN_ATTR}]`);
        if (existingBtns.length === 1 && existingBtns[0].parentElement === targetRow) {
          return;
        }
        // Remove any misplaced or duplicate button before appending at the right end of targetRow
        existingBtns.forEach((b) => b.remove());

        respNode.setAttribute(HOST_MARK_ATTR, "1");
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
