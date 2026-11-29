"""Talking to the running MCP Builder mod from a build script (replaces the rpc/wait helpers that
each generator script used to carry)."""
from __future__ import annotations

import json
import os
import time
import urllib.request

URL = os.environ.get("MCPBUILDER_URL", "http://127.0.0.1:25590/mcp")


class ModError(RuntimeError):
    pass


def _post(method, params, timeout):
    data = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    headers = {"Content-Type": "application/json"}
    if os.environ.get("MCPBUILDER_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["MCPBUILDER_TOKEN"]
    with urllib.request.urlopen(urllib.request.Request(URL, data=data, headers=headers), timeout=timeout) as reply:
        body = json.loads(reply.read().decode())
    if body.get("error"):
        raise ModError(str(body["error"].get("message", body["error"])))
    return body["result"]


def call(tool, arguments=None, timeout=600):
    result = _post("tools/call", {"name": tool, "arguments": arguments or {}}, timeout)
    content = result.get("content") or []
    text = content[0].get("text", "") if content else ""
    if result.get("isError"):
        raise ModError(text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def require_new_mod():
    """An older mod ignores dry_run and would really build, so check before relying on it."""
    names = {t["name"] for t in _post("tools/list", {}, 15).get("tools", [])}
    if "check_walkability" not in names:
        raise ModError("this needs MCP Builder mod 0.4.0 or newer in the running game; nothing was sent")


def finish(result):
    """Wait for a build that is still being sent."""
    while isinstance(result, dict) and result.get("state") == "running":
        status = call("build_status", {"wait_seconds": 60})
        if not status.get("current") and not status.get("queued_jobs"):
            return status.get("last_finished")
        time.sleep(1)
    return result


def place(states: dict, origin=(0, 0, 0), dry_run=False, walk=None, **options):
    """Send {(x, y, z): state} through place_blocks. Local positions are added to origin.

    A dry run changes nothing and is sent whole, so connections are planned across the entire model.
    """
    blocks = [[x, y, z, state] for (x, y, z), state in sorted(states.items(), key=lambda kv: (kv[0][1], kv[0][2], kv[0][0]))]
    payload = {"origin": list(origin), **options}
    if dry_run or walk:
        require_new_mod()
    limit = 100_000
    if dry_run:
        if len(blocks) > limit:
            raise ModError(f"{len(blocks)} blocks is too much for one dry run (limit {limit})")
        if walk:
            payload["walk"] = walk
        return call("place_blocks", {**payload, "blocks": blocks, "dry_run": True})
    results = [finish(call("place_blocks", {**payload, "blocks": blocks[i:i + 6000]})) for i in range(0, len(blocks), 6000)]
    if walk:
        time.sleep(1.0)
        results.append(call("check_walkability", {**walk, "origin": list(origin)}))
    return results
