# SATIR ARASI KITABEVI: dark green bookshop with bay windows, a front gable, open timber roof inside,
# book walls, display tables and a fireside reading corner.
import random
from common import Shop


def build(dx):
    s = Shop("ktp", dx)
    rnd = random.Random(37)
    put, late, box, stair = s.put, s.late, s.box, s.stair
    COVERS = ["red_concrete", "blue_concrete", "green_concrete", "brown_concrete", "yellow_terracotta",
              "cyan_terracotta", "purple_concrete", "black_concrete", "orange_concrete", "red_terracotta"]

    # ---------------- floor ----------------
    for x in range(17):
        for z in range(21):
            put(x, 0, z, "dark_oak_planks" if x % 2 else "spruce_planks")

    # ---------------- walls ----------------
    for y in range(1, 7):
        m = "polished_blackstone_bricks" if y == 1 else "dark_prismarine"
        box(0, 16, y, y, 0, 0, m)
        box(0, 16, y, y, 20, 20, m)
        if y < 6:
            box(0, 0, y, y, 0, 20, m)
            box(16, 16, y, y, 0, 20, m)
    for x, z in ((0, 0), (16, 0), (0, 20), (16, 20), (0, 7), (16, 7), (0, 14), (16, 14)):
        box(x, x, 1, 5, z, z, "stripped_dark_oak_log[axis=y]")
    box(0, 16, 5, 5, 0, 0, "stripped_dark_oak_log[axis=x]")

    # gable walls
    for z in (0, 20):
        for i in range(1, 9):
            for y in range(6, 6 + i):
                put(i, y, z, "spruce_planks")
                put(16 - i, y, z, "spruce_planks")
        box(8, 8, 6, 13, z, z, "spruce_planks")

    # ---------------- gable roof (ridge runs north-south) ----------------
    for z in range(-1, 22):
        stair(-1, 5, z, "deepslate_tile", "east")
        stair(17, 5, z, "deepslate_tile", "west")
        for i in range(8):
            stair(i, 6 + i, z, "deepslate_tile", "east")
            stair(16 - i, 6 + i, z, "deepslate_tile", "west")
        put(8, 14, z, "deepslate_tiles")
        late(8, 15, z, "deepslate_tile_slab[type=bottom]")
    for z in (4, 9, 14):
        box(1, 15, 6, 6, z, z, "stripped_spruce_log[axis=x]")
        for x in (5, 11):
            late(x, 5, z, "lantern[hanging=true]")
    box(8, 8, 9, 13, 11, 11, "iron_chain[axis=y]", True)
    late(8, 8, 11, "lantern[hanging=true]")
    for z in (2, 7, 12, 17):          # hidden glow in the roof slopes
        for x in (3, 13):
            put(x, 8, z, "ochre_froglight[axis=y]")

    # ---------------- front: bay windows, arched door ----------------
    for a in (2, 11):
        for x in range(a, a + 4):
            put(x, 1, -1, "dark_oak_planks")
            for y in (2, 3):
                s.clear(x, y, 0)
                late(x, y, -1, "glass_pane")
        for x in (a - 1, a + 4):
            box(x, x, 1, 3, -1, -1, "stripped_dark_oak_log[axis=y]")
        for x in range(a - 1, a + 5):
            late(x, 4, -1, "dark_oak_slab[type=bottom]")
        put(a + 1, 4, 0, "ochre_froglight[axis=y]")
        put(a + 2, 4, 0, "ochre_froglight[axis=y]")
        # window display: standing books and a short stack
        for k in range(7):
            cx = a + .35 + k * .55
            m = rnd.choice(COVERS)
            h = rnd.uniform(.5, .75)
            s.disp(m, cx, 2.0, .05 if k % 2 else .45, .4, h, .1)
            s.disp("gold_block", cx, 2.0 + h * .65, (.05 if k % 2 else .45) - .056, .28, .045, .012)
        for k in range(4):
            s.disp(rnd.choice(COVERS), a + 2.0, 2.0 + k * .1, -.18, .5, .09, .36, ry=rnd.randrange(-20, 20))
    box(7, 9, 1, 4, 0, 0, "dark_oak_planks")
    s.door(8, 0, "dark_oak")
    for x in (7, 9):
        box(x, x, 1, 3, 0, 0, "brown_stained_glass_pane", True)
    put(8, 3, 0, "orange_stained_glass")
    for x in (6, 10):
        late(x, 3, -1, "lantern[hanging=true]")
        late(x, 4, -1, "dark_oak_slab[type=bottom]")

    # ---------------- gable sign and the giant open book ----------------
    box(4, 12, 7, 8, 0, 0, "black_concrete")
    s.text("SATIR ARASI", 8.5, 7.9, -.07, 3.0, "#F3D58A")
    s.text("KİTABEVİ • SAHAF", 8.5, 7.1, -.07, 1.75, "#FFF6E0")
    s.disp("red_terracotta", 8.5, 9.35, -.08, 4.7, .2, .16)
    for side in (-1, 1):
        s.disp("red_terracotta", 8.5 + side * 2.3, 9.35, -.08, .16, 1.95, .16)
        s.disp("smooth_quartz", 8.5 + side * 1.13, 9.55, -.1, 2.12, 1.65, .18)
        for k in range(6):
            w = 1.7 if k % 3 else 1.3
            s.disp("gray_concrete", 8.5 + side * 1.13, 9.78 + k * .21, -.2, w, .05, .012)
    s.disp("brown_concrete", 8.5, 9.4, -.2, .14, 1.82, .06)
    s.disp("red_concrete", 8.72, 9.05, -.21, .14, .75, .05)
    put(8, 12, 0, "orange_stained_glass")

    # ---------------- book walls ----------------
    def shelf_block(face):
        if rnd.random() < .6:
            return "bookshelf"
        slots = ",".join("slot_%d_occupied=%s" % (i, "true" if rnd.random() < .75 else "false") for i in range(6))
        return "chiseled_bookshelf[facing=%s,%s]" % (face, slots)

    for z in range(1, 20):
        for y in range(1, 5):
            put(1, y, z, shelf_block("east"))
            put(15, y, z, shelf_block("west"))
        late(1, 5, z, "dark_oak_slab[type=bottom]")
        late(15, 5, z, "dark_oak_slab[type=bottom]")
    for x in range(2, 6):
        for y in range(1, 5):
            put(x, y, 19, shelf_block("north"))
    for x in range(11, 15):
        for y in range(1, 5):
            put(x, y, 19, shelf_block("north"))
    # rolling ladders
    for y in range(1, 5):
        late(2, y, 12, "ladder[facing=east]")
        late(14, y, 6, "ladder[facing=west]")
    for x, z in ((2.2, 12.5), (14.8, 6.5)):
        s.disp("iron_block", x, 4.92, z, .09, .07, 5.0)

    # ---------------- carpet runner ----------------
    for z in range(1, 10):
        late(8, 1, z, "red_carpet")

    # ---------------- display tables with stacked books ----------------
    def stack(cx, y, cz, n):
        for k in range(n):
            a = rnd.randrange(-25, 25)
            m = rnd.choice(COVERS)
            s.disp(m, cx, y + k * .105, cz, .4, .1, .52, ry=a)
            s.disp("bone_block", cx + .014, y + k * .105 + .017, cz, .395, .066, .485, ry=a)

    for tx, tz, title in ((4, 3, "ÇOK SATANLAR"), (4, 7, "YENİ ÇIKANLAR"), (10, 7, "KLASİKLER")):
        for x in (tx, tx + 1):
            for z in (tz, tz + 1):
                late(x, 1, z, "dark_oak_slab[type=top]")
        for u, v in ((.45, .45), (1.55, .45), (.45, 1.55), (1.55, 1.55)):
            stack(tx + u, 2.0, tz + v, rnd.randrange(2, 6))
        m = rnd.choice(COVERS)
        s.disp(m, tx + 1.0, 2.0, tz + 1.0, .5, .68, .1)
        s.disp("bone_block", tx + 1.0, 2.12, tz + .944, .34, .12, .012)
        s.disp("gold_block", tx + 1.0, 2.4, tz + .944, .24, .16, .012)
        s.text(title, tx + 1.0, 2.95, tz + .9, .65, "#F3D58A")

    # ---------------- free standing aisle shelves ----------------
    for ax, names in ((4, ("ROMAN", "ŞİİR")), (12, ("TARİH", "BİLİM"))):
        for z in range(10, 14):
            for y in (1, 2):
                put(ax, y, z, "bookshelf")
            late(ax, 3, z, "dark_oak_slab[type=bottom]")
        s.disp("black_concrete", ax + .5, 2.25, 9.96, .9, .45, .04)
        s.text(names[0], ax + .5, 2.37, 9.93, .75, "#F3D58A")
        stack(ax + .5, 3.5, 11.2, 3)
        s.disp("black_concrete", ax + .5, 2.25, 14.02, .9, .45, .04)
        s.text(names[1], ax + .5, 2.37, 14.05, .75, "#F3D58A", face="south")
    late(12, 4, 13, "candle[candles=3,lit=true]")
    late(12, 3, 13, "dark_oak_slab[type=double]")
    late(4, 4, 13, "potted_fern")
    late(4, 3, 13, "dark_oak_slab[type=double]")

    # ---------------- till ----------------
    for z in (2, 3, 4):
        put(12, 1, z, "stripped_dark_oak_log[axis=z]")
    s.disp("dark_oak_planks", 12.5, 2.0, 3.5, 1.15, .06, 3.1)
    s.disp("gold_block", 12.55, 2.06, 3.4, .44, .24, .5)
    s.disp("black_concrete", 12.62, 2.3, 3.4, .12, .24, .44)
    s.disp("lime_concrete", 12.69, 2.35, 3.4, .012, .15, .34, glow=True)
    for k in range(6):
        s.disp("white_concrete", 12.34, 2.3 + .001 * k, 3.2 + (k % 3) * .13, .08, .03, .09)
    stack(12.45, 2.06, 2.45, 4)
    s.item("minecraft:writable_book", 12.4, 2.08, 4.35, .45, True, 70)
    s.item("minecraft:feather", 12.62, 2.1, 4.65, .4, True, 25)
    for k in range(5):
        s.disp(COVERS[k], 12.28, 2.06, 4.0 + k * .07, .03, .34, .055)
    s.person(13.6, 3.5, "west", "brown_wool", pants="gray_concrete", hair="light_gray_concrete", glasses=True,
             apron="green_terracotta")
    s.text("KASA", 12.0, 2.62, 3.5, .8, "#F3D58A", face="west")
    # a customer leafing through a book at the wall
    s.person(2.75, 8.4, "west", "blue_wool", pants="light_gray_concrete", hair="yellow_terracotta")
    s.disp("red_concrete", 2.34, 2.0, 8.4, .07, .34, .5)

    # ---------------- fireplace and reading corner ----------------
    for x in range(2, 15):
        for z in range(15, 19):
            if 5 <= x <= 11:
                late(x, 1, z, "red_carpet" if x in (5, 11) or z in (15, 18) else "brown_carpet")
    for x in (6, 10):
        box(x, x, 1, 3, 19, 19, "bricks")
    box(7, 9, 3, 3, 19, 19, "bricks")
    box(7, 9, 1, 2, 20, 20, "polished_blackstone")
    for x in (7, 9):
        late(x, 1, 19, "campfire[lit=false,facing=north]")
    late(8, 1, 19, "campfire[lit=true,facing=north]")
    box(8, 8, 4, 15, 19, 19, "bricks")
    box(7, 9, 4, 4, 19, 19, "bricks")
    for x in range(6, 11):
        late(x, 4, 18, "dark_oak_trapdoor[facing=north,half=top,open=false]")
    late(6, 5, 18, "candle[candles=3,lit=true]")
    late(10, 5, 18, "candle[candles=2,lit=true]")
    s.disp("dark_oak_planks", 8.5, 5.0, 18.65, .62, .62, .3)
    s.disp("white_concrete", 8.5, 5.07, 18.49, .48, .48, .02, glow=True)
    s.disp("black_concrete", 8.5, 5.3, 18.47, .035, .18, .012)
    s.disp("black_concrete", 8.57, 5.29, 18.47, .15, .035, .012)

    def armchair(x, z, back):
        stair(x, 1, z, "mangrove", back)
        if back in ("east", "west"):
            late(x, 1, z - 1, "mangrove_trapdoor[facing=north,half=bottom,open=true]")
            late(x, 1, z + 1, "mangrove_trapdoor[facing=south,half=bottom,open=true]")

    armchair(5, 17, "west")
    armchair(11, 17, "east")
    for x in (7, 8, 9):
        stair(x, 1, 15, "mangrove", "north")
    late(6, 1, 15, "mangrove_trapdoor[facing=west,half=bottom,open=true]")
    late(10, 1, 15, "mangrove_trapdoor[facing=east,half=bottom,open=true]")
    s.disp("dark_oak_planks", 8.5, 1.45, 17.0, 1.3, .08, .75)
    for u in (-.55, .55):
        for v in (-.28, .28):
            s.disp("dark_oak_planks", 8.5 + u, 1.05, 17.0 + v, .08, .4, .08)
    for side in (-1, 1):
        s.disp("smooth_quartz", 8.3 + side * .17, 1.53, 16.95, .32, .035, .42)
    s.disp("brown_concrete", 8.3, 1.52, 16.95, .72, .015, .48)
    s.disp("white_concrete", 8.92, 1.53, 17.1, .15, .17, .15)
    s.disp("brown_concrete", 8.92, 1.69, 17.1, .12, .012, .12)
    # sleeping ginger cat on the rug
    s.disp("orange_terracotta", 6.7, 1.07, 17.8, .62, .24, .38, ry=20)
    s.disp("orange_terracotta", 7.02, 1.07, 17.62, .28, .26, .28, ry=20)
    for u in (-.09, .09):
        s.disp("orange_concrete", 7.04 + u, 1.33, 17.6, .07, .09, .06, ry=20)
    s.disp("orange_concrete", 6.38, 1.07, 17.72, .12, .1, .45, ry=-35)
    s.text("OKUMA KÖŞESİ", 8.5, 5.85, 18.95, 1.2, "#F3D58A")

    # globe
    late(3, 1, 15, "dark_oak_fence")
    for w, h, yy in ((.46, .12, 2.0), (.7, .46, 2.12), (.46, .12, 2.58)):
        s.disp("light_blue_concrete", 3.5, yy, 15.5, w, h, w)
    for u, v, yy in ((.33, .08, 2.3), (-.2, -.34, 2.4), (-.34, .12, 2.18), (.12, -.34, 2.16), (.1, .33, 2.36)):
        s.disp("lime_terracotta", 3.5 + u, yy, 15.5 + v, .14 if abs(u) > .3 else .3, .15, .14 if abs(v) > .3 else .25)
    s.disp("gold_block", 3.5, 2.7, 15.5, .05, .14, .05)

    # children's corner (viewer's left, back)
    for x in range(12, 15):
        for z in range(15, 19):
            late(x, 1, z, ("lime_carpet", "yellow_carpet", "light_blue_carpet")[(x + z) % 3])
    for cx, cz, m, letter, yy in ((14.4, 18.2, "red_concrete", "A", 1.07), (13.85, 18.25, "blue_concrete", "B", 1.07),
                                  (14.15, 18.2, "yellow_concrete", "C", 1.55)):
        s.disp(m, cx, yy, cz, .48, .48, .48)
        s.text(letter, cx, yy + .1, cz - .255, 1.3, "#FFFFFF")
    for cx, cz, m in ((12.6, 16.2, "magenta_wool"), (13.7, 16.8, "lime_wool")):
        s.disp(m, cx, 1.07, cz, .52, .32, .52, ry=30)
    s.text("ÇOCUK KÖŞESİ", 13.0, 5.3, 18.9, .85, "#9FE3FF")
    late(2, 1, 17, "lectern[facing=east]")
    late(2, 1, 1, "potted_azalea_bush")
    late(14, 1, 1, "potted_flowering_azalea_bush")

    # outdoor bargain cart
    for x in (13, 14):
        late(x, 1, -3, "spruce_slab[type=top]")
    for k in range(9):
        s.disp(rnd.choice(COVERS), 13.15 + k * .21, 2.0, -2.5, .15, rnd.uniform(.35, .5), .55)
    s.text("HER KİTAP 50₺", 14.0, 2.7, -2.5, .75, "#FFE14D", bg=-1442840576)
    return s
