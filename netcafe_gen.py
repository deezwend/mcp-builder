# Two-storey internet cafe "NEXUS". Front faces NORTH. Local frame: x 0..30 (east), z 0..20 (south), y 0 = floor (world 138).
# Display entities carry tag "ickf".
#   python netcafe_gen.py            -> dry run
#   python netcafe_gen.py blocks     -> place blocks
#   python netcafe_gen.py deco       -> display entities
#   python netcafe_gen.py redeco     -> kill tag ickf, then deco
import json, random, re, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor
random.seed(2027)
URL = "http://127.0.0.1:25590/mcp"
OX, OY, OZ = -7139255, 138, 28663480

def rpc(name, args, timeout=600):
    data = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": name, "arguments": args}}).encode()
    req = urllib.request.Request(URL, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        o = json.loads(r.read().decode())
    return o.get("error") or o["result"]["content"][0].get("text", "")

G, LATE = {}, {}
def put(x, y, z, s):
    LATE.pop((x, y, z), None); G[(x, y, z)] = "minecraft:" + s
def late(x, y, z, s):
    G.pop((x, y, z), None); LATE[(x, y, z)] = "minecraft:" + s
def box(x0, x1, y0, y1, z0, z1, s, f=put):
    for x in range(x0, x1 + 1):
        for y in range(y0, y1 + 1):
            for z in range(z0, z1 + 1):
                f(x, y, z, s)
def stair(x, y, z, m, facing, half="bottom"):
    late(x, y, z, "%s_stairs[facing=%s,half=%s]" % (m, facing, half))

W, D = 30, 20
# ---------------- floors ----------------
for x in range(W + 1):
    for z in range(D + 1):
        put(x, 0, z, "polished_deepslate" if (x + z) % 2 else "polished_blackstone")
        put(x, 6, z, "spruce_planks")
        put(x, 12, z, "gray_concrete")
box(13, 17, 0, 0, 1, 14, "smooth_quartz")
box(13, 13, 0, 0, 1, 14, "cyan_concrete"); box(17, 17, 0, 0, 1, 14, "cyan_concrete")

# ---------------- walls ----------------
for y in range(1, 13):
    m = "polished_blackstone_bricks" if y == 1 else "light_gray_concrete"
    if y in (6, 12): m = "black_concrete"
    box(0, W, y, y, 0, 0, m); box(0, W, y, y, D, D, m)
    box(0, 0, y, y, 0, D, m); box(W, W, y, y, 0, D, m)
for x, z in ((0, 0), (W, 0), (0, D), (W, D), (12, 0), (18, 0), (0, 10), (W, 12), (11, D), (21, D)):
    box(x, x, 1, 13, z, z, "black_concrete")

def window(xs, ys, zs):
    for x in xs:
        for y in ys:
            for z in zs:
                late(x, y, z, "light_blue_stained_glass_pane")
for base in (0, 6):
    for a, b in ((2, 4), (6, 8), (10, 11), (19, 20), (22, 24), (26, 28)):
        window(range(a, b + 1), range(base + 2, base + 5), [0])
    for a, b in ((2, 4), (6, 8), (14, 16)):
        window([0], range(base + 3, base + 5), range(a, b + 1))
    for a, b in ((14, 16), (18, 18)):
        window([W], range(base + 3, base + 5), range(a, b + 1))
    for a, b in ((13, 15), (17, 19), (24, 27)):
        window(range(a, b + 1), range(base + 3, base + 5), [D])
window([W], range(9, 11), range(2, 3))
# upper centre: big glazing over the entrance
window(range(13, 18), range(8, 12), [0])

# ---------------- entrance ----------------
box(13, 17, 1, 4, 0, 0, "black_concrete")
for x, h in ((14, "left"), (15, "right"), (16, "right")):
    late(x, 1, 0, "warped_door[facing=south,half=lower,hinge=%s]" % h)
    late(x, 2, 0, "warped_door[facing=south,half=upper,hinge=%s]" % h)
box(14, 16, 3, 3, 0, 0, "light_blue_stained_glass")
for x in range(12, 19):                                  # canopy
    for z in (-1, -2):
        late(x, 4, z, "polished_blackstone_slab[type=top]")
for x in (12, 18):
    box(x, x, 1, 3, -2, -2, "polished_blackstone_wall", late)
for x in (13, 17):
    late(x, 3, -1, "soul_lantern[hanging=true]")

# ---------------- neon + parapet ----------------
for x in range(1, W):
    if x not in (12, 18):
        put(x, 6, 0, "pearlescent_froglight")
        put(x, 12, 0, "sea_lantern")
for z in range(1, D):
    for x in (0, W):
        if z not in (10, 12):
            put(x, 6, z, "pearlescent_froglight")
box(0, W, 13, 13, 0, 0, "black_concrete"); box(0, W, 13, 13, D, D, "black_concrete")
box(0, 0, 13, 13, 0, D, "black_concrete"); box(W, W, 13, 13, 0, D, "black_concrete")
for x in (0, 12, 18, W):
    late(x, 14, 0, "end_rod[facing=up]")
for x in (0, W):
    late(x, 14, D, "end_rod[facing=up]")

# ---------------- roof sign + equipment ----------------
box(4, 26, 14, 18, 0, 0, "black_concrete")
for x in range(3, 28):
    put(x, 19, 0, "sea_lantern" if 3 < x < 27 else "purple_concrete")
box(3, 3, 14, 18, 0, 0, "purple_concrete"); box(27, 27, 14, 18, 0, 0, "purple_concrete")
box(6, 6, 13, 17, 1, 1, "iron_bars", late); box(24, 24, 13, 17, 1, 1, "iron_bars", late)
for ax, az in ((4, 6), (4, 12), (10, 14)):               # AC units
    box(ax, ax + 2, 13, 13, az, az + 1, "iron_block")
    for dx in range(3):
        late(ax + dx, 14, az, "iron_trapdoor[half=bottom,facing=north]")
box(24, 24, 13, 15, 14, 14, "iron_bars", late)            # antenna + dish
late(24, 16, 14, "lightning_rod[facing=up]")
for dx in range(-1, 2):
    for dy in range(-1, 2):
        put(20 + dx, 15 + dy, 15, "smooth_quartz")
box(20, 20, 13, 13, 15, 15, "iron_block"); late(20, 15, 14, "end_rod[facing=north]")

# ---------------- ceiling lights ----------------
for x in (3, 8, 12, 18, 22, 27):
    for z in (3, 7, 11, 15, 18):
        if not (4 <= x <= 9 and z >= 17):
            put(x, 6, z, "sea_lantern")
            if not (22 <= x and z >= 13):
                late(x, 7, z, "light_gray_carpet")
        put(x, 12, z, "sea_lantern")

# ---------------- upstairs carpet ----------------
for x in range(1, 12):
    for z in range(1, 14):
        if (x, 7, z) not in LATE:
            late(x, 7, z, "gray_carpet")
for x in range(20, 30):
    for z in range(1, 12):
        if (x, 7, z) not in LATE:
            late(x, 7, z, "purple_carpet" if 22 <= x <= 27 and 3 <= z <= 9 else "black_carpet")

# ---------------- staircase (climbs west along the back wall) ----------------
box(4, 9, 6, 6, 17, 19, "air")
for i in range(6):
    x, y = 9 - i, 1 + i
    for z in (17, 18, 19):
        stair(x, y, z, "dark_oak", "west")
        for yy in range(1, y):
            put(x, yy, z, "dark_oak_planks")
box(4, 10, 7, 7, 16, 16, "iron_bars", late)
box(10, 10, 7, 7, 17, 19, "iron_bars", late)

# ---------------- PC stations ----------------
STATIONS = []   # (desk_x, y_base, desk_z, look)
STEP = {"west": (-1, 0), "east": (1, 0), "north": (0, -1), "south": (0, 1)}
BACK = {"west": "east", "east": "west", "north": "south", "south": "north"}
def station(dx, base, dz, look, chair="red_nether_brick"):
    fx, fz = STEP[look]
    stair(dx - fx, base + 1, dz - fz, chair, BACK[look])
    STATIONS.append((dx, base, dz, look))
def desk(x, base, z):
    late(x, base + 1, z, "polished_blackstone_slab[type=top]")

for base, chair in ((0, "red_nether_brick"), (6, "warped")):
    for z in range(3, 13):
        for x in (1, 6, 7):
            desk(x, base, z)
    for z in (3, 5, 7, 9, 11):
        station(1, base, z, "west", chair)
        station(6, base, z, "east", chair)
        station(7, base, z, "west", chair)
    for x in range(12, 21):
        desk(x, base, 19)
    for x in (12, 14, 16, 18, 20):
        station(x, base, 19, "south", chair)

# ---------------- ground floor: bar / reception ----------------
for z in range(3, 12):
    put(26, 1, z, "stripped_dark_oak_log[axis=z]")
    late(26, 2, z, "smooth_quartz_slab[type=bottom]")
box(27, 28, 1, 1, 3, 3, "stripped_dark_oak_log[axis=x]")
late(27, 2, 3, "smooth_quartz_slab[type=bottom]"); late(28, 2, 3, "smooth_quartz_slab[type=bottom]")
for z in (4, 6, 8, 10):
    stair(25, 1, z, "dark_oak", "west")
for z in range(4, 11):
    late(29, 1, z, "barrel[facing=west]")
    late(29, 3, z, "dark_oak_slab[type=top]")
    late(29, 4, z, random.choice(("potted_cactus", "brewing_stand", "flower_pot", "potted_fern", "brewing_stand")))
late(29, 1, 11, "smoker[facing=west]")
late(29, 1, 3, "blast_furnace[facing=west]")
for z in (4, 7, 10):
    late(26, 5, z, "lantern[hanging=true]")
for z in (4, 9):                                           # snack tables
    late(21, 1, z, "dark_oak_fence"); late(21, 2, z, "dark_oak_pressure_plate")
    stair(20, 1, z, "spruce", "west"); stair(22, 1, z, "spruce", "east")

# ---------------- ground floor: WC ----------------
box(22, 29, 1, 5, 13, 13, "white_concrete")
box(22, 22, 1, 5, 13, 19, "white_concrete")
for x in range(23, 30):
    for z in range(14, 20):
        put(x, 0, z, "smooth_quartz" if (x + z) % 2 else "light_blue_concrete")
late(22, 1, 15, "birch_door[facing=east,half=lower,hinge=left]")
late(22, 2, 15, "birch_door[facing=east,half=upper,hinge=left]")
box(26, 29, 1, 3, 17, 17, "white_concrete")
box(27, 27, 1, 3, 18, 19, "white_concrete")
for x in (26, 29):
    late(x, 1, 17, "birch_door[facing=south,half=lower,hinge=left]")
    late(x, 2, 17, "birch_door[facing=south,half=upper,hinge=left]")
for x in (26, 29):
    stair(x, 1, 19, "quartz", "south")
for z in (14, 16):
    late(29, 1, z, "water_cauldron[level=3]")
    late(29, 2, z, "tripwire_hook[facing=west]")

# ---------------- vending machines (against WC wall) ----------------
for x, c in ((23, "red"), (25, "blue"), (27, "lime")):
    box(x, x + 1, 1, 3, 12, 12, c + "_concrete")

# ---------------- upstairs: console lounge ----------------
box(29, 29, 7, 11, 3, 9, "black_concrete")
for z in range(3, 10):
    stair(22, 7, z, "crimson", "west")
for x in (23, 24):
    stair(x, 7, 2, "crimson", "north")
    stair(x, 7, 10, "crimson", "south")
for z in (5, 6, 7):
    late(25, 7, z, "dark_oak_slab[type=bottom]")
for z in (3, 9):
    put(28, 7, z, "jukebox")
    put(28, 8, z, "note_block")
late(28, 7, 6, "chiseled_bookshelf[facing=west]")

# ---------------- upstairs: VIP room ----------------
for z in range(13, 20):
    box(22, 22, 7, 11, z, z, "purple_stained_glass_pane", late)
box(23, 29, 7, 11, 13, 13, "purple_stained_glass_pane", late)
box(22, 22, 7, 11, 13, 13, "black_concrete")
for y in (7, 8):
    late(22, y, 16, "warped_door[facing=east,half=%s,hinge=left]" % ("lower" if y == 7 else "upper"))
box(22, 22, 9, 9, 16, 16, "black_concrete")
for z in range(14, 20):
    desk(29, 6, z)
for z in (14, 16, 18):
    station(29, 6, z, "east", "polished_blackstone")
for x in range(23, 29):
    for z in range(14, 20):
        if (x, 7, z) not in LATE:
            late(x, 7, z, "red_carpet")

# ---------------- upstairs: billiard table ----------------
box(14, 16, 7, 7, 6, 9, "green_wool")
for z in range(6, 10):
    late(13, 7, z, "dark_oak_trapdoor[facing=west,half=bottom,open=true]")
    late(17, 7, z, "dark_oak_trapdoor[facing=east,half=bottom,open=true]")
for x in range(14, 17):
    late(x, 7, 5, "dark_oak_trapdoor[facing=north,half=bottom,open=true]")
    late(x, 7, 10, "dark_oak_trapdoor[facing=south,half=bottom,open=true]")
late(15, 11, 7, "lantern[hanging=true]"); late(15, 11, 8, "lantern[hanging=true]")

# plants
for x, y, z in ((1, 1, 1), (11, 1, 1), (19, 1, 1), (29, 1, 1), (1, 7, 1), (11, 7, 1), (19, 7, 1), (29, 7, 1),
                (1, 7, 19), (21, 1, 13), (21, 7, 12)):
    put(x, y, z, "moss_block"); late(x, y + 1, z, "flowering_azalea")

# ---------------- pavement + outside ----------------
for x in range(-2, W + 3):
    for z in range(-4, 0):
        put(x, 0, z, "stone_bricks" if z == -4 or x in (-2, W + 2) else
            ("smooth_quartz" if 14 <= x <= 16 else ("polished_andesite" if (x + z) % 2 else "andesite")))
for a, b in ((1, 10), (20, 29)):
    for x in range(a, b + 1):
        put(x, 1, -1, "polished_blackstone_bricks" if x in (a, b) else "moss_block")
        if a < x < b:
            late(x, 2, -1, "flowering_azalea_leaves[persistent=true]" if x % 3 == 0 else "azalea_leaves[persistent=true]")
    late(a, 2, -1, "soul_lantern[hanging=false]"); late(b, 2, -1, "soul_lantern[hanging=false]")
for x in (-1, 31):
    box(x, x, 1, 4, -3, -3, "polished_blackstone_wall", late)
    late(x, 5, -3, "sea_lantern")
for x in (4, 5, 6, 24, 25, 26):
    stair(x, 1, -3, "dark_oak", "north")

# ---------------- display entities ----------------
CMDS = []
def block(name, cx, y, cz, sx, sy, sz, glow=False):
    """axis aligned box centred on (cx,cz) with its bottom at y (local coords)"""
    def f(v):
        s = ("%.3f" % v).rstrip("0").rstrip(".")
        if s.startswith("0."): s = s[1:]
        elif s.startswith("-0."): s = "-" + s[2:]
        return s + "f"
    m = [sx, 0, 0, -sx / 2, 0, sy, 0, 0, 0, 0, sz, -sz / 2, 0, 0, 0, 1]
    CMDS.append('minecraft:summon block_display %.2f %.2f %.2f {Tags:["ickf"],%sblock_state:"%s",transformation:[%s]}'
                % (OX + cx, OY + y, OZ + cz, "brightness:{sky:15,block:15}," if glow else "", name,
                   ",".join(f(v) for v in m)))

def text(msg, cx, y, cz, scale, color, yaw=180):
    f = "%.2ff" % scale
    CMDS.append('minecraft:summon text_display %.2f %.2f %.2f {Tags:["ickf"],Rotation:[%df,0f],background:0,'
                'text:{text:"%s",color:"%s",bold:true},transformation:[%s,0f,0f,0f,0f,%s,0f,0f,0f,0f,%s,0f,0f,0f,0f,1f]}'
                % (OX + cx, OY + y, OZ + cz, yaw, msg, color, f, f, f))

SCREENS = [("light_blue_concrete", "lime_concrete"), ("cyan_concrete", "white_concrete"),
           ("lime_terracotta", "sea_lantern"), ("purple_concrete", "magenta_concrete"),
           ("blue_concrete", "yellow_concrete"), ("orange_concrete", "red_concrete")]
for sx_, base, sz_, look in STATIONS:
    fx, fz = STEP[look]
    cx, cz, y = sx_ + 0.5, sz_ + 0.5, base + 2.0
    def part(m, u, v, yy, w, h, d, glow=False):
        # u = sideways, v = away from the player
        if fz: block(m, cx + u, y + yy, cz + v * fz, w, h, d, glow)
        else:  block(m, cx + v * fx, y + yy, cz + u, d, h, w, glow)
    bg, fg = random.choice(SCREENS)
    part("black_concrete", 0, .25, 0, .3, .04, .18)
    part("black_concrete", 0, .29, .04, .07, .2, .05)
    part("black_concrete", 0, .25, .18, .9, .54, .05)
    part(bg, 0, .22, .21, .84, .48, .012, True)
    part(fg, random.uniform(-.22, .22), .212, random.uniform(.26, .44), .24, .15, .008, True)
    part("black_concrete", -.07, -.14, 0, .52, .035, .2)
    part(random.choice(("sea_lantern", "magenta_concrete", "lime_concrete", "red_concrete")),
         -.07, -.14, .035, .46, .008, .13, True)
    part("gray_concrete", .33, -.14, 0, .09, .05, .13)

# TV + consoles upstairs (screen faces west)
block("black_concrete", 28.94, 8.2, 6.5, 0.1, 2.9, 5.4)
block("light_blue_concrete", 28.86, 8.35, 6.5, 0.04, 2.6, 5.1, True)
block("lime_concrete", 28.83, 8.35, 6.5, 0.03, 0.8, 5.1, True)
for z, c in ((5.2, "red_concrete"), (7.9, "blue_concrete")):
    block(c, 28.82, 9.15, z, 0.03, 0.75, 0.4, True)
    block("orange_terracotta", 28.82, 9.9, z, 0.03, 0.35, 0.35, True)
block("white_concrete", 28.81, 9.2, 6.55, 0.03, 0.28, 0.28, True)
block("white_concrete", 25.5, 7.5, 5.7, 0.55, 0.12, 0.2)
block("black_concrete", 25.5, 7.5, 7.3, 0.2, 0.1, 0.4)
block("white_concrete", 28.45, 8.0, 6.5, 0.4, 0.75, 0.14)

# vending machine fronts (face north)
for x in (23, 25, 27):
    block("black_concrete", x + 0.75, 1.35, 11.97, 1.15, 1.45, 0.03)
    for r in range(4):
        for c in range(4):
            block(random.choice(("red_concrete", "orange_concrete", "yellow_concrete", "lime_concrete",
                                 "light_blue_concrete", "magenta_concrete")),
                  x + 0.38 + c * 0.25, 1.45 + r * 0.33, 11.93, 0.13, 0.22, 0.05, True)
    block("iron_block", x + 1.68, 1.9, 11.96, 0.22, 0.5, 0.04)

# bar counter items
block("black_concrete", 26.5, 2.5, 5.5, 0.35, 0.05, 0.5)
block("black_concrete", 26.55, 2.55, 5.5, 0.06, 0.4, 0.5)
block("sea_lantern", 26.59, 2.6, 5.5, 0.01, 0.3, 0.42, True)
for i, c in enumerate(("red_concrete", "orange_concrete", "lime_concrete", "brown_concrete", "yellow_concrete")):
    z = 7.3 + i * 0.35
    block(c, 26.5, 2.5, z, 0.17, 0.32, 0.17)
    block("white_concrete", 26.5, 2.82, z, 0.08, 0.07, 0.08)
for z in (4.5, 9.5):
    block("white_concrete", 21.4, 2.08, z, 0.16, 0.22, 0.16)
    block("orange_terracotta", 21.65, 2.07, z + 0.1, 0.3, 0.1, 0.3)

# billiard balls + cues
cols = ["red_concrete", "yellow_concrete", "blue_concrete", "purple_concrete", "orange_concrete",
        "green_concrete", "brown_concrete", "black_concrete"]
k = 0
for row in range(3):
    for i in range(row + 1):
        block(cols[k], 15.5 - row * 0.1 + i * 0.2, 8.0, 7.2 - row * 0.18, 0.16, 0.16, 0.16); k += 1
block("white_concrete", 15.5, 8.0, 8.7, 0.16, 0.16, 0.16)
block("stripped_oak_log", 14.6, 8.01, 8.2, 0.07, 0.07, 2.4)
block("stripped_spruce_log", 16.4, 8.01, 7.8, 0.07, 0.07, 2.4)

# signs
text("NEXUS İNTERNET CAFE", 15.5, 15.75, -0.06, 4.6, "#35F2FF")
text("7/24 • FİBER • PC • KONSOL", 15.5, 14.45, -0.06, 1.9, "#FF55E0")
text("GİRİŞ", 15.5, 5.15, -2.06, 1.6, "#FFE14D")
text("KASA • BAR", 29.9 - 0.93, 4.9, 7.5, 1.7, "#FFE14D", 90)
text("WC", 21.93, 3.3, 15.5, 1.6, "#35F2FF", 90)
text("OYUN SALONU", 1.07, 9.9, 7.5, 1.8, "#35F2FF", -90)
text("VIP", 21.93, 10.0, 16.5, 2.4, "#FFD700", 90)
text("KAT 2 ↑", 10.5, 3.6, 19.93, 1.4, "#7CFF6B")

def wait():
    while True:
        st = json.loads(rpc("build_status", {"wait_seconds": 90}, 150))
        if not st.get("running") and not st.get("queued_jobs"):
            return st

def world(d):
    return [[OX + x, OY + y, OZ + z, s] for (x, y, z), s in sorted(d.items(), key=lambda kv: kv[0][1])]

if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "dry"
    print(len(G), "solid,", len(LATE), "attached,", len(CMDS), "entities; longest cmd", max(map(len, CMDS)),
          "stations", len(STATIONS))
    if mode == "blocks":
        for d in (G, LATE):
            print(rpc("place_blocks", {"blocks": world(d), "auto_connect": True})[:500])
            print(json.dumps(wait())[:900])
    elif mode in ("deco", "redeco"):
        assert max(map(len, CMDS)) <= 256
        assert all(c.isprintable() and "§" not in c for c in CMDS), "forbidden character"
        if mode == "redeco":
            print(str(rpc("run_command", {"command": "minecraft:kill @e[tag=ickf]"}))[:200])
        ok = lambda r: "Summoned" in str(r) or "çağrıldı" in str(r)
        done = 0
        with ThreadPoolExecutor(6) as ex:
            for i in range(0, len(CMDS), 24):
                batch = CMDS[i:i + 24]
                res = list(ex.map(lambda c: rpc("run_command", {"command": c}), batch))
                done += sum(map(ok, res))
                bad = [(c, r) for c, r in zip(batch, res) if not ok(r)]
                if bad:
                    print("STOPPED:", bad[0][0][:140], "=>", str(bad[0][1])[:300]); break
        print(done, "of", len(CMDS), "summoned")
        long_line = ("minecraft:data merge entity @e[tag=ickf,type=text_display,x=%.2f,y=%.2f,z=%.2f,distance=..0.3,"
                     "limit=1] {line_width:600}")
        for y in (15.75, 14.45):
            print(str(rpc("run_command", {"command": long_line % (OX + 15.5, OY + y, OZ - 0.06)}))[:250])
