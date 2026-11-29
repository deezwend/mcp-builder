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
# PART 1: COLOSSAL 21x21 (85x85) EMERALD HEDGE LABYRINTH + SECRET DESCENT
# Footprint: x=445..529, z=337..421, y=137..145 (completely flat uniform roof!)
# Entrance: cell (6, 0) at x=470..472, z=337 (dead-ahead of player at x=471!)
# Secret Descent Exit: cell (15, 17) at x=506..508, z=406..408 -> descends underground!
# =============================================================================
COLS, ROWS = 21, 21
START_CELL = (6, 0)
END_CELL = (15, 17)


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

    # Add ~22 strategic loops to prevent wall-hugging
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
    for e in all_walls[:22]:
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
for s in range(1000, 1250):
    p = generate_maze(s)
    path = solve_bfs(p)
    if path and (best_path is None or len(path) > len(best_path)):
        best_seed = s
        best_passages = p
        best_path = path

print(f"Best 21x21 emerald maze seed={best_seed}: shortest path = {len(best_path)} cells (~{len(best_path)*4} blocks)!")
solution_set = set(best_path)

# Blueprint bounds: x=445..529 (85), y=117..151 (35), z=334..421 (88)
LAB_OX, LAB_OY, LAB_OZ = 445, 117, 334
LAB_SX, LAB_SY, LAB_SZ = 85, 35, 88
lab = {}


def lput(x, y, z, st):
    if LAB_OX <= x < LAB_OX + LAB_SX and LAB_OY <= y < LAB_OY + LAB_SY and LAB_OZ <= z < LAB_OZ + LAB_SZ:
        lab[(x, y, z)] = st


def lfill(x1, y1, z1, x2, y2, z2, st):
    for x in range(min(x1, x2), max(x1, x2) + 1):
        for y in range(min(y1, y2), max(y1, y2) + 1):
            for z in range(min(z1, z2), max(z1, z2) + 1):
                lput(x, y, z, st)


MAZE_X0 = 445
MAZE_Z0 = 337

# 1) Carve all 21x21 cells
for r in range(ROWS):
    for c in range(COLS):
        cx = MAZE_X0 + 1 + 4 * c
        cz = MAZE_Z0 + 1 + 4 * r
        lfill(cx, 138, cz, cx + 2, 144, cz + 2, "minecraft:air")
        lput(cx + 1, 137, cz + 1, "minecraft:quartz_bricks")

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
        lput(wx + 1, 137, wz, "minecraft:quartz_bricks")
    else:
        c_min = min(c1, c2)
        wx = MAZE_X0 + 4 * (c_min + 1)
        wz = MAZE_Z0 + 1 + 4 * r1
        lfill(wx, 138, wz, wx, 144, wz + 2, "minecraft:air")
        lput(wx, 137, wz + 1, "minecraft:quartz_bricks")

# 3) Lush Garden Dead-End Shrines (12 shrines not on solution path!)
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

rng_shrine = random.Random(314)
rng_shrine.shuffle(dead_ends)
for idx, (c, r) in enumerate(dead_ends[:12]):
    cx = MAZE_X0 + 2 + 4 * c
    cz = MAZE_Z0 + 2 + 4 * r
    if idx % 3 == 0:
        lput(cx, 138, cz, "minecraft:quartz_pillar[axis=y]")
        lput(cx, 139, cz, "minecraft:emerald_block")
        lput(cx, 140, cz, "minecraft:sea_lantern")
    elif idx % 3 == 1:
        lput(cx, 138, cz, "minecraft:prismarine_bricks")
        lput(cx, 139, cz, "minecraft:flowering_azalea")
    else:
        lput(cx, 138, cz, "minecraft:quartz_block")
        lput(cx, 139, cz, "minecraft:verdant_froglight")

# 4) Grand White-Quartz & Emerald Vine Entrance Gatehouse (North face z=334..337, centered at x=471!)
lfill(465, 137, 334, 477, 137, 336, "minecraft:quartz_bricks")
lfill(470, 137, 334, 472, 137, 337, "minecraft:prismarine_bricks")

# Carve entrance archway through z=337
lfill(470, 138, 337, 472, 142, 337, "minecraft:air")
lput(470, 142, 337, "minecraft:quartz_stairs[facing=west,half=top]")
lput(472, 142, 337, "minecraft:quartz_stairs[facing=east,half=top]")

# Twin elegant Quartz & Emerald columns flanking the entrance (x=466..468 and x=474..476, z=335..337)
for px_start in (466, 474):
    lfill(px_start, 138, 335, px_start + 2, 138, 337, "minecraft:prismarine_bricks")
    lfill(px_start, 139, 336, px_start + 2, 148, 337, "minecraft:quartz_pillar[axis=y]")
    lfill(px_start, 144, 336, px_start + 2, 144, 336, "minecraft:emerald_block")
    lfill(px_start, 149, 336, px_start + 2, 149, 337, "minecraft:prismarine_bricks")
    lput(px_start + 1, 150, 336, "minecraft:sea_lantern")
    # Small glowing fountain basin in front of each column
    lfill(px_start, 138, 334, px_start + 2, 138, 334, "minecraft:quartz_block")
    lput(px_start + 1, 138, 334, "minecraft:water")
    lput(px_start + 1, 137, 334, "minecraft:sea_lantern")

# Connecting garden arch lintel (x=469..473, z=336..337, y=143..149)
lfill(469, 143, 336, 473, 147, 337, "minecraft:quartz_block")
lput(471, 145, 336, "minecraft:emerald_block")
lput(470, 145, 336, "minecraft:sea_lantern")
lput(472, 145, 336, "minecraft:sea_lantern")
lfill(469, 148, 336, 473, 148, 337, "minecraft:prismarine_bricks")
lput(471, 149, 336, "minecraft:sea_lantern")
lput(471, 142, 336, "minecraft:lantern[hanging=true]")

# 5) SECRET DESCENT GRAND PRISMARINE STAIRCASE AT EXIT CELL (15, 17)!
# Cell (15, 17) is x=506..508, z=406..408.
# Glowing prismarine floor rim around cell (15, 17)
lfill(506, 137, 406, 508, 137, 408, "minecraft:prismarine_bricks")
lput(508, 137, 407, "minecraft:sea_lantern")
# Descend WEST (-x) from x=506, y=137 down to x=487, y=118 (20 steps)!
for step in range(20):
    sx = 506 - step
    sy = 137 - step
    # Stair tread across z=406..408 (facing=east because walking UP goes east!)
    lfill(sx, sy, 406, sx, sy, 408, "minecraft:dark_prismarine_stairs[facing=east,half=bottom]")
    # Solid dark prismarine support underneath
    lfill(sx, sy - 1, 406, sx, sy - 1, 408, "minecraft:dark_prismarine")
    # Clear 5 blocks of headroom above each step (without breaking maze roof at y=145!)
    top_clear = min(144, sy + 5)
    lfill(sx, sy + 1, 406, sx, top_clear, 408, "minecraft:air")
    # Shaft ceiling & walls once underground (sy + 5 <= 136)
    if sy + 6 <= 136:
        lfill(sx, sy + 6, 406, sx, sy + 6, 408, "minecraft:dark_prismarine")
    # Glowing side walls along z=405 and z=409
    wall_top = min(136, sy + 5)
    if wall_top >= sy:
        st_wall = "minecraft:sea_lantern" if (step % 4 == 0) else "minecraft:dark_prismarine"
        lfill(sx, sy, 405, sx, wall_top, 405, "minecraft:dark_prismarine")
        lfill(sx, sy, 409, sx, wall_top, 409, "minecraft:dark_prismarine")
        if step % 4 == 0 and sy + 2 <= wall_top:
            lput(sx, sy + 2, 405, st_wall)
            lput(sx, sy + 2, 409, st_wall)

# Open the landing at x=486, y=118..122, z=406..408 cleanly onto the Atlantis Overlook Balcony!
lfill(485, 118, 406, 486, 122, 408, "minecraft:air")

save_blueprint("emerald_labyrinth", lab, LAB_OX, LAB_OY, LAB_OZ, LAB_SX, LAB_SY, LAB_SZ)


# =============================================================================
# PART 2: THE LOST SUNKEN CITY OF ATLANTIS (100% UNDERGROUND!)
# Cavern interior: x=456..518 (63), y=96..128 (33), z=348..410 (63)
# Center: (487, y=99, z=379)
# =============================================================================
ATL_OX, ATL_OY, ATL_OZ = 456, 96, 348
ATL_SX, ATL_SY, ATL_SZ = 63, 33, 63
atl = {}


def aput(x, y, z, st):
    if ATL_OX <= x < ATL_OX + ATL_SX and ATL_OY <= y < ATL_OY + ATL_SY and ATL_OZ <= z < ATL_OZ + ATL_SZ:
        atl[(x, y, z)] = st


def afill(x1, y1, z1, x2, y2, z2, st):
    for x in range(min(x1, x2), max(x1, x2) + 1):
        for y in range(min(y1, y2), max(y1, y2) + 1):
            for z in range(min(z1, z2), max(z1, z2) + 1):
                aput(x, y, z, st)


ACX, ACZ = 487, 379
rng_atl = random.Random(777)

# 1) SHIMMERING OCEAN-DOME CEILING (y=128) & HANGING SEA-LANTERN RIPPLES
for x in range(458, 517):
    for z in range(350, 409):
        wave = math.sin(x * 0.25) * math.cos(z * 0.25)
        if wave > 0.72:
            aput(x, 128, z, "minecraft:sea_lantern")
        elif wave < -0.55:
            aput(x, 128, z, "minecraft:light_blue_stained_glass")

# 2) GLOWING CORAL REEF WALLS & ATLANTEAN WALL ARCHES AROUND ALL 4 SIDES
corals = [
    "minecraft:tube_coral_block",
    "minecraft:brain_coral_block",
    "minecraft:bubble_coral_block",
    "minecraft:fire_coral_block",
    "minecraft:horn_coral_block",
]
# Towering prismarine & sea_lantern ribs every 8 blocks along all 4 cavern walls
for rx in range(463, 515, 8):
    afill(rx, 97, 348, rx, 127, 348, "minecraft:quartz_pillar[axis=y]")
    afill(rx, 97, 410, rx, 127, 410, "minecraft:quartz_pillar[axis=y]")
    for sy in (104, 112, 120):
        aput(rx, sy, 348, "minecraft:sea_lantern")
        aput(rx, sy, 410, "minecraft:sea_lantern")
for rz in range(355, 407, 8):
    afill(456, 97, rz, 456, 127, rz, "minecraft:quartz_pillar[axis=y]")
    afill(518, 97, rz, 518, 127, rz, "minecraft:quartz_pillar[axis=y]")
    for sy in (104, 112, 120):
        aput(456, sy, rz, "minecraft:sea_lantern")
        aput(518, sy, rz, "minecraft:sea_lantern")

# Vibrant glowing coral reef clusters along the lower walls & lagoon floor
for _ in range(95):
    side = rng_atl.randint(0, 3)
    if side == 0:
        cx, cz = rng_atl.randint(458, 516), 349
    elif side == 1:
        cx, cz = rng_atl.randint(458, 516), 409
    elif side == 2:
        cx, cz = 457, rng_atl.randint(350, 408)
    else:
        cx, cz = 517, rng_atl.randint(350, 408)
    col = rng_atl.choice(corals)
    h = rng_atl.randint(2, 6)
    for dy in range(h):
        aput(cx, 97 + dy, cz, col)
    if rng_atl.random() < 0.35:
        aput(cx, 97 + h, cz, "minecraft:sea_lantern")

# Glowing sea_lantern grid beneath the turquoise lagoon water (y=96)
for gx in range(460, 515, 6):
    for gz in range(352, 407, 6):
        aput(gx, 96, gz, "minecraft:sea_lantern")

# 3) GRAND PERIMETER MARBLE PROMENADE & 4 ARCHED WHITE-QUARTZ BRIDGES (y=99)
# Perimeter walkways around the lagoon (x=460..462, x=512..514, z=352..354, z=404..406)
afill(460, 98, 352, 514, 98, 354, "minecraft:quartz_block")
afill(460, 98, 404, 514, 98, 406, "minecraft:quartz_block")
afill(460, 98, 352, 462, 98, 406, "minecraft:quartz_block")
afill(512, 98, 352, 514, 98, 406, "minecraft:quartz_block")
# Glowing prismarine & sea_lantern trim along walkway center
for px in range(461, 514, 4):
    aput(px, 98, 353, "minecraft:sea_lantern")
    aput(px, 98, 405, "minecraft:sea_lantern")
for pz in range(353, 406, 4):
    aput(461, 98, pz, "minecraft:sea_lantern")
    aput(513, 98, pz, "minecraft:sea_lantern")

# 4 Graceful White-Quartz Bridges crossing the lagoon to the Central Island!
# North & South bridges (x=486..488)
afill(486, 98, 355, 488, 98, 369, "minecraft:quartz_block")
afill(486, 98, 389, 488, 98, 403, "minecraft:quartz_block")
for bz in range(356, 369, 3):
    aput(487, 98, bz, "minecraft:sea_lantern")
for bz in range(390, 403, 3):
    aput(487, 98, bz, "minecraft:sea_lantern")
# East & West bridges (z=378..380)
afill(463, 98, 378, 477, 98, 380, "minecraft:quartz_block")
afill(497, 98, 378, 511, 98, 380, "minecraft:quartz_block")
for bx in range(464, 477, 3):
    aput(bx, 98, 379, "minecraft:sea_lantern")
for bx in range(498, 511, 3):
    aput(bx, 98, 379, "minecraft:sea_lantern")

# 4) GRAND SOUTH OVERLOOK BALCONY (y=117, x=481..493, z=404..409) + TWIN STAIRCASES DOWN TO y=99!
afill(481, 117, 404, 493, 117, 409, "minecraft:quartz_block")
afill(483, 117, 405, 491, 117, 408, "minecraft:prismarine_bricks")
aput(487, 117, 406, "minecraft:sea_lantern")
# Glowing balustrade along north edge of overlook balcony (z=404)
afill(481, 118, 404, 493, 118, 404, "minecraft:quartz_slab[type=bottom]")
for bx in (481, 485, 489, 493):
    aput(bx, 118, 404, "minecraft:sea_lantern")
    aput(bx, 119, 404, "minecraft:end_rod[facing=up]")

# Twin Sweeping Grand Staircases descending from the South Balcony (y=117) down to the South Promenade (y=98)!
# West staircase: starts at x=480, y=117 descending WEST to x=462, y=99 (19 steps along z=404..406!)
for step in range(19):
    sx = 480 - step
    sy = 117 - step
    afill(sx, sy, 404, sx, sy, 406, "minecraft:quartz_stairs[facing=east,half=bottom]")
    afill(sx, sy - 1, 404, sx, sy - 1, 406, "minecraft:prismarine_bricks")
    if step % 4 == 0:
        aput(sx, sy + 1, 404, "minecraft:end_rod[facing=up]")

# East staircase: starts at x=494, y=117 descending EAST to x=512, y=99 (19 steps along z=404..406!)
for step in range(19):
    sx = 494 + step
    sy = 117 - step
    afill(sx, sy, 404, sx, sy, 406, "minecraft:quartz_stairs[facing=west,half=bottom]")
    afill(sx, sy - 1, 404, sx, sy - 1, 406, "minecraft:prismarine_bricks")
    if step % 4 == 0:
        aput(sx, sy + 1, 404, "minecraft:end_rod[facing=up]")

# 5) THE CENTERPIECE: COLOSSAL ATLANTEAN ROTUNDA & GIANT GLOWING GOLDEN TRIDENT (487, 98, 379)
# Circular marble & prismarine temple island (radius 10.5)
for dx in range(-11, 12):
    for dz in range(-11, 12):
        d = math.hypot(dx, dz)
        if d <= 10.5:
            wx, wz = ACX + dx, ACZ + dz
            if d <= 3.5:
                aput(wx, 98, wz, "minecraft:gold_block")
                aput(wx, 99, wz, "minecraft:quartz_block")
            elif d <= 8.5:
                aput(wx, 98, wz, "minecraft:quartz_block" if (dx + dz) % 2 == 0 else "minecraft:prismarine_bricks")
            else:
                aput(wx, 98, wz, "minecraft:prismarine_bricks")
                if (dx * dx + dz * dz) % 7 == 0:
                    aput(wx, 98, wz, "minecraft:sea_lantern")

# 8 Towering Atlantean Columns (radius 8.5, y=99..109) supporting a Golden & Prismarine Rotunda Crown!
for i in range(8):
    ang = math.radians(i * 45 + 22.5)
    cx = int(round(ACX + 8.5 * math.cos(ang)))
    cz = int(round(ACZ + 8.5 * math.sin(ang)))
    afill(cx, 99, cz, cx, 109, cz, "minecraft:quartz_pillar[axis=y]")
    aput(cx, 99, cz, "minecraft:gold_block")
    aput(cx, 104, cz, "minecraft:sea_lantern")
    aput(cx, 109, cz, "minecraft:gold_block")

# Circular Golden & Prismarine Rotunda Ring Crown (y=110..111, radius 8.5)
for deg_i in range(0, 360, 5):
    a = math.radians(deg_i)
    rx = int(round(ACX + 8.5 * math.cos(a)))
    rz = int(round(ACZ + 8.5 * math.sin(a)))
    aput(rx, 110, rz, "minecraft:prismarine_bricks")
    aput(rx, 111, rz, "minecraft:gold_block" if deg_i % 15 != 0 else "minecraft:sea_lantern")

# 4 Sweeping Golden Rib Arches rising from the ring (y=111) to the Trident Base (487, 115, 379)!
for i in range(4):
    ang = math.radians(i * 90)
    for step in range(9):
        t = step / 8.0
        r_cur = 8.5 * (1.0 - t)
        ax = int(round(ACX + r_cur * math.cos(ang)))
        az = int(round(ACZ + r_cur * math.sin(ang)))
        ay = int(round(111 + 4.0 * math.sin(t * math.pi / 2)))
        aput(ax, ay, az, "minecraft:gold_block" if step % 2 == 0 else "minecraft:sea_lantern")

# COLOSSAL 16-BLOCK-TALL GLOWING GOLDEN & DIAMOND TRIDENT (y=112..127, facing North-South!)
# Shaft (y=112..119)
afill(ACX, 112, ACZ, ACX, 119, ACZ, "minecraft:gold_block")
aput(ACX, 115, ACZ, "minecraft:diamond_block")
aput(ACX, 118, ACZ, "minecraft:sea_lantern")
# Crossguard (x = ACX-5 .. ACX+5 at y=119..120)
afill(ACX - 5, 119, ACZ, ACX + 5, 119, ACZ, "minecraft:gold_block")
afill(ACX - 4, 120, ACZ, ACX + 4, 120, ACZ, "minecraft:diamond_block")
aput(ACX, 120, ACZ, "minecraft:sea_lantern")
# Center Prong (x=ACX, y=121..127)
afill(ACX, 121, ACZ, ACX, 126, ACZ, "minecraft:gold_block")
aput(ACX, 123, ACZ, "minecraft:sea_lantern")
aput(ACX, 126, ACZ, "minecraft:diamond_block")
aput(ACX, 127, ACZ, "minecraft:end_rod[facing=up]")
# West & East Outer Prongs (x=ACX-5 and ACX+5, y=120..125)
for side_x in (ACX - 5, ACX + 5):
    afill(side_x, 120, ACZ, side_x, 124, ACZ, "minecraft:gold_block")
    aput(side_x, 122, ACZ, "minecraft:sea_lantern")
    aput(side_x, 125, ACZ, "minecraft:diamond_block")
    aput(side_x, 126, ACZ, "minecraft:end_rod[facing=up]")

# Inside the Rotunda: Sea-King Throne, Treasure Pedestals, Jukebox, Enchanting Table & Cake!
aput(ACX, 100, ACZ - 1, "minecraft:prismarine_stairs[facing=north,half=bottom]")  # Faces South toward arrival!
aput(ACX - 1, 100, ACZ - 1, "minecraft:gold_block")
aput(ACX + 1, 100, ACZ - 1, "minecraft:gold_block")
aput(ACX, 100, ACZ - 2, "minecraft:diamond_block")
aput(ACX, 101, ACZ - 2, "minecraft:sea_lantern")
aput(ACX, 102, ACZ - 2, "minecraft:gold_block")
aput(ACX, 100, ACZ + 2, "minecraft:quartz_block")
aput(ACX, 101, ACZ + 2, "minecraft:cake")
aput(ACX - 3, 99, ACZ, "minecraft:jukebox")
aput(ACX + 3, 99, ACZ, "minecraft:enchanting_table")
for tx, tz in [(ACX - 4, ACZ - 4), (ACX + 4, ACZ - 4), (ACX - 4, ACZ + 4), (ACX + 4, ACZ + 4)]:
    aput(tx, 99, tz, "minecraft:emerald_block")
    aput(tx, 100, tz, "minecraft:sea_lantern")

# 6) 4 CORNER SUNKEN ATLANTEAN PAVILION TOWERS
for pcx, pcz in [(461, 353), (513, 353), (461, 405), (513, 405)]:
    afill(pcx - 2, 98, pcz - 2, pcx + 2, 98, pcz + 2, "minecraft:prismarine_bricks")
    for dx, dz in ((-2, -2), (2, -2), (-2, 2), (2, 2)):
        afill(pcx + dx, 99, pcz + dz, pcx + dx, 105, pcz + dz, "minecraft:quartz_pillar[axis=y]")
    afill(pcx - 2, 106, pcz - 2, pcx + 2, 106, pcz + 2, "minecraft:prismarine_bricks")
    afill(pcx - 1, 107, pcz - 1, pcx + 1, 107, pcz + 1, "minecraft:gold_block")
    aput(pcx, 108, pcz, "minecraft:sea_lantern")
    aput(pcx, 109, pcz, "minecraft:end_rod[facing=up]")

# 7) 6 GIANT FLOATING BIOLUMINESCENT JELLYFISH DRIFTING IN THE OCEAN CAVERN!
jellyfish = [
    (470, 118, 365, "minecraft:magenta_stained_glass", "minecraft:pink_stained_glass"),
    (504, 120, 365, "minecraft:cyan_stained_glass", "minecraft:light_blue_stained_glass"),
    (470, 115, 392, "minecraft:purple_stained_glass", "minecraft:magenta_stained_glass"),
    (504, 116, 392, "minecraft:pink_stained_glass", "minecraft:magenta_stained_glass"),
    (466, 122, 379, "minecraft:light_blue_stained_glass", "minecraft:cyan_stained_glass"),
    (508, 122, 379, "minecraft:magenta_stained_glass", "minecraft:purple_stained_glass"),
]
for jx, jy, jz, outer_g, inner_g in jellyfish:
    # Bell dome (radius 2.5)
    for dx in range(-2, 3):
        for dz in range(-2, 3):
            d = math.hypot(dx, dz)
            if d <= 2.3:
                aput(jx + dx, jy, jz + dz, outer_g)
                if d <= 1.4:
                    aput(jx + dx, jy + 1, jz + dz, outer_g)
    aput(jx, jy, jz, "minecraft:sea_lantern")
    aput(jx, jy - 1, jz, "minecraft:sea_lantern")
    # 5 trailing glowing tentacles!
    for tx, tz, tlen in [(0, 0, 6), (-1, -1, 5), (1, -1, 4), (-1, 1, 4), (1, 1, 5)]:
        for ty in range(1, tlen + 1):
            st_t = "minecraft:end_rod[facing=down]" if ty % 2 == 1 else inner_g
            aput(jx + tx, jy - ty, jz + tz, st_t)

save_blueprint("sunken_atlantis", atl, ATL_OX, ATL_OY, ATL_OZ, ATL_SX, ATL_SY, ATL_SZ)

# =============================================================================
# PART 3: RENDER SIDE-BY-SIDE PREVIEW PNG (TOP-DOWN MAZE + TOP-DOWN ATLANTIS)
# =============================================================================
try:
    from PIL import Image

    W, H = 85, 88
    scale = 3
    img = Image.new("RGB", (W * scale * 2 + 12, H * scale), (15, 22, 28))
    px = img.load()

    def set_m(wx, wz, col):
        ix = wx - 445
        iz = wz - 334
        if 0 <= ix < W and 0 <= iz < H:
            for a in range(scale):
                for b in range(scale):
                    px[ix * scale + a, iz * scale + b] = col

    def set_a(wx, wz, col):
        ix = wx - 445
        iz = wz - 334
        if 0 <= ix < W and 0 <= iz < H:
            ox_p = W * scale + 12
            for a in range(scale):
                for b in range(scale):
                    px[ox_p + ix * scale + a, iz * scale + b] = col

    # Left panel: 85x85 Emerald Hedge Maze
    for wx in range(445, 530):
        for wz in range(337, 422):
            set_m(wx, wz, (45, 115, 55))
    for (wx, wy, wz), st in lab.items():
        if wy == 139 and st == "minecraft:air":
            set_m(wx, wz, (215, 225, 210))
    for (c, r) in best_path:
        set_m(MAZE_X0 + 2 + 4 * c, MAZE_Z0 + 2 + 4 * r, (255, 210, 45))
    # Highlight secret descent cell in bright cyan!
    set_m(507, 407, (0, 240, 255))

    # Right panel: Underground Sunken Atlantis (directly underneath!)
    for wx in range(456, 519):
        for wz in range(348, 411):
            set_a(wx, wz, (25, 105, 145))
    for (wx, wy, wz), st in sorted(atl.items(), key=lambda kv: kv[0][1]):
        if wy == 128:
            continue
        if "gold_block" in st:
            set_a(wx, wz, (255, 215, 55))
        elif "diamond" in st or "sea_lantern" in st:
            set_a(wx, wz, (125, 245, 255))
        elif "quartz" in st:
            set_a(wx, wz, (235, 235, 240))
        elif "coral" in st or "magenta" in st or "pink" in st:
            set_a(wx, wz, (235, 95, 175))
        elif "prismarine" in st:
            set_a(wx, wz, (60, 155, 140))

    out_png = r"c:\Users\remix\Desktop\project\mcp-builder\emerald_atlantis_preview.png"
    img.save(out_png)
    print(f"Saved preview PNG: {out_png}")
except Exception as e:
    print(f"Preview skipped: {e}")
