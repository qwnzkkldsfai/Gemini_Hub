"""Standard Model Context Protocol (MCP) Server over stdio.

Exposes `save_handoff`, `get_now_context`, and `list_inbox` (plus `recall_inbox`)
using zero-dependency JSON-RPC 2.0 stdio transport compatible with MCP 2024-11-05+,
so Gemini Desktop, Claude Code, Cursor, and Antigravity can connect out-of-the-box.
"""

from __future__ import annotations

import json
import sys
from typing import Any

from gemini_hub import __version__
from gemini_hub.config import HubConfig
from gemini_hub.gdocs_writer import GDocsWhiteboardWriter, build_google_services
from gemini_hub.storage import RegistryManager, create_storage_backend
from gemini_hub.storage.local_sync import utc_now_iso
from gemini_hub.storage.registry import normalize_workspace_key
from gemini_hub.summarizer import HandoffEntry, format_handoff_entry_markdown

MCP_PROTOCOL_VERSION = "2024-11-05"

MCP_TOOLS_SPEC: list[dict[str, Any]] = [
    {
        "name": "save_handoff",
        "description": (
            "Save a context handoff note to Gemini Hub: either push a note into the Antigravity "
            "inbox (`target='inbox'`, default for sending tasks to IDE) or update the fixed "
            "Google Docs 'Now' whiteboard (`target='whiteboard'`)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "summary": {
                    "type": "string",
                    "description": "Main handoff summary or note markdown content.",
                },
                "workspace": {
                    "type": "string",
                    "description": "Workspace / repository name (optional).",
                },
                "user_goal": {
                    "type": "string",
                    "description": "High-level user objective (optional).",
                },
                "source_url": {
                    "type": "string",
                    "description": "Optional reference URL.",
                },
                "target": {
                    "type": "string",
                    "enum": ["inbox", "whiteboard"],
                    "default": "inbox",
                    "description": "Destination: 'inbox' (for Antigravity pickup) or 'whiteboard' (Google Doc).",
                },
            },
            "required": ["summary"],
        },
    },
    {
        "name": "get_now_context",
        "description": (
            "Retrieve the latest engineering context from the Gemini Hub 'Now' rolling whiteboard "
            "(and optional project-specific history) plus its fixed Google Doc URL."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "workspace": {
                    "type": "string",
                    "description": "Optional project workspace name filter.",
                }
            },
        },
    },
    {
        "name": "list_inbox",
        "description": "List unread context notes waiting in the Gemini Hub inbox (optionally consuming them).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "consume": {
                    "type": "boolean",
                    "default": False,
                    "description": "If true, move returned notes to archive/inbox/ after reading.",
                },
                "workspace": {
                    "type": "string",
                    "description": "Optional workspace path/name filter.",
                },
            },
        },
    },
]


class GeminiHubMCPHandler:
    """Stateless/config-driven MCP tool executor and JSON-RPC 2.0 dispatcher."""

    def __init__(self, config: HubConfig | None = None) -> None:
        self._explicit_config = config

    def _cfg(self) -> HubConfig:
        return self._explicit_config or HubConfig.load()

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        args = arguments or {}
        cfg = self._cfg()
        backend = create_storage_backend(cfg)
        backend.ensure_layout()

        if name == "save_handoff":
            summary = str(args.get("summary") or "").strip()
            if not summary:
                raise ValueError("'summary' must not be empty")
            workspace = str(args.get("workspace") or "").strip()
            target = str(args.get("target") or "inbox").strip().lower()

            if target == "whiteboard":
                ws_name = normalize_workspace_key(workspace or "MCP_Session")
                now_iso = utc_now_iso()
                entry = HandoffEntry(
                    entry_id=f"{now_iso}_mcp",
                    timestamp=now_iso,
                    device_name=cfg.device_name,
                    workspace_name=ws_name,
                    conversation_id="mcp",
                    model_name="mcp-client",
                    user_goal=str(args.get("user_goal") or ""),
                    summary_points=[line.strip() for line in summary.splitlines() if line.strip()][:5],
                )
                drive_svc, docs_svc = None, None
                if cfg.token_path.is_file():
                    try:
                        drive_svc, docs_svc = build_google_services(cfg, interactive=False)
                    except Exception:
                        drive_svc, docs_svc = None, None
                writer = GDocsWhiteboardWriter(
                    state_dir=backend.state_dir,
                    drive_service=drive_svc,
                    docs_service=docs_svc,
                    rolling_window_size=cfg.rolling_window_size,
                    lang=cfg.language,
                )
                res = writer.update_handoff(entry)
                backend.save_session_archive(
                    "mcp",
                    format_handoff_entry_markdown(entry, lang=cfg.language),
                    workspace_name=ws_name,
                )
                return {
                    "target": "whiteboard",
                    "workspace": ws_name,
                    "now_doc_id": res["now_doc_id"],
                    "synced_remote": res["synced_remote"],
                }

            note = backend.push_note(
                summary,
                source_device=cfg.device_name,
                source_surface="mcp",
                source_url=str(args.get("source_url") or ""),
                workspace_hint=workspace,
            )
            return {
                "target": "inbox",
                "note_id": note.note_id,
                "created_at": note.created_at,
                "workspace_hint": note.workspace_hint,
            }

        if name == "get_now_context":
            reg = RegistryManager(backend.state_dir).load()
            writer = GDocsWhiteboardWriter(
                state_dir=backend.state_dir,
                rolling_window_size=cfg.rolling_window_size,
                lang=cfg.language,
            )
            workspace = str(args.get("workspace") or "").strip()
            if workspace:
                key = f"proj_{normalize_workspace_key(workspace)}"
                entries = writer.load_window_entries(key)
            else:
                entries = writer.load_window_entries("__now__")

            return {
                "now_doc_url": reg.now_doc_url,
                "now_doc_title": reg.now_doc_title,
                "entries": [e.to_dict() for e in entries],
            }

        if name == "list_inbox":
            consume = bool(args.get("consume", False))
            ws = str(args.get("workspace") or "").strip()
            ws_list = [ws] if ws else None
            notes = (
                backend.consume_unread_notes(workspace_paths=ws_list)
                if consume
                else backend.list_unread_notes(workspace_paths=ws_list)
            )
            return {
                "consumed": consume,
                "count": len(notes),
                "notes": [
                    {
                        "id": n.note_id,
                        "created_at": n.created_at,
                        "source_device": n.source_device,
                        "source_surface": n.source_surface,
                        "source_url": n.source_url,
                        "workspace_hint": n.workspace_hint,
                        "content": n.content,
                    }
                    for n in notes
                ],
            }

        raise ValueError(f"Unknown MCP tool: {name}")

    def handle_jsonrpc(self, message: dict[str, Any]) -> dict[str, Any] | None:
        """Process a single JSON-RPC 2.0 request/notification; return response dict or None."""
        method = str(message.get("method") or "")
        msg_id = message.get("id")
        params = message.get("params") or {}

        # Notifications have no `id` and expect no response frame
        if msg_id is None:
            return None

        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "gemini-hub", "version": __version__},
                },
            }

        if method == "ping":
            return {"jsonrpc": "2.0", "id": msg_id, "result": {}}

        if method == "tools/list":
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {"tools": MCP_TOOLS_SPEC},
            }

        if method == "tools/call":
            tool_name = str(params.get("name") or "")
            tool_args = params.get("arguments") if isinstance(params, dict) else {}
            try:
                output = self.call_tool(tool_name, tool_args if isinstance(tool_args, dict) else {})
                return {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "result": {
                        "content": [
                            {
                                "type": "text",
                                "text": json.dumps(output, indent=2, ensure_ascii=True),
                            }
                        ],
                        "isError": False,
                    },
                }
            except Exception as exc:
                return {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "result": {
                        "content": [{"type": "text", "text": f"Error: {exc}"}],
                        "isError": True,
                    },
                }

        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }


def _configure_utf8_stdio() -> None:
    """Reconfigure stdin/stdout to UTF-8 so Windows ANSI consoles never emit CP936/GBK bytes."""
    if sys.stdin is not None and hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="strict")


def run_mcp_stdio_server(config: HubConfig | None = None) -> int:
    """Run newline-delimited JSON-RPC 2.0 MCP server over stdin/stdout."""
    _configure_utf8_stdio()
    handler = GeminiHubMCPHandler(config=config)
    for raw_line in sys.stdin:
        stripped = raw_line.strip()
        if not stripped:
            continue
        try:
            req = json.loads(stripped)
            if not isinstance(req, dict):
                continue
        except json.JSONDecodeError:
            err = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "Parse error"},
            }
            sys.stdout.write(json.dumps(err) + "\n")
            sys.stdout.flush()
            continue

        resp = handler.handle_jsonrpc(req)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=True) + "\n")
            sys.stdout.flush()
    return 0
