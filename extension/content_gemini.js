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
        fabTitle: "将最近一条 Gemini 回复投递至本地 Antigravity 收件箱",
      }
    : {
        send: "⚡ Send to Hub",
        sending: "⏳ Sending…",
        sent: "✓ Sent to Antigravity",
        failed: "⚠ Daemon offline",
        fabTitle: "Send latest Gemini response to local Antigravity inbox",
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
        gap: 5px;
        margin-left: 6px;
        padding: 4px 10px;
        border-radius: 999px;
        border: 1px solid rgba(128, 134, 139, 0.32);
        background: rgba(26, 115, 232, 0.08);
        color: inherit;
        font-family: inherit;
        font-size: 12px;
        font-weight: 500;
        line-height: 1.4;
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
    // Remove injected button or UI toolbars from cloned tree before extracting text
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

  function findResponseContainer(actionBar) {
    const selectors = [
      "model-response",
      "[data-message-author-role='model']",
      ".model-response-text",
      ".response-container",
      "article",
    ];
    for (const sel of selectors) {
      const match = actionBar.closest(sel);
      if (match) {
        return match;
      }
    }
    return actionBar.parentElement || document.body;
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
      // Strategy 1: Native Gemini response action bars
      const candidateBars = document.querySelectorAll(
        "message-actions, .message-actions, .response-container-footer, [class*='action-bar']"
      );
      candidateBars.forEach((bar) => {
        if (bar.querySelector(`[${BTN_ATTR}]`)) {
          return;
        }
        const respNode = findResponseContainer(bar);
        const btn = createSendButton(() => extractMarkdownFromNode(respNode));
        bar.appendChild(btn);
      });

      // Strategy 2: Resilient fallback anchored next to Copy response buttons if DOM classes change
      if (candidateBars.length === 0) {
        const copyBtns = document.querySelectorAll(
          "button[aria-label*='Copy' i], button[aria-label*='复制']"
        );
        copyBtns.forEach((copyBtn) => {
          const parent = copyBtn.parentElement;
          if (!parent || parent.querySelector(`[${BTN_ATTR}]`)) {
            return;
          }
          const respNode = findResponseContainer(parent);
          const btn = createSendButton(() => extractMarkdownFromNode(respNode));
          parent.appendChild(btn);
        });
      }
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
