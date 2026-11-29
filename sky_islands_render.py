#!/usr/bin/env python3
"""Rough voxel splat renderer for sky_islands_gen previews (painter's algorithm)."""
import math
import os

import numpy as np
from PIL import Image, ImageDraw

COL = {
    'grass_block': (104, 166, 64), 'dirt': (134, 96, 67), 'coarse_dirt': (119, 85, 59), 'rooted_dirt': (144, 104, 77),
    'podzol': (110, 80, 40), 'dirt_path': (160, 130, 75), 'mud': (60, 57, 61), 'clay': (160, 166, 179),
    'sand': (219, 207, 163), 'gravel': (131, 127, 126), 'stone': (125, 125, 125), 'andesite': (136, 136, 137),
    'tuff': (108, 109, 102), 'granite': (149, 103, 85), 'calcite': (223, 224, 220), 'cobblestone': (122, 122, 122),
    'mossy_cobblestone': (104, 121, 80), 'mossy_stone_bricks': (115, 121, 105), 'moss_block': (89, 109, 45),
    'deepslate': (80, 80, 82), 'cobbled_deepslate': (77, 77, 80), 'dripstone_block': (134, 107, 92),
    'cherry_leaves': (233, 176, 200), 'cherry_log': (60, 36, 48), 'cherry_wood': (60, 36, 48),
    'oak_leaves': (72, 140, 42), 'birch_leaves': (128, 167, 85), 'oak_log': (109, 85, 50), 'oak_wood': (109, 85, 50),
    'birch_log': (215, 212, 205), 'azalea_leaves': (95, 125, 45), 'flowering_azalea_leaves': (150, 125, 120),
    'mangrove_roots': (80, 62, 40), 'shroomlight': (240, 150, 70), 'bee_nest': (205, 165, 75),
    'water': (63, 118, 228),
    'poppy': (210, 30, 30), 'dandelion': (245, 220, 40), 'golden_dandelion': (250, 200, 30),
    'cornflower': (70, 100, 220), 'allium': (185, 110, 225), 'azure_bluet': (225, 230, 240),
    'oxeye_daisy': (240, 240, 225), 'red_tulip': (215, 50, 40), 'orange_tulip': (240, 130, 40),
    'white_tulip': (240, 240, 240), 'pink_tulip': (240, 170, 200), 'lily_of_the_valley': (235, 240, 235),
    'blue_orchid': (40, 165, 225), 'wildflowers': (245, 225, 90), 'pink_petals': (240, 170, 200),
    'sunflower': (250, 200, 30), 'lilac': (200, 150, 220), 'rose_bush': (195, 30, 40), 'peony': (230, 160, 210),
    'pitcher_plant': (90, 150, 180), 'torchflower': (240, 140, 40), 'short_grass': (95, 155, 60),
    'tall_grass': (95, 155, 60), 'fern': (80, 140, 60), 'large_fern': (80, 140, 60), 'bush': (90, 140, 60),
    'firefly_bush': (85, 115, 60), 'leaf_litter': (165, 125, 65), 'moss_carpet': (89, 109, 45),
    'vine': (60, 120, 40), 'hanging_roots': (165, 120, 95), 'cave_vines': (75, 115, 40),
    'cave_vines_plant': (75, 115, 40), 'glow_lichen': (115, 150, 130), 'spore_blossom': (215, 95, 175),
    'pointed_dripstone': (134, 107, 92), 'lily_pad': (40, 125, 40), 'sugar_cane': (140, 190, 100),
    'seagrass': (50, 120, 60), 'sea_pickle': (110, 120, 50), 'big_dripleaf': (95, 155, 50),
    'brown_mushroom': (150, 110, 80), 'red_mushroom': (200, 40, 40), 'azalea': (95, 125, 45),
    'flowering_azalea': (160, 120, 140),
}
NONFULL = set("""short_grass tall_grass fern large_fern dandelion golden_dandelion poppy blue_orchid allium
azure_bluet red_tulip orange_tulip white_tulip pink_tulip oxeye_daisy cornflower lily_of_the_valley torchflower
sunflower lilac rose_bush peony pitcher_plant wildflowers pink_petals leaf_litter bush firefly_bush moss_carpet
vine glow_lichen hanging_roots cave_vines cave_vines_plant pointed_dripstone spore_blossom lily_pad sugar_cane
seagrass tall_seagrass sea_pickle small_dripleaf big_dripleaf big_dripleaf_stem brown_mushroom red_mushroom
azalea flowering_azalea water""".split())


def bid(st):
    return st.split("[")[0].replace("minecraft:", "")


def color(st):
    b = bid(st)
    if b in ('cave_vines', 'cave_vines_plant') and 'berries=true' in st:
        return (235, 170, 60)
    if b in COL:
        return COL[b]
    if b.endswith('_ore'):
        return (125, 125, 125) if not b.startswith('deepslate') else (80, 80, 82)
    return (128, 128, 128)


def prepare(full):
    occ = set(k for k, s in full.items() if bid(s) not in NONFULL)
    rows = []
    for (x, y, z), s in full.items():
        b = bid(s)
        if b in NONFULL:
            kind = 2 if b == 'water' else 1
            if kind == 2 and (x, y + 1, z) in full and bid(full[(x, y + 1, z)]) == 'water':
                # only water surface + sides
                side = any(((x + dx, y, z + dz) not in full) for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)))
                if not side:
                    continue
            ex = (1, 1, 1, 1, 1, 1)
        else:
            kind = 0
            ex = ((x, y + 1, z) not in occ, (x, y - 1, z) not in occ, (x + 1, y, z) not in occ,
                  (x - 1, y, z) not in occ, (x, y, z + 1) not in occ, (x, y, z - 1) not in occ)
            if not any(ex):
                continue
        c = color(s)
        grass = 1 if b == 'grass_block' else 0
        rows.append((x, y, z, kind, grass) + ex + c)
    return np.array(rows, dtype=np.float64)


def render(arr, path, eye, yaw, pitch, fovy=70, W=1400, H=800, sky=(150, 192, 236)):
    yr, pr = math.radians(yaw), math.radians(pitch)
    f = np.array([-math.sin(yr) * math.cos(pr), -math.sin(pr), math.cos(yr) * math.cos(pr)])
    r = np.array([-math.cos(yr), 0.0, -math.sin(yr)])
    u = np.cross(r, f)
    F = (H / 2) / math.tan(math.radians(fovy / 2))
    E = np.array(eye, dtype=np.float64)
    P = arr[:, 0:3] + 0.5 - E
    depth = P @ f
    sx = W / 2 + (P @ r) / np.maximum(depth, 1e-3) * F
    sy = H / 2 - (P @ u) / np.maximum(depth, 1e-3) * F
    size = F / np.maximum(depth, 1e-3)
    ok = (depth > 0.4) & (sx > -size) & (sx < W + size) & (sy > -size) & (sy < H + size)
    idx = np.nonzero(ok)[0]
    idx = idx[np.argsort(-depth[idx])]
    img = Image.new("RGB", (W, H), sky)
    d = ImageDraw.Draw(img)
    # sky gradient + ground plane below the horizon
    hy = H / 2 - F * math.tan(pr)
    for yy in range(H):
        if yy < hy:
            t = max(0.0, min(1.0, yy / max(1, hy)))
            col = tuple(int(sky[i] * (0.82 + 0.18 * t)) for i in range(3))
        else:
            t = min(1.0, (yy - hy) / (H * 0.6))
            col = (int(120 + 10 * t), int(160 + 20 * t), int(95 + 5 * t))
        d.line([(0, yy), (W, yy)], fill=col)
    ey = eye[1]
    ex, ez = eye[0], eye[2]
    for i in idx:
        x, y, z, kind, grass = arr[i, 0:5]
        top, bot, east, west, south, north = arr[i, 5:11]
        c = arr[i, 11:14]
        s = size[i]
        if kind == 0:
            shade = 0.0
            if top and ey > y + 1.0:
                shade = 1.0
            if south and ez > z + 1.0:
                shade = max(shade, 0.84)
            if north and ez < z:
                shade = max(shade, 0.84)
            if east and ex > x + 1.0:
                shade = max(shade, 0.70)
            if west and ex < x:
                shade = max(shade, 0.70)
            if bot and ey < y:
                shade = max(shade, 0.50)
            if shade == 0.0:
                continue
            if grass and shade < 1.0:
                c = np.array((122, 120, 70))
            k = 1.15
        elif kind == 1:
            shade = 0.95
            k = 0.62
        else:
            shade = 0.9
            k = 1.1
        n = 0.93 + 0.14 * (((int(x) * 73856093) ^ (int(y) * 19349663) ^ (int(z) * 83492791)) % 97) / 97.0
        dist = depth[i]
        fog = min(0.55, dist / 900.0)
        col = c * shade * n * (1 - fog) + np.array(sky) * fog
        col = tuple(int(max(0, min(255, v))) for v in col)
        h = max(0.6, s * k / 2)
        cx, cy = sx[i], sy[i]
        if kind == 1:
            cy += s * 0.2
        d.rectangle([cx - h, cy - h, cx + h, cy + h], fill=col)
    img.save(path)


def topdown(full, path, scale=3):
    xs = [k[0] for k in full]
    zs = [k[2] for k in full]
    x0, x1, z0, z1 = min(xs), max(xs), min(zs), max(zs)
    best = {}
    for (x, y, z), s in full.items():
        k = (x, z)
        if k not in best or y > best[k][0]:
            best[k] = (y, s)
    img = Image.new("RGB", ((x1 - x0 + 1) * scale, (z1 - z0 + 1) * scale), (120, 160, 95))
    d = ImageDraw.Draw(img)
    for (x, z), (y, s) in best.items():
        c = np.array(color(s), dtype=float) * (0.75 + 0.25 * min(1.0, max(0.0, (y - 150) / 70.0)))
        c = tuple(int(min(255, v)) for v in c)
        X = (x - x0) * scale
        Z = (z - z0) * scale
        d.rectangle([X, Z, X + scale - 1, Z + scale - 1], fill=c)
    img.save(path)


VIEWS = [
    ("view_player", (-246, 174.6, 569), 6, -12),
    ("view_player_high", (-246, 200, 560), 4, 12),
    ("view_far_north", (-240, 215, 455), 0, 12),
    ("view_west", (-440, 205, 615), -90, 8),
    ("view_east", (-120, 205, 605), 90, 6),
    ("view_below", (-250, 150, 560), 0, -24),
    ("view_ne_high", (-130, 240, 500), 45, 22),
]


def render_all(full, out, views=None):
    arr = prepare(full)
    print("render voxels:", len(arr))
    for name, eye, yaw, pitch in (views or VIEWS):
        p = os.path.join(out, name + ".png")
        render(arr, p, eye, yaw, pitch)
        print("wrote", p)
    topdown(full, os.path.join(out, "view_top.png"))
