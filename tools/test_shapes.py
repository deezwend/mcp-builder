"""Shape compiler checks (no game needed).

    python tools/test_shapes.py            # also writes mcshape/crosscheck.json for ./gradlew harness
"""
import json
import pathlib
import sys

sys.dont_write_bytecode = True
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from mcshape import Model, geometry as g, materials  # noqa: E402
from mcshape.compiler import STAIR, STEP, bits  # noqa: E402

failures = 0


def check(name, ok, detail=""):
    global failures
    failures += 0 if ok else 1
    print(("  ok    " if ok else "  FAIL  ") + name + ("" if ok else f"  ->  {detail}"))


def octant_box(i):
    x, z, y = 0.5 * (i & 1), 0.5 * (i >> 1 & 1), 0.5 * (i >> 2 & 1)
    return g.box(x, y, z, x + 0.5, y + 0.5, z + 0.5)


def solid_from(mask):
    shape = None
    for i in range(8):
        if mask >> i & 1:
            shape = octant_box(i) if shape is None else shape | octant_box(i)
    return shape


print("single blocks")
wrong = []
for (facing, half, shape), mask in STAIR.items():
    model = Model().add(solid_from(mask), "stone_brick")
    model.compile()
    block = model.blocks[(0, 0, 0)]
    # A lone block cannot be a corner in the game, so only straight stairs must come back exactly.
    if shape == "straight" and (block.kind, block.facing, block.half) != ("stairs", facing, half):
        wrong.append((facing, half, shape, block.kind, block.facing, block.half))
check("every straight stair pattern compiles back to itself", not wrong, wrong)
for mask, expected in ((0xFF, ("full", None)), (0x0F, ("slab", "bottom")), (0xF0, ("slab", "top"))):
    model = Model().add(solid_from(mask), "stone_brick")
    model.compile()
    block = model.blocks[(0, 0, 0)]
    check(f"{expected[0]} {expected[1] or ''} compiles back", (block.kind, block.half) == expected, (block.kind, block.half))
model = Model().add(solid_from(0x01), "stone_brick")
check("one small cube is left empty", not model.compile(), model.blocks)

print("slopes and corners")
roof = Model().add(g.gable_roof(0, 0, 8, 12, 0, slope=1.0, thickness=1.0), "dark_oak")
roof.compile()
north = [b for (x, y, z), b in roof.blocks.items() if b.kind == "stairs" and z < 5]
south = [b for (x, y, z), b in roof.blocks.items() if b.kind == "stairs" and z > 6]
check("45 degree gable: north slope climbs south", north and all(b.facing == "south" and b.half == "bottom" for b in north),
      {(b.facing, b.half) for b in north})
check("45 degree gable: south slope climbs north", south and all(b.facing == "north" and b.half == "bottom" for b in south),
      {(b.facing, b.half) for b in south})
shallow = Model().add(g.gable_roof(0, 0, 8, 16, 0, slope=0.5, thickness=0.5), "dark_oak")
shallow.compile()
kinds = shallow.report()["kinds"]
check("half pitch gable is made of slabs", kinds.get("slab", 0) >= 0.8 * sum(kinds.values()), kinds)

hip = Model().add(g.hip_roof(0, 0, 12, 12, 0, thickness=None), "deepslate_tile")
hip.compile()
shapes = {b.shape for b in hip.blocks.values() if b.kind == "stairs"}
check("a pyramid roof gets outer corner stairs", {"outer_left", "outer_right"} & shapes, shapes)
check("a pyramid roof fits closely", hip.report()["fit"] >= 0.95, hip.report())

print("curves")
domed = Model().add(g.dome((8, 0, 8), 7, thickness=1.5), "waxed_oxidized_cut_copper")
domed.compile()
report = domed.report()
check("a dome uses full blocks, stairs and slabs", {"full", "stairs", "slab"} <= set(report["kinds"]), report)
# Upright parts of the shell are kept in whole blocks, which costs a little fit and looks much cleaner.
check("a dome fits at least 80 percent of the sampled volume", report["fit"] >= 0.80, report)


def turned(cell):
    """Quarter turn about the dome's axis at (8, 8)."""
    return 15 - cell[2], cell[1], cell[0]


occupied = set(domed.blocks)
check("a dome is the same after a quarter turn", occupied == {turned(c) for c in occupied},
      len(occupied ^ {turned(c) for c in occupied}))

tower = Model().add(g.cylinder((8, 8), 6.6, 0, 6) - g.cylinder((8, 8), 5.4, 0, 6), "stone_brick")
tower.compile()
check("an upright round wall is built of whole blocks, without striped slabs",
      set(tower.report()["kinds"]) == {"full"}, tower.report())

wall = Model().add(g.box(0, 0, 0, 13, 9, 2), "stone_brick")
wall.carve(g.arch(3, 10, 0, 3, 0, 2))
wall.compile()
check("the arched opening is empty", all((x, y, z) not in wall.blocks for x in range(4, 9) for y in range(0, 4) for z in range(2)))
head = {b.kind for (x, y, z), b in wall.blocks.items() if 4 <= y <= 7 and 3 <= x <= 9 and b.half == "top"}
check("the arch head is rounded with upper half pieces", head, wall.report())
big = Model().add(g.box(0, 0, 0, 22, 16, 1), "stone_brick").carve(g.arch(3, 19, 0, 5, 0, 1))
big.compile()
check("a large arch also uses upside down stairs",
      any(b.kind == "stairs" and b.half == "top" for b in big.blocks.values()), big.report())
check("the report counts dropped cubes", big.report()["mismatched_octants"] >= sum(
    bin(m).count("1") for m in big.dropped.values()), big.report())
mirrored = {(12 - x, y, z) for x, y, z in wall.blocks}
check("the arch is symmetric", mirrored == set(wall.blocks), len(mirrored ^ set(wall.blocks)))

print("materials and thin parts")
mixed = Model().add(g.box(0, 0, 0, 12, 6, 1), "stone_brick:6,mossy_stone_brick:2,andesite:1")
first = mixed.states()
again = Model().add(g.box(0, 0, 0, 12, 6, 1), "stone_brick:6,mossy_stone_brick:2,andesite:1").states()
check("a mix varies the texture and repeats exactly", len(set(first.values())) == 3 and first == again, set(first.values()))
try:
    Model().add(g.box(0, 0, 0, 1, 1, 1), "stonebrik")
    check("a misspelt material is refused", False)
except ValueError:
    check("a misspelt material is refused", True)
thin = Model().add(g.box(0, 0, 0, 5, 1, 5), "oak").rail([(0, 1, 0), (4, 1, 0), (4, 1, 4)], "oak_fence")
check("railings are placed cell by cell", sum("oak_fence" in s for s in thin.states().values()) == 9)
check("colours were read from the game textures", len(materials.COLORS) > 90, len(materials.COLORS))
nearest = materials.closest((235, 232, 225), 3)
check("a near-white colour finds near-white families",
      nearest and all(min(row[2]) > 180 for row in nearest[:2]), nearest)

# For the harness: the game must derive the same stair shapes the compiler predicted.
scene = Model()
scene.add(g.hip_roof(0, 8, 11, 19, 0, thickness=1.0), "dark_oak")
scene.add(g.dome((24, 0, 8), 7, thickness=1.5), "stone_brick")
scene.add(g.box(34, 0, 0, 47, 9, 2), "sandstone")
scene.carve(g.arch(37, 44, 0, 3, 0, 2, pointed=0.6))
scene.add(g.cone((58, 8), 6, 0, 11) - g.cone((58, 8), 5, -1, 10), "deepslate_tile")
scene.add(g.prism([(68, 0), (80, 3), (76, 15), (66, 11)], 0, 4) - g.prism([(70, 3), (77, 5), (74, 12), (69, 10)], 0, 5), "brick")
scene.compile()
states = scene.states()
rows = []
for cell, block in sorted(scene.blocks.items()):
    rows.append([*cell, states[cell], block.shape if block.kind == "stairs" else ""])
(ROOT / "mcshape" / "crosscheck.json").write_text(json.dumps(rows, separators=(",", ":")) + "\n", encoding="utf-8")
corners = sum(1 for r in rows if r[4] not in ("", "straight"))
print(f"  wrote crosscheck.json: {len(rows)} blocks, {corners} corner stairs")

# And the example hall, so the harness can walk through it with the real block shapes.
sys.path.insert(0, str(ROOT / "examples"))
import domed_pavilion  # noqa: E402

hall = domed_pavilion.design()
hall.compile()
scene = {"blocks": [[*cell, state] for cell, state in sorted(hall.states().items())],
         "walk": domed_pavilion.walk_request()}
(ROOT / "mcshape" / "scene_pavilion.json").write_text(json.dumps(scene, separators=(",", ":")) + "\n", encoding="utf-8")
print(f"  wrote scene_pavilion.json: {len(scene['blocks'])} blocks")

print(f"{failures} failure(s)")
sys.exit(1 if failures else 0)
