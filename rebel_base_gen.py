"""Rebel base v2. Local frame: lx = viewer's right (south), lz+ = toward the entrance (west),
y = 0 is the main deck. World: X = CX - lz, Z = CZ + lx, Y = Y0 + y."""
import json, math, random
random.seed(11)
CX, CZ, Y0 = 1006, 210, 100
M = "minecraft:"
B, ATT, WATER = {}, {}, {}          # structure, attachments (sent after), water (sent last)

def put(x, y, z, s):
    B[x, y, z] = s; ATT.pop((x, y, z), None)
def att(x, y, z, s):
    ATT[x, y, z] = s; B.pop((x, y, z), None)
def box(x0, x1, y0, y1, z0, z1, s):
    for x in range(x0, x1+1):
        for y in range(y0, y1+1):
            for z in range(z0, z1+1):
                put(x, y, z, s(x, y, z) if callable(s) else s)
def air(x0, x1, y0, y1, z0, z1): box(x0, x1, y0, y1, z0, z1, "air")
def mix(*pairs):
    names, weights = zip(*pairs)
    return lambda *_: random.choices(names, weights)[0]

# local directions -> world facing
FWD, BACK, RIGHT, LEFT = "east", "west", "south", "north"

ROOMWALL = mix(("stone_bricks", 76), ("cracked_stone_bricks", 10), ("mossy_stone_bricks", 8), ("andesite", 6))
BRICKWALL = mix(("bricks", 80), ("stone_bricks", 12), ("granite", 8))
HALLWALL = mix(("cyan_terracotta", 84), ("gray_concrete", 10), ("tuff", 6))
FLOOR = mix(("polished_andesite", 74), ("andesite", 18), ("tuff", 8))
DECK = mix(("polished_andesite", 72), ("andesite", 16), ("smooth_stone", 12))
CONC = mix(("polished_tuff", 78), ("tuff", 14), ("cyan_terracotta", 8))
CORE = mix(("polished_deepslate", 70), ("deepslate_bricks", 22), ("deepslate_tiles", 8))

def lantern(x, y, z, hanging=True):
    att(x, y, z, "lantern[hanging=%s]" % ("true" if hanging else "false"))

def room(x0, x1, z0, z1, wall=ROOMWALL, h=6, lamps=True):
    """x0..x1, z0..z1 is the interior."""
    box(x0-1, x1+1, 0, h+1, z0-1, z1+1, wall)
    box(x0, x1, 0, 0, z0, z1, FLOOR)
    air(x0, x1, 1, h, z0, z1)
    for x in range(x0-1, x1+2, 6):                      # timber posts and beams
        for z in (z0, z1): box(x, x, 1, h, z, z, "stripped_spruce_log") if x0 < x < x1 else None
        if x0 < x < x1: box(x, x, h, h, z0+1, z1-1, "stripped_spruce_log[axis=z]")
    if lamps:
        for x in range(x0+3, x1-1, 6):
            for z in range(z0+3, z1-1, 6):
                att(x, h, z, "iron_chain"); lantern(x, h-1, z)
        for x in range(x0+1, x1, 5):
            for z in range(z0+1, z1, 5):
                att(x, 4, z, "light[level=9]")

# ---------------------------------------------------------------- rooms
room(-12, 12, -50, -34)                     # command
room(16, 28, -60, -37, BRICKWALL)           # shooting range
room(35, 51, -23, -7)                       # armory
room(35, 55, 1, 23, BRICKWALL)              # barracks + canteen
room(-51, -35, -23, -7)                     # infirmary
room(-51, -35, 3, 21, BRICKWALL)            # generator
room(-7, 7, 35, 45)                         # guard room
room(-22, -16, -72, -39, ROOMWALL, 4, False)  # escape tunnel

# ---------------------------------------------------------------- central hall
def dome(r): return 22 + int(round(10 * max(0, 1 - (r/31.0)**2)))
for x in range(-31, 32):
    for z in range(-31, 32):
        r = math.hypot(x, z)
        if r > 31.3: continue
        top = dome(r)
        ang = math.degrees(math.atan2(z, x))
        put(x, -10, z, CORE())
        for y in range(-9, top+2):
            if r > 28.6:
                rib = int(ang % 15) < 3
                put(x, y, z, "deepslate_tiles" if (y in (-1, 11, 22) or (rib and y > 0)) else HALLWALL())
            elif y >= top:
                put(x, y, z, "deepslate_tiles" if (int(ang % 30) < 3 or int(r) % 9 == 0) else HALLWALL())
            else:
                put(x, y, z, "air")
        if r <= 28.6:
            WATER[x, -9, z] = "water"
        if r <= 20.4:                                   # platform
            for y in range(-9, 1):
                WATER.pop((x, y, z), None)
                put(x, y, z, DECK() if y == 0 else ("deepslate_tiles" if y in (-1, -7) else CONC()))
        if 25.6 < r <= 28.6:                            # ledge ring
            put(x, 0, z, DECK()); put(x, -1, z, "polished_deepslate")
        if 13.5 <= r <= 16.5 and z > 0 and abs(x) > 3:  # curved floor grates
            put(x, 0, z, "dark_oak_planks" if int(ang) % 8 < 4 else "polished_blackstone")

# bridges
BR = []
for t in range(19, 27):
    for w in range(-2, 3):
        BR += [(w, t), (w, -t), (t, w), (-t, w)]
for x, z in BR:
    put(x, 0, z, DECK()); put(x, -1, z, "deepslate_tiles") if abs(x) == 2 or abs(z) == 2 else None
BRS = set(BR)

# railings: platform edge, ledge inner edge, bridge sides
def ring(r_in, r_out):
    return [(x, z) for x in range(-29, 30) for z in range(-29, 30) if r_in < math.hypot(x, z) <= r_out]
def onbridge(x, z): return min(abs(x), abs(z)) <= 2 and 18 < max(abs(x), abs(z)) < 28
rails = set()
for x, z in ring(18.6, 20.4):
    if any(math.hypot(x+i, z+j) > 20.4 for i in (-1, 0, 1) for j in (-1, 0, 1)) and not (min(abs(x), abs(z)) <= 1): rails.add((x, z))
for x, z in ring(25.6, 27.2):
    if any(math.hypot(x+i, z+j) <= 25.6 for i in (-1, 0, 1) for j in (-1, 0, 1)) and not (min(abs(x), abs(z)) <= 1): rails.add((x, z))
for t in range(21, 26):
    for w in (-2, 2):
        rails |= {(w, t), (w, -t), (t, w), (-t, w)}
for x, z in rails:
    att(x, 1, z, "iron_bars")

# big pipes across the front and back of the trench
for deg in (35, 62, 118, 145, 235, 305):
    ca, sa = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    for i in range(0, 91):
        d = 20 + i/10
        for u in range(-3, 4):
            for v in range(-3, 4):
                q = math.hypot(u, v)
                if q <= 3.2:
                    p = (round(ca*d - sa*u), -5+v, round(sa*d + ca*u))
                    if 20.4 < math.hypot(p[0], p[2]) <= 28.6 and p[1] < -1:
                        WATER.pop(p, None)
                        put(*p, ("deepslate_tiles" if int(d) % 4 == 0 else "light_gray_terracotta") if q > 2.1 else "black_concrete")

# ladder out of the trench (platform wall, west-south side)
for y in range(-9, 1):
    put(21, y, 6, "air") if y == 0 else None
    put(20, y, 6, "polished_deepslate"); att(21, y, 6, "ladder[facing=%s]" % RIGHT); WATER.pop((21, y, 6), None)

# ---------------------------------------------------------------- monument
box(-4, 4, 1, 6, -8, 2, CORE)
for x in range(-3, 4):
    for z in range(-8, -4):
        box(x, x, 7, 14 + (x*x + z) % 5, z, z, CORE)
air(-1, 1, 7, 9, -5, -5)
box(-1, 1, 7, 9, -6, -6, "black_concrete")
for i in range(6):
    z = 8 - i
    for x in range(-4, 5):
        if i: box(x, x, 1, i, z, z, CORE)
        put(x, i+1, z, "deepslate_tile_stairs[facing=%s,half=bottom]" % FWD)
for cx, cz, top in ((-7, 0, 18), (7, 0, 18), (-5, -10, 20), (5, -10, 20)):
    for x in range(cx-3, cx+4):
        for z in range(cz-3, cz+4):
            d = math.hypot(x-cx, z-cz)
            for y in range(1, top+1):
                if d <= (2.6 if y < top else 1.8): put(x, y, z, CONC())
            if d <= 1.3: put(x, top+1, z, "polished_tuff_slab[type=bottom]")
            if 1.8 < d <= 2.6: put(x, top, z, "polished_tuff_slab[type=bottom]")
for s in (-1, 1):                                       # sloped side supports, smoothed with slabs
    for x in range(-20, 21):
        for z in range(-2, 15):
            t = max(0, min(1, ((s*x-8)*7 + (z-1)*10) / 149))
            if math.hypot(s*x-8-7*t, z-1-10*t) <= 1.7 and math.hypot(x, z) < 18.6:
                room_to_pass = math.hypot(x, z) >= 16.6
                hh = 13.5 - 10*t
                full = int(hh)
                for y in range(1, full+1):
                    c = CONC()
                    if not room_to_pass: put(x, y, z, c)
                if hh - full >= .5 and not room_to_pass: put(x, full+1, z, "polished_tuff_slab[type=bottom]")
# table with lamp
for x in (13, 15):
    for z in (-2, 0): put(x, 1, z, "spruce_fence")
box(13, 15, 2, 2, -2, 0, "spruce_slab[type=bottom]")
put(14, 2, -1, "spruce_planks"); lantern(14, 3, -1, False)

# ---------------------------------------------------------------- hall lighting
for x, z in ((-7, 0), (7, 0), (-5, -10), (5, -10)):
    lantern(x, 20 if z == 0 else 22, z, False)
for deg in range(15, 360, 30):                          # long chains from the dome
    for rad, low in ((12, 20), (23, 15)):
        x, z = round(rad*math.cos(math.radians(deg))), round(rad*math.sin(math.radians(deg)))
        if rad == 23 and deg % 60 != 15: continue
        for y in range(low+1, dome(math.hypot(x, z))):
            att(x, y, z, "iron_chain")
        lantern(x, low, z)
for deg in range(0, 360, 15):                           # soft fill light
    for rad, y in ((24, 3), (17, 3), (10, 12), (25, 14), (24, -3)):
        p = (round(rad*math.cos(math.radians(deg))), y, round(rad*math.sin(math.radians(deg))))
        if B.get(p) == "air": att(*p, "light[level=8]")
for deg in range(20, 360, 40):                          # wall lamps above the ledge
    x, z = round(27.6*math.cos(math.radians(deg))), round(27.6*math.sin(math.radians(deg)))
    if B.get((x, 5, z)) == "air": put(x, 4, z, "polished_deepslate_wall"); lantern(x, 5, z, False)
# floodlight on the back-left wall
for deg in (222, 224, 226):
    for y in (16, 17):
        put(round(28*math.cos(math.radians(deg))), y, round(28*math.sin(math.radians(deg))), "sea_lantern")
# red cloth banners on the back wall
for deg in range(0, 360):
    if 244 <= deg <= 253 or 287 <= deg <= 296:
        x, z = round(28.4*math.cos(math.radians(deg))), round(28.4*math.sin(math.radians(deg)))
        for y in range(6, 18): put(x, y, z, "red_wool")

# ---------------------------------------------------------------- corridors (3 wide, 4 high)
def corridor(x0, x1, z0, z1, along):
    if along == "x":
        box(x0, x1, 0, 5, z0-1, z1+1, ROOMWALL)
    else:
        box(x0-1, x1+1, 0, 5, z0, z1, ROOMWALL)
    box(x0, x1, 0, 0, z0, z1, FLOOR); air(x0, x1, 1, 4, z0, z1)
    att((x0+x1)//2, 4, (z0+z1)//2, "lantern[hanging=true]")
inside = lambda k: math.hypot(k[0], k[2]) <= 28.6
keep_b = {k: v for k, v in B.items() if inside(k)}
keep_a = {k: v for k, v in ATT.items() if inside(k)}
corridor(-1, 1, -34, -26, "z")      # command
corridor(-1, 1, 26, 34, "z")        # guard room
corridor(24, 34, -16, -14, "x")     # armory
corridor(25, 34, 11, 13, "x")       # barracks
corridor(-34, -24, -16, -14, "x")   # infirmary
corridor(-34, -25, 11, 13, "x")     # generator
corridor(13, 15, -45, -43, "x")     # command -> range
corridor(-15, -13, -45, -43, "x")   # command -> escape tunnel

for k, v in keep_b.items(): put(*k, v)               # corridor shells must not block the ledge
for k, v in keep_a.items(): att(*k, v)

# ---------------------------------------------------------------- command room
box(-5, 5, 1, 1, -45, -40, "dark_oak_planks")
box(-4, 4, 2, 2, -44, -41, "moss_carpet")
for x, z in ((-3, -43), (1, -42), (3, -44)): att(x, 2, z, "red_carpet")
att(0, 2, -43, "lantern[hanging=false]")
for x in range(-4, 5, 2):
    for z in (-47, -38): att(x, 1, z, "spruce_stairs[facing=%s]" % (BACK if z < -42 else FWD)) if not -2 < x < 2 or z == -47 else None
box(-7, 7, 2, 4, -51, -51, "stripped_oak_wood")
for x in range(-6, 7, 3): box(x, x+1, 3, 3, -51, -51, "moss_block" if x % 2 else "light_blue_terracotta")
for x in (-11, -10, 10, 11): put(x, 1, -49, "cartography_table"); put(x, 1, -35, "bookshelf"); put(x, 2, -35, "bookshelf")
for x in (-10, 10): box(x, x, 2, 5, -51, -51, "red_wool")
# radio corner inside the command room
for z in range(-41, -35, 2):
    put(-12, 1, z, "barrel[facing=up]"); put(-12, 2, z, "note_block"); att(-11, 1, z, "spruce_stairs[facing=%s]" % RIGHT)
put(-12, 1, -40, "spruce_planks"); put(-12, 1, -38, "spruce_planks"); put(-12, 2, -40, "redstone_lamp"); put(-12, 2, -38, "jukebox")
box(-12, -12, 3, 3, -41, -37, "iron_trapdoor[facing=%s,half=bottom,open=false]" % RIGHT)

# armory
for z in (-21, -18, -12, -9):
    for x in range(38, 49):
        put(x, 1, z, "barrel[facing=up]" if x % 3 else "spruce_planks")
        put(x, 2, z, "iron_bars" if x % 2 else "air")
for x, s in ((50, "smithing_table"), (49, "crafting_table")): put(x, 1, -23, s)
put(51, 1, -23, "anvil"); put(51, 1, -15, "grindstone[face=floor]"); put(51, 1, -13, "fletching_table")
for z in range(-22, -7, 2): att(51, 1, z, "chest[facing=%s]" % LEFT) if z not in (-15, -13) else None
box(36, 37, 1, 2, -8, -7, "spruce_planks")

# barracks and canteen
for z in (3, 7, 17, 21):
    for x in (48, 52):
        for y in (1, 3):
            att(x, y, z, "green_bed[facing=%s,part=foot]" % RIGHT)
            att(x+1, y, z, "green_bed[facing=%s,part=head]" % RIGHT)
        box(x, x+1, 2, 2, z, z, "spruce_slab[type=top]")
        for px in (x-1, x+2): box(px, px, 1, 4, z, z, "spruce_fence")
for z in (6, 18):
    for x in range(37, 44):
        put(x, 1, z, "spruce_slab[type=top]")
        att(x, 1, z-2, "spruce_stairs[facing=%s]" % BACK) if False else None
        put(x, 1, z-2, "spruce_stairs[facing=%s]" % BACK); put(x, 1, z+2, "spruce_stairs[facing=%s]" % FWD)
    lantern(40, 2, z, False)
for x, s in ((36, "furnace[facing=%s]" % FWD), (37, "smoker[facing=%s]" % FWD), (38, "barrel[facing=up]"), (39, "cauldron")):
    put(x, 1, 23, s.replace(FWD, BACK) if False else s.replace("facing=east", "facing=east"))
for x in (36, 37): put(x, 1, 23, ("furnace" if x == 36 else "smoker") + "[facing=%s]" % BACK if False else ("furnace" if x == 36 else "smoker") + "[facing=east]")

# shooting range (targets on the far end)
for x in (18, 22, 26):
    box(x-1, x+1, 1, 3, -60, -60, "white_concrete"); put(x, 2, -60, "target")
    lantern(x, 1, -57, False)
for x in range(16, 29):
    if x % 4 != 0: put(x, 1, -43 if x > 17 else -47, "sandstone_wall" if x % 2 else "sandstone")
for x in (20, 24): box(x, x, 1, 1, -57, -49, "spruce_fence")
box(26, 28, 1, 2, -39, -37, "hay_block")

# infirmary
for z in (-22, -18, -14, -10):
    if z == -14: continue
    att(-49, 1, z, "white_bed[facing=%s,part=foot]" % LEFT); att(-50, 1, z, "white_bed[facing=%s,part=head]" % LEFT)
    box(-50, -46, 1, 3, z+2, z+2, "green_stained_glass_pane")
    put(-51, 1, z, "spruce_planks"); att(-51, 2, z, "potted_red_tulip")
for x in range(-45, -36, 2):
    put(x, 1, -23, "white_concrete"); att(x, 2, -23, "brewing_stand" if x % 4 else "flower_pot")
put(-37, 1, -8, "water_cauldron[level=3]"); put(-39, 1, -8, "composter")
box(-44, -42, 1, 1, -9, -8, "white_concrete"); att(-43, 2, -8, "red_carpet")

# generator room
box(-47, -41, 1, 4, 8, 15, mix(("waxed_exposed_cut_copper", 70), ("waxed_weathered_cut_copper", 30)))
box(-46, -42, 5, 5, 9, 14, "waxed_cut_copper_slab[type=bottom]")
for z in (10, 13): box(-44, -44, 5, 6, z, z, "lightning_rod[facing=up]")
box(-40, -35, 4, 4, 9, 9, "waxed_exposed_copper"); box(-51, -48, 3, 3, 14, 14, "waxed_exposed_copper")
for z in (5, 6, 7): put(-51, 1, z, "blast_furnace[facing=south]"); put(-51, 2, z, "polished_blackstone_button[face=floor]")
box(-40, -37, 1, 2, 19, 21, "barrel[facing=up]"); put(-51, 1, 20, "redstone_block"); put(-51, 2, 20, "redstone_lamp")

# guard room: sandbags and barricade, doorway into the stair tunnel
for x in (-6, -5, -4, -3, 3, 4, 5, 6):
    put(x, 1, 38, "sandstone")
    if abs(x) > 3: put(x, 2, 38, "sandstone_slab[type=bottom]")
for x, z in ((-7, 44), (-6, 44), (-7, 43), (7, 44), (6, 44)): put(x, 1, z, "barrel[facing=up]")
put(7, 1, 36, "crafting_table"); lantern(7, 2, 36, False)

# escape tunnel: water channel and a ladder to a surface hatch
for z in range(-72, -38):
    for x in (-20, -19, -18):
        put(x, -2, z, "deepslate_tiles"); put(x, 0, z, "air"); WATER[x, -1, z] = "water"
    for x in (-21, -17): put(x, -1, z, "deepslate_bricks")
    for x in (-22, -16): put(x, -1, z, "deepslate_bricks")
    if z % 7 == 0: lantern(-22, 1, z, False); att(-16, 2, z, "light[level=7]")
for x in (-21, -20, -19, -18, -17):
    for z in (-45, -44, -43): put(x, 0, z, "spruce_slab[type=top]")
box(-20, -18, -2, -1, -73, -73, "deepslate_bricks")
for z in (-72, -71): box(-21, -17, 0, 0, z, z, FLOOR)
for z in (-72, -71):
    for x in (-20, -19, -18): WATER.pop((x, -1, z), None); put(x, -1, z, "deepslate_bricks")
for y in range(1, 38):
    for x in (-20, -19, -18):
        for z in (-73, -72, -71):
            if y > 5 and (x, z) != (-19, -72): put(x, y, z, "stone_bricks")
    att(-19, y, -72, "ladder[facing=%s]" % BACK);
    if y > 5: put(-19, y, -73, "stone_bricks")
    else: put(-19, y, -73, "stone_bricks")
att(-19, 38, -72, "spruce_trapdoor[facing=%s,half=bottom,open=false]" % BACK)

# ---------------------------------------------------------------- entrance stair tunnel + street bunker
for i in range(37):
    z, y = 47 + i, i + 1
    for x in range(-2, 3):
        for yy in range(y-2, min(y+6, 37)+1):
            put(x, yy, z, ROOMWALL())
    for x in (-1, 0, 1):
        air(x, x, y+1, y+4, z, z)
        put(x, y, z, "stone_brick_stairs[facing=%s,half=bottom]" % BACK)
    if i % 6 == 3: att(-1, y+4, z, "light[level=11]"); lantern(1, y+4, z) if y + 5 < 37 else None
    if y + 5 <= 37: put(1, y+5, z, ROOMWALL())
air(-1, 1, 1, 4, 46, 46)
box(-2, 2, 0, 0, 46, 46, FLOOR)

# street bunker (floor y=37 is ground level)
STREET = mix(("stone", 50), ("cobblestone", 25), ("andesite", 25))
for x in range(-5, 6):
    for z in range(76, 89):
        if not (abs(x) <= 1 and z <= 83): put(x, 37, z, STREET())
for x in range(-4, 5):
    for z in range(76, 88):
        edge = abs(x) == 4 or z in (76, 87)
        for y in range(38, 43):
            put(x, y, z, BRICKWALL() if edge else "air")
        put(x, 43, z, "stone_brick_slab[type=bottom]" if edge else "stone_bricks")
# headroom above the top steps
for i in range(31, 37):
    for x in (-1, 0, 1): air(x, x, i+2, min(i+5, 42), 47+i, 47+i)
air(-1, 0, 38, 40, 87, 87)
for x, h in ((-1, "right"), (0, "left")):
    att(x, 38, 87, "spruce_door[facing=%s,half=lower,hinge=%s]" % (BACK, h))
    att(x, 39, 87, "spruce_door[facing=%s,half=upper,hinge=%s]" % (BACK, h))
for x in (-4, 4):
    for z in (80, 81, 83): put(x, 40, z, "iron_bars")
lantern(-3, 42, 85); lantern(3, 42, 85); lantern(-3, 42, 78); lantern(3, 42, 78)
# broken alley walls around the bunker
for x, zs in ((-8, range(78, 91)), (8, range(76, 87))):
    for z in zs:
        h = random.choice((0, 1, 2, 3, 3, 4))
        for y in range(38, 38+h): put(x, y, z, BRICKWALL())
for x, z in ((6, 89), (7, 89), (7, 90), (-6, 89)): put(x, 38, z, "barrel[facing=up]")

# ---------------------------------------------------------------- export
def world(d):
    out = []
    for (x, y, z), s in d.items():
        out.append({"pos": [CX - z, Y0 + y, CZ + x], "state": M + s})
    out.sort(key=lambda b: (b["pos"][1], b["pos"][0], b["pos"][2]))
    return out
for k in list(WATER):
    if B.get(k, "air") != "air" or k in ATT: del WATER[k]
    else: B.pop(k, None)
for name, d in (("solid", B), ("detail", ATT), ("water", WATER)):
    w = world(d)
    json.dump(w, open("rebel_base_%s.json" % name, "w"))
    xs, ys, zs = zip(*(b["pos"] for b in w))
    print(name, len(w), "X", min(xs), max(xs), "Y", min(ys), max(ys), "Z", min(zs), max(zs))
