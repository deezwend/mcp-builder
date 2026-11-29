#!/usr/bin/env python3
"""
Procedural generator for the Giant Lake & Central Island Sanctuary (Dev Göl ve Ada).
Centered at (CX, CZ) = (84, 392), ground surface Y = 137.
Player stands at [92, 138, 347] facing south (+z).
"""
import json
import math
import random

random.seed(20261118)

CX, CZ = 84, 392
G = 137  # Ground and water surface level

grid = {}  # (x, y, z) -> block state string

def put(x, y, z, state):
    grid[(int(x), int(y), int(z))] = state

def get(x, y, z):
    return grid.get((int(x), int(y), int(z)))

def lake_radius(theta):
    # Organic multi-harmonic lake boundary (~31..36 blocks radius)
    return (32.8
            + 2.0 * math.sin(2 * theta + 0.4)
            + 1.5 * math.cos(3 * theta - 0.7)
            + 0.9 * math.sin(5 * theta + 1.1))

def island_radius(theta):
    # Organic central island (~14..17.5 blocks radius)
    return (15.6
            + 1.3 * math.cos(2 * theta - 0.3)
            + 0.9 * math.sin(3 * theta + 0.5)
            + 0.5 * math.cos(4 * theta + 1.2))

# Track surface height and classification for each (x, z)
lake_cells = set()
island_cells = set()
shore_cells = set()
island_top_y = {}

# ---------------------------------------------------------------------------
# 1. EXCAVATE GIANT LAKE, BATHYMETRY & SCULPT CENTRAL ISLAND TERRAIN
# ---------------------------------------------------------------------------
for x in range(44, 125):
    for z in range(350, 434):
        dx = x - CX
        dz = z - CZ
        r = math.hypot(dx, dz)
        theta = math.atan2(dz, dx)

        rl = lake_radius(theta)
        ri = island_radius(theta)

        if r <= ri:
            # ---------------- CENTRAL ISLAND ----------------
            island_cells.add((x, z))
            # Distance inward from island edge
            d_in = ri - r

            # Underwater rocky cliff wall of the island (only outer rim d_in < 2.5 is visible underwater;
            # interior y = 131..136 is already solid dirt in the world!)
            if d_in < 2.5:
                for y in range(131, G):
                    put(x, y, z, "minecraft:stone")

            # East side gentle sandy cove around theta in (-0.45..0.45)
            is_east_cove = (-0.5 <= theta <= 0.5) and (d_in < 3.5)

            if is_east_cove:
                put(x, G, z, "minecraft:sand")
                if d_in > 1.5:
                    put(x, G + 1, z, "minecraft:sand")
                    island_top_y[(x, z)] = G + 1
                else:
                    island_top_y[(x, z)] = G
            elif d_in < 1.3:
                # Rocky shoreline skirt at y = G and G+1
                mat = "minecraft:mossy_cobblestone" if ((x // 2 + z // 2) % 2 == 0) else "minecraft:stone"
                put(x, G, z, mat)
                if d_in > 0.5:
                    put(x, G + 1, z, "minecraft:mossy_cobblestone" if (z % 2 == 0) else "minecraft:andesite")
                    island_top_y[(x, z)] = G + 1
                else:
                    island_top_y[(x, z)] = G
            elif d_in < 5.5:
                # Lower lush terrace (y = G+1 = 138, and G+2 = 139 near inner ring)
                top_y = G + 1 if d_in < 3.8 else G + 2
                for y in range(G + 1, top_y):
                    put(x, y, z, "minecraft:dirt")
                # Coherent patches of moss_block and grass_block for clean fill merging
                surf = "minecraft:moss_block" if ((x // 5 + z // 4) % 3 == 0) else "minecraft:grass_block[snowy=false]"
                put(x, top_y, z, surf)
                island_top_y[(x, z)] = top_y
            else:
                # Upper sanctuary plateau (y = G+3 = 140)
                for y in range(G + 1, G + 3):
                    put(x, y, z, "minecraft:dirt")
                put(x, G + 3, z, "minecraft:grass_block[snowy=false]")
                island_top_y[(x, z)] = G + 3

        elif r <= rl:
            # ---------------- GIANT LAKE ----------------
            lake_cells.add((x, z))
            # Normalized position across the channel between island (ri) and outer shore (rl)
            t = (r - ri) / max(1.0, (rl - ri))
            # Parabolic channel depth profile: shallow at edges (1..2 blocks), deep in middle (5..6 blocks)
            depth_factor = 4.0 * t * (1.0 - t)  # 0 at edges, 1.0 in middle of channel
            depth = int(round(1.5 + 4.5 * depth_factor))
            depth = max(1, min(6, depth))
            floor_y = G - depth  # e.g., 136 (shallow) down to 131 (deep trench)

            # Choose coherent lakebed material by depth band & sector so CommandPlanner merges large boxes
            if depth <= 2:
                # Shallow shelf near shore or island
                if abs(math.cos(theta)) > 0.55:
                    bed = "minecraft:sand"
                elif z < CZ:
                    bed = "minecraft:gravel"
                else:
                    bed = "minecraft:clay"
            elif depth <= 4:
                bed = "minecraft:gravel" if ((z // 6) % 2 == 0) else "minecraft:clay"
            else:
                # Deep trench (depth 5..6)
                bed = "minecraft:stone" if ((z // 5) % 3 != 0) else "minecraft:prismarine"

            put(x, floor_y, z, bed)
            # Fill water from floor_y + 1 up to G (137)
            for y in range(floor_y + 1, G + 1):
                put(x, y, z, "minecraft:water")

        elif r <= rl + 4.5:
            # ---------------- OUTER SHORELINE & BEACHES ----------------
            shore_cells.add((x, z))
            d_out = r - rl
            if d_out < 1.8:
                # Immediate water's edge
                if abs(math.cos(theta)) > 0.55 and z < 418:
                    # Sandy east & west beaches
                    put(x, G, z, "minecraft:sand")
                elif (z // 4) % 2 == 0:
                    put(x, G, z, "minecraft:moss_block")
                else:
                    put(x, G, z, "minecraft:mud" if (z // 2) % 2 == 0 else "minecraft:mossy_cobblestone")
            elif d_out < 3.4:
                if abs(math.cos(theta)) > 0.65 and z < 416:
                    put(x, G, z, "minecraft:sand" if d_out < 2.7 else "minecraft:sandstone")
                elif (z // 5) % 3 == 0:
                    put(x, G, z, "minecraft:moss_block")
                elif (z // 5) % 3 == 1:
                    put(x, G, z, "minecraft:podzol")
                else:
                    put(x, G, z, "minecraft:grass_block[snowy=false]")

# ---------------------------------------------------------------------------
# 2. UNDERWATER ECOSYSTEM: GLOWING REEFS, KELP FORESTS, SEAGRASS & LILY PADS
# ---------------------------------------------------------------------------
coral_types = [
    "minecraft:horn_coral_block",
    "minecraft:tube_coral_block",
    "minecraft:brain_coral_block",
    "minecraft:bubble_coral_block",
    "minecraft:fire_coral_block",
]

# Place 18 glowing underwater reef clusters in the mid/deep channel
for i in range(18):
    ang = i * (2 * math.pi / 18.0) + 0.15
    rl = lake_radius(ang)
    ri = island_radius(ang)
    rm = 0.5 * (ri + rl) + random.uniform(-2.0, 2.0)
    rx = int(round(CX + rm * math.cos(ang)))
    rz = int(round(CZ + rm * math.sin(ang)))

    # Find lakebed y at (rx, rz)
    fy = None
    for y in range(131, G):
        if get(rx, y, rz) != "minecraft:water" and get(rx, y, rz) is not None:
            fy = y
    if fy is not None and fy <= G - 3:
        light_block = random.choice(["minecraft:sea_lantern", "minecraft:ochre_froglight", "minecraft:verdant_froglight"])
        put(rx, fy, rz, light_block)
        coral = coral_types[i % len(coral_types)]
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            if get(rx + dx, fy + 1, rz + dz) == "minecraft:water":
                put(rx + dx, fy, rz + dz, coral)
        if get(rx, fy + 1, rz) == "minecraft:water":
            put(rx, fy + 1, rz, "minecraft:sea_pickle[pickles=4,waterlogged=true]")
        # Kelp stalks rising beside the reef
        for dx, dz in ((1, 1), (-1, -1), (1, -1)):
            kx, kz = rx + dx, rz + dz
            kfy = None
            for y in range(131, G):
                if get(kx, y, kz) != "minecraft:water" and get(kx, y, kz) is not None:
                    kfy = y
            if kfy is not None and kfy <= G - 3:
                kh = min(G - 1 - kfy, random.randint(2, 4))
                for ky in range(kfy + 1, kfy + kh):
                    put(kx, ky, kz, "minecraft:kelp_plant")
                put(kx, kfy + kh, kz, "minecraft:kelp[age=20]")

# Seagrass meadows along the lakebed (grouped in 3-block X-strips so water merges cleanly) & Lily pads on the surface
for (x, z) in sorted(lake_cells):
    # Skip bridge & boat corridors
    if 80 <= x <= 88 and z <= 379:
        continue
    if 88 <= x <= 101 and 357 <= z <= 366:
        continue
    if x % 3 == 0 and random.random() < 0.045:
        fy = None
        for y in range(131, G):
            if get(x, y, z) != "minecraft:water" and get(x, y, z) is not None:
                fy = y
        if fy is not None and fy <= G - 2:
            for dx in (0, 1, 2):
                if get(x + dx, fy + 1, z) == "minecraft:water" and get(x + dx, fy, z) not in (None, "minecraft:water"):
                    put(x + dx, fy + 1, z, "minecraft:seagrass")

    # Lily pads near island or outer shore
    dx, dz = x - CX, z - CZ
    r = math.hypot(dx, dz)
    theta = math.atan2(dz, dx)
    rl, ri = lake_radius(theta), island_radius(theta)
    if (r - ri < 3.5 or rl - r < 3.5) and random.random() < 0.04:
        put(x, G + 1, z, "minecraft:lily_pad")

# ---------------------------------------------------------------------------
# 3. CENTRAL ISLAND RETAINING WALLS, STAIRWAYS & CENTRAL PAVILION TEMPLE
# ---------------------------------------------------------------------------
# Sculpt a clean circular/octagonal upper plaza on the island around (CX, CZ) = (84, 392) at y = G+3 = 140
PLAZA_R = 8.5
for x in range(CX - 10, CX + 11):
    for z in range(CZ - 10, CZ + 11):
        r = math.hypot(x - CX, z - CZ)
        if r <= PLAZA_R:
            for y in range(G, G + 3):
                put(x, y, z, "minecraft:stone_bricks")
            # Ornate plaza floor pattern at y = G+3 (140)
            adx, adz = abs(x - CX), abs(z - CZ)
            if adx <= 4 and adz <= 4:
                if adx == 4 or adz == 4:
                    put(x, G + 3, z, "minecraft:polished_deepslate")
                elif (adx + adz) % 2 == 0:
                    put(x, G + 3, z, "minecraft:stone_bricks")
                else:
                    put(x, G + 3, z, "minecraft:chiseled_stone_bricks")
            else:
                put(x, G + 3, z, "minecraft:mossy_stone_bricks" if ((x + z) % 3 == 0) else "minecraft:stone_bricks")
            island_top_y[(x, z)] = G + 3
        elif r <= PLAZA_R + 1.2:
            # Retaining wall border at y = G+2 (139)
            for y in range(G, G + 2):
                put(x, y, z, "minecraft:stone_bricks")
            put(x, G + 2, z, "minecraft:mossy_stone_bricks" if ((x + z) % 2 == 0) else "minecraft:stone_bricks")
            island_top_y[(x, z)] = G + 2

# 4 Cardinal Stairways leading up from the lower island terrace (y=138) to the Pavilion Plaza (y=140)
# North stairs (z = 382..384, x = 83..85)
for sx in range(CX - 1, CX + 2):
    put(sx, G + 2, CZ - 10, "minecraft:stone_brick_stairs[facing=south,half=bottom]")
    put(sx, G + 2, CZ - 9, "minecraft:stone_bricks")
    put(sx, G + 3, CZ - 9, "minecraft:stone_brick_stairs[facing=south,half=bottom]")
    # South stairs
    put(sx, G + 2, CZ + 10, "minecraft:stone_brick_stairs[facing=north,half=bottom]")
    put(sx, G + 2, CZ + 9, "minecraft:stone_bricks")
    put(sx, G + 3, CZ + 9, "minecraft:stone_brick_stairs[facing=north,half=bottom]")
# East & West stairs
for sz in range(CZ - 1, CZ + 2):
    put(CX + 10, G + 2, sz, "minecraft:stone_brick_stairs[facing=west,half=bottom]")
    put(CX + 9, G + 2, sz, "minecraft:stone_bricks")
    put(CX + 9, G + 3, sz, "minecraft:stone_brick_stairs[facing=west,half=bottom]")
    put(CX - 10, G + 2, sz, "minecraft:stone_brick_stairs[facing=east,half=bottom]")
    put(CX - 9, G + 2, sz, "minecraft:stone_bricks")
    put(CX - 9, G + 3, sz, "minecraft:stone_brick_stairs[facing=east,half=bottom]")

# ---------------- THE GRAND ISLAND PAGODA PAVILION (KÖŞK) ----------------
# Base floor is y = PY = G + 3 = 140, centered at (CX, CZ) = (84, 392)
PY = G + 3  # 140

# Clear air inside the pavilion volume first
for x in range(CX - 6, CX + 7):
    for z in range(CZ - 6, CZ + 7):
        for y in range(PY + 1, PY + 17):
            put(x, y, z, "minecraft:air")

# Central Mystic Fountain & Crystal Shrine inside the Pavilion (3x3 around CX, CZ)
put(CX, PY - 1, CZ, "minecraft:sea_lantern")
put(CX, PY, CZ, "minecraft:chiseled_stone_bricks")
for dx in (-1, 0, 1):
    for dz in (-1, 0, 1):
        if dx == 0 and dz == 0:
            continue
        put(CX + dx, PY, CZ + dz, "minecraft:water")
        put(CX + dx, PY - 1, CZ + dz, "minecraft:sea_lantern")
# Fountain rim stairs around the 3x3 basin
for d in (-1, 0, 1):
    put(CX + d, PY + 1, CZ - 2, "minecraft:polished_deepslate_stairs[facing=south,half=bottom]")
    put(CX + d, PY + 1, CZ + 2, "minecraft:polished_deepslate_stairs[facing=north,half=bottom]")
    put(CX - 2, PY + 1, CZ + d, "minecraft:polished_deepslate_stairs[facing=east,half=bottom]")
    put(CX + 2, PY + 1, CZ + d, "minecraft:polished_deepslate_stairs[facing=west,half=bottom]")
for dx in (-2, 2):
    for dz in (-2, 2):
        put(CX + dx, PY + 1, CZ + dz, "minecraft:polished_deepslate_slab[type=bottom]")

# Central glowing crystal pillar inside fountain
put(CX, PY + 1, CZ, "minecraft:polished_deepslate_wall")
put(CX, PY + 2, CZ, "minecraft:ochre_froglight")
put(CX, PY + 3, CZ, "minecraft:amethyst_cluster[facing=up,waterlogged=false]")

# 12 Pavilion Pillars at radius 4 (corners and flankers of the 4 cardinal entrances)
pillar_offsets = [
    (-4, -4), (-2, -4), (2, -4), (4, -4),
    (-4, -2), (4, -2),
    (-4, 2),  (4, 2),
    (-4, 4),  (-2, 4),  (2, 4),  (4, 4),
]
for dx, dz in pillar_offsets:
    px, pz = CX + dx, CZ + dz
    put(px, PY + 1, pz, "minecraft:chiseled_stone_bricks")
    for y in range(PY + 2, PY + 6):
        put(px, y, pz, "minecraft:stripped_dark_oak_log[axis=y]")

# Low railings between corner pillars and flanker pillars (leaving the 3-block cardinal entrances open)
for s in (-1, 1):
    for d in (-3, 3):
        put(CX + d, PY + 1, CZ + 4 * s, "minecraft:dark_oak_fence")
        put(CX + 4 * s, PY + 1, CZ + d, "minecraft:dark_oak_fence")
        # Top arch valence under the eaves
        put(CX + d, PY + 5, CZ + 4 * s, "minecraft:dark_oak_Fence" if False else "minecraft:dark_oak_fence")
        put(CX + 4 * s, PY + 5, CZ + d, "minecraft:dark_oak_fence")

# Ring beam at y = PY + 5 (145)
for d in range(-4, 5):
    put(CX + d, PY + 5, CZ - 4, "minecraft:dark_oak_log[axis=x]")
    put(CX + d, PY + 5, CZ + 4, "minecraft:dark_oak_log[axis=x]")
    put(CX - 4, PY + 5, CZ + d, "minecraft:dark_oak_log[axis=z]")
    put(CX + 4, PY + 5, CZ + d, "minecraft:dark_oak_log[axis=z]")

# Arched entrance lintels & hanging lanterns at the 4 cardinal archways
for dx, dz in ((0, -4), (0, 4), (-4, 0), (4, 0)):
    put(CX + dx, PY + 4, CZ + dz, "minecraft:lantern[hanging=true]")

# Lower Tier Sweeping Pagoda Roof (y = PY + 6..PY + 8, spanning radius 6 down to radius 3)
# Layer 1 of lower roof: y = PY + 6 (146), radius 6 overhang
for x in range(CX - 6, CX + 7):
    for z in range(CZ - 6, CZ + 7):
        adx, adz = abs(x - CX), abs(z - CZ)
        m = max(adx, adz)
        if m == 6:
            # Upturned pagoda eaves at corners, slabs along edges
            if adx >= 5 and adz >= 5:
                put(x, PY + 6, z, "minecraft:dark_oak_slab[type=top]")
                if adx == 6 and adz == 6:
                    put(x, PY + 7, z, "minecraft:dark_oak_slab[type=bottom]")
                    put(x, PY + 5, z, "minecraft:lantern[hanging=true]")
            else:
                put(x, PY + 6, z, "minecraft:dark_oak_slab[type=bottom]")
        elif m == 5:
            put(x, PY + 6, z, "minecraft:spruce_planks")
        elif m == 4:
            put(x, PY + 6, z, "minecraft:dark_oak_planks")
            put(x, PY + 7, z, "minecraft:dark_oak_slab[type=bottom]")
        elif m == 3:
            put(x, PY + 7, z, "minecraft:spruce_planks")

# Second Story Lantern Chamber (y = PY + 7..PY + 9, radius 2)
for x in range(CX - 2, CX + 3):
    for z in range(CZ - 2, CZ + 3):
        adx, adz = abs(x - CX), abs(z - CZ)
        m = max(adx, adz)
        if m == 2:
            if adx == 2 and adz == 2:
                for y in range(PY + 7, PY + 10):
                    put(x, y, z, "minecraft:stripped_dark_oak_log[axis=y]")
            else:
                put(x, PY + 7, z, "minecraft:chiseled_stone_bricks")
                put(x, PY + 8, z, "minecraft:dark_oak_fence")
                put(x, PY + 9, z, "minecraft:dark_oak_log[axis=x]" if adz == 2 else "minecraft:dark_oak_log[axis=z]")
        elif m == 1:
            put(x, PY + 8, z, "minecraft:ochre_froglight")

# Upper Tier Pagoda Roof (y = PY + 10..PY + 12, radius 4 tapering to 0)
for x in range(CX - 4, CX + 5):
    for z in range(CZ - 4, CZ + 5):
        adx, adz = abs(x - CX), abs(z - CZ)
        m = max(adx, adz)
        if m == 4:
            if adx == 4 and adz == 4:
                put(x, PY + 10, z, "minecraft:dark_oak_slab[type=top]")
                put(x, PY + 9, z, "minecraft:lantern[hanging=true]")
            else:
                put(x, PY + 10, z, "minecraft:dark_oak_slab[type=bottom]")
        elif m == 3:
            put(x, PY + 10, z, "minecraft:spruce_planks")
            if adx < 3 and adz < 3:
                put(x, PY + 11, z, "minecraft:dark_oak_slab[type=bottom]")
        elif m == 2:
            put(x, PY + 10, z, "minecraft:dark_oak_planks")
            put(x, PY + 11, z, "minecraft:dark_oak_slab[type=bottom]")
        elif m == 1:
            put(x, PY + 11, z, "minecraft:spruce_planks")
            put(x, PY + 12, z, "minecraft:dark_oak_slab[type=bottom]")
        elif m == 0:
            put(x, PY + 11, z, "minecraft:dark_oak_planks")
            put(x, PY + 12, z, "minecraft:chiseled_stone_bricks")

# Ornamental Pagoda Finial Spire (y = PY + 13..PY + 16 = 153..156)
put(CX, PY + 13, CZ, "minecraft:polished_deepslate_wall")
put(CX, PY + 14, CZ, "minecraft:polished_deepslate_wall")
put(CX, PY + 15, CZ, "minecraft:end_rod[facing=up]")
put(CX, PY + 16, CZ, "minecraft:lantern[hanging=false]")

# ---------------------------------------------------------------------------
# 4. NORTH ENTRANCE PROMENADE, HARBOUR PIER & ARCHED BRIDGE TO THE ISLAND
# ---------------------------------------------------------------------------
# A. Welcoming Stone Plaza right in front of the player ([92, 138, 347])
# Leads from (88..94, 350..354) smoothly over to the North Pier at (82..86, 354..358)
for z in range(350, 358):
    # Curve center x smoothly from 91 at z=350 to 84 at z=357
    t = (z - 350) / 7.0
    cx_path = int(round(91 * (1.0 - t) + 84 * t))
    for dx in range(-2, 3):
        px = cx_path + dx
        if abs(dx) == 2:
            put(px, G, z, "minecraft:mossy_stone_bricks" if (z % 2 == 0) else "minecraft:stone_bricks")
        else:
            put(px, G, z, "minecraft:chiseled_stone_bricks" if (dx == 0 and z % 2 == 0) else "minecraft:stone_bricks")
        put(px, G + 1, z, "minecraft:air")

# Entrance Gate Lantern Pillars at z = 351 (4 blocks in front of player!)
for px in (88, 94):
    put(px, G, 351, "minecraft:polished_deepslate")
    put(px, G + 1, 351, "minecraft:mossy_stone_bricks")
    put(px, G + 2, 351, "minecraft:mossy_stone_brick_wall")
    put(px, G + 3, 351, "minecraft:mossy_stone_brick_wall")
    put(px, G + 4, 351, "minecraft:chiseled_stone_bricks")
    put(px, G + 5, 351, "minecraft:lantern[hanging=false]")

# B. North Timber Harbour Pier (x = 82..86, z = 357..363) at y = G + 1 = 138
for z in range(357, 364):
    for x in range(82, 87):
        if z == 357 and x in (83, 84, 85):
            put(x, G + 1, z, "minecraft:spruce_stairs[facing=south,half=bottom]")
        else:
            put(x, G + 1, z, "minecraft:spruce_slab[type=bottom]" if x in (82, 86) else "minecraft:spruce_planks")
    # Side pier posts & railings
    for px in (82, 86):
        if z in (358, 361, 363):
            for y in range(133, G + 3):
                put(px, y, z, "minecraft:dark_oak_log[axis=y]")
            put(px, G + 3, z, "minecraft:lantern[hanging=false]" if z != 361 else "minecraft:spruce_slab[type=bottom]")
        else:
            put(px, G + 2, z, "minecraft:spruce_fence")

# C. Graceful Arched Bridge from Pier (z = 364) to Island North Shore (z = 377)
# Spans z = 364..377 (length 14), x = 82..86 (width 5: 3-block walkway + 2 railings)
for z in range(364, 378):
    # Normalized arch parameter u in [0, 1]
    u = (z - 364) / 13.0
    arch_h = math.sin(u * math.pi)  # 0 at ends, 1.0 at middle (z=370..371)
    # Height in half-blocks above G+1 (138): 0 to 5 half-blocks (+2.5 blocks at crown)
    half_steps = int(round(arch_h * 5.0))
    by = (G + 1) + (half_steps // 2)
    slab_type = "top" if (half_steps % 2 == 1) else "bottom"

    # Clear air above the bridge deck
    for x in range(82, 87):
        for y in range(by + 1, by + 6):
            put(x, y, z, "minecraft:air")

    # Walkway (x = 83, 84, 85)
    for x in (83, 84, 85):
        deck_mat = "minecraft:spruce_slab" if x != 84 else "minecraft:dark_oak_slab"
        put(x, by, z, f"{deck_mat}[type={slab_type}]")
        # Solid support under top slabs so there are no gaps between steps
        if slab_type == "top":
            put(x, by - 1, z, "minecraft:spruce_slab[type=top]")

    # Bridge side arches & railings (x = 82, 86)
    for px in (82, 86):
        put(px, by, z, "minecraft:stone_bricks" if slab_type == "top" else "minecraft:stone_brick_slab[type=bottom]")
        if z in (364, 368, 373, 377):
            # Bridge pilings going down into the lakebed
            if z in (364, 377):
                for y in range(132, by + 1):
                    put(px, y, z, "minecraft:mossy_stone_bricks" if y <= G else "minecraft:stone_bricks")
            put(px, by + 1, z, "minecraft:stone_brick_wall")
            put(px, by + 2, z, "minecraft:dark_oak_fence")
            put(px, by + 3, z, "minecraft:lantern[hanging=false]")
        else:
            put(px, by + 1, z, "minecraft:spruce_fence")

# Connect South end of Bridge (z = 378..381) smoothly up to the Island North Stairway (z = 382)
for z in range(378, 382):
    for x in range(83, 86):
        put(x, G + 1, z, "minecraft:stone_bricks" if (x + z) % 2 == 0 else "minecraft:mossy_stone_bricks")
        put(x, G + 2, z, "minecraft:air")

# ---------------------------------------------------------------------------
# 5. MOORED WOODEN SAILBOAT BESIDE THE NORTH PIER (x = 89..99, z = 359..363)
# ---------------------------------------------------------------------------
BX, BZ = 94, 361
# Hull bottom at y = G (137, in water) and gunwales at y = G + 1 (138)
for dx in range(-4, 5):
    half_w = 2 if abs(dx) <= 2 else (1 if abs(dx) == 3 else 0)
    for dz in range(-half_w, half_w + 1):
        x, z = BX + dx, BZ + dz
        put(x, G, z, "minecraft:dark_oak_planks")
        if abs(dx) == 4 or abs(dz) == half_w:
            put(x, G + 1, z, "minecraft:dark_oak_stairs[facing=north,half=bottom]" if dz < 0 else
                             ("minecraft:dark_oak_stairs[facing=south,half=bottom]" if dz > 0 else "minecraft:dark_oak_slab[type=bottom]"))
        else:
            put(x, G + 1, z, "minecraft:spruce_slab[type=bottom]")
# Bow and stern tips
put(BX - 5, G + 1, BZ, "minecraft:dark_oak_slab[type=top]")
put(BX + 5, G + 1, BZ, "minecraft:dark_oak_slab[type=top]")
put(BX + 5, G + 2, BZ, "minecraft:lantern[hanging=false]")
# Mast & Billowing Sail
for y in range(G + 1, G + 9):
    put(BX, y, BZ, "minecraft:spruce_fence" if y == G + 8 else "minecraft:stripped_spruce_log[axis=y]")
put(BX, G + 9, BZ, "minecraft:lantern[hanging=false]")
# Curved white & red striped sail (y = G+3..G+7)
for sy in range(G + 3, G + 8):
    bulge = 1 if sy in (G + 4, G + 5, G + 6) else 0
    for dz in range(-2, 3):
        mat = "minecraft:red_wool" if abs(dz) == 1 else "minecraft:white_wool"
        put(BX - bulge, sy, BZ + dz, mat)

# ---------------------------------------------------------------------------
# 6. GIANT WEEPING SAKURA (CHERRY BLOSSOM) TREE ON THE WEST ISLAND (x = 74, z = 394)
# ---------------------------------------------------------------------------
TX, TZ = 74, 394
TY = island_top_y.get((TX, TZ), G + 1)

# Spreading roots gripping the island soil
for dx, dz in ((-2, 0), (-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1)):
    rx, rz = TX + dx, TZ + dz
    ry = island_top_y.get((rx, rz), G + 1)
    put(rx, ry, rz, "minecraft:cherry_wood")
    if abs(dx) + abs(dz) == 1:
        put(rx, ry + 1, rz, "minecraft:cherry_wood")

# Curved thick trunk rising up and leaning slightly South-West over the water
trunk_pts = []
for dy in range(0, 9):
    ox = -1 if dy >= 4 else 0
    oz = 1 if dy >= 6 else 0
    for tx_off, tz_off in ((0, 0), (-1, 0) if dy < 5 else (0, 0), (0, 1) if dy < 3 else (0, 0)):
        put(TX + ox + tx_off, TY + 1 + dy, TZ + oz + tz_off, "minecraft:cherry_wood")
    trunk_pts.append((TX + ox, TY + 1 + dy, TZ + oz))

# Arching branches radiating from the upper trunk
branch_targets = [
    (TX - 6, TY + 10, TZ - 3),
    (TX - 7, TY + 9,  TZ + 2),
    (TX - 4, TY + 11, TZ + 6),
    (TX + 2, TY + 12, TZ + 5),
    (TX + 3, TY + 11, TZ - 4),
    (TX - 2, TY + 13, TZ + 0),
]
sx, sy, sz = trunk_pts[-1]
for bx, by, bz in branch_targets:
    steps = max(abs(bx - sx), abs(by - sy), abs(bz - sz))
    for i in range(1, steps + 1):
        t = i / float(steps)
        cx = int(round(sx + (bx - sx) * t))
        cy = int(round(sy + (by - sy) * t + 0.8 * math.sin(t * math.pi)))
        cz = int(round(sz + (bz - sz) * t))
        put(cx, cy, cz, "minecraft:cherry_wood")

    # Lush cherry blossom canopy clouds around each branch tip
    for dx in range(-4, 5):
        for dy in range(-2, 3):
            for dz in range(-4, 5):
                dist = math.sqrt((dx / 4.2) ** 2 + (dy / 2.2) ** 2 + (dz / 4.2) ** 2)
                if dist <= 1.0:
                    lx, ly, lz = bx + dx, by + dy, bz + dz
                    if get(lx, ly, lz) in (None, "minecraft:air"):
                        put(lx, ly, lz, "minecraft:cherry_leaves[persistent=true]")
                        # Hanging weeping cherry blossom tendrils & glowing froglights under the canopy
                        if dy == -1 and dist < 0.75 and (lx + lz) % 5 == 0:
                            if get(lx, ly - 1, lz) in (None, "minecraft:air"):
                                put(lx, ly - 1, lz, "minecraft:cherry_leaves[persistent=true]")
                                if (lx * 3 + lz) % 7 == 0 and get(lx, ly - 2, lz) in (None, "minecraft:air"):
                                    put(lx, ly - 2, lz, "minecraft:spore_blossom")
                elif dist <= 0.45 and dy == 0:
                    put(bx + dx, by + dy, bz + dz, "minecraft:pearlescent_froglight")

# ---------------------------------------------------------------------------
# 7. EAST ISLAND COVE: CAMPFIRE OVERLOOK & FISHING JETTY (x = 94..104, z = 390..395)
# ---------------------------------------------------------------------------
# Cozy campfire & log benches on the eastern terrace of the island (x = 95, z = 392)
CFX, CFZ = 95, 392
CFY = island_top_y.get((CFX, CFZ), G + 1)
put(CFX, CFY, CFZ, "minecraft:cobblestone")
put(CFX, CFY + 1, CFZ, "minecraft:campfire[lit=true,signal_fire=false,waterlogged=false,facing=east]")
# Log seats around the campfire
for dx in (-1, 0, 1):
    sy = island_top_y.get((CFX + dx, CFZ - 2), G + 1)
    put(CFX + dx, sy + 1, CFZ - 2, "minecraft:spruce_log[axis=x]")
    sy2 = island_top_y.get((CFX + dx, CFZ + 2), G + 1)
    put(CFX + dx, sy2 + 1, CFZ + 2, "minecraft:spruce_log[axis=x]")

# Small East Fishing Jetty extending out into the eastern lake channel (x = 98..104, z = 391..393)
for x in range(98, 105):
    for z in range(391, 394):
        put(x, G + 1, z, "minecraft:spruce_slab[type=bottom]")
    if x in (99, 104):
        for pz in (391, 393):
            for y in range(134, G + 2):
                put(x, y, pz, "minecraft:spruce_log[axis=y]")
            if x == 104:
                put(x, G + 2, pz, "minecraft:spruce_fence")
                put(x, G + 3, pz, "minecraft:lantern[hanging=false]")
put(103, G + 2, 391, "minecraft:barrel[facing=up,open=false]")

# ---------------------------------------------------------------------------
# 8. DRAMATIC SOUTH SHORE BACKDROP: TOWERING CLIFF & TWIN WATERFALLS (z = 421..431)
# ---------------------------------------------------------------------------
# Along the southern rim of the lake (x = 68..100, z = 421..431), raise a scenic rocky ridge
# up to y = G + 14 (151) with two cascading waterfalls plunging into the southern lake bay!
for x in range(66, 103):
    for z in range(420, 432):
        # Normalized ridge shape: highest around x = 76..92, z = 426..428
        dx_c = (x - 84.0) / 18.0
        dz_c = (z - 426.5) / 5.0
        ridge_env = max(0.0, 1.0 - dx_c ** 2) * max(0.0, 1.0 - dz_c ** 2)
        if ridge_env <= 0.05:
            continue
        # Modulate cliff height with harmonic ridges
        h = int(round(14.0 * ridge_env + 1.8 * math.sin(x * 0.45) * math.cos(z * 0.5)))
        if h < 1:
            continue

        # Carve two waterfall channels on the north face of the cliff (z <= 426) at x = 79..80 and x = 88..89
        is_wf_channel = (x in (79, 80, 88, 89)) and (420 <= z <= 426)
        if is_wf_channel and h >= 3:
            h = max(2, h - 2)

        top_y = G + h
        for y in range(G, top_y):
            # Stratified rock layers for clean look and great /fill merging
            if y % 4 == 0:
                mat = "minecraft:mossy_cobblestone"
            elif y % 2 == 0:
                mat = "minecraft:stone"
            else:
                mat = "minecraft:andesite"
            put(x, y, z, mat)

        if is_wf_channel:
            # Waterfall stream pouring down the carved cliff channel into the lake!
            put(x, top_y - 1, z, "minecraft:mossy_cobblestone")
            put(x, top_y, z, "minecraft:water")
            if z <= 423:
                for wy in range(G + 1, top_y + 1):
                    put(x, wy, z, "minecraft:water")
        else:
            # Lush moss & grass cap on top of the cliff
            put(x, top_y, z, "minecraft:moss_block" if (x + z) % 2 == 0 else "minecraft:grass_block[snowy=false]")
            if top_y >= G + 6 and (x * 5 + z * 3) % 11 == 0:
                put(x, top_y + 1, z, "minecraft:flowering_azalea")
            elif top_y >= G + 4 and (x + z * 2) % 7 == 0:
                put(x, top_y + 1, z, "minecraft:short_grass")

# Frothy splash pools at the base of the two waterfalls (x = 78..81 and 87..90, z = 418..421)
for wx in (79, 80, 88, 89):
    put(wx, G - 1, 420, "minecraft:sea_lantern")
    put(wx, G, 420, "minecraft:water")
    put(wx, G + 1, 419, "minecraft:lily_pad")

# ---------------------------------------------------------------------------
# 9. ISLAND & SHORELINE GARDENS, LANTERNS, WEEPING WILLOWS & DETAILS
# ---------------------------------------------------------------------------
# A. Weeping Willow Trees on the East & North-West outer lake banks
willow_locs = [(51, 376), (116, 378), (113, 408), (54, 409)]
for wx, wz in willow_locs:
    for y in range(G + 1, G + 7):
        put(wx, y, wz, "minecraft:oak_log[axis=y]")
    for dx in range(-3, 4):
        for dz in range(-3, 4):
            for dy in range(5, 9):
                dist = math.sqrt((dx / 3.5) ** 2 + ((dy - 6.5) / 2.0) ** 2 + (dz / 3.5) ** 2)
                if dist <= 1.0 and get(wx + dx, G + dy, wz + dz) in (None, "minecraft:air"):
                    put(wx + dx, G + dy, wz + dz, "minecraft:oak_leaves[persistent=true]")
            # Hanging willow leaf vines around the outer rim
            if 2.2 <= math.hypot(dx, dz) <= 3.3 and (dx + dz) % 2 == 0:
                vlen = 2 + (( abs(dx * 3 + dz) ) % 3)
                for vy in range(G + 5 - vlen, G + 5):
                    if get(wx + dx, vy, wz + dz) in (None, "minecraft:air"):
                        put(wx + dx, vy, wz + dz, "minecraft:oak_leaves[persistent=true]")

# B. Island Flora: Pink Petals under the Cherry Tree, Azaleas, Flowers & Lantern Posts
for (x, z), ty in list(island_top_y.items()):
    if ty not in (G + 1, G + 2):
        continue
    # Skip stairways, bridge approach, campfire area
    if 81 <= x <= 87 and z <= 385:
        continue
    if 93 <= x <= 99 and 389 <= z <= 395:
        continue
    if get(x, ty + 1, z) not in (None, "minecraft:air"):
        continue
    surf = get(x, ty, z)
    if surf not in ("minecraft:grass_block[snowy=false]", "minecraft:moss_block"):
        continue

    # Under the cherry tree (west island): blanket with pink_petals
    if math.hypot(x - TX, z - TZ) <= 6.5:
        if random.random() < 0.45:
            amt = random.choice([2, 3, 4])
            fac = random.choice(["north", "south", "east", "west"])
            put(x, ty + 1, z, f"minecraft:pink_petals[facing={fac},flower_amount={amt}]")
        continue

    r = random.random()
    if r < 0.08:
        put(x, ty + 1, z, "minecraft:short_grass")
    elif r < 0.13:
        put(x, ty + 1, z, "minecraft:fern")
    elif r < 0.17:
        put(x, ty + 1, z, random.choice([
            "minecraft:allium",
            "minecraft:lily_of_the_valley",
            "minecraft:azure_bluet",
            "minecraft:oxeye_daisy",
        ]))
    elif r < 0.20:
        put(x, ty + 1, z, random.choice(["minecraft:azalea", "minecraft:flowering_azalea"]))

# 8 Ornate Lantern Bollards around the Island Perimeter & Plaza Corners
island_lanterns = [
    (CX - 6, CZ - 6), (CX + 6, CZ - 6), (CX - 6, CZ + 6), (CX + 6, CZ + 6),
    (CX - 3, CZ - 12), (CX + 3, CZ - 12), (CX - 11, CZ), (CX, CZ + 12),
]
for lx, lz in island_lanterns:
    ly = island_top_y.get((lx, lz), G + 2)
    put(lx, ly + 1, lz, "minecraft:mossy_stone_brick_wall")
    put(lx, ly + 2, lz, "minecraft:spruce_fence")
    put(lx, ly + 3, lz, "minecraft:lantern[hanging=false]")

# C. Outer Shoreline Reeds (Sugar Cane), Ferns & Boulders
for (x, z) in sorted(shore_cells):
    if 80 <= x <= 96 and z <= 362:
        continue
    if z >= 420:
        continue
    if get(x, G + 1, z) not in (None, "minecraft:air"):
        continue
    g_block = get(x, G, z)
    if g_block in ("minecraft:sand", "minecraft:moss_block", "minecraft:mud", "minecraft:grass_block[snowy=false]"):
        # Check if adjacent to water at y=G for sugar cane
        adj_water = any(get(x + dx, G, z + dz) == "minecraft:water" for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)))
        if adj_water and random.random() < 0.14:
            h_cane = random.choice([2, 3])
            for cy in range(G + 1, G + 1 + h_cane):
                put(x, cy, z, "minecraft:sugar_cane")
        elif not adj_water and g_block != "minecraft:sand":
            rv = random.random()
            if rv < 0.08:
                put(x, G + 1, z, "minecraft:short_grass")
            elif rv < 0.12:
                put(x, G + 1, z, "minecraft:fern")
            elif rv < 0.14:
                put(x, G + 1, z, "minecraft:flowering_azalea")

# Shoreline Lantern Posts around the Lake Rim so the whole lake perimeter glows at dusk/night
for i in range(12):
    ang = i * (2 * math.pi / 12.0) + 0.25
    rl = lake_radius(ang) + 2.0
    lx = int(round(CX + rl * math.cos(ang)))
    lz = int(round(CZ + rl * math.sin(ang)))
    if lz >= 420 or (80 <= lx <= 95 and lz <= 362):
        continue
    put(lx, G, lz, "minecraft:mossy_stone_bricks")
    put(lx, G + 1, lz, "minecraft:mossy_stone_brick_wall")
    put(lx, G + 2, lz, "minecraft:spruce_fence")
    put(lx, G + 3, lz, "minecraft:spruce_fence")
    put(lx, G + 4, lz, "minecraft:lantern[hanging=false]")

# ---------------------------------------------------------------------------
# 10. EXPORT BLOCKS JSON & SIMULATE COMMANDPLANNER BOX MERGE COUNT
# ---------------------------------------------------------------------------
# Remove sky air (y >= G+1 is already air in the world) to avoid unnecessary entries
for k in [k for k, v in grid.items() if v == "minecraft:air" and k[1] >= G + 1]:
    del grid[k]

blocks_list = [{"pos": [x, y, z], "state": s} for (x, y, z), s in sorted(grid.items(), key=lambda kv: (kv[0][1], kv[0][2], kv[0][0]))]
out_path = r"c:\Users\remix\Desktop\project\mcp-builder\lake_island_blocks.json"
with open(out_path, "w", encoding="utf-8") as f:
    json.dump(blocks_list, f)

# Count merged boxes using CommandPlanner's exact greedy algorithm
by_state = {}
for (x, y, z), s in grid.items():
    by_state.setdefault(s, []).append((x, y, z))

total_boxes = 0
for s, pts in by_state.items():
    rem = set(pts)
    for (x0, y0, z0) in sorted(pts, key=lambda p: (p[1], p[2], p[0])):
        if (x0, y0, z0) not in rem:
            continue
        x1, y1, z1 = x0, y0, z0
        while (x1 + 1, y0, z0) in rem:
            x1 += 1
        while all((x, y0, z1 + 1) in rem for x in range(x0, x1 + 1)):
            z1 += 1
        while all((x, y1 + 1, z) in rem for z in range(z0, z1 + 1) for x in range(x0, x1 + 1)):
            y1 += 1
        for yy in range(y0, y1 + 1):
            for zz in range(z0, z1 + 1):
                for xx in range(x0, x1 + 1):
                    rem.discard((xx, yy, zz))
        total_boxes += 1

xs = [p[0] for p in grid]
ys = [p[1] for p in grid]
zs = [p[2] for p in grid]
print(f"Total blocks: {len(blocks_list)} | Unique states: {len(by_state)} | Merged /fill+/setblock commands: {total_boxes}")
print(f"BBox: X {min(xs)}..{max(xs)}, Y {min(ys)}..{max(ys)}, Z {min(zs)}..{max(zs)}")
print(f"Estimated build time at 40 cmds/sec: {total_boxes / 40.0:.1f}s")
