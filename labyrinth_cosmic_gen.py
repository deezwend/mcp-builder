import json
import math
import os
import random
from collections import deque

BLUEPRINT_DIR = r"C:\Users\remix\mcp-servers\mcpbuilder\blueprints"
os.makedirs(BLUEPRINT_DIR, exist_ok=True)


def make_palette_and_layers(blocks_dict, ox, oy, oz, sx, sy, sz):
    """Convert {(wx, wy, wz): state} into mcpbuilder-blueprint/1 palette + layers."""
    # Printable ASCII chars excluding space, quotes, backslash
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
# PART 1: GENERATE A GUARANTEED-SOLVABLE, EXTRA-TWISTY 15x15 LABYRINTH
# =============================================================================
COLS, ROWS = 15, 15
START_CELL = (7, 0)
END_CELL = (7, 14)


def generate_maze(seed):
    rng = random.Random(seed)
    # Edges stored as set of frozensets of two adjacent cells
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
            # Slight bias to twistiness (random pick)
            nxt = rng.choice(nbrs)
            visited[nxt[1]][nxt[0]] = True
            passages.add(frozenset(((c, r), nxt)))
            stack.append(nxt)
        else:
            stack.pop()

    # Add a few strategic loops (~5% of internal walls) so right-hand-rule can't trivially solve it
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
    # Only add loops that don't collapse shortest path too much
    for e in all_walls[:12]:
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
for s in range(1, 200):
    p = generate_maze(s)
    path = solve_bfs(p)
    if path and (best_path is None or len(path) > len(best_path)):
        best_seed = s
        best_passages = p
        best_path = path

print(f"Best maze seed={best_seed}: shortest path = {len(best_path)} cells (~{len(best_path)*4} blocks)!")
solution_set = set(best_path)

# Build labyrinth blueprint: x=370..430 (61), y=137..152 (16), z=323..396 (74)
LAB_OX, LAB_OY, LAB_OZ = 370, 137, 323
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


# 1) Carve all 15x15 cells (3x3 floor, 7 blocks high air: y=138..144)
MAZE_X0 = 370
MAZE_Z0 = 326

for r in range(ROWS):
    for c in range(COLS):
        cx = MAZE_X0 + 1 + 4 * c
        cz = MAZE_Z0 + 1 + 4 * r
        lfill(cx, 138, cz, cx + 2, 144, cz + 2, "minecraft:air")
        # Subtle center floor tile
        lput(cx + 1, 137, cz + 1, "minecraft:deepslate_tiles")

        # Count degree of cell
        deg = 0
        for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            if frozenset(((c, r), (c + dc, r + dr))) in best_passages:
                deg += 1

        # Hang soul lanterns in intersections (deg >= 3), start/end, or checkerboard corridors
        if deg >= 3 or (c, r) in (START_CELL, END_CELL) or ((c + r) % 3 == 0 and deg == 2):
            lput(cx + 1, 144, cz + 1, "minecraft:soul_lantern[hanging=true]")

# 2) Carve passages between connected cells
for edge in best_passages:
    (c1, r1), (c2, r2) = tuple(edge)
    if c1 == c2:
        # Vertical (North-South) passage
        r_min = min(r1, r2)
        wx = MAZE_X0 + 1 + 4 * c1
        wz = MAZE_Z0 + 4 * (r_min + 1)
        lfill(wx, 138, wz, wx + 2, 144, wz, "minecraft:air")
        lput(wx + 1, 137, wz, "minecraft:deepslate_tiles")
    else:
        # Horizontal (West-East) passage
        c_min = min(c1, c2)
        wx = MAZE_X0 + 4 * (c_min + 1)
        wz = MAZE_Z0 + 1 + 4 * r1
        lfill(wx, 138, wz, wx, 144, wz + 2, "minecraft:air")
        lput(wx, 137, wz + 1, "minecraft:deepslate_tiles")

# 3) Add mysterious decoy shrines in up to 8 dead-end cells (not on solution path!)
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

rng_shrine = random.Random(42)
rng_shrine.shuffle(dead_ends)
for idx, (c, r) in enumerate(dead_ends[:8]):
    cx = MAZE_X0 + 2 + 4 * c
    cz = MAZE_Z0 + 2 + 4 * r
    if idx % 3 == 0:
        # Crying obsidian obelisk with amethyst crystal (hinting at what lies beyond!)
        lput(cx, 138, cz, "minecraft:gilded_blackstone")
        lput(cx, 139, cz, "minecraft:crying_obsidian")
        lput(cx, 140, cz, "minecraft:amethyst_cluster[facing=up]")
    elif idx % 3 == 1:
        # Ancient soul brazier pedestal
        lput(cx, 138, cz, "minecraft:chiseled_deepslate")
        lput(cx, 139, cz, "minecraft:soul_lantern[hanging=false]")
    else:
        # Mysterious gilded blackstone altar with candles/lantern
        lput(cx, 138, cz, "minecraft:polished_blackstone_bricks")
        lput(cx, 139, cz, "minecraft:gilded_blackstone")
        lput(cx, 140, cz, "minecraft:soul_lantern[hanging=false]")

# 4) Grand Entrance Gatehouse (North face z=323..326, centered at x=400)
# Welcome plaza
lfill(394, 137, 323, 406, 137, 325, "minecraft:polished_deepslate")
lfill(399, 137, 323, 401, 137, 326, "minecraft:deepslate_tiles")

# Carve grand entrance archway through z=326
lfill(399, 138, 326, 401, 142, 326, "minecraft:air")
lput(399, 142, 326, "minecraft:deepslate_brick_stairs[facing=west,half=top]")
lput(401, 142, 326, "minecraft:deepslate_brick_stairs[facing=east,half=top]")

# Twin monumental pillars flanking the gate (x=395..397 and x=403..405, z=324..326)
for px_start in (395, 403):
    lfill(px_start, 138, 324, px_start + 2, 138, 326, "minecraft:polished_blackstone")
    lfill(px_start, 139, 325, px_start + 2, 149, 326, "minecraft:deepslate_bricks")
    lfill(px_start + 1, 139, 324, px_start + 1, 148, 324, "minecraft:polished_blackstone_bricks")
    # Gilded rune band
    lfill(px_start, 145, 325, px_start + 2, 145, 325, "minecraft:gilded_blackstone")
    # Crown spire
    lfill(px_start, 150, 325, px_start + 2, 150, 326, "minecraft:polished_deepslate")
    lput(px_start + 1, 151, 325, "minecraft:gilded_blackstone")
    lput(px_start + 1, 152, 325, "minecraft:soul_lantern[hanging=false]")

# Connecting lintel & crown arch over entrance (x=398..402, z=325..326, y=143..150)
lfill(398, 143, 325, 402, 148, 326, "minecraft:deepslate_bricks")
lfill(398, 145, 325, 402, 145, 325, "minecraft:gilded_blackstone")
lput(400, 146, 325, "minecraft:gold_block")
lput(400, 147, 325, "minecraft:gilded_blackstone")
lput(399, 146, 325, "minecraft:gilded_blackstone")
lput(401, 146, 325, "minecraft:gilded_blackstone")
lfill(398, 149, 325, 402, 149, 326, "minecraft:polished_deepslate")
lput(400, 150, 325, "minecraft:gold_block")
lput(400, 151, 325, "minecraft:soul_lantern[hanging=false]")
# Hanging lantern in entrance archway
lput(400, 142, 325, "minecraft:soul_lantern[hanging=true]")

# Two blazing Soul Fire Braziers in front of the pillars (z=323)
for bx in (394, 406):
    lfill(bx - 1, 138, 323, bx + 1, 138, 323, "minecraft:polished_blackstone")
    lput(bx, 139, 323, "minecraft:soul_sand")
    lput(bx, 140, 323, "minecraft:soul_fire")
    lput(bx - 1, 139, 323, "minecraft:deepslate_brick_stairs[facing=east,half=bottom]")
    lput(bx + 1, 139, 323, "minecraft:deepslate_brick_stairs[facing=west,half=bottom]")

# 5) Exit & Mysterious Obsidian-Amethyst Transition Tunnel (z=386..396)
# Carve through labyrinth south wall (z=386), obsidian tunnel (z=387..394),
# secret room outer wall (z=395), and secret room black_concrete wall (z=396)!
lfill(399, 138, 386, 401, 142, 396, "minecraft:air")
# Tunnel floor
lfill(399, 137, 386, 401, 137, 396, "minecraft:polished_blackstone")
lfill(400, 137, 387, 400, 137, 396, "minecraft:amethyst_block")
# Tunnel ceiling & inner lining
lfill(399, 143, 387, 401, 143, 396, "minecraft:black_concrete")
for tz in range(387, 396):
    if tz % 3 == 0:
        # Glowing crystal ribs along the tunnel
        lfill(398, 138, tz, 398, 142, tz, "minecraft:amethyst_block")
        lfill(402, 138, tz, 402, 142, tz, "minecraft:amethyst_block")
        lput(398, 140, tz, "minecraft:sea_lantern")
        lput(402, 140, tz, "minecraft:sea_lantern")
        lput(400, 143, tz, "minecraft:sea_lantern")
    else:
        lfill(398, 138, tz, 398, 142, tz, "minecraft:black_concrete")
        lfill(402, 138, tz, 402, 142, tz, "minecraft:black_concrete")

save_blueprint("mega_labyrinth", lab, LAB_OX, LAB_OY, LAB_OZ, LAB_SX, LAB_SY, LAB_SZ)


# =============================================================================
# PART 2: THE UNEXPECTED MASSIVE SECRET ROOM
# "THE SUNKEN CELESTIAL PLANETARIUM & FLOATING CHERRY SANCTUARY"
# =============================================================================
COS_OX, COS_OY, COS_OZ = 371, 134, 396
COS_SX, COS_SY, COS_SZ = 59, 32, 53  # x=371..429, y=134..165, z=396..448
cos = {}


def cput(x, y, z, st):
    if COS_OX <= x < COS_OX + COS_SX and COS_OY <= y < COS_OY + COS_SY and COS_OZ <= z < COS_OZ + COS_SZ:
        cos[(x, y, z)] = st


def cfill(x1, y1, z1, x2, y2, z2, st):
    for x in range(min(x1, x2), max(x1, x2) + 1):
        for y in range(min(y1, y2), max(y1, y2) + 1):
            for z in range(min(z1, z2), max(z1, z2) + 1):
                cput(x, y, z, st)


rng_cos = random.Random(2026)

# 1) STARFIELD ON ALL 4 WALLS, CEILING, AND UNDER-LAKE FLOOR
star_palette = [
    "minecraft:sea_lantern",
    "minecraft:sea_lantern",
    "minecraft:shroomlight",
    "minecraft:glowstone",
    "minecraft:amethyst_block",
]

# Ceiling stars (y=165)
for x in range(373, 428):
    for z in range(398, 447):
        r_val = rng_cos.random()
        if r_val < 0.032:
            st = rng_cos.choice(star_palette)
            cput(x, 165, z, st)
            if r_val < 0.008:
                # Hanging starlight filament
                cput(x, 164, z, "minecraft:end_rod[facing=down]")
                if r_val < 0.003:
                    cput(x, 163, z, "minecraft:end_rod[facing=down]")

# Wall stars on West (371), East (429), North (396), South (448)
for y in range(139, 164):
    for z in range(398, 447):
        if rng_cos.random() < 0.032:
            cput(371, y, z, rng_cos.choice(star_palette))
        if rng_cos.random() < 0.032:
            cput(429, y, z, rng_cos.choice(star_palette))
    for x in range(373, 428):
        # Don't block tunnel opening on north wall (x=398..402, y=137..143)
        if not (398 <= x <= 402 and 137 <= y <= 143):
            if rng_cos.random() < 0.032:
                cput(x, y, 396, rng_cos.choice(star_palette))
        if rng_cos.random() < 0.032:
            cput(x, y, 448, rng_cos.choice(star_palette))

# Cosmic mirror lake floor stars & purple/magenta nebula swirl (y=134 & y=135)
for x in range(372, 429):
    for z in range(397, 448):
        if rng_cos.random() < 0.045:
            cput(x, 134, z, rng_cos.choice(["minecraft:sea_lantern", "minecraft:amethyst_block", "minecraft:shroomlight"]))
        # Swirling galaxy nebula ribbon in glass layer y=135
        dx = x - 400
        dz = z - 423
        ang = math.atan2(dz, dx)
        dist = math.hypot(dx, dz)
        spiral = math.sin(ang * 2.0 - dist * 0.22)
        if spiral > 0.65:
            cput(x, 135, z, "minecraft:purple_stained_glass")
        elif spiral < -0.75:
            cput(x, 135, z, "minecraft:magenta_stained_glass")

# 2) STARLIGHT OVERLOOK PIER & RISING CRYSTAL BRIDGE (z=397..412)
# Overlook pier at y=137 (water surface level, player walks at y=138!)
cfill(396, 137, 397, 404, 137, 401, "minecraft:quartz_block")
cfill(397, 137, 398, 403, 137, 400, "minecraft:cyan_stained_glass")
cfill(399, 137, 397, 401, 137, 401, "minecraft:quartz_block")
cput(400, 137, 399, "minecraft:sea_lantern")
for px in (396, 404):
    for pz in (397, 401):
        cput(px, 138, pz, "minecraft:sea_lantern")
        cput(px, 139, pz, "minecraft:end_rod[facing=up]")

# Rising Starlight Bridge from z=402 (y=138) up to z=411 (y=142) onto the Floating Island!
# 5 steps: each step is 1 stair + 1 landing block = 10 blocks long (z=402..411)
for step in range(5):
    bz_stair = 402 + step * 2
    bz_land = bz_stair + 1
    by = 138 + step
    # Stair row
    for bx in (399, 400, 401):
        cput(bx, by, bz_stair, "minecraft:quartz_stairs[facing=south,half=bottom]")
        cput(bx, by - 1, bz_stair, "minecraft:quartz_block")
        cput(bx, by, bz_land, "minecraft:quartz_block")
    # Glowing center strip on landing
    cput(400, by, bz_land, "minecraft:sea_lantern")
    # Side crystal accents
    for side_x in (398, 402):
        cput(side_x, by, bz_land, "minecraft:cyan_stained_glass")
        if step % 2 == 0:
            cput(side_x, by + 1, bz_land, "minecraft:end_rod[facing=up]")

# 3) FLOATING CHERRY BLOSSOM PARADISE ISLAND (center = 400, y=142, z=423, radius = 11.5)
ICX, ICY, ICZ = 400, 142, 423
IRAD = 11.2

island_surface = set()
for x in range(ICX - 13, ICX + 14):
    for z in range(ICZ - 13, ICZ + 14):
        dx = x - ICX
        dz = z - ICZ
        # Organic island contour
        ang = math.atan2(dz, dx)
        r_mod = IRAD + 0.9 * math.sin(ang * 3.0) + 0.5 * math.cos(ang * 5.0)
        d = math.hypot(dx, dz)
        if d <= r_mod:
            island_surface.add((x, z))
            # Tapered rocky underside: deeper in center (down to y=138), thinner at rim (y=141)
            depth = int(round(4.5 * (1.0 - (d / r_mod) ** 1.6)))
            for dy in range(1, depth + 1):
                uy = ICY - dy
                if uy >= 138:
                    if (x * 7 + z * 13 + uy * 5) % 11 == 0:
                        cput(x, uy, z, "minecraft:amethyst_block")
                    elif dy == depth and rng_cos.random() < 0.25:
                        cput(x, uy, z, "minecraft:amethyst_block")
                        if uy - 1 >= 138:
                            cput(x, uy - 1, z, "minecraft:amethyst_cluster[facing=down]")
                    else:
                        cput(x, uy, z, "minecraft:deepslate" if dy > 1 else "minecraft:dirt")
            # Top surface at y=142
            if d <= 4.8:
                # Central sanctuary plaza
                if d <= 2.2:
                    cput(x, ICY, z, "minecraft:quartz_block")
                elif (x + z) % 2 == 0:
                    cput(x, ICY, z, "minecraft:quartz_block")
                else:
                    cput(x, ICY, z, "minecraft:cherry_planks")
            elif abs(dx) <= 1 and dz < 0:
                # Bridge entry path
                cput(x, ICY, z, "minecraft:quartz_block")
            else:
                if (x + z) % 5 == 0:
                    cput(x, ICY, z, "minecraft:moss_block")
                else:
                    cput(x, ICY, z, "minecraft:grass_block[snowy=false]")

# Glowing crystal underside core directly below island center
cput(ICX, 137, ICZ, "minecraft:sea_lantern")
cput(ICX, 138, ICZ, "minecraft:amethyst_block")

# Lush flowers, pink petals & flowering azalea on the island grass
flowers = [
    "minecraft:pink_petals[flower_amount=4,facing=north]",
    "minecraft:pink_petals[flower_amount=3,facing=east]",
    "minecraft:allium",
    "minecraft:blue_orchid",
    "minecraft:oxeye_daisy",
    "minecraft:flowering_azalea",
]
for (x, z) in island_surface:
    d = math.hypot(x - ICX, z - ICZ)
    # Keep bridge path, plaza, thrones, and tree trunk clear
    if d > 5.2 and d < 10.2 and not (abs(x - ICX) <= 2 and z < ICZ) and math.hypot(x - ICX, z - (ICZ + 6)) > 3.0:
        if rng_cos.random() < 0.22:
            cput(x, ICY + 1, z, rng_cos.choice(flowers))

# 4) 4 CASCADING WATERFALLS POURING OFF THE FLOATING ISLAND INTO THE COSMIC LAKE!
waterfall_spouts = [
    (ICX - 11, ICZ),  # West
    (ICX + 11, ICZ),  # East
    (ICX - 7, ICZ + 8),  # South-West
    (ICX + 7, ICZ + 8),  # South-East
]
for wx, wz in waterfall_spouts:
    # Small glowing spring pool on the island edge + falling water column into the cosmic lake!
    cput(wx, ICY, wz, "minecraft:water")
    cput(wx, ICY - 1, wz, "minecraft:sea_lantern")
    # Outward pour 1 block beyond rim
    dx_out = 1 if wx > ICX else -1
    dz_out = 1 if wz > ICZ else 0
    px_w = wx + dx_out
    pz_w = wz + dz_out
    for wy in range(138, ICY + 1):
        cput(px_w, wy, pz_w, "minecraft:water")
    # Glowing splash ring in the cosmic lake below
    cput(px_w, 135, pz_w, "minecraft:sea_lantern")

# 5) GIANT GLOWING CHERRY BLOSSOM TREE (back-center of island: x=400, z=429)
TX, TY, TZ = ICX, ICY + 1, ICZ + 6  # (400, 143, 429)
# Sculptural thick trunk rising y=143..150
for dy in range(8):
    # Gentle graceful lean forward toward the center of the island
    lean_z = -1 if dy >= 4 else 0
    cput(TX, TY + dy, TZ + lean_z, "minecraft:cherry_log[axis=y]")
    if dy <= 5:
        cput(TX - 1, TY + dy, TZ + lean_z, "minecraft:cherry_log[axis=y]")
        cput(TX + 1, TY + dy, TZ + lean_z, "minecraft:cherry_log[axis=y]")
    if dy <= 2:
        cput(TX, TY + dy, TZ - 1, "minecraft:cherry_log[axis=y]")
        cput(TX, TY + dy, TZ + 1, "minecraft:cherry_log[axis=y]")

# Spreading branches & billowing pink cherry canopy (y=148..154)
canopy_blobs = [
    (TX, TY + 8, TZ - 1, 5.2, 2.8),
    (TX - 4, TY + 7, TZ - 2, 3.8, 2.3),
    (TX + 4, TY + 7, TZ - 2, 3.8, 2.3),
    (TX, TY + 7, TZ - 5, 3.8, 2.2),
    (TX - 3, TY + 6, TZ + 2, 3.3, 2.0),
    (TX + 3, TY + 6, TZ + 2, 3.3, 2.0),
]
# Branch logs reaching into blobs
for bx, by, bz, _, _ in canopy_blobs[1:]:
    steps = 5
    for i in range(1, steps):
        t = i / steps
        lx = int(round(TX * (1 - t) + bx * t))
        ly = int(round((TY + 5) * (1 - t) + by * t))
        lz = int(round((TZ - 1) * (1 - t) + bz * t))
        cput(lx, ly, lz, "minecraft:cherry_wood")

for bx, by, bz, rx, ry in canopy_blobs:
    for x in range(int(bx - rx - 1), int(bx + rx + 2)):
        for y in range(int(by - ry - 1), int(by + ry + 2)):
            for z in range(int(bz - rx - 1), int(bz + rx + 2)):
                nd = ((x - bx) / rx) ** 2 + ((y - by) / ry) ** 2 + ((z - bz) / rx) ** 2
                if nd <= 1.0:
                    if (x, y, z) not in cos:
                        cput(x, y, z, "minecraft:cherry_leaves[persistent=true]")

# Hanging lanterns & glowing end-rod fireflies beneath the cherry blossom canopy!
for lx, lz in [(TX - 4, TZ - 2), (TX + 4, TZ - 2), (TX, TZ - 5), (TX - 2, TZ - 3), (TX + 2, TZ - 3)]:
    # Find lowest leaf in column and hang a lantern beneath it
    for ly in range(TY + 3, TY + 10):
        if cos.get((lx, ly, lz)) == "minecraft:cherry_leaves[persistent=true]":
            cput(lx, ly - 1, lz, "minecraft:lantern[hanging=true]")
            break

# 6) VICTORY SHRINE & TWIN ROYAL THRONES (for the two friends!)
# Central Celestial Crystal Monument at (400, 143, 422)
cput(ICX, 143, ICZ - 1, "minecraft:gold_block")
cput(ICX, 144, ICZ - 1, "minecraft:sea_lantern")
cput(ICX, 145, ICZ - 1, "minecraft:amethyst_block")
cput(ICX, 146, ICZ - 1, "minecraft:end_rod[facing=up]")
# Celebration table right in front of monument (cake + jukebox + enchanting table!)
cput(ICX, 143, ICZ - 3, "minecraft:quartz_block")
cput(ICX, 144, ICZ - 3, "minecraft:cake")
cput(ICX - 2, 143, ICZ - 2, "minecraft:jukebox")
cput(ICX + 2, 143, ICZ - 2, "minecraft:enchanting_table")

# Twin Royal Thrones at (396, 143, 423) and (404, 143, 423), facing North toward the entrance!
for thx in (ICX - 4, ICX + 4):
    thz = ICZ
    # Dais
    cfill(thx - 1, 142, thz - 1, thx + 1, 142, thz + 1, "minecraft:gold_block")
    # Seat
    cput(thx, 143, thz, "minecraft:cherry_stairs[facing=north,half=bottom]")
    # Armrests
    cput(thx - 1, 143, thz, "minecraft:quartz_stairs[facing=east,half=bottom]")
    cput(thx + 1, 143, thz, "minecraft:quartz_stairs[facing=west,half=bottom]")
    # Backrest & amethyst crown
    cput(thx, 143, thz + 1, "minecraft:quartz_pillar[axis=y]")
    cput(thx, 144, thz + 1, "minecraft:gold_block")
    cput(thx, 145, thz + 1, "minecraft:amethyst_cluster[facing=up]")
    cput(thx - 1, 144, thz + 1, "minecraft:end_rod[facing=up]")
    cput(thx + 1, 144, thz + 1, "minecraft:end_rod[facing=up]")

# 7) GIANT TILTED GOLDEN & AMETHYST SATURN ORBITAL RINGS ENCIRCLING THE ISLAND!
RCX, RCY, RCZ = 400.0, 149.0, 423.0
tilt_x = math.radians(22.0)
tilt_z = math.radians(-12.0)
for deg_i in range(0, 3600, 3):
    ang = math.radians(deg_i / 10.0)
    for r_ring, st_ring in (
        (16.2, "minecraft:purple_stained_glass"),
        (17.2, "minecraft:amethyst_block"),
        (18.2, "minecraft:gold_block"),
        (19.2, "minecraft:purple_stained_glass"),
    ):
        # Point on flat ring
        rx = r_ring * math.cos(ang)
        rz = r_ring * math.sin(ang)
        ry = 0.0
        # Tilt around X axis
        ry1 = ry * math.cos(tilt_x) - rz * math.sin(tilt_x)
        rz1 = ry * math.sin(tilt_x) + rz * math.cos(tilt_x)
        rx1 = rx
        # Tilt around Z axis
        rx2 = rx1 * math.cos(tilt_z) - ry1 * math.sin(tilt_z)
        ry2 = rx1 * math.sin(tilt_z) + ry1 * math.cos(tilt_z)
        rz2 = rz1

        wx = int(round(RCX + rx2))
        wy = int(round(RCY + ry2))
        wz = int(round(RCZ + rz2))
        # Don't collide with the bridge or overlook
        if wz <= 403 and abs(wx - 400) <= 5:
            continue
        if wy >= 139:
            if st_ring == "minecraft:gold_block" and (deg_i // 3) % 15 == 0:
                cput(wx, wy, wz, "minecraft:sea_lantern")
            else:
                cput(wx, wy, wz, st_ring)

# 8) BLAZING MINIATURE SUN HIGH ABOVE THE ISLAND (400, 159, 423)
def build_sphere(cx, cy, cz, radius, core_fn, shell_fn):
    ri = int(math.ceil(radius))
    for dx in range(-ri, ri + 1):
        for dy in range(-ri, ri + 1):
            for dz in range(-ri, ri + 1):
                d = math.sqrt(dx * dx + dy * dy + dz * dz)
                if d <= radius:
                    wx, wy, wz = cx + dx, cy + dy, cz + dz
                    if d <= radius - 1.05:
                        cput(wx, wy, wz, core_fn(wx, wy, wz))
                    else:
                        cput(wx, wy, wz, shell_fn(wx, wy, wz))


build_sphere(
    400, 159, 423, 3.3,
    lambda x, y, z: "minecraft:glowstone" if (x + y + z) % 2 == 0 else "minecraft:shroomlight",
    lambda x, y, z: "minecraft:yellow_stained_glass" if (x + y + z) % 2 == 0 else "minecraft:orange_stained_glass",
)
# Solar flare rays
for dx, dy, dz, facing in [
    (4, 0, 0, "east"), (-4, 0, 0, "west"),
    (0, 0, 4, "south"), (0, 0, -4, "north"),
    (0, -4, 0, "down"), (0, 4, 0, "up"),
]:
    cput(400 + dx, 159 + dy, 423 + dz, f"minecraft:end_rod[facing={facing}]")

# 9) 4 ORBITING ELEMENTAL PLANETS IN THE FOUR CORNERS OF THE COSMIC SKY!
# Planet 1: Ringed Ice Planet (NW: 381, 155, 408)
build_sphere(
    381, 155, 408, 3.0,
    lambda x, y, z: "minecraft:blue_ice",
    lambda x, y, z: "minecraft:packed_ice" if (x + y) % 2 == 0 else "minecraft:light_blue_stained_glass",
)
for deg_i in range(0, 360, 10):
    a = math.radians(deg_i)
    for rr in (4.5, 5.4):
        px = int(round(381 + rr * math.cos(a)))
        pz = int(round(408 + rr * math.sin(a)))
        py = int(round(155 + 0.35 * rr * math.sin(a)))
        cput(px, py, pz, "minecraft:sea_lantern" if deg_i % 60 == 0 else "minecraft:white_stained_glass")

# Planet 2: Volcanic Magma Planet (NE: 419, 155, 408)
build_sphere(
    419, 155, 408, 2.9,
    lambda x, y, z: "minecraft:shroomlight",
    lambda x, y, z: (
        "minecraft:magma_block" if (x + y + z) % 3 == 0
        else ("minecraft:red_stained_glass" if (x + z) % 2 == 0 else "minecraft:blackstone")
    ),
)

# Planet 3: Amethyst Crystal Moon (SW: 381, 154, 438)
build_sphere(
    381, 154, 438, 2.9,
    lambda x, y, z: "minecraft:sea_lantern",
    lambda x, y, z: "minecraft:amethyst_block" if (x + y + z) % 2 == 0 else "minecraft:purple_stained_glass",
)

# Planet 4: Emerald Lush Exoplanet (SE: 419, 156, 438)
build_sphere(
    419, 156, 438, 3.1,
    lambda x, y, z: "minecraft:sea_lantern",
    lambda x, y, z: (
        "minecraft:emerald_block" if (x + y) % 3 == 0
        else ("minecraft:moss_block" if (y + z) % 2 == 0 else "minecraft:cyan_stained_glass")
    ),
)

save_blueprint("cosmic_sanctuary", cos, COS_OX, COS_OY, COS_OZ, COS_SX, COS_SY, COS_SZ)

# =============================================================================
# PART 3: RENDER A TOP-DOWN PREVIEW PNG FOR VERIFICATION
# =============================================================================
try:
    from PIL import Image

    W, H = 61, 127  # x=370..430, z=323..449
    scale = 4
    img = Image.new("RGB", (W * scale, H * scale), (22, 22, 28))
    px = img.load()

    def set_cell(wx, wz, col):
        ix = wx - 370
        iz = wz - 323
        if 0 <= ix < W and 0 <= iz < H:
            for sx_i in range(scale):
                for sz_i in range(scale):
                    px[ix * scale + sx_i, iz * scale + sz_i] = col

    # Draw labyrinth solid base
    for wx in range(370, 431):
        for wz in range(326, 387):
            set_cell(wx, wz, (48, 50, 60))

    # Draw carved corridors at y=139
    for (wx, wy, wz), st in lab.items():
        if wy == 139 and st == "minecraft:air":
            set_cell(wx, wz, (180, 185, 195))
        elif wy == 144 and "soul_lantern" in st:
            set_cell(wx, wz, (80, 220, 240))

    # Draw solution path in gold
    for (c, r) in best_path:
        cx = MAZE_X0 + 2 + 4 * c
        cz = MAZE_Z0 + 2 + 4 * r
        set_cell(cx, cz, (255, 215, 60))

    # Draw cosmic room top-down summary
    for wx in range(371, 430):
        for wz in range(396, 449):
            set_cell(wx, wz, (12, 16, 38))
    for (wx, wy, wz), st in sorted(cos.items(), key=lambda kv: kv[0][1]):
        if wy == 165:
            continue  # don't hide room under ceiling stars
        if "cherry_leaves" in st:
            set_cell(wx, wz, (245, 160, 200))
        elif "gold_block" in st:
            set_cell(wx, wz, (255, 210, 60))
        elif "amethyst" in st or "purple" in st:
            set_cell(wx, wz, (165, 95, 230))
        elif "grass" in st or "moss" in st:
            set_cell(wx, wz, (85, 185, 90))
        elif "quartz" in st or "sea_lantern" in st:
            set_cell(wx, wz, (230, 245, 255))
        elif "yellow" in st or "orange" in st or "glowstone" in st:
            set_cell(wx, wz, (255, 195, 50))
        elif "ice" in st:
            set_cell(wx, wz, (140, 215, 255))
        elif "magma" in st or "red" in st:
            set_cell(wx, wz, (235, 85, 45))
        elif "emerald" in st:
            set_cell(wx, wz, (60, 220, 130))

    out_png = r"c:\Users\remix\Desktop\project\mcp-builder\labyrinth_cosmic_preview.png"
    img.save(out_png)
    print(f"Saved preview PNG: {out_png}")
except Exception as e:
    print(f"Preview skipped: {e}")
