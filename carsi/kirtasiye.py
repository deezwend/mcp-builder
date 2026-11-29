# RENKLI KALEM KIRTASIYE: sunny stationery shop with a giant pencil on the roof and crayon pillars.
import random
from common import Shop


def build(dx):
    s = Shop("krt", dx)
    rnd = random.Random(53)
    put, late, box, stair = s.put, s.late, s.box, s.stair
    BRIGHT = ["red_concrete", "blue_concrete", "lime_concrete", "yellow_concrete", "magenta_concrete",
              "orange_concrete", "light_blue_concrete", "purple_concrete", "pink_concrete", "cyan_concrete"]

    # ---------------- floor ----------------
    for x in range(17):
        for z in range(21):
            m = "white_concrete" if (x + z) % 2 else "calcite"
            if x % 4 == 2 and z % 4 == 2:
                m = ("red_terracotta", "yellow_concrete", "light_blue_concrete", "lime_concrete")[(x + z) // 4 % 4]
            put(x, 0, z, m)

    # ---------------- walls, flat roof ----------------
    for y in range(1, 7):
        m = {1: "blue_concrete", 6: "white_concrete"}.get(y, "yellow_concrete")
        box(0, 16, y, y, 0, 0, m)
        box(0, 16, y, y, 20, 20, m)
        box(0, 0, y, y, 0, 20, m)
        box(16, 16, y, y, 0, 20, m)
    box(0, 16, 6, 6, 0, 20, "white_concrete")
    for z in range(1, 21):
        for x in (0, 16):
            put(x, 7, z, ("red_wool", "light_blue_wool", "lime_wool", "orange_wool")[z // 2 % 4])
    for x in range(17):
        put(x, 7, 20, ("red_wool", "light_blue_wool", "lime_wool", "orange_wool")[x // 2 % 4])
    for x in (3, 8, 13):
        for z in (2, 6, 11, 17):
            put(x, 6, z, "sea_lantern")
    for a, b in ((1, 6), (10, 15)):
        box(a, b, 2, 4, 0, 0, "glass_pane", True)
    box(7, 9, 1, 4, 0, 0, "white_concrete")
    s.door(8, 0, "bamboo")
    for x in (7, 9):
        box(x, x, 1, 3, 0, 0, "light_blue_stained_glass_pane", True)
    put(8, 3, 0, "yellow_stained_glass")
    for z0, z1 in ((16, 18),):
        for x in (0, 16):
            box(x, x, 3, 4, z0, z1, "glass_pane", True)

    rainbow = ["mangrove", "acacia", "bamboo", "warped", "prismarine", "purpur"]
    for x in range(1, 16):
        stair(x, 5, -1, rainbow[(x - 1) % 6], "south")

    # ---------------- sign ----------------
    box(1, 15, 6, 8, 0, 0, "blue_concrete")
    s.text("RENKLİ KALEM", 8.5, 7.55, -.07, 4.0, "#FFE14D")
    s.text("KIRTASİYE • FOTOKOPİ", 8.5, 6.42, -.07, 2.2, "#FFFFFF")

    # crayon pillars at the corners
    for x, m in ((0, "red_concrete"), (16, "lime_concrete")):
        box(x, x, 1, 9, 0, 0, m)
        for yy in (2.0, 7.9):
            s.disp("black_concrete", x + .5, yy, .5, 1.06, .22, 1.06)
        for k, w in enumerate((.82, .6, .4, .2)):
            s.disp(m, x + .5, 10.0 + k * .34, .5, w, .34, w)
    for x, m in ((6, "light_blue_concrete"), (10, "orange_concrete")):
        box(x, x, 1, 4, -1, -1, m)
        for k, w in enumerate((.72, .5, .3, .14)):
            s.disp(m, x + .5, 5.0 + k * .24, -.62, w, .24, w * .6)
        s.disp("black_concrete", x + .5, 1.8, -.5, 1.05, .18, 1.05)

    # ---------------- giant pencil lying along the roof edge (tip on the viewer's right) ----------------
    def section(x, mat_mid, mat_edge, shape):
        for dy in (0, 1, 2):
            for z in (0, 1, 2):
                corner = dy != 1 and z != 1
                if shape == "full" or (shape == "plus" and not corner) or (shape == "dot" and dy == 1 and z == 1):
                    put(x, 9 + dy, z, mat_edge if corner else mat_mid)

    for x in (14, 15):
        section(x, "pink_concrete", "pink_terracotta", "full")
    section(13, "iron_block", "light_gray_concrete", "full")
    for x in range(5, 13):
        section(x, "yellow_concrete", "orange_concrete", "full")
    section(4, "stripped_birch_wood[axis=x]", "yellow_concrete", "full")
    section(3, "stripped_birch_wood[axis=x]", "stripped_birch_wood[axis=x]", "plus")
    section(2, "stripped_birch_wood[axis=x]", "", "dot")
    section(1, "black_concrete", "", "dot")
    s.disp("black_concrete", .75, 10.2, 1.5, .5, .6, .6)
    for x in (13.2, 13.8):
        s.disp("gold_block", x, 8.98, 1.5, .16, 3.06, 3.06)
    for x in (4, 12):
        box(x, x, 7, 8, 2, 2, "iron_bars", True)

    # roof extras
    box(4, 6, 7, 7, 9, 11, "iron_block")
    for x in range(4, 7):
        for z in range(9, 12):
            late(x, 8, z, "iron_trapdoor[half=bottom,facing=north]")
    box(10, 12, 7, 7, 15, 16, "light_gray_concrete")

    # ---------------- notebook wall (viewer's left, x=15) ----------------
    for yy in (1.0, 1.95, 2.9):
        s.disp("birch_planks", 15.72, yy, 5.5, .56, .07, 8.6)
        z = 1.35
        while z < 9.7:
            m = rnd.choice(BRIGHT)
            h = rnd.choice((.5, .56, .62))
            w = rnd.choice((.14, .18, .2))
            s.disp(m, 15.68, yy + .07, z, .4, h, w)
            s.disp("white_concrete", 15.475, yy + .07 + h * .55, z, .012, .15, w * .72)
            z += w + .09
    s.text("DEFTER • AJANDA", 15.9, 4.2, 5.5, 1.25, "#2A4FC0", face="west")

    # ---------------- art supplies wall (viewer's right, x=1) ----------------
    for yy in (1.0, 1.95, 2.9):
        s.disp("birch_planks", 1.28, yy, 5.5, .56, .07, 8.6)
    for k in range(20):      # paint jars
        z = 1.45 + k * .42
        m = BRIGHT[k % len(BRIGHT)]
        s.disp(m, 1.3, 1.07, z, .27, .3, .27)
        s.disp("white_concrete", 1.3, 1.37, z, .29, .06, .29)
    for k in range(8):       # brush pots
        z = 1.7 + k * 1.04
        s.disp("terracotta", 1.3, 2.02, z, .3, .28, .3)
        for j, (u, v) in enumerate(((-.07, -.07), (.07, -.02), (-.02, .08), (.05, .07))):
            h = .3 + .06 * j
            s.disp("stripped_jungle_wood", 1.3 + u, 2.3, z + v, .035, h, .035)
            s.disp(BRIGHT[(k + j) % 10], 1.3 + u, 2.3 + h, z + v, .075, .12, .055)
    for k in range(16):      # rolls of coloured paper
        z = 1.55 + (k // 2) * 1.05 + .36 * (k % 2)
        s.disp(BRIGHT[(k * 3) % 10], 1.32, 2.97, z, .5, .26, .26)
        s.disp("white_concrete", 1.58, 3.04, z, .012, .12, .12)
    s.text("SANAT MALZEMELERİ", 1.1, 4.2, 5.5, 1.25, "#C2185B", face="east")

    # ---------------- gondolas ----------------
    def gondola(gx, gz):
        for x in range(gx, gx + 3):
            late(x, 1, gz, "birch_slab[type=double]")
        s.disp("white_concrete", gx + 1.5, 2.0, gz + .5, 3.06, .04, 1.06)

    TOP = 2.04

    def pencup(cx, cz, cup):
        s.disp(cup, cx, TOP, cz, .3, .3, .3)
        s.disp("white_concrete", cx, TOP + .12, cz, .31, .06, .31)
        for j, (u, v) in enumerate(((-.08, -.07), (.08, -.06), (0, .01), (-.07, .08), (.08, .08))):
            h = .24 + .05 * ((j * 3) % 5)
            c = BRIGHT[(j * 2 + int(cx * 3)) % 10]
            s.disp(c, cx + u, TOP + .3, cz + v, .045, h, .045)
            s.disp("black_concrete", cx + u, TOP + .3 + h, cz + v, .022, .045, .022)

    gondola(3, 4)             # pens and pencils
    for k in range(6):
        pencup(3.3 + k * .48, 4.3 + .4 * (k % 2), BRIGHT[(k * 3 + 1) % 10])
    s.text("KALEMLER", 4.5, 3.05, 4.5, .8, "#C2185B")

    gondola(11, 4)            # calculators and rulers
    for k in range(4):
        cx = 11.35 + k * .52
        s.disp("black_concrete" if k % 2 else "blue_concrete", cx, TOP, 4.3, .36, .06, .52, ry=-8 + 5 * k)
        s.disp("lime_terracotta", cx, TOP + .06, 4.42, .27, .012, .13, ry=-8 + 5 * k)
        for a in range(3):
            for b in range(3):
                s.disp("white_concrete" if a else "orange_concrete", cx - .09 + a * .09, TOP + .06,
                       4.13 + b * .07, .055, .018, .045)
    for k in range(4):
        z = 4.68 + k * .08
        s.disp(("yellow_stained_glass", "orange_concrete", "stripped_birch_log", "light_blue_stained_glass")[k],
               12.5, TOP + k * .004, z, 2.3, .025, .065)
    for k in range(18):
        s.disp("black_concrete", 11.5 + k * .12, TOP + .03, 4.68, .012, .006, .035)
    s.text("OKUL GEREÇLERİ", 12.5, 3.05, 4.5, .8, "#2A4FC0")

    gondola(3, 7)             # crayon boxes, glue, erasers, scissors
    for k in range(3):
        cx = 3.35 + k * .55
        s.disp("yellow_concrete", cx, TOP, 7.28, .46, .18, .3)
        for j in range(6):
            s.disp(BRIGHT[j], cx - .175 + j * .07, TOP + .18, 7.28, .05, .13, .05)
    for k in range(5):
        cx = 5.05 + k * .2
        s.disp("white_concrete", cx, TOP, 7.25, .12, .32, .12)
        s.disp("red_concrete", cx, TOP + .32, 7.25, .13, .08, .13)
    for k in range(12):
        s.disp(("pink_concrete", "white_concrete", "light_blue_concrete")[k % 3], 3.25 + (k % 6) * .2, TOP,
               7.66 + .17 * (k // 6), .14, .09, .1, ry=(k * 23) % 40)
    for k in range(3):
        s.item("minecraft:shears", 4.75 + k * .4, TOP + .02, 7.72, .38, True, 40 * k)

    gondola(11, 7)            # pencil cases and lunch boxes
    for k in range(8):
        cx = 11.4 + (k % 4) * .72
        cz = 7.28 + .44 * (k // 4)
        m = BRIGHT[(k * 3) % 10]
        s.disp(m, cx, TOP, cz, .52, .17, .24, ry=(k * 17) % 30 - 15)
        s.disp("light_gray_concrete", cx, TOP + .17, cz, .44, .015, .035, ry=(k * 17) % 30 - 15)
    s.text("HOŞ GELDİNİZ", 8.5, 4.55, 9.0, 1.4, "#2A4FC0")

    # ---------------- counter and shopkeeper ----------------
    for x in range(5, 12):
        put(x, 1, 11, "stripped_birch_log[axis=x]")
    s.disp("light_blue_concrete", 8.5, 1.45, 10.985, 7.0, .2, .03)
    s.disp("smooth_quartz", 8.5, 2.0, 11.45, 7.15, .06, 1.12)
    T = 2.06
    s.disp("black_concrete", 7.0, T, 11.55, .6, .1, .42)
    s.disp("black_concrete", 7.0, T + .1, 11.42, .08, .22, .08)
    s.disp("black_concrete", 7.0, T + .28, 11.42, .64, .42, .07)
    s.disp("light_blue_concrete", 7.0, T + .31, 11.465, .56, .35, .012, glow=True)
    for k in range(3):     # jars of novelty erasers
        cx = 9.1 + k * .45
        for j in range(5):
            s.disp(BRIGHT[(k * 4 + j) % 10], cx - .06 + .06 * (j % 3), T + .02 + .055 * j, 11.3 + .05 * (j % 2),
                   .13, .06, .13, ry=18 * j)
        s.disp("glass", cx, T, 11.32, .32, .38, .32)
        s.disp("red_concrete", cx, T + .38, 11.32, .26, .05, .26)
    pencil_x = 5.5
    for j in range(7):     # souvenir giant pencils in a stand
        s.disp(BRIGHT[j], pencil_x + j * .1, T, 11.3, .06, .62 + .05 * (j % 3), .06)
        s.disp("stripped_birch_log", pencil_x + j * .1, T + .62 + .05 * (j % 3), 11.3, .045, .07, .045)
    s.disp("birch_planks", pencil_x + .3, T, 11.3, .8, .16, .18)
    s.item("minecraft:paper", 10.9, T + .02, 11.5, .45, True, 15)
    s.person(8.0, 12.8, "north", "light_blue_wool", pants="blue_concrete", apron="yellow_concrete",
             hair="brown_concrete", glasses=True)

    # ---------------- backpack wall ----------------
    box(1, 11, 1, 5, 14, 14, "white_concrete")
    box(1, 11, 5, 5, 14, 14, "light_blue_concrete")

    def backpack(cx, y, main, pocket):
        s.disp(main, cx, y, 13.78, .72, .82, .4)
        s.disp(main, cx, y + .82, 13.8, .56, .12, .34)
        s.disp(pocket, cx, y + .08, 13.54, .52, .36, .1)
        s.disp("black_concrete", cx, y + .38, 13.485, .44, .03, .012)
        s.disp("black_concrete", cx, y + .74, 13.574, .56, .03, .012)
        s.disp("light_gray_concrete", cx, y + .94, 13.82, .2, .12, .07)
        for u in (-.25, .25):
            s.disp("black_concrete", cx + u, y + .45, 13.565, .09, .35, .03)

    for k in range(7):
        cx = 1.75 + k * 1.55
        backpack(cx, 1.15, BRIGHT[(k * 3) % 10], BRIGHT[(k * 3 + 4) % 10])
        backpack(cx, 2.55, BRIGHT[(k * 3 + 6) % 10], "gray_concrete")
    s.text("OKUL ÇANTALARI", 6.5, 4.2, 13.93, 1.4, "#C2185B")
    s.text("FOTOKOPİ ODASI →", 13.5, 4.2, 13.95, .85, "#2A4FC0")
    box(12, 15, 5, 5, 14, 14, "light_blue_concrete")
    box(15, 15, 1, 4, 14, 14, "white_concrete")
    box(12, 12, 1, 4, 14, 14, "white_concrete")

    # ---------------- copy room ----------------
    def copier(cx):
        s.disp("white_concrete", cx, 1.0, 19.3, 1.25, 1.05, .95)
        for yy in (1.12, 1.46, 1.8):
            s.disp("light_gray_concrete", cx, yy, 18.81, 1.05, .24, .03)
            s.disp("gray_concrete", cx, yy + .15, 18.79, .4, .045, .012)
        s.disp("gray_concrete", cx, 2.05, 19.32, 1.28, .26, .9)
        s.disp("white_concrete", cx - .12, 2.31, 19.38, .98, .12, .74)
        s.disp("black_concrete", cx + .32, 2.31, 18.97, .52, .09, .25)
        s.disp("light_blue_concrete", cx + .32, 2.4, 18.97, .3, .012, .17, glow=True)
        s.disp("lime_concrete", cx + .53, 2.4, 18.97, .07, .02, .07, glow=True)
        s.disp("snow_block", cx - .84, 1.6, 19.3, .4, .03, .56)

    copier(3.3)
    copier(5.9)
    s.text("FOTOKOPİ 2₺ • RENKLİ 8₺", 4.6, 3.25, 19.93, 1.1, "#C2185B")
    # reams of paper
    for x in (1, 2):
        put(x, 1, 15, "barrel[facing=up]")
    for k in range(10):
        cx, yy = 1.45 + (k % 3) * .55, 2.0 + (k // 3) * .2
        s.disp("snow_block", cx, yy, 15.5, .48, .19, .66)
        s.disp("blue_concrete", cx, yy + .003, 15.5, .49, .186, .24)
    # gift wrap rack on the side wall
    for k, yy in enumerate((1.5, 2.1, 2.7, 3.3)):
        m = ("red_concrete", "lime_concrete", "magenta_concrete", "cyan_concrete")[k]
        s.disp(m, 1.25, yy, 17.6, .34, .34, 2.1)
        for j in range(4):
            s.disp("gold_block", 1.25, yy - .006, 16.8 + j * .52, .355, .355, .08)
    for z in (16.45, 18.75):
        s.disp("iron_block", 1.12, 1.0, z, .08, 2.8, .08)
    # school corner: blackboard and desks
    s.disp("spruce_planks", 11.5, 1.75, 19.94, 4.3, 2.25, .08)
    s.disp("green_terracotta", 11.5, 1.87, 19.9, 4.05, 2.01, .04)
    s.text("A B C Ç D E F", 11.5, 3.3, 19.86, 1.5, "#FFFFFF")
    s.text("2 x 2 = 4", 12.2, 2.65, 19.86, 1.4, "#FFF59D")
    s.text("İYİ DERSLER :)", 11.0, 2.05, 19.86, 1.2, "#B3E5FC")
    s.disp("spruce_planks", 11.5, 1.7, 19.76, 4.3, .06, .3)
    for k in range(4):
        s.disp(("white_concrete", "yellow_concrete", "pink_concrete", "light_blue_concrete")[k],
               10.2 + k * .22, 1.76, 19.76, .15, .04, .04)
    for x in (10, 12):
        late(x, 1, 17, "birch_slab[type=top]")
        stair(x, 1, 16, "birch", "north")
        s.item("minecraft:paper", x + .35, 2.02, 17.5, .42, True, 8)
        s.disp("yellow_concrete", x + .72, 2.0, 17.5, .04, .035, .42, ry=25)
    s.disp("red_concrete", 10.75, 2.0, 17.35, .17, .17, .17)
    s.disp("dark_oak_planks", 10.75, 2.17, 17.35, .025, .07, .025)
    # easel with a painting
    for u in (-.55, .55):
        s.disp("stripped_oak_log", 14.4 + u * .8, 1.0, 16.0, .08, 2.3, .08)
    s.disp("stripped_oak_log", 14.4, 1.0, 16.45, .08, 2.1, .08)
    s.disp("stripped_oak_log", 14.4, 1.75, 15.92, 1.2, .08, .16)
    s.disp("white_concrete", 14.4, 1.83, 15.94, 1.1, 1.25, .05)
    s.disp("light_blue_concrete", 14.4, 2.35, 15.905, .98, .66, .012)
    s.disp("lime_concrete", 14.4, 1.92, 15.905, .98, .43, .012)
    s.disp("yellow_concrete", 14.65, 2.68, 15.89, .22, .22, .012)
    s.disp("red_concrete", 14.18, 2.28, 15.89, .3, .2, .012)
    s.disp("white_concrete", 14.18, 2.1, 15.888, .24, .2, .012)

    # ---------------- outside: ball bin and card stand ----------------
    late(2, 1, -3, "composter[level=0]")
    for k, (u, v) in enumerate(((.3, .3), (.7, .35), (.35, .72), (.68, .7), (.5, .5))):
        s.disp(BRIGHT[k], 2 + u, 1.9 + (.18 if k == 4 else 0), -3 + v, .34, .34, .34, ry=20 * k)
    s.disp("iron_block", 14.5, 1.0, -2.5, .1, 2.0, .1)
    s.disp("black_concrete", 14.5, 1.0, -2.5, .6, .08, .6)
    for k, yy in enumerate((1.45, 1.95, 2.45)):
        for j, (u, v, w, d) in enumerate(((0, -.28, .4, .03), (0, .28, .4, .03), (-.28, 0, .03, .4),
                                          (.28, 0, .03, .4))):
            s.disp(BRIGHT[(k * 4 + j) % 10], 14.5 + u, yy, -2.5 + v, w, .34, d)
    return s
