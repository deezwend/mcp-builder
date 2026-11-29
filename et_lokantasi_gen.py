# Et lokantasi + kasap reyonu. World frame. Front faces EAST (toward spawn-side player).
# Building X 63..79, Z -151..-129, floor y 137. Terrace X 80..85.
#   python et_lokantasi_gen.py blocks   -> place blocks
#   python et_lokantasi_gen.py deco     -> campfire food + display entities (tag etl)
import json, math, random, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
random.seed(2811)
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

brick = lambda: "granite" if random.random() < 0.10 else "bricks"

# ---------------- floors ----------------
for x in range(63, 80):
    for z in range(-151, -128):
        if x <= 68 or z >= -136:
            put(x, 137, z, "smooth_quartz" if (x + z) % 2 == 0 else "polished_blackstone")
        else:
            put(x, 137, z, "stripped_dark_oak_wood[axis=x]" if x in (69, 78) or z == -150 else "spruce_planks")
box(64, 66, 137, 137, -135, -130, "packed_ice")
# terrace
for x in range(80, 86):
    for z in range(-151, -128):
        if x == 85 or z in (-151, -129): s = "stone_bricks"
        elif -141 <= z <= -139: s = "bricks"
        else: s = "polished_andesite" if (x + z) % 2 == 0 else "andesite"
        put(x, 137, z, s)

# ---------------- walls ----------------
for z in range(-151, -128):
    for x in (63, 79):
        put(x, 138, z, "stone_bricks"); box(x, x, 139, 142, z, z, brick)
        put(x, 143, z, "dark_oak_log[axis=z]")
for x in range(63, 80):
    for z in (-151, -129):
        put(x, 138, z, "stone_bricks"); box(x, x, 139, 142, z, z, brick)
        put(x, 143, z, "dark_oak_log[axis=x]")
for z in (-151, -147, -142, -138, -133, -129):
    for x in (63, 79):
        box(x, x, 138, 143, z, z, "dark_oak_log[axis=y]")
for x in (67, 72, 77):
    box(x, x, 138, 143, -151, -151, "dark_oak_log[axis=y]")
for x in (67, 69, 74, 78):
    box(x, x, 138, 143, -129, -129, "dark_oak_log[axis=y]")
# front windows
for z0, z1 in ((-150, -148), (-146, -143), (-137, -134), (-132, -130)):
    for z in range(z0, z1 + 1):
        box(79, 79, 139, 141, z, z, "glass_pane")
        put(79, 142, z, "stripped_dark_oak_log[axis=z]")
        put(80, 138, z, "flowering_azalea_leaves[persistent=true]")
# side windows
for x0 in (69, 74):
    box(x0, x0 + 1, 139, 141, -151, -151, "glass_pane")
for x0 in (71, 75):
    box(x0, x0 + 1, 140, 141, -129, -129, "glass_pane")
# entrance
for z in (-142, -138):
    box(79, 79, 138, 142, z, z, "stripped_dark_oak_log[axis=y]")
for z in (-141, -139):
    box(79, 79, 138, 140, z, z, "glass_pane")
box(79, 79, 141, 142, -141, -139, "dark_oak_planks")
box(79, 79, 140, 140, -140, -140, "glass")
late(79, 138, -140, "dark_oak_door[facing=west,half=lower,hinge=left]")
late(79, 139, -140, "dark_oak_door[facing=west,half=upper,hinge=left]")
# back door
box(63, 63, 140, 140, -137, -137, "dark_oak_planks")
late(63, 138, -137, "dark_oak_door[facing=east,half=lower,hinge=left]")
late(63, 139, -137, "dark_oak_door[facing=east,half=upper,hinge=left]")

# ---------------- roof (half-pitch slab gable, ridge along z) ----------------
for x in range(62, 81):
    i = min(x - 62, 80 - x)
    y = 143 + (i + 1) // 2
    t = "top" if i % 2 == 0 else "bottom"
    for z in range(-152, -127):
        mat = "dark_oak_slab" if z in (-152, -128) else "deepslate_tile_slab"
        put(x, y, z, f"{mat}[type={t}]")
    if 63 <= x <= 79:
        for z in (-151, -129):
            for yy in range(144, y):
                put(x, yy, z, "spruce_planks" if x not in (67, 71, 75) else "stripped_dark_oak_log[axis=y]")
            if t == "top" and y >= 144:
                put(x, y, z, "dark_oak_slab[type=double]")
box(71, 71, 148, 148, -152, -128, "deepslate_tiles")
box(71, 71, 149, 149, -152, -128, "dark_oak_slab[type=bottom]")
for z in (-151, -129):
    box(70, 72, 145, 146, z, z, "glass")

# beams + lanterns
for z in (-147, -142, -138, -133):
    box(64, 78, 143, 143, z, z, "dark_oak_log[axis=x]")
    for x in (70, 75):
        late(x, 142, z, "lantern[hanging=true]")

# ---------------- sign parapet ----------------
for z in range(-147, -132):
    for y in range(144, 148):
        edge = z in (-147, -133) or y in (144, 147)
        put(80, y, z, "polished_blackstone_bricks" if edge else "dark_oak_planks")
for z in range(-147, -132, 2):
    late(80, 148, z, "lantern[hanging=false]")

# awning
for z in range(-150, -129):
    m = "mangrove_slab" if (z // 2) % 2 == 0 else "smooth_quartz_slab"
    put(80, 142, z, m + "[type=top]")
    put(81, 142, z, m + "[type=bottom]")
for z in (-142, -138):
    late(80, 141, z, "lantern[hanging=true]")

# ---------------- ocakbasi grill + chimney ----------------
box(66, 66, 138, 138, -148, -141, "bricks")
for z in (-148, -141):
    put(66, 139, z, "brick_wall")
for z in range(-147, -141):
    late(66, 139, z, "campfire[facing=east,lit=true]")
box(64, 66, 142, 142, -148, -138, "waxed_cut_copper")
box(67, 67, 141, 141, -148, -138, "waxed_cut_copper_stairs[facing=west]")
box(64, 65, 143, 149, -145, -144, "bricks")
put(64, 149, -145, "hay_block"); put(65, 149, -144, "hay_block")
late(64, 150, -145, "campfire[signal_fire=true,lit=true]")
late(65, 150, -144, "campfire[signal_fire=true,lit=true]")
for z in (-147, -140):
    late(64, 141, z, "lantern[hanging=true]")
put(64, 138, -148, "smoker[facing=east]"); put(64, 138, -147, "barrel[facing=up]")
put(64, 138, -142, "barrel[facing=up]"); put(64, 138, -141, "water_cauldron[level=3]")
# doner station
put(66, 138, -139, "polished_blackstone")
box(65, 65, 138, 138, -139, -139, "polished_blackstone")
box(65, 65, 139, 140, -139, -139, "magma_block")
put(65, 141, -139, "polished_blackstone")

# ---------------- butcher counter ----------------
box(68, 76, 138, 138, -136, -136, "quartz_bricks")
for x in range(68, 74):
    put(x, 139, -136, "glass")
late(74, 139, -136, "heavy_weighted_pressure_plate")
late(75, 139, -136, "light_weighted_pressure_plate")
put(76, 139, -136, "stonecutter[facing=north]")
# back shelves, chopping blocks, hanging rail
for x in range(68, 77):
    put(x, 138, -130, "barrel[facing=north]")
    put(x, 142, -131, "dark_oak_fence")
put(69, 138, -133, "stripped_oak_log[axis=y]")
put(73, 138, -133, "stripped_oak_log[axis=y]")
put(75, 138, -133, "grindstone[face=floor,facing=north]")

# ---------------- cold room ----------------
box(64, 67, 138, 142, -136, -136, "quartz_bricks")
box(67, 67, 138, 142, -135, -130, "quartz_bricks")
box(67, 67, 139, 141, -132, -130, "glass")
box(64, 67, 143, 143, -136, -130, "smooth_quartz")
put(64, 143, -133, "sea_lantern"); put(66, 143, -131, "sea_lantern")
late(67, 138, -134, "iron_door[facing=west,half=lower,hinge=left]")
late(67, 139, -134, "iron_door[facing=west,half=upper,hinge=left]")
late(68, 139, -135, "stone_button[face=wall,facing=east]")
late(66, 139, -135, "stone_button[face=wall,facing=west]")
for z in (-134, -132, -130):
    for y in (141, 142):
        late(65, y, z, "iron_chain[axis=y]")
put(64, 138, -130, "barrel[facing=up]"); put(64, 138, -131, "barrel[facing=up]")
put(64, 139, -130, "snow_block")

# ---------------- dining room ----------------
TABLES = [(x, z) for x in (70, 75) for z in (-148, -144)]
for x, z in TABLES:
    for xx in (x, x + 1):
        put(xx, 138, z, "dark_oak_slab[type=top]")
        put(xx, 138, z - 1, "spruce_stairs[facing=north]")
        put(xx, 138, z + 1, "spruce_stairs[facing=south]")
for x in range(69, 79):
    late(x, 138, -140, "red_carpet")
for x, z in ((78, -150), (78, -130), (69, -150), (78, -143), (78, -137)):
    late(x, 138, z, "potted_fern")

# ---------------- terrace ----------------
OUT_TABLES = [(83, -147), (83, -134)]
for x, z in OUT_TABLES:
    put(x, 138, z, "dark_oak_slab[type=top]")
    put(x - 1, 138, z, "spruce_stairs[facing=west]")
    put(x + 1, 138, z, "spruce_stairs[facing=east]")
for z in (-151, -142, -138, -129):
    put(85, 138, z, "polished_blackstone_wall")
    put(85, 139, z, "dark_oak_fence"); put(85, 140, z, "dark_oak_fence")
    late(85, 141, z, "lantern[hanging=false]")
for z in list(range(-150, -144)) + list(range(-135, -131)):
    put(85, 138, z, "spruce_fence")
for z in (-143, -137):
    put(82, 138, z, "barrel[facing=up]")
    late(82, 139, z, "potted_flowering_azalea_bush")

# ================= decorations (entities + food) =================
CMDS = []
def fm(v):
    s = ("%.3f" % v).rstrip("0").rstrip(".")
    s = s.replace("0.", ".", 1) if s.lstrip("-").startswith("0.") else s
    return ("0" if s == "-0" else s) + "f"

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
    CMDS.append('minecraft:summon block_display %.2f %.2f %.2f {Tags:["etl"],block_state:"minecraft:%s",transformation:%s}'
                % (cx, y, cz, name, mat(sx, sy, sz, tx, 0, tz, 0, ry)))

def item(name, x, y, z, s=0.5, flat=True, ry=0):
    CMDS.append('minecraft:summon item_display %.2f %.2f %.2f {Tags:["etl"],item:{id:"%s"},transformation:%s}'
                % (x, y, z, name, mat(s, s, s, rx=-90 if flat else 0, ry=ry)))

def text(msg, x, y, z, yaw, scale, color):
    CMDS.append('minecraft:summon text_display %.2f %.2f %.2f {Tags:["etl"],Rotation:[%df,0f],background:0,'
                'text:{text:"%s",color:"%s",bold:true},transformation:%s}'
                % (x, y, z, yaw, msg, color, mat(scale, scale, scale)))

# signs
text("ET LOKANTASI", 81.06, 145.62, -139.5, -90, 4.5, "#FFC94D")
text("KASAP • OCAKBAŞI • DÖNER", 81.06, 145.05, -139.5, -90, 1.9, "#FFFFFF")
text("KASAP REYONU", 72.5, 141.25, -136.0, 180, 1.4, "#FF6B5A")
text("Dana • Kuzu • Sucuk", 72.5, 140.85, -136.0, 180, 0.9, "#FFF2CC")
text("MENÜ", 72.5, 141.35, -149.93, 0, 1.4, "#FFC94D")
text("Adana Kebap\\nKuzu Pirzola\\nDana Antrikot\\nEt Döner", 72.5, 139.55, -149.93, 0, 0.8, "#FFFFFF")

# counter display: raw cuts inside the glass case
cuts = ["beef", "mutton", "chicken", "beef", "rabbit", "mutton"]
for i, x in enumerate(range(68, 74)):
    for k, dx in enumerate((0.28, 0.72)):
        item(cuts[i], x + dx, 139.06, -135.5 + (0.12 if k else -0.12), 0.5, True, random.randint(-30, 30))
    block("white_concrete", x + 0.5, 139.0, -135.5, 0.9, 0.03, 0.7)
item("cooked_beef", 74.5, 139.12, -135.5, 0.45)
# back shelf products
for i, x in enumerate(range(68, 77)):
    n = ["cooked_chicken", "cooked_beef", "honey_bottle", "cooked_mutton", "rabbit_stew",
         "cooked_beef", "cooked_chicken", "honey_bottle", "cooked_mutton"][i]
    item(n, x + 0.5, 139.28, -129.5, 0.55, False, 0)
# sucuk strings (horseshoe pairs) and pastirma slabs on the rail
for x in (68.5, 70.5, 72.5, 74.5, 76.5):
    for dx in (-0.12, 0.12):
        block("red_nether_bricks", x + dx, 141.15, -130.5, 0.11, 0.85, 0.11)
    block("red_nether_bricks", x, 141.1, -130.5, 0.35, 0.11, 0.11)
for x in (69.5, 71.5, 73.5, 75.5):
    block("orange_terracotta", x, 141.1, -130.5, 0.42, 0.8, 0.2)
    block("nether_wart_block", x, 141.07, -130.5, 0.3, 0.04, 0.22)
    block("black_concrete", x, 141.88, -130.5, 0.04, 0.2, 0.04)
# chopping blocks: meat + cleaver
for x in (69, 73):
    item("beef", x + 0.4, 139.04, -132.5, 0.6, True, 20)
    item("iron_axe", x + 0.75, 139.25, -132.4, 0.6, False, 40)

# cold room carcasses
for z in (-134, -132, -130):
    cx, cz = 65.5, z + 0.5
    block("nether_wart_block", cx, 139.25, cz, 0.42, 1.35, 0.7)
    block("red_nether_bricks", cx, 138.95, cz, 0.34, 0.32, 0.5)
    block("nether_wart_block", cx, 140.6, cz, 0.28, 0.42, 0.34)
    for k in range(4):
        block("bone_block", cx, 139.45 + k * 0.28, cz, 0.45, 0.06, 0.56)
    for dz in (-0.17, 0.17):
        block("bone_block", cx, 138.55, cz + dz, 0.09, 0.42, 0.09)

# doner: spit, meat cone, tomato and pepper
block("iron_block", 66.5, 139.0, -138.5, 0.07, 2.65, 0.07)
block("smooth_stone", 66.5, 139.0, -138.5, 0.85, 0.07, 0.85)
y = 139.22
for i, w in enumerate((0.30, 0.38, 0.45, 0.50, 0.55, 0.60, 0.64, 0.66, 0.60)):
    m = ["brown_terracotta", "stripped_jungle_wood", "brown_terracotta", "packed_mud"][i % 4]
    block(m, 66.5, y, -138.5, w * 0.9, 0.17, w * 0.9)
    block(m, 66.5, y + 0.005, -138.5, w * 0.9, 0.16, w * 0.9, 45)
    y += 0.17
block("red_concrete", 66.5, y + 0.03, -138.5, 0.22, 0.2, 0.22, 45)
block("lime_concrete", 66.5, y + 0.25, -138.5, 0.12, 0.2, 0.12)

# plates on tables
food = ["cooked_beef", "cooked_mutton", "cooked_chicken", "cooked_beef"]
k = 0
for x, z in TABLES:
    for xx in (x, x + 1):
        block("smooth_quartz", xx + 0.5, 139.0, z + 0.5, 0.6, 0.04, 0.6)
        item(food[k % 4], xx + 0.5, 139.08, z + 0.5, 0.45, True, random.randint(0, 359)); k += 1
    item("bread", x + 1.0, 139.04, z + 0.2, 0.3)
    block("light_blue_stained_glass", x + 1.0, 139.0, z + 0.8, 0.14, 0.3, 0.14)
for x, z in OUT_TABLES:
    block("smooth_quartz", x + 0.5, 139.0, z + 0.5, 0.7, 0.04, 0.7)
    item("cooked_beef", x + 0.5, 139.08, z + 0.5, 0.5)

# cow mascot on the terrace, looking east
cx, cz = 83.2, -130.3
block("polished_andesite", cx + 0.15, 138.0, cz, 2.1, 0.2, 1.1)
for dx in (-0.45, 0.4):
    for dz in (-0.23, 0.23):
        block("white_concrete", cx + dx, 138.32, cz + dz, 0.2, 0.55, 0.2)
        block("black_concrete", cx + dx, 138.2, cz + dz, 0.22, 0.13, 0.22)
block("white_concrete", cx, 138.82, cz, 1.3, 0.72, 0.72)
block("black_concrete", cx - 0.3, 139.1, cz, 0.42, 0.46, 0.74)
block("black_concrete", cx + 0.3, 138.95, cz, 0.28, 0.3, 0.74)
block("pink_terracotta", cx - 0.2, 138.67, cz, 0.35, 0.16, 0.4)
block("black_concrete", cx - 0.68, 138.85, cz, 0.06, 0.6, 0.06)
block("white_concrete", cx + 0.82, 139.22, cz, 0.45, 0.52, 0.5)
block("black_concrete", cx + 0.77, 139.55, cz, 0.38, 0.21, 0.52)
block("pink_concrete", cx + 1.1, 139.2, cz, 0.2, 0.25, 0.42)
for dz in (-0.17, 0.17):
    block("black_concrete", cx + 1.05, 139.55, cz + dz, 0.03, 0.08, 0.08)
    block("bone_block", cx + 0.78, 139.72, cz + dz, 0.09, 0.22, 0.09)
for dz in (-0.34, 0.34):
    block("black_concrete", cx + 0.72, 139.5, cz + dz, 0.12, 0.12, 0.24)

# food cooking on the grill (huge cook time so it never pops off)
GRILL = []
for i, z in enumerate(range(-147, -141)):
    a, b = [("beef", "mutton"), ("chicken", "beef"), ("mutton", "chicken")][i % 3]
    items = ",".join('{Slot:%db,id:"%s"}' % (s, (a, b)[s % 2]) for s in range(4))
    GRILL.append("minecraft:data merge block 66 139 %d {Items:[%s]}" % (z, items))
    GRILL.append("minecraft:data merge block 66 139 %d {CookingTotalTimes:[I;999999999,999999999,999999999,999999999]}" % z)

def wait():
    while True:
        st = json.loads(rpc("build_status", {"wait_seconds": 90}, 150))
        if not st.get("running") and not st.get("queued_jobs"):
            return st

if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "dry"
    print(len(G), "solid,", len(LATE), "attached,", len(CMDS), "entities; longest cmd",
          max(map(len, CMDS + GRILL)))
    if mode == "blocks":
        for d in (G, LATE):
            blocks = [[x, y, z, s] for (x, y, z), s in sorted(d.items(), key=lambda kv: kv[0][1])]
            print(rpc("place_blocks", {"blocks": blocks, "auto_connect": True})[:500])
            print(json.dumps(wait())[:700])
    elif mode == "deco":
        assert max(map(len, CMDS + GRILL)) < 256
        for c in GRILL[1::2] + GRILL[0::2]:  # cook times first
            print(rpc("run_command", {"command": c})[:200])
        with ThreadPoolExecutor(6) as ex:
            res = list(ex.map(lambda c: rpc("run_command", {"command": c}), CMDS))
        for r in res[:3] + [r for r in res if "rror" in str(r) or "Unknown" in str(r)][:8]:
            print(str(r)[:300])
