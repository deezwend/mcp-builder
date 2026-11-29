import json, collections
exec(open('rebel_base_send.py', encoding='utf-8').read().split('if sys.argv[1]')[0])
want = {}
for n in ("solid", "detail", "water"):
    for b in json.load(open("rebel_base_%s.json" % n)): want[tuple(b["pos"])] = b["state"]
have = {}
for x in range(916, 1080, 41):
    for z in range(158, 267, 28):
        for y0, y1 in ((90, 116), (117, 143)):
            r = rpc("scan_region", {"from": [x, y0, z], "to": [min(x+40, 1079), y1, min(z+27, 266)], "include_entities": False})
            names = [p["state"] for p in r["palette"]]
            ox, oy, oz = r["origin"]
            for dy, layer in enumerate(r["layers"]):
                for dz, row in enumerate(layer):
                    cells = row.replace(",", " ").split() if isinstance(row, str) else row
                    for dx, c in enumerate(cells): have[ox+dx, oy+dy, oz+dz] = names[int(c)]
base = lambda s: s.split("[")[0]
bad = [(p, s, have.get(p)) for p, s in want.items() if base(have.get(p, "?")) != base(s)]
print("planned", len(want), "mismatch", len(bad))
print(collections.Counter((base(s), base(h or "?")) for _, s, h in bad).most_common(25))
for row in bad[:15]: print(row)
