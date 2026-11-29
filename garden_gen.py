# Neglected old garden around the damp workshop. World coords, rotation none.
# Garden X 202..240, Z 14..48, ground surface y 137. Workshop X 212..230 Z 24..38 left untouched.
import json, random, math
random.seed(2027)

X0, X1, Z0, Z1 = 202, 240, 14, 48
Y0, Y1 = 136, 146
G = 137
grid = {}
def put(x, y, z, s): grid[(x, y, z)] = s
def get(x, y, z): return grid.get((x, y, z))
def in_workshop(x, z, pad=1): return 212 - pad <= x <= 230 + pad and 24 - pad <= z <= 38 + pad

reserved = set()  # (x,z) columns already used by features
def res(x, z): reserved.add((x, z))

# ---------------- perimeter: crumbling stone wall ----------------
def wall_block():
    return random.choice(["minecraft:mossy_cobblestone_wall"] * 3 + ["minecraft:cobblestone_wall"] * 2 +
                         ["minecraft:mossy_stone_brick_wall"])
perim = []
for x in range(X0, X1 + 1): perim += [(x, Z0), (x, Z1)]
for z in range(Z0 + 1, Z1): perim += [(X0, z), (X1, z)]
gate = {(X0, 30), (X0, 31), (X0, 32)}
for (x, z) in perim:
    res(x, z)
    if (x, z) in gate: continue
    corner = x in (X0, X1) and z in (Z0, Z1)
    post = corner or (x - X0) % 8 == 0 and z in (Z0, Z1) or (z - Z0) % 8 == 0 and x in (X0, X1)
    put(x, G, z, random.choice(["minecraft:mossy_cobblestone", "minecraft:cobblestone", "minecraft:gravel"]))
    if post:
        h = random.choice([2, 3, 3])
        for y in range(G + 1, G + 1 + h):
            put(x, y, z, random.choice(["minecraft:mossy_stone_bricks", "minecraft:cracked_stone_bricks",
                                        "minecraft:mossy_cobblestone"]))
        if random.random() < 0.5:
            put(x, G + 1 + h, z, "minecraft:mossy_cobblestone_slab[type=bottom]")
        continue
    r = random.random()
    if r < 0.12:          # collapsed gap: rubble on the ground
        put(x, G + 1, z, random.choice(["minecraft:mossy_cobblestone_slab[type=bottom]",
                                        "minecraft:moss_carpet", "minecraft:short_grass"]))
    elif r < 0.55:
        put(x, G + 1, z, wall_block())
    else:
        put(x, G + 1, z, wall_block()); put(x, G + 2, z, wall_block())
# fallen stones just outside/inside gaps
for _ in range(14):
    x, z = random.choice(perim)
    dx, dz = random.choice([(1, 0), (-1, 0), (0, 1), (0, -1)])
    nx, nz = x + dx, z + dz
    if X0 < nx < X1 and Z0 < nz < Z1 and not in_workshop(nx, nz, 2) and (nx, nz) not in reserved:
        put(nx, G + 1, nz, random.choice(["minecraft:mossy_cobblestone_slab[type=bottom]",
                                          "minecraft:cobblestone_stairs[facing=east,half=bottom]",
                                          "minecraft:mossy_cobblestone"]))
        res(nx, nz)

# gate: tall posts + old spruce gates
for z in (29, 33):
    res(X0, z)
    for y in range(G + 1, G + 5):
        put(X0, y, z, "minecraft:mossy_stone_bricks" if y < G + 4 else "minecraft:mossy_stone_brick_slab[type=bottom]")
put(X0, G + 1, 30, "minecraft:spruce_fence_gate[facing=east,open=true]")
put(X0, G + 1, 32, "minecraft:spruce_fence_gate[facing=east,open=false]")
put(X0, G + 1, 31, "minecraft:air")
for z in (30, 31, 32): put(X0, G, z, "minecraft:gravel")
for z in range(29, 34): put(X0, G + 5, z, "minecraft:dark_oak_log[axis=z]") if z in (30, 31, 32) else None
put(X0, G + 5, 29, "minecraft:dark_oak_log[axis=z]"); put(X0, G + 5, 33, "minecraft:dark_oak_log[axis=z]")
put(X0, G + 4, 31, "minecraft:lantern[hanging=true]")
put(X0, G + 6, 30, "minecraft:moss_carpet"); put(X0, G + 6, 32, "minecraft:moss_carpet")

# ---------------- paths ----------------
def path_block():
    r = random.random()
    if r < 0.30: return "minecraft:gravel"
    if r < 0.50: return "minecraft:coarse_dirt"
    if r < 0.65: return "minecraft:mossy_cobblestone"
    if r < 0.78: return "minecraft:cobblestone"
    if r < 0.88: return "minecraft:dirt_path"
    return None  # grass grew over
def lay_path(cells):
    for (x, z) in cells:
        if in_workshop(x, z, 0): continue
        b = path_block()
        if b: put(x, G, z, b)
        if b == "minecraft:dirt_path" or b is None:
            pass
        elif random.random() < 0.12:
            put(x, G + 1, z, random.choice(["minecraft:short_grass", "minecraft:moss_carpet"]))
        res(x, z)
main = [(x, z) for x in range(X0 + 1, 212) for z in (30, 31, 32)]
lay_path(main)
# side paths: north to the well/beds, south to the tree/pond, ring at 2 blocks around workshop
ring = [(x, z) for x in range(209, 234) for z in (21, 41)] + [(x, z) for z in range(21, 42) for x in (209, 233)]
lay_path([c for c in ring if random.random() < 0.85])

# ---------------- old well (north-west) ----------------
WX, WZ = 206, 18
for dx in range(-1, 2):
    for dz in range(-1, 2):
        x, z = WX + dx, WZ + dz
        res(x, z)
        if dx == 0 and dz == 0:
            put(x, G - 1, z, "minecraft:water"); put(x, G, z, "minecraft:water")
        else:
            put(x, G, z, "minecraft:mossy_cobblestone")
            put(x, G + 1, z, random.choice(["minecraft:mossy_cobblestone_wall", "minecraft:cobblestone_wall",
                                            "minecraft:mossy_cobblestone_wall"]))
for dx in (-1, 1):
    for dz in (-1, 1):
        for y in range(G + 2, G + 4): put(WX + dx, y, WZ + dz, "minecraft:spruce_fence")
for dx in range(-2, 3):
    put(WX + dx, G + 4, WZ - 1, "minecraft:spruce_stairs[facing=south,half=bottom]")
    put(WX + dx, G + 4, WZ + 1, "minecraft:spruce_stairs[facing=north,half=bottom]")
    put(WX + dx, G + 4, WZ, "minecraft:spruce_planks")
    put(WX + dx, G + 5, WZ, "minecraft:spruce_slab[type=bottom]")
put(WX + 1, G + 4, WZ + 1, "minecraft:air")  # broken roof plank
put(WX, G + 3, WZ, "minecraft:iron_chain[axis=y]")
put(WX, G + 2, WZ, "minecraft:iron_chain[axis=y]")
put(WX + 1, G + 1, WZ + 2, "minecraft:cauldron"); res(WX + 1, WZ + 2)
for dx in range(-1, 2):
    put(WX + dx, G + 4, WZ + 1, "minecraft:mossy_cobblestone_stairs[facing=north,half=bottom]") if random.random() < 0.3 else None

# ---------------- overgrown vegetable beds (north) ----------------
crops = ["minecraft:wheat[age=%d]", "minecraft:carrots[age=%d]", "minecraft:potatoes[age=%d]"]
for bi, (bx0, bz0) in enumerate([(212, 15), (219, 15), (226, 15)]):
    w, d = 5, 4
    for x in range(bx0 - 1, bx0 + w + 1):
        for z in range(bz0 - 1 + 1, bz0 + d + 1):
            pass
    for x in range(bx0, bx0 + w):
        for z in range(bz0 + 1, bz0 + d + 1):
            res(x, z)
            edge = x in (bx0, bx0 + w - 1) or z in (bz0 + 1, bz0 + d)
            if edge:
                put(x, G, z, random.choice(["minecraft:stripped_spruce_log[axis=x]" if z in (bz0 + 1, bz0 + d)
                                            else "minecraft:stripped_spruce_log[axis=z]", "minecraft:spruce_log[axis=x]"
                                            if z in (bz0 + 1, bz0 + d) else "minecraft:spruce_log[axis=z]",
                                            "minecraft:coarse_dirt"]))
                if random.random() < 0.25: put(x, G + 1, z, "minecraft:moss_carpet")
            else:
                r = random.random()
                if r < 0.45:
                    put(x, G, z, "minecraft:farmland[moisture=7]")
                    put(x, G + 1, z, random.choice(crops) % random.choice([3, 5, 7]))
                elif r < 0.7:
                    put(x, G, z, "minecraft:coarse_dirt")
                    put(x, G + 1, z, random.choice(["minecraft:dead_bush", "minecraft:short_dry_grass",
                                                    "minecraft:tall_dry_grass"]))
                else:
                    put(x, G, z, "minecraft:rooted_dirt")
                    put(x, G + 1, z, random.choice(["minecraft:short_grass", "minecraft:fern", "minecraft:bush"]))
# water trough between beds
for z in (17, 18):
    put(218, G, z, "minecraft:water"); put(225, G, z, "minecraft:water"); res(218, z); res(225, z)
# scarecrow
SX, SZ = 221, 17
put(SX, G + 1, SZ, "minecraft:spruce_fence"); put(SX, G + 2, SZ, "minecraft:hay_block")
put(SX, G + 3, SZ, "minecraft:carved_pumpkin[facing=south]")
put(SX - 1, G + 2, SZ, "minecraft:spruce_fence"); put(SX + 1, G + 2, SZ, "minecraft:spruce_fence")
put(SX, G + 4, SZ, "minecraft:moss_carpet")
# broken trellis with vines on the north wall
for x in range(232, 239):
    if random.random() < 0.7:
        for y in range(G + 1, G + 1 + random.randint(1, 3)): put(x, y, 16, "minecraft:spruce_fence")
        res(x, 16)
        if random.random() < 0.6: put(x, G + 1, 17, "minecraft:sweet_berry_bush[age=%d]" % random.randint(1, 3)); res(x, 17)

# ---------------- dead old tree (south-west) ----------------
TX, TZ = 207, 43
for y in range(G + 1, G + 8): put(TX, y, TZ, "minecraft:oak_log[axis=y]")
put(TX + 1, G + 1, TZ, "minecraft:oak_log[axis=x]"); put(TX, G + 1, TZ - 1, "minecraft:oak_log[axis=z]")
branches = [((1, 0), 4, 3), ((-1, 0), 5, 2), ((0, 1), 6, 3), ((0, -1), 3, 2), ((1, 1), 7, 2)]
tips = []
for (dx, dz), y0, L in branches:
    x, y, z = TX, G + y0, TZ
    for i in range(L):
        x += dx; z += dz
        if i == L - 1: y += 1
        ax = "x" if dx and not dz else "z" if dz and not dx else "y"
        put(x, y, z, f"minecraft:oak_log[axis={ax}]")
    tips.append((x, y, z))
put(TX, G + 8, TZ, "minecraft:oak_log[axis=y]")
tips.append((TX, G + 8, TZ))
for (x, y, z) in tips:
    for dx in range(-1, 2):
        for dy in range(0, 2):
            for dz in range(-1, 2):
                if random.random() < 0.35 and get(x + dx, y + dy, z + dz) is None:
                    put(x + dx, y + dy, z + dz, "minecraft:oak_leaves[persistent=true]")
    if random.random() < 0.6:
        for k in range(1, random.randint(2, 4)):
            if get(x, y - k, z) is None: put(x, y - k, z, "minecraft:vine[north=true]") if get(x, y - k, z - 1) else None
for dx in range(-2, 3):
    for dz in range(-2, 3):
        x, z = TX + dx, TZ + dz
        res(x, z)
        if get(x, G + 1, z) is None:
            put(x, G, z, random.choice(["minecraft:podzol", "minecraft:rooted_dirt", "minecraft:coarse_dirt"]))
            if random.random() < 0.6:
                put(x, G + 1, z, "minecraft:leaf_litter[facing=%s,segment_amount=%d]" %
                    (random.choice(["north", "south", "east", "west"]), random.randint(1, 4)))
# old swing-less rope? -> stone bench under the tree
for x in (210, 211):
    put(x, G + 1, 46, "minecraft:stone_brick_stairs[facing=south,half=bottom]" if x == 210 else
        "minecraft:mossy_stone_brick_stairs[facing=south,half=bottom]")
    res(x, 46)
put(209, G + 1, 46, "minecraft:mossy_cobblestone_wall"); put(212, G + 1, 46, "minecraft:cobblestone_wall")
res(209, 46); res(212, 46)

# ---------------- murky pond (south-east) ----------------
PX, PZ = 226, 44.5
for x in range(219, 234):
    for z in range(40, 48):
        d = ((x - PX) / 5.5) ** 2 + ((z - PZ) / 2.8) ** 2
        if d <= 1.0 and not (x, z) in reserved:
            res(x, z)
            put(x, G, z, "minecraft:water")
            put(x, G - 1, z, "minecraft:water" if d < 0.45 else "minecraft:mud")
            if d < 0.45: put(x, G - 2, z, "minecraft:mud")
            if d < 0.45 and random.random() < 0.4: put(x, G - 1, z, "minecraft:seagrass")
            if random.random() < 0.18: put(x, G + 1, z, "minecraft:lily_pad")
        elif d <= 1.5 and (x, z) not in reserved:
            res(x, z)
            put(x, G, z, random.choice(["minecraft:mud", "minecraft:moss_block", "minecraft:mud", "minecraft:clay"]))
            r = random.random()
            if r < 0.25: put(x, G + 1, z, "minecraft:sugar_cane"); put(x, G + 2, z, "minecraft:sugar_cane") if random.random() < 0.5 else None
            elif r < 0.45: put(x, G + 1, z, "minecraft:large_fern[half=lower]"); put(x, G + 2, z, "minecraft:large_fern[half=upper]")
            elif r < 0.55: put(x, G + 1, z, "minecraft:firefly_bush")
# sugar cane needs water adjacent; drop canes without water neighbour
for (x, y, z), s in list(grid.items()):
    if s == "minecraft:sugar_cane" and y == G + 1:
        if not any(get(x + dx, G, z + dz) == "minecraft:water" for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1))):
            grid.pop((x, y, z)); grid.pop((x, y + 1, z), None)
            put(x, y, z, "minecraft:short_grass")
# stepping stones / broken jetty
for x in (220, 221):
    put(x, G + 0, 42, "minecraft:mossy_cobblestone") if get(x, G, 42) == "minecraft:water" else None

# ---------------- east yard: woodpile, composters, junk ----------------
for z in range(26, 31):
    for y in range(G + 1, G + 1 + random.choice([1, 2, 2])):
        put(237, y, z, random.choice(["minecraft:spruce_log[axis=z]", "minecraft:oak_log[axis=z]",
                                      "minecraft:stripped_spruce_log[axis=z]"]))
    res(237, z)
put(237, G + 3, 27, "minecraft:spruce_slab[type=bottom]"); put(237, G + 3, 28, "minecraft:spruce_slab[type=bottom]")
put(238, G + 1, 28, "minecraft:spruce_log[axis=x]"); res(238, 28)
for z in (33, 34, 35): put(237, G + 1, z, "minecraft:composter[level=%d]" % random.randint(2, 7)); res(237, z)
put(236, G + 1, 36, "minecraft:barrel[facing=up]"); put(236, G + 2, 36, "minecraft:barrel[facing=up]"); res(236, 36)
put(235, G + 1, 36, "minecraft:chipped_anvil[facing=north]"); res(235, 36)
put(238, G + 1, 31, "minecraft:mossy_cobblestone"); put(238, G + 1, 32, "minecraft:mossy_cobblestone_slab[type=bottom]")
put(239, G + 1, 31, "minecraft:cobblestone_stairs[facing=west,half=bottom]")
for c in ((238, 31), (238, 32), (239, 31)): res(*c)
# old broken cart (spruce slabs + "wheels")
for x in (234, 235, 236):
    put(x, G + 1, 23, "minecraft:spruce_slab[type=top]"); res(x, 23)
put(234, G + 1, 22, "minecraft:spruce_trapdoor[facing=north,half=bottom,open=true]")
put(236, G + 1, 22, "minecraft:spruce_trapdoor[facing=north,half=bottom,open=true]")
put(234, G + 1, 24, "minecraft:spruce_trapdoor[facing=south,half=bottom,open=true]")
put(237, G + 1, 23, "minecraft:spruce_fence")
put(235, G + 2, 23, "minecraft:hay_block[axis=x]")
for c in ((234, 22), (236, 22), (234, 24), (237, 23)): res(*c)

# lantern posts along the main path
for (x, z) in ((205, 29), (207, 34), (231, 40), (231, 22)):
    if (x, z) in reserved and get(x, G + 1, z) not in (None, "minecraft:short_grass", "minecraft:moss_carpet"): continue
    put(x, G + 1, z, "minecraft:mossy_cobblestone_wall"); put(x, G + 2, z, "minecraft:spruce_fence")
    put(x, G + 3, z, "minecraft:spruce_fence"); put(x, G + 4, z, "minecraft:lantern[hanging=false]")
    res(x, z)

# ---------------- ground cover & wild vegetation everywhere else ----------------
for x in range(X0 + 1, X1):
    for z in range(Z0 + 1, Z1):
        if (x, z) in reserved or in_workshop(x, z, 0): continue
        r = random.random()
        if r < 0.10: put(x, G, z, "minecraft:coarse_dirt")
        elif r < 0.17: put(x, G, z, "minecraft:moss_block")
        elif r < 0.21: put(x, G, z, "minecraft:podzol")
        elif r < 0.23: put(x, G, z, "minecraft:gravel")
        if in_workshop(x, z, 1):
            # strip right against the walls: damp moss and ferns
            if get(x, G, z) is None and random.random() < 0.5: put(x, G, z, "minecraft:moss_block")
            continue
        if get(x, G, z) == "minecraft:gravel": continue
        v = random.random()
        if v < 0.22: put(x, G + 1, z, "minecraft:short_grass")
        elif v < 0.32: put(x, G + 1, z, "minecraft:tall_grass[half=lower]"); put(x, G + 2, z, "minecraft:tall_grass[half=upper]")
        elif v < 0.38: put(x, G + 1, z, "minecraft:fern")
        elif v < 0.41: put(x, G + 1, z, "minecraft:large_fern[half=lower]"); put(x, G + 2, z, "minecraft:large_fern[half=upper]")
        elif v < 0.45: put(x, G + 1, z, "minecraft:bush")
        elif v < 0.48: put(x, G + 1, z, "minecraft:leaf_litter[facing=%s,segment_amount=%d]" %
                           (random.choice(["north", "east", "south", "west"]), random.randint(1, 4)))
        elif v < 0.50: put(x, G + 1, z, random.choice(["minecraft:poppy", "minecraft:azure_bluet",
                                                        "minecraft:lily_of_the_valley", "minecraft:oxeye_daisy"]))
        elif v < 0.51: put(x, G + 1, z, "minecraft:firefly_bush")
        elif v < 0.52 and get(x, G, z) in (None, "minecraft:moss_block"):
            put(x, G + 1, z, "minecraft:azalea_leaves[persistent=true]")
            if random.random() < 0.5: put(x, G + 2, z, "minecraft:azalea_leaves[persistent=true]")
        elif v < 0.53 and get(x, G, z) is None:
            put(x, G + 1, z, "minecraft:rose_bush[half=lower]"); put(x, G + 2, z, "minecraft:rose_bush[half=upper]")
# vines creeping over the perimeter wall posts
for (x, z) in perim:
    if get(x, G + 2, z) and "stone_bricks" in get(x, G + 2, z) and random.random() < 0.5:
        if z == Z0 and get(x, G + 2, z + 1) is None: put(x, G + 2, z + 1, "minecraft:vine[north=true]")
        if z == Z1 and get(x, G + 2, z - 1) is None: put(x, G + 2, z - 1, "minecraft:vine[south=true]")

# plants need ground: drop any plant whose ground is water/farmland mismatch
plant_ok_ground = lambda g: g is None or any(k in g for k in ("dirt", "moss", "podzol", "grass", "mud", "farmland", "clay"))
for (x, y, z), s in list(grid.items()):
    if y == G + 1 and any(k in s for k in ("grass", "fern", "bush", "poppy", "bluet", "valley", "daisy")) \
       and "lily" not in s and not plant_ok_ground(get(x, G, z)):
        grid.pop((x, y, z)); grid.pop((x, y + 1, z), None)

# ---------------- encode ----------------
states = sorted(set(grid.values()))
chars = list("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789#@$%&*+=-:;!?<>/|~^.,'\"(){}[]_`") + [chr(c) for c in range(0xC0, 0x17F)]
assert len(states) <= len(chars), len(states)
pal = {chars[i]: s for i, s in enumerate(states)}
inv = {s: c for c, s in pal.items()}
layers = []
for y in range(Y0, Y1 + 1):
    layers.append(["".join(inv[grid[(x, y, z)]] if (x, y, z) in grid else " " for x in range(X0, X1 + 1))
                   for z in range(Z0, Z1 + 1)])
bp = {"format": "mcpbuilder-blueprint/1", "name": "damp_garden", "origin": [X0, Y0, Z0],
      "size": [X1 - X0 + 1, Y1 - Y0 + 1, Z1 - Z0 + 1], "palette": pal, "layers": layers}
out = r"C:\Users\remix\mcp-servers\mcpbuilder\blueprints\damp_garden.json"
json.dump(bp, open(out, "w", encoding="utf-8"), indent=1)
ws = [k for k in grid if in_workshop(k[0], k[2], 0) and k[1] >= G]
print(len(grid), "cells,", len(states), "states, workshop overlap:", len(ws), "->", bp["origin"])
