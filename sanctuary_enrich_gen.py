#!/usr/bin/env python3
"""
Sanctuary Enrichment Pack for the ~156x156 Lush Grass Hollow Caldera!
Adds rich, warm, handcrafted cozy landmarks, winding lantern-lit ring promenade,
timber cottage, glass botanical conservatory, lakeside tea-house with waterwheel,
two glowing lagoon islets, golden wheat/sunflower farm & apiary, flowering pergolas,
6 giant ancient mother trees, 45+ grove trees, hanging cliff glow-berries & fireflies!
"""
import json
import math
import random

random.seed(20261121)

CX, CZ = 442, 22
G = 137
PAV_X, PAV_Z, PAV_Y = CX + 47, CZ + 2, G + 3  # (489, 140, 24)
BRIDGE_X0, BRIDGE_X1, BRIDGE_Z = CX - 33, CX + 31, CZ
DOCK_X = CX - 6

HOT_SPRINGS = [
    (CX - 22, CZ - 50, 5),
    (CX + 20, CZ - 52, 5),
    (CX - 36, CZ + 44, 5),
    (CX + 26, CZ + 48, 5),
]
CAMPFIRES = [(CX - 38, CZ + 26), (CX - 34, CZ - 30)]
WATERFALL_ANGLES = [-math.pi / 2 + 0.05, -0.52, 0.72, math.pi / 2 + 0.18]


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


def inner_radius(theta):
    return (
        78.5
        + 3.8 * math.cos(2 * theta - 0.4)
        + 2.8 * math.sin(3 * theta + 0.7)
        + 1.8 * math.cos(4 * theta + 0.2)
    )


def pond_radius(theta):
    return (
        31.5
        + 4.0 * math.sin(2 * theta + 0.6)
        + 2.6 * math.cos(3 * theta - 0.5)
        - 4.5 * math.exp(-((angle_diff(theta, 0.0) / 0.45) ** 2))
    )


def west_tunnel_center_z(x):
    t = (x - 294.0) / 78.0
    return CZ + 4.5 * math.sin(t * math.pi)


# Reconstruct exact valley surface map so every new structure sits flush on existing ground!
valley_surface = {}
pond_cells = set()
creek_cells = set()

for z in range(CZ - 86, CZ + 87):
    for x in range(CX - 86, CX + 87):
        dx, dz = x - CX, z - CZ
        r = math.hypot(dx, dz)
        theta = math.atan2(dz, dx)
        ri = inner_radius(theta)
        if r > ri + 1.0:
            continue
        rp = pond_radius(theta)
        if r <= rp:
            pond_cells.add((x, z))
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
            valley_surface[(x, z)] = surf_y

# Track approximate creek cells so we build cozy footbridges over them & don't build houses on water
for wf_idx, wf_ang in enumerate(WATERFALL_ANGLES):
    ri = inner_radius(wf_ang)
    rp = pond_radius(wf_ang)
    pool_r = ri - 4.5
    ux, uz = -math.cos(wf_ang), -math.sin(wf_ang)
    px, pz = -uz, ux
    for cs in range(int(max(1, pool_r - rp + 3))):
        cr = pool_r - cs
        wobble = 3.2 * math.sin(cs * 0.20 + wf_idx)
        cx_c = int(round(CX + cr * math.cos(wf_ang) + px * wobble))
        cz_c = int(round(CZ + cr * math.sin(wf_ang) + pz * wobble))
        for dwx in range(-2, 3):
            for dwz in range(-2, 3):
                creek_cells.add((cx_c + dwx, cz_c + dwz))

blocks = {}


def put(x, y, z, s):
    blocks[(int(x), int(y), int(z))] = s


def get(x, y, z):
    return blocks.get((int(x), int(y), int(z)))


def clear_air(x0, x1, y0, y1, z0, z1):
    for y in range(y0, y1 + 1):
        for z in range(z0, z1 + 1):
            for x in range(x0, x1 + 1):
                put(x, y, z, "minecraft:air")


# Reserved footprints so trees/flowers don't clip into new buildings
reserved_zones = [
    (PAV_X, PAV_Z, 11.5),
    (CX - 38, CZ + 26, 7.0),
    (CX - 34, CZ - 30, 7.0),
]
for hsx, hsz, hsr in HOT_SPRINGS:
    reserved_zones.append((hsx, hsz, hsr + 3.5))


def is_reserved(x, z, extra=0.0):
    for rx, rz, rr in reserved_zones:
        if math.hypot(x - rx, z - rz) < rr + extra:
            return True
    if abs(z - BRIDGE_Z) <= 5 and BRIDGE_X0 - 4 <= x <= BRIDGE_X1 + 10:
        return True
    if x < CX - 26 and abs(z - (west_tunnel_center_z(x) if x <= 376 else CZ)) < 6.5:
        return True
    if abs(x - DOCK_X) <= 3 and CZ + 18 <= z <= CZ + 38:
        return True
    return False


# ===========================================================================
# 1. COZY ALPINE TIMBER COTTAGE (South-East Meadow: CX+42, CZ+34 = 484, 56)
# ===========================================================================
print("Building Cozy Alpine Timber Cottage (SE Meadow)...")
COT_X, COT_Z = CX + 48, CZ + 24  # (490, 46) — dry meadow south of Tea Pavilion, clear of SE creek!
COT_Y = valley_surface.get((COT_X, COT_Z), G + 1)
reserved_zones.append((COT_X, COT_Z, 12.5))

# Clear space & level stone foundation (11x9 footprint: dx -5..5, dz -4..4, facing West toward pond!)
clear_air(COT_X - 7, COT_X + 7, COT_Y + 1, COT_Y + 14, COT_Z - 6, COT_Z + 6)
for ddx in range(-6, 7):
    for ddz in range(-5, 6):
        wx, wz = COT_X + ddx, COT_Z + ddz
        for fy in range(G, COT_Y + 1):
            if abs(ddx) <= 5 and abs(ddz) <= 4:
                put(wx, fy, wz, "minecraft:mossy_stone_bricks" if ((ddx + ddz) % 3 == 0) else "minecraft:stone_bricks")
            else:
                put(wx, fy, wz, "minecraft:grass_block[snowy=false]" if fy == COT_Y else "minecraft:dirt")

# Warm plank floor inside cottage
for ddx in range(-4, 5):
    for ddz in range(-3, 4):
        put(COT_X + ddx, COT_Y, COT_Z + ddz, "minecraft:oak_planks")

# Timber walls (height 4: COT_Y+1..COT_Y+4)
for dy in range(1, 5):
    wy = COT_Y + dy
    for ddx in range(-5, 6):
        for ddz in range(-4, 5):
            on_x = abs(ddx) == 5
            on_z = abs(ddz) == 4
            if not (on_x or on_z):
                continue
            wx, wz = COT_X + ddx, COT_Z + ddz
            # Corner & mid timber pillars
            if (on_x and on_z) or (on_z and ddx == 0):
                put(wx, wy, wz, "minecraft:stripped_spruce_log[axis=y]")
            elif dy == 1:
                put(wx, wy, wz, "minecraft:cobblestone")
            elif dy == 4:
                put(wx, wy, wz, "minecraft:stripped_oak_log[axis=x]" if on_z else "minecraft:stripped_oak_log[axis=z]")
            else:
                # Warm cream walls with generous glowing windows!
                is_win = (on_z and ddx in (-3, -2, 2, 3)) or (on_x and ddz in (-2, 2))
                if is_win and dy in (2, 3):
                    put(wx, wy, wz, "minecraft:glass_pane")
                else:
                    put(wx, wy, wz, "minecraft:birch_planks")

# Cozy West Front Doorway + Covered Porch (ddx = -5, ddz = 0)
put(COT_X - 5, COT_Y + 1, COT_Z, "minecraft:spruce_door[facing=east,half=lower,hinge=left,open=false]")
put(COT_X - 5, COT_Y + 2, COT_Z, "minecraft:spruce_door[facing=east,half=upper,hinge=left,open=false]")
for ddz in range(-2, 3):
    put(COT_X - 6, COT_Y, COT_Z + ddz, "minecraft:oak_planks")
    put(COT_X - 7, COT_Y, COT_Z + ddz, "minecraft:oak_slab[type=bottom]")
put(COT_X - 6, COT_Y + 1, COT_Z - 2, "minecraft:spruce_fence")
put(COT_X - 6, COT_Y + 2, COT_Z - 2, "minecraft:spruce_fence")
put(COT_X - 6, COT_Y + 3, COT_Z - 2, "minecraft:spruce_fence")
put(COT_X - 6, COT_Y + 1, COT_Z + 2, "minecraft:spruce_fence")
put(COT_X - 6, COT_Y + 2, COT_Z + 2, "minecraft:spruce_fence")
put(COT_X - 6, COT_Y + 3, COT_Z + 2, "minecraft:spruce_fence")
for ddz in range(-2, 3):
    put(COT_X - 6, COT_Y + 4, COT_Z + ddz, "minecraft:spruce_slab[type=bottom]")
put(COT_X - 6, COT_Y + 3, COT_Z, "minecraft:lantern[hanging=true]")

# Window flower boxes outside North & South walls!
for side_z in (-5, 5):
    for ddx in (-3, -2, 2, 3):
        put(COT_X + ddx, COT_Y + 1, COT_Z + side_z, "minecraft:moss_block")
        put(COT_X + ddx, COT_Y + 2, COT_Z + side_z, "minecraft:poppy" if ddx % 2 == 0 else "minecraft:orange_tulip")

# Steep Warm Gabled Spruce & Dark Oak Roof (ridge along X, sloping N/S)
for step in range(6):
    ry = COT_Y + 4 + step
    z_off = 5 - step
    for ddx in range(-6, 7):
        if z_off > 0:
            is_trim = abs(ddx) == 6
            st_n = "minecraft:dark_oak_stairs[facing=south,half=bottom]" if is_trim else "minecraft:spruce_stairs[facing=south,half=bottom]"
            st_s = "minecraft:dark_oak_stairs[facing=north,half=bottom]" if is_trim else "minecraft:spruce_stairs[facing=north,half=bottom]"
            put(COT_X + ddx, ry, COT_Z - z_off, st_n)
            put(COT_X + ddx, ry, COT_Z + z_off, st_s)
            # Fill gable triangles on East/West ends
            if abs(ddx) == 5 and step > 0:
                for gz in range(-z_off + 1, z_off):
                    put(COT_X + ddx, ry, COT_Z + gz, "minecraft:birch_planks")
        else:
            put(COT_X + ddx, ry, COT_Z, "minecraft:dark_oak_slab[type=bottom]")

# Smoking Stone Brick Chimney (East-North corner of roof!)
for cy in range(COT_Y + 1, COT_Y + 12):
    put(COT_X + 3, cy, COT_Z - 2, "minecraft:stone_bricks")
put(COT_X + 3, COT_Y + 12, COT_Z - 2, "minecraft:campfire[lit=true,signal_fire=false]")
for ddx, ddz in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
    put(COT_X + 3 + ddx, COT_Y + 12, COT_Z - 2 + ddz, "minecraft:spruce_trapdoor[open=true]")

# Warm Furnished Cottage Interior (Hearth, Bed, Bookshelves, Warm Rug, Lanterns!)
put(COT_X + 3, COT_Y + 1, COT_Z - 1, "minecraft:campfire[lit=true,signal_fire=false]")
put(COT_X + 2, COT_Y + 1, COT_Z - 1, "minecraft:iron_bars")
put(COT_X + 3, COT_Y + 1, COT_Z + 2, "minecraft:red_bed[facing=east,part=foot]")
put(COT_X + 4, COT_Y + 1, COT_Z + 2, "minecraft:red_bed[facing=east,part=head]")
for ddx in (-2, -1, 0):
    put(COT_X + ddx, COT_Y + 1, COT_Z - 3, "minecraft:bookshelf")
    put(COT_X + ddx, COT_Y + 2, COT_Z - 3, "minecraft:bookshelf")
put(COT_X - 3, COT_Y + 1, COT_Z + 3, "minecraft:crafting_table")
put(COT_X - 2, COT_Y + 1, COT_Z + 3, "minecraft:barrel[facing=up]")
put(COT_X - 2, COT_Y + 2, COT_Z + 3, "minecraft:potted_orange_tulip")
for ddx in range(-2, 2):
    for ddz in range(-1, 2):
        put(COT_X + ddx, COT_Y + 1, COT_Z + ddz, "minecraft:orange_carpet" if ((ddx + ddz) % 2 == 0) else "minecraft:red_carpet")
put(COT_X, COT_Y + 5, COT_Z, "minecraft:lantern[hanging=true]")
put(COT_X - 3, COT_Y + 4, COT_Z, "minecraft:lantern[hanging=true]")

# ===========================================================================
# 2. SUNLIT BOTANICAL GLASS CONSERVATORY / GREENHOUSE (NW Meadow: 404, -24)
# ===========================================================================
print("Building Sunlit Botanical Glass Conservatory (NW Meadow)...")
GH_X, GH_Z = CX - 38, CZ - 46  # (404, -24)
GH_Y = valley_surface.get((GH_X, GH_Z), G + 1)
reserved_zones.append((GH_X, GH_Z, 11.5))

clear_air(GH_X - 7, GH_X + 7, GH_Y + 1, GH_Y + 12, GH_Z - 5, GH_Z + 5)
# Stone brick base & checkered mossy floor (13x9)
for ddx in range(-6, 7):
    for ddz in range(-4, 5):
        wx, wz = GH_X + ddx, GH_Z + ddz
        for fy in range(G, GH_Y + 1):
            put(wx, fy, wz, "minecraft:mossy_stone_bricks" if (abs(ddx) == 6 or abs(ddz) == 4) else "minecraft:dirt")
        if abs(ddx) < 6 and abs(ddz) < 4:
            if abs(ddz) <= 1:
                put(wx, GH_Y, wz, "minecraft:mossy_cobblestone" if ((ddx + ddz) % 2 == 0) else "minecraft:stone_bricks")
            else:
                put(wx, GH_Y, wz, "minecraft:moss_block")

# Arched Spruce & Glass Conservatory Walls & Vaulted Glass Roof!
for ddx in range(-6, 7):
    is_rib = ddx in (-6, -3, 0, 3, 6)
    for ddz in range(-4, 5):
        wx, wz = GH_X + ddx, GH_Z + ddz
        if abs(ddx) == 6 or abs(ddz) == 4:
            # Leave South doorway open (ddx in -1..1, ddz == 4)
            if ddz == 4 and abs(ddx) <= 1:
                continue
            for dy in range(1, 5):
                if is_rib and (abs(ddz) == 4 or abs(ddx) == 6):
                    put(wx, GH_Y + dy, wz, "minecraft:stripped_spruce_log[axis=y]")
                elif dy == 1:
                    put(wx, GH_Y + dy, wz, "minecraft:mossy_stone_bricks")
                else:
                    put(wx, GH_Y + dy, wz, "minecraft:glass")
    # Vaulted arched glass roof across Z (-4..4)
    for ddz in range(-4, 5):
        arch_h = 5 + int(round(3.5 * math.cos((ddz / 4.2) * (math.pi / 2.0))))
        st = "minecraft:spruce_planks" if is_rib else "minecraft:glass"
        put(GH_X + ddx, GH_Y + arch_h, GH_Z + ddz, st)
        if abs(ddx) == 6 and abs(ddz) < 4:
            for gy in range(5, arch_h):
                put(GH_X + ddx, GH_Y + gy, GH_Z + ddz, "minecraft:glass")

# Lush interior botanical beds, spore blossoms, glow berries & warm froglights!
GH_PLANTS = [
    "minecraft:flowering_azalea",
    "minecraft:torchflower",
    "minecraft:pink_tulip",
    "minecraft:orange_tulip",
    "minecraft:poppy",
    "minecraft:sweet_berry_bush[age=3]",
]
for ddx in range(-5, 6):
    for ddz in (-3, -2, 2, 3):
        if ddz >= 2 and abs(ddx) <= 1:
            continue
        put(GH_X + ddx, GH_Y + 1, GH_Z + ddz, random.choice(GH_PLANTS))
for ddx in (-4, 0, 4):
    put(GH_X + ddx, GH_Y + 7, GH_Z, "minecraft:spore_blossom")
    put(GH_X + ddx, GH_Y + 7, GH_Z - 2, "minecraft:lantern[hanging=true]")
    put(GH_X + ddx, GH_Y + 7, GH_Z + 2, "minecraft:lantern[hanging=true]")
    put(GH_X + ddx, GH_Y, GH_Z, "minecraft:ochre_froglight")

# ===========================================================================
# 3. COZY LAKESIDE TEA HOUSE & WATERWHEEL PATIO (NE Meadow: CX+40, CZ-38 = 482, -16)
# ===========================================================================
print("Building Lakeside Tea House & Wooden Waterwheel (NE Meadow)...")
TH_X, TH_Z = CX + 40, CZ - 38  # (482, -16)
TH_Y = valley_surface.get((TH_X, TH_Z), G + 1)
reserved_zones.append((TH_X, TH_Z, 11.5))

clear_air(TH_X - 6, TH_X + 6, TH_Y + 1, TH_Y + 12, TH_Z - 6, TH_Z + 6)
for ddx in range(-5, 6):
    for ddz in range(-4, 5):
        wx, wz = TH_X + ddx, TH_Z + ddz
        for fy in range(G, TH_Y + 1):
            put(wx, fy, wz, "minecraft:cobblestone" if (abs(ddx) == 5 or abs(ddz) == 4) else "minecraft:spruce_planks")

# Timber Tea House walls (9x7) + Open Warm Serving Counter facing South-West!
for dy in range(1, 5):
    for ddx in range(-4, 5):
        for ddz in range(-3, 4):
            on_x = abs(ddx) == 4
            on_z = abs(ddz) == 3
            if not (on_x or on_z):
                continue
            wx, wz = TH_X + ddx, TH_Z + ddz
            if on_x and on_z:
                put(wx, TH_Y + dy, wz, "minecraft:stripped_dark_oak_log[axis=y]")
            elif ddz == 3 and dy in (2, 3) and abs(ddx) <= 2:
                # Open warm serving counter window!
                if dy == 2:
                    put(wx, TH_Y + 1, wz, "minecraft:oak_planks")
            elif dy == 1:
                put(wx, TH_Y + dy, wz, "minecraft:stone_bricks")
            else:
                put(wx, TH_Y + dy, wz, "minecraft:oak_planks")

# Cozy sloped spruce roof + hanging lanterns
for step in range(5):
    ry = TH_Y + 4 + step
    z_off = 4 - step
    for ddx in range(-5, 6):
        if z_off > 0:
            put(TH_X + ddx, ry, TH_Z - z_off, "minecraft:spruce_stairs[facing=south,half=bottom]")
            put(TH_X + ddx, ry, TH_Z + z_off, "minecraft:spruce_stairs[facing=north,half=bottom]")
            if abs(ddx) == 4 and step > 0:
                for gz in range(-z_off + 1, z_off):
                    put(TH_X + ddx, ry, TH_Z + gz, "minecraft:oak_planks")
        else:
            put(TH_X + ddx, ry, TH_Z, "minecraft:spruce_slab[type=bottom]")

# Decorative Rustic Wooden Waterwheel on the West side (ddx = -5) + little water trough!
for wy_w in range(-2, 3):
    for wz_w in range(-2, 3):
        dist = math.hypot(wy_w, wz_w)
        if 1.4 <= dist <= 2.5:
            put(TH_X - 5, TH_Y + 3 + wy_w, TH_Z + wz_w, "minecraft:spruce_planks")
        elif dist < 1.4:
            put(TH_X - 5, TH_Y + 3 + wy_w, TH_Z + wz_w, "minecraft:spruce_fence")
put(TH_X - 5, TH_Y + 3, TH_Z, "minecraft:stripped_spruce_log[axis=x]")
for wz_t in range(-3, 4):
    put(TH_X - 5, TH_Y, TH_Z + wz_t, "minecraft:water")

# Cozy outdoor patio tables with warm lanterns & cakes in front of the Tea House!
for tx_o in (-3, 0, 3):
    put(TH_X + tx_o, TH_Y + 1, TH_Z + 5, "minecraft:spruce_fence")
    put(TH_X + tx_o, TH_Y + 2, TH_Z + 5, "minecraft:spruce_pressure_plate")
    put(TH_X + tx_o - 1, TH_Y + 1, TH_Z + 5, "minecraft:oak_stairs[facing=east,half=bottom]")
    put(TH_X + tx_o + 1, TH_Y + 1, TH_Z + 5, "minecraft:oak_stairs[facing=west,half=bottom]")
put(TH_X, TH_Y + 2, TH_Z + 3, "minecraft:cake")
put(TH_X - 3, TH_Y + 4, TH_Z + 4, "minecraft:lantern[hanging=true]")
put(TH_X + 3, TH_Y + 4, TH_Z + 4, "minecraft:lantern[hanging=true]")
put(TH_X, TH_Y + 4, TH_Z, "minecraft:lantern[hanging=true]")

# ===========================================================================
# 4. GOLDEN WHEAT, SUNFLOWER, PUMPKIN GARDEN & BEE APIARY (South Meadow: 428, 74)
# ===========================================================================
print("Building Sunlit Golden Wheat & Sunflower Garden + Bee Apiary (South-West Meadow)...")
FRM_X, FRM_Z = CX - 34, CZ + 52  # (408, 74) — dry sunlit meadow west of South creek!
FRM_Y = valley_surface.get((FRM_X, FRM_Z), G + 1)
reserved_zones.append((FRM_X, FRM_Z, 12.0))

for ddx in range(-8, 9):
    for ddz in range(-5, 6):
        wx, wz = FRM_X + ddx, FRM_Z + ddz
        for fy in range(G, FRM_Y):
            put(wx, fy, wz, "minecraft:dirt")
        if abs(ddx) == 8 or abs(ddz) == 5:
            put(wx, FRM_Y, wz, "minecraft:grass_block[snowy=false]")
            # Rustic fence border with open gates on North & East
            if not (ddz == -5 and abs(ddx) <= 1) and not (ddx == 8 and abs(ddz) <= 1):
                put(wx, FRM_Y + 1, wz, "minecraft:oak_fence")
                if abs(ddx) == 8 and abs(ddz) == 5:
                    put(wx, FRM_Y + 2, wz, "minecraft:lantern[hanging=false]")
        elif ddx == 0:
            # Central irrigation stream with lily pads & glowing froglight!
            put(wx, FRM_Y, wz, "minecraft:water")
            put(wx, FRM_Y - 1, wz, "minecraft:ochre_froglight" if ddz % 3 == 0 else "minecraft:sand")
        elif ddx < 0:
            # Golden ripe wheat terrace!
            put(wx, FRM_Y, wz, "minecraft:farmland[moisture=7]")
            put(wx, FRM_Y + 1, wz, "minecraft:wheat[age=7]")
        else:
            # Warm sunflowers, pumpkins, melons & hay bales!
            put(wx, FRM_Y, wz, "minecraft:grass_block[snowy=false]")
            if ddx in (2, 4, 6) and ddz in (-3, 0, 3):
                put(wx, FRM_Y + 1, wz, "minecraft:pumpkin" if (ddx + ddz) % 2 == 0 else "minecraft:jack_o_lantern[facing=north]")
            elif ddx in (3, 5) and abs(ddz) <= 3:
                put(wx, FRM_Y + 1, wz, "minecraft:sunflower[half=lower]")
                put(wx, FRM_Y + 2, wz, "minecraft:sunflower[half=upper]")
            elif ddx == 7 and ddz in (-2, 0, 2):
                # Cozy wooden beehives!
                put(wx, FRM_Y + 1, wz, "minecraft:spruce_fence")
                put(wx, FRM_Y + 2, wz, "minecraft:beehive[facing=west,honey_level=5]")
            else:
                put(wx, FRM_Y + 1, wz, random.choice(["minecraft:dandelion", "minecraft:poppy", "minecraft:orange_tulip"]))

# Hay bale stack outside farm corner
for hx, hy, hz in [(FRM_X - 9, FRM_Y + 1, FRM_Z - 3), (FRM_X - 9, FRM_Y + 1, FRM_Z - 2), (FRM_X - 10, FRM_Y + 1, FRM_Z - 3), (FRM_X - 9, FRM_Y + 2, FRM_Z - 3)]:
    put(hx, hy, hz, "minecraft:hay_block[axis=y]")

# ===========================================================================
# 5. TWO GLOWING FLOATING LAGOON ISLETS INSIDE THE HUGE 64x64 POND!
# ===========================================================================
print("Sculpting 2 glowing lagoon islets with Giant Bonsai Cherry & Zen Lanterns...")
# Islet 1: North Bay of Pond (CX - 4, CZ - 16)
ISL1_X, ISL1_Z = CX - 4, CZ - 16
for ddx in range(-6, 7):
    for ddz in range(-6, 7):
        dist = math.hypot(ddx, ddz)
        if dist <= 5.5:
            wx, wz = ISL1_X + ddx, ISL1_Z + ddz
            top = G + (2 if dist <= 2.6 else (1 if dist <= 4.3 else 0))
            for fy in range(G - 4, top):
                put(wx, fy, wz, "minecraft:mossy_cobblestone" if fy >= G - 1 else "minecraft:stone")
            put(wx, top, wz, "minecraft:moss_block" if ((ddx + ddz) % 2 == 0) else "minecraft:grass_block[snowy=false]")
            if dist > 4.2 and random.random() < 0.5:
                put(wx, top + 1, wz, "minecraft:pink_petals[facing=north,flower_amount=3]")

# Gnarled Giant Bonsai Cherry Tree on Islet 1!
for dy in range(1, 7):
    tx = ISL1_X + (1 if dy >= 4 else 0)
    put(tx, G + 2 + dy, ISL1_Z, "minecraft:cherry_log[axis=y]")
    if dy <= 3:
        put(ISL1_X - 1, G + 2 + dy, ISL1_Z, "minecraft:cherry_log[axis=y]")
for bx, by, bz, rx, ry in [
    (ISL1_X + 1, G + 9, ISL1_Z, 4.5, 2.5),
    (ISL1_X - 2, G + 8, ISL1_Z + 2, 3.5, 2.2),
    (ISL1_X + 3, G + 8, ISL1_Z - 2, 3.2, 2.0),
    (ISL1_X, G + 10, ISL1_Z + 1, 3.0, 2.0),
]:
    for ddx in range(-5, 6):
        for ddy in range(-3, 4):
            for ddz in range(-5, 6):
                if (ddx / rx) ** 2 + (ddy / ry) ** 2 + (ddz / rx) ** 2 <= 1.0:
                    if get(bx + ddx, by + ddy, bz + ddz) is None:
                        put(bx + ddx, by + ddy, bz + ddz, "minecraft:cherry_leaves[persistent=true]")
# Hanging warm lanterns from the bonsai cherry overhanging the glowing water!
for lx, ly, lz in [(ISL1_X + 4, G + 6, ISL1_Z), (ISL1_X - 3, G + 6, ISL1_Z + 2), (ISL1_X + 1, G + 6, ISL1_Z - 3)]:
    put(lx, ly, lz, "minecraft:lantern[hanging=true]")
# Zen Stone Lantern on Islet 1 shore
put(ISL1_X + 3, G + 2, ISL1_Z + 2, "minecraft:mossy_cobblestone_wall")
put(ISL1_X + 3, G + 3, ISL1_Z + 2, "minecraft:ochre_froglight")
put(ISL1_X + 3, G + 4, ISL1_Z + 2, "minecraft:mossy_cobblestone_slab[type=bottom]")

# Islet 2: South-East Bay of Pond (CX + 16, CZ + 16) — Cozy Reed & Campfire Sandbar
ISL2_X, ISL2_Z = CX + 16, CZ + 16
for ddx in range(-4, 5):
    for ddz in range(-4, 5):
        dist = math.hypot(ddx, ddz)
        if dist <= 3.8:
            wx, wz = ISL2_X + ddx, ISL2_Z + ddz
            top = G + (1 if dist <= 2.3 else 0)
            for fy in range(G - 4, top):
                put(wx, fy, wz, "minecraft:sand")
            put(wx, top, wz, "minecraft:sand" if dist > 2.2 else "minecraft:moss_block")
put(ISL2_X, G + 2, ISL2_Z, "minecraft:campfire[lit=true,signal_fire=false]")
for rdx, rdz in [(-2, 1), (-2, 2), (2, -1), (1, -2), (2, 1)]:
    for ry in range(1, 4):
        put(ISL2_X + rdx, G + ry, ISL2_Z + rdz, "minecraft:sugar_cane")

# Floating Glowing Lotus Blossoms across the pond!
for i in range(28):
    ang = i * (2.0 * math.pi / 28.0) + 0.15
    rad = random.uniform(10.0, 26.0)
    lx = int(round(CX + rad * math.cos(ang)))
    lz = int(round(CZ + rad * math.sin(ang)))
    if (lx, lz) not in pond_cells:
        continue
    if abs(lz - BRIDGE_Z) <= 5 or math.hypot(lx - ISL1_X, lz - ISL1_Z) < 7.5 or math.hypot(lx - ISL2_X, lz - ISL2_Z) < 5.5:
        continue
    put(lx, G + 1, lz, "minecraft:lily_pad")
    if i % 3 == 0:
        put(lx, G, lz, "minecraft:sea_pickle[pickles=3,waterlogged=true]")

# ===========================================================================
# 6. WINDING LANTERN-LIT RING PROMENADE TRAIL & FLOWERING PERGOLAS (r ~ 44..50)
# ===========================================================================
print("Laying winding lantern-lit ring promenade, benches & flowering pergolas...")
for step in range(360):
    ang = step * (2.0 * math.pi / 360.0)
    ri = inner_radius(ang)
    rp = pond_radius(ang)
    # Winding scenic promenade hugging the mid-valley ring!
    r_path = rp + (ri - rp) * 0.42 + 2.5 * math.sin(ang * 4.0)
    px_c = int(round(CX + r_path * math.cos(ang)))
    pz_c = int(round(CZ + r_path * math.sin(ang)))
    if is_reserved(px_c, pz_c, extra=-1.0):
        continue
    for ddx in (-1, 0, 1):
        for ddz in (-1, 0, 1):
            wx, wz = px_c + ddx, pz_c + ddz
            if (wx, wz) in pond_cells or is_reserved(wx, wz, extra=-1.5):
                continue
            sy = valley_surface.get((wx, wz))
            if sy is None:
                continue
            if (wx, wz) in creek_cells:
                # Cozy wooden mini-bridge planks over waterfall creeks!
                put(wx, G + 1, wz, "minecraft:oak_planks")
            else:
                put(wx, sy, wz, "minecraft:dirt_path" if ((wx + wz) % 3 != 0) else "minecraft:mossy_cobblestone")
                # Clear flowers/grass right on the path
                put(wx, sy + 1, wz, "minecraft:air")

    # Warm arched lantern posts & benches along the ring promenade every ~20 degrees!
    if step % 20 == 10:
        r_lamp = r_path + 2.8
        lx = int(round(CX + r_lamp * math.cos(ang)))
        lz = int(round(CZ + r_lamp * math.sin(ang)))
        if (lx, lz) not in pond_cells and (lx, lz) not in creek_cells and not is_reserved(lx, lz):
            ly = valley_surface.get((lx, lz))
            if ly:
                put(lx, ly + 1, lz, "minecraft:mossy_stone_brick_wall")
                put(lx, ly + 2, lz, "minecraft:spruce_fence")
                put(lx, ly + 3, lz, "minecraft:spruce_fence")
                put(lx, ly + 4, lz, "minecraft:lantern[hanging=false]")

# Two Romantic Flowering Cherry & Azalea Pergola Arches over the North & South Promenade!
for p_ang in (-math.pi / 2 + 0.35, math.pi / 2 - 0.32):
    ri = inner_radius(p_ang)
    rp = pond_radius(p_ang)
    r_p = rp + (ri - rp) * 0.42 + 2.5 * math.sin(p_ang * 4.0)
    px_0 = int(round(CX + r_p * math.cos(p_ang)))
    pz_0 = int(round(CZ + r_p * math.sin(p_ang)))
    sy = valley_surface.get((px_0, pz_0), G + 1)
    if (px_0, pz_0) not in creek_cells and not is_reserved(px_0, pz_0):
        for off_x in (-3, 0, 3):
            for off_z in (-2, 2):
                for dy in range(1, 5):
                    put(px_0 + off_x, sy + dy, pz_0 + off_z, "minecraft:stripped_spruce_log[axis=y]")
        for ddx in range(-4, 5):
            for ddz in range(-2, 3):
                put(px_0 + ddx, sy + 5, pz_0 + ddz, "minecraft:spruce_slab[type=bottom]" if (ddx % 2 == 0 or abs(ddz) == 2) else "minecraft:cherry_leaves[persistent=true]")
                if (ddx + ddz) % 2 == 0:
                    put(px_0 + ddx, sy + 6, pz_0 + ddz, "minecraft:flowering_azalea_leaves[persistent=true]")
        put(px_0, sy + 4, pz_0, "minecraft:lantern[hanging=true]")
        put(px_0 - 3, sy + 4, pz_0, "minecraft:lantern[hanging=true]")
        put(px_0 + 3, sy + 4, pz_0, "minecraft:lantern[hanging=true]")

# ===========================================================================
# 7. 6 GIANT ANCIENT MOTHER TREES + 45+ DENSE MULTI-LAYERED GROVE TREES!
# ===========================================================================
print("Planting 6 Giant Ancient Mother Trees & 45+ lush valley grove trees...")


def build_giant_mother_tree(tx, ty, tz, kind="cherry"):
    log_st = "minecraft:cherry_log[axis=y]" if kind == "cherry" else "minecraft:oak_log[axis=y]"
    leaf_a = "minecraft:cherry_leaves[persistent=true]" if kind == "cherry" else "minecraft:oak_leaves[persistent=true]"
    leaf_b = "minecraft:cherry_leaves[persistent=true]" if kind == "cherry" else "minecraft:flowering_azalea_leaves[persistent=true]"

    # Massive gnarled 2x2 trunk with buttress roots (11-13 blocks tall!)
    trunk_h = random.randint(10, 12)
    for dy in range(1, trunk_h + 1):
        for ddx in (0, 1):
            for ddz in (0, 1):
                put(tx + ddx, ty + dy, tz + ddz, log_st)
    # Buttress roots
    for rdx, rdz in [(-1, 0), (-1, 1), (2, 0), (2, 1), (0, -1), (1, -1), (0, 2), (1, 2)]:
        put(tx + rdx, ty + 1, tz + rdz, log_st)
        if random.random() < 0.6:
            put(tx + rdx, ty + 2, tz + rdz, log_st)

    # Wide majestic sprawling canopy (radius ~7-8 blocks!)
    top_y = ty + trunk_h
    canopy_blobs = [
        (tx, top_y + 2, tz, 5.5, 3.2),
        (tx + 4, top_y + 1, tz + 2, 4.2, 2.6),
        (tx - 3, top_y + 1, tz - 2, 4.2, 2.6),
        (tx + 2, top_y + 1, tz - 4, 3.8, 2.5),
        (tx - 2, top_y + 1, tz + 4, 3.8, 2.5),
    ]
    for bx, by, bz, rx, ry in canopy_blobs:
        irx, iry = int(math.ceil(rx)), int(math.ceil(ry))
        for ddx in range(-irx, irx + 1):
            for ddy in range(-iry, iry + 1):
                for ddz in range(-irx, irx + 1):
                    if (ddx / rx) ** 2 + (ddy / ry) ** 2 + (ddz / rx) ** 2 <= 1.0:
                        if get(bx + ddx, by + ddy, bz + ddz) is None:
                            put(bx + ddx, by + ddy, bz + ddz, leaf_a if ((ddx + ddy + ddz) % 3 != 0) else leaf_b)
    # Warm hanging lanterns & glowing golden berry vines dripping from the giant canopy!
    for lx, lz in [(tx + 4, tz + 2), (tx - 3, tz - 2), (tx + 2, tz - 4), (tx - 2, tz + 4)]:
        put(lx, top_y - 2, lz, "minecraft:lantern[hanging=true]")
    for vx, vz in [(tx + 3, tz - 1), (tx - 2, tz + 2), (tx + 1, tz + 4)]:
        for vdy in range(2, 6):
            put(vx, top_y - vdy, vz, "minecraft:cave_vines[berries=true]" if vdy == 5 else "minecraft:cave_vines_plant[berries=true]")


def build_grove_tree(tx, ty, tz, kind):
    if kind == "cherry":
        h = random.randint(5, 7)
        for dy in range(1, h + 1):
            put(tx, ty + dy, tz, "minecraft:cherry_log[axis=y]")
        for ddx in range(-3, 4):
            for ddy in range(-1, 3):
                for ddz in range(-3, 4):
                    if (ddx / 3.3) ** 2 + (ddy / 2.1) ** 2 + (ddz / 3.3) ** 2 <= 1.0:
                        if get(tx + ddx, ty + h + ddy, tz + ddz) is None:
                            put(tx + ddx, ty + h + ddy, tz + ddz, "minecraft:cherry_leaves[persistent=true]")
        if random.random() < 0.45:
            put(tx + 2, ty + h - 2, tz, "minecraft:lantern[hanging=true]")
    elif kind == "birch":
        h = random.randint(6, 8)
        for dy in range(1, h + 1):
            put(tx, ty + dy, tz, "minecraft:birch_log[axis=y]")
        for ddx in range(-2, 3):
            for ddy in range(-1, 3):
                for ddz in range(-2, 3):
                    if (ddx / 2.5) ** 2 + (ddy / 2.0) ** 2 + (ddz / 2.5) ** 2 <= 1.0:
                        if get(tx + ddx, ty + h + ddy, tz + ddz) is None:
                            put(tx + ddx, ty + h + ddy, tz + ddz, "minecraft:birch_leaves[persistent=true]")
    elif kind == "spruce":
        h = random.randint(8, 11)
        for dy in range(1, h + 1):
            put(tx, ty + dy, tz, "minecraft:spruce_log[axis=y]")
        for dy in range(3, h + 2):
            rad = 0 if dy == h + 1 else max(1, int(round((h + 2 - dy) * 0.35)))
            for ddx in range(-rad, rad + 1):
                for ddz in range(-rad, rad + 1):
                    if abs(ddx) + abs(ddz) <= rad + (1 if rad >= 2 else 0):
                        if get(tx + ddx, ty + dy, tz + ddz) is None:
                            put(tx + ddx, ty + dy, tz + ddz, "minecraft:spruce_leaves[persistent=true]")
    else:
        # Lush Flowering Azalea / Oak
        h = random.randint(5, 7)
        for dy in range(1, h + 1):
            put(tx, ty + dy, tz, "minecraft:oak_log[axis=y]")
        for ddx in range(-3, 4):
            for ddy in range(-1, 3):
                for ddz in range(-3, 4):
                    if (ddx / 3.0) ** 2 + (ddy / 2.0) ** 2 + (ddz / 3.0) ** 2 <= 1.0:
                        if get(tx + ddx, ty + h + ddy, tz + ddz) is None:
                            lf = "minecraft:flowering_azalea_leaves[persistent=true]" if ((ddx + ddy + ddz) % 3 == 0) else "minecraft:azalea_leaves[persistent=true]"
                            put(tx + ddx, ty + h + ddy, tz + ddz, lf)


# 6 Giant Ancient Mother Trees anchoring the valley perimeter!
MOTHER_SLOTS = [
    (-56, -24, "cherry"),
    (-12, -64, "oak"),
    (56, -16, "cherry"),
    (58, 22, "oak"),
    (12, 62, "cherry"),
    (-52, 34, "oak"),
]
for mdx, mdz, mkind in MOTHER_SLOTS:
    mx, mz = CX + mdx, CZ + mdz
    if not is_reserved(mx, mz, extra=3.5) and (mx, mz) not in pond_cells and (mx, mz) not in creek_cells:
        sy = valley_surface.get((mx, mz))
        if sy:
            build_giant_mother_tree(mx, sy, mz, kind=mkind)
            reserved_zones.append((mx, mz, 6.0))

# 85 Multi-Layered Grove Tree attempts (clustering richly near the cliff base & cozy glades!)
placed_trees = []
for i in range(85):
    ang = i * (2.0 * math.pi / 85.0) + random.uniform(-0.04, 0.04)
    ri = inner_radius(ang)
    rp = pond_radius(ang)
    frac = random.choice([0.18, 0.28, 0.62, 0.74, 0.84, 0.90])
    r_t = rp + (ri - rp) * frac
    tx = int(round(CX + r_t * math.cos(ang)))
    tz = int(round(CZ + r_t * math.sin(ang)))
    if (tx, tz) in pond_cells or (tx, tz) in creek_cells or is_reserved(tx, tz, extra=1.5):
        continue
    if any(math.hypot(tx - ptx, tz - ptz) < 6.5 for ptx, ptz in placed_trees):
        continue
    sy = valley_surface.get((tx, tz))
    if sy is None:
        continue
    kind = random.choice(["cherry", "cherry", "azalea", "birch", "spruce"])
    build_grove_tree(tx, sy, tz, kind)
    placed_trees.append((tx, tz))

# ===========================================================================
# 8. MOSSY BOULDERS, MUSHROOM RINGS, BERRY BUSHES & WARM FIREFLY LIGHTS!
# ===========================================================================
print("Adding mossy boulder clusters, berry bushes, glowing mushrooms & firefly lights...")
for i in range(28):
    ang = i * (2.0 * math.pi / 28.0) + 0.11
    ri = inner_radius(ang)
    rp = pond_radius(ang)
    r_b = rp + (ri - rp) * random.uniform(0.15, 0.82)
    bx = int(round(CX + r_b * math.cos(ang)))
    bz = int(round(CZ + r_b * math.sin(ang)))
    if (bx, bz) in pond_cells or (bx, bz) in creek_cells or is_reserved(bx, bz, extra=1.5):
        continue
    sy = valley_surface.get((bx, bz))
    if sy is None:
        continue
    if i % 3 == 0:
        # Mossy boulder cluster + warm hidden glow!
        put(bx, sy + 1, bz, "minecraft:mossy_cobblestone")
        put(bx + 1, sy + 1, bz, "minecraft:cobblestone")
        put(bx, sy + 1, bz + 1, "minecraft:moss_block")
        put(bx, sy + 2, bz, "minecraft:mossy_cobblestone_slab[type=bottom]")
        put(bx + 1, sy + 2, bz, "minecraft:lantern[hanging=false]")
    elif i % 3 == 1:
        # Cozy lush bush & sweet berry clump with warm firefly froglight under moss carpet!
        put(bx, sy, bz, "minecraft:ochre_froglight")
        put(bx, sy + 1, bz, "minecraft:moss_carpet")
        for ddx, ddz in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
            if get(bx + ddx, sy + 1, bz + ddz) is None:
                put(bx + ddx, sy + 1, bz + ddz, "minecraft:flowering_azalea_leaves[persistent=true]" if (ddx == 0) else "minecraft:sweet_berry_bush[age=3]")
    else:
        # Warm glowing fairy-ring mushroom & flower cluster!
        put(bx, sy, bz, "minecraft:ochre_froglight")
        put(bx, sy + 1, bz, "minecraft:moss_carpet")
        for ddx, ddz in [(-1, -1), (1, -1), (-1, 1), (1, 1)]:
            if get(bx + ddx, sy + 1, bz + ddz) is None:
                put(bx + ddx, sy + 1, bz + ddz, "minecraft:red_mushroom" if (ddx > 0) else "minecraft:brown_mushroom")

# Export JSON + Preview!
items = sorted(blocks.items(), key=lambda kv: (kv[0][1], kv[0][2], kv[0][0]))
out_list = [{"pos": [x, y, z], "state": s} for (x, y, z), s in items]

out_json = r"c:\Users\remix\Desktop\project\mcp-builder\sanctuary_enrich.json"
with open(out_json, "w", encoding="utf-8") as f:
    json.dump(out_list, f)

print(f"Exported {len(out_list)} enrichment blocks to {out_json}")

# Generate top-down valley preview PNG
try:
    from PIL import Image

    W = 180
    img = Image.new("RGB", (W, W), (25, 30, 35))
    px = img.load()

    # Draw base valley (water + grass)
    for (x, z), sy in valley_surface.items():
        ix, iz = x - (CX - 90), z - (CZ - 90)
        if 0 <= ix < W and 0 <= iz < W:
            if (x, z) in pond_cells or (x, z) in creek_cells:
                px[ix, iz] = (55, 165, 200)
            else:
                px[ix, iz] = (82, 145, 68)

    # Overlay top new enrichment blocks
    top_new = {}
    for (x, y, z), st in blocks.items():
        if st == "minecraft:air":
            continue
        if (x, z) not in top_new or y > top_new[(x, z)][0]:
            top_new[(x, z)] = (y, st)

    for (x, z), (y, st) in top_new.items():
        ix, iz = x - (CX - 90), z - (CZ - 90)
        if 0 <= ix < W and 0 <= iz < W:
            if "cherry_leaves" in st:
                col = (245, 168, 202)
            elif "spruce_leaves" in st:
                col = (40, 88, 50)
            elif "birch_leaves" in st:
                col = (140, 195, 95)
            elif "azalea" in st or "oak_leaves" in st:
                col = (98, 178, 82)
            elif "wheat" in st or "sunflower" in st or "hay" in st:
                col = (235, 198, 72)
            elif "glass" in st:
                col = (180, 225, 240)
            elif "spruce" in st or "dark_oak" in st or "oak" in st or "birch" in st:
                col = (150, 98, 56)
            elif "dirt_path" in st or "cobblestone" in st or "stone_bricks" in st:
                col = (165, 148, 118)
            elif "lantern" in st or "campfire" in st or "froglight" in st or "jack" in st:
                col = (255, 215, 85)
            else:
                col = (120, 175, 95)
            px[ix, iz] = col

    out_png = r"c:\Users\remix\Desktop\project\mcp-builder\sanctuary_enrich_preview.png"
    img.save(out_png)
    print(f"Saved preview to {out_png}")
except Exception as e:
    print(f"Preview skipped: {e}")
