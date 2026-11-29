#!/usr/bin/env python3
"""
Generator for the 16x16 Chunk (256x256 Block) Mega-Lake & Grand Central Island Sanctuary.
Footprint: X in -72..184 (257 blocks = 16+ chunks), Z in 348..604 (257 blocks = 16+ chunks).
Centered at (CX, CZ) = (56, 476), ground/water level G = 137.
"""
import json
import math
import random

random.seed(20261118)

CX, CZ = 56, 476
G = 137

def lake_radius(theta):
    # Base radius ~125..129 blocks (diameter ~256+ blocks + 5-block shore = 263x261 blocks = 16.4x16.3 chunks!)
    r = (125.0
         + 2.5 * abs(math.sin(theta))
         + 2.8 * math.sin(2 * theta + 0.4)
         + 2.0 * math.cos(3 * theta - 0.6))
    # Smoothly indent the North-East sector (theta in -0.95 .. -0.55) to stay clear of (x>=125, z<=382)
    ang_diff = theta - (-0.78)
    while ang_diff > math.pi:
        ang_diff -= 2 * math.pi
    while ang_diff < -math.pi:
        ang_diff += 2 * math.pi
    if abs(ang_diff) < 0.48:
        indent = 26.0 * (math.cos(ang_diff * math.pi / 0.48) * 0.5 + 0.5)
        r -= indent
    return r

def island_radius(theta):
    # Massive central island (~46..52 blocks radius = ~100x100 blocks across!)
    return (48.0
            + 2.5 * math.cos(2 * theta - 0.3)
            + 1.8 * math.sin(3 * theta + 0.5)
            + 1.0 * math.cos(5 * theta + 0.8))

def count_merged_boxes(grid_dict):
    by_state = {}
    for pos, s in grid_dict.items():
        by_state.setdefault(s, []).append(pos)
    total_boxes = 0
    for s, pts in by_state.items():
        rem = set(pts)
        for (x0, y0, z0) in sorted(pts, key=lambda p: (p[1], p[2], p[0])):
            if (x0, y0, z0) not in rem:
                continue
            x1, y1, z1 = x0, y0, z0
            while (x1 + 1, y0, z0) in rem and (x1 - x0 + 2) <= 32768:
                x1 += 1
            while (x1 - x0 + 1) * (z1 - z0 + 2) <= 32768 and all((x, y0, z1 + 1) in rem for x in range(x0, x1 + 1)):
                z1 += 1
            while (x1 - x0 + 1) * (z1 - z0 + 1) * (y1 - y0 + 2) <= 32768 and all((x, y1 + 1, z) in rem for z in range(z0, z1 + 1) for x in range(x0, x1 + 1)):
                y1 += 1
            for yy in range(y0, y1 + 1):
                for zz in range(z0, z1 + 1):
                    for xx in range(x0, x1 + 1):
                        rem.discard((xx, yy, zz))
            total_boxes += 1
    return total_boxes

# ===========================================================================
# PHASE 1: 256x256 LAKE EXCAVATION, WATER VOLUME, ISLAND & CLIFF LANDMASSES
# ===========================================================================
p1 = {}
def put1(x, y, z, s):
    p1[(int(x), int(y), int(z))] = s

island_top_y = {}
lake_floor_y = {}
shore_cells = []

for z in range(346, 607):
    qz = (z // 2) * 2
    for x in range(-74, 187):
        if x >= 125 and z <= 382:
            continue
        qx = (x // 2) * 2
        dx = qx - CX
        dz = qz - CZ
        r = math.hypot(dx, dz)
        theta = math.atan2(dz, dx)

        rl = lake_radius(theta)
        ri = island_radius(theta)

        if r <= ri:
            # ---------------- MASSIVE 100x100 CENTRAL ISLAND ----------------
            d_in = ri - r
            if d_in < 2.2:
                for y in range(130, G):
                    put1(x, y, z, "minecraft:stone")

            if -0.45 <= theta <= 0.45 and d_in < 7.0:
                put1(x, G, z, "minecraft:sand")
                if d_in > 3.0:
                    put1(x, G + 1, z, "minecraft:sand")
                    island_top_y[(x, z)] = G + 1
                else:
                    island_top_y[(x, z)] = G
            elif d_in < 2.0:
                put1(x, G, z, "minecraft:mossy_cobblestone" if (z // 4) % 2 == 0 else "minecraft:stone")
                put1(x, G + 1, z, "minecraft:stone")
                island_top_y[(x, z)] = G + 1
            elif d_in < 10.0:
                put1(x, G + 1, z, "minecraft:dirt")
                surf = "minecraft:moss_block" if ((z // 8) % 3 == 0) else "minecraft:grass_block[snowy=false]"
                put1(x, G + 2, z, surf)
                island_top_y[(x, z)] = G + 2
            elif d_in < 24.0:
                for y in range(G + 1, G + 4):
                    put1(x, y, z, "minecraft:dirt")
                surf = "minecraft:moss_block" if ((z // 8) % 4 == 0) else "minecraft:grass_block[snowy=false]"
                put1(x, G + 4, z, surf)
                island_top_y[(x, z)] = G + 4
            else:
                for y in range(G + 1, G + 6):
                    put1(x, y, z, "minecraft:dirt")
                if d_in < 26.0:
                    put1(x, G + 6, z, "minecraft:mossy_stone_bricks")
                    put1(x, G + 7, z, "minecraft:stone_bricks")
                else:
                    put1(x, G + 6, z, "minecraft:stone_bricks")
                    adx, adz = abs(x - CX), abs(z - CZ)
                    if adx <= 10 and adz <= 10:
                        put1(x, G + 7, z, "minecraft:polished_deepslate" if (adx == 10 or adz == 10) else "minecraft:stone_bricks")
                    else:
                        put1(x, G + 7, z, "minecraft:stone_bricks")
                island_top_y[(x, z)] = G + 7

        elif r <= rl:
            # ---------------- 16x16 CHUNK MEGA-LAKE ----------------
            t = (r - ri) / max(1.0, (rl - ri))
            df = 4.0 * t * (1.0 - t)
            if df < 0.28:
                depth = 2
                bed = "minecraft:sand" if abs(math.cos(theta)) > 0.5 else "minecraft:clay"
            elif df < 0.58:
                depth = 4
                bed = "minecraft:gravel" if ((z // 12) % 2 == 0) else "minecraft:clay"
            elif df < 0.84:
                depth = 6
                bed = "minecraft:stone"
            else:
                depth = 7
                bed = "minecraft:prismarine" if ((z // 10) % 3 == 0) else "minecraft:stone"

            fy = G - depth
            lake_floor_y[(x, z)] = fy
            put1(x, fy, z, bed)
            for y in range(fy + 1, G + 1):
                put1(x, y, z, "minecraft:water")

        elif r <= rl + 5.0:
            # ---------------- OUTER COASTLINE & BEACHES ----------------
            d_out = r - rl
            shore_cells.append((x, z))
            if d_out < 3.0:
                if abs(math.cos(theta)) > 0.5 and z < 580:
                    put1(x, G, z, "minecraft:sand")
                elif (z // 8) % 2 == 0:
                    put1(x, G, z, "minecraft:moss_block")
                else:
                    put1(x, G, z, "minecraft:mossy_cobblestone")
            else:
                if abs(math.cos(theta)) > 0.55 and z < 576:
                    put1(x, G, z, "minecraft:sandstone")
                elif (z // 8) % 2 == 0:
                    put1(x, G, z, "minecraft:moss_block")

# Also add the Southern Mountain Cliff & Triple Waterfall Landmass (X: 20..92, Z: 590..603) to Phase 1
# using 2x2 quantization so the cliff rock layers merge into large horizontal /fill strips!
for z in range(590, 604):
    qz = (z // 2) * 2
    for x in range(20, 93):
        qx = (x // 2) * 2
        dx_c = (qx - 56.0) / 36.0
        dz_c = (qz - 597.0) / 7.0
        env = max(0.0, 1.0 - dx_c ** 2) * max(0.0, 1.0 - dz_c ** 2)
        if env <= 0.05:
            continue
        h = int(round(18.0 * env))
        if h < 1:
            continue
        is_wf = (x in (38, 39, 40, 55, 56, 57, 72, 73, 74)) and (z <= 598)
        if is_wf and h >= 3:
            h = max(2, h - 2)
        top_y = G + h
        for y in range(G, top_y):
            mat = "minecraft:mossy_cobblestone" if (y % 4 == 0) else ("minecraft:stone" if (y % 2 == 0) else "minecraft:andesite")
            put1(x, y, z, mat)
        if is_wf:
            put1(x, top_y, z, "minecraft:water")
            if z <= 593:
                for wy in range(G + 1, top_y + 1):
                    put1(x, wy, z, "minecraft:water")
        else:
            put1(x, top_y, z, "minecraft:moss_block" if (z // 2) % 2 == 0 else "minecraft:grass_block[snowy=false]")

# ===========================================================================
# PHASE 2: GRAND ARCHITECTURE, BRIDGES, SHIPS, GIANT TREES & REEFS
# ===========================================================================
p2 = {}
def put2(x, y, z, s):
    p2[(int(x), int(y), int(z))] = s

def get_any(x, y, z):
    pos = (int(x), int(y), int(z))
    return p2.get(pos, p1.get(pos))

# ---------------------------------------------------------------------------
# 1. NORTH HARBOUR ENTRANCE PLAZA, OVERWATER PROMENADE & TWIN LIGHTHOUSES
#    Starts right at player position [84, 138, 357] (Z = 350..362, X = 52..92)
# ---------------------------------------------------------------------------
# Entrance plaza at X = 78..90, Z = 350..356
for z in range(350, 357):
    for x in range(78, 91):
        if x in (78, 90) or z == 350:
            put2(x, G, z, "minecraft:polished_deepslate")
        else:
            put2(x, G, z, "minecraft:chiseled_stone_bricks" if (x == 84 or z == 353) else "minecraft:stone_bricks")

# Twin Harbour Lighthouse Towers at (76, 354) and (92, 354)
for lx in (76, 92):
    lz = 354
    for dx in range(-1, 2):
        for dz in range(-1, 2):
            put2(lx + dx, G, lz + dz, "minecraft:polished_deepslate")
            put2(lx + dx, G + 1, lz + dz, "minecraft:stone_bricks")
            for y in range(G + 2, G + 9):
                if abs(dx) == 1 and abs(dz) == 1:
                    put2(lx + dx, y, lz + dz, "minecraft:stripped_dark_oak_log[axis=y]")
                elif abs(dx) == 1 or abs(dz) == 1:
                    put2(lx + dx, y, lz + dz, "minecraft:stone_bricks" if y < G + 7 else "minecraft:dark_oak_fence")
            # Beacon lantern room at G+7..G+8
            if dx == 0 and dz == 0:
                put2(lx, G + 7, lz, "minecraft:sea_lantern")
                put2(lx, G + 8, lz, "minecraft:ochre_froglight")
    # Lighthouse roof at G+9..G+11
    for dx in range(-2, 3):
        for dz in range(-2, 3):
            m = max(abs(dx), abs(dz))
            if m == 2:
                put2(lx + dx, G + 9, lz + dz, "minecraft:dark_oak_slab[type=bottom]")
            elif m == 1:
                put2(lx + dx, G + 9, lz + dz, "minecraft:dark_oak_planks")
                put2(lx + dx, G + 10, lz + dz, "minecraft:dark_oak_slab[type=bottom]")
            else:
                put2(lx, G + 10, lz, "minecraft:dark_oak_planks")
                put2(lx, G + 11, lz, "minecraft:polished_deepslate_wall")
                put2(lx, G + 12, lz, "minecraft:lantern[hanging=false]")

# Overwater Harbour Promenade connecting Player Pier (X = 88, Z = 357..361) to Grand Axial Bridgehead (X = 52, Z = 357..361)
for x in range(52, 91):
    for z in range(357, 362):
        if z in (357, 361):
            put2(x, G + 1, z, "minecraft:stone_brick_slab[type=bottom]")
            if x % 6 == 0:
                for py in range(133, G + 2):
                    put2(x, py, z, "minecraft:mossy_stone_bricks" if py <= G else "minecraft:stone_bricks")
                put2(x, G + 2, z, "minecraft:stone_brick_wall")
                put2(x, G + 3, z, "minecraft:dark_oak_fence")
                put2(x, G + 4, z, "minecraft:lantern[hanging=false]")
            elif not (53 <= x <= 59 and z == 361) and not (81 <= x <= 87 and z == 357):
                put2(x, G + 2, z, "minecraft:spruce_fence")
        else:
            put2(x, G + 1, z, "minecraft:spruce_planks" if z != 359 else "minecraft:dark_oak_planks")

# ---------------------------------------------------------------------------
# 2. MONUMENTAL TRIPLE-ARCHED GRAND VIADUCT BRIDGE (X = 52..60, Z = 362..430)
#    Spans 69 blocks across the northern lake straight toward the Central Palace!
# ---------------------------------------------------------------------------
for z in range(362, 431):
    # 3 graceful arches across z = 362..430 (each arch span = 23 blocks)
    local_u = ((z - 362) % 23) / 22.0
    arch_lift = math.sin(local_u * math.pi)  # 0 at piers, 1 at arch crown
    half_steps = int(round(arch_lift * 6.0))  # up to +3 blocks above G+1 (y = 138..141)
    by = (G + 1) + (half_steps // 2)
    slab_type = "top" if (half_steps % 2 == 1) else "bottom"

    # 7-block-wide bridge deck (x = 53..59) + 2 stone parapets (x = 52, 60)
    for x in range(53, 60):
        mat = "minecraft:dark_oak_slab" if x in (55, 56, 57) else "minecraft:spruce_slab"
        put2(x, by, z, f"{mat}[type={slab_type}]")
        if slab_type == "top":
            put2(x, by - 1, z, "minecraft:spruce_slab[type=top]")

    for px in (52, 60):
        put2(px, by, z, "minecraft:stone_bricks" if slab_type == "top" else "minecraft:stone_brick_slab[type=bottom]")
        if (z - 362) % 23 in (0, 22):
            # Massive stone bridge pier foundations going down to the lakebed
            for py in range(130, by + 1):
                put2(px, py, z, "minecraft:mossy_stone_bricks" if py <= G else "minecraft:stone_bricks")
                put2(px + (1 if px == 52 else -1), py, z, "minecraft:mossy_stone_bricks" if py <= G else "minecraft:stone_bricks")
            put2(px, by + 1, z, "minecraft:chiseled_stone_bricks")
            put2(px, by + 2, z, "minecraft:stone_brick_wall")
            put2(px, by + 3, z, "minecraft:dark_oak_fence")
            put2(px, by + 4, z, "minecraft:lantern[hanging=false]")
        elif z % 6 == 0:
            put2(px, by + 1, z, "minecraft:stone_brick_wall")
            put2(px, by + 2, z, "minecraft:lantern[hanging=false]")
        else:
            put2(px, by + 1, z, "minecraft:spruce_fence")

# ---------------------------------------------------------------------------
# 3. FOUR CARDINAL AVENUE STAIRWAYS ON THE 100x100 CENTRAL ISLAND
#    Connecting shore (Y=139) -> middle terrace (Y=141) -> upper Palace Plaza (Y=144)
# ---------------------------------------------------------------------------
# North Avenue & Stairs (X = 53..59, Z = 431..454)
for z in range(431, 455):
    ty = island_top_y.get((CX, z), G + 2)
    for x in range(CX - 3, CX + 4):
        if x in (CX - 3, CX + 3):
            put2(x, ty, z, "minecraft:polished_deepslate")
            if z % 5 == 0:
                put2(x, ty + 1, z, "minecraft:stone_brick_wall")
                put2(x, ty + 2, z, "minecraft:lantern[hanging=false]")
        else:
            put2(x, ty, z, "minecraft:chiseled_stone_bricks" if x == CX else "minecraft:stone_bricks")
        # Place stairs where terrace steps up
        ty_next = island_top_y.get((CX, z + 1), ty)
        if ty_next > ty and x not in (CX - 3, CX + 3):
            for sy in range(ty + 1, ty_next + 1):
                put2(x, sy, z, "minecraft:stone_brick_stairs[facing=south,half=bottom]")

# South Avenue & Stairs (X = 53..59, Z = 498..522)
for z in range(498, 523):
    ty = island_top_y.get((CX, z), G + 2)
    for x in range(CX - 3, CX + 4):
        if x in (CX - 3, CX + 3):
            put2(x, ty, z, "minecraft:polished_deepslate")
            if z % 5 == 0:
                put2(x, ty + 1, z, "minecraft:stone_brick_wall")
                put2(x, ty + 2, z, "minecraft:lantern[hanging=false]")
        else:
            put2(x, ty, z, "minecraft:chiseled_stone_bricks" if x == CX else "minecraft:stone_bricks")
        ty_prev = island_top_y.get((CX, z - 1), ty)
        if ty_prev > ty and x not in (CX - 3, CX + 3):
            for sy in range(ty + 1, ty_prev + 1):
                put2(x, sy, z, "minecraft:stone_brick_stairs[facing=north,half=bottom]")

# East Avenue & Stairs (X = 78..102, Z = 473..479)
for x in range(78, 103):
    ty = island_top_y.get((x, CZ), G + 2)
    for z in range(CZ - 3, CZ + 4):
        if z in (CZ - 3, CZ + 3):
            put2(x, ty, z, "minecraft:polished_deepslate")
            if x % 5 == 0:
                put2(x, ty + 1, z, "minecraft:stone_brick_wall")
                put2(x, ty + 2, z, "minecraft:lantern[hanging=false]")
        else:
            put2(x, ty, z, "minecraft:chiseled_stone_bricks" if z == CZ else "minecraft:stone_bricks")
        ty_prev = island_top_y.get((x - 1, CZ), ty)
        if ty_prev > ty and z not in (CZ - 3, CZ + 3):
            for sy in range(ty + 1, ty_prev + 1):
                put2(x, sy, z, "minecraft:stone_brick_stairs[facing=west,half=bottom]")

# West Avenue & Stairs (X = 10..34, Z = 473..479)
for x in range(10, 35):
    ty = island_top_y.get((x, CZ), G + 2)
    for z in range(CZ - 3, CZ + 4):
        if z in (CZ - 3, CZ + 3):
            put2(x, ty, z, "minecraft:polished_deepslate")
            if x % 5 == 0:
                put2(x, ty + 1, z, "minecraft:stone_brick_wall")
                put2(x, ty + 2, z, "minecraft:lantern[hanging=false]")
        else:
            put2(x, ty, z, "minecraft:chiseled_stone_bricks" if z == CZ else "minecraft:stone_bricks")
        ty_next = island_top_y.get((x + 1, CZ), ty)
        if ty_next > ty and z not in (CZ - 3, CZ + 3):
            for sy in range(ty + 1, ty_next + 1):
                put2(x, sy, z, "minecraft:stone_brick_stairs[facing=east,half=bottom]")

# ---------------------------------------------------------------------------
# 4. GRAND THREE-TIERED CENTRAL ISLAND PALACE PAGODA (Center: X=56, Z=476, Y=144..175)
#    23x23 Footprint, 31 Blocks Tall!
# ---------------------------------------------------------------------------
PY = G + 7  # 144 (Upper Acropolis Plaza level)

# Raised Palace Plinth at Y = PY + 1 (145), radius 9 (19x19)
for x in range(CX - 9, CX + 10):
    for z in range(CZ - 9, CZ + 10):
        adx, adz = abs(x - CX), abs(z - CZ)
        if adx == 9 or adz == 9:
            if adx <= 2:
                put2(x, PY + 1, z, "minecraft:polished_deepslate_stairs[facing=south,half=bottom]" if z < CZ else "minecraft:polished_deepslate_stairs[facing=north,half=bottom]")
            elif adz <= 2:
                put2(x, PY + 1, z, "minecraft:polished_deepslate_stairs[facing=east,half=bottom]" if x < CX else "minecraft:polished_deepslate_stairs[facing=west,half=bottom]")
            else:
                put2(x, PY + 1, z, "minecraft:polished_deepslate")
        else:
            put2(x, PY + 1, z, "minecraft:chiseled_stone_bricks" if (adx + adz) % 2 == 0 else "minecraft:stone_bricks")

# Interior 7x7 Crystal Reflection Pool & Glowing Amethyst Obelisk (R <= 3)
for dx in range(-3, 4):
    for dz in range(-3, 4):
        adx, adz = abs(dx), abs(dz)
        if max(adx, adz) == 3:
            put2(CX + dx, PY + 1, CZ + dz, "minecraft:polished_deepslate")
            put2(CX + dx, PY + 2, CZ + dz, "minecraft:polished_deepslate_slab[type=bottom]")
        elif max(adx, adz) in (1, 2):
            put2(CX + dx, PY, CZ + dz, "minecraft:sea_lantern")
            put2(CX + dx, PY + 1, CZ + dz, "minecraft:water")
# Central Glowing Crystal Obelisk
for y in range(PY + 1, PY + 6):
    put2(CX, y, CZ, "minecraft:chiseled_stone_bricks" if y == PY + 1 else "minecraft:ochre_froglight")
put2(CX, PY + 6, CZ, "minecraft:amethyst_cluster[facing=up,waterlogged=false]")

# Tier 1 Pillars (Y = PY+2..PY+7) on the 17x17 perimeter (radius 8) & 11x11 inner ring (radius 5)
t1_pillars = [
    (-8, -8), (-4, -8), (4, -8), (8, -8),
    (-8, -4), (8, -4),
    (-8, 4),  (8, 4),
    (-8, 8),  (-4, 8),  (4, 8),  (8, 8),
    (-5, -5), (5, -5), (-5, 5), (5, 5),
]
for dx, dz in t1_pillars:
    put2(CX + dx, PY + 2, CZ + dz, "minecraft:chiseled_stone_bricks")
    for y in range(PY + 3, PY + 8):
        put2(CX + dx, y, CZ + dz, "minecraft:stripped_dark_oak_log[axis=y]")

# Tier 1 Ornate Screen Walls & Balustrades along radius 8 (leaving 7-block cardinal portals open at -3..3)
for s in (-1, 1):
    for d in (-7, -6, -5, 5, 6, 7):
        put2(CX + d, PY + 2, CZ + 8 * s, "minecraft:polished_deepslate_wall")
        put2(CX + 8 * s, PY + 2, CZ + d, "minecraft:polished_deepslate_wall")
        put2(CX + d, PY + 3, CZ + 8 * s, "minecraft:dark_oak_fence")
        put2(CX + 8 * s, PY + 3, CZ + d, "minecraft:dark_oak_fence")
        put2(CX + d, PY + 7, CZ + 8 * s, "minecraft:dark_oak_fence")
        put2(CX + 8 * s, PY + 7, CZ + d, "minecraft:dark_oak_fence")

# Tier 1 Ring Beam at Y = PY + 8 (152) & Hanging Archway Lanterns
for d in range(-8, 9):
    put2(CX + d, PY + 8, CZ - 8, "minecraft:dark_oak_log[axis=x]")
    put2(CX + d, PY + 8, CZ + 8, "minecraft:dark_oak_log[axis=x]")
    put2(CX - 8, PY + 8, CZ + d, "minecraft:dark_oak_log[axis=z]")
    put2(CX + 8, PY + 8, CZ + d, "minecraft:dark_oak_log[axis=z]")
for dx, dz in ((0, -8), (0, 8), (-8, 0), (8, 0), (-4, -4), (4, -4), (-4, 4), (4, 4)):
    if abs(dx) == 4:
        put2(CX + dx, PY + 8, CZ + dz, "minecraft:dark_oak_planks")
    put2(CX + dx, PY + 7, CZ + dz, "minecraft:lantern[hanging=true]")

# Helper function to build a sweeping Pagoda Roof tier with upturned oriental eaves
def build_pagoda_roof(y_base, r_outer, r_inner):
    for x in range(CX - r_outer, CX + r_outer + 1):
        for z in range(CZ - r_outer, CZ + r_outer + 1):
            adx, adz = abs(x - CX), abs(z - CZ)
            m = max(adx, adz)
            if m < r_inner:
                continue
            step = r_outer - m  # 0 at outer rim, increases inward
            ry = y_base + (step // 2)
            is_top = (step % 2 == 1)
            if m == r_outer:
                # Upturned pagoda corner horns
                if adx >= r_outer - 1 and adz >= r_outer - 1:
                    put2(x, y_base, z, "minecraft:dark_oak_slab[type=top]")
                    if adx == r_outer and adz == r_outer:
                        put2(x, y_base + 1, z, "minecraft:dark_oak_slab[type=bottom]")
                        put2(x, y_base - 1, z, "minecraft:lantern[hanging=true]")
                else:
                    put2(x, y_base, z, "minecraft:dark_oak_slab[type=bottom]")
            else:
                mat = "minecraft:spruce_planks" if (m % 2 == 1) else "minecraft:dark_oak_planks"
                put2(x, ry, z, mat)
                if not is_top:
                    put2(x, ry + 1, z, "minecraft:dark_oak_slab[type=bottom]")

# Tier 1 Sweeping Pagoda Roof (Y = PY + 9..PY + 11, radius 11 down to 6)
build_pagoda_roof(PY + 9, 11, 6)

# Tier 2 Clerestory Gallery (Y = PY + 11..PY + 15, radius 6)
for x in range(CX - 6, CX + 7):
    for z in range(CZ - 6, CZ + 7):
        adx, adz = abs(x - CX), abs(z - CZ)
        m = max(adx, adz)
        if m == 6:
            if adx in (6, 2) and adz in (6, 2):
                for y in range(PY + 11, PY + 16):
                    put2(x, y, z, "minecraft:stripped_dark_oak_log[axis=y]")
            else:
                put2(x, PY + 11, z, "minecraft:chiseled_stone_bricks")
                put2(x, PY + 12, z, "minecraft:dark_oak_fence")
                put2(x, PY + 13, z, "minecraft:dark_oak_fence")
                put2(x, PY + 14, z, "minecraft:chiseled_stone_bricks")
                put2(x, PY + 15, z, "minecraft:dark_oak_log[axis=x]" if adz == 6 else "minecraft:dark_oak_log[axis=z]")
        elif m == 5 and (adx % 2 == 0 or adz % 2 == 0):
            put2(x, PY + 12, z, "minecraft:ochre_froglight")
            put2(x, PY + 13, z, "minecraft:ochre_froglight")

# Tier 2 Sweeping Pagoda Roof (Y = PY + 16..PY + 18, radius 8 down to 3)
build_pagoda_roof(PY + 16, 8, 3)

# Tier 3 Lantern Sanctum (Y = PY + 18..PY + 21, radius 3)
for x in range(CX - 3, CX + 4):
    for z in range(CZ - 3, CZ + 4):
        adx, adz = abs(x - CX), abs(z - CZ)
        m = max(adx, adz)
        if m == 3:
            if adx == 3 and adz == 3:
                for y in range(PY + 18, PY + 22):
                    put2(x, y, z, "minecraft:stripped_dark_oak_log[axis=y]")
            else:
                put2(x, PY + 18, z, "minecraft:chiseled_stone_bricks")
                put2(x, PY + 19, z, "minecraft:dark_oak_fence")
                put2(x, PY + 20, z, "minecraft:dark_oak_fence")
                put2(x, PY + 21, z, "minecraft:dark_oak_log[axis=x]" if adz == 3 else "minecraft:dark_oak_log[axis=z]")
        elif m == 2:
            put2(x, PY + 19, z, "minecraft:sea_lantern")
            put2(x, PY + 20, z, "minecraft:ochre_froglight")

# Tier 3 Crown Pagoda Roof (Y = PY + 22..PY + 25, radius 5 down to 0)
build_pagoda_roof(PY + 22, 5, 1)
put2(CX, PY + 24, CZ, "minecraft:dark_oak_planks")
put2(CX, PY + 25, CZ, "minecraft:chiseled_stone_bricks")

# Sky-Piercing Spire (Y = PY + 26..PY + 31 = 170..175)
for y in range(PY + 26, PY + 29):
    put2(CX, y, CZ, "minecraft:polished_deepslate_wall")
put2(CX, PY + 29, CZ, "minecraft:ochre_froglight")
put2(CX, PY + 30, CZ, "minecraft:end_rod[facing=up]")
put2(CX, PY + 31, CZ, "minecraft:lantern[hanging=false]")

# ---------------------------------------------------------------------------
# 5. FOUR CORNER WATCHTOWER GAZEBOS ON THE UPPER ACROPOLIS PLAZA
# ---------------------------------------------------------------------------
for sx in (-1, 1):
    for sz in (-1, 1):
        gx, gz = CX + 15 * sx, CZ + 15 * sz
        for dx in range(-2, 3):
            for dz in range(-2, 3):
                put2(gx + dx, PY + 1, gz + dz, "minecraft:polished_deepslate" if max(abs(dx), abs(dz)) == 2 else "minecraft:stone_bricks")
                if abs(dx) == 2 and abs(dz) == 2:
                    for y in range(PY + 2, PY + 6):
                        put2(gx + dx, y, gz + dz, "minecraft:stripped_dark_oak_log[axis=y]")
        for dx in range(-3, 4):
            for dz in range(-3, 4):
                m = max(abs(dx), abs(dz))
                if m == 3:
                    put2(gx + dx, PY + 6, gz + dz, "minecraft:dark_oak_slab[type=top]" if (abs(dx) == 3 and abs(dz) == 3) else "minecraft:dark_oak_slab[type=bottom]")
                    if abs(dx) == 3 and abs(dz) == 3:
                        put2(gx + dx, PY + 5, gz + dz, "minecraft:lantern[hanging=true]")
                elif m == 2:
                    put2(gx + dx, PY + 6, gz + dz, "minecraft:spruce_planks")
                    put2(gx + dx, PY + 7, gz + dz, "minecraft:dark_oak_slab[type=bottom]")
                elif m == 1:
                    put2(gx + dx, PY + 7, gz + dz, "minecraft:dark_oak_planks")
                elif m == 0:
                    put2(gx, PY + 5, gz, "minecraft:lantern[hanging=true]")
                    put2(gx, PY + 7, gz, "minecraft:chiseled_stone_bricks")
                    put2(gx, PY + 8, gz, "minecraft:polished_deepslate_wall")
                    put2(gx, PY + 9, gz, "minecraft:lantern[hanging=false]")

# ---------------------------------------------------------------------------
# 6. FIVE GIANT WEEPING SAKURA (CHERRY BLOSSOM) TREES ON THE ISLAND
# ---------------------------------------------------------------------------
sakura_centers = [
    (26, 456),
    (22, 490),
    (40, 512),
    (86, 454),
    (82, 506),
]
for tx, tz in sakura_centers:
    ty = island_top_y.get((tx, tz), G + 4)
    # Roots
    for dx, dz in ((-2, 0), (-1, 0), (1, 0), (2, 0), (0, -1), (0, 1), (0, -2), (-1, -1), (1, 1)):
        ry = island_top_y.get((tx + dx, tz + dz), ty)
        put2(tx + dx, ry, tz + dz, "minecraft:cherry_wood")
        if abs(dx) + abs(dz) == 1:
            put2(tx + dx, ry + 1, tz + dz, "minecraft:cherry_wood")
    # Thick 2x2 / sculpted trunk rising 10 blocks
    for dy in range(1, 10):
        ox = -1 if (tx < CX and dy >= 5) else (1 if (tx > CX and dy >= 5) else 0)
        for dx, dz in ((0, 0), (1, 0) if dy < 6 else (0, 0), (0, 1) if dy < 4 else (0, 0)):
            put2(tx + ox + dx, ty + dy, tz + dz, "minecraft:cherry_wood")
    top_x = tx + (-1 if tx < CX else 1)
    top_y = ty + 9
    # 5 radiating branches with large blossom clouds (2-row Z quantized for fast /fill merging)
    b_offsets = [(-5, 2, -4), (-5, 1, 4), (5, 2, -4), (5, 1, 4), (0, 4, 0)]
    for bdx, bdy, bdz in b_offsets:
        bx, by, bz = top_x + bdx, top_y + bdy, tz + bdz
        steps = max(abs(bdx), abs(bdy), abs(bdz), 1)
        for i in range(1, steps + 1):
            u = i / float(steps)
            put2(round(top_x + bdx * u), round(top_y + bdy * u), round(tz + bdz * u), "minecraft:cherry_wood")
        # Glowing froglight and spore blossom right under the branch heart
        put2(bx, by - 1, bz, "minecraft:pearlescent_froglight")
        put2(bx, by - 2, bz, "minecraft:spore_blossom")
        # Solid canopy ellipsoid above (by..by+2) with 2-row Z quantization -> merges into 2D boxes!
        for ly in range(by, by + 3):
            for lz in range(bz - 4, bz + 5):
                qlz = ((lz - bz) // 2) * 2
                for lx in range(bx - 4, bx + 5):
                    d = ((lx - bx) / 4.3) ** 2 + ((ly - by) / 2.2) ** 2 + (qlz / 4.3) ** 2
                    if d <= 1.0:
                        put2(lx, ly, lz, "minecraft:cherry_leaves[persistent=true]")
    # Lush strips of pink petals underneath the sakura tree
    for pz in range(tz - 5, tz + 6, 2):
        for px in range(tx - 4, tx + 5):
            pty = island_top_y.get((px, pz))
            if pty and get_any(px, pty + 1, pz) is None and get_any(px, pty, pz) in ("minecraft:grass_block[snowy=false]", "minecraft:moss_block"):
                put2(px, pty + 1, pz, "minecraft:pink_petals[facing=north,flower_amount=4]")

# ---------------------------------------------------------------------------
# 7. EAST ISLAND HARBOUR COVE: TIMBER BOATHOUSE, PIER & CAMPFIRE CAMP
# ---------------------------------------------------------------------------
# Covered Timber Boathouse at X = 94..102, Z = 464..470 (base at Y = G+1 = 138)
BHY = G + 1
for x in range(94, 103):
    for z in range(464, 471):
        put2(x, BHY, z, "minecraft:spruce_planks")
        if x in (94, 98, 102) and z in (464, 470):
            for y in range(134, BHY + 5):
                put2(x, y, z, "minecraft:dark_oak_log[axis=y]")
# Pitched Boathouse Roof (Y = BHY + 5..BHY + 8)
for k in range(0, 5):
    for x in range(93, 104):
        if k < 4:
            put2(x, BHY + 5 + (k // 2), 463 + k, "minecraft:spruce_slab[type=bottom]" if k % 2 == 0 else "minecraft:spruce_planks")
            put2(x, BHY + 5 + (k // 2), 471 - k, "minecraft:spruce_slab[type=bottom]" if k % 2 == 0 else "minecraft:spruce_planks")
        else:
            put2(x, BHY + 7, 467, "minecraft:dark_oak_slab[type=bottom]")
put2(102, BHY + 4, 467, "minecraft:lantern[hanging=true]")
put2(95, BHY + 1, 465, "minecraft:barrel[facing=up,open=false]")
put2(95, BHY + 1, 469, "minecraft:crafting_table")

# East Island Fishing Pier extending into the lake (X = 103..115, Z = 474..478)
for x in range(103, 116):
    for z in range(474, 479):
        put2(x, G + 1, z, "minecraft:spruce_slab[type=bottom]" if z in (474, 478) else "minecraft:spruce_planks")
    if x in (104, 109, 115):
        for pz in (474, 478):
            for y in range(133, G + 3):
                put2(x, y, pz, "minecraft:dark_oak_log[axis=y]")
            put2(x, G + 3, pz, "minecraft:lantern[hanging=false]")

# Campfire Circle at (X = 95, Z = 483)
CFY = island_top_y.get((95, 483), G + 1)
put2(95, CFY, 483, "minecraft:cobblestone")
put2(95, CFY + 1, 483, "minecraft:campfire[lit=true,signal_fire=false,waterlogged=false,facing=east]")
for d in (-1, 0, 1):
    put2(95 + d, island_top_y.get((95 + d, 481), CFY) + 1, 481, "minecraft:spruce_log[axis=x]")
    put2(95 + d, island_top_y.get((95 + d, 485), CFY) + 1, 485, "minecraft:spruce_log[axis=x]")

# ---------------------------------------------------------------------------
# 8. THREE MAJESTIC SAILING SHIPS ON THE 16x16 CHUNK MEGA-LAKE
# ---------------------------------------------------------------------------
def build_sailing_ship(sx, sz, sail_color):
    # 19-block-long wooden sailing ship oriented North-South (along Z)
    for dz in range(-8, 9):
        hw = 3 if abs(dz) <= 4 else (2 if abs(dz) <= 6 else (1 if abs(dz) == 7 else 0))
        for dx in range(-hw, hw + 1):
            put2(sx + dx, G, sz + dz, "minecraft:dark_oak_planks")
            if abs(dz) >= 7 or abs(dx) == hw:
                put2(sx + dx, G + 1, sz + dz, "minecraft:dark_oak_planks")
                if abs(dz) >= 5 or abs(dx) == hw:
                    put2(sx + dx, G + 2, sz + dz, "minecraft:dark_oak_slab[type=bottom]" if abs(dz) < 7 else "minecraft:dark_oak_planks")
            else:
                put2(sx + dx, G + 1, sz + dz, "minecraft:spruce_planks")
    # Bow & stern sprits
    for d in (-9, -10, 9):
        put2(sx, G + 2, sz + d, "minecraft:dark_oak_slab[type=top]")
    put2(sx, G + 3, sz - 10, "minecraft:lantern[hanging=false]")
    put2(sx, G + 3, sz + 9, "minecraft:lantern[hanging=false]")
    # Twin Masts (at dz = -3 and dz = +3)
    for mz in (sz - 3, sz + 3):
        for y in range(G + 2, G + 13):
            put2(sx, y, mz, "minecraft:stripped_spruce_log[axis=y]")
        put2(sx, G + 13, mz, "minecraft:lantern[hanging=false]")
        # Yardarms
        for dx in range(-4, 5):
            put2(sx + dx, G + 4, mz, "minecraft:stripped_spruce_log[axis=x]")
            put2(sx + dx, G + 10, mz, "minecraft:stripped_spruce_log[axis=x]")
        # Billowing Sails (Y = G+5..G+9)
        for sy in range(G + 5, G + 10):
            bulge = -1 if sy in (G + 6, G + 7, G + 8) else 0
            for dx in range(-4, 5):
                mat = sail_color if (abs(dx) % 2 == 1) else "minecraft:white_wool"
                put2(sx + dx, sy, mz + bulge, mat)

build_sailing_ship(98, 376, "minecraft:red_wool")       # North Harbour Clipper
build_sailing_ship(138, 476, "minecraft:red_wool")      # East Channel Galleon
build_sailing_ship(-28, 476, "minecraft:blue_wool")     # West Bay Explorer Schooner

# ---------------------------------------------------------------------------
# 9. 36 GLOWING UNDERWATER CORAL REEFS, KELP TOWERS & 12 COASTAL WILLOWS
# ---------------------------------------------------------------------------
corals = [
    "minecraft:horn_coral_block",
    "minecraft:tube_coral_block",
    "minecraft:brain_coral_block",
    "minecraft:bubble_coral_block",
    "minecraft:fire_coral_block",
]
lights = [
    "minecraft:sea_lantern",
    "minecraft:ochre_froglight",
    "minecraft:verdant_froglight",
]

for i in range(36):
    ang = i * (2 * math.pi / 36.0) + 0.1
    rl = lake_radius(ang)
    ri = island_radius(ang)
    # Alternate between inner trench ring and outer trench ring
    frac = 0.38 if (i % 2 == 0) else 0.65
    rm = ri + frac * (rl - ri)
    rx = int(round(CX + rm * math.cos(ang)))
    rz = int(round(CZ + rm * math.sin(ang)))
    if (50 <= rx <= 62 and rz <= 432):
        continue
    fy = lake_floor_y.get((rx, rz))
    if fy and fy <= G - 4:
        coral = corals[i % len(corals)]
        light = lights[i % len(lights)]
        # 3x3 coral & glowing sea-lantern mound on the lakebed
        for dx in range(-1, 2):
            for dz in range(-1, 2):
                if dx == 0 and dz == 0:
                    put2(rx, fy + 1, rz, light)
                    put2(rx, fy + 2, rz, "minecraft:sea_pickle[pickles=4,waterlogged=true]")
                else:
                    put2(rx + dx, fy + 1, rz + dz, coral)
        # Tall kelp stalks rising beside the reef
        for dx, dz in ((-2, 0), (2, 0), (0, -2), (0, 2)):
            kfy = lake_floor_y.get((rx + dx, rz + dz))
            if kfy and kfy <= G - 4:
                for ky in range(kfy + 1, G - 1):
                    put2(rx + dx, ky, rz + dz, "minecraft:kelp_plant")
                put2(rx + dx, G - 1, rz + dz, "minecraft:kelp[age=22]")

# 12 Coastal Weeping Willow Trees & 24 Lantern Posts around the 256x256 Outer Rim
for i in range(24):
    ang = i * (2 * math.pi / 24.0) + 0.12
    rl = lake_radius(ang) + 2.5
    wx = int(round(CX + rl * math.cos(ang)))
    wz = int(round(CZ + rl * math.sin(ang)))
    if (wx >= 122 and wz <= 385) or (16 <= wx <= 96 and wz >= 586) or (48 <= wx <= 94 and wz <= 364):
        continue
    if i % 2 == 0:
        # Weeping willow tree
        for y in range(G + 1, G + 8):
            put2(wx, y, wz, "minecraft:oak_log[axis=y]")
        for dx in range(-3, 4):
            for dz in range(-3, 4):
                for dy in range(6, 10):
                    if ((dx / 3.5) ** 2 + ((dy - 7.5) / 2.0) ** 2 + (dz / 3.5) ** 2) <= 1.0:
                        if get_any(wx + dx, G + dy, wz + dz) is None:
                            put2(wx + dx, G + dy, wz + dz, "minecraft:oak_leaves[persistent=true]")
                if 2.2 <= math.hypot(dx, dz) <= 3.3 and (dx + dz) % 2 == 0:
                    for vy in range(G + 3, G + 6):
                        if get_any(wx + dx, vy, wz + dz) is None:
                            put2(wx + dx, vy, wz + dz, "minecraft:oak_leaves[persistent=true]")
    else:
        # Coastal lantern pillar
        put2(wx, G, wz, "minecraft:mossy_stone_bricks")
        put2(wx, G + 1, wz, "minecraft:mossy_stone_brick_wall")
        put2(wx, G + 2, wz, "minecraft:spruce_fence")
        put2(wx, G + 3, wz, "minecraft:spruce_fence")
        put2(wx, G + 4, wz, "minecraft:lantern[hanging=false]")

# ===========================================================================
# EXPORT PHASE 1 (Z-STRIPED FOR 3D MERGING) & PHASE 2 JSON FILES
# ===========================================================================
# Sort Phase 1 into 64-row Z-stripes so each 90,000-block batch sent by send_blocks.py
# contains ALL Y layers for its Z-stripe!
p1_items = sorted(p1.items(), key=lambda kv: ((kv[0][2] - 348) // 64, kv[0][1], kv[0][2], kv[0][0]))
p1_list = [{"pos": [x, y, z], "state": s} for (x, y, z), s in p1_items]

p2_items = sorted(p2.items(), key=lambda kv: (kv[0][1], kv[0][2], kv[0][0]))
p2_list = [{"pos": [x, y, z], "state": s} for (x, y, z), s in p2_items]

with open(r"c:\Users\remix\Desktop\project\mcp-builder\mega_lake_phase1.json", "w", encoding="utf-8") as f:
    json.dump(p1_list, f)

with open(r"c:\Users\remix\Desktop\project\mcp-builder\mega_lake_phase2.json", "w", encoding="utf-8") as f:
    json.dump(p2_list, f)

c1 = count_merged_boxes(p1)
c2 = count_merged_boxes(p2)
all_pts = list(p1.keys()) + list(p2.keys())
xs = [p[0] for p in all_pts]
ys = [p[1] for p in all_pts]
zs = [p[2] for p in all_pts]

print(f"Phase 1: {len(p1_list):6d} blocks -> {c1:4d} commands (~{c1/40.0:.1f}s)")
print(f"Phase 2: {len(p2_list):6d} blocks -> {c2:4d} commands (~{c2/40.0:.1f}s)")
print(f"TOTAL  : {len(p1_list)+len(p2_list):6d} blocks -> {c1+c2:4d} commands (~{(c1+c2)/40.0:.1f}s)")
print(f"BBox   : X {min(xs)}..{max(xs)} ({max(xs)-min(xs)+1} blocks = {(max(xs)-min(xs)+1)/16.0:.1f} chunks), "
      f"Y {min(ys)}..{max(ys)}, "
      f"Z {min(zs)}..{max(zs)} ({max(zs)-min(zs)+1} blocks = {(max(zs)-min(zs)+1)/16.0:.1f} chunks)")
