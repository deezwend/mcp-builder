# SURPRIZ ICIN: bu dosyayi okursan labirentin cozumu ve sondaki mekan belli olur.
# Maze X 846..909, Z 592..655, entrance north (x 877..878). Venue south of it, Z 656..707.
#   python surprise_maze_gen.py            -> dry run + checks
#   python surprise_maze_gen.py blocks     -> place blocks
#   python surprise_maze_gen.py deco       -> entities / chests
import json, math, random, sys, urllib.request
from collections import deque

URL = "http://127.0.0.1:25590/mcp"
rnd = random.Random(2026)

def rpc(name, args, timeout=600):
    data = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": name, "arguments": args}}).encode()
    req = urllib.request.Request(URL, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        o = json.loads(r.read().decode())
    return o.get("error") or o["result"]["content"][0].get("text", "")

G, LATE, WATER = {}, {}, {}

def put(x, y, z, s):
    LATE.pop((x, y, z), None); WATER.pop((x, y, z), None); G[(x, y, z)] = "minecraft:" + s

def late(x, y, z, s):
    G.pop((x, y, z), None); LATE[(x, y, z)] = "minecraft:" + s

def at(x, y, z):
    s = LATE.get((x, y, z)) or G.get((x, y, z)) or WATER.get((x, y, z))
    return s.split(":", 1)[1] if s else ("grass_block" if y <= 137 else "air")

def box(x0, x1, y0, y1, z0, z1, s):
    for x in range(x0, x1 + 1):
        for y in range(y0, y1 + 1):
            for z in range(z0, z1 + 1):
                put(x, y, z, s() if callable(s) else s)

def pick(*pairs):
    names, w = zip(*pairs)
    return rnd.choices(names, w)[0]

LANT = "lantern[hanging=false]"
HLANT = "lantern[hanging=true]"

# =====================================================================
# MAZE
# =====================================================================
N, MX, MZ = 21, 846, 592
START, END = (10, 0), (10, 20)

def carve(seed):
    r = random.Random(seed)
    links = {(i, j): set() for i in range(N) for j in range(N)}
    seen, stack = {START}, [START]
    while stack:
        i, j = stack[-1]
        opts = [(i + a, j + b) for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1))
                if (i + a, j + b) in links and (i + a, j + b) not in seen]
        if not opts:
            stack.pop(); continue
        # newest cell mostly, sometimes a random older one -> more branching
        n = r.choice(opts)
        links[(i, j)].add(n); links[n].add((i, j)); seen.add(n); stack.append(n)
        if r.random() < 0.07:
            k = r.randrange(len(stack)); stack.append(stack.pop(k))
    return links

def solve(links):
    prev, q = {START: None}, deque([START])
    while q:
        c = q.popleft()
        for n in links[c]:
            if n not in prev:
                prev[n] = c; q.append(n)
    path, c = [], END
    while c:
        path.append(c); c = prev[c]
    return path[::-1]

def score(seed):
    l = carve(seed); p = solve(l); on = set(p)
    branches = sum(len(l[c] - on) for c in p)
    # long but not exhausting, with plenty of wrong turns
    return -abs(len(p) - 125) + branches * 1.5

SEED = max(range(500), key=score)
LINKS = carve(SEED)
PATH = solve(LINKS)

openc = set()
for (i, j), ns in LINKS.items():
    ox, oz = i * 3 + 1, j * 3 + 1
    for a in (0, 1):
        for b in (0, 1):
            openc.add((ox + a, oz + b))
    for ni, nj in ns:
        if ni == i + 1:
            openc |= {(ox + 2, oz), (ox + 2, oz + 1)}
        if nj == j + 1:
            openc |= {(ox, oz + 2), (ox + 1, oz + 2)}
openc |= {(31, 0), (32, 0), (31, 63), (32, 63)}

for dx in range(64):
    for dz in range(64):
        x, z = MX + dx, MZ + dz
        if (dx, dz) in openc:
            put(x, 137, z, pick(("dirt_path", 62), ("moss_block", 22), ("coarse_dirt", 10), ("rooted_dirt", 6)))
            for y in range(138, 142):
                put(x, y, z, "air")
            continue
        put(x, 138, z, pick(("mossy_stone_bricks", 45), ("stone_bricks", 35), ("mossy_cobblestone", 15), ("cracked_stone_bricks", 5)))
        for y in range(139, 142):
            put(x, y, z, pick(("oak_leaves[persistent=true]", 62), ("azalea_leaves[persistent=true]", 29),
                              ("flowering_azalea_leaves[persistent=true]", 9)))
        if (dx * 3 + dz * 5) % 11 == 0:
            put(x, 139, z, "shroomlight")

# lamp pillars at wall junctions
for a in range(0, N + 1):
    for b in range(0, N + 1):
        x, z = MX + a * 3, MZ + b * 3
        if (a * 2 + b) % 5 == 0 or (a in (0, N) and b % 3 == 0) or (b in (0, N) and a % 3 == 0):
            box(x, x, 138, 141, z, z, "stone_bricks")
            put(x, 141, z, "chiseled_stone_bricks")
            late(x, 142, z, LANT)

# dead ends get a small decoration in the far corner
deads = [c for c in LINKS if len(LINKS[c]) == 1 and c not in (START, END)]
rnd.shuffle(deads)
CHESTS = []
for k, (i, j) in enumerate(deads):
    (ni, nj), = LINKS[(i, j)]
    ox, oz = MX + i * 3 + 1, MZ + j * 3 + 1
    if ni != i:
        far = ox + (0 if ni > i else 1)
        spots, face = [(far, oz), (far, oz + 1)], ("east" if ni > i else "west")
    else:
        far = oz + (0 if nj > j else 1)
        spots, face = [(ox, far), (ox + 1, far)], ("south" if nj > j else "north")
    back = {"east": "west", "west": "east", "north": "south", "south": "north"}[face]
    kind = k % 7
    (x1, z1), (x2, z2) = spots
    if kind == 0:                                   # bench
        for x, z in spots:
            put(x, 138, z, "spruce_stairs[facing=%s]" % back)
    elif kind == 1:                                 # treat chest
        put(x1, 138, z1, "chest[facing=%s]" % face); CHESTS.append((x1, 138, z1))
        late(x2, 138, z2, LANT)
    elif kind == 2:
        put(x1, 138, z1, "carved_pumpkin[facing=%s]" % face); late(x2, 138, z2, "potted_red_mushroom")
    elif kind == 3:
        put(x1, 138, z1, "composter"); late(x1, 139, z1, "potted_poppy"); late(x2, 138, z2, LANT)
    elif kind == 4:
        put(x1, 138, z1, "barrel[facing=up]"); late(x1, 139, z1, "candle[candles=3,lit=true]")
        put(x2, 138, z2, "hay_block")
    elif kind == 5:
        for x, z in spots:
            put(x, 137, z, "moss_block"); late(x, 138, z, rnd.choice(["flowering_azalea", "azalea"]))
    else:
        put(x1, 138, z1, "mossy_stone_brick_wall"); late(x1, 139, z1, LANT)

# a dirt path cannot stay under a solid block
for (x, y, z), s in list(G.items()) + list(LATE.items()):
    if y == 138 and G.get((x, 137, z)) == "minecraft:dirt_path" and s != "minecraft:air":
        put(x, 137, z, "coarse_dirt")

# entrance arch
for x in (875, 876, 879, 880):
    box(x, x, 138, 143, 592, 592, "stone_bricks" if x in (876, 879) else "mossy_stone_bricks")
box(875, 880, 143, 144, 592, 592, "stone_bricks")
box(876, 879, 145, 145, 592, 592, "stone_brick_slab[type=bottom]")
for x in (875, 880):
    late(x, 145, 592, LANT)
for x in (877, 878):
    late(x, 142, 592, HLANT)
    put(x, 137, 591, "stone_bricks"); put(x, 137, 590, "stone_bricks")
for x in (875, 880):
    put(x, 138, 591, "stone_brick_wall"); late(x, 139, 591, LANT)

# =====================================================================
# VENUE
# =====================================================================
CX, CZ = 877.5, 682.5
RO, RI, WY = 24.6, 22.6, 147

def rad(x, z):
    return math.hypot(x - CX, z - CZ)

def outward(x, z):
    u, w = x - CX, z - CZ
    if abs(u) > abs(w):
        return "east" if u > 0 else "west"
    return "south" if w > 0 else "north"

OPP = {"east": "west", "west": "east", "north": "south", "south": "north"}

for x in range(852, 904):
    for z in range(657, 709):
        r = rad(x, z)
        if r > RO + 1:
            continue
        u, w = x - CX, z - CZ
        ang = math.degrees(math.atan2(w, u)) % 360
        rib = min(ang % 22.5, 22.5 - ang % 22.5) * math.pi / 180 * r < 0.75
        if r > RO:                                           # plinth
            put(x, 137, z, "polished_deepslate")
            put(x, 138, z, "deepslate_brick_slab[type=bottom]")
            continue
        # floor: concentric wood rings
        ring = int(r)
        floor = "spruce_planks"
        if ring in (9, 14, 21):
            floor = "stripped_dark_oak_wood"
        elif ring >= 15:
            floor = "oak_planks" if (x + z) % 2 else "spruce_planks"
        if abs(u) < 2 or abs(w) < 2:
            floor = "polished_diorite" if (abs(u) > 1 or abs(w) > 1) else "smooth_quartz"
        put(x, 137, z, floor)
        for y in range(138, 167):
            if y <= WY:
                outer, liner = r > 23.6, (RI < r <= 23.6)
                solid = r > RI
            else:
                h = y - WY
                solid = (r / RO) ** 2 + (h / 17.4) ** 2 <= 1 and (r / RI) ** 2 + (h / 15.4) ** 2 > 1
                outer = solid and (r / 23.6) ** 2 + (h / 16.4) ** 2 > 1
                liner = solid and not outer
            if not solid:
                if y <= WY or (r / RI) ** 2 + ((y - WY) / 15.4) ** 2 <= 1:
                    put(x, y, z, "air")
                continue
            if outer:
                if y <= 139:
                    s = pick(("deepslate_bricks", 80), ("cracked_deepslate_bricks", 8), ("deepslate_tiles", 12))
                elif y < WY:
                    s = "stripped_dark_oak_log" if rib else pick(("stone_bricks", 85), ("mossy_stone_bricks", 15))
                    if y == 143:
                        s = "dark_oak_planks"
                elif y == WY:
                    s = "waxed_cut_copper"
                else:
                    s = "waxed_cut_copper" if rib else "waxed_oxidized_cut_copper"
            elif liner:
                if y <= WY:
                    if rib:
                        s = "stripped_dark_oak_log"
                    elif y <= 139:
                        s = "spruce_planks"
                    elif y == WY:
                        s = "dark_oak_planks"
                    else:
                        s = "stripped_spruce_wood"
                    if y == 142 and not rib and int(ang / 5.625) % 2 == 0:
                        s = "ochre_froglight"
                else:                                        # painted night sky
                    h = y - WY
                    s = pick(("blue_concrete", 60), ("blue_wool", 25), ("black_concrete", 15)) if h > 5 else \
                        pick(("blue_concrete", 70), ("purple_concrete", 30))
                    if rnd.random() < 0.045:
                        s = pick(("sea_lantern", 45), ("pearlescent_froglight", 30), ("ochre_froglight", 25))
            put(x, y, z, s)

# cornice + spire
for x in range(851, 905):
    for z in range(656, 710):
        if RO < rad(x, z) <= RO + 1 and z > 657:
            put(x, WY, z, "waxed_cut_copper_slab[type=top]")
for x in (877, 878):
    for z in (682, 683):
        put(x, 165, z, "waxed_cut_copper")
        put(x, 166, z, "waxed_cut_copper_slab[type=bottom]")
put(877, 166, 682, "waxed_cut_copper")
for y in (167, 168):
    put(877, y, 682, "dark_oak_fence")
late(877, 169, 682, LANT)

# vestibule between maze exit and door
for z in (656, 657):
    for x in (875, 876, 879, 880):
        box(x, x, 138, 141, z, z, "deepslate_bricks")
    box(875, 880, 142, 142, z, z, "deepslate_tiles")
    for x in (877, 878):
        put(x, 137, z, "polished_deepslate")
        box(x, x, 138, 141, z, z, "air")
    late(877 if z == 656 else 878, 141, z, "soul_lantern[hanging=true]")
# doorway
for z in (657, 658, 659, 660):
    for x in (877, 878):
        if z >= 658:
            put(x, 137, z, "polished_deepslate")
        box(x, x, 138, 140, z, z, "air")
    if z >= 658 and rad(877, z) > RI:
        for x in (876, 879):
            box(x, x, 138, 141, z, z, "stripped_dark_oak_log")
        box(877, 878, 141, 141, z, z, "dark_oak_planks")

# flower screen that hides the room from the door
for x in range(873, 883):
    put(x, 137, 663, "moss_block")
    put(x, 138, 663, "stripped_dark_oak_wood")
    for y in range(139, 143):
        put(x, y, 663, pick(("flowering_azalea_leaves[persistent=true]", 50), ("cherry_leaves[persistent=true]", 35),
                            ("azalea_leaves[persistent=true]", 15)))
for x in (872, 883):
    box(x, x, 138, 142, 663, 663, "stripped_dark_oak_log")
    late(x, 143, 663, LANT)

# ---- moat and island ----
for x in range(866, 890):
    for z in range(671, 695):
        r, u, w = rad(x, z), x - CX, z - CZ
        bridge = abs(u) < 2 or abs(w) < 2
        if r < 6.8:
            put(x, 137, z, pick(("grass_block", 70), ("moss_block", 30)))
        elif r < 9.0:
            if bridge:
                put(x, 137, z, "cherry_planks")
                put(x, 136, z, "stone_bricks")
                if abs(u) == 1.5 or abs(w) == 1.5:
                    put(x, 138, z, "cherry_fence")
                    if 7.5 < r < 8.4:
                        late(x, 139, z, LANT)
            else:
                G.pop((x, 137, z), None)
                WATER[(x, 137, z)] = "minecraft:water"
                put(x, 136, z, "sea_lantern" if (x * 7 + z * 3) % 9 == 0 else pick(("prismarine_bricks", 60), ("dark_prismarine", 40)))
# lily pads
wc = sorted(WATER)
for x, y, z in rnd.sample(wc, 16):
    late(x, 138, z, "lily_pad")

# island planting
for x in range(871, 885):
    for z in range(676, 690):
        r, u, w = rad(x, z), x - CX, z - CZ
        if r >= 6.6 or (abs(u) < 2 or abs(w) < 2) and r > 3.5:
            continue
        if r > 2.6:
            roll = rnd.random()
            if roll < 0.42:
                late(x, 138, z, "pink_petals[flower_amount=%d,facing=%s]" % (rnd.randint(2, 4), rnd.choice(list(OPP))))
            elif roll < 0.56:
                late(x, 138, z, rnd.choice(["pink_tulip", "white_tulip", "allium", "lily_of_the_valley", "azure_bluet"]))
            elif roll < 0.60:
                put(x, 137, z, "ochre_froglight")

# ---- giant cherry tree ----
def log(x, y, z, axis="y"):
    put(x, y, z, "cherry_log[axis=%s]" % axis)

for y in range(138, 151):
    for x in (877, 878):
        for z in (682, 683):
            log(x, y, z)
for x, z in ((876, 682), (879, 683), (877, 684), (878, 681), (875, 682), (880, 683), (877, 685), (878, 680)):
    log(x, 138, z, "x" if z in (682, 683) else "z")
for x, z in ((876, 682), (879, 683), (877, 684), (878, 681)):
    log(x, 139, z)

blobs = [(CX, 157.0, CZ, 6.0, 3.2)]
for k in range(7):
    a = math.radians(k * 360 / 7 + 12)
    length, rise = rnd.uniform(6.0, 8.2), rnd.uniform(2.5, 5.0)
    y0 = rnd.randint(146, 149)
    prev = None
    for t in range(15):
        f = t / 14
        p = (round(CX + math.cos(a) * length * f - 0.01), round(y0 + rise * math.sin(f * 1.4)),
             round(CZ + math.sin(a) * length * f - 0.01))
        if p != prev:
            log(*p, "x" if abs(math.cos(a)) > abs(math.sin(a)) else "z")
            prev = p
    blobs.append((prev[0], prev[1] + 1.2, prev[2], rnd.uniform(3.6, 4.6), rnd.uniform(2.1, 2.7)))
for bx, by, bz, br, bh in blobs:
    for x in range(int(bx - br - 1), int(bx + br + 2)):
        for y in range(int(by - bh - 1), int(by + bh + 2)):
            for z in range(int(bz - br - 1), int(bz + br + 2)):
                d = ((x - bx) / br) ** 2 + ((y - by) / bh) ** 2 + ((z - bz) / br) ** 2
                if d <= 1 and (d < 0.65 or rnd.random() < 0.7) and at(x, y, z) == "air":
                    put(x, y, z, "cherry_leaves[persistent=true]")
# hanging lanterns under the canopy
cols = {}
for (x, y, z), s in G.items():
    if "cherry_leaves" in s and rad(x, z) < 13 and y >= 146:
        cols[(x, z)] = min(y, cols.get((x, z), 999))
hung = []
for (x, z) in rnd.sample(sorted(cols), len(cols)):
    if len(hung) >= 30:
        break
    if any(abs(x - a) + abs(z - b) < 4 for a, b in hung):
        continue
    y = cols[(x, z)]
    bottom = max(142, y - rnd.randint(2, 5))
    if any(at(x, yy, z) != "air" for yy in range(bottom, y)):
        continue
    for yy in range(bottom + 1, y):
        put(x, yy, z, "iron_chain[axis=y]")
    late(x, bottom, z, HLANT)
    hung.append((x, z))

# ---- ring of seats (amphitheatre facing the tree) ----
for x in range(862, 894):
    for z in range(667, 699):
        r, u, w = rad(x, z), x - CX, z - CZ
        if abs(u) < 2.6 or abs(w) < 2.6 or abs(abs(u) - abs(w)) < 1.6:
            continue
        o = outward(x, z)
        if 10.4 <= r < 11.5:
            put(x, 138, z, "cherry_stairs[facing=%s]" % o)
        elif 12.4 <= r < 13.5:
            put(x, 138, z, "stripped_dark_oak_wood")
            put(x, 139, z, "dark_oak_stairs[facing=%s]" % o)

# lamp posts around the ring
for sx in (-1, 1):
    for sz in (-1, 1):
        for a, b in ((2, 13), (13, 2), (7, 19), (19, 7)):
            x = 878 + a if sx > 0 else 877 - a
            z = 683 + b if sz > 0 else 682 - b
            put(x, 138, z, "polished_blackstone_wall")
            put(x, 139, z, "dark_oak_fence"); put(x, 140, z, "dark_oak_fence")
            late(x, 141, z, LANT)

# quadrant helper: a, b = distance from the middle lines; sx, sz = quadrant signs
def Q(sx, sz):
    def pos(a, b):
        return (878 + a if sx > 0 else 877 - a), (683 + b if sz > 0 else 682 - b)
    ax_out = "east" if sx > 0 else "west"
    az_out = "south" if sz > 0 else "north"
    return pos, ax_out, az_out

# ---- two feast tables (south-west, south-east) ----
for sx in (-1, 1):
    pos, ox_, oz_ = Q(sx, 1)
    for a in range(8, 16):
        for b in (10, 11, 12, 13, 14):
            x, z = pos(a, b)
            if rad(x, z) < 14:
                continue
            put(x, 137, z, "red_wool" if b in (10, 14) or a in (8, 15) else "red_terracotta")
    for a in range(9, 15):
        x, z = pos(a, 12)
        put(x, 138, z, "dark_oak_slab[type=top]")
        late(x, 139, z, {9: LANT, 10: "cake", 11: "candle[candles=4,lit=true]", 12: "potted_pink_tulip",
                         13: "cake", 14: LANT}[a])
        x, z = pos(a, 11)
        if rad(x, z) >= 14:
            put(x, 138, z, "spruce_stairs[facing=%s]" % OPP[oz_])
        x, z = pos(a, 13)
        put(x, 138, z, "spruce_stairs[facing=%s]" % oz_)
    # buffet barrels at the back
    for a, top in ((8, "potted_oak_sapling"), (9, "cake"), (10, "candle[candles=3,lit=true]"), (11, "potted_cornflower")):
        x, z = pos(a, 18)
        put(x, 138, z, "barrel[facing=up]"); late(x, 139, z, top)
    x, z = pos(12, 17)
    put(x, 138, z, "smoker[facing=%s,lit=true]" % OPP[oz_])
    x, z = pos(13, 16)
    put(x, 138, z, "crafting_table")

# ---- library corner (north-west) ----
pos, ox_, oz_ = Q(-1, -1)
for x in range(854, 878):
    for z in range(659, 683):
        r, a, b = rad(x, z), 877 - x, 682 - z
        if a >= 6 and b >= 6 and 20.3 <= r < 21.7:
            for y in range(138, 143):
                put(x, y, z, "bookshelf")
            put(x, 143, z, "dark_oak_slab[type=bottom]")
            if (a + b) % 4 == 0:
                put(x, 140, z, "ochre_froglight")
for a in range(8, 15):
    for b in range(8, 15):
        x, z = pos(a, b)
        if 14.2 <= rad(x, z) < 20:
            put(x, 137, z, "green_wool" if a in (8, 14) or b in (8, 14) else "green_terracotta")
for a, b in ((11, 11), (12, 11)):
    x, z = pos(a, b)
    put(x, 138, z, "dark_oak_slab[type=top]")
late(*(lambda p: (p[0], 139, p[1]))(pos(11, 11)), "candle[candles=3,lit=true]")
late(*(lambda p: (p[0], 139, p[1]))(pos(12, 11)), "potted_fern")
for a in (11, 12):
    x, z = pos(a, 12); put(x, 138, z, "oak_stairs[facing=north]")
    x, z = pos(a, 10); put(x, 138, z, "oak_stairs[facing=south]")
x, z = pos(14, 12); put(x, 138, z, "lectern[facing=east]")
x, z = pos(9, 15); put(x, 138, z, "enchanting_table")
x, z = pos(15, 9); put(x, 138, z, "cartography_table")
for a, b in ((10, 15), (15, 10)):
    x, z = pos(a, b); put(x, 138, z, "bookshelf"); late(x, 139, z, LANT)

# ---- tea & cushion corner (north-east) ----
pos, ox_, oz_ = Q(1, -1)
for ca, cb, col in ((11, 11, "pink"), (15, 8, "white"), (8, 15, "light_blue")):
    for a in range(ca - 2, ca + 3):
        for b in range(cb - 2, cb + 3):
            x, z = pos(a, b)
            d = abs(a - ca) + abs(b - cb)
            if d <= 3 and 14.0 <= rad(x, z) < 21.5:
                late(x, 138, z, "%s_carpet" % (col if d != 2 else "magenta"))
    x, z = pos(ca, cb)
    put(x, 138, z, "cherry_fence"); late(x, 139, z, "cherry_pressure_plate")
    for da, db in ((2, 0), (-2, 0), (0, 2), (0, -2)):
        x, z = pos(ca + da, cb + db)
        if 14.0 <= rad(x, z) < 21.5:
            f = ("east" if da > 0 else "west") if da else ("north" if db > 0 else "south")
            put(x, 138, z, "bamboo_stairs[facing=%s]" % f)
for a, b in ((14, 14), (17, 11), (11, 17), (18, 7), (7, 18)):
    x, z = pos(a, b)
    if rad(x, z) < 22:
        put(x, 138, z, "decorated_pot"); late(x, 139, z, LANT if (a + b) % 2 == 0 else "potted_bamboo")
x, z = pos(13, 15); put(x, 138, z, "water_cauldron[level=3]")
x, z = pos(15, 13); put(x, 138, z, "brewing_stand")

# ---- cafe bar (west wall) ----
for z in range(678, 688):
    put(859, 138, z, "stripped_spruce_wood" if z not in (678, 687) else "stripped_dark_oak_log")
    if z not in (682, 683):
        put(859, 139, z, "dark_oak_slab[type=bottom]") if False else None
    for y, s in ((138, "barrel[facing=east]"), (139, "spruce_slab[type=top]")):
        if 679 <= z <= 686:
            put(856, y, z, s)
for z, s in zip(range(679, 687), ["potted_allium", "brewing_stand", "candle[candles=3,lit=true]", "cake",
                                  "potted_azalea_bush", "candle[candles=4,lit=true]", "brewing_stand", "potted_dandelion"]):
    late(856, 140, z, s)
for z, s in ((679, LANT), (681, "cake"), (684, "candle[candles=2,lit=true]"), (686, LANT)):
    late(859, 139, z, s)
for z in (679, 681, 683, 684, 686):
    put(861, 138, z, "spruce_stairs[facing=east]")
for z in (678, 687):
    box(859, 859, 139, 141, z, z, "dark_oak_fence")
box(859, 859, 142, 142, 678, 687, "dark_oak_slab[type=bottom]")
for z in (680, 685):
    late(859, 141, z, HLANT)

# ---- fireplace lounge (east wall) ----
box(897, 899, 138, 141, 679, 686, lambda: pick(("bricks", 85), ("granite", 15)))
box(897, 897, 138, 139, 681, 684, "air")
box(898, 899, 142, 150, 681, 684, "bricks")
box(896, 897, 141, 141, 678, 687, "dark_oak_slab[type=top]")
box(896, 896, 137, 137, 679, 686, "polished_deepslate")
for z in range(681, 685):
    put(897, 137, z, "netherrack")
    put(897, 138, z, "campfire[lit=true,facing=west,signal_fire=false]")
for z, s in ((678, LANT), (680, "candle[candles=3,lit=true]"), (685, "potted_red_tulip"), (687, LANT)):
    late(896, 142, z, s)
for x in range(889, 896):
    for z in range(679, 687):
        late(x, 138, z, "red_carpet" if x in (889, 895) or z in (679, 686) else "orange_carpet")
for z in range(680, 686):                                   # long sofa, back to the tree
    put(890, 138, z, "crimson_stairs[facing=west]")
for x in (892, 893, 894):                                   # side sofas
    put(x, 138, 678, "crimson_stairs[facing=north]")
    put(x, 138, 687, "crimson_stairs[facing=south]")
for z in (682, 683):
    put(893, 138, z, "dark_oak_slab[type=top]")
late(893, 139, 682, "cake"); late(893, 139, 683, LANT)

# ---- stage (south) ----
for x in range(871, 885):
    for z in range(699, 706):
        if rad(x, z) < RI:
            put(x, 138, z, "birch_planks" if (x + z) % 2 else "stripped_birch_wood")
for x in range(874, 882):
    put(x, 138, 698, "birch_stairs[facing=south]")
for x in range(871, 885):
    for z in range(701, 706):
        if 21.4 <= rad(x, z) < RI + 0.1:
            for y in range(139, 146):
                put(x, y, z, "red_wool" if x % 3 else "red_nether_bricks")
for x in (871, 872, 883, 884):
    box(x, x, 139, 144, 700, 700, "red_wool")
box(871, 884, 145, 146, 700, 700, "red_wool")
for x in range(873, 883, 3):
    late(x, 144, 700, HLANT)
put(877, 139, 702, "jukebox")
for x in (875, 876, 879, 880):
    put(x, 138, 702, "oak_planks"); put(x, 139, 702, "note_block")
put(878, 139, 702, "chest[facing=north]")
CHESTS_STAGE = (878, 139, 702)
for x in (873, 882):
    late(x, 139, 699, LANT)

# chandeliers hung from the sky, above the four corners
for sx in (-1, 1):
    for sz in (-1, 1):
        x = 878 + 11 if sx > 0 else 877 - 11
        z = 683 + 11 if sz > 0 else 682 - 11
        top = next(y for y in range(148, 170) if at(x, y, z) != "air")
        for y in range(144, top):
            put(x, y, z, "iron_chain[axis=y]")
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            put(x + dx, 144, z + dz, "dark_oak_fence")
            late(x + dx, 143, z + dz, HLANT)
        put(x, 144, z, "dark_oak_planks")
        late(x, 143, z, HLANT)

FLOWERS = ["flowering_azalea", "azalea"]
# potted bushes along the wall where nothing else stands
for x in range(854, 902):
    for z in range(659, 707):
        r = rad(x, z)
        if 21.6 <= r < 22.6 and abs(x - CX) > 3 and at(x, 138, z) == "air" and at(x, 137, z) != "air":
            if (x * 5 + z * 3) % 6 == 0:
                put(x, 137, z, "moss_block"); late(x, 138, z, rnd.choice(FLOWERS))
            elif (x * 5 + z * 3) % 13 == 0:
                put(x, 138, z, "barrel[facing=up]"); late(x, 139, z, LANT)

# =====================================================================
# entities and containers
# =====================================================================
CMDS = []

def text(msg, x, y, z, scale, color, yaw):
    tag = "lbr%d" % len(CMDS)
    CMDS.append('minecraft:summon text_display %.2f %.2f %.2f {Tags:["lbr","%s"],Rotation:[%df,0f],background:0,'
                'text:{text:"%s",color:"%s",bold:true}}' % (x, y, z, tag, yaw, msg, color))
    CMDS.append('minecraft:data merge entity @e[tag=%s,limit=1] {transformation:{translation:[0f,0f,0f],'
                'scale:[%.1ff,%.1ff,%.1ff],left_rotation:[0f,0f,0f,1f],right_rotation:[0f,0f,0f,1f]}}'
                % (tag, scale, scale, scale))

text("BÜYÜK LABİRENT", 878.0, 143.65, 591.96, 2.2, "#FFD75A", 180)
text("Sonunda bir sürpriz var...", 878.0, 143.15, 591.96, 1.0, "#FFFFFF", 180)
text("Başardın!", 878.0, 141.5, 662.95, 2.4, "#FFD75A", 180)
text("Hoş geldin", 878.0, 140.9, 662.95, 1.4, "#FFFFFF", 180)
for x, y, z, v in ((894.5, 138.1, 680.5, "red"), (894.5, 138.1, 685.5, "calico"),
                   (870.5, 138.1, 673.5, "white")):
    CMDS.append('minecraft:summon cat %.1f %.2f %.1f {Tags:["lbr"],NoAI:1b,PersistenceRequired:1b,Invulnerable:1b,'
                'variant:"minecraft:%s"}' % (x, y, z, v))
for x, y, z in rnd.sample(sorted(WATER), 8):
    CMDS.append('minecraft:summon tropical_fish %.1f %.2f %.1f {Tags:["lbr"],PersistenceRequired:1b,Invulnerable:1b}'
                % (x + .5, y + .2, z + .5))
for k, (x, y, z) in enumerate(CHESTS):
    item, n = [("cookie", 16), ("golden_carrot", 8), ("pumpkin_pie", 6), ("sweet_berries", 12)][k % 4]
    CMDS.append('minecraft:item replace block %d %d %d container.13 with minecraft:%s %d' % (x, y, z, item, n))
sx_, sy_, sz_ = CHESTS_STAGE
for k, disc in enumerate(["cat", "chirp", "mall", "stal", "wait", "otherside"]):
    CMDS.append('minecraft:item replace block %d %d %d container.%d with minecraft:music_disc_%s' % (sx_, sy_, sz_, 10 + k, disc))

# =====================================================================
# checks (offline, no spoilers in the output)
# =====================================================================
def passable(s):
    return s == "air" or s.endswith("_carpet") or s.startswith("pink_petals") or s in (
        "pink_tulip", "white_tulip", "allium", "lily_of_the_valley", "azure_bluet")

def walk_check():
    def free(x, z):
        return passable(at(x, 138, z)) and passable(at(x, 139, z)) and (x, 137, z) not in WATER
    s = (877, 590)
    seen, q = {s}, deque([s])
    while q:
        x, z = q.popleft()
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            n = (x + dx, z + dz)
            if n not in seen and 846 <= n[0] <= 909 and 590 <= n[1] <= 707 and free(*n):
                seen.add(n); q.append(n)
    return seen

def water_check():
    bad = 0
    for x, y, z in WATER:
        for nx, ny, nz in ((x + 1, y, z), (x - 1, y, z), (x, y, z + 1), (x, y, z - 1), (x, y - 1, z)):
            if (nx, ny, nz) not in WATER and at(nx, ny, nz) in ("air",):
                bad += 1
    return bad

def light_check(reach):
    emit = {"lantern": 15, "soul_lantern": 10, "shroomlight": 15, "sea_lantern": 15, "ochre_froglight": 15,
            "pearlescent_froglight": 15, "campfire": 15, "jukebox": 0, "candle": 9}
    clear = ("air", "leaves", "chain", "fence", "wall", "slab", "stairs", "carpet", "petals", "lantern", "candle",
             "potted", "tulip", "allium", "lily", "azure", "azalea", "cake", "water", "plate", "stand")
    L, q = {}, deque()
    for d in (G, LATE):
        for p, s in d.items():
            b = s.split(":")[1].split("[")[0]
            if b in emit and emit[b]:
                L[p] = emit[b]; q.append(p)
    while q:
        x, y, z = p = q.popleft()
        for n in ((x+1,y,z),(x-1,y,z),(x,y+1,z),(x,y-1,z),(x,y,z+1),(x,y,z-1)):
            if n[1] < 136 or n[1] > 150:
                continue
            s = at(*n)
            if not any(c in s for c in clear):
                continue
            v = L[p] - 1
            if v > L.get(n, 0):
                L[n] = v; q.append(n)
    vals = [L.get((x, 138, z), 0) for x, z in reach if z >= 592]
    return min(vals), sum(v == 0 for v in vals)

def wait():
    while True:
        st = json.loads(rpc("build_status", {"wait_seconds": 90}, 150))
        if not st.get("running") and not st.get("queued_jobs"):
            return st

if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "dry"
    reach = walk_check()
    inside = {(x, z) for x, z in reach if rad(x, z) < RI}
    print("blocks", len(G), "attached", len(LATE), "water", len(WATER), "cmds", len(CMDS), "longest", max(map(len, CMDS)))
    print("maze solution cells", len(PATH), "of", N * N, "| dead ends", len(deads))
    print("entrance->venue walkable:", len(inside) > 200, "| venue floor reachable", len(inside))
    spots = {"w": (862, 682), "e": (888, 682), "s": (877, 697), "nw": (866, 671), "ne": (889, 671),
             "sw": (866, 693), "se": (889, 693), "island": (877, 678)}
    print("zones unreachable:", [k for k, p in spots.items()
                                 if not any(abs(a - p[0]) + abs(b - p[1]) <= 2 for a, b in reach)])
    print("water leaks", water_check(), "| min floor light, dark cells", light_check(reach))
    if mode == "blocks":
        for d in (G, LATE, WATER):
            blocks = [[x, y, z, s] for (x, y, z), s in sorted(d.items(), key=lambda kv: kv[0][1])]
            for k in range(0, len(blocks), 90000):
                print(str(rpc("place_blocks", {"blocks": blocks[k:k + 90000], "auto_connect": True}))[:300])
                st = wait()
                print(json.dumps(st)[:600])
    elif mode == "deco":
        assert max(map(len, CMDS)) < 256
        bad = []
        for c in CMDS:
            r = str(rpc("run_command", {"command": c}))
            if not ("Summoned" in r or "Replaced" in r or "Modified" in r):
                bad.append((c.split()[0:3], r[:160]))
        print(len(CMDS), "sent;", len(bad), "without success feedback")
        for b in bad[:5]:
            print(b)
