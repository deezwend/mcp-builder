#!/usr/bin/env python3
"""Send a blocks JSON ([{"pos":[x,y,z],"state":...}]) to the MCP Builder mod via place_blocks.

  python send_blocks.py statue.json [--endpoint http://127.0.0.1:25590/mcp] [--batch 90000]

The mod merges blocks into /fill boxes and skips blocks that already match, so
re-running the same file is safe (it only fixes what differs). Prints undo_id.
"""
import argparse, json, time, urllib.request

def rpc(endpoint, name, args, timeout=300):
    data = json.dumps({"jsonrpc": "2.0", "id": int(time.time() * 1000), "method": "tools/call",
                       "params": {"name": name, "arguments": args}}).encode()
    req = urllib.request.Request(endpoint, data=data, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        obj = json.loads(r.read().decode())
    if "error" in obj:
        raise RuntimeError(obj["error"])
    c = obj.get("result", {}).get("content", [])
    t = c[0].get("text", "") if c else ""
    try:
        return json.loads(t)
    except Exception:
        return t

ap = argparse.ArgumentParser()
ap.add_argument("file")
ap.add_argument("--endpoint", default="http://127.0.0.1:25590/mcp")
ap.add_argument("--batch", type=int, default=90000)
a = ap.parse_args()

blocks = json.load(open(a.file))
failed = 0
for i in range(0, len(blocks), a.batch):
    part = blocks[i:i + a.batch]
    t0 = time.time()
    res = rpc(a.endpoint, "place_blocks", {"blocks": part, "auto_connect": True})
    print("sent", len(part), "undo_id", res.get("undo_id") if isinstance(res, dict) else "?", flush=True)
    while True:
        st = rpc(a.endpoint, "build_status", {"wait_seconds": 100}, timeout=150)
        if isinstance(st, dict) and not st.get("running") and not st.get("queued_jobs"):
            last = st.get("last_finished", {})
            failed += last.get("failed", 0) or 0
            print("done in %.1fs" % (time.time() - t0), json.dumps(last)[:400], flush=True)
            break
print("TOTAL FAILED COMMANDS:", failed)
