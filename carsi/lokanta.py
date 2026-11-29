# LEZZET LOKANTASI: brick and timber tradesmen's restaurant with a steam counter, open kitchen and a terrace.
import random
from common import Shop


def build(dx):
    s = Shop("lok", dx)
    rnd = random.Random(23)
    put, late, box, stair = s.put, s.late, s.box, s.stair

    # ---------------- floor ----------------
    for x in range(17):
        for z in range(21):
            put(x, 0, z, "spruce_planks" if (x + z) % 2 else "stripped_oak_wood[axis=x]")
    for x in range(1, 16):
        for z in range(14, 20):
            put(x, 0, z, "polished_andesite" if (x + z) % 2 else "smooth_stone")
    box(7, 9, 0, 0, 1, 11, "terracotta")

    # ---------------- walls ----------------
    brick = lambda: "granite" if rnd.random() < .07 else "bricks"
    for y in range(1, 7):
        m = "stone_bricks" if y == 1 else brick
        box(0, 16, y, y, 0, 0, m)
        box(0, 16, y, y, 20, 20, m)
        box(0, 0, y, y, 0, 20, m)
        box(16, 16, y, y, 0, 20, m)
    for x, z in ((0, 0), (16, 0), (0, 20), (16, 20), (0, 7), (16, 7), (0, 14), (16, 14), (6, 0), (10, 0)):
        box(x, x, 1, 6, z, z, "stripped_dark_oak_log[axis=y]")
    box(0, 16, 5, 5, 0, 0, "stripped_dark_oak_log[axis=x]")

    for a, b in ((1, 5), (11, 15)):
        box(a, b, 2, 4, 0, 0, "glass_pane", True)
        box((a + b) // 2, (a + b) // 2, 2, 4, 0, 0, "dark_oak_fence", True)
    box(7, 9, 1, 4, 0, 0, "dark_oak_planks")
    s.door(7, 0, "oak", "south", "left")
    s.door(8, 0, "oak", "south", "right")
    s.door(9, 0, "oak", "south", "right")
    box(7, 9, 3, 3, 0, 0, "orange_stained_glass")
    for z0, z1 in ((2, 5), (9, 12), (16, 18)):
        for x in (0, 16):
            box(x, x, 3, 4, z0, z1, "glass_pane", True)

    # striped awning
    for x in range(17):
        m = "red_nether_brick" if x % 2 else "quartz"
        stair(x, 5, -1, m, "south")
        stair(x, 4, -2, m, "south")

    # ---------------- ceiling and tiled mansard roof ----------------
    box(0, 16, 6, 6, 0, 20, "spruce_planks")
    for z in (4, 9, 14):
        box(1, 15, 6, 6, z, z, "stripped_dark_oak_log[axis=x]")
    for ring in (0, 1, 2):
        y = 7 + ring
        x0, x1, z0, z1 = ring, 16 - ring, 1 + ring, 20 - ring
        for x in range(x0, x1 + 1):
            stair(x, y, z1, "mangrove", "north")
            stair(x, y, z0, "mangrove", "south")
        for z in range(z0 + 1, z1):
            stair(x0, y, z, "mangrove", "east")
            stair(x1, y, z, "mangrove", "west")
    box(3, 13, 9, 9, 4, 17, "mangrove_planks")
    # chimney with smoke
    box(12, 13, 7, 13, 16, 17, "bricks")
    box(12, 13, 14, 14, 16, 17, "campfire[lit=true,facing=north]", True)

    # ---------------- front sign ----------------
    box(2, 14, 6, 9, 0, 0, "dark_oak_planks")
    for x in range(2, 15):
        late(x, 10, 0, "dark_oak_slab[type=bottom]")
    for x in (1, 15):
        box(x, x, 6, 9, 0, 0, "stripped_dark_oak_log[axis=y]")
        late(x, 10, 0, "lantern[hanging=false]")
    s.text("LEZZET LOKANTASI", 8.5, 8.15, -0.06, 3.9, "#FFD25A")
    s.text("Ev Yemekleri • Sulu Yemek • Çorba", 8.5, 6.85, -0.06, 1.9, "#FFF3DC")
    for x in (5, 11):
        late(x, 3, -1, "lantern[hanging=true]")

    # ---------------- terrace with umbrellas ----------------
    for x in range(17):
        for z in range(-9, -4):
            put(x, 0, z, "stripped_spruce_wood[axis=x]")
    for x in (2, 6, 10, 14):
        pass
    for tx in (3, 13):
        late(tx, 1, -7, "spruce_fence")
        late(tx, 2, -7, "spruce_pressure_plate")
        stair(tx - 1, 1, -7, "oak", "west")
        stair(tx + 1, 1, -7, "oak", "east")
        # umbrella: pole on the table, 3x3 canvas
        s.disp("stripped_dark_oak_log", tx + .5, 2.0, -6.5, .09, 1.9, .09)
        for i in range(-1, 2):
            for k in range(-1, 2):
                late(tx + i, 4, -7 + k, ("red_nether_brick" if (i + k) % 2 == 0 else "smooth_quartz")
                     + "_slab[type=bottom]")
        late(tx, 4, -7, "red_nether_brick_slab[type=double]")
        for k, (dx_, dz_) in enumerate(((-.2, -.18), (.2, .18))):
            s.disp("white_concrete", tx + .5 + dx_, 2.07, -6.5 + dz_, .32, .03, .32)
            s.disp("red_concrete", tx + .5 - dx_, 2.07, -6.5 + dz_, .13, .15, .13)
            s.disp("orange_terracotta", tx + .5 + dx_, 2.1, -6.5 + dz_, .18, .07, .18)
    for x in range(17):
        if not 6 <= x <= 10:
            if x in (0, 1, 15, 16, 5, 11):
                put(x, 1, -9, "barrel[facing=up]")
                late(x, 2, -9, rnd.choice(("potted_red_tulip", "potted_orange_tulip", "potted_fern")))
            else:
                late(x, 1, -9, "spruce_fence")
    # chalkboard menu stand
    s.disp("dark_oak_planks", 9.6, 1.0, -5.4, 1.5, 1.5, .1)
    s.disp("black_concrete", 9.6, 1.12, -5.46, 1.34, 1.28, .02)
    for i, (line, c) in enumerate((("BUGÜN", "#FFD25A"), ("Kuru + Pilav", "#FFFFFF"),
                                   ("Mercimek Çorbası", "#FFFFFF"), ("Sütlaç ikram!", "#FF9A9A"))):
        s.text(line, 9.6, 2.1 - i * .27, -5.49, .62, c)

    # ---------------- ceiling lamps ----------------
    for x in (4, 12):
        for z in (3, 7, 11):
            late(x, 5, z, "lantern[hanging=true]")
    for x in (3, 8, 13):
        for z in (2, 6, 11, 17):
            put(x, 6, z, "ochre_froglight[axis=y]")

    # ---------------- six dining tables ----------------
    def plate(cx, y, cz, dish):
        s.disp("white_concrete", cx, y, cz, .36, .025, .36)
        if dish == 0:      # rice and beans
            s.disp("snow_block", cx - .07, y + .025, cz, .17, .08, .2)
            s.disp("orange_terracotta", cx + .08, y + .025, cz, .15, .055, .22)
        elif dish == 1:    # meatballs, fries
            for k in range(3):
                s.disp("brown_terracotta", cx - .08, y + .025, cz - .09 + k * .09, .13, .06, .07, ry=25)
            s.disp("yellow_concrete", cx + .08, y + .025, cz, .12, .05, .2, ry=-15)
        elif dish == 2:    # soup bowl
            s.disp("terracotta", cx, y + .025, cz, .24, .09, .24)
            s.disp("orange_concrete", cx, y + .112, cz, .19, .008, .19)
        else:              # salad
            s.disp("lime_concrete", cx - .04, y + .025, cz - .04, .16, .07, .16, ry=20)
            s.disp("red_concrete", cx + .07, y + .03, cz + .06, .09, .08, .09, ry=40)

    n = 0
    for tx in (3, 13):
        for z0 in (2, 5, 8):
            for z in (z0, z0 + 1):
                late(tx, 1, z, "dark_oak_slab[type=top]")
                stair(tx - 1, 1, z, "spruce", "west")
                stair(tx + 1, 1, z, "spruce", "east")
            cx, cz = tx + .5, z0 + 1.0
            s.disp("white_concrete", cx, 2.0, cz, 1.06, .025, 2.04)
            s.disp("red_concrete", cx, 2.025, cz, .34, .008, 2.05)
            for u in (-.31, .31):
                for v in (-.5, .5):
                    plate(cx + u, 2.035, cz + v, (n + int(u > 0) + 2 * int(v > 0)) % 4)
                    s.disp("light_blue_stained_glass", cx + u * 1.15, 2.035, cz + v + .3, .11, .19, .11)
                    s.disp("iron_block", cx + u, 2.035, cz + v - .24, .26, .012, .035)
            # bread basket, salt, pepper, napkins
            s.disp("stripped_jungle_wood", cx, 2.035, cz, .4, .09, .28)
            s.item("minecraft:bread", cx - .06, 2.15, cz, .3, True, 30)
            s.item("minecraft:bread", cx + .08, 2.17, cz + .02, .28, True, -25)
            s.disp("white_concrete", cx - .07, 2.035, cz - .26, .07, .15, .07)
            s.disp("black_concrete", cx + .07, 2.035, cz - .26, .07, .15, .07)
            s.disp("quartz_block", cx, 2.035, cz + .28, .2, .11, .08)
            n += 1

    # ---------------- steam counter (benmari) ----------------
    for x in range(2, 13):
        put(x, 1, 12, "polished_diorite")
    s.disp("dark_oak_planks", 7.5, 1.12, 11.97, 11.0, .72, .04)
    s.disp("smooth_quartz", 7.5, 2.0, 12.5, 11.1, .04, 1.05)
    TOP = 2.04
    foods = [("Mercimek Çorbası", "orange_concrete", "yellow_concrete", "pot"),
             ("Kuru Fasulye", "red_terracotta", "bone_block", "tray"),
             ("Pirinç Pilavı", "snow_block", "white_concrete_powder", "heap"),
             ("İzmir Köfte", "red_concrete", "brown_terracotta", "tray"),
             ("Taze Fasulye", "green_terracotta", "green_concrete", "tray"),
             ("Karnıyarık", "red_terracotta", "purple_terracotta", "boats"),
             ("Fırın Tavuk", "yellow_terracotta", "stripped_jungle_wood", "tray"),
             ("Makarna", "yellow_concrete_powder", "yellow_concrete", "heap"),
             ("Sütlaç", "white_concrete", "brown_terracotta", "cups")]
    for i, (label, base, bits, kind) in enumerate(foods):
        cx = 2.75 + i * 1.16
        if kind == "pot":
            s.disp("iron_block", cx, TOP, 12.5, .76, .5, .66)
            s.disp(base, cx, TOP + .5, 12.5, .66, .012, .56)
            s.disp("light_gray_concrete", cx + .2, TOP + .5, 12.38, .06, .42, .06, ry=20)
        elif kind == "cups":
            s.disp("iron_block", cx, TOP, 12.5, .96, .04, .72)
            for u in (-.3, 0, .3):
                for v in (-.18, .18):
                    s.disp("terracotta", cx + u, TOP + .04, 12.5 + v, .22, .14, .22)
                    s.disp("white_concrete", cx + u, TOP + .18, 12.5 + v, .18, .012, .18)
                    s.disp(bits, cx + u, TOP + .19, 12.5 + v, .09, .008, .09, ry=30)
        else:
            s.disp("iron_block", cx, TOP, 12.5, .98, .16, .74)
            s.disp(base, cx, TOP + .16, 12.5, .88, .02, .64)
            if kind == "heap":
                s.disp(base, cx, TOP + .18, 12.5, .6, .1, .45)
                s.disp(bits, cx, TOP + .28, 12.5, .34, .07, .28, ry=20)
            elif kind == "boats":
                for u in (-.24, .02, .28):
                    s.disp(bits, cx + u, TOP + .17, 12.5, .18, .13, .52, ry=8)
                    s.disp("red_concrete", cx + u, TOP + .3, 12.5, .08, .03, .34, ry=8)
            else:
                for _ in range(8):
                    s.disp(bits, cx + rnd.uniform(-.33, .33), TOP + .17, 12.5 + rnd.uniform(-.22, .22),
                           .15, .1, .12, ry=rnd.randrange(90))
        s.text(label, cx, 1.62 if i % 2 == 0 else 1.28, 11.93, .46, "#FFF3DC")
    # sneeze guard
    s.disp("glass", 7.5, 2.55, 12.02, 11.0, .5, .03)
    for k in range(6):
        s.disp("iron_block", 2.0 + k * 2.2, 2.04, 12.02, .06, 1.03, .06)
    s.disp("iron_block", 7.5, 3.05, 12.1, 11.1, .05, .22)
    # till at the end of the counter
    put(13, 1, 12, "polished_diorite")
    s.disp("black_concrete", 13.5, 2.0, 12.5, .6, .14, .42)
    s.disp("black_concrete", 13.5, 2.14, 12.58, .56, .38, .07)
    s.disp("lime_concrete", 13.5, 2.18, 12.625, .46, .28, .012, glow=True)
    for k in range(3):
        s.disp("gold_block", 13.2 + k * .14, 2.0, 12.18, .11, .03 + k * .015, .11)
    s.text("KASA", 13.5, 2.75, 12.3, .75, "#FFD25A")

    # hanging menu board over the counter
    s.disp("black_concrete", 5.0, 3.45, 12.5, 4.6, 1.75, .08)
    s.disp("black_concrete", 10.2, 3.45, 12.5, 4.6, 1.75, .08)
    for x in (3.0, 7.0, 8.2, 12.2):
        s.disp("iron_block", x, 5.2, 12.5, .05, .8, .05)
    left = [("ÇORBALAR", "#FFD25A"), ("Mercimek ..... 60₺", "#FFFFFF"), ("Ezogelin ....... 60₺", "#FFFFFF"),
            ("Tavuk Suyu ... 75₺", "#FFFFFF"), ("Ayran ........... 25₺", "#9FE3FF")]
    right = [("YEMEKLER", "#FFD25A"), ("Kuru Fasulye . 130₺", "#FFFFFF"), ("Pilav .............. 70₺", "#FFFFFF"),
             ("İzmir Köfte ... 180₺", "#FFFFFF"), ("Sütlaç ............ 90₺", "#FF9A9A")]
    for cx, lines in ((10.2, left), (5.0, right)):
        for i, (line, c) in enumerate(lines):
            s.text(line, cx, 4.82 - i * .31, 12.44, .9, c)

    # drinks fridge
    box(15, 15, 1, 3, 11, 12, "red_concrete")
    for yy in (1.15, 2.0, 2.85):
        s.disp("black_concrete", 14.99, yy, 12.0, .02, .72, 1.75)
        for k in range(6):
            m = ("white_concrete", "crimson_hyphae", "lime_stained_glass", "orange_stained_glass")[
                (k + int(yy * 2)) % 4]
            s.disp(m, 14.94, yy + .08, 11.28 + k * .29, .08, .42, .17, glow=True)
            s.disp("blue_concrete", 14.94, yy + .5, 11.28 + k * .29, .08, .06, .09)
    s.text("İÇECEKLER", 14.9, 4.05, 12.0, .85, "#9FE3FF", face="west")

    # ---------------- wall decoration ----------------
    for face, wx in (("east", 1.04), ("west", 15.96)):
        for k, cz in enumerate((3.0, 7.9)):
            s.disp("stripped_oak_log", wx, 2.7, cz, .06, 1.3, 1.9)
            inner = wx + (.04 if face == "east" else -.04)
            s.disp("light_blue_concrete", inner, 2.82, cz, .04, 1.06, 1.66)
            s.disp("lime_terracotta", inner + (.015 if face == "east" else -.015), 2.82, cz, .03, .42, 1.66)
            s.disp("yellow_concrete", inner + (.02 if face == "east" else -.02), 3.5, cz + .4 - .8 * k, .03, .24, .24)
            s.disp("green_terracotta", inner + (.025 if face == "east" else -.025), 3.2, cz - .4 + .7 * k, .03, .4, .5)
    for x in (1, 15):
        put(x, 1, 1, "moss_block")
        late(x, 2, 1, "flowering_azalea")
    s.text("AFİYET OLSUN", 1.06, 4.35, 5.5, 1.2, "#FFD25A", face="east")

    # waiter carrying a tray
    s.person(10.7, 6.9, "north", "white_concrete", apron="black_concrete", hair="brown_concrete")
    s.disp("iron_block", 11.07, 1.95, 6.45, .55, .03, .55)
    s.disp("terracotta", 11.0, 1.98, 6.4, .22, .1, .22)
    s.disp("light_blue_stained_glass", 11.22, 1.98, 6.55, .1, .2, .1)

    # ---------------- kitchen ----------------
    # chefs behind the counter, facing the customers
    s.person(5.2, 13.8, "north", "white_concrete", pants="gray_concrete", apron="white_wool", hat="white_wool")
    s.person(10.4, 13.9, "north", "white_concrete", pants="gray_concrete", apron="red_concrete", hat="white_wool")
    # stove line on the back wall
    row = ["barrel[facing=north]", "furnace[facing=north,lit=true]", "blast_furnace[facing=north,lit=true]",
           "smoker[facing=north,lit=true]", "smoker[facing=north,lit=true]", "furnace[facing=north,lit=true]",
           "polished_andesite", "water_cauldron[level=3]", "water_cauldron[level=3]", "polished_andesite",
           "crafting_table", "barrel[facing=north]"]
    for i, b in enumerate(row):
        late(1 + i, 1, 19, b)
    for cx, soup, w in ((2.5, "orange_concrete", .74), (4.5, "red_terracotta", .66), (5.5, "snow_block", .58),
                        (6.5, "green_terracotta", .7)):
        s.disp("light_gray_concrete", cx, 2.0, 19.5, w, .55, w)
        s.disp(soup, cx, 2.55, 19.5, w - .1, .012, w - .1)
        for u in (-w / 2 - .06, w / 2 + .06):
            s.disp("black_concrete", cx + u, 2.38, 19.5, .12, .06, .22)
    for x in range(2, 8):
        late(x, 4, 19, "iron_trapdoor[facing=north,half=bottom]")
        put(x, 5, 19, "iron_block")
    for x in (8, 9):
        late(x, 2, 19, "tripwire_hook[facing=north]")
    for k in range(7):      # clean plate stack and pans
        s.disp("white_concrete", 7.5, 2.0 + k * .06, 19.5, .5, .04, .5)
    s.disp("black_concrete", 10.5, 2.0, 19.4, .56, .09, .56)
    s.disp("dark_oak_planks", 10.5, 2.03, 18.94, .08, .05, .42)
    for k in range(5):      # hanging pans on a rail
        cx = 8.3 + k * .75
        s.disp("black_concrete" if k % 2 else "orange_terracotta", cx, 3.3, 19.93, .46, .46, .1)
        s.disp("dark_oak_planks", cx, 3.76, 19.93, .07, .34, .07)
    s.disp("iron_block", 9.8, 4.08, 19.92, 4.2, .06, .08)
    # prep island with vegetables
    for x in range(6, 10):
        late(x, 1, 16, "smooth_stone_slab[type=double]")
    s.disp("birch_planks", 6.8, 2.0, 16.5, .9, .06, .6)
    for k in range(4):
        s.disp("red_concrete", 6.55 + k * .17, 2.06, 16.42, .13, .12, .13, ry=20 * k)
        s.disp("lime_concrete", 6.55 + k * .17, 2.06, 16.64, .12, .09, .18, ry=15 * k)
    s.item("minecraft:iron_sword", 7.5, 2.08, 16.5, .5, True, 40)
    for k, it in enumerate(("carrot", "potato", "beetroot", "cooked_chicken", "egg")):
        s.item("minecraft:" + it, 8.05 + k * .36, 2.04, 16.4 + .2 * (k % 2), .42, True, 25 * k)
    # cold room and sacks
    box(15, 15, 1, 3, 17, 19, "iron_block")
    for z in (17, 18):
        late(14, 2, z, "stone_button[face=wall,facing=west]")
    for x, z in ((1, 15), (1, 16), (2, 15)):
        put(x, 1, z, "hay_block[axis=y]")
    late(1, 2, 15, "composter[level=4]")
    late(13, 1, 19, "barrel[facing=up]")
    late(14, 1, 19, "barrel[facing=up]")
    late(13, 2, 19, "cake[bites=0]")
    return s
