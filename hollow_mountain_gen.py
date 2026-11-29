#!/usr/bin/env python3
"""
Generator for the 18x18 Chunk (288x288 Block) Lush Grass-Covered Hollow Ring Mountain
with a MASSIVE ~156x156 Block (~10x10 Chunk) Warm Sunlit Caldera Sanctuary inside!
Centered at (CX, CZ) = (442, 22), directly east (+X) of player at (290, 138, 22).
Ground level G = 137 (grass_block). Peak height up to Y ~ 232 (+95 blocks above plain).
"""
import json
import math
import random

random.seed(20261120)

CX, CZ = 442, 22
G = 137

# Search envelope (301 x 301 max -> actual mountain spans ~288 x 288 blocks = 18 x 18 chunks!)
X_MIN, X_MAX = CX - 150, CX + 150  # 292 .. 592
Z_MIN, Z_MAX = CZ - 150, CZ + 150  # -128 .. 172


def smoothstep(edge0, edge1, x):
    if edge1 == edge0:
        return 0.0
    t = max(0.0, min(1.0, (x - edge0) / (edge1 - edge0)))
    return t * t * (3.0 - 2.0 * t)


def angle_diff(a, b):
    d = a - b
    while d > math.pi:
        d -= 2.0 * math.pi
    while d < -math.pi:
        d += 2.0 * math.pi
    return d


def outer_radius(theta):
    # Massive organic green mountain massif: radius ~136..149 => diameter ~284..294 blocks (~18x18 chunks!)
    return (
        143.0
        + 5.5 * math.sin(2 * theta + 0.5)
        + 4.5 * math.cos(3 * theta - 0.8)
        + 3.2 * math.sin(5 * theta + 1.1)
        + 1.8 * math.cos(7 * theta - 0.3)
    )


def inner_radius(theta):
    # HUGE open hollow caldera sanctuary: radius ~74..83 => diameter ~156..162 blocks (~10x10 chunks wide!)
    return (
        78.5
        + 3.8 * math.cos(2 * theta - 0.4)
        + 2.8 * math.sin(3 * theta + 0.7)
        + 1.8 * math.cos(4 * theta + 0.2)
    )


def ridge_radius(theta):
    # Peak crest around ~106..112 blocks (steep dramatic lush green inner walls, sweeping grassy outer slopes)
    return (
        107.0
        + 4.5 * math.sin(2 * theta + 0.9)
        + 3.2 * math.cos(3 * theta - 0.5)
    )


def peak_height(theta):
    # Rolling majestic emerald-green peaks (68..95 blocks tall above plain)
    base = 70.0
    peaks = (
        13.0 * abs(math.sin(2.5 * theta + 0.4))
        + 8.5 * math.cos(3.0 * theta - 0.9)
        + 5.5 * abs(math.cos(4.0 * theta + 1.3))
        + 3.5 * math.sin(7.0 * theta - 0.2)
    )
    # West entrance saddle (theta near pi)
    w_dist = abs(angle_diff(theta, math.pi))
    if w_dist < 0.38:
        saddle = 18.0 * (math.cos(w_dist * math.pi / 0.38) * 0.5 + 0.5)
        peaks -= saddle
    return max(52.0, min(95.0, base + peaks))


def mountain_surface_height(x, z):
    dx = x - CX
    dz = z - CZ
    r = math.hypot(dx, dz)
    theta = math.atan2(dz, dx)

    r_out = outer_radius(theta)
    r_in = inner_radius(theta)
    r_mid = ridge_radius(theta)

    if r >= r_out or r <= r_in:
        return 0.0

    h_max = peak_height(theta)

    # Organic rolling grassy ridges & spurs
    spur = (
        math.sin(theta * 9.0 + r * 0.038) * 0.48
        + math.cos(theta * 15.0 - r * 0.025) * 0.30
        + math.sin(x * 0.062 + z * 0.055) * 0.38
    )

    if r >= r_mid:
        t = (r_out - r) / max(1.0, (r_out - r_mid))
        profile = (t ** 1.35) * (1.0 + 0.12 * spur * math.sin(t * math.pi))
        h = h_max * max(0.0, min(1.05, profile))
    else:
        t = (r - r_in) / max(1.0, (r_mid - r_in))
        profile = (t ** 0.82) * (1.0 + 0.10 * spur * math.sin(t * math.pi))
        h = h_max * max(0.0, min(1.05, profile))

    return max(0.0, h)


def pond_radius(theta):
    # Larger crystal-warm geothermal spring pond (~29..34 blocks radius => ~64x64 glowing lagoon!)
    return (
        31.5
        + 4.0 * math.sin(2 * theta + 0.6)
        + 2.6 * math.cos(3 * theta - 0.5)
        - 4.5 * math.exp(-((angle_diff(theta, 0.0) / 0.45) ** 2))  # East peninsula for Tea Pavilion
    )


def west_tunnel_center_z(x):
    # Gently curving natural archway tunnel through the western mountain wall (X=294..372)
    t = (x - 294.0) / 78.0
    return CZ + 4.5 * math.sin(t * math.pi)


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
            while (x1 - x0 + 1) * (z1 - z0 + 1) * (y1 - y0 + 2) <= 32768 and all(
                (x, y1 + 1, z) in rem for z in range(z0, z1 + 1) for x in range(x0, x1 + 1)
            ):
                y1 += 1
            for yy in range(y0, y1 + 1):
                for zz in range(z0, z1 + 1):
                    for xx in range(x0, x1 + 1):
                        rem.discard((xx, yy, zz))
            total_boxes += 1
    return total_boxes


# ===========================================================================
# PHASE 1: LUSH GRASS-COVERED 18x18 CHUNK RING MOUNTAIN & MASSIVE HOLLOW VALLEY
# ===========================================================================
p1 = {}
p2 = {}


def put1(x, y, z, s):
    p1[(int(x), int(y), int(z))] = s


def put2(x, y, z, s):
    p2[(int(x), int(y), int(z))] = s


def get_any(x, y, z):
    key = (int(x), int(y), int(z))
    if key in p2:
        return p2[key]
    return p1.get(key)


print("Computing 301x301 lush grass mountain heightmap...")
hmap = {}
for z in range(Z_MIN, Z_MAX + 1):
    qz = (z // 2) * 2
    for x in range(X_MIN, X_MAX + 1):
        qx = (x // 2) * 2
        dx = x - CX
        dz = z - CZ
        r = math.hypot(dx, dz)
        theta = math.atan2(dz, dx)
        ri = inner_radius(theta)
        if r <= ri + 2.0:
            hmap[(x, z)] = 0
        else:
            h = mountain_surface_height(qx, qz)
            if h > 0:
                # 2-block lush emerald terraces above +6 for fast 3D /fill merging
                if h > 6.0:
                    hmap[(x, z)] = int(round(h / 2.0)) * 2
                else:
                    hmap[(x, z)] = int(round(h))
            else:
                hmap[(x, z)] = 0

print("Building lush grass-covered hollow mountain shell...")
for z in range(Z_MIN, Z_MAX + 1):
    for x in range(X_MIN, X_MAX + 1):
        h = hmap[(x, z)]
        if h <= 0:
            continue

        min_nb = h
        for nx, nz in ((x - 2, z), (x + 2, z), (x, z - 2), (x, z + 2), (x - 1, z), (x + 1, z), (x, z - 1), (x, z + 1)):
            nh = hmap.get((nx, nz), 0)
            if nh < min_nb:
                min_nb = nh

        top_y = G + h
        bot_y = max(G + 1, min(top_y - 2, G + min_nb - 1))

        bx, bz = x // 8, z // 8
        band = (bx * 3 + bz * 5) % 7
        dx, dz = x - CX, z - CZ
        r = math.hypot(dx, dz)
        theta = math.atan2(dz, dx)
        is_inner_wall = r < ridge_radius(theta)

        # Western archway tunnel check (X=292..376)
        in_tunnel_x = 292 <= x <= 376
        tz_c = west_tunnel_center_z(x) if in_tunnel_x else 9999.0
        tdz = abs(z - tz_c)
        tunnel_ceil_y = -1
        if in_tunnel_x and tdz <= 8.0:
            arch_t = max(0.0, 1.0 - (tdz / 8.3) ** 2)
            tunnel_ceil_y = int(G + 6 + 15.0 * math.sqrt(arch_t))

        for y in range(bot_y, top_y + 1):
            if tunnel_ceil_y > 0 and y <= tunnel_ceil_y:
                continue

            is_top = (y == top_y)
            if is_top:
                # Entire mountain blanketed in lush vibrant grass (with subtle moss patches on inner walls)
                if is_inner_wall and band == 0:
                    st = "minecraft:moss_block"
                else:
                    st = "minecraft:grass_block[snowy=false]"
            elif y >= top_y - 2:
                # Rich earthen dirt layer right below the grass!
                st = "minecraft:dirt"
            else:
                # Solid stone/mossy-stone core only on deep sheer cliff undercuts
                st = "minecraft:moss_block" if (is_inner_wall and band % 3 == 0) else "minecraft:dirt"

            put1(x, y, z, st)

print("Carving & reinforcing the Grand Western Archway Tunnel...")
for x in range(294, 376):
    tz_c = west_tunnel_center_z(x)
    for z in range(int(tz_c - 12), int(tz_c + 13)):
        h = hmap.get((x, z), 0)
        if h <= 2:
            continue
        tdz = abs(z - tz_c)
        if tdz <= 8.0:
            arch_t = max(0.0, 1.0 - (tdz / 8.3) ** 2)
            ceil_y = int(G + 6 + 15.0 * math.sqrt(arch_t))
            for cy in range(ceil_y + 1, min(G + h + 1, ceil_y + 4)):
                st = "minecraft:mossy_cobblestone" if ((x // 2 + z // 2) % 3 == 0) else "minecraft:stone"
                put1(x, cy, z, st)
            for cy in range(G + 1, ceil_y + 1):
                p1.pop((x, cy, z), None)
        elif tdz <= 10.0:
            wall_top = min(G + h, G + 18)
            for wy in range(G + 1, wall_top + 1):
                if (x, wy, z) not in p1:
                    st = "minecraft:mossy_cobblestone" if (wy <= G + 6 and (x // 2 + wy) % 3 == 0) else "minecraft:stone"
                    put1(x, wy, z, st)

# ===========================================================================
# MASSIVE ~156x156 INNER HOLLOW SANCTUARY TERRAIN, WARM SPRING & CREEKS (1x1)
# ===========================================================================
print("Sculpting the massive ~156x156 sunlit inner sanctuary & warm geothermal lagoon...")
valley_surface = {}
pond_cells = set()
meadow_cells = []

PAV_X, PAV_Z = CX + 47, CZ + 2
PAV_Y = G + 3  # 140

for z in range(CZ - 86, CZ + 87):
    for x in range(CX - 86, CX + 87):
        dx = x - CX
        dz = z - CZ
        r = math.hypot(dx, dz)
        theta = math.atan2(dz, dx)
        ri = inner_radius(theta)

        if r > ri + 1.5:
            continue

        rp = pond_radius(theta)

        if r <= rp:
            pond_cells.add((x, z))
            d_in = rp - r
            depth = min(5, max(1, int(1 + d_in * 0.28)))
            floor_y = G - depth

            # 7 warm glowing geothermal vents across the wider spring bed
            is_vent = (
                (abs(dx - 6) <= 1 and abs(dz + 5) <= 1)
                or (abs(dx + 12) <= 1 and abs(dz - 9) <= 1)
                or (abs(dx - 4) <= 1 and abs(dz - 16) <= 1)
                or (abs(dx + 10) <= 1 and abs(dz + 14) <= 1)
                or (abs(dx + 1) <= 1 and abs(dz + 1) <= 1)
                or (abs(dx - 16) <= 1 and abs(dz + 11) <= 1)
                or (abs(dx + 18) <= 1 and abs(dz - 2) <= 1)
            )
            if is_vent and depth >= 3:
                put1(x, floor_y, z, "minecraft:ochre_froglight")
            elif d_in < 2.5:
                put1(x, floor_y, z, "minecraft:sand")
            else:
                put1(x, floor_y, z, "minecraft:sand" if ((x // 4 + z // 4) % 2 == 0) else "minecraft:moss_block")

            for wy in range(floor_y + 1, G + 1):
                put1(x, wy, z, "minecraft:water")
            valley_surface[(x, z)] = G
        else:
            d_pav = math.hypot(x - PAV_X, z - PAV_Z)
            knoll = 3.0 * smoothstep(16.0, 6.5, d_pav) if d_pav < 16.0 else 0.0

            d_cliff = max(0.0, ri - r)
            rim_rise = 2.8 * smoothstep(11.0, 0.0, d_cliff)
            if x < CX - 26 and abs(z - west_tunnel_center_z(x)) < 10.0:
                rim_rise = 0.0

            wave = 0.9 * math.sin(x * 0.075) * math.cos(z * 0.075)
            surf_y = G + int(round(max(0.0, knoll + rim_rise + wave)))

            if d_pav <= 7.5:
                surf_y = PAV_Y
            if r - rp < 2.8 and d_pav > 9.5:
                surf_y = G

            for y in range(G, surf_y):
                put1(x, y, z, "minecraft:dirt")

            if (x // 4 + z // 4) % 4 == 0:
                put1(x, surf_y, z, "minecraft:moss_block")
            else:
                put1(x, surf_y, z, "minecraft:grass_block[snowy=false]")

            valley_surface[(x, z)] = surf_y
            meadow_cells.append((x, surf_y, z))

# ===========================================================================
# 4 TOWERING CASCADING WATERFALLS DOWN THE LUSH GREEN INNER CLIFFS!
# ===========================================================================
print("Adding 4 towering cascading waterfalls & misty splash pools...")
WATERFALL_ANGLES = [-math.pi / 2 + 0.05, -0.52, 0.72, math.pi / 2 + 0.18]

for wf_idx, wf_ang in enumerate(WATERFALL_ANGLES):
    ri = inner_radius(wf_ang)
    r_src = ri + 14.0
    sx = int(round(CX + r_src * math.cos(wf_ang)))
    sz = int(round(CZ + r_src * math.sin(wf_ang)))
    src_h = hmap.get((sx, sz), 48)
    top_wf_y = G + min(src_h - 3, 52)

    ux, uz = -math.cos(wf_ang), -math.sin(wf_ang)
    px, pz = -uz, ux

    prev_y = top_wf_y
    for step in range(0, 24):
        r_cur = r_src - step * 0.9
        cx_s = CX + r_cur * math.cos(wf_ang)
        cz_s = CZ + r_cur * math.sin(wf_ang)
        t = step / 23.0
        target_y = int(round(top_wf_y * (1.0 - t ** 0.72) + (G + 1) * (t ** 0.72)))
        target_y = max(G, min(prev_y, target_y))

        for w in (-2, -1, 0, 1, 2):
            wx = int(round(cx_s + px * w))
            wz = int(round(cz_s + pz * w))
            if abs(w) <= 1:
                for wy in range(target_y, prev_y + 2):
                    put1(wx, wy, wz, "minecraft:water")
                put1(wx, target_y - 1, wz, "minecraft:mossy_cobblestone")
                if step % 6 == 3 and w == 0:
                    put1(wx, target_y - 1, wz, "minecraft:ochre_froglight")
            else:
                for wy in range(target_y, prev_y + 2):
                    if get_any(wx, wy, wz) is None:
                        put1(wx, wy, wz, "minecraft:mossy_cobblestone" if (wy % 3 == 0) else "minecraft:stone")
        prev_y = target_y

    pool_r = ri - 4.5
    pool_x = int(round(CX + pool_r * math.cos(wf_ang)))
    pool_z = int(round(CZ + pool_r * math.sin(wf_ang)))
    for ddx in range(-4, 5):
        for ddz in range(-4, 5):
            if ddx * ddx + ddz * ddz <= 16:
                put1(pool_x + ddx, G - 1, pool_z + ddz, "minecraft:sand")
                put1(pool_x + ddx, G, pool_z + ddz, "minecraft:water")
                for cy in range(G + 1, G + 5):
                    p1.pop((pool_x + ddx, cy, pool_z + ddz), None)
    put1(pool_x, G - 1, pool_z, "minecraft:ochre_froglight")
    put2(pool_x, G + 1, pool_z, "minecraft:white_stained_glass_pane")
    put2(pool_x + 1, G + 1, pool_z, "minecraft:white_stained_glass_pane")

    rp = pond_radius(wf_ang)
    creek_steps = int(max(1, pool_r - rp + 3))
    for cs in range(creek_steps):
        cr = pool_r - cs
        wobble = 3.2 * math.sin(cs * 0.20 + wf_idx)
        cx_c = int(round(CX + cr * math.cos(wf_ang) + px * wobble))
        cz_c = int(round(CZ + cr * math.sin(wf_ang) + pz * wobble))
        if math.hypot(cx_c - PAV_X, cz_c - PAV_Z) < 11.0:
            continue
        for dwx in (-1, 0, 1):
            for dwz in (-1, 0, 1):
                if abs(dwx) + abs(dwz) <= 1:
                    put1(cx_c + dwx, G - 1, cz_c + dwz, "minecraft:sand")
                    put1(cx_c + dwx, G, cz_c + dwz, "minecraft:water")
                    for cy in range(G + 1, G + 4):
                        p1.pop((cx_c + dwx, cy, cz_c + dwz), None)
                    valley_surface[(cx_c + dwx, cz_c + dwz)] = G

# ===========================================================================
# 4 STEAMING NATURAL HOT SPRING POOLS
# ===========================================================================
print("Building 4 steaming natural hot spring pools...")
HOT_SPRINGS = [
    (CX - 22, CZ - 50, 5),
    (CX + 20, CZ - 52, 5),
    (CX - 36, CZ + 44, 5),
    (CX + 26, CZ + 48, 5),
]
for hsx, hsz, hsr in HOT_SPRINGS:
    base_y = valley_surface.get((hsx, hsz), G + 1)
    for ddx in range(-hsr - 1, hsr + 2):
        for ddz in range(-hsr - 1, hsr + 2):
            dist = math.hypot(ddx, ddz)
            px_h, pz_h = hsx + ddx, hsz + ddz
            if dist <= hsr - 0.6:
                if ddx == 0 and ddz == 0:
                    put1(px_h, base_y - 2, pz_h, "minecraft:campfire[lit=true,signal_fire=false]")
                    put1(px_h, base_y - 1, pz_h, "minecraft:ochre_froglight")
                elif abs(ddx) == 2 and abs(ddz) == 2:
                    put1(px_h, base_y - 2, pz_h, "minecraft:campfire[lit=true,signal_fire=false]")
                    put1(px_h, base_y - 1, pz_h, "minecraft:mossy_cobblestone")
                else:
                    put1(px_h, base_y - 1, pz_h, "minecraft:sand")
                put1(px_h, base_y, pz_h, "minecraft:water")
                for cy in range(base_y + 1, base_y + 5):
                    p1.pop((px_h, cy, pz_h), None)
                valley_surface[(px_h, pz_h)] = base_y
            elif dist <= hsr + 0.9:
                rim_st = "minecraft:mossy_cobblestone" if ((px_h + pz_h) % 2 == 0) else "minecraft:cobblestone"
                put1(px_h, base_y, pz_h, rim_st)
                if (px_h * 3 + pz_h * 5) % 4 == 0:
                    put2(px_h, base_y + 1, pz_h, "minecraft:moss_carpet")
                valley_surface[(px_h, pz_h)] = base_y
    lx, lz = hsx + hsr + 1, hsz
    ly = valley_surface.get((lx, lz), base_y)
    put2(lx, ly + 1, lz, "minecraft:spruce_fence")
    put2(lx, ly + 2, lz, "minecraft:spruce_fence")
    put2(lx, ly + 3, lz, "minecraft:lantern[hanging=false]")

# ===========================================================================
# PHASE 2: HANDCRAFTED WARM SANCTUARY STRUCTURES, GROVES, PATHS & LIGHTING
# ===========================================================================
print("Laying grand lantern-lit path & wide arched wooden footbridge...")
for x in range(292, CX - 30):
    zc = west_tunnel_center_z(x) if x <= 376 else CZ
    for dz_p in range(-2, 3):
        pz = int(round(zc)) + dz_p
        sy = valley_surface.get((x, pz), G)
        if abs(dz_p) <= 1 or (x + pz) % 2 == 0:
            path_st = "minecraft:dirt_path" if ((x + pz) % 3 != 0) else "minecraft:mossy_cobblestone"
            put1(x, sy, pz, path_st)
            for cy in range(sy + 1, sy + 5):
                p1.pop((x, cy, pz), None)
    if x % 11 == 4:
        for side in (-4, 4):
            lz = int(round(zc)) + side
            ly = valley_surface.get((x, lz), G)
            put2(x, ly + 1, lz, "minecraft:mossy_stone_brick_wall")
            put2(x, ly + 2, lz, "minecraft:spruce_fence")
            put2(x, ly + 3, lz, "minecraft:spruce_fence")
            put2(x, ly + 4, lz, "minecraft:lantern[hanging=false]")

# Grand Arched Wooden Footbridge spanning the wider spring pond
BRIDGE_X0, BRIDGE_X1 = CX - 33, CX + 31
BRIDGE_Z = CZ
for x in range(BRIDGE_X0, BRIDGE_X1 + 1):
    t = (x - BRIDGE_X0) / float(BRIDGE_X1 - BRIDGE_X0)
    arch_y = G + 1 + int(round(5.0 * math.sin(t * math.pi)))
    for dz_b in range(-2, 3):
        bz = BRIDGE_Z + dz_b
        if abs(dz_b) <= 1:
            put2(x, arch_y, bz, "minecraft:oak_planks")
        else:
            put2(x, arch_y, bz, "minecraft:spruce_planks")
            if (x - BRIDGE_X0) % 8 == 0:
                put2(x, arch_y + 1, bz, "minecraft:stripped_spruce_log[axis=y]")
                put2(x, arch_y + 2, bz, "minecraft:spruce_fence")
                put2(x, arch_y + 3, bz, "minecraft:lantern[hanging=false]")
                for py in range(G - 5, arch_y):
                    put2(x, py, bz, "minecraft:spruce_log[axis=y]")
            else:
                put2(x, arch_y + 1, bz, "minecraft:spruce_fence")

for x in range(BRIDGE_X1 + 1, PAV_X - 5):
    sy = valley_surface.get((x, BRIDGE_Z), G + 1)
    for dz_p in (-1, 0, 1):
        put1(x, sy, BRIDGE_Z + dz_p, "minecraft:mossy_cobblestone" if ((x + dz_p) % 2 == 0) else "minecraft:dirt_path")

# Cozy Warm Tea Pavilion on the Eastern Knoll
print("Building the Cozy Warm Tea Pavilion & Hearth on the Eastern Knoll...")
for ddx in range(-6, 7):
    for ddz in range(-6, 7):
        if abs(ddx) + abs(ddz) <= 8:
            px_p, pz_p = PAV_X + ddx, PAV_Z + ddz
            for fy in range(G, PAV_Y + 1):
                put2(
                    px_p,
                    fy,
                    pz_p,
                    "minecraft:stone_bricks"
                    if (abs(ddx) == 6 or abs(ddz) == 6 or abs(ddx) + abs(ddz) == 8)
                    else "minecraft:oak_planks",
                )
            if abs(ddx) <= 1 and abs(ddz) <= 1:
                put2(px_p, PAV_Y + 1, pz_p, "minecraft:stone_bricks")
            elif (abs(ddx) + abs(ddz)) % 2 == 0:
                put2(px_p, PAV_Y + 1, pz_p, "minecraft:oak_planks")
            else:
                put2(px_p, PAV_Y + 1, pz_p, "minecraft:spruce_planks")

put2(PAV_X, PAV_Y + 1, PAV_Z, "minecraft:hay_block")
put2(PAV_X, PAV_Y + 2, PAV_Z, "minecraft:campfire[lit=true,signal_fire=false]")

PILLAR_OFFSETS = [(-5, -2), (-5, 2), (5, -2), (5, 2), (-2, -5), (2, -5), (-2, 5), (2, 5)]
for pdx, pdz in PILLAR_OFFSETS:
    for py in range(PAV_Y + 2, PAV_Y + 7):
        put2(PAV_X + pdx, py, PAV_Z + pdz, "minecraft:stripped_spruce_log[axis=y]")
    ix = -1 if pdx > 0 else (1 if pdx < 0 else 0)
    iz = -1 if pdz > 0 else (1 if pdz < 0 else 0)
    put2(PAV_X + pdx + ix, PAV_Y + 6, PAV_Z + pdz + iz, "minecraft:spruce_fence")
    put2(PAV_X + pdx + ix, PAV_Y + 5, PAV_Z + pdz + iz, "minecraft:lantern[hanging=true]")

for ddz in (-1, 0, 1):
    put2(PAV_X + 3, PAV_Y + 2, PAV_Z + ddz, "minecraft:oak_stairs[facing=east,half=bottom]")
for ddx in (-1, 0, 1):
    put2(PAV_X + ddx, PAV_Y + 2, PAV_Z - 3, "minecraft:oak_stairs[facing=north,half=bottom]")
    put2(PAV_X + ddx, PAV_Y + 2, PAV_Z + 3, "minecraft:oak_stairs[facing=south,half=bottom]")
for ddx, ddz in [(-2, -1), (-2, 0), (-2, 1), (2, -1), (2, 0), (2, 1), (-1, -2), (0, -2), (1, -2), (-1, 2), (0, 2), (1, 2)]:
    put2(PAV_X + ddx, PAV_Y + 2, PAV_Z + ddz, "minecraft:orange_carpet" if ((ddx + ddz) % 2 == 0) else "minecraft:red_carpet")
for bx_o, bz_o in [(4, -3), (4, 3), (-3, -4), (-3, 4)]:
    put2(PAV_X + bx_o, PAV_Y + 2, PAV_Z + bz_o, "minecraft:barrel[facing=up]")
    put2(PAV_X + bx_o, PAV_Y + 3, PAV_Z + bz_o, "minecraft:potted_cherry_sapling")

for tier in range(6):
    rad = 7 - tier
    ry = PAV_Y + 7 + tier
    for ddx in range(-rad, rad + 1):
        for ddz in range(-rad, rad + 1):
            m = abs(ddx) + abs(ddz)
            if m <= rad + (rad // 2):
                if tier < 4 and abs(ddx) <= rad - 2 and abs(ddz) <= rad - 2 and m <= rad + (rad // 2) - 2:
                    continue
                is_edge = (abs(ddx) == rad or abs(ddz) == rad or m == rad + (rad // 2))
                st = "minecraft:dark_oak_slab[type=bottom]" if is_edge else "minecraft:spruce_planks"
                put2(PAV_X + ddx, ry, PAV_Z + ddz, st)
put2(PAV_X, PAV_Y + 12, PAV_Z, "minecraft:ochre_froglight")
put2(PAV_X, PAV_Y + 13, PAV_Z, "minecraft:spruce_fence")
put2(PAV_X, PAV_Y + 14, PAV_Z, "minecraft:lantern[hanging=false]")

for ddz in (-1, 0, 1):
    put2(PAV_X - 6, PAV_Y + 1, PAV_Z + ddz, "minecraft:oak_stairs[facing=east,half=bottom]")
    put2(PAV_X - 7, PAV_Y, PAV_Z + ddz, "minecraft:oak_stairs[facing=east,half=bottom]")

# 2 Cozy Lakeside Campfire Lounges + Wooden Pier
print("Building cozy lakeside campfire lounges & wooden dock...")
CAMPFIRES = [(CX - 38, CZ + 26), (CX - 34, CZ - 30)]
for cf_x, cf_z in CAMPFIRES:
    cf_y = valley_surface.get((cf_x, cf_z), G + 1)
    for ddx in range(-4, 5):
        for ddz in range(-4, 5):
            if ddx * ddx + ddz * ddz <= 16:
                put1(cf_x + ddx, cf_y, cf_z + ddz, "minecraft:coarse_dirt" if ((ddx + ddz) % 2 == 0) else "minecraft:mossy_cobblestone")
                for cy in range(cf_y + 1, cf_y + 4):
                    p1.pop((cf_x + ddx, cy, cf_z + ddz), None)
    put2(cf_x, cf_y + 1, cf_z, "minecraft:campfire[lit=true,signal_fire=false]")
    for ddx, ddz in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
        put2(cf_x + ddx, cf_y + 1, cf_z + ddz, "minecraft:mossy_cobblestone_slab[type=bottom]")
    for ddx in (-1, 0, 1):
        put2(cf_x + ddx, cf_y + 1, cf_z + 3, "minecraft:stripped_oak_log[axis=x]")
        put2(cf_x + ddx, cf_y + 1, cf_z - 3, "minecraft:stripped_oak_log[axis=x]")
    for ddz in (-1, 0, 1):
        put2(cf_x - 3, cf_y + 1, cf_z + ddz, "minecraft:stripped_oak_log[axis=z]")
    put2(cf_x + 3, cf_y + 1, cf_z - 2, "minecraft:spruce_fence")
    put2(cf_x + 3, cf_y + 2, cf_z - 2, "minecraft:spruce_fence")
    put2(cf_x + 3, cf_y + 3, cf_z - 2, "minecraft:spruce_fence")
    put2(cf_x + 2, cf_y + 3, cf_z - 2, "minecraft:spruce_fence")
    put2(cf_x + 2, cf_y + 2, cf_z - 2, "minecraft:lantern[hanging=true]")

DOCK_X = CX - 6
for dz_d in range(22, 36):
    dz_world = CZ + dz_d
    for ddx in (-1, 0, 1):
        put2(DOCK_X + ddx, G + 1, dz_world, "minecraft:spruce_slab[type=bottom]")
    if dz_d in (22, 29, 35):
        for ddx in (-1, 1):
            for py in range(G - 4, G + 2):
                put2(DOCK_X + ddx, py, dz_world, "minecraft:spruce_log[axis=y]")
put2(DOCK_X - 1, G + 2, CZ + 22, "minecraft:spruce_fence")
put2(DOCK_X - 1, G + 3, CZ + 22, "minecraft:lantern[hanging=false]")

# Custom Cherry Blossom, Flowering Azalea, Warm Oak & Foothill Pine Groves
print("Planting lush Cherry Blossom, Flowering Azalea, Oak & Pine trees...")


def build_cherry_tree(tx, ty, tz, scale=1.0):
    trunk_h = int(round(6 * scale))
    lean_x = random.choice([-1, 0, 1])
    lean_z = random.choice([-1, 0, 1])
    cx_t, cz_t = tx, tz
    for dy in range(1, trunk_h + 1):
        if dy == trunk_h // 2:
            cx_t += lean_x
            cz_t += lean_z
        put2(cx_t, ty + dy, cz_t, "minecraft:cherry_log[axis=y]")
    top_y = ty + trunk_h
    blobs = [
        (cx_t, top_y + 1, cz_t, 3.2 * scale, 2.0 * scale),
        (cx_t + 2, top_y, cz_t + 1, 2.5 * scale, 1.8 * scale),
        (cx_t - 2, top_y, cz_t - 1, 2.5 * scale, 1.8 * scale),
        (cx_t + 1, top_y, cz_t - 2, 2.2 * scale, 1.7 * scale),
        (cx_t - 1, top_y + 1, cz_t + 2, 2.2 * scale, 1.7 * scale),
    ]
    for bx, by, bz, rx, ry in blobs:
        irx, iry = int(math.ceil(rx)), int(math.ceil(ry))
        for ddx in range(-irx, irx + 1):
            for ddy in range(-iry, iry + 1):
                for ddz in range(-irx, irx + 1):
                    if (ddx / rx) ** 2 + (ddy / ry) ** 2 + (ddz / rx) ** 2 <= 1.0:
                        if get_any(bx + ddx, by + ddy, bz + ddz) is None:
                            put2(bx + ddx, by + ddy, bz + ddz, "minecraft:cherry_leaves[persistent=true]")
    put2(cx_t + 2, top_y - 2, cz_t + 1, "minecraft:lantern[hanging=true]")
    for ddx in range(-4, 5):
        for ddz in range(-4, 5):
            if ddx * ddx + ddz * ddz <= 16 and random.random() < 0.40:
                px_p, pz_p = tx + ddx, tz + ddz
                sy = valley_surface.get((px_p, pz_p))
                if sy and sy > G and (px_p, pz_p) not in pond_cells:
                    if get_any(px_p, sy + 1, pz_p) is None:
                        amt = random.randint(2, 4)
                        fac = random.choice(["north", "south", "east", "west"])
                        put2(px_p, sy + 1, pz_p, f"minecraft:pink_petals[facing={fac},flower_amount={amt}]")


def build_azalea_oak_tree(tx, ty, tz, is_azalea=True):
    trunk_h = random.randint(5, 7)
    for dy in range(1, trunk_h + 1):
        put2(tx, ty + dy, tz, "minecraft:oak_log[axis=y]")
    top_y = ty + trunk_h
    for ddx in range(-3, 4):
        for ddy in range(-1, 3):
            for ddz in range(-3, 4):
                if (ddx / 3.2) ** 2 + (ddy / 2.0) ** 2 + (ddz / 3.2) ** 2 <= 1.0:
                    if get_any(tx + ddx, top_y + ddy, tz + ddz) is None:
                        if is_azalea:
                            lf = "minecraft:flowering_azalea_leaves[persistent=true]" if ((ddx + ddy + ddz) % 3 == 0) else "minecraft:azalea_leaves[persistent=true]"
                        else:
                            lf = "minecraft:oak_leaves[persistent=true]"
                        put2(tx + ddx, top_y + ddy, tz + ddz, lf)
    if random.random() < 0.55:
        put2(tx + 2, top_y - 2, tz, "minecraft:lantern[hanging=true]")


def build_alpine_pine(tx, ty, tz, height=11):
    for dy in range(1, height + 1):
        put2(tx, ty + dy, tz, "minecraft:spruce_log[axis=y]")
    for dy in range(3, height + 2):
        rad = max(1, int(round((height + 2 - dy) * 0.36)))
        if dy == height + 1:
            rad = 0
        for ddx in range(-rad, rad + 1):
            for ddz in range(-rad, rad + 1):
                if abs(ddx) + abs(ddz) <= rad + (1 if rad >= 2 else 0):
                    if get_any(tx + ddx, ty + dy, tz + ddz) is None:
                        put2(tx + ddx, ty + dy, tz + ddz, "minecraft:spruce_leaves[persistent=true]")


# 18 Cherry Blossom + 18 Azalea/Oak trees arranged richly across the ~156x156 open sanctuary!
for i in range(36):
    ang = i * (2.0 * math.pi / 36.0) + (0.04 if i % 2 == 0 else -0.04)
    ri = inner_radius(ang)
    rp = pond_radius(ang)
    r_tree = rp + (ri - rp) * (0.34 if i % 2 == 0 else 0.70)
    tx = int(round(CX + r_tree * math.cos(ang)))
    tz = int(round(CZ + r_tree * math.sin(ang)))
    if math.hypot(tx - PAV_X, tz - PAV_Z) < 12.0:
        continue
    if any(math.hypot(tx - cfx, tz - cfz) < 8.0 for cfx, cfz in CAMPFIRES):
        continue
    if any(math.hypot(tx - hsx, tz - hsz) < 8.5 for hsx, hsz, _ in HOT_SPRINGS):
        continue
    if tx < CX - 26 and abs(tz - CZ) < 9.0:
        continue
    sy = valley_surface.get((tx, tz))
    if sy is None or (tx, tz) in pond_cells:
        continue
    if i % 2 == 0:
        build_cherry_tree(tx, sy, tz, scale=random.uniform(1.0, 1.25))
    elif i % 4 == 1:
        build_azalea_oak_tree(tx, sy, tz, is_azalea=True)
    else:
        build_azalea_oak_tree(tx, sy, tz, is_azalea=False)

# Framing Alpine Pines along the western entrance foothills
for px_f, pz_f, ph in [
    (296, CZ - 14, 12),
    (300, CZ + 14, 13),
    (304, CZ - 26, 11),
    (306, CZ + 26, 12),
    (298, CZ - 38, 10),
    (300, CZ + 38, 11),
]:
    fh = hmap.get((px_f, pz_f), 0)
    build_alpine_pine(px_f, G + fh, pz_f, height=ph)

# Warm meadow flowers, lily pads & hanging glow-berry vines
print("Scattering warm meadow flowers, lily pads & hanging glow-berry vines...")
WARM_FLOWERS = [
    "minecraft:poppy",
    "minecraft:dandelion",
    "minecraft:orange_tulip",
    "minecraft:pink_tulip",
    "minecraft:torchflower",
    "minecraft:short_grass",
    "minecraft:short_grass",
    "minecraft:moss_carpet",
    "minecraft:flowering_azalea",
]

for mx, my, mz in meadow_cells:
    if math.hypot(mx - PAV_X, mz - PAV_Z) < 9.0:
        continue
    if any(math.hypot(mx - cfx, mz - cfz) < 5.5 for cfx, cfz in CAMPFIRES):
        continue
    if abs(mz - BRIDGE_Z) <= 4 and BRIDGE_X0 - 2 <= mx <= BRIDGE_X1 + 6:
        continue
    if mx < CX - 26 and abs(mz - (west_tunnel_center_z(mx) if mx <= 376 else CZ)) < 5.5:
        continue
    if get_any(mx, my + 1, mz) is not None:
        continue
    r_val = random.random()
    if r_val < 0.11:
        put2(mx, my + 1, mz, random.choice(WARM_FLOWERS))
    elif r_val < 0.12:
        tall = random.choice(["minecraft:rose_bush", "minecraft:peony", "minecraft:sunflower"])
        put2(mx, my + 1, mz, f"{tall}[half=lower]")
        put2(mx, my + 2, mz, f"{tall}[half=upper]")

for px_w, pz_w in pond_cells:
    if abs(pz_w - BRIDGE_Z) <= 4:
        continue
    if abs(px_w - DOCK_X) <= 2 and pz_w >= CZ + 20:
        continue
    if random.random() < 0.035 and get_any(px_w, G + 1, pz_w) is None:
        put2(px_w, G + 1, pz_w, "minecraft:lily_pad")

for x in range(304, 374, 5):
    zc = west_tunnel_center_z(x)
    for off in (-3, 0, 3):
        vz = int(round(zc)) + off
        arch_t = max(0.0, 1.0 - (abs(off) / 8.3) ** 2)
        ceil_y = int(G + 6 + 15.0 * math.sqrt(arch_t))
        vine_len = random.randint(2, 5)
        for vy in range(ceil_y, ceil_y - vine_len, -1):
            if vy > G + 6:
                st = "minecraft:cave_vines[berries=true]" if (vy == ceil_y - vine_len + 1) else "minecraft:cave_vines_plant[berries=true]"
                put2(x, vy, vz, st)

for i in range(24):
    ang = i * (2.0 * math.pi / 24.0)
    r_ledge = inner_radius(ang) + 6.0
    lx = int(round(CX + r_ledge * math.cos(ang)))
    lz = int(round(CZ + r_ledge * math.sin(ang)))
    lh = hmap.get((lx, lz), 0)
    if lh > 4:
        ly = G + lh
        put2(lx, ly + 1, lz, "minecraft:spruce_fence")
        put2(lx, ly + 2, lz, "minecraft:lantern[hanging=false]")

# ===========================================================================
# EXPORT PHASE 1 & PHASE 2 JSON FILES + PREVIEW IMAGE
# ===========================================================================
print("Sorting & exporting Phase 1 and Phase 2 JSON files...")
p1_items = sorted(p1.items(), key=lambda kv: ((kv[0][2] - Z_MIN) // 64, kv[0][1], kv[0][2], kv[0][0]))
p1_list = [{"pos": [x, y, z], "state": s} for (x, y, z), s in p1_items]

p2_items = sorted(p2.items(), key=lambda kv: (kv[0][1], kv[0][2], kv[0][0]))
p2_list = [{"pos": [x, y, z], "state": s} for (x, y, z), s in p2_items]

with open(r"c:\Users\remix\Desktop\project\mcp-builder\hollow_mountain_p1.json", "w", encoding="utf-8") as f:
    json.dump(p1_list, f)

with open(r"c:\Users\remix\Desktop\project\mcp-builder\hollow_mountain_p2.json", "w", encoding="utf-8") as f:
    json.dump(p2_list, f)

print("Estimating merged /fill commands...")
c1 = count_merged_boxes(p1)
c2 = count_merged_boxes(p2)
all_pts = list(p1.keys()) + list(p2.keys())
xs = [p[0] for p in all_pts]
ys = [p[1] for p in all_pts]
zs = [p[2] for p in all_pts]

print(f"Phase 1: {len(p1_list):7d} blocks -> {c1:5d} commands (~{c1/40.0:.1f}s)")
print(f"Phase 2: {len(p2_list):7d} blocks -> {c2:5d} commands (~{c2/40.0:.1f}s)")
print(f"TOTAL  : {len(p1_list)+len(p2_list):7d} blocks -> {c1+c2:5d} commands (~{(c1+c2)/40.0:.1f}s)")
print(
    f"BBox   : X {min(xs)}..{max(xs)} ({max(xs)-min(xs)+1} blocks = {(max(xs)-min(xs)+1)/16.0:.2f} chunks), "
    f"Y {min(ys)}..{max(ys)} (height {max(ys)-G} above ground), "
    f"Z {min(zs)}..{max(zs)} ({max(zs)-min(zs)+1} blocks = {(max(zs)-min(zs)+1)/16.0:.2f} chunks)"
)

try:
    from PIL import Image

    W = X_MAX - X_MIN + 1
    H = Z_MAX - Z_MIN + 1
    img = Image.new("RGB", (W + 10 + W, max(H, 140)), (20, 24, 30))
    px = img.load()

    top_map = {}
    for (x, y, z), st in p1.items():
        if (x, z) not in top_map or y > top_map[(x, z)][0]:
            top_map[(x, z)] = (y, st)
    for (x, y, z), st in p2.items():
        if (x, z) not in top_map or y > top_map[(x, z)][0]:
            top_map[(x, z)] = (y, st)

    for z in range(Z_MIN, Z_MAX + 1):
        for x in range(X_MIN, X_MAX + 1):
            entry = top_map.get((x, z))
            if not entry:
                continue
            y, st = entry
            if "water" in st:
                col = (55, 165, 200)
            elif "cherry_leaves" in st:
                col = (245, 168, 202)
            elif "spruce_leaves" in st:
                col = (42, 90, 52)
            elif "azalea" in st or "oak_leaves" in st:
                col = (95, 172, 82)
            elif "spruce" in st or "oak" in st or "dark_oak" in st:
                col = (140, 95, 58)
            elif "grass" in st or "moss" in st:
                shade = max(0, min(95, int((y - G) * 1.05)))
                col = (68 + shade, 138 + shade // 2, 58 + shade // 3)
            elif "lantern" in st or "campfire" in st or "froglight" in st:
                col = (255, 210, 95)
            else:
                col = (130, 120, 108)
            px[x - X_MIN, z - Z_MIN] = col

    for x in range(X_MIN, X_MAX + 1):
        for y in range(G - 6, G + 110):
            st = p2.get((x, y, CZ)) or p1.get((x, y, CZ))
            if not st:
                continue
            if "water" in st:
                col = (55, 165, 200)
            elif "cherry" in st:
                col = (245, 168, 202)
            elif "grass" in st or "moss" in st:
                col = (85, 168, 72)
            elif "dirt" in st:
                col = (118, 86, 62)
            elif "spruce" in st or "oak" in st:
                col = (150, 100, 60)
            else:
                col = (135, 135, 142)
            py_img = (G + 109) - y + 85
            if 0 <= py_img < img.height:
                px[W + 10 + (x - X_MIN), py_img] = col

    out_png = r"c:\Users\remix\Desktop\project\mcp-builder\hollow_mountain_preview.png"
    img.save(out_png)
    print(f"Saved preview image to {out_png}")
except Exception as e:
    print(f"Preview skipped: {e}")
