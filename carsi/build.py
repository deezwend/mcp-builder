# Four shops beside the NEXUS cafe.  From the viewer (facing south), left to right:
#   eczane | lokanta | NEXUS cafe | kitapci | kirtasiye
#   python build.py                 -> dry run + checks
#   python build.py preview         -> offline pictures in preview/
#   python build.py blocks          -> place all blocks (2 undo steps)
#   python build.py deco [tag ...]  -> display entities (ecz lok ktp krt sok)
#   python build.py redeco tag ...  -> kill the tag first, then deco
import json, os, sys
import common, eczane, lokanta, kitapci, kirtasiye, sokak

SHOPS = [eczane.build(53), lokanta.build(34), kitapci.build(-20), kirtasiye.build(-39), sokak.build()]


def world_blocks(which):
    merged = {}
    for s in [SHOPS[-1]] + SHOPS[:-1]:          # buildings win over the pavement
        for (x, y, z), st in getattr(s, which).items():
            merged[(s.ox + x, common.OY + y, common.OZ + z)] = st
    return merged


def checks():
    solid = world_blocks("G")
    late = world_blocks("LATE")
    both = set(solid) & set(late)
    print("blocks: %d solid, %d attached, %d cells in both passes" % (len(solid), len(late), len(both)))
    for s in SHOPS:
        longest = max(map(len, s.CMDS + s.AFTER))
        bad = [c for c in s.CMDS + s.AFTER if not c.isprintable() or "§" in c or len(c) > 256]
        # display boxes whose centre is buried inside a full block
        buried = []
        full = ("concrete", "planks", "bricks", "_block", "log", "bookshelf", "terracotta", "quartz", "andesite")
        part = ("slab", "stairs", "pane", "carpet", "wall", "fence", "door", "bars")
        for st, x0, y0, z0, x1, y1, z1 in s.BOXES:
            c = (int((x0 + x1) / 2 // 1), int((y0 + y1) / 2 // 1), int((z0 + z1) / 2 // 1))
            b = s.get(*c)
            if b and any(k in b for k in full) and not any(k in b for k in part) and (y1 - y0) < .9:
                buried.append((st, tuple(round(v, 2) for v in (x0, y0, z0)), b))
        print("%s: %5d blocks, %4d entities, longest cmd %d, %d bad cmds, %d buried boxes"
              % (s.tag, len(s.G) + len(s.LATE), len(s.CMDS), longest, len(bad), len(buried)))
        for item in buried[:8]:
            print("    buried", item)


def preview():
    os.makedirs("preview", exist_ok=True)
    for s in SHOPS[:-1]:
        boxes = common.block_boxes(s) + s.BOXES
        # cutaway: no roof and no front wall, so the whole interior shows
        common.render(boxes, "preview/%s_ic.png" % s.tag, scale=48, angle=52,
                      cut=lambda b: b[2] < 5.0 and b[3] >= 0.9)
        common.render(boxes, "preview/%s_dis.png" % s.tag, scale=30, angle=18)
    allb = []
    for s in SHOPS:
        for st, x0, y0, z0, x1, y1, z1 in common.block_boxes(s) + s.BOXES:
            allb.append((st, x0 + s.dx, y0, z0, x1 + s.dx, y1, z1))
    print(common.render(allb, "preview/sokak.png", scale=12, angle=22))


def wait():
    while True:
        st = json.loads(common.rpc("build_status", {"wait_seconds": 90}, 150))
        if not st.get("running") and not st.get("queued_jobs"):
            return st


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "dry"
    if mode == "dry":
        checks()
    elif mode == "preview":
        preview()
    elif mode == "blocks":
        info = json.loads(common.rpc("get_player_info", {}))
        assert info["dimension"] == "minecraft:overworld", info["dimension"]
        for which in ("G", "LATE"):
            blocks = [[x, y, z, st] for (x, y, z), st in sorted(world_blocks(which).items(), key=lambda kv: kv[0][1])]
            print(str(common.rpc("place_blocks", {"blocks": blocks, "auto_connect": True}))[:600])
            print(json.dumps(wait())[:900])
    elif mode in ("deco", "redeco"):
        tags = sys.argv[2:] or [s.tag for s in SHOPS]
        for s in SHOPS:
            if s.tag not in tags:
                continue
            if mode == "redeco":
                print(str(common.rpc("run_command", {"command": "minecraft:kill @e[tag=%s]" % s.tag}))[:200])
            done, good = common.send_commands(s.CMDS, ("çağrıldı", "Summoned"), s.tag)
            print("%s: %d of %d summoned" % (s.tag, done, len(s.CMDS)), flush=True)
            if not good:
                sys.exit(1)
            if s.AFTER:
                done, good = common.send_commands(s.AFTER, ("ğiştirildi", "Modified"), s.tag + " widths")
                print("%s: %d of %d text widths set" % (s.tag, done, len(s.AFTER)))
