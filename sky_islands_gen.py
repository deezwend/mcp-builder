#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Huzur Adalari (Peace Islands) - floating sky-island archipelago generator.

Request 2026-11-28: "onunde bulundugum yere devasa bir sky island insa et komsu
adalari olsun dogal, cicekli bocekli agacli huzurlu adalar olsun".
Player stood at (-246, 173, 569) facing south; ground is flat plains grass y137.

Keep-out boxes (checked with get_terrain heightmap):
  * solar system orrery  X -381..-145  Y 146..183  Z 676..912  -> everything Z <= 668
  * other structure      X -157..-131  Z 600..637  up to y169   -> islands X <= -165 there
  * wall to the north    Z 520..527 (behind the player)

Islands
  M   main island  centre (-246, 628) ~110 x 72, top y191, underside to y148, hill + giant cherry tree,
      spring knoll fed by N1's waterfall, brook, pond, outlet waterfall onto N2
  N1  high island NW (top 214) with a pool whose waterfall falls into M's spring
  N2  low wetland island W (top 164) catching M's waterfall in its lily pond
  N3  bee island NE (top 198) with a big old oak full of bee nests, root bridge to M
  N4  cherry spire W (top 202) - lone cherry on a tall rock needle, stepping stones from M
  a*  islets, t* floating rocks

Output (sky_out/):  pass files for place_blocks (all sent with a replace filter so
nothing existing is ever overwritten), plan.json (order), entities.json, previews.
"""
import json
import math
import os
import random
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "sky_out")
os.makedirs(OUT, exist_ok=True)
RR = random.Random(20261128)


# ------------------------------------------------------------------ noise
def _h2(ix, iz, s):
    h = (ix * 374761393 + iz * 668265263 + s * 982451653) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    h ^= h >> 16
    return h / 4294967295.0


def _h3(ix, iy, iz, s):
    h = (ix * 374761393 + iy * 1103515245 + iz * 668265263 + s * 982451653) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    h ^= h >> 16
    return h / 4294967295.0


def _sm(t):
    return t * t * (3 - 2 * t)


def vn2(x, z, s=0):
    ix, iz = math.floor(x), math.floor(z)
    fx, fz = _sm(x - ix), _sm(z - iz)
    a = _h2(ix, iz, s)
    b = _h2(ix + 1, iz, s)
    c = _h2(ix, iz + 1, s)
    d = _h2(ix + 1, iz + 1, s)
    top = a + (b - a) * fx
    bot = c + (d - c) * fx
    return top + (bot - top) * fz


def fbm2(x, z, s=0, octaves=4):
    tot = 0.0
    amp = 1.0
    f = 1.0
    norm = 0.0
    for o in range(octaves):
        tot += amp * vn2(x * f, z * f, s + 17 * o)
        norm += amp
        amp *= 0.5
        f *= 2.03
    return tot / norm


def rnd(x, y, z, s):
    return _h3(x, y, z, s)


# ------------------------------------------------------------------ block store
B = {}            # (x,y,z) -> state         (everything except water)
P = {}            # (x,y,z) -> pass name
WATER = set()     # water source cells
RESERVED = {}     # (x,z) -> (ylo, yhi)  must stay air (waterfall columns)
HANG = defaultdict(dict)   # layer -> {pos: state}   (top-down chains)
HANG_SET = set()
AQUA_W = {}       # in-water plants (replace water)
AQUA_A = {}       # lily pads / cane level 1 (replace air)
CANE = defaultdict(dict)   # level -> {pos: state}
NESTS = []        # (x,y,z,facing)
FROG_SPOTS = []
TRUNKS = defaultdict(list)  # kind -> [(x,z)]

NONFULL_IDS = set("""short_grass tall_grass fern large_fern dandelion golden_dandelion poppy blue_orchid allium
azure_bluet red_tulip orange_tulip white_tulip pink_tulip oxeye_daisy cornflower lily_of_the_valley torchflower
sunflower lilac rose_bush peony pitcher_plant wildflowers pink_petals leaf_litter bush firefly_bush moss_carpet
vine glow_lichen hanging_roots cave_vines cave_vines_plant pointed_dripstone spore_blossom lily_pad sugar_cane
seagrass tall_seagrass sea_pickle small_dripleaf big_dripleaf big_dripleaf_stem brown_mushroom red_mushroom
azalea flowering_azalea""".split())
SOIL = {"grass_block", "dirt", "coarse_dirt", "rooted_dirt", "podzol", "moss_block", "mud"}
DIRS = {"north": (0, -1), "south": (0, 1), "west": (-1, 0), "east": (1, 0)}
OPP = {"north": "south", "south": "north", "east": "west", "west": "east"}
FACINGS = ["north", "south", "east", "west"]


def bid(st):
    return st.split("[")[0].split("{")[0].replace("minecraft:", "")


def is_full(st):
    return bid(st) not in NONFULL_IDS


def res(x, y, z):
    r = RESERVED.get((x, z))
    return r is not None and r[0] <= y <= r[1]


KEEP = set()      # cells that must stay air (in front of bee nests)


def empty(x, y, z):
    k = (x, y, z)
    return k not in B and k not in WATER and k not in HANG_SET and k not in KEEP and not res(x, y, z)


def put(x, y, z, st, ps="solid", force=False):
    k = (x, y, z)
    if res(x, y, z) or k in WATER:
        return False
    if k in B and not force:
        return False
    B[k] = st
    P[k] = ps
    return True


def mc(name):
    return name if name.startswith("minecraft:") else "minecraft:" + name


# ------------------------------------------------------------------ geometry helpers
def line3(p0, p1):
    """6-connected voxel line between two float points."""
    x0, y0, z0 = p0
    x1, y1, z1 = p1
    n = int(max(abs(x1 - x0), abs(y1 - y0), abs(z1 - z0)) * 2) + 1
    out = []
    prev = None
    for i in range(n + 1):
        t = i / n
        c = (int(round(x0 + (x1 - x0) * t)), int(round(y0 + (y1 - y0) * t)), int(round(z0 + (z1 - z0) * t)))
        if prev is None:
            out.append(c)
        elif c != prev:
            cx, cy, cz = prev
            while cy != c[1]:
                cy += 1 if c[1] > cy else -1
                out.append((cx, cy, cz))
            while cx != c[0]:
                cx += 1 if c[0] > cx else -1
                out.append((cx, cy, cz))
            while cz != c[2]:
                cz += 1 if c[2] > cz else -1
                out.append((cx, cy, cz))
        prev = c
    return out


def raster4(pts):
    """4-connected 2D raster of a polyline of float (x,z) points."""
    cells = []
    prev = None
    for i in range(len(pts) - 1):
        (xa, za), (xb, zb) = pts[i], pts[i + 1]
        n = int(max(abs(xb - xa), abs(zb - za)) * 3) + 1
        for k in range(n + 1):
            t = k / n
            c = (int(round(xa + (xb - xa) * t)), int(round(za + (zb - za) * t)))
            if prev is None:
                cells.append(c)
            elif c != prev:
                if c[0] != prev[0] and c[1] != prev[1]:
                    cells.append((c[0], prev[1]))
                cells.append(c)
            prev = c
    out = []
    seen = set()
    for c in cells:
        if c not in seen:
            seen.add(c)
            out.append(c)
    return out


def dist_to_polyline(x, z, pts):
    best = 1e9
    for i in range(len(pts) - 1):
        (ax, az), (bx, bz) = pts[i], pts[i + 1]
        vx, vz = bx - ax, bz - az
        L2 = vx * vx + vz * vz
        t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((x - ax) * vx + (z - az) * vz) / L2))
        px, pz = ax + vx * t, az + vz * t
        best = min(best, math.hypot(x - px, z - pz))
    return best


# ------------------------------------------------------------------ islands
class Island:
    def __init__(self, name, cx, cz, rx, rz, top, seed, edge=0.12, rim=4.0, cones=(),
                 terrain=None, bot_min=146, zmax=668, kind="small"):
        self.name = name
        self.cx, self.cz, self.rx, self.rz = cx, cz, rx, rz
        self.top = top
        self.seed = seed
        self.edge = edge
        self.rim = rim
        self.cones = list(cones)
        self.terrain = terrain
        self.bot_min = bot_min
        self.zmax = zmax
        self.kind = kind
        self.cols = {}
        self.force_in = set()
        self.force_out = set()
        self.flat = set()
        self.water = {}     # (x,z) -> water level (water fills top+1..level)
        self.surf = {}      # (x,z) -> surface block override
        self.lowest = top

    def dnorm(self, x, z):
        u = x - self.cx
        v = z - self.cz
        a = math.atan2(v / self.rz, u / self.rx)
        ca, sa = math.cos(a), math.sin(a)
        bf = (1 + self.edge * (2 * fbm2(ca * 1.6 + 7.3, sa * 1.6 + 2.1, self.seed, 3) - 1)
              + 0.035 * (2 * vn2(ca * 5.0 + 1.7, sa * 5.0 + 9.2, self.seed + 5) - 1))
        return math.hypot(u / self.rx, v / self.rz) / bf

    def gen(self):
        X0 = int(math.floor(self.cx - self.rx * 1.3)) - 2
        X1 = int(math.ceil(self.cx + self.rx * 1.3)) + 2
        Z0 = int(math.floor(self.cz - self.rz * 1.3)) - 2
        Z1 = int(math.ceil(self.cz + self.rz * 1.3)) + 2
        for x in range(X0, X1 + 1):
            for z in range(Z0, Z1 + 1):
                d = self.dnorm(x, z)
                inside = d < 1.0
                if (x, z) in self.force_in:
                    inside = True
                    d = min(d, 0.985)
                if (x, z) in self.force_out or z > self.zmax:
                    inside = False
                if inside:
                    self.cols[(x, z)] = self.column(x, z, d)
        # prune thin spikes of the outline
        for _ in range(2):
            kill = []
            for (x, z) in self.cols:
                if (x, z) in self.force_in:
                    continue
                n = sum(((x + dx, z + dz) in self.cols) for dx, dz in DIRS.values())
                if n <= 1:
                    kill.append((x, z))
            for k in kill:
                del self.cols[k]
        self.lowest = min(c[1] for c in self.cols.values())

    def column(self, x, z, d):
        u = x - self.cx
        v = z - self.cz
        t = self.top + (self.terrain(u, v, x, z) if self.terrain else 0.0)
        t += 0.9 * (fbm2(x * 0.11, z * 0.11, self.seed + 11, 2) - 0.5)
        if (x, z) not in self.flat and d > 0.84:
            t -= 2.0 * _sm(min(1.0, (d - 0.84) / 0.16))
        top = int(round(t))
        dep = 0.0
        for (du, dv, Rr, D, p) in self.cones:
            q = d if Rr is None else math.hypot(u - du, v - dv) / Rr
            if q < 1.0:
                dep = max(dep, D * (1.0 - q) ** p)
        n1 = fbm2(x * 0.06, z * 0.06, self.seed + 21, 3)
        n2 = fbm2(x * 0.21, z * 0.21, self.seed + 31, 2)
        dep *= 0.82 + 0.36 * n1
        dep += (n2 - 0.5) * 5.0 * min(1.0, dep / 6.0)
        ang = math.atan2(v, u)
        dep += 1.3 * math.sin(ang * 13 + 4 * n1) * min(1.0, dep / 10.0)
        rim_t = self.rim * (0.75 + 0.5 * fbm2(x * 0.15, z * 0.15, self.seed + 41, 2))
        rim_t *= 0.62 + 0.38 * min(1.0, (1.0 - d) / 0.12)
        allowed = self.top - rim_t - self.bot_min
        if dep > allowed * 0.86:
            dep = allowed * 0.86 + (dep - allowed * 0.86) * 0.35
        bot = int(round(self.top - rim_t - dep))
        bot = max(bot, self.bot_min)
        bot = min(bot, top - 2)
        return [top, bot, d]

    def top_at(self, x, z):
        c = self.cols.get((x, z))
        return None if c is None else c[0]


ISLANDS = []


def find_col(x, z, y_hint=None):
    """island + column containing (x,z) (closest top to y_hint)."""
    best = None
    for isl in ISLANDS:
        c = isl.cols.get((x, z))
        if c is not None:
            if best is None or (y_hint is not None and abs(c[0] - y_hint) < abs(best[1][0] - y_hint)):
                best = (isl, c)
    return best


# ------------------------------------------------------------------ water features
def carve_pool(isl, cx, cz, rad, level, depth, seed):
    cells = []
    for x in range(int(cx - rad - 3), int(cx + rad + 4)):
        for z in range(int(cz - rad - 3), int(cz + rad + 4)):
            if (x, z) not in isl.cols:
                continue
            a = math.atan2(z - cz, x - cx)
            rr = rad * (1 + 0.18 * (2 * fbm2(math.cos(a) * 1.3 + 3.1, math.sin(a) * 1.3 + 5.7, seed, 2) - 1))
            dd = math.hypot(x - cx, z - cz)
            if dd <= rr:
                f = 1 - (dd / rr) ** 2
                isl.cols[(x, z)][0] = level - 1 - int(round(depth * f))
                isl.water[(x, z)] = level
                cells.append((x, z))
    return cells


def carve_stream(isl, pts, start_level, end_level):
    cells = raster4(pts)
    lvl = start_level
    out = []
    for (x, z) in cells:
        if (x, z) not in isl.cols:
            raise SystemExit("stream leaves island at %s" % ((x, z),))
        if (x, z) in isl.water:
            lvl = min(lvl, isl.water[(x, z)])
            continue
        g = isl.cols[(x, z)][0]
        lvl = max(end_level, min(lvl, g - 1))
        isl.cols[(x, z)][0] = lvl - 1
        isl.water[(x, z)] = lvl
        out.append((x, z))
    return out


def make_banks(isl, cells, outflow=()):
    """every non-water 8-neighbour of a water column must reach the water level."""
    bad = []
    for (x, z) in cells:
        L = isl.water[(x, z)]
        for dx in (-1, 0, 1):
            for dz in (-1, 0, 1):
                n = (x + dx, z + dz)
                if n == (x, z) or n in isl.water or n in outflow:
                    continue
                c = isl.cols.get(n)
                if c is None:
                    if dx != 0 and dz != 0:
                        continue      # diagonal - water never flows there
                    bad.append(n)
                    continue
                if c[0] < L:
                    c[0] = L
    return bad


# ------------------------------------------------------------------ materials
def dirt_depth(isl, x, z):
    return 2 + int(round(2.2 * fbm2(x * 0.09, z * 0.09, isl.seed + 77, 2)))


def rock_mat(isl, x, y, z, frac, k, side, below):
    if not (side or below):
        return "minecraft:stone" if frac < 0.7 else "minecraft:deepslate"
    w = fbm2(x * 0.045, z * 0.045, isl.seed + 51, 2)
    band = math.floor((y + w * 7.0) / 2.6)
    hb = _h2(band, 7, isl.seed + 61)
    r = rnd(x, y, z, isl.seed + 71)
    if frac < 0.32:
        if hb < 0.56:
            m = "stone"
        elif hb < 0.80:
            m = "andesite"
        elif hb < 0.92:
            m = "tuff"
        else:
            m = "granite"
        mn = fbm2(x * 0.17 + y * 0.07, z * 0.17 - y * 0.05, isl.seed + 81, 2)
        if side and k <= 12 and mn > 0.60:
            m = "moss_block"
        elif r < 0.05:
            m = "mossy_cobblestone"
        elif r < 0.065:
            m = "cobblestone"
    elif frac < 0.68:
        if hb < 0.45:
            m = "stone"
        elif hb < 0.62:
            m = "tuff"
        elif hb < 0.80:
            m = "andesite"
        elif hb < 0.89:
            m = "calcite"
        else:
            m = "stone"
    else:
        if hb < 0.5:
            m = "deepslate"
        elif hb < 0.7:
            m = "cobbled_deepslate"
        elif hb < 0.88:
            m = "tuff"
        else:
            m = "deepslate"
    if m == "stone":
        if r > 0.988:
            m = "coal_ore"
        elif r > 0.982:
            m = "iron_ore"
        elif r > 0.977:
            m = "copper_ore"
    elif m == "deepslate":
        if r > 0.99:
            m = "deepslate_iron_ore"
        elif r > 0.984:
            m = "deepslate_copper_ore"
        elif r > 0.980:
            m = "deepslate_coal_ore"
    return "minecraft:" + m


def emit_island(isl):
    cols = isl.cols
    span = max(1, isl.top - isl.lowest)
    for (x, z), (top, bot, d) in cols.items():
        wl = isl.water.get((x, z))
        dd = dirt_depth(isl, x, z)
        for y in range(bot, top + 1):
            k = top - y
            frac = (isl.top - y) / span
            side = False
            for dx, dz in DIRS.values():
                n = cols.get((x + dx, z + dz))
                if n is None or y > n[0] or y < n[1]:
                    side = True
                    break
            below = (y == bot)
            if k == 0:
                st = isl.surf.get((x, z))
                if st is None:
                    if wl is not None:
                        st = "minecraft:dirt"
                    else:
                        st = "minecraft:grass_block"
            elif k <= dd:
                r = rnd(x, y, z, isl.seed + 91)
                cn = fbm2(x * 0.13, z * 0.13, isl.seed + 93, 2)
                if below:
                    st = "minecraft:rooted_dirt" if r < 0.6 else ("minecraft:coarse_dirt" if r < 0.75 else "minecraft:dirt")
                elif side and r < 0.18:
                    st = "minecraft:rooted_dirt"
                elif cn > 0.66 and side:
                    st = "minecraft:coarse_dirt"
                elif wl is not None and k <= 2:
                    st = "minecraft:clay" if r < 0.5 else "minecraft:dirt"
                else:
                    st = "minecraft:dirt"
            else:
                st = rock_mat(isl, x, y, z, frac, k, side, below)
                if below:
                    mb = fbm2(x * 0.12, z * 0.12, isl.seed + 95, 3)
                    r = rnd(x, y, z, isl.seed + 97)
                    if frac > 0.80 and r < 0.75:
                        st = "minecraft:dripstone_block"
                    elif mb > 0.60:
                        st = "minecraft:moss_block"
            put(x, y, z, st)
        if wl is not None:
            for y in range(top + 1, wl + 1):
                WATER.add((x, y, z))


# ------------------------------------------------------------------ trees
LEAF_CELLS = defaultdict(list)    # tree id -> leaf cells (for vines)


def leaf_blob(cx, cy, cz, rx, ry, rz, state, seed, hang=0.0, flat_bottom=0.6, tree=None):
    R = int(math.ceil(max(rx, ry, rz))) + 1
    cells = []
    for dx in range(-R, R + 1):
        for dy in range(-R, R + 1):
            if dy < -ry * flat_bottom - 0.01:
                continue
            for dz in range(-R, R + 1):
                q = (dx / rx) ** 2 + (dy / ry) ** 2 + (dz / rz) ** 2
                x, y, z = int(round(cx + dx)), int(round(cy + dy)), int(round(cz + dz))
                n = rnd(x, y, z, seed)
                if q < 1.06 - 0.30 * n:
                    if put(x, y, z, state):
                        cells.append((x, y, z))
    if hang > 0:
        bottoms = {}
        for (x, y, z) in cells:
            if (x, z) not in bottoms or y < bottoms[(x, z)]:
                bottoms[(x, z)] = y
        for (x, z), y in bottoms.items():
            r = rnd(x, y, z, seed + 3)
            if r < hang:
                ln = 1 + int(rnd(x, y, z, seed + 4) * 3)
                for i in range(1, ln + 1):
                    if not put(x, y - i, z, state):
                        break
                    cells.append((x, y - i, z))
    if tree is not None:
        LEAF_CELLS[tree].extend(cells)
    return cells


def wood_tube(pts, state):
    prev = None
    for (p, r) in pts:
        cx, cy, cz = p
        cur = (int(round(cx)), int(round(cy)), int(round(cz)))
        if r >= 0.65:
            Ri = int(math.ceil(r))
            for dx in range(-Ri, Ri + 1):
                for dy in range(-Ri, Ri + 1):
                    for dz in range(-Ri, Ri + 1):
                        if dx * dx + dy * dy + dz * dz <= r * r + 0.3:
                            put(int(round(cx + dx)), int(round(cy + dy)), int(round(cz + dz)), state, force=True)
        put(*cur, state, force=True)
        if prev is not None:
            for c in line3(prev, cur):
                put(*c, state, force=True)
        prev = cur


def branch_path(start, a, elev, length, r0, r1, bend=0.25, wob=0.0, rr=None):
    pts = []
    x, y, z = start
    n = max(2, int(length * 2))
    for i in range(n + 1):
        t = i / n
        e = elev + bend * t * t
        aa = a + (wob * math.sin(t * 5.0) if wob else 0.0)
        dx, dy, dz = math.cos(aa) * math.cos(e), math.sin(e), math.sin(aa) * math.cos(e)
        if i > 0:
            x += dx * 0.5
            y += dy * 0.5
            z += dz * 0.5
        pts.append(((x, y, z), r0 + (r1 - r0) * t))
    return pts


def nest_on(x, y, z, facing, honey=None):
    fx, fz = DIRS[facing]
    if empty(x, y, z) and empty(x + fx, y, z + fz):
        h = honey if honey is not None else RR.choice([1, 2, 3, 5])
        put(x, y, z, "minecraft:bee_nest[facing=%s,honey_level=%d]" % (facing, h))
        NESTS.append((x, y, z, facing))
        KEEP.add((x + fx, y, z + fz))
        return True
    return False


def trunk_nest(x0, z0, y, rr):
    order = FACINGS[:]
    rr.shuffle(order)
    for f in order:
        fx, fz = DIRS[f]
        if nest_on(x0 + fx, y, z0 + fz, f):
            return True
    return False


CHERRY_LEAF = "minecraft:cherry_leaves[persistent=true]"
OAK_LEAF = "minecraft:oak_leaves[persistent=true]"
BIRCH_LEAF = "minecraft:birch_leaves[persistent=true]"
AZ_LEAF = "minecraft:azalea_leaves[persistent=true]"
FAZ_LEAF = "minecraft:flowering_azalea_leaves[persistent=true]"


def cherry_tree(x0, g, z0, rr, scale=1.0, lean=None, nest=False, tid=None):
    LOG = "minecraft:cherry_log[axis=y]"
    WOOD = "minecraft:cherry_wood"
    th = rr.randint(3, 4) + (1 if scale > 1.2 else 0)
    for i in range(1, th + 1):
        put(x0, g + i, z0, LOG, force=True)
    nb = 3 if scale > 1.2 else rr.choice([2, 3, 3])
    a0 = rr.uniform(0, 2 * math.pi) if lean is None else lean
    tips = []
    for b in range(nb):
        a = a0 + b * 2 * math.pi / nb + rr.uniform(-0.45, 0.45)
        Lh = rr.uniform(2.8, 4.4) * scale
        up = rr.uniform(2.2, 3.6) * scale
        if lean is not None and b == 0:
            a = lean
            Lh *= 1.35
        sx, sy, sz = x0, g + th, z0
        mx, my, mz = x0 + math.cos(a) * Lh * 0.7, g + th + up * 0.45, z0 + math.sin(a) * Lh * 0.7
        ex, ey, ez = x0 + math.cos(a) * Lh, g + th + up, z0 + math.sin(a) * Lh
        for c in line3((sx, sy, sz), (mx, my, mz)) + line3((mx, my, mz), (ex, ey, ez)):
            put(*c, WOOD, force=True)
        tx, ty, tz = int(round(ex)), int(round(ey)), int(round(ez))
        put(tx, ty + 1, tz, LOG, force=True)
        tips.append((tx, ty + 1, tz))
    for (tx, ty, tz) in tips:
        rxl = rr.uniform(3.0, 3.7) * scale
        ryl = rr.uniform(1.9, 2.3) * scale
        leaf_blob(tx, ty + 1, tz, rxl, ryl, rxl * rr.uniform(0.9, 1.1), CHERRY_LEAF,
                  seed=rr.randint(0, 10 ** 6), hang=0.22, flat_bottom=0.75, tree=tid)
    if nest:
        trunk_nest(x0, z0, g + th, rr)
    TRUNKS["cherry"].append((x0, z0))
    return tips


def giant_cherry(x0, g, z0, rr, isl):
    WOOD = "minecraft:cherry_wood"
    LOG = "minecraft:cherry_log[axis=y]"
    H = 10
    for i in range(-3, H + 1):
        y = g + i
        r = 2.9 - 1.15 * max(0, i) / H
        if i <= 1:
            r += 0.5
        ox = 0.45 * math.sin(i * 0.35)
        oz = 0.45 * math.cos(i * 0.3)
        Ri = int(math.ceil(r)) + 1
        for dx in range(-Ri, Ri + 1):
            for dz in range(-Ri, Ri + 1):
                if (dx - ox) ** 2 + (dz - oz) ** 2 <= r * r:
                    put(x0 + dx, y, z0 + dz, LOG if (dx * dx + dz * dz) <= 1 else WOOD, force=True)
    # surface roots
    for k in range(7):
        a = k * 2 * math.pi / 7 + rr.uniform(-0.3, 0.3)
        Lr = rr.uniform(5, 8)
        for s in range(0, int(Lr * 2) + 1):
            t = s / 2.0
            xi = int(round(x0 + math.cos(a) * (2.6 + t)))
            zi = int(round(z0 + math.sin(a) * (2.6 + t)))
            gt = isl.top_at(xi, zi)
            if gt is None or (xi, zi) in isl.water:
                break
            hgt = 1.7 * (1 - t / Lr)
            put(xi, gt + (1 if hgt > 0.6 else 0), zi, WOOD, force=True)
            if hgt > 1.25:
                put(xi, gt + 2, zi, WOOD, force=True)
    clusters = []
    branch_mid = []
    F = (x0, g + H, z0)
    a0 = rr.uniform(0, 2 * math.pi)
    for b in range(5):
        a = a0 + b * 2 * math.pi / 5 + rr.uniform(-0.22, 0.22)
        elev = rr.uniform(0.42, 0.68)
        length = rr.uniform(9.0, 11.0)
        pts = branch_path(F, a, elev, length, 1.55, 0.7, bend=0.22, wob=0.12)
        wood_tube(pts, WOOD)
        branch_mid.append(pts[len(pts) // 2][0])
        for sb in range(2):
            idx = int(len(pts) * (0.6 if sb == 0 else 0.98))
            base = pts[min(idx, len(pts) - 1)][0]
            a2 = a + (1 if sb == 0 else -1) * rr.uniform(0.55, 0.95)
            pts2 = branch_path(base, a2, rr.uniform(0.25, 0.55), rr.uniform(4.0, 6.0), 0.8, 0.45, bend=0.3)
            wood_tube(pts2, WOOD)
            clusters.append(pts2[-1][0])
        clusters.append(pts[-1][0])
    pts = branch_path(F, a0, 1.38, 8.0, 1.2, 0.6, bend=0.0)
    wood_tube(pts, WOOD)
    clusters.append(pts[-1][0])
    for i, c in enumerate(clusters):
        rx = rr.uniform(4.6, 5.6)
        ry = rr.uniform(2.7, 3.3)
        leaf_blob(c[0], c[1] + 1.4, c[2], rx, ry, rx * rr.uniform(0.9, 1.1), CHERRY_LEAF,
                  seed=rr.randint(0, 10 ** 6), hang=0.26, flat_bottom=0.62, tree="giant")
        if i % 4 == 1:
            put(int(round(c[0])), int(round(c[1] + 1.4)), int(round(c[2])), "minecraft:shroomlight", force=True)
    # bee nests under two main branches
    made = 0
    for (mx, my, mz) in branch_mid:
        x, y, z = int(round(mx)), int(round(my)), int(round(mz))
        for yy in range(y, y - 4, -1):
            if (x, yy, z) not in B:
                for f in FACINGS:
                    if nest_on(x, yy, z, f, honey=5 if made == 0 else 3):
                        made += 1
                        break
                break
        if made >= 2:
            break
    TRUNKS["giant"].append((x0, z0))
    return clusters


def oak_tree(x0, g, z0, rr, fancy=False, nest=False, tid=None):
    LOG = "minecraft:oak_log[axis=y]"
    WOOD = "minecraft:oak_wood"
    h = rr.randint(5, 7) + (2 if fancy else 0)
    for i in range(1, h + 1):
        put(x0, g + i, z0, LOG, force=True)
    top = g + h
    if fancy:
        a0 = rr.uniform(0, 2 * math.pi)
        for b in range(3):
            a = a0 + b * 2.1 + rr.uniform(-0.3, 0.3)
            base = (x0, g + h - 2 - b, z0)
            pts = branch_path(base, a, rr.uniform(0.35, 0.6), rr.uniform(3.0, 4.2), 0.5, 0.5)
            wood_tube(pts, WOOD)
            e = pts[-1][0]
            leaf_blob(e[0], e[1] + 1, e[2], 2.6, 1.9, 2.6, OAK_LEAF, seed=rr.randint(0, 10 ** 6), tree=tid)
        leaf_blob(x0, top + 1, z0, 2.8, 2.2, 2.8, OAK_LEAF, seed=rr.randint(0, 10 ** 6), tree=tid)
    else:
        for dy, rad in ((-2, 2.7), (-1, 2.8), (0, 2.1), (1, 1.4)):
            y = top + dy
            Ri = int(math.ceil(rad))
            for dx in range(-Ri, Ri + 1):
                for dz in range(-Ri, Ri + 1):
                    dd = math.hypot(dx, dz)
                    if dd <= rad and not (dd > rad - 0.6 and rnd(x0 + dx, y, z0 + dz, 331) < 0.45):
                        c = (x0 + dx, y, z0 + dz)
                        if put(*c, OAK_LEAF) and tid is not None:
                            LEAF_CELLS[tid].append(c)
    if nest:
        trunk_nest(x0, z0, top - 3, rr)
    TRUNKS["oak"].append((x0, z0))


def birch_tree(x0, g, z0, rr, nest=False, tid=None):
    LOG = "minecraft:birch_log[axis=y]"
    h = rr.randint(6, 9)
    for i in range(1, h + 1):
        put(x0, g + i, z0, LOG, force=True)
    top = g + h
    for dy, rad in ((-3, 2.3), (-2, 2.4), (-1, 1.8), (0, 1.5), (1, 1.0)):
        y = top + dy
        Ri = int(math.ceil(rad))
        for dx in range(-Ri, Ri + 1):
            for dz in range(-Ri, Ri + 1):
                dd = math.hypot(dx, dz)
                if dd <= rad and not (dd > rad - 0.55 and rnd(x0 + dx, y, z0 + dz, 337) < 0.5):
                    c = (x0 + dx, y, z0 + dz)
                    if put(*c, BIRCH_LEAF) and tid is not None:
                        LEAF_CELLS[tid].append(c)
    if nest:
        trunk_nest(x0, z0, top - 4, rr)
    TRUNKS["birch"].append((x0, z0))


def azalea_tree(x0, g, z0, rr, isl=None, tid=None):
    LOG = "minecraft:oak_log[axis=y]"
    h = rr.randint(3, 4)
    bx, bz = 0, 0
    for i in range(1, h + 1):
        if i == h - 1 and rr.random() < 0.6:
            bx, bz = rr.choice([(1, 0), (-1, 0), (0, 1), (0, -1)])
        put(x0 + bx, g + i, z0 + bz, LOG, force=True)
    if isl is not None and (x0, z0) in isl.cols:
        B[(x0, g, z0)] = "minecraft:rooted_dirt"
    cx, cy, cz = x0 + bx, g + h + 1, z0 + bz
    seed = rr.randint(0, 10 ** 6)
    R = 3
    for dx in range(-R, R + 1):
        for dy in range(-1, 2):
            for dz in range(-R, R + 1):
                rad = 2.9 if dy <= 0 else 1.9
                dd = math.hypot(dx, dz)
                if dd <= rad and not (dd > rad - 0.7 and rnd(cx + dx, cy + dy, cz + dz, seed) < 0.5):
                    st = FAZ_LEAF if rnd(cx + dx, cy + dy, cz + dz, seed + 1) < 0.45 else AZ_LEAF
                    c = (cx + dx, cy + dy, cz + dz)
                    if put(*c, st) and tid is not None:
                        LEAF_CELLS[tid].append(c)
    TRUNKS["azalea"].append((x0, z0))


def big_oak(x0, g, z0, rr, nests=4):
    LOG = "minecraft:oak_log[axis=y]"
    WOOD = "minecraft:oak_wood"
    H = 9
    for i in range(-2, H + 1):
        for dx in (0, 1):
            for dz in (0, 1):
                put(x0 + dx, g + i, z0 + dz, LOG, force=True)
    # root flare
    for (dx, dz) in ((-1, 0), (-1, 1), (2, 0), (2, 1), (0, -1), (1, -1), (0, 2), (1, 2)):
        hgt = rr.randint(1, 3)
        for i in range(1, hgt + 1):
            put(x0 + dx, g + i, z0 + dz, WOOD, force=True)
    for (dx, dz) in ((-2, 0), (3, 1), (1, -2), (0, 3), (-2, 2), (3, -1)):
        put(x0 + dx, g + 1, z0 + dz, WOOD, force=True)
    clusters = []
    a0 = rr.uniform(0, 2 * math.pi)
    for b in range(6):
        a = a0 + b * 2 * math.pi / 6 + rr.uniform(-0.3, 0.3)
        hb = g + H - 3 + (b % 3)
        start = (x0 + 0.5 + math.cos(a) * 0.8, hb, z0 + 0.5 + math.sin(a) * 0.8)
        pts = branch_path(start, a, rr.uniform(0.25, 0.55), rr.uniform(6.0, 8.0), 1.0, 0.5, bend=0.25)
        wood_tube(pts, WOOD)
        clusters.append(pts[-1][0])
    clusters.append((x0 + 0.5, g + H + 2, z0 + 0.5))
    for c in clusters:
        rx = rr.uniform(3.6, 4.3)
        leaf_blob(c[0], c[1] + 1, c[2], rx, rr.uniform(2.5, 2.9), rx, OAK_LEAF,
                  seed=rr.randint(0, 10 ** 6), hang=0.0, flat_bottom=0.7, tree="bigoak")
    made = 0
    for (y, f) in ((g + H - 4, "south"), (g + H - 5, "west"), (g + H - 3, "east"), (g + H - 6, "north")):
        if made >= nests:
            break
        fx, fz = DIRS[f]
        nx = x0 + (2 if fx > 0 else (-1 if fx < 0 else rr.randint(0, 1)))
        nz = z0 + (2 if fz > 0 else (-1 if fz < 0 else rr.randint(0, 1)))
        if nest_on(nx, y, nz, f, honey=5 if made % 2 == 0 else 3):
            made += 1
    TRUNKS["oak"].append((x0, z0))


def willow(x0, g, z0, rr, tid):
    LOG = "minecraft:oak_log[axis=y]"
    WOOD = "minecraft:oak_wood"
    h = rr.randint(5, 6)
    lx, lz = rr.choice([(1, 0), (-1, 0), (0, 1), (0, -1)])
    for i in range(1, h + 1):
        ox, oz = (lx, lz) if i > h - 2 else (0, 0)
        put(x0 + ox, g + i, z0 + oz, LOG, force=True)
    cx, cy, cz = x0 + lx, g + h + 1, z0 + lz
    for b in range(3):
        a = rr.uniform(0, 2 * math.pi)
        pts = branch_path((cx, cy - 1, cz), a, 0.25, 2.5, 0.5, 0.5)
        wood_tube(pts, WOOD)
    leaf_blob(cx, cy, cz, 3.9, 2.0, 3.9, OAK_LEAF, seed=rr.randint(0, 10 ** 6), flat_bottom=0.5, tree=tid)
    TRUNKS["oak"].append((x0, z0))


# ------------------------------------------------------------------ small features
def boulder(isl, x0, z0, r, rr):
    g = isl.top_at(x0, z0)
    if g is None:
        return
    seed = rr.randint(0, 10 ** 6)
    Ri = int(math.ceil(r)) + 1
    for dx in range(-Ri, Ri + 1):
        for dy in range(-Ri, Ri + 1):
            for dz in range(-Ri, Ri + 1):
                q = (dx / r) ** 2 + (dy / (r * 0.8)) ** 2 + (dz / r) ** 2
                x, y, z = x0 + dx, g + dy, z0 + dz
                if q < 1.0 - 0.25 * rnd(x, y, z, seed) and (x, z) in isl.cols and (x, z) not in isl.water:
                    rr2 = rnd(x, y, z, seed + 1)
                    above_q = (dx / r) ** 2 + ((dy + 1) / (r * 0.8)) ** 2 + (dz / r) ** 2
                    if above_q >= 1.0 - 0.25 * rnd(x, y + 1, z, seed) and rr2 < 0.55:
                        st = "minecraft:moss_block"
                    else:
                        st = rr.choice(["minecraft:stone", "minecraft:andesite", "minecraft:cobblestone",
                                        "minecraft:mossy_cobblestone", "minecraft:mossy_cobblestone",
                                        "minecraft:tuff"])
                    put(x, y, z, st, force=(y <= g))


def fallen_log(isl, x0, z0, axis, length, kind, rr):
    g = isl.top_at(x0, z0)
    if g is None:
        return False
    dx, dz = (1, 0) if axis == "x" else (0, 1)
    cells = [(x0 + dx * (2 + i), z0 + dz * (2 + i)) for i in range(length)]
    for (x, z) in cells + [(x0, z0)]:
        t = isl.top_at(x, z)
        if t is None or abs(t - g) > 0 or (x, z) in isl.water:
            return False
        if not empty(x, g + 1, z):
            return False
    put(x0, g + 1, z0, "minecraft:%s_log[axis=y]" % kind)
    if rr.random() < 0.5:
        put(x0, g + 2, z0, "minecraft:moss_carpet", "ground")
    for (x, z) in cells:
        put(x, g + 1, z, "minecraft:%s_log[axis=%s]" % (kind, axis))
        r = rr.random()
        if r < 0.45:
            put(x, g + 2, z, "minecraft:moss_carpet", "ground")
    return True


# ------------------------------------------------------------------ hanging decorations
def free_len(x, y, z, maxlen):
    n = 0
    while n < maxlen:
        if not empty(x, y - n, z):
            break
        n += 1
    if n < maxlen and n > 0:
        n -= 1
    return n


def add_chain(x, y, z, states):
    for i, s in enumerate(states):
        HANG[i + 1][(x, y - i, z)] = s
        HANG_SET.add((x, y - i, z))


def cave_vine_chain(x, y, z, maxlen, seed):
    n = free_len(x, y, z, maxlen)
    if n <= 0:
        return
    sts = []
    for i in range(n):
        b = "true" if rnd(x, y - i, z, seed) < 0.22 else "false"
        sts.append("minecraft:cave_vines[age=25,berries=%s]" % b if i == n - 1
                   else "minecraft:cave_vines_plant[berries=%s]" % b)
    add_chain(x, y, z, sts)


def stalactite(x, y, z, maxlen):
    n = free_len(x, y, z, min(maxlen, 4))
    if n <= 0:
        return
    th = {1: ["tip"], 2: ["frustum", "tip"], 3: ["base", "frustum", "tip"],
          4: ["base", "middle", "frustum", "tip"]}[n]
    add_chain(x, y, z, ["minecraft:pointed_dripstone[thickness=%s,vertical_direction=down,waterlogged=false]" % t
                        for t in th])


def vine_chain(x, y, z, face, maxlen):
    n = free_len(x, y, z, maxlen)
    if n <= 0:
        return 0
    add_chain(x, y, z, ["minecraft:vine[%s=true]" % face] * n)
    return n


def single_hang(x, y, z, st):
    if empty(x, y, z) and empty(x, y - 1, z):
        add_chain(x, y, z, [st])


def underside_decor(isl, rate=1.0):
    for (x, z), (top, bot, d) in isl.cols.items():
        st = B.get((x, bot, z))
        if st is None:
            continue
        b = bid(st)
        y = bot - 1
        if not empty(x, y, z):
            continue
        r = rnd(x, y, z, isl.seed + 501) / rate
        if b in ("rooted_dirt", "dirt", "coarse_dirt"):
            if r < 0.42:
                single_hang(x, y, z, "minecraft:hanging_roots")
        elif b == "moss_block":
            if r < 0.14:
                cave_vine_chain(x, y, z, 1 + int(rnd(x, y, z, isl.seed + 503) * 6), isl.seed + 505)
            elif r < 0.17:
                single_hang(x, y, z, "minecraft:spore_blossom")
            elif r < 0.26:
                single_hang(x, y, z, "minecraft:hanging_roots")
        elif b == "dripstone_block":
            if r < 0.36:
                stalactite(x, y, z, 1 + int(rnd(x, y, z, isl.seed + 507) * 4))
        else:
            if r < 0.04:
                single_hang(x, y, z, "minecraft:glow_lichen[up=true]")
            elif r < 0.06:
                cave_vine_chain(x, y, z, 1 + int(rnd(x, y, z, isl.seed + 509) * 3), isl.seed + 511)
            elif r < 0.075:
                stalactite(x, y, z, 1)


def cliff_decor(isl, vine_rate=1.0):
    cols = isl.cols
    span = max(1, isl.top - isl.lowest)
    for (x, z), (top, bot, d) in cols.items():
        for fdir, (dx, dz) in DIRS.items():
            ax, az = x + dx, z + dz
            if (ax, az) in cols:
                continue
            face = OPP[fdir]
            pv = fbm2(x * 0.13, z * 0.13, isl.seed + 601, 2)
            r = rnd(x, top, z, isl.seed + 603 + len(fdir))
            if pv > 0.52:
                p, lo, hi = 0.50 * vine_rate, 4, 11
            else:
                p, lo, hi = 0.05 * vine_rate, 2, 5
            if r < p:
                y0 = top - (1 if rnd(x, top, z, isl.seed + 607) < 0.5 else 0)
                ln = lo + int(rnd(x, top, z, isl.seed + 609) * (hi - lo + 1))
                if (x, y0, z) in B:
                    vine_chain(ax, y0, az, face, ln)
            # glow lichen on rock faces
            dd = dirt_depth(isl, x, z)
            for y in range(bot, top - dd):
                if rnd(x, y, z, isl.seed + 611 + len(fdir)) < 0.010 and (x, y, z) in B and empty(ax, y, az):
                    frac = (isl.top - y) / span
                    if frac < 0.9:
                        single_hang(ax, y, az, "minecraft:glow_lichen[%s=true]" % face)


def leaf_vines(tid, p, maxlen, seed):
    for (x, y, z) in LEAF_CELLS.get(tid, []):
        for fdir, (dx, dz) in DIRS.items():
            ax, az = x + dx, z + dz
            if (ax, y, az) in B or (ax, y - 1, az) in B:
                continue
            if rnd(x, y, z, seed + len(fdir)) < p:
                vine_chain(ax, y, az, OPP[fdir], 1 + int(rnd(x, y, z, seed + 9) * maxlen))


# ------------------------------------------------------------------ plants
def petal_state(r):
    return "minecraft:pink_petals[facing=%s,flower_amount=%d]" % (FACINGS[int(r * 4) % 4], 2 + int(r * 37) % 3)


def wild_state(r):
    return "minecraft:wildflowers[facing=%s,flower_amount=%d]" % (FACINGS[int(r * 4) % 4], 1 + int(r * 41) % 4)


def litter_state(r):
    return "minecraft:leaf_litter[facing=%s,segment_amount=%d]" % (FACINGS[int(r * 4) % 4], 1 + int(r * 43) % 4)


def tall(name):
    return [(0, "minecraft:%s[half=lower]" % name, "ground"), (1, "minecraft:%s[half=upper]" % name, "upper")]


def one(name):
    return [(0, mc(name), "ground")]


def flower_item(name, r):
    if name == "W":
        return [(0, wild_state(r), "ground")]
    if name == "P":
        return [(0, petal_state(r), "ground")]
    if name.startswith("T:"):
        return tall(name[2:])
    return one(name)


PALETTES = [
    [("poppy", 5), ("red_tulip", 3), ("T:rose_bush", 0.8)],
    [("dandelion", 5), ("W", 4), ("golden_dandelion", 0.35), ("T:sunflower", 0.7)],
    [("cornflower", 5), ("allium", 2), ("T:lilac", 0.6)],
    [("allium", 4), ("T:lilac", 0.9), ("pink_tulip", 2)],
    [("oxeye_daisy", 4), ("azure_bluet", 4), ("white_tulip", 2), ("lily_of_the_valley", 2)],
    [("pink_tulip", 4), ("T:peony", 1.0), ("allium", 1.5)],
    [("orange_tulip", 4), ("dandelion", 2), ("torchflower", 0.45)],
    [("poppy", 2), ("dandelion", 2), ("cornflower", 2), ("oxeye_daisy", 2), ("allium", 1), ("azure_bluet", 2), ("W", 2)],
    [("cornflower", 3), ("oxeye_daisy", 3), ("poppy", 2)],
    [("azure_bluet", 5), ("W", 2), ("T:pitcher_plant", 0.3)],
]


def wpick(items, r):
    tot = sum(w for _, w in items)
    t = r * tot
    for name, w in items:
        t -= w
        if t <= 0:
            return name
    return items[-1][0]


def drift(x, z, cell=7.0, seed=0):
    gx0, gz0 = math.floor(x / cell), math.floor(z / cell)
    best = 1e9
    bidx = (0, 0)
    for i in (-1, 0, 1):
        for j in (-1, 0, 1):
            gx, gz = gx0 + i, gz0 + j
            px = (gx + _h2(gx, gz, seed)) * cell
            pz = (gz + _h2(gx, gz, seed + 1)) * cell
            dd = (px - x) ** 2 + (pz - z) ** 2
            if dd < best:
                best = dd
                bidx = (gx, gz)
    return bidx, math.sqrt(best)


def meadow_plant(x, z, r, dens_scale=1.0, palettes=PALETTES, seed=700):
    (gx, gz), dd = drift(x, z, 7.0, seed)
    pal = palettes[int(_h2(gx, gz, seed + 2) * len(palettes)) % len(palettes)]
    dens = (0.22 + 0.45 * fbm2(x * 0.08, z * 0.08, seed + 3, 2)) * dens_scale
    if dd > 4.5:
        dens *= 0.5
    if r < dens:
        return flower_item(wpick(pal, rnd(x, 0, z, seed + 4)), rnd(x, 1, z, seed + 5))
    r2 = (r - dens) / max(1e-6, 1 - dens)
    if r2 < 0.36:
        return one("short_grass")
    if r2 < 0.43:
        return tall("tall_grass")
    if r2 < 0.45:
        return one("fern")
    if r2 < 0.46:
        return one("bush")
    return None


def near(kind_list, x, z, R):
    best = 1e9
    for (tx, tz) in kind_list:
        dd = math.hypot(tx - x, tz - z)
        if dd < best:
            best = dd
    return best


def plant_column(isl, x, z, chooser):
    if (x, z) in isl.water:
        return
    top = isl.cols[(x, z)][0]
    st = B.get((x, top, z))
    if st is None or bid(st) not in SOIL:
        return
    y = top + 1
    if not empty(x, y, z):
        return
    items = chooser(isl, x, z, rnd(x, y, z, isl.seed + 801), bid(st))
    if not items:
        return
    for dy, s, ps in items:
        if not empty(x, y + dy, z):
            return
    for dy, s, ps in items:
        put(x, y + dy, z, s, ps)


# ------------------------------------------------------------------ BUILD ------------------------------------
# =================== M : main island ===================
POND = (-280, 638)
GIANT = (-232, 620)
S_SPRING = None          # spring on the NW knoll, placed from M's real outline below


def m_terrain(u, v, x, z):
    h = 3.0 * (fbm2(x * 0.03, z * 0.03, 101, 3) - 0.5)
    du, dv = u - 14, v + 8
    hill = 12.5 * math.exp(-(du * du + dv * dv) / (2 * 13.5 ** 2))
    hill *= 0.85 + 0.30 * fbm2(x * 0.06, z * 0.06, 111, 2)
    h += hill
    du, dv = x - S_SPRING[0], z - S_SPRING[1]
    h += 6.8 * math.exp(-(du * du + dv * dv) / (2 * 6.0 ** 2))
    du, dv = u + 8, v + 22
    h += 2.5 * math.exp(-(du * du + dv * dv) / (2 * 11.0 ** 2))
    return h


M_TOP = 191
PL = M_TOP - 1           # pond / brook end / outlet water level
M = Island("M", -246, 628, 55, 35, M_TOP, 7001, edge=0.10, rim=4.5,
           cones=[(0, 0, None, 33, 0.95), (-26, 6, 22, 27, 1.05), (28, -8, 20, 25, 1.05),
                  (-6, -14, 15, 21, 1.1), (16, 14, 14, 21, 1.1), (-42, -4, 11, 15, 1.0),
                  (44, 4, 10, 15, 1.0), (3, 3, 9, 41, 0.9), (-16, 10, 7, 35, 0.9), (22, 2, 7, 34, 0.9),
                  (-30, -6, 6, 27, 0.9), (34, -12, 5, 23, 0.9), (8, -18, 5, 24, 0.9)],
           terrain=m_terrain, bot_min=148, zmax=667, kind="main")
# spring: 7.5 blocks inside M's rim on the line towards the high island N1
N1_DIR = (-0.80, -0.60)
_t = 0.0
while M.dnorm(M.cx + N1_DIR[0] * _t, M.cz + N1_DIR[1] * _t) < 1.0:
    _t += 0.25
S_SPRING = (int(round(M.cx + N1_DIR[0] * (_t - 7.5))), int(round(M.cz + N1_DIR[1] * (_t - 7.5))))
W1 = (int(round(S_SPRING[0] + N1_DIR[0] * 1.2)), int(round(S_SPRING[1] + N1_DIR[1] * 1.2)))
N1C = (int(round(S_SPRING[0] + N1_DIR[0] * 16.0)), int(round(S_SPRING[1] + N1_DIR[1] * 16.0)))
# last channel cell on N1: the orthogonal neighbour of W1 closest to N1's centre
C1 = min(((W1[0] + dx, W1[1] + dz) for dx, dz in DIRS.values()),
         key=lambda c: math.hypot(c[0] - N1C[0], c[1] - N1C[1]))
Q1 = (int(round(N1C[0] - N1_DIR[0] * 6.0)), int(round(N1C[1] - N1_DIR[1] * 6.0)))
print("M rim dist", _t, "spring", S_SPRING, "W1", W1, "C1", C1, "N1C", N1C, "Q1", Q1)
# keep the outlet rows flat (no rim drop) so the channel banks hold water
for x in range(-310, -280):
    for z in range(636, 642):
        M.flat.add((x, z))
M.gen()
ISLANDS.append(M)

# pond
pond_cells = carve_pool(M, POND[0], POND[1], 7.6, PL, 3, 911)
# spring pool on the knoll
ks = [M.cols[(x, z)][0] for x in range(S_SPRING[0] - 3, S_SPRING[0] + 4)
      for z in range(S_SPRING[1] - 3, S_SPRING[1] + 4) if (x, z) in M.cols
      and math.hypot(x - S_SPRING[0], z - S_SPRING[1]) <= 3.6]
LS = min(ks) - 1
spring_cells = []
for x in range(S_SPRING[0] - 3, S_SPRING[0] + 4):
    for z in range(S_SPRING[1] - 3, S_SPRING[1] + 4):
        dd = math.hypot(x - S_SPRING[0], z - S_SPRING[1])
        if dd <= 2.45:
            M.cols[(x, z)][0] = LS - 1 - (1 if dd < 1.5 else 0)
            M.water[(x, z)] = LS
            spring_cells.append((x, z))
# rocky rim around the spring
for x in range(S_SPRING[0] - 5, S_SPRING[0] + 6):
    for z in range(S_SPRING[1] - 5, S_SPRING[1] + 6):
        dd = math.hypot(x - S_SPRING[0], z - S_SPRING[1])
        if 2.45 < dd <= 4.2 and (x, z) in M.cols and (x, z) not in M.water:
            c = M.cols[(x, z)]
            c[0] = max(c[0], LS + (1 if rnd(x, 0, z, 913) < 0.45 else 0))
            r = rnd(x, 1, z, 915)
            M.surf[(x, z)] = ("minecraft:mossy_cobblestone" if r < 0.35 else "minecraft:moss_block" if r < 0.6
                              else "minecraft:stone" if r < 0.75 else "minecraft:mossy_stone_bricks" if r < 0.78
                              else "minecraft:grass_block")
# brook from the spring down to the pond (gentle S-curve)
_sx, _sz = S_SPRING[0] + 0.4, S_SPRING[1] + 2.2
_ex, _ez = POND[0] - 0.5, POND[1] - 5.5
STREAM_PTS = [(_sx, _sz)]
for _i in range(1, 6):
    _f = _i / 6.0
    STREAM_PTS.append((_sx + (_ex - _sx) * _f + 3.2 * math.sin(_f * math.pi * 2.0),
                       _sz + (_ez - _sz) * _f))
STREAM_PTS.append((_ex, _ez))
stream_cells = carve_stream(M, STREAM_PTS, LS, PL)
# outlet channel west to the rim (2 wide) -> waterfall onto N2
chan = []
west_end = {}
for z in (638, 639):
    x = POND[0]
    while (x, z) in M.water:
        x -= 1
    while (x, z) in M.cols:
        M.cols[(x, z)][0] = PL - 1 - (1 if rnd(x, 0, z, 917) < 0.3 else 0)
        M.water[(x, z)] = PL
        chan.append((x, z))
        x -= 1
    west_end[z] = x + 1
XR = max(west_end.values())
for z in (638, 639):
    for x in range(XR - 25, XR):
        M.cols.pop((x, z), None)
        M.water.pop((x, z), None)
chan = [c for c in chan if c[0] >= XR]
for z in (637, 640):        # bank rows must reach the rim
    for x in range(XR, POND[0]):
        if (x, z) not in M.cols:
            ref = M.cols.get((x, 638 if z == 637 else 639))
            M.cols[(x, z)] = [PL + 1, ref[1] + 1 if ref else PL - 3, 0.99]
WF_M = [(XR - 1, 638), (XR - 1, 639)]
bad = make_banks(M, list(M.water.keys()), outflow=set(WF_M))
if bad:
    print("M bank problems:", bad)
# surface materials around water
for (x, z) in pond_cells:
    dd = math.hypot(x - POND[0], z - POND[1])
    r = rnd(x, 2, z, 919)
    M.surf[(x, z)] = "minecraft:clay" if dd < 4.5 else ("minecraft:sand" if r < 0.4 else "minecraft:gravel" if r < 0.6 else "minecraft:dirt")
for (x, z) in stream_cells + chan:
    r = rnd(x, 3, z, 921)
    M.surf[(x, z)] = "minecraft:gravel" if r < 0.45 else ("minecraft:stone" if r < 0.7 else "minecraft:mossy_cobblestone")
for (x, z) in spring_cells:
    M.surf[(x, z)] = "minecraft:gravel" if rnd(x, 4, z, 923) < 0.5 else "minecraft:clay"
# low sandy shore with sugar cane on the pond's south-east side
SHORE_LOW = set()
for x in range(POND[0] - 12, POND[0] + 13):
    for z in range(POND[1] - 12, POND[1] + 13):
        if (x, z) in M.water or (x, z) not in M.cols:
            continue
        adj = any(((x + dx, z + dz) in M.water and M.water[(x + dx, z + dz)] == PL) for dx, dz in DIRS.values())
        if not adj:
            continue
        a = math.atan2(z - POND[1], x - POND[0])
        if -0.6 < a < 2.2 and rnd(x, 5, z, 925) < 0.8:
            M.cols[(x, z)][0] = PL
            M.surf[(x, z)] = "minecraft:sand" if rnd(x, 6, z, 927) < 0.6 else "minecraft:grass_block"
            SHORE_LOW.add((x, z))
        elif rnd(x, 7, z, 929) < 0.35:
            M.surf[(x, z)] = "minecraft:mud" if rnd(x, 8, z, 931) < 0.3 else "minecraft:coarse_dirt"
# the low shore must still hold the water: its outer neighbours >= PL
make_banks(M, list(M.water.keys()), outflow=set(WF_M))

# forest-floor moss / podzol / path
PATH_PTS = None  # filled after N3 (bridge anchor)


# =================== N1 : high island NW (waterfall into the spring) ===================
def n1_terrain(u, v, x, z):
    return 1.2 * (fbm2(x * 0.08, z * 0.08, 201, 2) - 0.5) + 1.2 * math.exp(-((u + 5) ** 2 + (v + 4) ** 2) / 40.0)


N1 = Island("N1", N1C[0], N1C[1], 16, 14, 214, 7003, edge=0.12, rim=3.6,
            cones=[(0, 0, None, 13, 1.3), (-5, 3, 8, 9, 1.2), (5, -4, 7, 8, 1.2), (-1, 1, 5, 17, 1.0)],
            terrain=n1_terrain, bot_min=176, kind="mid")
ch1 = raster4([(Q1[0] - N1_DIR[0] * 1.5, Q1[1] - N1_DIR[1] * 1.5), (C1[0], C1[1])])
if ch1[-1] != C1:
    ch1.append(C1)
for (x, z) in ch1:
    for dx in (-1, 0, 1):
        for dz in (-1, 0, 1):
            if math.hypot(x + dx - N1C[0], z + dz - N1C[1]) > 9:
                N1.force_in.add((x + dx, z + dz))
                N1.flat.add((x + dx, z + dz))
N1.force_in.discard(W1)
N1.force_out.add(W1)
N1.gen()
ISLANDS.append(N1)
n1_pool = carve_pool(N1, Q1[0], Q1[1], 2.9, 213, 2, 933)
for (x, z) in ch1:
    if (x, z) not in N1.water:
        N1.cols[(x, z)][0] = 212
        N1.water[(x, z)] = 213
for (x, z) in N1.water:
    N1.surf[(x, z)] = "minecraft:gravel" if rnd(x, 9, z, 935) < 0.5 else "minecraft:mossy_cobblestone"
bad = make_banks(N1, list(N1.water.keys()), outflow={W1})
if bad:
    print("N1 bank problems:", bad)
RESERVED[W1] = (LS + 1, 215)
assert W1 in M.water, "N1 waterfall must land in M's spring pool"

# =================== N2 : low wetland island W (catches M's waterfall) ===================
def n2_terrain(u, v, x, z):
    return 1.4 * (fbm2(x * 0.07, z * 0.07, 301, 2) - 0.5) + 1.8 * math.exp(-((u + 9) ** 2 + (v - 2) ** 2) / 60.0)


N2C = (XR - 14, 640)
N2 = Island("N2", N2C[0], N2C[1], 22, 19, 164, 7002, edge=0.12, rim=3.6,
            cones=[(0, 0, None, 11, 1.3), (-6, 4, 9, 9, 1.2), (8, -5, 8, 8, 1.2), (-2, -1, 5, 13, 1.0)],
            terrain=n2_terrain, bot_min=146, kind="mid")
N2.gen()
ISLANDS.append(N2)
n2_pool = carve_pool(N2, XR - 3, 638.5, 4.4, 163, 2, 937)
for c in WF_M:
    assert c in N2.water, "M's waterfall must land in N2's pool %s" % (c,)
bad = make_banks(N2, list(N2.water.keys()))
if bad:
    print("N2 bank problems:", bad)
for (x, z) in n2_pool:
    N2.surf[(x, z)] = "minecraft:clay" if rnd(x, 10, z, 939) < 0.6 else "minecraft:mud"
N2_LOW = set()
for (x, z) in list(N2.cols):
    if (x, z) in N2.water:
        continue
    if any(((x + dx, z + dz) in N2.water) for dx, dz in DIRS.values()):
        if rnd(x, 11, z, 941) < 0.55:
            N2.cols[(x, z)][0] = 163
            N2.surf[(x, z)] = "minecraft:mud" if rnd(x, 12, z, 943) < 0.35 else "minecraft:grass_block"
            N2_LOW.add((x, z))
make_banks(N2, list(N2.water.keys()))
for c in WF_M:
    RESERVED[c] = (164, PL + 2)

# =================== N3 : bee island NE ===================
def n3_terrain(u, v, x, z):
    return 2.2 * math.exp(-(u * u + v * v) / 70.0) + 1.0 * (fbm2(x * 0.09, z * 0.09, 401, 2) - 0.5)


N3 = Island("N3", -186, 582, 14, 12, 198, 7005, edge=0.12, rim=3.8,
            cones=[(0, 0, None, 15, 1.25), (-4, 3, 6, 10, 1.1), (5, -2, 5, 9, 1.1), (1, 0, 4, 19, 1.0)],
            terrain=n3_terrain, bot_min=160, kind="mid")
N3.gen()
ISLANDS.append(N3)

# =================== N4 : cherry spire W ===================
def n4_terrain(u, v, x, z):
    return 1.0 * math.exp(-(u * u + v * v) / 18.0) + 0.6 * (fbm2(x * 0.12, z * 0.12, 501, 2) - 0.5)


N4 = Island("N4", -338, 600, 8, 7.5, 202, 7004, edge=0.12, rim=3.0,
            cones=[(0, 0, None, 33, 1.05), (1.5, -1, 4.0, 38, 0.95), (-2.5, 2, 3.0, 26, 1.0)],
            terrain=n4_terrain, bot_min=158, kind="mid")
N4.gen()
ISLANDS.append(N4)

# =================== islets and rocks ===================
ISLETS = [
    # name, cx, cz, r, top, feature
    ("a1", -214, 572, 5.2, 201, "azalea"),
    ("a2", -266, 578, 5.0, 165, "birch"),
    ("a3", -356, 632, 5.0, 178, "oak"),
    ("a4", -170, 648, 5.2, 174, "cherry"),
    ("a5", -312, 568, 4.0, 214, "fazalea"),
    ("a6", -178, 556, 4.0, 207, "flowers"),
    ("a9", -190, 652, 4.0, 162, "fireflies"),
]
ROCKS = [
    ("t1", -232, 580, 2.3, 176), ("t2", -305, 618, 2.2, 172), ("t3", -346, 584, 2.2, 188),
    ("t4", -186, 612, 2.3, 192), ("t6", -344, 656, 2.2, 170), ("t7", -160, 570, 2.2, 186),
    ("t8", -288, 572, 2.2, 188),
]
islet_objs = {}
for i, (nm, cx, cz, r, top, feat) in enumerate(ISLETS):
    isl = Island(nm, cx, cz, r, r * 0.9, top, 7100 + i, edge=0.15, rim=2.6,
                 cones=[(0, 0, None, 1.9 * r + 3, 1.15), (0.5, 0.5, r * 0.45, 2.3 * r + 3, 1.0)],
                 terrain=lambda u, v, x, z: 0.8 * math.exp(-(u * u + v * v) / 6.0), bot_min=146)
    isl.feature = feat
    isl.gen()
    ISLANDS.append(isl)
    islet_objs[nm] = isl
for i, (nm, cx, cz, r, top) in enumerate(ROCKS):
    isl = Island(nm, cx, cz, r, r * 0.85, top, 7200 + i, edge=0.18, rim=1.8,
                 cones=[(0, 0, None, 4.0, 1.1)], bot_min=146)
    isl.gen()
    for k in isl.cols:
        isl.surf[k] = "minecraft:moss_block" if rnd(k[0], 0, k[1], 7300 + i) < 0.7 else "minecraft:grass_block"
    ISLANDS.append(isl)
    islet_objs[nm] = isl

# --------------- overlap sanity (horizontal + vertical) between islands
for i in range(len(ISLANDS)):
    for j in range(i + 1, len(ISLANDS)):
        A, Bi = ISLANDS[i], ISLANDS[j]
        common = set(A.cols) & set(Bi.cols)
        for k in common:
            a = A.cols[k]
            b = Bi.cols[k]
            if not (a[1] > b[0] + 4 or b[1] > a[0] + 4):
                print("WARNING overlap", A.name, Bi.name, k, a, b)
                break

# --------------- path on M (root bridge -> giant cherry -> pond)
# bridge anchors: nearest rim cells between M and N3
def nearest_pair(A, Bi, toward=None):
    best = None
    rimA = [k for k in A.cols if any(((k[0] + dx, k[1] + dz) not in A.cols) for dx, dz in DIRS.values())]
    rimB = [k for k in Bi.cols if any(((k[0] + dx, k[1] + dz) not in Bi.cols) for dx, dz in DIRS.values())]
    for a in rimA:
        for b in rimB:
            dd = math.hypot(a[0] - b[0], a[1] - b[1])
            if best is None or dd < best[0]:
                best = (dd, a, b)
    return best


_, BR_A, BR_B = nearest_pair(M, N3)
# step one cell inward on each side so the deck lands on solid ground
def inward(isl, c, steps=2):
    x, z = c
    for _ in range(steps):
        vx, vz = isl.cx - x, isl.cz - z
        L = math.hypot(vx, vz)
        nx, nz = int(round(x + vx / L)), int(round(z + vz / L))
        if (nx, nz) in isl.cols:
            x, z = nx, nz
    return (x, z)


BR_A_IN = inward(M, BR_A, 2)
BR_B_IN = inward(N3, BR_B, 2)
PATH_PTS = [(BR_A_IN[0], BR_A_IN[1]), (-219, 606.5), (-224, 611), (-228.5, 615.5),
            (-236, 623.5), (-244, 628), (-253, 631), (-262, 634.5), (-269, 637)]
PATH = set()
PATH_EDGE = set()
for (x, z) in list(M.cols):
    if (x, z) in M.water:
        continue
    dd = dist_to_polyline(x, z, PATH_PTS)
    if dd < 0.75 and rnd(x, 20, z, 951) < 0.88 and math.hypot(x - GIANT[0], z - GIANT[1]) > 4.2:
        PATH.add((x, z))
        M.surf[(x, z)] = "minecraft:dirt_path"
    elif dd < 1.7 and rnd(x, 21, z, 953) < 0.25:
        PATH_EDGE.add((x, z))
        M.surf[(x, z)] = "minecraft:coarse_dirt"


# --------------- M zones
def m_zone(x, z):
    u = x + 246
    v = z - 628
    if math.hypot(x - S_SPRING[0], z - S_SPRING[1]) < 6.5:
        return "knoll"
    nf = fbm2(x * 0.05, z * 0.05, 303, 2) - 0.5
    if v + 11 + nf * 10 < 0 and u > -30 + nf * 8:
        return "forest"
    if math.hypot(u - 14, v + 8) < 12:
        return "cherry"
    nc = fbm2(x * 0.045, z * 0.045, 313, 2) - 0.5
    if u + nc * 14 > -6 and v + nc * 8 > -9:
        return "cherry"
    return "meadow"


# forest floor patches
for (x, z) in M.cols:
    if (x, z) in M.water or (x, z) in M.surf:
        continue
    zn = m_zone(x, z)
    if zn == "forest":
        mn = fbm2(x * 0.09, z * 0.09, 961, 2)
        if mn > 0.64:
            M.surf[(x, z)] = "minecraft:moss_block"
        elif mn < 0.26 and rnd(x, 22, z, 963) < 0.7:
            M.surf[(x, z)] = "minecraft:podzol"
    elif zn == "knoll":
        r = rnd(x, 23, z, 965)
        if r < 0.25:
            M.surf[(x, z)] = "minecraft:moss_block"
        elif r < 0.33:
            M.surf[(x, z)] = "minecraft:mossy_cobblestone"
        elif r < 0.38:
            M.surf[(x, z)] = "minecraft:stone"

# --------------- N surfaces
for (x, z) in N3.cols:
    pass
for (x, z) in N4.cols:
    if rnd(x, 24, z, 967) < 0.18:
        N4.surf[(x, z)] = "minecraft:moss_block"
for (x, z) in N1.cols:
    if (x, z) not in N1.surf and fbm2(x * 0.15, z * 0.15, 969, 2) > 0.66:
        N1.surf[(x, z)] = "minecraft:moss_block"
for (x, z) in N2.cols:
    if (x, z) not in N2.surf and fbm2(x * 0.12, z * 0.12, 971, 2) > 0.68:
        N2.surf[(x, z)] = "minecraft:moss_block"
    elif (x, z) not in N2.surf and fbm2(x * 0.12, z * 0.12, 973, 2) < 0.25:
        N2.surf[(x, z)] = "minecraft:coarse_dirt" if rnd(x, 25, z, 975) < 0.5 else "minecraft:mud"
for nm in ("a1", "a5"):
    for k in islet_objs[nm].cols:
        if rnd(k[0], 26, k[1], 977) < 0.4:
            islet_objs[nm].surf[k] = "minecraft:moss_block"
for k in islet_objs["a9"].cols:
    islet_objs["a9"].surf[k] = "minecraft:moss_block" if rnd(k[0], 27, k[1], 979) < 0.6 else "minecraft:grass_block"
for k in islet_objs["a3"].cols:
    if rnd(k[0], 28, k[1], 981) < 0.45:
        islet_objs["a3"].surf[k] = "minecraft:moss_block"

# =================== emit terrain ===================
for isl in ISLANDS:
    emit_island(isl)
print("terrain blocks:", len(B), "water:", len(WATER))


# =================== trees ===================
def free_spot(isl, x, z, rad=1):
    if (x, z) not in isl.cols or (x, z) in isl.water:
        return False
    for dx in range(-rad, rad + 1):
        for dz in range(-rad, rad + 1):
            k = (x + dx, z + dz)
            if k not in isl.cols or k in isl.water:
                return False
    return True


def poisson(isl, cands, mind, n, rr, avoid=()):
    pts = []
    rr.shuffle(cands)
    for (x, z) in cands:
        if len(pts) >= n:
            break
        if any(math.hypot(x - px, z - pz) < mind for (px, pz) in pts):
            continue
        if any(math.hypot(x - ax, z - az) < ar for (ax, az, ar) in avoid):
            continue
        pts.append((x, z))
    return pts


rr = random.Random(4242)
g0 = M.top_at(*GIANT)
giant_cherry(GIANT[0], g0, GIANT[1], rr, M)

water_pts = list(M.water.keys())


def near_water(isl, x, z, R):
    for dx in range(-R, R + 1):
        for dz in range(-R, R + 1):
            if (x + dx, z + dz) in isl.water:
                return True
    return False


avoid_common = [(GIANT[0], GIANT[1], 15.5), (S_SPRING[0], S_SPRING[1], 8.0)]
cand_cherry = [k for k in M.cols if m_zone(*k) == "cherry" and M.cols[k][2] < 0.84 and free_spot(M, *k, 2)
               and dist_to_polyline(k[0], k[1], PATH_PTS) > 3.0 and not near_water(M, k[0], k[1], 4)]
cherry_pts = poisson(M, cand_cherry, 9.5, 11, rr, avoid_common)
for i, (x, z) in enumerate(cherry_pts):
    cherry_tree(x, M.top_at(x, z), z, rr, scale=rr.uniform(0.95, 1.2), nest=(i == 2), tid="ch%d" % i)

cand_forest = [k for k in M.cols if m_zone(*k) == "forest" and M.cols[k][2] < 0.87 and free_spot(M, *k, 1)
               and dist_to_polyline(k[0], k[1], PATH_PTS) > 2.6 and not near_water(M, k[0], k[1], 3)]
forest_pts = poisson(M, cand_forest, 6.3, 20, rr, avoid_common)
nest_count = 0
for i, (x, z) in enumerate(forest_pts):
    r = rr.random()
    g = M.top_at(x, z)
    nest = nest_count < 3 and i % 4 == 1
    if r < 0.55:
        birch_tree(x, g, z, rr, nest=nest, tid="fb%d" % i)
    elif r < 0.85:
        oak_tree(x, g, z, rr, nest=nest, tid="fo%d" % i)
    else:
        oak_tree(x, g, z, rr, fancy=True, nest=nest, tid="ff%d" % i)
    if nest:
        nest_count += 1

cand_meadow = [k for k in M.cols if m_zone(*k) == "meadow" and 0.3 < M.cols[k][2] < 0.86 and free_spot(M, *k, 2)
               and dist_to_polyline(k[0], k[1], PATH_PTS) > 3.0 and not near_water(M, k[0], k[1], 5)
               and dist_to_polyline(k[0], k[1], STREAM_PTS) > 4]
meadow_pts = poisson(M, cand_meadow, 13, 4, rr, avoid_common)
for i, (x, z) in enumerate(meadow_pts):
    g = M.top_at(x, z)
    if i == 0:
        oak_tree(x, g, z, rr, fancy=True, tid="mo%d" % i)
    else:
        azalea_tree(x, g, z, rr, M, tid="ma%d" % i)

# azalea bushes + leaf shrubs near the rim
for (x, z), (top, bot, d) in M.cols.items():
    if (x, z) in M.water or (x, z) in PATH:
        continue
    if 0.86 < d < 0.98 and rnd(x, 30, z, 983) < 0.022 and empty(x, top + 1, z) and bid(B.get((x, top, z), "")) in SOIL:
        put(x, top + 1, z, "minecraft:flowering_azalea" if rnd(x, 31, z, 985) < 0.55 else "minecraft:azalea", "ground")
    elif m_zone(x, z) == "forest" and rnd(x, 32, z, 987) < 0.008 and empty(x, top + 1, z):
        put(x, top + 1, z, OAK_LEAF)
        if rnd(x, 33, z, 989) < 0.5:
            put(x + 1, top + 1, z, OAK_LEAF)

# boulders + fallen logs on M
for (x, z, r) in ((-276, 612, 1.8), (-287, 603, 1.6), (-258, 600, 1.7), (-214, 618, 1.5),
                  (-268, 652, 1.9), (-290, 646, 1.4), (-205, 640, 1.6), (-246, 650, 1.3)):
    if (x, z) in M.cols and not near_water(M, x, z, 2) and dist_to_polyline(x, z, PATH_PTS) > 2.5:
        boulder(M, x, z, r, rr)
placed = 0
for (x, z, ax, kind) in ((-252, 604, "x", "birch"), (-240, 598, "z", "birch"), (-262, 646, "x", "oak"),
                         (-272, 655, "x", "oak"), (-215, 602, "x", "birch")):
    if placed < 2 and fallen_log(M, x, z, ax, rr.randint(4, 5), kind, rr):
        placed += 1

# N1 trees
cand = [k for k in N1.cols if N1.cols[k][2] < 0.8 and free_spot(N1, *k, 1) and not near_water(N1, k[0], k[1], 3)]
for i, (x, z) in enumerate(poisson(N1, cand, 8, 2, rr)):
    cherry_tree(x, N1.top_at(x, z), z, rr, scale=1.0, tid="n1c%d" % i)
cand = [k for k in N1.cols if 0.5 < N1.cols[k][2] < 0.85 and free_spot(N1, *k, 1) and not near_water(N1, k[0], k[1], 2)]
for (x, z) in poisson(N1, cand, 6, 1, rr, [(t[0], t[1], 6) for t in TRUNKS["cherry"]]):
    azalea_tree(x, N1.top_at(x, z), z, rr, N1, tid="n1a")

# N2 trees (willows + birch) away from the pool and not under M's overhang
cand = [k for k in N2.cols if N2.cols[k][2] < 0.82 and free_spot(N2, *k, 1) and not near_water(N2, k[0], k[1], 4)
        and k[0] < XR - 4]
for i, (x, z) in enumerate(poisson(N2, cand, 8.5, 4, rr)):
    g = N2.top_at(x, z)
    if i < 3:
        willow(x, g, z, rr, tid="w%d" % i)
    else:
        birch_tree(x, g, z, rr, nest=True, tid="n2b")

# N3 big oak + small birch
big_oak(N3.cx - 1, N3.top_at(N3.cx - 1, N3.cz) or N3.top, N3.cz, rr, nests=4)
cand = [k for k in N3.cols if 0.55 < N3.cols[k][2] < 0.82 and free_spot(N3, *k, 1)]
for (x, z) in poisson(N3, cand, 6, 1, rr, [(N3.cx, N3.cz, 8.5)]):
    birch_tree(x, N3.top_at(x, z), z, rr, nest=True, tid="n3b")

# N4 lone cherry (leaning east toward M)
cherry_tree(N4.cx, N4.top_at(N4.cx, N4.cz), N4.cz, rr, scale=1.45, lean=0.15, nest=False, tid="n4c")

# islet features
for nm, isl in islet_objs.items():
    feat = getattr(isl, "feature", None)
    if feat is None:
        continue
    x, z = int(round(isl.cx)), int(round(isl.cz))
    g = isl.top_at(x, z)
    if g is None:
        continue
    if feat == "azalea":
        azalea_tree(x, g, z, rr, isl, tid=nm)
    elif feat == "birch":
        birch_tree(x, g, z, rr, tid=nm)
    elif feat == "oak":
        oak_tree(x, g, z, rr, tid=nm)
    elif feat == "cherry":
        cherry_tree(x, g, z, rr, scale=0.85, tid=nm)
    elif feat == "fazalea":
        put(x, g + 1, z, "minecraft:flowering_azalea", "ground")

# =================== root bridge M <-> N3 ===================
def root_bridge(A, Aisl, Bc, Bisl, rr):
    ya = Aisl.top_at(*A)
    yb = Bisl.top_at(*Bc)
    ax, az = A
    bx, bz = Bc
    Lh = math.hypot(bx - ax, bz - az)
    px, pz = -(bz - az) / Lh, (bx - ax) / Lh
    n = int(Lh * 3)
    sag = 2.2
    deck = []
    for i in range(n + 1):
        t = i / n
        x = ax + (bx - ax) * t
        z = az + (bz - az) * t
        y = ya + (yb - ya) * t - sag * 4 * t * (1 - t)
        for w in (-0.5, 0.5):
            cx_, cz_ = int(round(x + px * w)), int(round(z + pz * w))
            deck.append((cx_, int(round(y)), cz_, t))
    for (x, y, z, t) in deck:
        if find_col(x, z, y) and find_col(x, z, y)[1][0] >= y:
            continue      # inside island ground
        put(x, y, z, "minecraft:mangrove_roots")
    # rails + under-strand
    for i in range(n + 1):
        t = i / n
        x = ax + (bx - ax) * t
        z = az + (bz - az) * t
        y = ya + (yb - ya) * t - sag * 4 * t * (1 - t)
        for w in (-1.6, 1.6):
            cx_, cz_ = int(round(x + px * w)), int(round(z + pz * w))
            if rnd(cx_, int(y), cz_, 991) < 0.8 and 0.04 < t < 0.96:
                put(cx_, int(round(y)) + 1, cz_, "minecraft:mangrove_roots")
                if rnd(cx_, int(y), cz_, 993) < 0.3:
                    put(cx_, int(round(y)), cz_, "minecraft:mangrove_roots")
        if 0.15 < t < 0.85:
            ys = int(round(y - 1.5 - 1.2 * math.sin(t * math.pi)))
            put(int(round(x)), ys, int(round(z)), "minecraft:mangrove_roots")
    return deck


bridge_deck = root_bridge(BR_A_IN, M, BR_B_IN, N3, rr)


# =================== stepping stones M -> N4 ===================
def stepping_stones(A, Aisl, Bc, Bisl, rr, count):
    ya = Aisl.top_at(*A)
    yb = Bisl.top_at(*Bc)
    stones = []
    Lh = math.hypot(Bc[0] - A[0], Bc[1] - A[1])
    px, pz = -(Bc[1] - A[1]) / Lh, (Bc[0] - A[0]) / Lh
    for i in range(1, count):
        t = i / count
        x = A[0] + (Bc[0] - A[0]) * t - px * 3.0 * math.sin(t * math.pi)
        z = A[1] + (Bc[1] - A[1]) * t - pz * 3.0 * math.sin(t * math.pi)
        y = int(round(ya + (yb - ya) * t))
        xi, zi = int(round(x)), int(round(z))
        seed = 995 + i
        for dx in range(-2, 3):
            for dz in range(-2, 3):
                dd = math.hypot(dx, dz)
                if dd <= 1.25 or (dd <= 1.9 and rnd(xi + dx, y, zi + dz, seed) < 0.45):
                    c = (xi + dx, zi + dz)
                    if c in RESERVED:
                        continue
                    r = rnd(xi + dx, y, zi + dz, seed + 1)
                    put(xi + dx, y, zi + dz, "minecraft:moss_block" if r < 0.45 else
                        "minecraft:grass_block" if r < 0.75 else "minecraft:mossy_cobblestone")
                    put(xi + dx, y - 1, zi + dz, "minecraft:stone" if r < 0.6 else "minecraft:cobblestone")
                    if dd < 0.6:
                        put(xi + dx, y - 2, zi + dz, "minecraft:stone")
                        put(xi + dx, y - 3, zi + dz, "minecraft:cobblestone")
        stones.append((xi, y, zi))
    return stones


# start: M west rim near z 620, end: N4 east rim
SS_A = min((k for k in M.cols if 614 <= k[1] <= 624), key=lambda k: k[0])
SS_A = inward(M, SS_A, 1)
SS_B = max((k for k in N4.cols if 598 <= k[1] <= 606), key=lambda k: k[0])
SS_B = inward(N4, SS_B, 1)
stones = stepping_stones(SS_A, M, SS_B, N4, rr, 12)

# =================== ground plants ===================
cherry_trunks = TRUNKS["cherry"] + TRUNKS["giant"]
leafy_trunks = TRUNKS["oak"] + TRUNKS["birch"]


def m_chooser(isl, x, z, r, soil):
    if (x, z) in PATH:
        return None
    zn = m_zone(x, z)
    d = isl.cols[(x, z)][2]
    dg = math.hypot(x - GIANT[0], z - GIANT[1])
    if soil == "podzol":
        if r < 0.10:
            return one("brown_mushroom")
        if r < 0.13:
            return one("red_mushroom")
        if r < 0.35:
            return one("fern")
        return None
    if soil == "moss_block":
        if r < 0.55:
            return one("moss_carpet")
        if r < 0.62:
            return one("fern")
        if zn == "forest" and r < 0.66:
            return one("firefly_bush")
        return None
    if (x, z) in SHORE_LOW or near_water(isl, x, z, 1):
        if r < 0.22:
            return tall("tall_grass")
        if r < 0.36:
            return one("blue_orchid")
        if r < 0.46:
            return one("fern")
        if r < 0.53:
            return one("firefly_bush")
        if r < 0.75:
            return one("short_grass")
        return None
    if zn == "knoll":
        if r < 0.25:
            return one("fern")
        if r < 0.32:
            return one("lily_of_the_valley")
        if r < 0.36:
            return tall("large_fern")
        if r < 0.55:
            return one("short_grass")
        return None
    if zn == "forest":
        dl = near(leafy_trunks, x, z, 5)
        if dl < 3.6 and r < 0.30:
            return [(0, litter_state(rnd(x, 40, z, 1001)), "ground")]
        if r < 0.33:
            return one("short_grass")
        if r < 0.44:
            return one("fern")
        if r < 0.47:
            return tall("large_fern")
        if r < 0.52:
            return one("lily_of_the_valley")
        if r < 0.535:
            return one("firefly_bush")
        if r < 0.56:
            return one("bush")
        if r < 0.58:
            return [(0, wild_state(rnd(x, 41, z, 1003)), "ground")]
        if r < 0.62:
            return tall("tall_grass")
        return None
    if zn == "cherry":
        dc = min(near(cherry_trunks, x, z, 6), dg / 2.6)
        pp = 0.80 * max(0.0, 1 - dc / 6.0) ** 0.6
        if r < pp:
            return [(0, petal_state(rnd(x, 42, z, 1005)), "ground")]
        r2 = (r - pp) / max(1e-6, 1 - pp)
        if r2 < 0.22:
            return one("short_grass")
        if r2 < 0.25:
            return one("pink_tulip")
        if r2 < 0.275:
            return one("white_tulip")
        if r2 < 0.30:
            return one("allium")
        if r2 < 0.325:
            return one("azure_bluet")
        if r2 < 0.34:
            return one("lily_of_the_valley")
        if r2 < 0.35:
            return tall("peony")
        if r2 < 0.358:
            return tall("lilac")
        if r2 < 0.375:
            return one("oxeye_daisy")
        if r2 < 0.40:
            return tall("tall_grass")
        return None
    # meadow
    return meadow_plant(x, z, r, dens_scale=0.55 if d > 0.93 else 1.0)


def n1_chooser(isl, x, z, r, soil):
    if soil == "moss_block":
        return one("moss_carpet") if r < 0.6 else (one("fern") if r < 0.7 else None)
    dc = near(TRUNKS["cherry"], x, z, 6)
    if dc < 5.5 and r < 0.75 * (1 - dc / 5.5) ** 0.5:
        return [(0, petal_state(rnd(x, 43, z, 1007)), "ground")]
    pal = [[("allium", 4), ("pink_tulip", 3), ("T:lilac", 1)], [("T:peony", 1), ("pink_tulip", 2), ("white_tulip", 2)],
           [("azure_bluet", 3), ("lily_of_the_valley", 2), ("allium", 2)]]
    return meadow_plant(x, z, r, 1.0, pal, 1011)


def n2_chooser(isl, x, z, r, soil):
    if soil == "mud":
        return one("blue_orchid") if r < 0.15 else (one("fern") if r < 0.3 else None)
    if soil == "moss_block":
        return one("moss_carpet") if r < 0.5 else (one("fern") if r < 0.62 else (one("firefly_bush") if r < 0.68 else None))
    if near_water(isl, x, z, 2):
        if r < 0.20:
            return one("blue_orchid")
        if r < 0.32:
            return tall("tall_grass")
        if r < 0.40:
            return one("fern")
        if r < 0.47:
            return one("firefly_bush")
        if r < 0.60:
            return one("short_grass")
        return None
    if r < 0.10:
        return one("blue_orchid")
    if r < 0.20:
        return one("fern")
    if r < 0.24:
        return tall("large_fern")
    if r < 0.34:
        return tall("tall_grass")
    if r < 0.55:
        return one("short_grass")
    if r < 0.575:
        return one("firefly_bush")
    if r < 0.60:
        return one("lily_of_the_valley")
    if r < 0.62:
        return one("bush")
    if r < 0.64:
        return one("azure_bluet")
    return None


BEE_PAL = [
    [("dandelion", 4), ("W", 5), ("T:sunflower", 1.2)],
    [("poppy", 4), ("cornflower", 3), ("oxeye_daisy", 3)],
    [("allium", 4), ("T:lilac", 1), ("azure_bluet", 2)],
    [("cornflower", 4), ("W", 3), ("golden_dandelion", 0.6)],
    [("oxeye_daisy", 4), ("poppy", 2), ("dandelion", 2), ("T:rose_bush", 0.6)],
]


def n3_chooser(isl, x, z, r, soil):
    dl = near(TRUNKS["oak"][-1:], x, z, 5)
    if dl < 5 and r < 0.25:
        return [(0, litter_state(rnd(x, 44, z, 1013)), "ground")]
    if r > 0.97:
        return one("firefly_bush")
    return meadow_plant(x, z, r, 1.45, BEE_PAL, 1015)


def n4_chooser(isl, x, z, r, soil):
    if soil == "moss_block":
        return one("moss_carpet") if r < 0.7 else None
    if r < 0.62:
        return [(0, petal_state(rnd(x, 45, z, 1017)), "ground")]
    if r < 0.70:
        return one("white_tulip")
    if r < 0.76:
        return one("lily_of_the_valley")
    if r < 0.82:
        return one("short_grass")
    if r < 0.86:
        return one("fern")
    return None


def islet_chooser(isl, x, z, r, soil):
    feat = getattr(isl, "feature", None)
    if soil == "moss_block":
        if feat == "fireflies" and r < 0.35:
            return one("firefly_bush")
        return one("moss_carpet") if r < 0.55 else (one("fern") if r < 0.65 else None)
    if feat == "cherry" and r < 0.65:
        return [(0, petal_state(rnd(x, 46, z, 1019)), "ground")]
    if feat == "fireflies":
        return one("firefly_bush") if r < 0.3 else (one("fern") if r < 0.5 else None)
    if feat == "flowers":
        return meadow_plant(x, z, r, 1.6, PALETTES[7:9], 1021)
    if r < 0.30:
        return one("short_grass")
    if r < 0.40:
        return one("fern")
    return meadow_plant(x, z, r, 0.8, PALETTES, 1023)


CHOOSERS = {"M": m_chooser, "N1": n1_chooser, "N2": n2_chooser, "N3": n3_chooser, "N4": n4_chooser}
for isl in ISLANDS:
    ch = CHOOSERS.get(isl.name, islet_chooser)
    for (x, z) in list(isl.cols):
        plant_column(isl, x, z, ch)

# moss carpets on the bridge / stepping stones / boulder tops
for (x, y, z), st in list(B.items()):
    b = bid(st)
    if b in ("mangrove_roots", "moss_block", "mossy_cobblestone") and empty(x, y + 1, z):
        if (x, y + 1, z) in B:
            continue
        if b == "mangrove_roots" and rnd(x, y, z, 1031) < 0.45:
            put(x, y + 1, z, "minecraft:moss_carpet", "ground")
        elif b != "mangrove_roots" and P.get((x, y, z)) == "solid" and rnd(x, y, z, 1033) < 0.12 and \
                find_col(x, z, y) is None:
            put(x, y + 1, z, "minecraft:moss_carpet", "ground")

# =================== hanging decorations ===================
for isl in ISLANDS:
    small = isl.kind == "small"
    underside_decor(isl, rate=0.8 if small else 1.0)
    cliff_decor(isl, vine_rate=0.6 if small else 1.0)
for tid in ("w0", "w1", "w2"):
    leaf_vines(tid, 0.30, 5, 1041)
leaf_vines("bigoak", 0.06, 4, 1043)
# under the root bridge + stones
for (x, y, z), st in list(B.items()):
    b = bid(st)
    if b == "mangrove_roots" and empty(x, y - 1, z) and rnd(x, y, z, 1047) < 0.30:
        if rnd(x, y, z, 1049) < 0.65:
            single_hang(x, y - 1, z, "minecraft:hanging_roots")
        else:
            cave_vine_chain(x, y - 1, z, 3, 1050)
for (xi, y, zi) in stones:
    for dx in (-1, 0, 1):
        for dz in (-1, 0, 1):
            yy = y - 2 if (dx, dz) != (0, 0) else y - 4
            if (xi + dx, yy + 1, zi + dz) in B and empty(xi + dx, yy, zi + dz):
                r = rnd(xi + dx, yy, zi + dz, 1051)
                if r < 0.25:
                    single_hang(xi + dx, yy, zi + dz, "minecraft:hanging_roots")
                elif r < 0.35:
                    cave_vine_chain(xi + dx, yy, zi + dz, 3, 1053)

# =================== aquatic plants ===================
for isl in ISLANDS:
    for (x, z), wl in isl.water.items():
        top = isl.cols[(x, z)][0]
        depth = wl - top
        r = rnd(x, wl, z, isl.seed + 1101)
        is_stream = (isl is M and ((x, z) in stream_cells or (x, z) in chan)) or (isl is N1 and (x, z) in ch1)
        if res(x, wl + 1, z):
            continue
        if depth >= 2 and not is_stream:
            if r < 0.30:
                AQUA_W[(x, top + 1, z)] = "minecraft:seagrass"
            elif r < 0.36:
                AQUA_W[(x, top + 1, z)] = "minecraft:sea_pickle[pickles=%d,waterlogged=true]" % (2 + int(r * 100) % 3)
            if rnd(x, wl, z, isl.seed + 1103) < (0.26 if isl is N2 else 0.16) and empty(x, wl + 1, z):
                AQUA_A[(x, wl + 1, z)] = "minecraft:lily_pad"
        elif depth == 1 and not is_stream and r < 0.12:
            AQUA_W[(x, top + 1, z)] = "minecraft:big_dripleaf[facing=%s,tilt=none,waterlogged=true]" % FACINGS[int(r * 400) % 4]
# sugar cane on low shores
for (isl, shore) in ((M, SHORE_LOW), (N2, N2_LOW)):
    for (x, z) in shore:
        top = isl.cols[(x, z)][0]
        st = B.get((x, top, z))
        if st is None or bid(st) not in ("sand", "grass_block", "dirt", "mud"):
            continue
        if not any(((x + dx, top, z + dz) in WATER) for dx, dz in DIRS.values()):
            continue
        r = rnd(x, top, z, isl.seed + 1105)
        if r < 0.45:
            # remove any plant already there
            for yy in (top + 1, top + 2):
                if (x, yy, z) in B and not is_full(B[(x, yy, z)]):
                    del B[(x, yy, z)]
                    P.pop((x, yy, z), None)
            h = 2 + int(rnd(x, top, z, isl.seed + 1107) * 2.5)
            okh = 0
            for i in range(1, h + 1):
                if empty(x, top + i, z):
                    okh = i
                else:
                    break
            for i in range(1, okh + 1):
                CANE[i][(x, top + i, z)] = "minecraft:sugar_cane"
                B[(x, top + i, z)] = "minecraft:sugar_cane"
                P[(x, top + i, z)] = "cane%d" % i
for (x, z) in sorted(N2_LOW, key=lambda c: rnd(c[0], 0, c[1], 1109)):
    y = N2.cols[(x, z)][0] + 1
    if len(FROG_SPOTS) < 4 and empty(x, y, z) and empty(x, y + 1, z) and \
            all(math.hypot(x - fx, z - fz) > 4 for fx, _, fz in FROG_SPOTS):
        FROG_SPOTS.append((x, y, z))

# =================== validation: water containment ===================
def solid_at(c):
    st = B.get(c)
    return st is not None and is_full(st)


leaks = []
for (x, y, z) in WATER:
    below = (x, y - 1, z)
    if below not in WATER and not solid_at(below):
        leaks.append(("below", (x, y, z)))
    for dx, dz in DIRS.values():
        n = (x + dx, y, z + dz)
        if n in WATER or solid_at(n):
            continue
        if res(*n):
            continue
        if (x + dx, y - 1, z + dz) in WATER and n not in B:
            AQUA_A.pop(n, None)   # flowing water would wash a lily pad away
            continue     # little cascade into lower water
        leaks.append(("side", (x, y, z), n, B.get(n)))
print("water cells:", len(WATER), "leaks:", len(leaks))
for l in leaks[:40]:
    print("  LEAK", l)

# hanging layers must not sit in water / reserved cells
for k, layer in HANG.items():
    for c in list(layer):
        if c in WATER or res(*c) or c in B:
            del layer[c]

# =================== write passes ===================
def dump(name, items):
    arr = [[x, y, z, s] for (x, y, z), s in sorted(items.items(), key=lambda t: (t[0][1], t[0][0], t[0][2]))]
    with open(os.path.join(OUT, name), "w") as f:
        json.dump(arr, f, separators=(",", ":"))
    return len(arr)


plan = []
by_pass = defaultdict(dict)
GRAVITY = {"sand", "gravel", "red_sand"}
for c, st in B.items():
    ps = P.get(c, "solid")
    if ps == "solid" and bid(st) in GRAVITY:
        ps = "gravity"
    by_pass[ps][c] = st
# split the main solid pass per island area so each call stays < 90k and gets its own undo id
solid = by_pass.pop("solid")
fixed = defaultdict(dict)
MX0, MX1 = min(k[0] for k in M.cols), max(k[0] for k in M.cols)
MZ0, MZ1 = min(k[1] for k in M.cols), max(k[1] for k in M.cols)
for (x, y, z), st in solid.items():
    fc = find_col(x, z, y)
    in_m = (fc is not None and fc[0] is M) or (fc is None and MX0 <= x <= MX1 and MZ0 <= z <= MZ1 and y >= 180)
    if in_m:
        g = "solid_M_west" if x < -246 else "solid_M_east"
    else:
        g = "solid_rest"
    fixed[g][(x, y, z)] = st
order = []
for g in ("solid_M_west", "solid_M_east", "solid_rest"):
    if fixed.get(g):
        order.append((g, fixed[g], ["minecraft:air"]))
for ps in ("gravity", "ground", "upper"):
    if by_pass.get(ps):
        order.append((ps, by_pass[ps], ["minecraft:air"]))
for k in sorted(HANG):
    if HANG[k]:
        order.append(("hang%02d" % k, HANG[k], ["minecraft:air"]))
order.append(("water", {c: "minecraft:water" for c in WATER}, ["minecraft:air"]))
if AQUA_W:
    order.append(("aqua_water", AQUA_W, ["minecraft:water"]))
aqua_air = dict(AQUA_A)
for c, s in CANE.get(1, {}).items():
    aqua_air[c] = s
order.append(("aqua_air", aqua_air, ["minecraft:air"]))
for lv in sorted(CANE):
    if lv >= 2 and CANE[lv]:
        order.append(("cane%d" % lv, CANE[lv], ["minecraft:air"]))
for i, (name, items, flt) in enumerate(order):
    fn = "p%02d_%s.json" % (i + 1, name)
    n = dump(fn, items)
    plan.append({"file": fn, "count": n, "replace_filter": flt})
    print("%-26s %7d" % (fn, n))

# entities
ents = []
for (x, y, z, f) in NESTS:
    fx, fz = DIRS[f]
    fc = find_col(x, z, y)
    nb = 2 if (fc is not None and fc[0] is N3) or math.hypot(x - GIANT[0], z - GIANT[1]) < 14 else 1
    for k in range(nb):
        ents.append("summon minecraft:bee %.1f %d %.1f {PersistenceRequired:1b,Tags:[\"huzur_adalari\"]}" %
                    (x + fx + 0.5, y, z + fz + 0.5))
for (x, y, z) in FROG_SPOTS:
    ents.append("summon minecraft:frog %.1f %d %.1f {PersistenceRequired:1b,Tags:[\"huzur_adalari\"]}" % (x + 0.5, y, z + 0.5))
json.dump(ents, open(os.path.join(OUT, "entities.json"), "w"), indent=0)
json.dump({"plan": plan, "nests": NESTS, "spring_level": LS, "XR": XR, "WF_M": WF_M, "W1": W1,
           "bridge": [BR_A_IN, BR_B_IN], "stones": stones,
           "islands": {isl.name: {"centre": [isl.cx, isl.cz], "top": isl.top, "lowest": isl.lowest,
                                  "cols": len(isl.cols),
                                  "x": [min(k[0] for k in isl.cols), max(k[0] for k in isl.cols)],
                                  "z": [min(k[1] for k in isl.cols), max(k[1] for k in isl.cols)]}
                       for isl in ISLANDS}},
          open(os.path.join(OUT, "plan.json"), "w"), indent=1)

allc = list(B.keys()) + list(WATER)
print("TOTAL blocks", len(B), "+ water", len(WATER), "+ hang", sum(len(v) for v in HANG.values()),
      "+ aqua", len(AQUA_W) + len(AQUA_A))
print("bbox x", min(c[0] for c in allc), max(c[0] for c in allc), "y", min(c[1] for c in allc),
      max(c[1] for c in allc), "z", min(c[2] for c in allc), max(c[2] for c in allc))
print("nests", len(NESTS), "bees", 2 * len(NESTS), "frogs", len(FROG_SPOTS), "spring level", LS, "XR", XR)
cnt = Counter(bid(s) for s in B.values())
print("top ids:", cnt.most_common(45))

# =================== preview renders ===================
if "--render" in sys.argv:
    import sky_islands_render as R
    full = dict(B)
    for k, layer in HANG.items():
        full.update(layer)
    full.update(AQUA_W)
    full.update(AQUA_A)
    for c in WATER:
        full.setdefault(c, "minecraft:water")
    R.render_all(full, OUT)
