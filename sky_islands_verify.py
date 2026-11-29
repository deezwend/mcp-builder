#!/usr/bin/env python3
"""Compare the world against sky_out pass files (block ids only; server-computed props ignored).

  python sky_islands_verify.py            # report
  python sky_islands_verify.py --fixfile  # also write sky_out/fix_<pass>.json lists of missing blocks
"""
import json
import os
import sys
import time
import urllib.request
from collections import Counter, defaultdict

URL = "http://127.0.0.1:25590/mcp"
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "sky_out")


def rpc(name, args, timeout=300):
    data = json.dumps({"jsonrpc": "2.0", "id": int(time.time() * 1000), "method": "tools/call",
                       "params": {"name": name, "arguments": args}}).encode()
    req = urllib.request.Request(URL, data=data, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        obj = json.loads(r.read().decode())
    c = obj.get("result", {}).get("content", [])
    t = c[0].get("text", "") if c else ""
    return json.loads(t)


def bid(st):
    return st.split("[")[0].split("{")[0].replace("minecraft:", "")


def main():
    plan = json.load(open(os.path.join(OUT, "plan.json")))["plan"]
    exp = {}
    src = {}
    for step in plan:
        for x, y, z, s in json.load(open(os.path.join(OUT, step["file"]))):
            exp[(x, y, z)] = s
            src[(x, y, z)] = step["file"]
    xs = [k[0] for k in exp]
    ys = [k[1] for k in exp]
    zs = [k[2] for k in exp]
    X0, X1, Y0, Y1, Z0, Z1 = min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)
    S = 32
    boxes = defaultdict(list)
    for k in exp:
        boxes[((k[0] - X0) // S, (k[1] - Y0) // S, (k[2] - Z0) // S)].append(k)
    bad = Counter()
    samples = defaultdict(list)
    missing_by_pass = defaultdict(list)
    ok = 0
    unloaded = 0
    for n, ((bx, by, bz), keys) in enumerate(sorted(boxes.items())):
        fx, fy, fz = X0 + bx * S, Y0 + by * S, Z0 + bz * S
        tx, ty, tz = min(X1, fx + S - 1), min(Y1, fy + S - 1), min(Z1, fz + S - 1)
        r = rpc("scan_region", {"from": [fx, fy, fz], "to": [tx, ty, tz], "include_tags": False,
                                "include_entities": False})
        pal = r["palette"]
        names = []
        for p in pal:
            if isinstance(p, dict):
                names.append(p.get("state") or p.get("block") or "?")
            else:
                names.append(str(p))
        layers = r["layers"]
        for k in keys:
            x, y, z = k
            row = layers[y - fy][z - fz]
            vals = row.split() if isinstance(row, str) else row
            v = vals[x - fx]
            if v == "?":
                unloaded += 1
                continue
            got = names[int(v)]
            want = exp[k]
            gb, wb = bid(got), bid(want)
            same = gb == wb
            if not same and wb == "water" and "waterlogged=true" in got:
                same = True
            if not same and {gb, wb} <= {"grass_block", "dirt"}:
                same = True        # grass under leaves turns to dirt
            if not same and wb in ("cave_vines", "cave_vines_plant") and gb in ("cave_vines", "cave_vines_plant"):
                same = True
            if same:
                ok += 1
            else:
                bad[(wb, gb)] += 1
                if len(samples[(wb, gb)]) < 4:
                    samples[(wb, gb)].append(k)
                if gb in ("air", "cave_air", "void_air"):
                    missing_by_pass[src[k]].append([x, y, z, want])
        if n % 10 == 0:
            print("box", n, "/", len(boxes), "ok", ok, "bad", sum(bad.values()), flush=True)
    print("TOTAL expected", len(exp), "ok", ok, "bad", sum(bad.values()), "unloaded", unloaded)
    for (wb, gb), c in bad.most_common(40):
        print("  want %-22s got %-22s %6d  e.g. %s" % (wb, gb, c, samples[(wb, gb)]))
    if "--fixfile" in sys.argv:
        for f, lst in missing_by_pass.items():
            fn = os.path.join(OUT, "fix_" + f)
            json.dump(lst, open(fn, "w"))
            print("wrote", fn, len(lst))


if __name__ == "__main__":
    main()
