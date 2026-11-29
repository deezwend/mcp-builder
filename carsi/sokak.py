# The shared pavement and the little gardens between the buildings.
# Coordinates here are cafe-local (cafe x 0..30).
from common import Shop


def build():
    s = Shop("sok", 0)
    put, late, box = s.put, s.late, s.box

    # pavement continues from the cafe (cafe owns x -1..31)
    for x in range(-41, 72):
        if -1 <= x <= 31:
            continue
        for z in range(-4, 0):
            edge = z == -4 or x in (-41, 71)
            put(x, 0, z, "stone_bricks" if edge else ("polished_andesite" if (x + z) % 2 else "andesite"))

    # gardens in the gaps
    for a, b in ((-22, -21), (-3, -1), (31, 33), (51, 52)):
        for x in range(a, b + 1):
            for z in range(0, 21):
                if (x, z) in ((31, 0),):
                    continue
                put(x, 0, z, "moss_block" if (x + 2 * z) % 5 else "coarse_dirt")
        tx = {-22: -22, -3: -2, 31: 32, 51: 51}[a]
        for tz in (3, 12):
            box(tx, tx, 1, 3, tz, tz, "oak_log[axis=y]")
            for x in range(a, b + 1):
                for z in range(tz - 1, tz + 2):
                    for y in (3, 4):
                        if not (x == tx and z == tz and y == 3):
                            put(x, y, z, "flowering_azalea_leaves[persistent=true]" if (x + y + z) % 3 == 0
                                else "azalea_leaves[persistent=true]")
            put(tx, 5, tz, "azalea_leaves[persistent=true]")
        for z in (1, 6, 8, 15, 18):
            late(a, 1, z, ("potted_red_tulip", "flowering_azalea", "fern", "short_grass", "azalea")[z % 5])
            late(b, 1, z + 1, ("fern", "short_grass", "flowering_azalea", "azalea", "fern")[z % 5])

    # street lamps
    for x in (-41, -22, 52, 71):
        box(x, x, 1, 4, -4, -4, "polished_blackstone_wall", True)
        late(x, 5, -4, "sea_lantern")
    # bins and a post box
    for x in (-22, 51):
        late(x, 1, -2, "cauldron")
    s.disp("red_concrete", 32.9, 1.0, -1.4, .75, 1.25, .55)
    s.disp("red_nether_bricks", 32.9, 2.25, -1.4, .85, .14, .65)
    s.disp("black_concrete", 32.9, 1.9, -1.69, .45, .07, .02)
    s.text("PTT", 32.9, 1.45, -1.7, .9, "#FFE14D")
    return s
