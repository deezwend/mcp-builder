# SIFA ECZANESI: white and red pharmacy with a green roof cross, medicine wall and a lab in the back.
import random
from common import Shop


def build(dx):
    s = Shop("ecz", dx)
    rnd = random.Random(11)
    put, late, box, stair = s.put, s.late, s.box, s.stair

    # ---------------- floor, walls, roof ----------------
    for x in range(17):
        for z in range(21):
            put(x, 0, z, "smooth_quartz" if (x // 2 + z // 2) % 2 else "calcite")
    box(8, 8, 0, 0, 1, 8, "red_concrete")
    box(6, 10, 0, 0, 5, 5, "red_concrete")
    for y in range(1, 7):
        m = {1: "polished_andesite", 5: "red_concrete"}.get(y, "white_concrete")
        box(0, 16, y, y, 0, 0, m)
        box(0, 16, y, y, 20, 20, m)
        box(0, 0, y, y, 0, 20, m)
        box(16, 16, y, y, 0, 20, m)
    box(0, 16, 6, 6, 0, 20, "white_concrete")
    for x, z in ((0, 0), (16, 0), (0, 20), (16, 20), (0, 14), (16, 14), (0, 7), (16, 7)):
        box(x, x, 1, 6, z, z, "quartz_pillar[axis=y]")
    for z in range(21):
        for x in (0, 16):
            late(x, 7, z, "diorite_wall")
    for x in range(17):
        late(x, 7, 20, "diorite_wall")

    # front: shop windows and the glass door
    for a, b in ((1, 6), (10, 15)):
        box(a, b, 2, 4, 0, 0, "glass_pane", True)
        box(a, b, 1, 1, 0, 0, "smooth_quartz")
    box(7, 9, 1, 4, 0, 0, "quartz_bricks")
    s.door(8, 0, "birch")
    for x in (7, 9):
        box(x, x, 1, 3, 0, 0, "white_stained_glass_pane", True)
    put(8, 3, 0, "light_blue_stained_glass")
    for z0, z1 in ((2, 5), (9, 12), (16, 18)):
        for x in (0, 16):
            box(x, x, 3, 4, z0, z1, "glass_pane", True)
    box(3, 6, 3, 4, 20, 20, "glass_pane", True)

    # green awning
    for x in range(17):
        stair(x, 5, -1, "red_nether_brick" if x % 2 else "quartz", "south")

    # ---------------- sign board with the two red E panels ----------------
    box(0, 16, 7, 11, 0, 0, "white_concrete")
    box(0, 16, 12, 12, 0, 0, "red_concrete")
    box(4, 12, 7, 7, 0, 0, "red_concrete")
    for x0 in (1, 13):          # the E spine sits on the viewer's left = higher x
        for y in range(7, 12):
            put(x0 + 2, y, 0, "red_concrete")
        for y in (7, 9, 11):
            box(x0, x0 + 2, y, y, 0, 0, "red_concrete")
    s.text("ŞİFA ECZANESİ", 8.5, 9.4, -0.06, 3.4, "#C8102E")
    s.text("Reçeteli ilaç • Dermokozmetik", 8.5, 8.25, -0.06, 1.65, "#1F6F43")

    # green cross on the roof, lit: 7x7 with 3 wide arms
    for x in range(5, 12):
        for y in range(13, 20):
            arm_v, arm_h = 7 <= x <= 9, 15 <= y <= 17
            if arm_v or arm_h:
                put(x, y, 0, "verdant_froglight[axis=y]" if (x == 8 and 14 <= y <= 18) or (y == 16 and 6 <= x <= 10)
                    else "lime_concrete")
    s.text("NÖBETÇİ ECZANE", 8.5, 4.15, -1.07, 1.0, "#FFE14D", bg=-16777216)
    for x in (2, 14):
        put(x, 13, 0, "red_concrete")
        late(x, 14, 0, "lantern[hanging=false]")

    # roof equipment
    box(3, 5, 7, 7, 8, 10, "iron_block")
    for x in range(3, 6):
        for z in range(8, 11):
            late(x, 8, z, "iron_trapdoor[half=bottom,facing=north]")
    box(11, 13, 7, 7, 13, 14, "light_gray_concrete")
    late(13, 8, 13, "lightning_rod[facing=up]")

    # ceiling lights
    for x in (3, 8, 13):
        for z in (2, 6, 11, 17):
            put(x, 6, z, "sea_lantern")

    # ---------------- window displays ----------------
    for a in (2, 11):
        for k in range(4):
            x = a + k + 0.5
            s.disp("quartz_block", x, 1.0 + 1.0, 0.5 + 0.0, 0.8, 0.02, 0.2)
        for k in range(8):
            x = a + 0.3 + k * 0.5
            m = rnd.choice(("white_concrete", "light_blue_concrete", "lime_concrete", "pink_concrete"))
            s.disp(m, x, 1.0, 1.45, .22, .34 + .12 * (k % 3), .22)
            s.disp("white_concrete", x, 1.34 + .12 * (k % 3), 1.45, .1, .09, .1)

    # ---------------- medicine boxes helper ----------------
    BOXC = ["white_concrete", "red_concrete", "light_blue_concrete", "lime_concrete", "yellow_concrete",
            "orange_concrete", "pink_concrete", "blue_concrete", "cyan_concrete", "white_concrete"]

    def carton(cx, y, cz, face, w):
        m = rnd.choice(BOXC)
        h = rnd.uniform(.3, .55)
        s.rel(m, cx, y, cz, face, 0, 0, 0, w, h, .22)
        band = "red_concrete" if m in ("white_concrete", "yellow_concrete") else "white_concrete"
        s.rel(band, cx, y, cz, face, 0, .115, h * .55, w * .85, .07, .012)

    # ---------------- medicine wall behind the counter ----------------
    box(1, 15, 1, 5, 14, 14, "white_concrete")
    s.door(13, 14, "birch")
    for yy in (1.05, 1.95, 2.85, 3.75):
        s.disp("smooth_quartz", 6.5, yy, 13.74, 10.9, .07, .52)
        x = 1.35
        while x < 11.6:
            w = rnd.uniform(.4, .62)
            carton(x + w / 2, yy + .07, 13.72, "north", w - .07)
            x += w + .22
    for x in (1.02, 4.7, 8.35, 11.98):
        s.disp("light_gray_concrete", x, 1.0, 13.74, .07, 3.5, .55)
    s.text("İLAÇ BANKOSU", 6.5, 4.55, 13.94, 1.3, "#C8102E")
    s.text("LABORATUVAR", 13.5, 3.25, 13.94, 0.8, "#1F6F43")

    # ---------------- counter ----------------
    for x in range(2, 12):
        put(x, 1, 10, "quartz_bricks")
    s.disp("red_concrete", 7.0, 1.55, 9.985, 10.0, .14, .03)
    s.disp("smooth_quartz", 7.0, 2.0, 10.45, 10.15, .06, 1.12)
    TOP = 2.06
    for cx in (4.0, 9.5):          # cash registers, screen faces the pharmacist
        s.disp("black_concrete", cx, TOP, 10.55, .6, .1, .42)
        s.disp("gray_concrete", cx, TOP + .1, 10.4, .08, .22, .08)
        s.disp("black_concrete", cx, TOP + .28, 10.4, .66, .44, .07)
        s.disp("light_blue_concrete", cx, TOP + .31, 10.45, .58, .37, .012, glow=True)
        s.disp("lime_concrete", cx, TOP + .45, 10.33, .3, .1, .02, glow=True)
    for k, cx in enumerate((2.7, 3.05, 6.1)):    # pharmacy paper bags
        s.disp("white_concrete", cx, TOP, 10.3 + .1 * (k % 2), .28, .42, .18)
        s.disp("lime_concrete", cx, TOP + .18, 10.2 + .1 * (k % 2), .07, .18, .012)
        s.disp("lime_concrete", cx, TOP + .235, 10.2 + .1 * (k % 2), .18, .07, .012)
    for k in range(4):                           # lozenge jars
        cx = 7.2 + k * .38
        s.disp(("red_concrete", "orange_concrete", "lime_concrete", "magenta_concrete")[k], cx, TOP + .03, 10.25,
               .18, .2, .18)
        s.disp("glass", cx, TOP, 10.25, .25, .34, .25)
        s.disp("birch_planks", cx, TOP + .34, 10.25, .2, .05, .2)
    s.item("minecraft:paper", 5.2, TOP + .02, 10.3, .42, True, 20)
    s.item("minecraft:paper", 5.35, TOP + .035, 10.45, .42, True, -15)
    s.item("minecraft:writable_book", 10.7, TOP + .02, 10.35, .45, True, 10)

    # pharmacist and assistant (face the customers, north)
    s.person(4.5, 11.8, "north", "white_concrete", pants="gray_concrete", hair="brown_concrete", glasses=True)
    s.person(9.0, 11.9, "north", "white_concrete", pants="blue_terracotta", apron="lime_terracotta")
    for x in (3, 8):
        stair(x, 1, 12, "birch", "south")

    # ---------------- cosmetics wall (viewer's left, x=15) ----------------
    for yy in (1.0, 1.9, 2.8):
        s.disp("birch_planks", 15.72, yy, 5.0, .56, .07, 7.9)
        z = 1.3
        while z < 8.8:
            kind = rnd.randrange(3)
            m = rnd.choice(("pink_concrete", "white_concrete", "light_blue_concrete", "purple_concrete",
                            "yellow_concrete", "lime_concrete"))
            if kind == 0:     # pump bottle
                s.disp(m, 15.65, yy + .07, z, .2, .38, .2)
                s.disp("iron_block", 15.65, yy + .45, z, .07, .1, .07)
                s.disp("iron_block", 15.57, yy + .53, z, .18, .04, .07)
            elif kind == 1:   # cream jar
                s.disp(m, 15.65, yy + .07, z, .3, .17, .3)
                s.disp("gold_block", 15.65, yy + .24, z, .31, .06, .31)
            else:             # tall tube
                s.disp(m, 15.65, yy + .07, z, .14, .46, .24)
                s.disp("white_concrete", 15.65, yy + .53, z, .1, .07, .1)
            z += .6
    s.text("DERMOKOZMETİK", 15.9, 4.0, 5.0, 1.1, "#B0306A", face="west")

    # ---------------- two display gondolas ----------------
    for gx in (3, 11):
        for x in range(gx, gx + 3):
            late(x, 1, 4, "birch_slab[type=double]")
        for k in range(8):
            carton(gx + .25 + k * .36, 2.0, 3.65, "north", .26)
            carton(gx + .25 + k * .36, 2.0, 4.35, "south", .26)
        s.disp("smooth_quartz", gx + 1.5, 2.62, 4.0, 3.0, .05, .5)
        for k in range(7):
            cx = gx + .35 + k * .38
            s.disp(rnd.choice(BOXC), cx, 2.67, 4.0, .2, .28, .2)
            s.disp("white_concrete", cx, 2.95, 4.0, .09, .06, .09)
        for x in (gx + .06, gx + 2.94):
            s.disp("iron_block", x, 2.0, 4.0, .05, .67, .05)
    s.text("VİTAMİN", 4.5, 3.15, 3.7, 0.65, "#E86A08")
    s.text("BEBEK BAKIM", 12.5, 3.15, 3.7, 0.65, "#2A8FC4")

    # ---------------- waiting bench, water dispenser, scale, tensiometer ----------------
    for z in (2, 3, 4, 5):
        stair(1, 1, z, "quartz", "west")
    late(1, 1, 1, "potted_bamboo")
    late(1, 1, 6, "end_stone_brick_slab[type=top]")
    s.item("minecraft:filled_map", 1.5, 2.02, 6.5, .55, True, 12)
    # water dispenser
    s.disp("white_concrete", 1.35, 1.0, 7.6, .5, 1.15, .5)
    s.disp("light_blue_stained_glass", 1.35, 2.15, 7.6, .4, .55, .4)
    s.disp("blue_concrete", 1.62, 1.8, 7.48, .06, .1, .08)
    s.disp("red_concrete", 1.62, 1.8, 7.72, .06, .1, .08)
    s.disp("gray_concrete", 1.64, 1.52, 7.6, .14, .04, .3)
    # height and weight scale
    s.disp("iron_block", 14.2, 1.0, 12.4, .75, .1, .75)
    s.disp("black_concrete", 14.2, 1.1, 12.4, .5, .02, .5)
    s.disp("light_gray_concrete", 14.2, 1.0, 12.82, .1, 2.2, .1)
    s.disp("white_concrete", 14.2, 2.15, 12.75, .5, .32, .12)
    s.disp("lime_concrete", 14.2, 2.23, 12.68, .36, .16, .012, glow=True)
    s.disp("light_gray_concrete", 14.2, 3.12, 12.62, .4, .07, .4)
    # blood pressure table
    late(1, 1, 8, "birch_fence")
    late(1, 2, 8, "birch_pressure_plate")
    s.disp("white_concrete", 1.42, 2.07, 8.4, .34, .14, .26)
    s.disp("lime_concrete", 1.42, 2.21, 8.4, .22, .012, .14, glow=True)
    s.disp("blue_wool", 1.7, 2.07, 8.62, .22, .1, .34)
    stair(2, 1, 8, "birch", "east")
    s.text("TANSİYON ÖLÇÜLÜR", 1.06, 3.35, 8.5, 0.75, "#1F6F43", face="east")
    s.text("SAĞLIKLI GÜNLER DİLERİZ", 1.06, 4.15, 4.0, 0.85, "#C8102E", face="east")
    # wall clock
    s.disp("black_concrete", 15.96, 3.85, 11.0, .06, .85, .85)
    s.disp("white_concrete", 15.93, 3.92, 11.0, .04, .71, .71, glow=True)
    s.disp("black_concrete", 15.9, 4.27, 11.0, .02, .28, .045)
    s.disp("black_concrete", 15.9, 4.25, 11.1, .02, .045, .22)

    # ---------------- lab in the back ----------------
    for x in range(1, 16):
        for z in range(15, 20):
            put(x, 0, z, "white_concrete" if (x + z) % 2 else "light_gray_concrete")
    for x in range(1, 12):
        if x in (3, 8):
            late(x, 1, 19, "water_cauldron[level=3]")
            late(x, 2, 19, "tripwire_hook[facing=north]")
        else:
            late(x, 1, 19, "barrel[facing=north]")
    for x in (1, 2, 5, 10):
        late(x, 2, 19, "brewing_stand")
    for x in (4, 6, 7, 9, 11):
        late(x, 2, 19, rnd.choice(("flower_pot", "potted_red_tulip", "candle[candles=3]")))
    box(1, 11, 4, 4, 19, 19, "birch_slab[type=top]", True)
    for k in range(26):
        cx = 1.3 + k * .41
        m = rnd.choice(("brown_stained_glass", "green_stained_glass", "orange_stained_glass", "white_concrete"))
        s.disp(m, cx, 5.0, 19.5, .22, .34, .22)
        s.disp("black_concrete", cx, 5.34, 19.5, .12, .07, .12)
    # work table with mortar, scale and bottles
    for x in range(4, 8):
        late(x, 1, 17, "smooth_quartz_slab[type=top]")
    s.disp("polished_diorite", 4.5, 2.0, 17.5, .42, .24, .42)
    s.disp("white_concrete", 4.5, 2.24, 17.5, .28, .015, .28)
    s.disp("smooth_stone", 4.62, 2.2, 17.45, .1, .38, .1, ry=25)
    s.disp("iron_block", 5.6, 2.0, 17.5, .55, .1, .4)
    s.disp("black_concrete", 5.6, 2.1, 17.38, .26, .02, .12)
    s.disp("white_concrete", 5.6, 2.1, 17.62, .3, .03, .24)
    for k in range(5):
        s.item("minecraft:%s" % ("potion", "glass_bottle", "honey_bottle", "potion", "glass_bottle")[k],
               6.4 + k * .3, 2.2, 17.5, .38, False, 0)
    # medicine fridge
    box(15, 15, 1, 3, 18, 19, "iron_block")
    for yy in (1.2, 2.05, 2.9):
        s.disp("black_concrete", 14.98, yy, 19.0, .02, .72, 1.7)
        for k in range(5):
            s.disp(rnd.choice(("white_concrete", "light_blue_concrete", "red_concrete")),
                   14.93, yy + .12, 18.35 + k * .33, .08, .3, .2, glow=True)
    s.disp("light_gray_concrete", 14.88, 1.3, 18.18, .06, 2.2, .06)
    s.text("AŞI DOLABI +4°C", 14.85, 4.15, 19.0, 0.7, "#2A8FC4", face="west")
    late(15, 1, 15, "composter[level=3]")
    return s
