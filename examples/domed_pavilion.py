"""Acceptance scene for the shape compiler and the walk check: a small domed hall with arches.

An original design (not a copy of a real building): an octagonal-corner hall on a plinth, four arched
doorways, a gallery cornice, a drum with windows, a copper dome and a lantern. A player must get from
the street up the steps, through the hall and out of the other three doors.

    python examples/domed_pavilion.py                      # compile and draw previews, no game needed
    python examples/domed_pavilion.py --dry-run X Y Z      # plan in the game, change nothing
    python examples/domed_pavilion.py --build X Y Z        # build, then walk it

X Y Z is the north-west corner of the plinth, at the first air block above flat ground.
"""
import pathlib
import sys

sys.dont_write_bytecode = True
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from mcshape import Model, client, geometry as g, preview  # noqa: E402

SIZE = 23          # plinth is SIZE x SIZE
MID = SIZE / 2     # 11.5: the middle of block 11
WALL = "sandstone"
TRIM = "smooth_sandstone"
ROOF = "waxed_oxidized_cut_copper"
FLOOR = "polished_andesite"


def square(inset, y0, y1, chamfer):
    """A square centred in the plan with its corners cut off."""
    a, b, c = inset, SIZE - inset, chamfer
    return g.prism([(a + c, a), (b - c, a), (b, a + c), (b, b - c), (b - c, b), (a + c, b), (a, b - c), (a, a + c)], y0, y1)


def design() -> Model:
    m = Model()
    # plinth, one block high; slab steps in front of every door make it walkable
    m.add(g.box(2, 0, 2, SIZE - 2, 1, SIZE - 2), FLOOR, "floor")
    # hall: walls one block thick, 7 high above the floor
    m.add(square(3, 1, 8, 3) - square(4, 1, 8, 2.6), WALL, "wall")
    # four arched doorways, 3 wide, cut through each wall
    m.carve(g.arch(10, 13, 1, 3, 2, 6))
    m.carve(g.arch(10, 13, 1, 3, SIZE - 6, SIZE - 2))
    m.carve(g.arch(10, 13, 1, 3, 2, 6, axis="x"))
    m.carve(g.arch(10, 13, 1, 3, SIZE - 6, SIZE - 2, axis="x"))
    # steps up to the plinth: a slab course outside each door
    for step in (g.box(10, 0, 1, 13, 0.5, 2), g.box(10, 0, SIZE - 2, 13, 0.5, SIZE - 1),
                 g.box(1, 0, 10, 2, 0.5, 13), g.box(SIZE - 2, 0, 10, SIZE - 1, 0.5, 13)):
        m.add(step, FLOOR, "step")
    # cornice and flat roof ring carrying the drum
    m.add(square(2.5, 8, 9, 3.2) - square(5, 8, 9, 2.4), TRIM, "trim")
    m.add(square(4, 8, 9, 2.6) - g.cylinder((MID, MID), 5.6, 8, 9), TRIM, "roof")
    # drum with eight tall windows, then the dome shell and a small lantern
    drum = g.cylinder((MID, MID), 6.6, 9, 13) - g.cylinder((MID, MID), 5.6, 9, 13)
    m.add(drum, WALL, "drum")
    for x0, z0, x1, z1 in ((11, 4, 12, 7), (11, SIZE - 7, 12, SIZE - 4), (4, 11, 7, 12), (SIZE - 7, 11, SIZE - 4, 12)):
        m.carve(g.box(x0, 10, z0, x1, 12, z1))
    m.add(g.cylinder((MID, MID), 7.1, 13, 13.5) - g.cylinder((MID, MID), 5.6, 13, 13.5), TRIM, "trim")
    m.add(g.dome((MID, 13.5, MID), 6.6, height=6.5, thickness=1.2), ROOF, "dome")
    m.add(g.cylinder((MID, MID), 1.6, 19, 21), TRIM, "lantern")
    m.add(g.cone((MID, MID), 1.8, 21, 24), ROOF, "spire")

    # ---- thin parts and light ----
    # window glazing in the drum
    for x, z in ((11, 5), (11, SIZE - 6), (5, 11), (SIZE - 6, 11)):
        m.pane(x, 10, z, x, 11, z)
    m.post(11, 11, 24, 25, "minecraft:end_rod[facing=up]")
    # slender columns flanking the doors
    for x, z in ((9, 2), (13, 2), (9, 20), (13, 20), (2, 9), (2, 13), (20, 9), (20, 13)):
        m.post(x, z, 1, 3, "minecraft:sandstone_wall")
        m.put(x, 4, z, "minecraft:lantern[hanging=false]")
    # lights inside, set into the floor so nothing stands in the way
    for x, z in ((7, 7), (15, 7), (7, 15), (15, 15), (11, 11)):
        m.put(x, 0, z, "minecraft:sea_lantern")
    return m


def walk_request():
    """From the street north of the plinth to the middle of the hall and out of every other door."""
    return {
        "start": [11, 0, -1],
        "targets": [
            {"name": "hall centre", "pos": [11, 1, 11]},
            {"name": "south street", "pos": [11, 0, 23]},
            {"name": "west street", "pos": [-1, 0, 11]},
            {"name": "east street", "pos": [23, 0, 11]},
        ],
        "margin": 4,
    }


def main(argv):
    model = design()
    model.compile()
    out = ROOT / "examples" / "out"
    out.mkdir(exist_ok=True)
    for view in ("north_east", "south_west"):
        preview.render(model, out / f"domed_pavilion_{view}.png", view=view)
    print("compiled:", model.report())
    print("previews in", out)
    if argv and argv[0] in ("--dry-run", "--build"):
        origin = [int(v) for v in argv[1:4]]
        if argv[0] == "--dry-run":
            report = client.place(model.states(), origin, dry_run=True, walk=walk_request(), max_listed=0)
            report.pop("changes", None)
            print(report)
        else:
            client.require_new_mod()
            for result in client.place(model.states(), origin, walk=walk_request()):
                print(result)


if __name__ == "__main__":
    main(sys.argv[1:])
