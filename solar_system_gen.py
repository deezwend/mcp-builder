#!/usr/bin/env python3
"""Solar system orrery floating in front of the player.

Sun (Worley granulation, sunspots, prominence loops) at the centre, the 8 planets on white glass
orbit rings in the plane y = CY, Earth's Moon, Jupiter's Galilean moons, Titan, Saturn's tilted
ring system with the Cassini division, Uranus' vertical rings, the asteroid belt and a comet.

Writes solar_out/blocks.json (place_blocks list), solar_out/labels.json and preview PNGs.
"""
import sys, os, json, math, random
from collections import Counter
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "solar_out")
os.makedirs(OUT, exist_ok=True)
rnd = random.Random(2026)

CX, CY, CZ = -263, 162, 794            # sun centre, orbital plane y = CY
EYE = np.array([-262.8, 139.6, 668.8])  # player's eye when the build was requested
UP = np.array([0.0, 1.0, 0.0])
N6 = ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))

W = {}        # (x, y, z) -> (prio, state)
LINE = set()  # orbit line voxels (low priority, removed next to anything else)


def put(p, st, pr):
    if not st.startswith("minecraft:"):
        st = "minecraft:" + st
    o = W.get(p)
    if o is None or pr >= o[0]:
        W[p] = (pr, st)


def unit(v):
    v = np.asarray(v, float)
    return v / np.linalg.norm(v)


def horiz(v):
    v = np.array(v, float)
    v[1] = 0.0
    return unit(v)


# ------------------------------------------------------------------ noise
def _h(ix, iy, iz, seed):
    h = (ix * 374761393 + iy * 668265263 + iz * 1274126177 + seed * 2246822519) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 3266489917) & 0xFFFFFFFF
    return ((h ^ (h >> 16)) & 0xFFFFFF) / float(0xFFFFFF)


def vnoise(x, y, z, seed=0):
    ix, iy, iz = math.floor(x), math.floor(y), math.floor(z)
    fx, fy, fz = x - ix, y - iy, z - iz
    ux, uy, uz = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy), fz * fz * (3 - 2 * fz)

    def L(a, b, t):
        return a + (b - a) * t
    c000, c100 = _h(ix, iy, iz, seed), _h(ix + 1, iy, iz, seed)
    c010, c110 = _h(ix, iy + 1, iz, seed), _h(ix + 1, iy + 1, iz, seed)
    c001, c101 = _h(ix, iy, iz + 1, seed), _h(ix + 1, iy, iz + 1, seed)
    c011, c111 = _h(ix, iy + 1, iz + 1, seed), _h(ix + 1, iy + 1, iz + 1, seed)
    return L(L(L(c000, c100, ux), L(c010, c110, ux), uy), L(L(c001, c101, ux), L(c011, c111, ux), uy), uz)


def fbm(v, freq, seed=0, octaves=4):
    s = n = 0.0
    a = 1.0
    f = freq
    for o in range(octaves):
        s += a * vnoise(v[0] * f + 17.3 * o, v[1] * f - 9.1 * o, v[2] * f + 3.7 * o, seed + 31 * o)
        n += a
        a *= 0.5
        f *= 2.07
    return s / n


# ------------------------------------------------------------------ body frames + voxeliser
class Frame:
    def __init__(self, axis, m0):
        self.ax = unit(axis)
        m = np.asarray(m0, float) - np.dot(m0, self.ax) * self.ax
        self.m0 = unit(m)
        self.e = np.cross(self.ax, self.m0)          # +90 deg longitude (east, right-handed)

    def latlon(self, d):
        lat = math.degrees(math.asin(max(-1.0, min(1.0, float(np.dot(d, self.ax))))))
        lon = math.degrees(math.atan2(float(np.dot(d, self.e)), float(np.dot(d, self.m0))))
        return lat, lon


def wrap(a):
    return (a + 180.0) % 360.0 - 180.0


def tilted_axis(tilt_deg, toward):
    t = math.radians(tilt_deg)
    return unit(math.cos(t) * UP + math.sin(t) * horiz(toward))


BODIES = []   # (name, centre, radius) for gap logic + labels


def body(name, centre, R, frame, colorfn, core, prio=5, polar=1.0):
    c = np.array(centre, float)
    inside = set()
    rr = int(math.ceil(R)) + 1
    for x in range(int(c[0]) - rr, int(c[0]) + rr + 1):
        for y in range(int(c[1]) - rr, int(c[1]) + rr + 1):
            for z in range(int(c[2]) - rr, int(c[2]) + rr + 1):
                v = np.array([x, y, z], float) - c
                a = float(np.dot(v, frame.ax))
                q = (float(np.dot(v, v)) - a * a) / (R * R) + (a * a) / ((R * polar) ** 2)
                if q <= 1.0:
                    inside.add((x, y, z))
    for p in inside:
        if any((p[0] + dx, p[1] + dy, p[2] + dz) not in inside for dx, dy, dz in N6):
            v = np.array(p, float) - c
            d = unit(v) if np.linalg.norm(v) > 0 else UP
            put(p, colorfn(d, frame, p), prio)
        else:
            put(p, core, prio)
    BODIES.append((name, tuple(int(round(t)) for t in centre), R))
    return inside


def view_lon_offset(frame, centre, face_lon):
    """longitude offset so that map longitude face_lon points at the player's eye."""
    v = unit(EYE - np.array(centre, float))
    _, lv = frame.latlon(v)
    return face_lon - lv


# ------------------------------------------------------------------ layout
ORB = {                      # orbit radius, angle (deg, 0 = east, 90 = south / far side)
    "mercury": (23, 345), "venus": (31, 150), "earth": (41, 222), "mars": (51, 28),
    "jupiter": (77, 292), "saturn": (96, 158), "uranus": (109, 12), "neptune": (118, 120),
}


def opos(r, deg, dy=0.0):
    a = math.radians(deg)
    return (int(round(CX + r * math.cos(a))), CY + int(round(dy)), int(round(CZ + r * math.sin(a))))


def radial(deg):
    a = math.radians(deg)
    return np.array([math.cos(a), 0.0, math.sin(a)])


def tangent(deg):
    a = math.radians(deg)
    return np.array([-math.sin(a), 0.0, math.cos(a)])


def pick(options, x):
    """options: list of (weight, state); x in [0,1)."""
    tot = sum(w for w, _ in options)
    acc = 0.0
    for w, s in options:
        acc += w / tot
        if x < acc:
            return s
    return options[-1][1]


# ================================================================== SUN
SUN_R = 16.0
SUN_C = (CX, CY, CZ)
sun_fr = Frame(UP, horiz(EYE - np.array(SUN_C, float)))   # lon 0 faces the player

NSEED = 270
gold = math.pi * (3 - math.sqrt(5))
seeds = []
for i in range(NSEED):
    yv = 1 - 2 * (i + 0.5) / NSEED
    rad = math.sqrt(1 - yv * yv)
    th = gold * i
    v = np.array([math.cos(th) * rad, yv, math.sin(th) * rad]) + np.array([rnd.uniform(-.06, .06) for _ in range(3)])
    seeds.append(unit(v))
SEEDS = np.array(seeds)
SEED_T = [rnd.random() for _ in range(NSEED)]


def sph(lat, lon, fr):
    la, lo = math.radians(lat), math.radians(lon)
    return unit(math.cos(la) * math.cos(lo) * fr.m0 + math.cos(la) * math.sin(lo) * fr.e + math.sin(la) * fr.ax)


SPOTS = [  # (lat, lon, umbra radius, penumbra radius) in blocks along the surface
    (11, -24, 1.5, 3.0), (14, -15, 0.9, 2.0), (-14, 20, 1.8, 3.4), (-10, 29, 0.8, 1.7), (21, 52, 1.1, 2.3),
    (-19, -58, 1.0, 2.1),
]
SPOTS = [(sph(la, lo, sun_fr), u, p) for la, lo, u, p in SPOTS]


def sun_color(d, fr, p):
    for sd, ru, rp in SPOTS:
        ang = math.acos(max(-1.0, min(1.0, float(np.dot(d, sd))))) * SUN_R
        if ang < ru:
            return "black_terracotta"
        if ang < rp:
            return "magma_block" if (p[0] + p[1] + p[2]) % 3 else "red_terracotta"
    dots = SEEDS @ d
    i1, i2 = np.argpartition(-dots, 2)[:2]
    if dots[i2] > dots[i1]:
        i1, i2 = i2, i1
    a1 = math.acos(max(-1.0, min(1.0, float(dots[i1]))))
    a2 = math.acos(max(-1.0, min(1.0, float(dots[i2]))))
    lane = (a2 - a1) * SUN_R
    act = fbm(d, 2.3, seed=5)                           # large active / quiet regions
    t = SEED_T[i1]
    if lane < 0.62:                                     # darker intergranular lanes
        if act > 0.68:
            return "magma_block"
        return pick([(6, "orange_concrete"), (3, "honeycomb_block")], vnoise(p[0] * .7, p[1] * .7, p[2] * .7, 9))
    core = a1 * SUN_R
    if core < 1.05 and t > 0.45:
        return "ochre_froglight"
    if act < 0.36 and t > 0.3:                          # faculae: bright, white-yellow
        return "ochre_froglight" if t > 0.6 else "glowstone"
    if t > 0.72:
        return "yellow_concrete"
    if t > 0.5:
        return "glowstone"
    if t > 0.2:
        return "shroomlight"
    return "gold_block"


sun_inside = body("sun", SUN_C, SUN_R, sun_fr, sun_color, "orange_concrete", prio=6)

# eternal fire on magma over the upper half: flickering flames along the top limb (sent in a 2nd pass)
FIRE = set()
for p in sun_inside:
    above = (p[0], p[1] + 1, p[2])
    if above in sun_inside:
        continue
    d = unit(np.array(p, float) - np.array(SUN_C, float))
    lat = math.degrees(math.asin(d[1]))
    if lat < 16:
        continue
    if fbm(d, 3.4, seed=7) > 0.5 or (lat > 35 and vnoise(p[0] * .9, p[1] * .9, p[2] * .9, 8) > 0.7):
        put(p, "magma_block", 6)
        FIRE.add(above)

# small prominence arches on the limb (kept above |lat| 20 so they never reach Mercury's orbit line)
PROMS = [  # lat, lon (0 = towards the player, +90 = right/west), arc orientation psi (0 = along latitude),
           # half angle (rad), height, twist
    (27, -93, 90, 0.27, 4.2, 0.6), (40, 96, 80, 0.24, 4.6, -0.5), (72, 15, 0, 0.22, 3.6, 0.5),
    (-30, -100, 100, 0.22, 3.2, 0.4),
]
PROM_KEEP = {2}          # the side arches read as pot handles in game: only the small top arch stays
PROM_REMOVED = set()     # voxels of the dropped arches (already built once; cleared with prom_remove.json)
sc = np.array(SUN_C, float)
for pi_, (lat, lon, psi, half, hgt, tw) in enumerate(PROMS):
    keep = pi_ in PROM_KEEP
    b = sph(lat, lon, sun_fr)
    east = unit(np.cross(sun_fr.ax, b))
    north = unit(np.cross(b, east))
    t = unit(math.cos(math.radians(psi)) * east + math.sin(math.radians(psi)) * north)
    nrm = unit(np.cross(b, t))
    pts, rads = [], []
    for k in range(241):
        s = k / 240.0
        th = -half + 2 * half * s
        rho = SUN_R - 0.6 + hgt * math.sin(math.pi * s) * (1 + 0.15 * math.sin(2 * math.pi * s))
        q = sc + rho * (b * math.cos(th) + t * math.sin(th)) + nrm * tw * math.sin(2 * math.pi * s)
        pts.append(q)
        rads.append(1.1 - 0.25 * math.sin(math.pi * s))
    pts = np.array(pts)
    lo = np.floor(pts.min(axis=0) - 2).astype(int)
    hi = np.ceil(pts.max(axis=0) + 2).astype(int)
    for x in range(lo[0], hi[0] + 1):
        for y in range(lo[1], hi[1] + 1):
            for z in range(lo[2], hi[2] + 1):
                if (x, y, z) in sun_inside:
                    continue
                dd = np.linalg.norm(pts - np.array([x, y, z], float), axis=1)
                k = int(np.argmin(dd))
                if dd[k] > rads[k]:
                    continue
                if not keep:
                    PROM_REMOVED.add((x, y, z))
                    continue
                FIRE.discard((x, y, z))
                if dd[k] <= 0.6:
                    put((x, y, z), "shroomlight", 7)
                else:
                    put((x, y, z), "orange_stained_glass" if 0.18 < k / 240 < 0.82 else "magma_block", 6)

# ================================================================== MERCURY
def mercury_color(d, fr, p):
    n = fbm(d, 3.0, seed=21)
    if n > 0.62:
        return "smooth_stone"
    if n < 0.38:
        return "tuff"
    return "andesite" if vnoise(*(d * 5), 22) > 0.45 else "stone"


mp = opos(*ORB["mercury"])
body("mercury", mp, 2.5, Frame(UP, radial(ORB["mercury"][1])), mercury_color, "andesite")

# ================================================================== VENUS
def venus_color(d, fr, p):
    lat, lon = fr.latlon(d)
    sw = fbm(d, 2.2, seed=31)
    band = math.sin(math.radians(lat * 3.2 + 60 * (sw - 0.5) + lon * 0.25))
    if band > 0.55:
        return "birch_planks"
    if band < -0.75 and sw > 0.5:
        return "yellow_terracotta"
    if band < -0.35:
        return "sandstone"
    return "smooth_sandstone"


vp = opos(*ORB["venus"])
body("venus", vp, 4.4, Frame(UP, radial(ORB["venus"][1])), venus_color, "smooth_sandstone")

# ================================================================== EARTH + MOON
EARTH_MAP = [
    "************************************",
    ".....######*****...#...###########..",
    "#########.##.***#.##################",
    "..#.#########....###############.#..",
    ".....########....################...",
    "......####.......##.############....",
    "......###........#############......",
    "........##......#######..#.##.#.....",
    "..........###....######....####.....",
    "..........#####....###......#####...",
    "..........#####....####.......###...",
    "..........####.....####......#####..",
    "..........###......##........#.###.#",
    "..........##....................#.##",
    "..........##........................",
    "...........**.....****************..",
    "..**********....******************..",
    "************************************",
]
assert all(len(r) == 36 for r in EARTH_MAP) and len(EARTH_MAP) == 18


def emask(lat, lon):
    """bilinear land (1) / ice (2) lookup on the 10 degree map."""
    fy = (90 - lat) / 10.0 - 0.5
    fx = (lon + 180) / 10.0 - 0.5
    y0, x0 = math.floor(fy), math.floor(fx)
    ty, tx = fy - y0, fx - x0
    land = ice = 0.0
    for dy, wy in ((0, 1 - ty), (1, ty)):
        for dx, wx in ((0, 1 - tx), (1, tx)):
            yy = min(17, max(0, y0 + dy))
            ch = EARTH_MAP[yy][(x0 + dx) % 36]
            land += wy * wx * (ch != ".")
            ice += wy * wx * (ch == "*")
    return land, ice


DESERTS = [(15, 32, -17, 35), (14, 32, 35, 60), (24, 36, 55, 75), (36, 47, 52, 115), (24, 37, -117, -103),
           (-32, -18, 115, 145), (-28, -17, 12, 26), (-30, -18, -72, -68)]

EARTH_R = 5.5
ep = opos(*ORB["earth"])
e_side = unit(np.cross(UP, horiz(EYE - np.array(ep, float))))
earth_fr = Frame(tilted_axis(23.4, 0.85 * e_side + 0.35 * horiz(EYE - np.array(ep, float))), radial(ORB["earth"][1]))
EARTH_OFF = view_lon_offset(earth_fr, ep, 22.0)      # Africa / Europe / Turkey face the player


def earth_color(d, fr, p):
    lat, lon = fr.latlon(d)
    lon = wrap(lon + EARTH_OFF)
    land, ice = emask(lat, lon)
    land += 0.22 * (fbm(d, 4.0, seed=41) - 0.5)
    cloud = fbm(d, 3.1, seed=43)
    if abs(lat) < 70 and cloud > 0.66:
        return "white_wool"
    if land > 0.5:
        if ice > 0.5 or abs(lat) > 72:
            return "snow_block"
        for a0, a1, b0, b1 in DESERTS:
            if a0 <= lat <= a1 and b0 <= lon <= b1:
                return "smooth_sandstone" if vnoise(*(d * 6), 44) > 0.4 else "sandstone"
        if abs(lat) < 14 or abs(lat) > 52:
            return "green_concrete"
        return "moss_block" if fbm(d, 5.0, seed=45) > 0.45 else "green_concrete"
    if abs(lat) > 76:
        return "snow_block"
    return "lapis_block" if fbm(d, 4.5, seed=46) > 0.6 else "blue_concrete"


body("earth", ep, EARTH_R, earth_fr, earth_color, "blue_concrete")


def moon_color(d, fr, p):
    n = fbm(d, 2.6, seed=51)
    return "andesite" if n > 0.58 else "smooth_stone"


def side_spot(centre, dist, R, avoid, lift=0):
    """spot `dist` from centre in the plane, as far sideways (from the player's view) as possible
    while staying clear of the orbit lines in `avoid` and not hidden behind the body."""
    c = np.array(centre, float)
    tp = horiz(EYE - c)
    side = unit(np.cross(UP, tp))
    best = None
    for k in range(72):
        a = math.radians(k * 5)
        q = c + dist * np.array([math.cos(a), 0, math.sin(a)])
        r = math.hypot(q[0] - CX, q[2] - CZ)
        gap = min(abs(r - o) for o in avoid) - R
        if gap < 2.6 or np.dot(q - c, tp) < -1.0:
            continue
        score = abs(np.dot(q - c, side))
        if best is None or score > best[0]:
            best = (score, q)
    q = best[1]
    return (int(round(q[0])), int(round(q[1] + lift)), int(round(q[2])))


moon_c = side_spot(ep, 8.0, 1.5, (31, 41, 51))
body("moon", moon_c, 1.5, Frame(UP, radial(0)), moon_color, "smooth_stone")

# ================================================================== MARS
def mars_color(d, fr, p):
    lat, lon = fr.latlon(d)
    if abs(lat) > 66 + 6 * (fbm(d, 5, seed=61) - 0.5):
        return "snow_block"
    n = fbm(d, 2.4, seed=62)
    if n < 0.36:
        return "brown_terracotta"
    if n < 0.47:
        return "red_terracotta"
    if n > 0.66:
        return "red_sandstone"
    return "orange_terracotta"


mrp = opos(*ORB["mars"])
body("mars", mrp, 3.4, Frame(tilted_axis(25, EYE - np.array(mrp, float)), radial(ORB["mars"][1])), mars_color, "orange_terracotta")

# ================================================================== ASTEROID BELT
ROCKS = [(6, "andesite"), (5, "cobblestone"), (5, "tuff"), (4, "cobbled_deepslate"), (3, "stone"),
         (2, "basalt"), (2, "blackstone"), (2, "granite"), (2, "dripstone_block"), (1, "deepslate")]
belt = 0
for i in range(300):
    r = math.sqrt(rnd.uniform(57.5 ** 2, 64.0 ** 2))
    a = rnd.uniform(0, 2 * math.pi)
    y = CY + max(-3, min(3, int(round(rnd.gauss(0, 1.3)))))
    x = CX + r * math.cos(a)
    z = CZ + r * math.sin(a)
    st = pick(ROCKS, rnd.random())
    roll = rnd.random()
    cells = [(0, 0, 0)]
    if roll > 0.62:
        cells.append(rnd.choice([(1, 0, 0), (0, 0, 1), (0, 1, 0), (-1, 0, 0)]))
    if roll > 0.86:
        cells += [(1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 0, 1)]
    if roll > 0.96:
        cells += [(-1, 0, 0), (0, 0, -1), (1, 1, 0), (0, -1, 0)]
    for dx, dy, dz in cells:
        put((int(round(x)) + dx, y + dy, int(round(z)) + dz), st if rnd.random() > 0.25 else pick(ROCKS, rnd.random()), 3)
        belt += 1


def ceres_color(d, fr, p):
    return "calcite" if np.dot(d, horiz(EYE - np.array(ceres_c, float))) > 0.93 else "tuff"


ceres_c = opos(60, 255)
body("ceres", ceres_c, 1.7, Frame(UP, radial(0)), ceres_color, "tuff", prio=4)
vesta_c = opos(59, 85, 1)
body("vesta", vesta_c, 1.3, Frame(UP, radial(0)), lambda d, f, p: "andesite" if d[1] > -0.2 else "granite", "andesite", prio=4)

# ================================================================== JUPITER + GALILEAN MOONS
JUP_R = 10.0
jp = opos(*ORB["jupiter"])
jup_fr = Frame(UP, radial(ORB["jupiter"][1]))
JUP_OFF = view_lon_offset(jup_fr, jp, 0.0)
JBANDS = [(-90, -58, "light_gray_terracotta"), (-58, -49, "white_terracotta"), (-49, -40, "terracotta"),
          (-40, -30, "white_terracotta"), (-30, -15, "smooth_sandstone"), (-15, -6, "orange_terracotta"),
          (-6, 6, "smooth_sandstone"), (6, 17, "terracotta"), (17, 26, "white_terracotta"),
          (26, 33, "orange_terracotta"), (33, 44, "smooth_sandstone"), (44, 53, "terracotta"),
          (53, 60, "white_terracotta"), (60, 91, "light_gray_terracotta")]


def jupiter_color(d, fr, p):
    lat, lon = fr.latlon(d)
    lon = wrap(lon + JUP_OFF)
    e = (wrap(lon - 22) / 16.0) ** 2 + ((lat + 22) / 7.5) ** 2      # Great Red Spot, right of centre
    if e < 0.5:
        return "red_terracotta"
    if e < 1.0:
        return "orange_terracotta"
    if e < 1.6:
        return "white_terracotta"
    L = lat + 1.3 * (fbm(d, 2.6, seed=71) - 0.5) * 2 + 0.9 * math.sin(math.radians(lon * 5))
    st = JBANDS[-1][2]
    for a0, a1, s in JBANDS:
        if a0 <= L < a1:
            st = s
            break
    streak = fbm(np.array([d[0] * 2.5, d[1] * 12, d[2] * 2.5]), 1.4, seed=73)   # stretched along the bands
    if st in ("terracotta", "orange_terracotta") and streak > 0.68:
        return "brown_terracotta"
    if st == "smooth_sandstone" and abs(L) < 6 and streak > 0.70:
        return "white_terracotta"                                       # equatorial festoons
    if -37 < L < -32 and abs(wrap(lon + 60)) < 8:                       # white oval BA
        return "smooth_sandstone"
    return st


body("jupiter", jp, JUP_R, jup_fr, jupiter_color, "terracotta")

GAL = [  # name, distance, angle from radial (deg), radius, colours
    ("io", 14.5, 40, 1.5, ("yellow_terracotta", "orange_terracotta")),
    ("europa", 17.5, -35, 1.45, ("white_terracotta", "smooth_sandstone")),
    ("ganymede", 21.0, -110, 2.05, ("light_gray_terracotta", "andesite")),
    ("callisto", 25.0, 115, 2.05, ("gray_terracotta", "tuff")),
]
for name, dist, beta, R, (c1, c2) in GAL:
    b = math.radians(beta)
    off = dist * (math.cos(b) * radial(ORB["jupiter"][1]) + math.sin(b) * tangent(ORB["jupiter"][1]))
    mc = tuple(int(round(v)) for v in np.array(jp, float) + off)
    body(name, mc, R, Frame(UP, radial(0)), lambda d, f, p, c1=c1, c2=c2, s=len(name): c2 if vnoise(*(d * 3), s) > 0.62 else c1, c1)

# ================================================================== SATURN + RINGS + TITAN
SAT_R = 8.0
sp = opos(*ORB["saturn"])
s_away = horiz(np.array(sp, float) - EYE)
s_tilt_dir = unit(0.55 * s_away + 0.45 * radial(ORB["saturn"][1]))
sat_ax = tilted_axis(26.7, s_tilt_dir)
sat_fr = Frame(sat_ax, tangent(ORB["saturn"][1]))
SBANDS = [(0, 9, "smooth_sandstone"), (9, 16, "end_stone"), (16, 25, "birch_planks"), (25, 33, "smooth_sandstone"),
          (33, 39, "yellow_terracotta"), (39, 55, "birch_planks"), (55, 70, "white_terracotta"), (70, 91, "light_gray_terracotta")]


def saturn_color(d, fr, p):
    lat, lon = fr.latlon(d)
    L = abs(lat + 2.0 * (fbm(d, 3.0, seed=81) - 0.5) * 2)
    for a0, a1, s in SBANDS:
        if a0 <= L < a1:
            return s
    return "light_gray_terracotta"


body("saturn", sp, SAT_R, sat_fr, saturn_color, "smooth_sandstone", polar=0.9)

RINGS = [(9.9, 12.2, "light_gray_stained_glass"), (12.2, 13.5, "white_terracotta"), (13.5, 15.4, "smooth_sandstone"),
         (16.4, 17.5, "birch_planks"), (17.5, 18.4, "sandstone")]           # 15.4..16.4 = Cassini division
spc = np.array(sp, float)
ring_cells = 0
for x in range(sp[0] - 20, sp[0] + 21):
    for z in range(sp[2] - 20, sp[2] + 21):
        # naive digital plane: one voxel per (x, z) column (ring is less than 45 deg from horizontal)
        dx, dz = x - spc[0], z - spc[2]
        dy = -(sat_ax[0] * dx + sat_ax[2] * dz) / sat_ax[1]
        y = int(round(spc[1] + dy))
        v = np.array([dx, y - spc[1], dz])
        inplane = v - np.dot(v, sat_ax) * sat_ax
        rr = float(np.linalg.norm(inplane))
        for r0, r1, st in RINGS:
            if r0 <= rr < r1:
                put((x, y, z), st, 4)
                ring_cells += 1
                break

tb = math.radians(112)
t_dir = unit(math.cos(tb) * radial(ORB["saturn"][1]) + math.sin(tb) * tangent(ORB["saturn"][1]))
t_dir = unit(t_dir - np.dot(t_dir, sat_ax) * sat_ax)                    # in Saturn's equatorial plane
titan_c = tuple(int(round(v)) for v in spc + 24.0 * t_dir)
body("titan", titan_c, 1.5, Frame(UP, radial(0)), lambda d, f, p: "yellow_terracotta" if d[1] > 0.3 else "orange_terracotta", "orange_terracotta")

# ================================================================== URANUS + RINGS
URA_R = 5.3
up_ = opos(*ORB["uranus"])
ura_ax = unit(math.cos(math.radians(8)) * -radial(ORB["uranus"][1]) + math.sin(math.radians(8)) * UP)  # pole at the sun
ura_fr = Frame(ura_ax, UP)


def uranus_color(d, fr, p):
    lat, lon = fr.latlon(d)
    L = lat + 4 * (fbm(d, 3.0, seed=91) - 0.5)
    if 20 < abs(L) < 29 or -50 < L < -43:
        return "prismarine_bricks"
    return "diamond_block"


body("uranus", up_, URA_R, ura_fr, uranus_color, "diamond_block")
upc = np.array(up_, float)
u1 = unit(np.cross(ura_ax, UP))
u2 = unit(np.cross(ura_ax, u1))
for rr, st in ((9.3, "white_stained_glass"),):
    for k in range(720):
        th = 2 * math.pi * k / 720
        q = upc + rr * (u1 * math.cos(th) + u2 * math.sin(th))
        put(tuple(int(round(v)) for v in q), st, 4)

# ================================================================== NEPTUNE
NEP_R = 5.1
np_ = opos(*ORB["neptune"])
nep_fr = Frame(tilted_axis(28, EYE - np.array(np_, float)), radial(ORB["neptune"][1]))
NEP_OFF = view_lon_offset(nep_fr, np_, 0.0)


def neptune_color(d, fr, p):
    lat, lon = fr.latlon(d)
    lon = wrap(lon + NEP_OFF)
    e = (wrap(lon + 16) / 22.0) ** 2 + ((lat + 12) / 9.0) ** 2           # Great Dark Spot
    if e < 0.45:
        return "black_concrete"
    if e < 1.0:
        return "blue_terracotta"
    if -25 <= lat <= -19 and -38 < wrap(lon + 16) < 6:
        return "white_wool"                                                # companion clouds
    L = lat + 5 * (fbm(d, 2.5, seed=101) - 0.5)
    if 30 < L < 36 and fbm(d, 6, seed=102) > 0.5:
        return "white_wool"                                                # bright streaks
    if abs(L) > 64:
        return "lapis_block"
    if abs(L) < 9 or 22 < abs(L) < 30 or 44 < abs(L) < 50:
        return "light_blue_concrete"
    return "blue_wool"


body("neptune", np_, NEP_R, nep_fr, neptune_color, "blue_wool")

# ================================================================== COMET (above the plane, tail away from the sun)
CA = 322
head = np.array(opos(100, CA), float) + np.array([0, 15, 0])
tail_dir = unit(radial(CA) * 1.0 + UP * 0.12)
ion_dir = unit(radial(CA) * 1.0 + UP * 0.05 + tangent(CA) * 0.05)
dust_bend = tangent(CA) * -1.0
comet_cells = 0
for k in range(0, 300):
    s = k / 300 * 27.0
    for (dirv, bend, st, w0, w1) in ((tail_dir, dust_bend, "white_stained_glass", 1.2, 4.2),
                                     (ion_dir, None, "light_blue_stained_glass", 0.8, 1.6)):
        cen = head + dirv * s + (bend * (s / 27.0) ** 2 * 6.0 if bend is not None else 0)
        rad = w0 + (w1 - w0) * (s / 27.0)
        dens = 0.55 * (1 - s / 27.0) + 0.08
        for _ in range(3):
            o = np.array([rnd.gauss(0, rad * 0.5) for _ in range(3)])
            q = tuple(int(round(v)) for v in cen + o)
            if rnd.random() < dens and q not in W:
                put(q, st, 2)
                comet_cells += 1
for x in range(-3, 4):
    for y in range(-3, 4):
        for z in range(-3, 4):
            r2 = x * x + y * y + z * z
            q = (int(head[0]) + x, int(head[1]) + y, int(head[2]) + z)
            if r2 <= 1:
                put(q, "packed_ice" if r2 == 0 else "snow_block", 5)
            elif r2 <= 6.5:
                put(q, "white_stained_glass", 4)
BODIES.append(("comet", tuple(int(v) for v in head), 2.5))

# ================================================================== ORBIT LINES
SKIP = {"mercury": 2.5, "venus": 4.4, "earth": EARTH_R, "mars": 3.4, "jupiter": JUP_R,
        "saturn": 19.5, "uranus": 10.8, "neptune": NEP_R}
line_stats = {}
for name, (r, deg) in ORB.items():
    pc = np.array(opos(r, deg), float)
    n = 0
    for x in range(CX - r - 1, CX + r + 2):
        for z in range(CZ - r - 1, CZ + r + 2):
            dist = math.hypot(x - CX, z - CZ)
            if abs(dist - r) < 0.5:
                if math.hypot(x - pc[0], z - pc[2]) < SKIP[name] + 1.5:
                    continue
                p = (x, CY, z)
                if p not in W:
                    LINE.add(p)
                    n += 1
    line_stats[name] = n
removed = 0
OCC = set(W.keys())                       # everything except the orbit lines
for p in sorted(LINE):
    near = False
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for dz in (-1, 0, 1):
                q = (p[0] + dx, p[1] + dy, p[2] + dz)
                if q in OCC:
                    near = True
                    break
            if near:
                break
        if near:
            break
    if near:
        removed += 1
    else:
        put(p, "white_stained_glass", 0)

# ================================================================== labels
LABELS = [("sun", "GÜNEŞ", "#FFC43D", 14), ("mercury", "MERKÜR", "#B9B4AC", 5), ("venus", "VENÜS", "#F3D58A", 6),
          ("earth", "DÜNYA", "#6FC3FF", 6), ("moon", "AY", "#E6E6E6", 3.5), ("mars", "MARS", "#FF7A4D", 6),
          ("jupiter", "JÜPİTER", "#E8B27A", 9), ("saturn", "SATÜRN", "#F2DC9B", 9), ("uranus", "URANÜS", "#8FF5EE", 8),
          ("neptune", "NEPTÜN", "#6F8CFF", 8), ("ceres", "ASTEROİT KUŞAĞI", "#C8C8C8", 5), ("comet", "KUYRUKLU YILDIZ", "#D9F1FF", 5)]
bmap = {n: (c, R) for n, c, R in BODIES}
labels = []
top_of = {"sun": CY + SUN_R + 8.5, "saturn": None, "uranus": None}
for name, text, col, scale in LABELS:
    c, R = bmap[name]
    extra = {"saturn": 9.5, "uranus": 11.0, "sun": 7.5}.get(name, 0.0)
    y = c[1] + R + extra + 2.5
    labels.append({"name": name, "text": text, "color": col, "scale": scale, "pos": [c[0] + 0.5, round(y, 1), c[2] + 0.5]})
json.dump(labels, open(os.path.join(OUT, "labels.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

# ================================================================== output
blocks = [{"pos": list(p), "state": st} for p, (pr, st) in sorted(W.items(), key=lambda kv: (kv[0][1], kv[0][0], kv[0][2]))]
json.dump(blocks, open(os.path.join(OUT, "blocks.json"), "w"), separators=(",", ":"))
PROM_REMOVED -= set(W.keys())
json.dump([{"pos": list(p), "state": "minecraft:air"} for p in sorted(PROM_REMOVED)],
          open(os.path.join(OUT, "prom_remove.json"), "w"))
print("dropped prominence voxels", len(PROM_REMOVED))
FIRE = {p for p in FIRE if p not in W and W.get((p[0], p[1] - 1, p[2]), (0, ""))[1] == "minecraft:magma_block"}
json.dump([{"pos": list(p), "state": "minecraft:fire"} for p in sorted(FIRE)], open(os.path.join(OUT, "fire.json"), "w"))
print("fire blocks", len(FIRE))
xs = [p[0] for p in W]; ys = [p[1] for p in W]; zs = [p[2] for p in W]
print("blocks", len(blocks), "belt cells", belt, "ring cells", ring_cells, "comet", comet_cells)
print("bbox X %d..%d Y %d..%d Z %d..%d" % (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)))
print("orbit cells", line_stats, "line cells removed next to bodies", removed)
for n, c, R in BODIES:
    print("  %-9s centre %s R %.1f" % (n, c, R))
print("top states:", Counter(st.replace("minecraft:", "") for _, st in W.values()).most_common(40))

# ================================================================== previews
COL = {
    "shroomlight": (241, 147, 71), "ochre_froglight": (248, 236, 178), "glowstone": (226, 184, 104),
    "yellow_concrete": (241, 175, 21), "gold_block": (246, 208, 62), "orange_concrete": (224, 97, 1),
    "honeycomb_block": (229, 148, 30), "magma_block": (160, 70, 32), "black_terracotta": (37, 23, 16),
    "red_terracotta": (143, 61, 46), "orange_stained_glass": (226, 140, 60), "red_stained_glass": (175, 60, 55),
    "white_stained_glass": (236, 236, 236), "light_gray_stained_glass": (170, 170, 170),
    "light_blue_stained_glass": (120, 170, 226), "smooth_sandstone": (223, 214, 170), "sandstone": (216, 203, 155),
    "birch_planks": (192, 175, 121), "end_stone": (219, 222, 158), "white_terracotta": (209, 178, 161),
    "terracotta": (152, 94, 67), "orange_terracotta": (161, 83, 37), "brown_terracotta": (77, 51, 35),
    "light_gray_terracotta": (135, 106, 97), "yellow_terracotta": (186, 133, 35), "gray_terracotta": (57, 42, 35),
    "diamond_block": (98, 237, 228), "prismarine_bricks": (99, 171, 158), "light_blue_wool": (58, 175, 217),
    "blue_wool": (53, 57, 157), "blue_concrete": (44, 46, 143), "lapis_block": (31, 67, 140),
    "light_blue_concrete": (35, 137, 198), "white_wool": (233, 236, 236), "snow_block": (249, 254, 254),
    "green_concrete": (73, 91, 36), "moss_block": (89, 109, 45), "red_sandstone": (186, 99, 29),
    "andesite": (136, 136, 136), "stone": (125, 125, 125), "tuff": (108, 109, 102), "smooth_stone": (158, 158, 158),
    "cobblestone": (127, 127, 127), "cobbled_deepslate": (77, 77, 80), "deepslate": (80, 80, 82),
    "blackstone": (42, 35, 40), "basalt": (80, 81, 86), "granite": (149, 103, 85), "dripstone_block": (134, 107, 92),
    "calcite": (223, 224, 220), "packed_ice": (141, 180, 250), "black_concrete": (8, 10, 15), "blue_terracotta": (74, 59, 91),
}
unknown = set()


def colour(st):
    b = st.replace("minecraft:", "").split("[")[0]
    if b not in COL:
        unknown.add(b)
        return (255, 0, 255)
    return COL[b]


WP = dict(W)
for p in FIRE:
    WP[p] = (0, "minecraft:fire")
COL["fire"] = (255, 170, 40)
GLASSY = {p for p, (pr, st) in WP.items() if "glass" in st or st.endswith(":fire")}
FACES = []   # (centre, normal, corners, colour, shade)
FDEF = [((1, 0, 0), 0.80), ((-1, 0, 0), 0.80), ((0, 1, 0), 1.0), ((0, -1, 0), 0.55), ((0, 0, 1), 0.68), ((0, 0, -1), 0.68)]
for p, (pr, st) in WP.items():
    col = colour(st)
    g = p in GLASSY
    for (nx, ny, nz), sh in FDEF:
        q = (p[0] + nx, p[1] + ny, p[2] + nz)
        if q in WP and (q not in GLASSY or g):
            continue
        cx_, cy_, cz_ = p[0] + 0.5 + nx * 0.5, p[1] + 0.5 + ny * 0.5, p[2] + 0.5 + nz * 0.5
        if nx:
            cs = [(cx_, cy_ - .5, cz_ - .5), (cx_, cy_ + .5, cz_ - .5), (cx_, cy_ + .5, cz_ + .5), (cx_, cy_ - .5, cz_ + .5)]
        elif ny:
            cs = [(cx_ - .5, cy_, cz_ - .5), (cx_ + .5, cy_, cz_ - .5), (cx_ + .5, cy_, cz_ + .5), (cx_ - .5, cy_, cz_ + .5)]
        else:
            cs = [(cx_ - .5, cy_ - .5, cz_), (cx_ + .5, cy_ - .5, cz_), (cx_ + .5, cy_ + .5, cz_), (cx_ - .5, cy_ + .5, cz_)]
        FACES.append(((cx_, cy_, cz_), (nx, ny, nz), cs, col, sh * (0.93 if g else 1.0)))
FC = np.array([f[0] for f in FACES])
FN = np.array([f[1] for f in FACES], float)
FK = np.array([f[2] for f in FACES])                     # (n, 4, 3)
FCOL = np.array([f[3] for f in FACES], float)
FSH = np.array([f[4] for f in FACES])


def render(path, eye, target, fovx=90, w=1400, h=800, sky=(150, 190, 235)):
    from PIL import ImageDraw
    eye = np.array(eye, float)
    f = unit(np.array(target, float) - eye)
    r = unit(np.cross(f, UP))
    u = np.cross(r, f)
    vis = np.einsum("ij,ij->i", FN, eye - FC) > 0
    rel = FK[vis] - eye                                   # (m, 4, 3)
    zc = rel @ f
    ok = (zc > 0.6).all(axis=1)
    rel, zc = rel[ok], zc[ok]
    foc = (w / 2) / math.tan(math.radians(fovx / 2))
    sx = w / 2 + foc * (rel @ r) / zc
    sy = h / 2 - foc * (rel @ u) / zc
    cols = FCOL[vis][ok]
    shs = FSH[vis][ok]
    dist = np.linalg.norm(FC[vis][ok] - eye, axis=1)
    img = Image.new("RGB", (w, h), sky)
    dr = ImageDraw.Draw(img)
    for i in np.argsort(-dist):
        fog = min(0.45, dist[i] / 700.0)
        c = cols[i] * shs[i] * (1 - fog) + np.array(sky) * fog
        dr.polygon(list(zip(sx[i], sy[i])), fill=tuple(int(v) for v in c.clip(0, 255)))
    img.save(path)


print("unknown colours:", unknown)
VIEWS = {
    "player": (EYE, (CX, CY - 4, CZ), 100),
    "high": ((CX - 40, CY + 150, CZ - 210), (CX, CY, CZ + 10), 80),
    "sun": (np.array(SUN_C, float) + 55 * unit(EYE - np.array(SUN_C, float)), SUN_C, 55),
    "saturn": (np.array(sp, float) + 45 * unit(EYE - np.array(sp, float)), sp, 55),
    "jupiter": (np.array(jp, float) + 40 * unit(EYE - np.array(jp, float)), jp, 55),
    "earth": (np.array(ep, float) + 20 * unit(EYE - np.array(ep, float)), ep, 50),
    "uranus": (np.array(up_, float) + 32 * unit(EYE - np.array(up_, float)), up_, 55),
    "neptune": (np.array(np_, float) + 22 * unit(EYE - np.array(np_, float)), np_, 55),
}
if "--nopreview" not in sys.argv:
    want = [a for a in sys.argv[1:] if a in VIEWS] or list(VIEWS)
    for k in want:
        e, t, fv = VIEWS[k]
        render(os.path.join(OUT, "view_%s.png" % k), e, t, fovx=fv)
    print("previews written:", want)
