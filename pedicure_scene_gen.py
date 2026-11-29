#!/usr/bin/env python3
"""Pedicure scene: seated skin figure (bare feet, toe separators, painted nails) on a spa throne,
kneeling nail technician painting a toenail, bubbling foot basin, props. Writes scene.json + water.json + previews."""
import sys, json, math, os
from collections import Counter
sys.path.insert(0, r"C:/Users/remix/.claude/skills/mc-skin-statue/scripts")
import skin_statue as ss
from PIL import Image, ImageDraw

S = 3
SP = r"C:/Users/remix/AppData/Local/Temp/claude/72e4fea5a5f61368/445e0d2b-66e5-4020-a443-2aecefed2f85/scratchpad"
HERE = os.path.dirname(os.path.abspath(__file__))
SKIN = os.path.join(HERE, "pedicure_client_skin.png")   # https://minesk.in/a1ca42f2085b4aa480b76599cb2a7e6d
WORK = os.path.join(HERE, "pedicure_out"); os.makedirs(WORK, exist_ok=True)

# ---------------------------------------------------------------- anchors
XC, ZC, Y0C = 638, -321, 148          # client faces south: x = XC+(a-23), y = Y0C+b, z = ZC-(c-11)
XT, ZT, YT = XC + 9, ZC + 62, 140     # technician faces north: x = XT-(a-23), y = YT+b, z = ZT+(c-11)
FLOOR_Y = 138

W = {}        # pos -> (prio, state)
WATER = set()

def put(p, st, pr=0):
    if not st.startswith("minecraft:"):
        st = "minecraft:" + st
    o = W.get(p)
    if o is None or pr >= o[0]:
        W[p] = (pr, st)

def cw(a, b, c): return (XC + (a - 23), Y0C + b, ZC - (c - 11))
def tw(a, b, c): return (XT - (a - 23), YT + b, ZT + (c - 11))
def cput(a, b, c, st, pr=0): put(cw(a, b, c), st, pr)
def tput(a, b, c, st, pr=0): put(tw(a, b, c), st, pr)

def rng(p, q): return range(min(p, q), max(p, q) + 1)

def cbox(a0, a1, b0, b1, c0, c1, st, pr=0):
    for a in rng(a0, a1):
        for b in rng(b0, b1):
            for c in rng(c0, c1):
                cput(a, b, c, st, pr)

def wbox(x0, x1, y0, y1, z0, z1, st, pr=0):
    for x in rng(x0, x1):
        for y in rng(y0, y1):
            for z in rng(z0, z1):
                put((x, y, z), st, pr)

# ---------------------------------------------------------------- figure voxelizer (uses the skill's tested UV mapping)
def pix(im, uv, w, h, d, Wb, Hb, Db, x, y, z, face, mirror):
    cx, cy, cz = min(max(x, 0), Wb - 1), min(max(y, 0), Hb - 1), min(max(z, 0), Db - 1)
    if face in ("front", "back"): i, j = cx // S, cy // S
    elif face in ("right", "left"): i, j = cz // S, cy // S
    else: i, j = cx // S, cz // S
    return im.getpixel(ss.face_uv(uv, w, h, d, face, i, j, mirror))

def voxelize(im, slim, xform, prio, match, core="stone"):
    out = {}
    def mput(m, st, pr):
        o = out.get(m)
        if o is None or pr >= o[0]:
            out[m] = (pr, st)
    for name, a0, b0, c0, w, h, d, iuv, ouv, skipb, mirror in ss.parts(slim, False):
        Wb, Hb, Db = w * S, h * S, d * S
        geo = (a0, b0, c0, Wb, Hb, Db)
        if ouv is not None:
            for x in range(-1, Wb + 1):
                for y in range(-1, Hb + 1):
                    for z in range(-1, Db + 1):
                        if 0 <= x < Wb and 0 <= y < Hb and 0 <= z < Db: continue
                        if skipb and y == -1: continue
                        fs = sorted(ss.faces_of(x, y, z, (-1, -1, -1), (Wb, Hb, Db)), key=ss.ORDER.index)
                        p = pix(im, ouv, w, h, d, Wb, Hb, Db, x, y, z, fs[0], mirror)
                        if p[3] < 128: continue
                        m = xform(name, geo, x, y, z)
                        if m is None: continue
                        mput(m, match(p[:3]), prio(name, y, False))
        for x in range(Wb):
            for y in range(Hb):
                for z in range(Db):
                    m = xform(name, geo, x, y, z)
                    if m is None: continue
                    fs = ss.faces_of(x, y, z, (0, 0, 0), (Wb - 1, Hb - 1, Db - 1))
                    if not fs:
                        st = "minecraft:" + core
                    else:
                        fs.sort(key=ss.ORDER.index)
                        p = pix(im, iuv, w, h, d, Wb, Hb, Db, x, y, z, fs[0], mirror)
                        st = match(p[:3]) if p[3] >= 128 else "minecraft:" + core
                    mput(m, st, prio(name, y, True))
    return out

# ---------------------------------------------------------------- client: seated, legs straight forward, bare feet
def client_xform(name, geo, x, y, z):
    a0, b0, c0, Wb, Hb, Db = geo
    if name in ("rleg", "lleg"):
        A0 = 11 if name == "rleg" else 25          # legs spread 1 block each
        c = -6 * S + y                              # hip at the back, sole at the front
        if c < -12:
            return None                             # foot region: sculpted separately
        return (A0 + x, 8 * S + (Db - 1 - z), c)    # back of leg faces down
    return (a0 * S + x, b0 * S + y, c0 * S + z)

def client_texture(im):
    cim = im.copy()
    base, light, dark = (0x44, 0x35, 0x28), (0x4e, 0x3c, 0x2d), (0x38, 0x28, 0x1b)
    for u, v in ((0, 16), (16, 48)):                # inner legs: bare skin below the knee
        for r in range(7, 12):
            for col in range(16):
                if 4 <= col <= 7: cc = light if (col + r) % 3 == 0 else base
                elif col >= 12: cc = dark
                else: cc = base
                cim.putpixel((u + col, v + 4 + r), cc + (255,))
    for u, v in ((0, 32), (0, 48)):                 # jeans overlay: rolled up to the knee with a cuff
        for col in range(16):
            cim.putpixel((u + col, v + 4 + 6), (110, 178, 222, 255))
            for r in range(7, 12):
                cim.putpixel((u + col, v + 4 + r), (0, 0, 0, 0))
    return cim

SKINB, SOLE, NATN = "brown_terracotta", "terracotta", "white_terracotta"
POL, FOAM = "magenta_concrete", "lime_concrete"
TOES = [(20, 22, 44, 3), (17, 18, 43, 2), (14, 15, 42, 2), (11, 12, 41, 2), (9, 9, 40, 2)]   # right foot
GAPS = [19, 16, 13, 10]

def sculpt_foot(mirror, paint):
    vox = {}
    def P(a, b, c, st):
        if mirror: a = 47 - a
        vox[(a, b, c)] = st
    for a in range(11, 23):                         # heel + midfoot (sole faces the technician)
        for b in range(24, 36):
            for c in range(-18, -12):
                if b == 24 and (c == -18 or a in (11, 22)): continue      # rounded heel
                if b == 25 and c == -18 and a in (11, 22): continue
                P(a, b, c, SOLE if c == -18 else SKINB)
    for a in range(13, 21):                         # heel bulge
        for c in range(-17, -13):
            P(a, 23, c, SKINB)
    for b in (29, 30):                              # outer ankle bone
        for c in (-12, -11):
            P(10, b, c, SKINB)
    for b in range(32, 36):                         # foot widens towards the ball
        for c in range(-18, -13):
            P(10, b, c, SOLE if c == -18 else SKINB)
    for b in (36, 37):                              # ball of the foot
        for a in range(9, 23):
            for c in range(-18, -12 if b == 36 else -13):
                if a == 9 and b == 36: continue
                P(a, b, c, SOLE if c == -18 else SKINB)
    for a in range(12, 22):                         # instep
        P(a, 36, -12, SKINB); P(a, 36, -11, SKINB); P(a, 37, -13, SKINB)
    for k, (lo, hi, top, th) in enumerate(TOES):
        dors = -18 + th - 1
        for a in range(lo, hi + 1):
            for b in range(38, top + 1):
                for c in range(-18, -18 + th):
                    if th == 3 and b == top and c == -18: continue
                    nail = (b == top) or (c == dors and b >= top - 2)
                    if nail:
                        m = paint[k]
                        st = POL if m == 'p' else NATN if m == 'n' else (POL if c == dors else NATN)
                    else:
                        st = SOLE if c == -18 else SKINB
                    P(a, b, c, st)
    for g in GAPS:                                  # foam toe separator, puffs out on the sole side
        for b in (38, 39, 40):
            for c in (-19, -18, -17, -16):
                if c == -19 and b == 40: continue
                P(g, b, c, FOAM)
    for a in range(10, 22):
        P(a, 38, -15, FOAM); P(a, 39, -15, FOAM)
    return vox

# ---------------------------------------------------------------- technician: kneeling, left arm forward
def tech_xform(name, geo, x, y, z):
    a0, b0, c0, Wb, Hb, Db = geo
    if name == "larm":                              # reaching forward to the toes
        return (a0 * S + x, 14 * S + (Db - 1 - z), -6 * S + y)
    if name in ("rleg", "lleg"):
        if y >= 6 * S:                              # thigh: vertical
            return (a0 * S + x, y - 6 * S, c0 * S + z)
        return (a0 * S + x, z, 2 * S + (6 * S - 1 - y))   # shin: lying on the floor behind
    return (a0 * S + x, (b0 - 6) * S + y, c0 * S + z)

C = {
    'H': (98, 56, 32), 'h': (132, 80, 46), 'k': (70, 38, 22),
    'S': (228, 184, 152), 's': (206, 160, 128),
    'W': (245, 245, 245), 'I': (60, 40, 28), 'L': (40, 25, 20), 'B': (84, 48, 26),
    'P': (236, 146, 146), 'M': (200, 78, 92), 'G': (240, 200, 60),
    'T': (24, 128, 140), 't': (18, 100, 112), 'w': (236, 236, 236), 'K': (16, 90, 100),
    'V': (122, 42, 173), 'N': (58, 60, 68), 'n': (74, 76, 86), 'O': (236, 236, 236), 'o': (170, 170, 170),
    '.': None,
}

def paint_tech():
    T = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    def rect(uv, w, h, d, face):
        u, v = uv
        return {"top": (u + d, v, w, d), "bottom": (u + d + w, v, w, d), "right": (u, v + d, d, h),
                "front": (u + d, v + d, w, h), "left": (u + d + w, v + d, d, h),
                "back": (u + 2 * d + w, v + d, w, h)}[face]
    def paint(uv, w, h, d, face, rows):
        x0, y0, fw, fh = rect(uv, w, h, d, face)
        assert len(rows) == fh and all(len(r) == fw for r in rows), (face, uv)
        for j, row in enumerate(rows):
            for i, ch in enumerate(row):
                col = C[ch]
                if col is not None:
                    T.putpixel((x0 + i, y0 + j), col + (255,))
    def solid(uv, w, h, d, face, fn):
        x0, y0, fw, fh = rect(uv, w, h, d, face)
        paint(uv, w, h, d, face, ["".join(fn(i, j) for i in range(fw)) for j in range(fh)])
    # head
    hd = ((0, 0), 8, 8, 8)
    paint(*hd, "front", ["HHHHHHHH", "HhHHHHSH", "HSSSSSSH", "SBBSSBBS",
                         "SLLSSLLS", "SWISSIWS", "SPSMMSPS", "SSSSSSSS"])
    side = ["HHHHHHHH", "HHHHHHHH", "HHHhHHSS", "HHHSSSSS", "HHHsSSSS", "HHHsSSSS", "HHHGSSSS", "HHSSSSSS"]
    paint(*hd, "right", side)
    paint(*hd, "left", [r[::-1] for r in side])
    paint(*hd, "back", ["HHHhHHHH", "HHhHHhHH", "HHHHkHHH", "HhHkkHhH",
                        "HHHHHHHH", "HHhHHhHH", "HHHHHHHH", "HSSSSSSH"])
    solid(*hd, "top", lambda i, j: "h" if i % 3 == 1 else "H")
    solid(*hd, "bottom", lambda i, j: "S")
    hat = ((32, 0), 8, 8, 8)
    solid(*hat, "top", lambda i, j: "h" if i % 3 == 0 else "H")
    paint(*hat, "front", ["HHHHHHHH", "HHH....."] + ["........"] * 6)
    hside = ["HHHHHHHH", "HHHHHHHH", "HHHHHHHH", "HH......", "HH......", "HH......", "H.......", "........"]
    paint(*hat, "right", hside)
    paint(*hat, "left", [r[::-1] for r in hside])
    paint(*hat, "back", ["HHHHHHHH"] * 7 + ["........"])
    # body: teal tunic
    bd = ((16, 16), 8, 12, 4)
    paint(*bd, "front", ["TTwSSwTT", "TTTwwTTT", "TTTTTTTT", "TGGTTTTT", "TTTTTTTT", "TTTTTTTT",
                         "TTTTTTwT", "TTTTTKKT", "TTTTTKKT", "tttttttt", "TTTTTTTT", "TTTTTTTT"])
    solid(*bd, "back", lambda i, j: "t" if j == 9 else "T")
    solid(*bd, "right", lambda i, j: "t" if j == 9 else "T")
    solid(*bd, "left", lambda i, j: "t" if j == 9 else "T")
    solid(*bd, "top", lambda i, j: "T")
    solid(*bd, "bottom", lambda i, j: "T")
    # slim arms: short teal sleeve, skin forearm, purple nitrile glove
    def armrow(j, back=False):
        return "T" if j < 3 else "w" if j == 3 else ("s" if back else "S") if j < 9 else "V"
    for uv in ((40, 16), (32, 48)):
        ar = (uv, 3, 12, 4)
        for face in ("front", "right", "left"):
            solid(*ar, face, lambda i, j: armrow(j))
        solid(*ar, "back", lambda i, j: armrow(j, True))
        solid(*ar, "top", lambda i, j: "T")
        solid(*ar, "bottom", lambda i, j: "V")
    # legs: charcoal trousers, white clogs
    for uv in ((0, 16), (16, 48)):
        lg = (uv, 4, 12, 4)
        for face in ("front", "back", "right", "left"):
            solid(*lg, face, lambda i, j, f=face: "O" if j == 11 else ("n" if f == "front" and i == 1 else "N"))
        solid(*lg, "top", lambda i, j: "N")
        solid(*lg, "bottom", lambda i, j: "o")
    return T

# ---------------------------------------------------------------- build figures
match = ss.Matcher()
im = Image.open(SKIN).convert("RGBA")
cim = client_texture(im)
cm = voxelize(cim, True, client_xform, lambda n, y, inner: 3 if inner else 1, match)
for (a, b, c), (pr, st) in cm.items():
    put(cw(a, b, c), st, pr)
for (a, b, c), st in sculpt_foot(False, "nnhpp").items():     # right foot (west): in progress, little toes done
    put(cw(a, b, c), st, 6)
for (a, b, c), st in sculpt_foot(True, "ppppp").items():      # left foot: done
    put(cw(a, b, c), st, 6)

tim = paint_tech()
tim.save(WORK + "/tech_skin.png")
tm = voxelize(tim, True, tech_xform,
              lambda n, y, inner: (4 if (n in ("rleg", "lleg") and y >= 18) else 3) if inner else 1, match)
for (a, b, c), (pr, st) in tm.items():
    put(tw(a, b, c), st, pr)
# hair bun with pink scrunchie at the back of the head
for a in range(17, 31):
    for b in range(64, 77):
        for c in range(24, 32):
            da, db, dc = (a - 23.5) / 5.2, (b - 70) / 5.2, (c - 27.5) / 3.8
            if da * da + db * db + dc * dc <= 1.0:
                ring = c <= 25 and ((a - 23.5) ** 2 + (b - 70) ** 2) >= 3.6 ** 2
                st = "pink_concrete" if ring else ("terracotta" if (a + b + c) % 5 == 0 else "brown_terracotta")
                tput(a, b, c, st, 3)

# polish brush in the technician's left hand, bristles on the 3rd toe of the right foot
BY = Y0C + 43                                                 # just above the 3rd toe (top b=42)
for x in (XC - 9, XC - 8):
    for y in (BY, BY + 1):
        for z in (ZC + 31, ZC + 32):
            put((x, y, z), "black_concrete", 6)
put((XC - 8, BY, ZC + 30), "light_gray_concrete", 6)
put((XC - 8, BY, ZC + 29), "magenta_wool", 6)
put((XC - 8, BY, ZC + 28), "magenta_wool", 6)
# open polish bottle in the technician's right hand
bx0, bz0 = XC + 23, ZT - 2
for x in range(bx0, bx0 + 4):
    for z in range(bz0, bz0 + 4):
        for y in range(151, 157):
            inner = bx0 < x < bx0 + 3 and bz0 < z < bz0 + 3 and y < 156
            put((x, y, z), "magenta_concrete" if inner else "magenta_stained_glass", 6)
for x in (bx0 + 1, bx0 + 2):
    for z in (bz0 + 1, bz0 + 2):
        put((x, 157, z), "magenta_stained_glass", 6)

# ---------------------------------------------------------------- spa throne (client frame)
LEATHER, TUFT, FRAME, GOLD, DARK = "white_concrete", "light_gray_concrete", "smooth_quartz", "gold_block", "polished_blackstone"
PB = FLOOR_Y + 1 - Y0C                                       # pedestal bottom (on the floor)
cbox(-8, 70, PB, 2, -28, 29, FRAME)                          # pedestal lower tier
cbox(-6, 68, 3, 11, -26, 27, "quartz_bricks")                # upper tier
for a in rng(-8, 70):
    for c in rng(-28, 29):
        if a in (-8, 70) or c in (-28, 29):
            cput(a, PB, c, DARK)                             # dark kick line
            cput(a, 2, c, GOLD)                              # gold edge, lower tier
for a in rng(-6, 68):
    for c in rng(-26, 27):
        if a in (-6, 68) or c in (-26, 27):
            cput(a, 11, c, GOLD)
cbox(-5, 52, 12, 17, -6, 27, FRAME)                          # chair frame
for a in rng(-5, 52):
    for c in rng(-6, 27):
        if a in (-5, 52) or c in (-6, 27):
            cput(a, 17, c, GOLD)
throne = []
def tbox(a0, a1, b0, b1, c0, c1):
    for a in rng(a0, a1):
        for b in rng(b0, b1):
            for c in rng(c0, c1):
                throne.append((a, b, c))
tbox(10, 37, 18, 22, -6, 18)                                 # seat + leg rest
tbox(0, 9, 32, 35, 3, 19); tbox(38, 47, 32, 35, 3, 19)       # slim padded arm rests under the hands
tbox(-2, 49, 18, 71, 19, 25)                                 # backrest (only behind the body)
def crest_top(a): return 102 - round(14 * ((a - 23.5) / 22.5) ** 2)
for a in rng(2, 45):                                         # headrest behind the head
    for b in rng(72, crest_top(a)):
        for c in rng(25, 30):
            throne.append((a, b, c))
tset = set(throne)
for (a, b, c) in tset:
    st = LEATHER
    if (a % 6 == 0 and b % 6 == 0) or (a % 6 == 3 and b % 6 == 3):
        st = TUFT
    top = (a, b + 1, c) not in tset
    edge = (top and b >= 32 and (c in (3, 19, 25, 30) or a in (-2, 49, 2, 45, 0, 9, 38, 47))) \
        or (c == 19 and a in (-2, 49) and b <= 71)
    cput(a, b, c, GOLD if edge else st)
for a0 in (3, 42):                                           # gold posts under the arm rests
    for c0 in (5, 15):
        cbox(a0, a0 + 2, 18, 31, c0, c0 + 2, GOLD)
for a in range(19, 29):                                      # little gold crown on the crest
    cput(a, 103, 27, GOLD); cput(a, 103, 28, GOLD)
for a in (19, 21, 23, 24, 26, 28):
    for b in range(104, 107 if a in (23, 24) else 106):
        cput(a, b, 27, GOLD); cput(a, b, 28, GOLD)
cput(23, 107, 27, "lantern[hanging=false]"); cput(24, 107, 28, "lantern[hanging=false]")

# pink towel under the calves, draping over the basin edge
cbox(10, 37, 23, 23, -6, -1, "pink_wool")
cbox(10, 37, 21, 23, -7, -7, "pink_wool")

# ---------------------------------------------------------------- bubbling foot basin under the feet
for a in rng(6, 41):
    for c in rng(-24, -7):
        wall = a in (6, 7, 40, 41) or c in (-24, -23, -8, -7)
        for b in rng(12, 20):
            if wall:
                outer = a in (6, 41) or c in (-24, -7)
                cput(a, b, c, GOLD if (outer and b == 18) else "quartz_block")
            elif b <= 16:
                cput(a, b, c, "smooth_quartz")
            elif b == 17:
                cput(a, b, c, "sea_lantern" if ((a // 2) + (c // 2)) % 2 == 0 else "soul_sand")
            elif b in (18, 19):
                WATER.add(cw(a, b, c))

# rolled towels on the pedestal by the basin (west side)
def towel_roll(ac, bc, c0, c1, col):
    for a in range(int(ac - 3), int(ac + 4)):
        for b in range(int(bc - 3), int(bc + 4)):
            if (a - ac) ** 2 + (b - bc) ** 2 <= 2.6 ** 2:
                for c in rng(c0, c1):
                    end = c in (c0, c1) and (a - ac) ** 2 + (b - bc) ** 2 <= 1.2 ** 2
                    cput(a, b, c, "white_concrete" if end else col)
towel_roll(-2.5, 14.5, -24, -15, "white_wool")
towel_roll(2.5, 14.5, -24, -15, "pink_wool")
towel_roll(0, 19.3, -23, -16, "white_wool")

# ---------------------------------------------------------------- sign "PEDİKÜR" on both long sides of the pedestal
FONT = {
    'P': ["####.", "#...#", "#...#", "####.", "#....", "#....", "#...."],
    'E': ["#####", "#....", "#....", "####.", "#....", "#....", "#####"],
    'D': ["####.", "#...#", "#...#", "#...#", "#...#", "#...#", "####."],
    'İ': [".###.", "..#..", "..#..", "..#..", "..#..", "..#..", ".###."],
    'K': ["#...#", "#..#.", "#.#..", "##...", "#.#..", "#..#.", "#...#"],
    'Ü': ["#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    'R': ["####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"],
}
DOTS = {'İ': [2], 'Ü': [1, 3]}
def sign(word, a_face, west):
    z_mid = ZC + 10
    total = len(word) * 6 - 1
    for k, ch in enumerate(word):
        for i in range(5):
            off = k * 6 + i - total // 2
            z = z_mid + off if west else z_mid - off
            for r, row in enumerate(FONT[ch]):
                if row[i] == '#':
                    put((XC + (a_face - 23), Y0C + 9 - r, z), POL, 2)
            if i in DOTS.get(ch, []):
                put((XC + (a_face - 23), Y0C + 11, z), POL, 2)
sign("PEDİKÜR", -7, True)
sign("PEDİKÜR", 69, False)

# ---------------------------------------------------------------- tea table on the east platform
ta, tc = 61, 5
for a in rng(ta - 6, ta + 6):
    for c in rng(tc - 6, tc + 6):
        r2 = (a - ta) ** 2 + (c - tc) ** 2
        if r2 <= 4.3 ** 2: cput(a, 12, c, "dark_oak_planks")
        if r2 <= 6.3 ** 2: cput(a, 38, c, GOLD if r2 > 5.4 ** 2 else "dark_oak_planks")
cbox(ta - 1, ta, 13, 37, tc - 1, tc, GOLD)
ga, gc = 62, 7                                               # tea glass on a red saucer
for a in rng(ga - 3, ga + 3):
    for c in rng(gc - 3, gc + 3):
        if (a - ga) ** 2 + (c - gc) ** 2 <= 3.2 ** 2:
            cput(a, 39, c, "red_concrete")
for b in range(40, 46):
    for a in rng(ga - 1, ga + 1):
        for c in rng(gc - 1, gc + 1):
            centre = a == ga and c == gc
            if b == 41 and abs(a - ga) + abs(c - gc) == 2: continue    # tulip waist
            if centre:
                if b <= 44: cput(a, b, c, "red_stained_glass")
            else:
                cput(a, b, c, "glass")
cput(ga + 3, 40, gc - 1, "quartz_block"); cput(ga + 3, 40, gc, "quartz_block")   # sugar cubes
pa, pc = 57, 2                                               # plate of lokum
for a in rng(pa - 2, pa + 2):
    for c in rng(pc - 2, pc + 2):
        if abs(a - pa) + abs(c - pc) <= 3:
            cput(a, 39, c, "white_concrete")
for (a, c, col) in ((pa - 1, pc - 1, "pink_concrete"), (pa + 1, pc - 1, "white_wool"), (pa, pc + 1, "pink_concrete"),
                    (pa - 1, pc + 1, "white_wool"), (pa + 1, pc + 1, "pink_concrete")):
    cput(a, 40, c, col)

# ---------------------------------------------------------------- nail polish cart (east of the technician)
cx0, cx1, cz0, cz1 = XC + 36, XC + 52, ZT - 12, ZT + 6
for x, z in ((cx0, cz0), (cx1, cz0), (cx0, cz1), (cx1, cz1)):
    put((x, 139, z), "black_concrete")
    wbox(x, x, 140, 172, z, z, GOLD)
for y in (146, 158, 172):
    wbox(cx0, cx1, y, y, cz0, cz1, "smooth_quartz")
for x in rng(cx0, cx1):
    for z in rng(cz0, cz1):
        if x in (cx0, cx1) or z in (cz0, cz1):
            put((x, 173, z), GOLD)
cols = ["red", "magenta", "pink", "purple", "blue", "light_blue", "cyan", "lime", "yellow", "orange", "white", "black"]
k = 0
for zi in (2, 8, 14):
    for xi in (2, 6, 10, 13):
        col = cols[k % len(cols)]; k += 1
        x0, z0 = cx0 + xi, cz0 + zi
        wbox(x0, x0 + 1, 173, 175, z0, z0 + 1, col + "_concrete", 1)
        wbox(x0, x0, 176, 177, z0, z0, "gold_block" if col == "black" else "black_concrete", 1)
def cart_roll(xc, z0, z1, y0, col):
    for x in range(xc - 3, xc + 4):
        for y in range(y0, y0 + 6):
            if (x - xc) ** 2 + (y - (y0 + 2.5)) ** 2 <= 2.6 ** 2:
                wbox(x, x, y, y, z0, z1, col)
cart_roll(cx0 + 5, cz0 + 2, cz1 - 2, 159, "white_wool")
cart_roll(cx0 + 11, cz0 + 2, cz1 - 2, 159, "pink_wool")
cart_roll(cx0 + 8, cz0 + 2, cz1 - 2, 147, "light_blue_wool")

# ---------------------------------------------------------------- kilim rug under the kneeling technician
for a in rng(2, 45):
    for c in rng(-3, 31):
        ra, rc = a - 2, c + 3
        d = min(ra, rc, 43 - ra, 34 - rc)
        if d == 0: st = "blue_terracotta"
        elif d == 1: st = "yellow_terracotta"
        elif d == 2: st = "blue_terracotta"
        else:
            st = "red_terracotta"
            for cc in (8, 17, 26):
                dd = abs(ra - 21.5) + abs(rc - cc) * 1.3
                if dd < 2.5: st = "white_terracotta"; break
                if dd < 5.5: st = "orange_terracotta"; break
                if dd < 7: st = "black_terracotta"; break
        tput(a, -1, c, st)

# ---------------------------------------------------------------- potted palm (north-west corner)
px_, pz_ = XC - 36, ZC - 24
for x in range(px_ - 5, px_ + 6):
    for z in range(pz_ - 5, pz_ + 6):
        r2 = (x - px_) ** 2 + (z - pz_) ** 2
        for y in range(139, 148):
            rr = 4.6 + (y - 139) * 0.08
            if r2 <= rr * rr:
                inner = r2 <= (rr - 1.2) ** 2
                if y == 147:
                    put((x, y, z), "rooted_dirt" if inner else GOLD)
                elif not inner or y == 139:
                    put((x, y, z), "white_terracotta" if y != 143 else "pink_terracotta")
wbox(px_, px_, 148, 178, pz_, pz_, "jungle_log[axis=y]")
for k in range(9):
    th = k * 2 * math.pi / 9
    for t in range(1, 13):
        fx = px_ + math.cos(th) * t
        fz = pz_ + math.sin(th) * t
        fy = 179 + 2 - (t * t) / 18.0
        for w in (-1, 0, 1):
            if w and (t < 3 or t > 11): continue
            x = round(fx - math.sin(th) * w)
            z = round(fz + math.cos(th) * w)
            put((x, round(fy), z), "jungle_leaves[persistent=true]")
wbox(px_ - 1, px_ + 1, 179, 180, pz_ - 1, pz_ + 1, "jungle_leaves[persistent=true]")

# ---------------------------------------------------------------- salon floor (with froglight lamps) + corner lanterns
FX0, FX1, FZ0, FZ1 = XC - 42, XC + 56, ZC - 30, ZC + 84
for x in rng(FX0, FX1):
    for z in rng(FZ0, FZ1):
        d = min(x - FX0, FX1 - x, z - FZ0, FZ1 - z)
        if d <= 1: st = "magenta_terracotta"
        elif d == 2: st = GOLD
        elif (x - FX0) % 12 == 6 and (z - FZ0) % 12 == 6: st = "pearlescent_froglight"
        else: st = "calcite" if (((x - FX0) // 6) + ((z - FZ0) // 6)) % 2 == 0 else "polished_diorite"
        put((x, FLOOR_Y, z), st, -1)
for x, z in ((FX0 + 1, FZ0 + 1), (FX1 - 1, FZ0 + 1), (FX0 + 1, FZ1 - 1), (FX1 - 1, FZ1 - 1)):
    wbox(x, x, 139, 143, z, z, "quartz_pillar[axis=y]")
    put((x, 144, z), "lantern[hanging=false]")

# ---------------------------------------------------------------- output
# (interiors stay solid on purpose: hollow boxes would let mobs spawn inside the throne)
blocks =[{"pos": list(p), "state": st} for p, (pr, st) in sorted(W.items(), key=lambda kv: (kv[0][1], kv[0][0], kv[0][2]))]
json.dump(blocks, open(WORK + "/scene.json", "w"), separators=(",", ":"))
json.dump([{"pos": list(p), "state": "minecraft:water"} for p in sorted(WATER)], open(WORK + "/water.json", "w"))
xs = [p[0] for p in W]; ys = [p[1] for p in W]; zs = [p[2] for p in W]
print("blocks", len(blocks), "water", len(WATER))
print("bbox X %d..%d Y %d..%d Z %d..%d" % (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)))
print("client colour map:", {"#%02x%02x%02x" % k: v.replace("minecraft:", "") for k, v in match.cache.items()})
print("top states:", Counter(st for _, st in W.values()).most_common(25))

# ---------------------------------------------------------------- previews
COL = {k: v for k, v in ss.PAL.items()}
COL.update({"smooth_quartz": (236, 230, 223), "quartz_bricks": (234, 229, 221), "quartz_pillar": (235, 230, 224),
            "soul_sand": (81, 62, 50), "sea_lantern": (172, 199, 190), "water": (63, 118, 228), "glass": (215, 235, 240),
            "red_stained_glass": (153, 51, 51), "magenta_stained_glass": (178, 76, 216), "lantern": (255, 200, 80),
            "pearlescent_froglight": (240, 210, 215), "jungle_log": (85, 67, 25), "jungle_leaves": (48, 140, 40),
            "rooted_dirt": (144, 104, 77), "calcite": (223, 224, 220), "polished_diorite": (192, 193, 194)})
unknown = set()
def colour(st):
    base = st.replace("minecraft:", "").split("[")[0]
    if base not in COL:
        unknown.add(base); return (255, 0, 255)
    return COL[base]
VOX = {p: colour(st) for p, (pr, st) in W.items()}
for p in WATER: VOX[p] = COL["water"]
print("unknown colours:", unknown)

def iso(path, sx, sz, s=3):
    rx, rz, fx, fz = sz, -sx, -sx, -sz
    def proj(x, y, z):
        return ((x * rx + z * rz) * 0.866 * s, -((x * fx + z * fz) * 0.5 + y) * s)
    order = sorted(VOX, key=lambda p: sx * p[0] + p[1] + sz * p[2])
    us, vs = [], []
    for (x, y, z) in VOX:
        u, v = proj(x, y, z); us.append(u); vs.append(v)
    u0, u1, v0, v1 = min(us) - 3 * s, max(us) + 3 * s, min(vs) - 3 * s, max(vs) + 3 * s
    img = Image.new("RGB", (int(u1 - u0) + 1, int(v1 - v0) + 1), (200, 225, 245))
    dr = ImageDraw.Draw(img)
    def poly(pts, col, k):
        dr.polygon([(proj(*p)[0] - u0, proj(*p)[1] - v0) for p in pts], fill=tuple(int(c * k) for c in col))
    X = 1 if sx > 0 else 0; Z = 1 if sz > 0 else 0
    for (x, y, z) in order:
        col = VOX[(x, y, z)]
        if (x, y + 1, z) not in VOX:
            poly([(x, y + 1, z), (x + 1, y + 1, z), (x + 1, y + 1, z + 1), (x, y + 1, z + 1)], col, 1.0)
        if (x + sx, y, z) not in VOX:
            poly([(x + X, y, z), (x + X, y + 1, z), (x + X, y + 1, z + 1), (x + X, y, z + 1)], col, 0.78)
        if (x, y, z + sz) not in VOX:
            poly([(x, y, z + Z), (x + 1, y, z + Z), (x + 1, y + 1, z + Z), (x, y + 1, z + Z)], col, 0.62)
    img.save(path)

def ortho(path, view, s=3):
    xs = [p[0] for p in VOX]; ys = [p[1] for p in VOX]; zs = [p[2] for p in VOX]
    x0, x1, y0, y1, z0, z1 = min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)
    best = {}
    for (x, y, z), col in VOX.items():
        if view == "west": key, dep, u, v = (z, y), x, z - z0, y1 - y
        elif view == "east": key, dep, u, v = (z, y), -x, z1 - z, y1 - y
        elif view == "south": key, dep, u, v = (x, y), -z, x - x0, y1 - y
        elif view == "north": key, dep, u, v = (x, y), z, x1 - x, y1 - y
        else: key, dep, u, v = (x, z), -y, x - x0, z - z0
        if key not in best or dep < best[key][0]:
            best[key] = (dep, col, u, v)
    deps = [b[0] for b in best.values()]
    dmin, dmax = min(deps), max(deps)
    wdt = (z1 - z0 + 1) if view in ("west", "east") else (x1 - x0 + 1)
    hgt = (z1 - z0 + 1) if view == "top" else (y1 - y0 + 1)
    img = Image.new("RGB", (wdt, hgt), (200, 225, 245))
    for dep, col, u, v in best.values():
        k = 1.0 - 0.45 * (dep - dmin) / max(1, dmax - dmin)
        img.putpixel((u, v), tuple(int(c * k) for c in col))
    img.resize((wdt * s, hgt * s), Image.NEAREST).save(path)

if "--nopreview" not in sys.argv:
    iso(WORK + "/iso_sw.png", -1, 1)
    iso(WORK + "/iso_se.png", 1, 1)
    iso(WORK + "/iso_nw.png", -1, -1)
    for v in ("west", "south", "east", "top"):
        ortho(WORK + "/ortho_%s.png" % v, v)
    print("previews written")
