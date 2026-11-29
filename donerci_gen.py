# "TUNCAY USTA HATAY SOSLU DONER" shop. World frame. Front faces NORTH (toward the player at -104,138,99).
# Building X -116..-92, Z 109..122, floor y 137. Terrace Z 104..108. Entities tag "dnr".
#   python donerci_gen.py            -> dry run
#   python donerci_gen.py blocks     -> place blocks
#   python donerci_gen.py deco       -> display entities
#   python donerci_gen.py redeco     -> kill tag dnr, then deco
import json, math, random, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor
random.seed(2911)
URL = "http://127.0.0.1:25590/mcp"

def rpc(name, args, timeout=600):
    data = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": name, "arguments": args}}).encode()
    req = urllib.request.Request(URL, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        o = json.loads(r.read().decode())
    return o.get("error") or o["result"]["content"][0].get("text", "")

G, LATE = {}, {}   # solid pass, attachment pass
def put(x, y, z, s):
    LATE.pop((x, y, z), None); G[(x, y, z)] = "minecraft:" + s
def late(x, y, z, s):
    G.pop((x, y, z), None); LATE[(x, y, z)] = "minecraft:" + s
def box(x0, x1, y0, y1, z0, z1, s):
    for x in range(x0, x1 + 1):
        for y in range(y0, y1 + 1):
            for z in range(z0, z1 + 1):
                put(x, y, z, s() if callable(s) else s)

W, E, F, B = -116, -92, 109, 122      # west wall, east wall, front, back
brick = lambda: "granite" if random.random() < 0.08 else "bricks"

# ---------------- floors ----------------
for x in range(W, E + 1):
    for z in range(F, B + 1):
        put(x, 137, z, "smooth_quartz" if (x + z) % 2 == 0 else "red_terracotta")
box(-115, -93, 137, 137, 118, 121, "polished_andesite")     # kitchen floor
box(-105, -103, 137, 137, F, 116, "polished_granite")       # entrance aisle
for x in range(W - 1, E + 2):                               # pavement
    for z in range(103, F):
        if z == 103 or x in (W - 1, E + 1): s = "stone_bricks"
        elif -105 <= x <= -103: s = "polished_granite"
        else: s = "polished_andesite" if (x + z) % 2 == 0 else "andesite"
        put(x, 137, z, s)

# ---------------- side + back walls ----------------
for z in range(F, B + 1):
    for x in (W, E):
        put(x, 138, z, "stone_bricks"); box(x, x, 139, 142, z, z, brick)
for x in range(W, E + 1):
    put(x, 138, B, "stone_bricks"); box(x, x, 139, 142, B, B, brick)
for x in (W, E):
    for z in (F, 116, B):
        box(x, x, 138, 143, z, z, "stripped_dark_oak_log[axis=y]")
for x in (-108, -100):
    box(x, x, 138, 143, B, B, "stripped_dark_oak_log[axis=y]")
for x in (W, E):
    box(x, x, 139, 141, 118, 120, "glass_pane")
box(E, E, 139, 141, 111, 114, "glass_pane")
box(W, W, 140, 141, 111, 112, "glass_pane")
# back door
late(-94, 138, B, "dark_oak_door[facing=north,half=lower,hinge=left]")
late(-94, 139, B, "dark_oak_door[facing=north,half=upper,hinge=left]")

# ---------------- front wall ----------------
for x in range(W, E + 1):
    box(x, x, 142, 142, F, F, "dark_oak_planks")
for x in (W, -107, -101, E):
    box(x, x, 138, 142, F, F, "stripped_dark_oak_log[axis=y]")
for x in range(-115, -107):                       # west shop window
    put(x, 138, F, "bricks")
    box(x, x, 139, 141, F, F, "glass_pane")
box(-112, -112, 139, 141, F, F, "stripped_dark_oak_log[axis=y]")
for x in (-106, -102):                            # entrance side lights
    box(x, x, 138, 141, F, F, "glass_pane")
box(-105, -103, 141, 141, F, F, "glass_pane")
for x in range(-100, -92):                        # takeaway doner counter
    put(x, 138, F, "red_concrete" if x % 2 == 0 else "white_concrete")

# ---------------- awning ----------------
for x in range(W, E + 1):
    m = "red_nether_brick" if x % 2 == 0 else "smooth_quartz"
    late(x, 142, 108, m + "_stairs[facing=south,half=bottom,shape=straight]")
    late(x, 141, 107, m + "_stairs[facing=south,half=bottom,shape=straight]")

# ---------------- roof + parapet + sign board ----------------
box(W, E, 143, 143, F, B, "spruce_planks")
for x in range(W, E + 1):
    for z in (F, B):
        put(x, 143, z, "stripped_dark_oak_log[axis=x]")
for z in range(F + 1, B):
    for x in (W, E):
        put(x, 143, z, "stripped_dark_oak_log[axis=z]")
for x in range(W, E + 1):
    late(x, 144, B, "brick_wall")
for z in range(F, B):
    for x in (W, E):
        late(x, 144, z, "brick_wall")
box(-113, -95, 144, 146, F, F, "black_concrete")
for x in range(-114, -93):
    put(x, 147, F, "red_concrete")
for x in (-114, -94):
    box(x, x, 144, 146, F, F, "red_concrete")
for x in (-114, -109, -99, -94):
    late(x, 148, F, "lantern[hanging=false]")
for x in (-112, -108, -104, -100, -96):           # ceiling lights
    for z in (111, 115, 119):
        put(x, 143, z, "sea_lantern")

for x, z in ((-115, 110), (-115, 119), (-114, 116), (-94, 119), (-94, 116), (-115, 116)):
    put(x, 143, z, "sea_lantern")

for x in (-114, -110, -106, -102, -98, -94):
    for z in (113, 117, 121):
        put(x, 143, z, "sea_lantern")

# ---------------- giant rooftop doner ----------------
CX, CZ = -104, 115
for x in range(CX - 2, CX + 3):
    for z in range(CZ - 2, CZ + 3):
        if (x - CX) ** 2 + (z - CZ) ** 2 <= 5: put(x, 149, z, "iron_block")
box(CX, CX, 144, 148, CZ, CZ, "iron_block")
radii = [1.5, 1.8, 2.1, 2.4, 2.7, 3.0, 3.2, 3.4, 3.1]
bands = ["stripped_jungle_wood[axis=x]", "orange_terracotta", "stripped_jungle_wood[axis=x]", "terracotta",
         "orange_terracotta", "stripped_jungle_wood[axis=x]", "brown_terracotta", "orange_terracotta", "terracotta"]
for k, r in enumerate(radii):
    y = 150 + k
    for x in range(CX - 4, CX + 5):
        for z in range(CZ - 4, CZ + 5):
            if math.hypot(x - CX, z - CZ) <= r:
                put(x, y, z, bands[k] if random.random() < 0.82 else
                    random.choice(("honeycomb_block", "brown_terracotta", "terracotta")))
for dx, dz in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)):
    put(CX + dx, 159, CZ + dz, "red_concrete")
put(CX, 160, CZ, "red_concrete")
box(CX, CX, 161, 162, CZ, CZ, "lime_concrete")
box(CX, CX, 163, 164, CZ, CZ, "iron_bars")

# ---------------- front doner station (east) ----------------
box(-100, -100, 138, 138, 110, 110, "smooth_stone")
box(-100, -93, 137, 137, 110, 113, "polished_andesite")
for x in (-98, -95):                              # spit stand + heater wall
    put(x, 138, 111, "polished_blackstone")
    put(x, 138, 112, "polished_blackstone")
    box(x, x, 139, 141, 112, 112, "magma_block")
    put(x, 142, 112, "iron_block")
for x in (-100, -99, -97, -96, -94, -93):
    put(x, 138, 112, "smooth_stone")
for x in (-99, -97, -96, -94):
    box(x, x, 139, 141, 112, 112, "iron_block" if x in (-97, -96) else "polished_blackstone_bricks")

# ---------------- service counter ----------------
for x in range(-115, -94):                        # gap at X -94..-93 for staff
    put(x, 138, 117, "stripped_spruce_wood[axis=x]")
for x in (-108, -100):
    put(x, 138, 117, "stripped_dark_oak_wood[axis=y]")
# kebab grill on the counter + copper hood + chimney
for x in range(-106, -101):
    put(x, 138, 117, "polished_blackstone_bricks")
    late(x, 139, 117, "campfire[facing=north,lit=false]")
for x in (-107, -101):
    put(x, 138, 117, "polished_blackstone_bricks")
    late(x, 139, 117, "polished_blackstone_brick_wall")
box(-107, -101, 142, 142, 117, 118, "waxed_cut_copper")
box(-105, -103, 144, 145, 119, 120, "bricks")
box(-105, -103, 146, 146, 119, 120, "brick_slab[type=bottom]")
box(-104, -104, 146, 146, 120, 120, "bricks")
late(-104, 147, 120, "campfire[facing=north,lit=true]")
# kofte griddle bases
for x in range(-113, -109):
    put(x, 138, 117, "smoker[facing=north,lit=true]")
# back wall equipment + menu boards
for x, s in ((-115, "barrel[facing=up]"), (-114, "barrel[facing=north]"), (-113, "smoker[facing=north]"),
             (-112, "blast_furnace[facing=north]"), (-111, "crafting_table"), (-107, "barrel[facing=north]"),
             (-106, "smoker[facing=north]"), (-105, "furnace[facing=north]"), (-104, "furnace[facing=north]"),
             (-103, "smoker[facing=north]"), (-102, "barrel[facing=north]"), (-99, "water_cauldron[level=3]"),
             (-98, "crafting_table"), (-97, "barrel[facing=north]"), (-96, "barrel[facing=up]")):
    put(x, 138, 121, s)
BOARDS = ((-99, -93), (-107, -101), (-115, -109))
for x0, x1 in BOARDS:
    box(x0, x1, 139, 142, B, B, "black_concrete")

# ---------------- drinks cooler (west wall) ----------------
for z in (113, 114):
    put(-115, 138, z, "iron_block"); put(-115, 141, z, "iron_block")
    box(-115, -115, 139, 140, z, z, "light_blue_stained_glass_pane")
for z in (112, 115):
    box(-115, -115, 138, 141, z, z, "iron_block")

# ---------------- dining tables ----------------
TABLES = [(-111, 111), (-111, 114), (-108, 112), (-108, 115), (-98, 115)]
TABLES = [(-112, 111), (-112, 114), (-108, 112), (-108, 115), (-97, 115)]
OUT_TABLES = [(-113, 105), (-109, 105), (-99, 105), (-95, 105)]
for x, z in TABLES + OUT_TABLES:
    put(x, 138, z, "dark_oak_fence")
    late(x, 139, z, "red_carpet")
    late(x - 1, 138, z, "spruce_stairs[facing=west,half=bottom,shape=straight]")
    late(x + 1, 138, z, "spruce_stairs[facing=east,half=bottom,shape=straight]")
# planters, lamp posts
for x in (-107, -101):
    put(x, 138, 108, "barrel[facing=up]"); late(x, 139, 108, "potted_flowering_azalea_bush")
for x in (W - 1, E + 1):
    put(x, 138, 103, "polished_blackstone_wall")
    box(x, x, 139, 140, 103, 103, "dark_oak_fence")
    late(x, 141, 103, "lantern[hanging=false]")
    for z in range(105, 109):
        late(x, 138, z, "flowering_azalea_leaves[persistent=true]")
for x in (-115, -93):
    late(x, 138, 116, "potted_bamboo")

# ================= display entities =================
CMDS = []
def fm(v):
    s = ("%.3f" % v).rstrip("0").rstrip(".")
    if s.startswith("0."): s = s[1:]
    elif s.startswith("-0."): s = "-" + s[2:]
    return ("0" if s in ("-0", "") else s) + "f"

def mat(sx, sy, sz, tx=0, ty=0, tz=0, rx=0, ry=0):
    """row-major 4x4: T * Ry * Rx * S"""
    a, b = math.radians(ry), math.radians(rx)
    Ry = [[math.cos(a), 0, math.sin(a)], [0, 1, 0], [-math.sin(a), 0, math.cos(a)]]
    Rx = [[1, 0, 0], [0, math.cos(b), -math.sin(b)], [0, math.sin(b), math.cos(b)]]
    R = [[sum(Ry[i][k] * Rx[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
    s, t = (sx, sy, sz), (tx, ty, tz)
    rows = [[R[i][j] * s[j] for j in range(3)] + [t[i]] for i in range(3)] + [[0, 0, 0, 1]]
    return "[" + ",".join(fm(v) for r in rows for v in r) + "]"

def block(name, cx, y, cz, sx, sy, sz, ry=0):
    """box of size sx,sy,sz centred at (cx,cz) with bottom at y"""
    a = math.radians(ry)
    tx = -(math.cos(a) * sx / 2 + math.sin(a) * sz / 2)
    tz = -(-math.sin(a) * sx / 2 + math.cos(a) * sz / 2)
    CMDS.append('minecraft:summon block_display %.2f %.2f %.2f {Tags:["dnr"],block_state:"%s",transformation:%s}'
                % (cx, y, cz, name, mat(sx, sy, sz, tx, 0, tz, 0, ry)))

def item(name, x, y, z, s=0.5, flat=True, ry=0):
    CMDS.append('minecraft:summon item_display %.2f %.2f %.2f {Tags:["dnr"],item:{id:"%s"},transformation:%s}'
                % (x, y, z, name, mat(s, s, s, rx=-90 if flat else 0, ry=ry)))

def text(msg, x, y, z, scale, color):
    """flat text facing north"""
    CMDS.append('minecraft:summon text_display %.2f %.2f %.2f {Tags:["dnr"],Rotation:[180f,0f],background:0,'
                'text:{text:"%s",color:"%s",bold:true},transformation:%s}'
                % (x, y, z, msg, color, mat(scale, scale, scale)))

GOLD, WHITE, RED = "#FFC93C", "#FFFFFF", "#FF5A47"
# facade sign
text("TUNCAY USTA", -103.5, 145.55, 108.96, 5.0, GOLD)
text("HATAY SOSLU DÖNER", -103.5, 144.72, 108.96, 3.2, RED)
text("TAVUK DÖNER • DÜRÜM • KEBAP • KÖFTE", -103.5, 144.16, 108.96, 1.8, WHITE)
# takeaway counter labels (street side)
text("TAVUK DÖNER", -97.5, 138.55, 108.96, 1.3, "#1A1A1A")
# station labels on the counter front
text("HATAY SOSLU DÜRÜM", -96.5, 138.4, 116.95, 1.25, GOLD)
text("KEBAP OCAKBAŞI", -103.5, 138.4, 116.95, 1.25, GOLD)
text("IZGARA KÖFTE", -111.0, 138.4, 116.95, 1.25, GOLD)

# menu boards on the back wall
MENUS = [
    (-95.5, "DÖNER & DÜRÜM", ["Tavuk Döner Dürüm  120₺", "Hatay Soslu Dürüm  150₺",
                              "Zurna Dürüm  180₺", "Pilav Üstü Tavuk  170₺", "Et Döner Dürüm  220₺"]),
    (-103.5, "KEBAPLAR", ["Adana Kebap  320₺", "Urfa Kebap  320₺", "Tavuk Şiş  260₺",
                          "Kuzu Şiş  380₺", "Karışık Izgara  450₺"]),
    (-111.5, "KÖFTE & İÇECEK", ["Izgara Köfte  280₺", "Köfte Ekmek  160₺", "Ayran  30₺",
                                "Şalgam  35₺", "Künefe  150₺"]),
]
for x, title, lines in MENUS:
    text(title, x, 141.95, 121.95, 1.5, GOLD)
    for i, ln in enumerate(lines):
        text(ln, x, 141.55 - i * 0.34, 121.95, 1.1, WHITE)

# ---- doner spits ----
def spit(cx, cz, mats):
    block("iron_block", cx, 139.0, cz, 0.07, 2.55, 0.07)
    block("smooth_stone", cx, 139.0, cz, 0.95, 0.07, 0.95)
    y = 139.3
    for i, w in enumerate((0.28, 0.36, 0.44, 0.52, 0.58, 0.64, 0.70, 0.74, 0.72, 0.58)):
        m = mats[i % len(mats)]
        block(m, cx, y, cz, w * 0.9, 0.165, w * 0.9)
        block(mats[(i + 1) % len(mats)], cx, y + 0.004, cz, w * 0.9, 0.155, w * 0.9, 45)
        y += 0.165
    block("red_concrete", cx, y + 0.02, cz, 0.26, 0.2, 0.26, 45)
    block("lime_concrete", cx, y + 0.22, cz, 0.1, 0.2, 0.1)

spit(-97.5, 111.5, ["stripped_jungle_wood", "orange_terracotta", "stripped_jungle_wood", "honeycomb_block", "terracotta"])
spit(-94.5, 111.5, ["brown_terracotta", "packed_mud", "brown_terracotta", "terracotta"])
text("TAVUK", -97.5, 141.72, 110.95, 0.9, GOLD)
text("ET", -94.5, 141.72, 110.95, 0.9, GOLD)

# takeaway counter: tray of carved chicken, bread, salad, knife, wrapped durums
def tray(cx, cz, y=139.0, w=0.8, d=0.6):
    block("iron_block", cx, y, cz, w, 0.04, d)

def pile(m, cx, y, cz, n, r, s):
    for _ in range(n):
        block(m, cx + random.uniform(-r, r), y + random.uniform(0, 0.07), cz + random.uniform(-r, r) * 0.7,
              s, s * 0.6, s * 1.4, random.randint(0, 89))

def durum(cx, y, cz, ry=0):
    """wrapped durum lying along the local z axis"""
    a = math.radians(ry); dx, dz = math.sin(a), math.cos(a)
    block("smooth_sandstone", cx, y, cz, 0.17, 0.15, 0.62, ry)
    block("white_concrete", cx + dx * 0.16, y - 0.008, cz + dz * 0.16, 0.19, 0.168, 0.3, ry)
    block("red_concrete", cx + dx * 0.18, y - 0.012, cz + dz * 0.18, 0.2, 0.178, 0.06, ry)
    block("brown_terracotta", cx - dx * 0.33, y + 0.025, cz - dz * 0.33, 0.12, 0.1, 0.06, ry)
    block("lime_concrete", cx - dx * 0.35, y + 0.09, cz - dz * 0.35, 0.07, 0.04, 0.05, ry)

tray(-97.5, 109.5)
pile("stripped_jungle_wood", -97.5, 139.04, 109.5, 12, 0.28, 0.09)
tray(-95.5, 109.5)
for i, m in enumerate(("lime_concrete", "red_concrete", "green_terracotta", "magenta_terracotta")):
    pile(m, -95.77 + i * 0.18, 139.04, 109.5, 5, 0.05, 0.07)
item("iron_sword", -96.55, 139.04, 109.5, 0.6, True, 35)
for k in range(3):
    item("bread", -99.5, 139.04 + k * 0.07, 109.5, 0.55, True, k * 25)
for i in range(3):
    durum(-94.3 + i * 0.3, 139.03, 109.5)

# ---- Hatay sauce prep counter (X -99..-95) ----
def bottle(cx, y, cz, m, cap):
    block(m, cx, y, cz, 0.17, 0.34, 0.17)
    block(cap, cx, y + 0.34, cz, 0.11, 0.07, 0.11)
    block(cap, cx, y + 0.41, cz, 0.04, 0.11, 0.04)

for i, (m, cap) in enumerate((("white_concrete", "light_gray_concrete"), ("red_concrete", "red_terracotta"),
                              ("orange_concrete", "red_concrete"), ("brown_concrete", "black_concrete"))):
    bottle(-99.7 + i * 0.28 + 0.1, 139.0, 117.65, m, cap)
block("birch_planks", -97.5, 139.0, 117.45, 0.85, 0.05, 0.75)       # board with lavash
block("smooth_sandstone", -97.5, 139.05, 117.45, 0.66, 0.025, 0.58, 20)
pile("stripped_jungle_wood", -97.5, 139.08, 117.45, 5, 0.12, 0.07)
block("white_concrete", -97.5, 139.17, 117.4, 0.05, 0.02, 0.42, 25)
block("red_concrete", -97.45, 139.175, 117.5, 0.04, 0.02, 0.4, -30)
for i in range(3):
    durum(-96.55 + i * 0.33, 139.05, 117.45)
tray(-96.2, 117.45, 139.0, 1.05, 0.75)
block("glass", -95.2, 139.0, 117.55, 0.34, 0.42, 0.34)             # pickle jar
block("green_terracotta", -95.2, 139.02, 117.55, 0.28, 0.3, 0.28)
block("red_concrete", -95.2, 139.42, 117.55, 0.36, 0.05, 0.36)
text("ACI SOS • SARIMSAKLI • HATAY SOS", -97.4, 138.15, 116.95, 0.7, WHITE)

# ---- kebab skewers over the grill ----
for i in range(20):
    block(("magma_block", "magma_block", "shroomlight", "coal_block")[i % 4], -105.88 + i * 0.25, 139.43,
          117.5 + random.uniform(-.12, .12), 0.2, 0.04, 0.62, random.randint(-20, 20))
for i in range(11):
    x = -105.85 + i * 0.37
    block("iron_block", x, 139.56, 117.5, 0.035, 0.035, 1.05)
    block("dark_oak_planks", x, 139.545, 117.0, 0.07, 0.065, 0.14)
    if i % 3 == 2:                      # shish with tomato and pepper
        for k, m in enumerate(("brown_terracotta", "red_concrete", "brown_terracotta", "green_concrete", "brown_terracotta")):
            block(m, x, 139.51, 117.24 + k * 0.145, 0.14, 0.13, 0.12, random.randint(-12, 12))
    elif i % 3 == 0:                    # adana
        block("brown_terracotta", x, 139.53, 117.55, 0.17, 0.09, 0.7)
        for k in range(4):
            block("red_nether_bricks", x, 139.535, 117.3 + k * 0.17, 0.185, 0.092, 0.05)
    else:                               # chicken shish
        for k in range(5):
            block("stripped_jungle_wood", x, 139.51, 117.24 + k * 0.145, 0.13, 0.12, 0.12, random.randint(-15, 15))

# ---- kofte griddle ----
block("polished_blackstone", -111.0, 139.0, 117.5, 3.9, 0.09, 0.86)
for r in range(3):
    for c in range(9):
        block(random.choice(("brown_terracotta", "brown_terracotta", "brown_concrete_powder", "packed_mud")),
              -112.65 + c * 0.3 + random.uniform(-.03, .03), 139.09, 117.24 + r * 0.26,
              0.21, 0.09, 0.17, random.randint(-30, 30))
for k, m in enumerate(("green_concrete", "red_concrete", "green_concrete", "red_concrete")):
    block(m, -109.95, 139.09, 117.18 + k * 0.21, 0.09, 0.08, 0.17, 15)
# kofte ekmek plate + piyaz
block("smooth_quartz", -113.55, 139.0, 117.5, 0.7, 0.04, 0.7)
item("bread", -113.55, 139.09, 117.5, 0.6)
block("brown_terracotta", -113.55, 139.14, 117.5, 0.34, 0.07, 0.15)
block("quartz_block", -114.5, 139.0, 117.5, 0.45, 0.2, 0.45)
pile("bone_block", -114.5, 139.18, 117.5, 6, 0.13, 0.08)
pile("red_concrete", -114.5, 139.2, 117.5, 3, 0.12, 0.05)

# ---- drinks cooler ----
for k, y in enumerate((139.05, 140.05)):
    block("iron_block", -114.8, y - 0.05, 114.0, 0.36, 0.05, 1.95)
    for i in range(6):
        z = 113.18 + i * 0.33
        if k == 1 or i < 2:     # ayran
            block("white_concrete", -114.82, y, z, 0.18, 0.4, 0.18)
            block("blue_concrete", -114.82, y + 0.4, z, 0.1, 0.06, 0.1)
        elif i < 4:             # salgam
            block("crimson_hyphae", -114.82, y, z, 0.18, 0.46, 0.18)
            block("red_concrete", -114.82, y + 0.46, z, 0.1, 0.06, 0.1)
        else:                   # gazoz
            block("lime_stained_glass", -114.82, y, z, 0.18, 0.46, 0.18)
            block("yellow_concrete", -114.82, y + 0.46, z, 0.1, 0.06, 0.1)
CMDS.append('minecraft:summon text_display -113.94 141.3 114.0 {Tags:["dnr"],Rotation:[-90f,0f],background:0,'
            'text:{text:"BUZ GİBİ AYRAN",color:"#7FD4FF",bold:true},transformation:%s}' % mat(0.9, 0.9, 0.9))

# ---- table settings ----
for n, (x, z) in enumerate(TABLES + OUT_TABLES):
    y = 139.07
    for dx in (-0.22, 0.22):
        block("smooth_quartz", x + 0.5 + dx, y, z + 0.5, 0.38, 0.03, 0.55)
    durum(x + 0.28, y + 0.04, z + 0.5, 15 if n % 2 else -15)
    if n % 3 == 0:
        for k in range(3):
            block("brown_terracotta", x + 0.72, y + 0.03, z + 0.34 + k * 0.16, 0.2, 0.08, 0.12, 20)
    elif n % 3 == 1:
        pile("stripped_jungle_wood", x + 0.72, y + 0.03, z + 0.5, 6, 0.09, 0.07)
    else:
        block("brown_terracotta", x + 0.72, y + 0.04, z + 0.5, 0.09, 0.07, 0.42, 10)
        block("red_concrete", x + 0.72, y + 0.03, z + 0.74, 0.1, 0.09, 0.1)
    block("white_concrete", x + 0.5, y, z + 0.18, 0.12, 0.22, 0.12)
    block("white_concrete", x + 0.5, y, z + 0.82, 0.12, 0.22, 0.12)

# ---- doner ustasi (chef) figure, faces north ----
def usta(cx, cz, knife=True, y=138.0):
    for dx in (-0.13, 0.13):
        block("black_concrete", cx + dx, y, cz, 0.22, 0.72, 0.22)
    block("white_concrete", cx, y + 0.72, cz, 0.54, 0.7, 0.28)
    block("red_concrete", cx, y + 0.45, cz - 0.15, 0.46, 0.78, 0.03)        # apron
    for dx in (-0.37, 0.37):
        block("white_concrete", cx + dx, y + 0.92, cz, 0.18, 0.48, 0.2)
        block("terracotta", cx + dx, y + 0.76, cz, 0.15, 0.17, 0.17)
    block("terracotta", cx, y + 1.42, cz, 0.44, 0.44, 0.42)
    for dx in (-0.1, 0.1):
        block("black_concrete", cx + dx, y + 1.66, cz - 0.215, 0.07, 0.05, 0.02)
    block("black_concrete", cx, y + 1.55, cz - 0.225, 0.27, 0.06, 0.03)      # moustache
    block("black_concrete", cx, y + 1.8, cz + 0.02, 0.47, 0.08, 0.44)
    block("white_wool", cx, y + 1.87, cz, 0.4, 0.2, 0.38)
    block("white_wool", cx, y + 2.04, cz, 0.5, 0.2, 0.46)
    if knife:
        block("iron_block", cx + 0.37, y + 0.8, cz - 0.4, 0.04, 0.08, 0.7)
        block("dark_oak_planks", cx + 0.37, y + 0.79, cz - 0.07, 0.07, 0.1, 0.18)

usta(-96.25, 110.65)
usta(-102.6, 119.0, False)
usta(-110.7, 119.0, False)

# ---- menu stand on the pavement ----
block("dark_oak_planks", -101.4, 138.0, 105.5, 1.5, 1.45, 0.1)
block("black_concrete", -101.4, 138.12, 105.44, 1.34, 1.23, 0.02)
for i, (ln, c) in enumerate((("GÜNÜN MENÜSÜ", GOLD), ("Hatay Soslu Dürüm", WHITE),
                             ("+ Ayran", WHITE), ("170₺", RED))):
    text(ln, -101.4, 139.03 - i * 0.25, 105.42, 0.62, c)

def wait():
    while True:
        st = json.loads(rpc("build_status", {"wait_seconds": 90}, 150))
        if not st.get("running") and not st.get("queued_jobs"):
            return st

if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "dry"
    print(len(G), "solid,", len(LATE), "attached,", len(CMDS), "entities; longest cmd", max(map(len, CMDS)))
    if mode == "blocks":
        for d in (G, LATE):
            blocks = [[x, y, z, s] for (x, y, z), s in sorted(d.items(), key=lambda kv: kv[0][1])]
            print(rpc("place_blocks", {"blocks": blocks, "auto_connect": True})[:500])
            print(json.dumps(wait())[:700])
    elif mode in ("deco", "redeco"):
        assert max(map(len, CMDS)) < 256
        if mode == "redeco":
            print(str(rpc("run_command", {"command": "minecraft:kill @e[tag=dnr]"}))[:200])
        with ThreadPoolExecutor(6) as ex:
            res = list(ex.map(lambda c: rpc("run_command", {"command": c}), CMDS))
        # the long subtitle would wrap at the default width (too long to put in the summon)
        print(str(rpc("run_command", {"command": "minecraft:data merge entity @e[tag=dnr,type=text_display,"
              "x=-103.5,y=144.16,z=108.96,distance=..0.2,limit=1] {line_width:500}"}))[:200])
        bad = [(c, r) for c, r in zip(CMDS, res) if "Summoned" not in str(r)]
        print(len(res), "sent;", len(bad), "without 'Summoned' feedback")
        for c, r in bad[:6]:
            print(c[:120], "=>", str(r)[:200])
