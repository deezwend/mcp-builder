#!/usr/bin/env python3
"""Send sky_out pass files to the MCP Builder mod in order (place_blocks, replace filter from plan.json).

  python sky_islands_send.py                    # everything
  python sky_islands_send.py --box x0,x1,z0,z1  # only blocks inside these boxes (repeatable)
  python sky_islands_send.py --skip-box ...     # everything except these boxes
  python sky_islands_send.py --from 5           # start at plan step 5 (1-based)
  python sky_islands_send.py --only 18          # one step
"""
import json
import os
import sys
import time
import urllib.request

URL = "http://127.0.0.1:25590/mcp"
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "sky_out")
LOG = os.path.join(OUT, "send_log.txt")


def rpc(name, args, timeout=600):
    data = json.dumps({"jsonrpc": "2.0", "id": int(time.time() * 1000), "method": "tools/call",
                       "params": {"name": name, "arguments": args}}).encode()
    req = urllib.request.Request(URL, data=data, headers={"Content-Type": "application/json"}, method="POST")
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


def log(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(time.strftime("%H:%M:%S ") + s + "\n")


def parse_boxes(flag):
    out = []
    for i, a in enumerate(sys.argv):
        if a == flag:
            out.append(tuple(int(v) for v in sys.argv[i + 1].split(",")))
    return out


def inside(b, boxes):
    return any(x0 <= b[0] <= x1 and z0 <= b[2] <= z1 for (x0, x1, z0, z1) in boxes)


def wait_done(t0):
    while True:
        st = rpc("build_status", {"wait_seconds": 100}, timeout=160)
        if isinstance(st, dict) and not st.get("running") and not st.get("queued_jobs"):
            return st
        if isinstance(st, dict):
            prog = {k: st.get(k) for k in ("commands_sent", "commands_total", "succeeded", "failed") if k in st}
            log("   ... running", round(time.time() - t0), "s", json.dumps(prog)[:300])


def main():
    plan = json.load(open(os.path.join(OUT, "plan.json")))["plan"]
    boxes = parse_boxes("--box")
    skip = parse_boxes("--skip-box")
    start = 1
    only = None
    if "--from" in sys.argv:
        start = int(sys.argv[sys.argv.index("--from") + 1])
    if "--only" in sys.argv:
        only = int(sys.argv[sys.argv.index("--only") + 1])
    log("=== send start", time.ctime(), "boxes", boxes, "skip", skip, "from", start, "only", only)
    for i, step in enumerate(plan, 1):
        if i < start or (only is not None and i != only):
            continue
        blocks = json.load(open(os.path.join(OUT, step["file"])))
        if boxes:
            blocks = [b for b in blocks if inside(b, boxes)]
        if skip:
            blocks = [b for b in blocks if not inside(b, skip)]
        if not blocks:
            log("step", i, step["file"], "nothing to send")
            continue
        N = 90000
        for k in range(0, len(blocks), N):
            part = blocks[k:k + N]
            t0 = time.time()
            res = rpc("place_blocks", {"blocks": part, "replace_filter": step["replace_filter"],
                                       "auto_connect": False})
            log("step", i, step["file"], "sent", len(part), json.dumps(res, ensure_ascii=False)[:300])
            st = wait_done(t0)
            log("   done", round(time.time() - t0, 1), "s", json.dumps(st, ensure_ascii=False)[:600])
        try:
            u = rpc("undo", {"list": True})
            log("   undo top", json.dumps(u.get("history", [])[:1]))
        except Exception as e:
            log("   undo list failed", e)
    log("=== send end", time.ctime())


if __name__ == "__main__":
    main()
