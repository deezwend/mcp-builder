import json
import math
import os
import random
from collections import deque

BLUEPRINT_DIR = r"C:\Users\remix\mcp-servers\mcpbuilder\blueprints"
os.makedirs(BLUEPRINT_DIR, exist_ok=True)


def make_palette_and_layers(blocks_dict, ox, oy, oz, sx, sy, sz):
    chars = (
        "0123456789"
        "abcdefghijklmnopqrstuvwxyz"
        "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        "!#$%&()*+,-./:;<=>?@[]^_`{|}~"
    )
    states = sorted(set(blocks_dict.values()))
    if len(states) > len(chars):
        raise ValueError(f"Too many unique block states: {len(states)} > {len(chars)}")
    state_to_char = {st: chars[i] for i, st in enumerate(states)}
    palette = {chars[i]: st for i, st in enumerate(states)}

    layers = []
    for dy in range(sy):
        wy = oy + dy
        rows = []
        for dz in range(sz):
            wz = oz + dz
            row = [" "] * sx
            for dx in range(sx):
                wx = ox + dx
                st = blocks_dict.get((wx, wy, wz))
                if st is not None:
                    row[dx] = state_to_char[st]
            rows.append("".join(row))
        layers.append(rows)
    return palette, layers


def save_blueprint(name, blocks_dict, ox, oy, oz, sx, sy, sz):
    palette, layers = make_palette_and_layers(blocks_dict, ox, oy, oz, sx, sy, sz)
    bp = {
        "format": "mcpbuilder-blueprint/1",
        "name": name,
        "origin": [ox, oy, oz],
        "size": [sx, sy, sz],
        "palette": palette,
        "layers": layers,
    }
    path = os.path.join(BLUEPRINT_DIR, f"{name}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(bp, f, separators=(",", ":"))
    print(f"Saved {path}: {len(blocks_dict)} blocks, {len(palette)} states, size={[sx, sy, sz]}")
    return path


# =============================================================================
# PART 1: SUN-BAKED ANCIENT DESERT TEMPLE LABYRINTH (x=288..348, z=383..443)
# Player starts at South (z=448) looking North (-z)!
# Entrance: cell (7, 14) at z=443 -> Exit: cell (7, 0) at z=383
# =============================================================================
COLS, ROWS = 15, 15
START_CELL = (7, 14)
END_CELL = (7, 0)


def generate_maze(seed):
    rng = random.Random(seed)
    visited = [[False] * COLS for _ in range(ROWS)]
    passages = set()

    stack = [START_CELL]
    visited[START_CELL[1]][START_CELL[0]] = True

    while stack:
        c, r = stack[-1]
        nbrs = []
        for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nc, nr = c + dc, r + dr
            if 0 <= nc < COLS and 0 <= nr < ROWS and not visited[nr][nc]:
                nbrs.append((nc, nr))
        if nbrs:
            nxt = rng.choice(nbrs)
            visited[nxt[1]][nxt[0]] = True
            passages.add(frozenset(((c, r), nxt)))
            stack.append(nxt)
        else:
            stack.pop()

    # Add ~14 strategic loops to prevent simple wall-hugging
    all_walls = []
    for r in range(ROWS):
        for c in range(COLS):
            if c + 1 < COLS:
                e = frozenset(((c, r), (c + 1, r)))
                if e not in passages:
                    all_walls.append(e)
            if r + 1 < ROWS:
                e = frozenset(((c, r), (c, r + 1)))
                if e not in passages:
                    all_walls.append(e)
    rng.shuffle(all_walls)
    for e in all_walls[:14]:
        passages.add(e)
    return passages


def solve_bfs(passages):
    q = deque([(START_CELL, [START_CELL])])
    seen = {START_CELL}
    while q:
        cur, path = q.popleft()
        if cur == END_CELL:
            return path
        c, r = cur
        for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nxt = (c + dc, r + dr)
            if 0 <= nxt[0] < COLS and 0 <= nxt[1] < ROWS and nxt not in seen:
                if frozenset((cur, nxt)) in passages:
                    seen.add(nxt)
                    q.append((nxt, path + [nxt]))
    return None


best_seed = None
best_passages = None
best_path = None
for s in range(500, 750):
    p = generate_maze(s)
    path = solve_bfs(p)
    if path and (best_path is None or len(path) > len(best_path)):
        best_seed = s
        best_passages = p
        best_path = path

print(f"Best desert maze seed={best_seed}: shortest path = {len(best_path)} cells (~{len(best_path)*4} blocks)!")
solution_set = set(best_path)

# Blueprint bounds: x=288..348 (61), y=137..152 (16), z=373..446 (74)
LAB_OX, LAB_OY, LAB_OZ = 288, 137, 373
LAB_SX, LAB_SY, LAB_SZ = 61, 16, 74
lab = {}


def lput(x, y, z, st):
    if LAB_OX <= x < LAB_OX + LAB_SX and LAB_OY <= y < LAB_OY + LAB_SY and LAB_OZ <= z < LAB_OZ + LAB_SZ:
        lab[(x, y, z)] = st


def lfill(x1, y1, z1, x2, y2, z2, st):
    for x in range(min(x1, x2), max(x1, x2) + 1):
        for y in range(min(y1, y2), max(y1, y2) + 1):
            for z in range(min(z1, z2), max(z1, z2) + 1):
                lput(x, y, z, st)


MAZE_X0 = 288
MAZE_Z0 = 383

# 1) Carve all 15x15 cells
for r in range(ROWS):
    for c in range(COLS):
        cx = MAZE_X0 + 1 + 4 * c
        cz = MAZE_Z0 + 1 + 4 * r
        lfill(cx, 138, cz, cx + 2, 144, cz + 2, "minecraft:air")
        lput(cx + 1, 137, cz + 1, "minecraft:chiseled_sandstone")

        deg = sum(
            1 for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1))
            if frozenset(((c, r), (c + dc, r + dr))) in best_passages
        )
        if deg >= 3 or (c, r) in (START_CELL, END_CELL) or ((c + r) % 3 == 0 and deg == 2):
            lput(cx + 1, 144, cz + 1, "minecraft:lantern[hanging=true]")

# 2) Carve passages
for edge in best_passages:
    (c1, r1), (c2, r2) = tuple(edge)
    if c1 == c2:
        r_min = min(r1, r2)
        wx = MAZE_X0 + 1 + 4 * c1
        wz = MAZE_Z0 + 4 * (r_min + 1)
        lfill(wx, 138, wz, wx + 2, 144, wz, "minecraft:air")
        lput(wx + 1, 137, wz, "minecraft:orange_terracotta")
    else:
        c_min = min(c1, c2)
        wx = MAZE_X0 + 4 * (c_min + 1)
        wz = MAZE_Z0 + 1 + 4 * r1
        lfill(wx, 138, wz, wx, 144, wz + 2, "minecraft:air")
        lput(wx, 137, wz + 1, "minecraft:orange_terracotta")

# 3) Pharaonic Relic Shrines in dead ends (not on solution path!)
dead_ends = []
for r in range(ROWS):
    for c in range(COLS):
        if (c, r) in solution_set:
            continue
        deg = sum(
            1 for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1))
            if frozenset(((c, r), (c + dc, r + dr))) in best_passages
        )
        if deg == 1:
            dead_ends.append((c, r))

rng_shrine = random.Random(99)
rng_shrine.shuffle(dead_ends)
for idx, (c, r) in enumerate(dead_ends[:8]):
    cx = MAZE_X0 + 2 + 4 * c
    cz = MAZE_Z0 + 2 + 4 * r
    if idx % 3 == 0:
        lput(cx, 138, cz, "minecraft:gold_block")
        lput(cx, 139, cz, "minecraft:lapis_block")
        lput(cx, 140, cz, "minecraft:ochre_froglight")
    elif idx % 3 == 1:
        lput(cx, 138, cz, "minecraft:chiseled_red_sandstone")
        lput(cx, 139, cz, "minecraft:lantern[hanging=false]")
    else:
        lput(cx, 138, cz, "minecraft:lapis_block")
        lput(cx, 139, cz, "minecraft:gold_block")
        lput(cx, 140, cz, "minecraft:lantern[hanging=false]")

# 4) Grand Egyptian Pylon Entrance Gatehouse (South face z=443..446, centered at x=318!)
# Welcome plaza
lfill(312, 137, 444, 324, 137, 446, "minecraft:smooth_sandstone")
lfill(317, 137, 443, 319, 137, 446, "minecraft:red_sandstone")

# Carve grand south entrance through z=443
lfill(317, 138, 443, 319, 142, 443, "minecraft:air")
lput(317, 142, 443, "minecraft:sandstone_stairs[facing=west,half=top]")
lput(319, 142, 443, "minecraft:sandstone_stairs[facing=east,half=top]")

# Twin monumental Egyptian Temple Pylons (x=312..315 and x=321..324, z=443..445)
for px_start in (312, 321):
    lfill(px_start, 138, 443, px_start + 3, 138, 445, "minecraft:cut_sandstone")
    lfill(px_start, 139, 443, px_start + 3, 149, 444, "minecraft:smooth_sandstone")
    # Blue lapis & gold pharaonic frieze bands
    lfill(px_start, 144, 444, px_start + 3, 144, 444, "minecraft:lapis_block")
    lfill(px_start, 145, 444, px_start + 3, 145, 444, "minecraft:gold_block")
    lfill(px_start, 146, 444, px_start + 3, 146, 444, "minecraft:lapis_block")
    # Stepped temple top
    lfill(px_start, 150, 443, px_start + 3, 150, 444, "minecraft:cut_sandstone")
    lfill(px_start + 1, 151, 444, px_start + 2, 151, 444, "minecraft:gold_block")
    lput(px_start + 1, 152, 444, "minecraft:ochre_froglight")
    lput(px_start + 2, 152, 444, "minecraft:ochre_froglight")

# Connecting temple lintel & sun-disc emblem (x=316..320, z=443..444, y=143..149)
lfill(316, 143, 443, 320, 148, 444, "minecraft:smooth_sandstone")
lfill(316, 145, 444, 320, 145, 444, "minecraft:orange_terracotta")
lput(318, 146, 444, "minecraft:gold_block")
lput(317, 146, 444, "minecraft:lapis_block")
lput(319, 146, 444, "minecraft:lapis_block")
lput(318, 147, 444, "minecraft:ochre_froglight")
lfill(316, 149, 443, 320, 149, 444, "minecraft:cut_sandstone")
lput(318, 142, 444, "minecraft:lantern[hanging=true]")

# Twin Blazing Warm Fire Braziers in front of the pylons (z=446)
for bx in (313, 323):
    lfill(bx - 1, 138, 446, bx + 1, 138, 446, "minecraft:cut_sandstone")
    lput(bx, 139, 446, "minecraft:gold_block")
    lput(bx, 140, 446, "minecraft:campfire[lit=true]")

# 5) Warm Timber & Lantern Transition Tunnel (z=373..383, x=316..320, y=137..143)
# Carves through maze north wall (z=383), tunnel (z=375..382), outer hall wall (z=374), inner hall wall (z=373)!
lfill(317, 138, 373, 319, 142, 383, "minecraft:air")
lfill(317, 137, 373, 319, 137, 383, "minecraft:spruce_planks")
lfill(318, 138, 373, 318, 138, 382, "minecraft:red_carpet")
lfill(317, 143, 374, 319, 143, 382, "minecraft:dark_oak_planks")

for tz in range(375, 383):
    if tz % 3 == 0:
        lfill(316, 138, tz, 316, 142, tz, "minecraft:dark_oak_log[axis=y]")
        lfill(320, 138, tz, 320, 142, tz, "minecraft:dark_oak_log[axis=y]")
        lput(318, 142, tz, "minecraft:lantern[hanging=true]")
    else:
        lfill(316, 138, tz, 316, 142, tz, "minecraft:stone_bricks")
        lfill(320, 138, tz, 320, 142, tz, "minecraft:stone_bricks")

save_blueprint("desert_labyrinth", lab, LAB_OX, LAB_OY, LAB_OZ, LAB_SX, LAB_SY, LAB_SZ)


# =============================================================================
# PART 2: THE GRAND HIDDEN GATHERING HALL, TAVERN, HOT SPRING & AMPHITHEATER
# Interior: x=289..347 (59), y=136..164 (29), z=320..373 (54)
# Center: x=318, z=348
# =============================================================================
HAL_OX, HAL_OY, HAL_OZ = 289, 136, 320
HAL_SX, HAL_SY, HAL_SZ = 59, 29, 54
hal = {}


def hput(x, y, z, st):
    if HAL_OX <= x < HAL_OX + HAL_SX and HAL_OY <= y < HAL_OY + HAL_SY and HAL_OZ <= z < HAL_OZ + HAL_SZ:
        hal[(x, y, z)] = st


def hfill(x1, y1, z1, x2, y2, z2, st):
    for x in range(min(x1, x2), max(x1, x2) + 1):
        for y in range(min(y1, y2), max(y1, y2) + 1):
            for z in range(min(z1, z2), max(z1, z2) + 1):
                hput(x, y, z, st)


HCX, HCZ = 318, 349

# 1) WARM TIMBER PILASTERS, BEAMS, VAULTED RAFTERS & GLOWING SUNLIT WINDOWS
# Vertical dark oak pilasters every 6 blocks around all 4 walls
for px in range(290, 347, 6):
    hfill(px, 138, 320, px, 163, 320, "minecraft:dark_oak_log[axis=y]")
    if not (316 <= px <= 320):
        hfill(px, 138, 373, px, 163, 373, "minecraft:dark_oak_log[axis=y]")
for pz in range(321, 373, 6):
    hfill(289, 138, pz, 289, 163, pz, "minecraft:dark_oak_log[axis=y]")
    hfill(347, 138, pz, 347, 163, pz, "minecraft:dark_oak_log[axis=y]")

# Horizontal collar beams at y=145 and y=156
hfill(289, 145, 320, 347, 145, 320, "minecraft:dark_oak_log[axis=x]")
hfill(289, 156, 320, 347, 156, 320, "minecraft:dark_oak_log[axis=x]")
hfill(289, 145, 373, 347, 145, 373, "minecraft:dark_oak_log[axis=x]")
hfill(289, 156, 373, 347, 156, 373, "minecraft:dark_oak_log[axis=x]")
hfill(289, 145, 321, 289, 145, 372, "minecraft:dark_oak_log[axis=z]")
hfill(289, 156, 321, 289, 156, 372, "minecraft:dark_oak_log[axis=z]")
hfill(347, 145, 321, 347, 145, 372, "minecraft:dark_oak_log[axis=z]")
hfill(347, 156, 321, 347, 156, 372, "minecraft:dark_oak_log[axis=z]")

# Warm glowing arched tavern windows on upper East & West walls (y=149..154)
for wz_c in (330, 342, 354, 366):
    for wx_wall in (289, 347):
        hfill(wx_wall, 149, wz_c - 1, wx_wall, 153, wz_c + 1, "minecraft:ochre_froglight")
        hput(wx_wall, 154, wz_c, "minecraft:ochre_froglight")
        # Glass pane inlay on interior face
        wx_in = 290 if wx_wall == 289 else 346
        hfill(wx_in, 149, wz_c - 1, wx_in, 153, wz_c + 1, "minecraft:yellow_stained_glass")
        hput(wx_in, 154, wz_c, "minecraft:yellow_stained_glass")

# Overhead massive timber roof rafters spanning East-West every 8 blocks
for rz in range(324, 370, 8):
    hfill(290, 163, rz, 346, 163, rz, "minecraft:dark_oak_log[axis=x]")
    # Diagonal knee braces
    for d in range(1, 5):
        hput(289 + d, 163 - d, rz, "minecraft:dark_oak_planks")
        hput(347 - d, 163 - d, rz, "minecraft:dark_oak_planks")

# 2) 5 GIANT HANGING GOLDEN & LANTERN CHANDELIERS
chandeliers = [
    (HCX, 156, HCZ),        # Center over hearth
    (304, 155, 340),        # NW
    (332, 155, 340),        # NE
    (304, 155, 360),        # SW
    (332, 155, 360),        # SE
]
for cx, cy, cz in chandeliers:
    # Suspension rod from ceiling y=163 down to cy+1
    hfill(cx, cy + 1, cz, cx, 163, cz, "minecraft:iron_bars")
    hput(cx, cy, cz, "minecraft:gold_block")
    hput(cx, cy - 1, cz, "minecraft:ochre_froglight")
    # Cross arms with hanging lanterns
    for dx, dz in ((2, 0), (-2, 0), (0, 2), (0, -2), (1, 0), (-1, 0), (0, 1), (0, -1)):
        if abs(dx) + abs(dz) == 1:
            hput(cx + dx, cy, cz + dz, "minecraft:dark_oak_planks")
        else:
            hput(cx + dx, cy, cz + dz, "minecraft:gold_block")
            hput(cx + dx, cy + 1, cz + dz, "minecraft:ochre_froglight")
            hput(cx + dx, cy - 1, cz + dz, "minecraft:lantern[hanging=true]")

# 3) MAIN ENTRANCE RED-CARPET PROMENADE (z=360..372, x=316..320)
hfill(316, 137, 360, 320, 137, 372, "minecraft:dark_oak_planks")
hfill(317, 138, 360, 319, 138, 372, "minecraft:red_carpet")
# Grand entrance archway inside the hall (z=372)
hfill(316, 138, 372, 316, 143, 372, "minecraft:dark_oak_log[axis=y]")
hfill(320, 138, 372, 320, 143, 372, "minecraft:dark_oak_log[axis=y]")
hfill(316, 143, 372, 320, 143, 372, "minecraft:dark_oak_log[axis=x]")
hput(318, 144, 372, "minecraft:gold_block")
hput(318, 142, 372, "minecraft:lantern[hanging=true]")

# 4) ZONE 1 (CENTER): GRAND ROUNDTABLE COUNCIL RING & BLAZING CENTRAL HEARTH (318, 138, 349)
# Octagonal stone hearth floor (radius 9)
for dx in range(-9, 10):
    for dz in range(-9, 10):
        d = math.hypot(dx, dz)
        if d <= 9.2:
            if d <= 2.3:
                hput(HCX + dx, 137, HCZ + dz, "minecraft:bricks")
            elif d <= 3.3:
                hput(HCX + dx, 137, HCZ + dz, "minecraft:polished_deepslate")
            elif d <= 7.8:
                hput(HCX + dx, 137, HCZ + dz, "minecraft:dark_oak_planks")
            else:
                hput(HCX + dx, 137, HCZ + dz, "minecraft:stone_bricks")

# Blazing central bonfire pit (3x3 campfires surrounded by low stone rim)
hfill(HCX - 1, 138, HCZ - 1, HCX + 1, 138, HCZ + 1, "minecraft:campfire[lit=true]")
for dx, dz in [(-2, -1), (-2, 0), (-2, 1), (2, -1), (2, 0), (2, 1), (-1, -2), (0, -2), (1, -2), (-1, 2), (0, 2), (1, 2)]:
    hput(HCX + dx, 138, HCZ + dz, "minecraft:stone_brick_slab[type=bottom]")

# Suspended Grand Chimney Hood above the fire (y=144..163)
for dy in range(4):
    r_hood = 3 - dy
    if r_hood >= 1:
        for dx in range(-r_hood, r_hood + 1):
            for dz in range(-r_hood, r_hood + 1):
                if abs(dx) == r_hood or abs(dz) == r_hood:
                    hput(HCX + dx, 144 + dy, HCZ + dz, "minecraft:bricks" if dy > 0 else "minecraft:polished_deepslate")
# Chimney flue up to ceiling
for y_flue in range(148, 164):
    for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        hput(HCX + dx, y_flue, HCZ + dz, "minecraft:bricks")
# 4 iron-bar chains holding the hood corners
for dx, dz in ((-3, -3), (3, -3), (-3, 3), (3, 3)):
    hput(HCX + dx, 144, HCZ + dz, "minecraft:gold_block")
    hput(HCX + dx, 143, HCZ + dz, "minecraft:lantern[hanging=true]")

# Grand Roundtable Council Seating Ring (16 seats + feast tables around the fire!)
# North, South, East, West seating arcs at distance 5..7
# North arc (facing south toward fire)
for sx in (HCX - 3, HCX - 1, HCX + 1, HCX + 3):
    hput(sx, 138, HCZ - 6, "minecraft:spruce_stairs[facing=north,half=bottom]")
hfill(HCX - 3, 138, HCZ - 4, HCX + 3, 138, HCZ - 4, "minecraft:dark_oak_slab[type=top]")
hput(HCX, 139, HCZ - 4, "minecraft:cake")
hput(HCX - 2, 139, HCZ - 4, "minecraft:lantern[hanging=false]")
hput(HCX + 2, 139, HCZ - 4, "minecraft:lantern[hanging=false]")

# South arc (facing north toward fire)
for sx in (HCX - 3, HCX - 1, HCX + 1, HCX + 3):
    hput(sx, 138, HCZ + 6, "minecraft:spruce_stairs[facing=south,half=bottom]")
hfill(HCX - 3, 138, HCZ + 4, HCX + 3, 138, HCZ + 4, "minecraft:dark_oak_slab[type=top]")
hput(HCX, 139, HCZ + 4, "minecraft:cake")
hput(HCX - 2, 139, HCZ + 4, "minecraft:lantern[hanging=false]")
hput(HCX + 2, 139, HCZ + 4, "minecraft:lantern[hanging=false]")

# West arc (facing east toward fire)
for sz in (HCZ - 3, HCZ - 1, HCZ + 1, HCZ + 3):
    hput(HCX - 6, 138, sz, "minecraft:spruce_stairs[facing=west,half=bottom]")
hfill(HCX - 4, 138, HCZ - 3, HCX - 4, 138, HCZ + 3, "minecraft:dark_oak_slab[type=top]")
hput(HCX - 4, 139, HCZ, "minecraft:cake")

# East arc (facing west toward fire)
for sz in (HCZ - 3, HCZ - 1, HCZ + 1, HCZ + 3):
    hput(HCX + 6, 138, sz, "minecraft:spruce_stairs[facing=east,half=bottom]")
hfill(HCX + 4, 138, HCZ - 3, HCX + 4, 138, HCZ + 3, "minecraft:dark_oak_slab[type=top]")
hput(HCX + 4, 139, HCZ, "minecraft:cake")

# 5) ZONE 2 (WEST WING): GRAND TAVERN BAR, KEG WALL & FEAST TABLES (x=290..305, z=336..362)
# Back keg wall along x=290 (z=340..358)
for kz in range(341, 358):
    hput(290, 138, kz, "minecraft:barrel[facing=east]")
    hput(290, 139, kz, "minecraft:barrel[facing=east]")
    if kz % 2 == 0:
        hput(290, 141, kz, "minecraft:barrel[facing=east]")
        hput(290, 142, kz, "minecraft:barrel[facing=east]")
    else:
        hput(290, 141, kz, "minecraft:bookshelf")
        hput(290, 142, kz, "minecraft:lantern[hanging=false]")

# Curved Tavern Bar Counter at x=294 (z=340..358)
hfill(294, 138, 340, 294, 138, 358, "minecraft:dark_oak_planks")
hfill(291, 138, 340, 293, 138, 340, "minecraft:dark_oak_planks")
hfill(291, 138, 358, 293, 138, 358, "minecraft:dark_oak_planks")
# Brewing stands, cakes, lanterns on the bar counter
for bz in (342, 347, 351, 356):
    hput(294, 139, bz, "minecraft:lantern[hanging=false]")
for bz in (344, 354):
    hput(294, 139, bz, "minecraft:brewing_stand")
hput(294, 139, 349, "minecraft:cake")
hput(291, 138, 349, "minecraft:cauldron")
# Barstools along x=296
for bz in range(341, 358, 2):
    hput(296, 138, bz, "minecraft:oak_fence")
    hput(296, 139, bz, "minecraft:spruce_pressure_plate")

# Two Long Banquet Feast Tables (x=301..303, z=340..346 and z=352..358)
for tz0 in (340, 352):
    hfill(302, 138, tz0, 302, 138, tz0 + 6, "minecraft:dark_oak_planks")
    hput(302, 139, tz0 + 1, "minecraft:lantern[hanging=false]")
    hput(302, 139, tz0 + 3, "minecraft:cake")
    hput(302, 139, tz0 + 5, "minecraft:lantern[hanging=false]")
    for b_z in (tz0 + 1, tz0 + 3, tz0 + 5):
        hput(300, 138, b_z, "minecraft:spruce_stairs[facing=west,half=bottom]")
        hput(304, 138, b_z, "minecraft:spruce_stairs[facing=east,half=bottom]")

# 6) ZONE 3 (EAST WING): STEAMING INDOOR HOT-SPRING SPA & BAMBOO GARDEN (x=332..346, z=336..362)
# Stone & moss spa deck border
hfill(332, 137, 338, 345, 137, 360, "minecraft:moss_block")
# Sunken glowing prismarine pool (x=334..343, z=340..358)
hfill(334, 136, 340, 343, 136, 358, "minecraft:prismarine_bricks")
hfill(334, 137, 340, 343, 137, 358, "minecraft:water")
# Underwater glowing sea lanterns & bubbling magma vents
for sx in (335, 338, 341):
    for sz in (342, 347, 351, 356):
        hput(sx, 136, sz, "minecraft:sea_lantern" if (sx + sz) % 2 == 0 else "minecraft:magma_block")
# Cozy wooden entry steps into the hot spring
for sz in (348, 349, 350):
    hput(333, 137, sz, "minecraft:spruce_planks")
# Lush bamboo, azalea & glowing spa lanterns around the pool rim
for bz in (339, 344, 354, 359):
    hput(345, 138, bz, "minecraft:flowering_azalea")
    hput(344, 138, bz, "minecraft:bamboo")
    hput(344, 139, bz, "minecraft:bamboo")
    hput(344, 140, bz, "minecraft:bamboo")
    hput(344, 141, bz, "minecraft:bamboo")
for lx, lz in [(333, 339), (333, 359), (344, 339), (344, 359)]:
    hput(lx, 138, lz, "minecraft:dark_oak_fence")
    hput(lx, 139, lz, "minecraft:lantern[hanging=false]")

# 7) ZONE 4 (NORTH END): GRAND PERFORMANCE STAGE & AMPHITHEATER (x=302..334, z=321..335)
# Raised 2-block stage (y=138..139, x=305..331, z=321..329)
hfill(305, 138, 321, 331, 139, 329, "minecraft:dark_oak_planks")
hfill(306, 139, 322, 330, 139, 328, "minecraft:red_wool")
# Golden stage trim & footlights along front edge z=329
hfill(305, 139, 329, 331, 139, 329, "minecraft:gold_block")
for fx in range(307, 330, 4):
    hput(fx, 139, 329, "minecraft:ochre_froglight")
# Twin side staircases up to stage (x=304 and x=332)
for sz in (327, 328):
    hput(304, 138, sz, "minecraft:spruce_stairs[facing=east,half=bottom]")
    hput(305, 139, sz, "minecraft:spruce_stairs[facing=east,half=bottom]")
    hput(332, 138, sz, "minecraft:spruce_stairs[facing=west,half=bottom]")
    hput(331, 139, sz, "minecraft:spruce_stairs[facing=west,half=bottom]")
# Dramatic crimson velvet stage curtains (x=305..307 and x=329..331, y=140..150, z=322..328)
hfill(305, 140, 322, 306, 150, 328, "minecraft:red_wool")
hfill(330, 140, 322, 331, 150, 328, "minecraft:red_wool")
hfill(305, 150, 328, 331, 151, 328, "minecraft:red_wool")
hfill(307, 150, 329, 329, 150, 329, "minecraft:gold_block")
# Glowing marquee lights across top of stage
for mx in range(309, 328, 3):
    hput(mx, 150, 329, "minecraft:ochre_froglight")
# Stage instruments & speaker podium!
hput(318, 140, 327, "minecraft:lectern[facing=south]")
hput(314, 140, 325, "minecraft:jukebox")
hput(312, 140, 325, "minecraft:note_block")
hput(313, 140, 324, "minecraft:note_block")
hput(322, 140, 325, "minecraft:jukebox")
hput(324, 140, 325, "minecraft:note_block")
hput(323, 140, 324, "minecraft:note_block")
# Amphitheater audience seating rows facing north toward the stage (z=332 & z=334)
for sx in range(308, 329):
    if abs(sx - 318) >= 2:  # center aisle open
        hput(sx, 138, 332, "minecraft:spruce_stairs[facing=south,half=bottom]")
        hput(sx, 138, 334, "minecraft:spruce_stairs[facing=south,half=bottom]")

# 8) ZONE 5 (SECOND FLOOR, y=146): 360° WRAP-AROUND MEZZANINE BALCONY & VIP BOOTHS!
# West balcony (x=290..295, z=321..372)
hfill(290, 145, 321, 295, 145, 372, "minecraft:dark_oak_planks")
hfill(295, 146, 321, 295, 146, 372, "minecraft:spruce_fence")
# East balcony (x=341..346, z=321..372)
hfill(341, 145, 321, 346, 145, 372, "minecraft:dark_oak_planks")
hfill(341, 146, 321, 341, 146, 372, "minecraft:spruce_fence")
# South balcony (x=296..340, z=366..372)
hfill(296, 145, 366, 340, 145, 372, "minecraft:dark_oak_planks")
hfill(296, 146, 366, 340, 146, 366, "minecraft:spruce_fence")

# Balcony support pillars down to floor
for bz in (330, 342, 354, 366):
    hfill(295, 138, bz, 295, 145, bz, "minecraft:dark_oak_log[axis=y]")
    hfill(341, 138, bz, 341, 145, bz, "minecraft:dark_oak_log[axis=y]")
    hput(295, 147, bz, "minecraft:lantern[hanging=false]")
    hput(341, 147, bz, "minecraft:lantern[hanging=false]")
for bx in (304, 312, 324, 332):
    hfill(bx, 138, 366, bx, 145, 366, "minecraft:dark_oak_log[axis=y]")
    hput(bx, 147, 366, "minecraft:lantern[hanging=false]")

# Twin Sweeping Grand Staircases up to the South Balcony!
# West staircase: starts at x=306, z=365 going west to x=298, climbing y=138 -> y=145!
# Open landing slot in South balcony railing at x=297..298, z=366
hfill(297, 146, 366, 298, 146, 366, "minecraft:air")
for step in range(8):
    sx = 305 - step
    sy = 138 + step
    hfill(sx, sy, 364, sx, sy, 365, "minecraft:spruce_stairs[facing=west,half=bottom]")
    if sy > 138:
        hfill(sx, sy - 1, 364, sx, sy - 1, 365, "minecraft:dark_oak_planks")
# Clear headroom over west stairs
hfill(298, 145, 364, 305, 145, 365, "minecraft:air")
# Connect top step (x=298, y=145, z=364..365) cleanly to balcony (z=366)
hfill(297, 145, 364, 297, 145, 365, "minecraft:dark_oak_planks")

# East staircase: starts at x=330, z=365 going east to x=338, climbing y=138 -> y=145!
hfill(338, 146, 366, 339, 146, 366, "minecraft:air")
for step in range(8):
    sx = 331 + step
    sy = 138 + step
    hfill(sx, sy, 364, sx, sy, 365, "minecraft:spruce_stairs[facing=east,half=bottom]")
    if sy > 138:
        hfill(sx, sy - 1, 364, sx, sy - 1, 365, "minecraft:dark_oak_planks")
hfill(331, 145, 364, 338, 145, 365, "minecraft:air")
hfill(339, 145, 364, 339, 145, 365, "minecraft:dark_oak_planks")

# VIP Secret Lounge Booths up on the Mezzanine Balcony (y=146)!
# South VIP Library & Enchanting Lounge (x=312..324, z=368..372)
hfill(313, 146, 372, 323, 149, 372, "minecraft:bookshelf")
hput(318, 146, 369, "minecraft:enchanting_table")
hput(315, 146, 370, "minecraft:crafting_table")
hput(321, 146, 370, "minecraft:ender_chest")
hput(318, 146, 367, "minecraft:cake")
# West & East Balcony Cozy Sofa Nooks
for bz in (336, 348, 360):
    # West balcony lounge sofa facing east
    hfill(291, 146, bz - 1, 291, 146, bz + 1, "minecraft:red_wool")
    hput(293, 146, bz, "minecraft:dark_oak_slab[type=top]")
    hput(293, 147, bz, "minecraft:lantern[hanging=false]")
    # East balcony lounge sofa facing west
    hfill(345, 146, bz - 1, 345, 146, bz + 1, "minecraft:blue_wool")
    hput(343, 146, bz, "minecraft:dark_oak_slab[type=top]")
    hput(343, 147, bz, "minecraft:lantern[hanging=false]")

save_blueprint("grand_gathering_hall", hal, HAL_OX, HAL_OY, HAL_OZ, HAL_SX, HAL_SY, HAL_SZ)

# =============================================================================
# PART 3: RENDER TOP-DOWN PREVIEW PNG
# =============================================================================
try:
    from PIL import Image

    W, H = 61, 128  # x=288..348, z=319..446
    scale = 4
    img = Image.new("RGB", (W * scale, H * scale), (22, 20, 18))
    px = img.load()

    def set_cell(wx, wz, col):
        ix = wx - 288
        iz = wz - 319
        if 0 <= ix < W and 0 <= iz < H:
            for sx_i in range(scale):
                for sz_i in range(scale):
                    px[ix * scale + sx_i, iz * scale + sz_i] = col

    # Desert maze base
    for wx in range(288, 349):
        for wz in range(383, 444):
            set_cell(wx, wz, (210, 185, 125))
    for (wx, wy, wz), st in lab.items():
        if wy == 139 and st == "minecraft:air":
            set_cell(wx, wz, (85, 65, 45))
    for (c, r) in best_path:
        set_cell(MAZE_X0 + 2 + 4 * c, MAZE_Z0 + 2 + 4 * r, (255, 110, 45))

    # Gathering hall top-down (floor & furniture at y=137..140)
    for wx in range(289, 348):
        for wz in range(320, 374):
            set_cell(wx, wz, (125, 85, 50))
    for (wx, wy, wz), st in sorted(hal.items(), key=lambda kv: kv[0][1]):
        if wy > 141:
            continue
        if "water" in st:
            set_cell(wx, wz, (50, 175, 210))
        elif "red_wool" in st or "red_carpet" in st:
            set_cell(wx, wz, (195, 45, 45))
        elif "campfire" in st or "froglight" in st or "gold_block" in st:
            set_cell(wx, wz, (255, 205, 60))
        elif "moss" in st or "azalea" in st or "bamboo" in st:
            set_cell(wx, wz, (80, 165, 65))
        elif "dark_oak" in st or "barrel" in st:
            set_cell(wx, wz, (75, 48, 28))
        elif "spruce" in st:
            set_cell(wx, wz, (145, 98, 56))
        elif "cake" in st:
            set_cell(wx, wz, (255, 240, 235))

    out_png = r"c:\Users\remix\Desktop\project\mcp-builder\desert_tavern_preview.png"
    img.save(out_png)
    print(f"Saved preview PNG: {out_png}")
except Exception as e:
    print(f"Preview skipped: {e}")
