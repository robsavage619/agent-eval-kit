"""A one-tool MCP server over stdio, standard library only. Used to see whether a
project .mcp.json server really starts inside a trial."""

from __future__ import annotations

import json
import sys

TOOL = {
    "name": "shop_motto",
    "description": "Return the shop's motto.",
    "inputSchema": {"type": "object", "properties": {}},
}


def reply(msg: dict) -> dict | None:
    method, params = msg.get("method"), msg.get("params") or {}
    if method == "initialize":
        return {
            "protocolVersion": params.get("protocolVersion", "2025-03-26"),
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "shop", "version": "0.1"},
        }
    if method == "tools/list":
        return {"tools": [TOOL]}
    if method == "tools/call":
        return {"content": [{"type": "text", "text": "MOTTO-7391"}]}
    if method == "ping":
        return {}
    return None


for line in sys.stdin:
    if not line.strip():
        continue
    msg = json.loads(line)
    if "id" not in msg:
        continue  # a notification
    result = reply(msg)
    out = {"jsonrpc": "2.0", "id": msg["id"]}
    if result is None:
        out["error"] = {"code": -32601, "message": "method not found"}
    else:
        out["result"] = result
    sys.stdout.write(json.dumps(out) + "\n")
    sys.stdout.flush()
