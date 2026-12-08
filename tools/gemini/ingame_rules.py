"""Sends deliberately broken designs to the test client and reads back what really stands there. No model involved.

    in mod/: gradlew runTestClient, then: python tools/gemini/ingame_rules.py
"""
import sys
import time

sys.dont_write_bytecode = True
from gemini_test import assert_test_client, inspect, rpc, scan, screenshots, OUT  # noqa: E402

X = -600
results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(("  ok    " if ok else "  FAIL  ") + name + ("" if ok else f"  ->  {detail}"), flush=True)


def go(x):
    rpc("run_command", {"command": f"tp @s {x} -40 -14 0 45"})
    time.sleep(6)


def place(blocks, **options):
    report, _ = rpc("place_blocks", {"blocks": [[*p, s] for p, s in blocks.items()], **options})
    time.sleep(2)
    return report


def circle(cx, cz, r):
    """The thin ring a model computes by hand: cells that often touch only at a corner."""
    cells, x, z, err = set(), r, 0, 1 - r
    while x >= z:
        for a, b in ((x, z), (z, x), (-z, x), (-x, z), (-x, -z), (-z, -x), (z, -x), (x, -z)):
            cells.add((cx + a, -60, cz + b))
        z += 1
        if err < 0:
            err += 2 * z + 1
        else:
            x -= 1
            err += 2 * (z - x) + 1
    return cells


def door_wall(x, z, height=4):
    blocks = {(x + u, -60 + y, z): "minecraft:stone_bricks" for u in range(-3, 4) for y in range(height)}
    blocks[(x, -60, z)] = "minecraft:oak_door[facing=north,half=lower]"
    del blocks[(x, -59, z)]
    return blocks


def name(blocks, pos):
    return blocks.get(pos, ("air", {}))[0]


assert_test_client()

print("rings sent as a hand computed circle")
for i, block in enumerate(("oak_fence", "stone_brick_wall", "iron_bars", "glass_pane")):
    x = X - i * 80
    go(x)
    cells = circle(x, 8, 8)
    report = place({p: "minecraft:" + block for p in cells})
    found = inspect(scan(x - 32, -24))
    added = (report.get("result") or report).get("corner_fix_count") or report.get("corner_fix_count")
    check(f"{block}: no diagonal gap and no loose post", found["diagonal_gaps"] == 0 and found["lonely_thin"] == 0
          and found["blocks"] > len(cells), {**found, "sent": len(cells), "fixes": added})

print("doorways")
x = X - 400
go(x)
design = {**door_wall(x - 16, 8), (x - 16, -58, 8): "minecraft:iron_bars",
          **door_wall(x - 4, 8), (x - 4, -58, 8): "minecraft:glass_pane"}
cage = {(x + 8 + u, -60 + y, 8): "minecraft:iron_bars" for u in range(-3, 4) for y in range(3)}
cage[(x + 8, -60, 8)] = "minecraft:iron_door[facing=north,half=lower]"
del cage[(x + 8, -59, 8)]
railing = door_wall(x + 20, 8, height=2)
railing.update({(x + 20 + u, -58, 8): "minecraft:oak_fence" for u in range(-3, 4)})
place({**design, **cage, **railing})
now = scan(x - 32, -24)
check("bars over a door became the wall block", name(now, (x - 16, -58, 8)) == "stone_bricks", name(now, (x - 16, -58, 8)))
check("pane over a door became full glass", name(now, (x - 4, -58, 8)) == "glass", name(now, (x - 4, -58, 8)))
check("a cage kept its bars", name(now, (x + 8, -58, 8)) == "iron_bars" and name(now, (x + 9, -60, 8)) == "iron_bars",
      (name(now, (x + 8, -58, 8)), name(now, (x + 9, -60, 8))))
check("a roof railing over a door stayed a railing", name(now, (x + 20, -58, 8)) == "oak_fence", name(now, (x + 20, -58, 8)))

print("switched off, then found by check")
x = X - 480
go(x)
cells = circle(x, 8, 6)
place({p: "minecraft:oak_fence" for p in cells}, corner_fix="off")
found = inspect(scan(x - 32, -24))
support, _ = rpc("check_support", {"from": [x - 6, -60, 2], "to": [x + 6, -60, 14]})
check("corner_fix=off leaves the gaps", found["diagonal_gaps"] > 0, found)
check("check_support reports them as disconnected",
      any(i["kind"] == "disconnected" for i in support.get("support_issues", [])), support)

print("fence tool circle with a gate")
x = X - 560
go(x)
rpc("build_fence", {"center": [x, -60, 8], "radius": 7, "block": "minecraft:oak_fence", "gates": [{"angle": 180}]})
time.sleep(2)
now = scan(x - 32, -24)
gate = [(p, props) for p, (block, props) in now.items() if block == "oak_fence_gate"]
check("one gate on the south side, across the fence line",
      len(gate) == 1 and gate[0][0] == (x, -60, 15) and gate[0][1]["facing"] in ("north", "south"), gate)
check("ring around it is joined", inspect(now)["diagonal_gaps"] == 0, inspect(now))

print("raw command")
try:
    rpc("run_command", {"command": f"setblock {x} -55 8 minecraft:iron_bars"})
    check("raw setblock of bars is refused", False, "it was sent")
except RuntimeError as refused:
    check("raw setblock of bars is refused", "Not sent" in str(refused), refused)

go(X - 400)
folder = OUT / "kural"
folder.mkdir(parents=True, exist_ok=True)
print("screenshots:", screenshots(scan(X - 432, -24), folder))
print(f"{sum(results)} passed, {len(results) - sum(results)} failed")
