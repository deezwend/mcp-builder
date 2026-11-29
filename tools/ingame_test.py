"""In-game checks for MCP Builder 0.4.0. Run it in a separate creative test world.

    python tools/ingame_test.py                  # test next to the player, undo everything afterwards
    python tools/ingame_test.py --hall           # also build the example hall, walk it, photograph it
    python tools/ingame_test.py --at X Y Z       # choose the north-west corner of the test area
    python tools/ingame_test.py --keep           # leave the builds standing

It refuses to run on a multiplayer server (--allow-multiplayer overrides) and only builds where the
whole test area is air. Y should be at least a few blocks above the ground.
"""
import base64
import json
import pathlib
import sys
import time

sys.dont_write_bytecode = True
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "examples")]

from mcshape import client  # noqa: E402

OUT = ROOT / "examples" / "out"
AREA = (40, 14, 30)  # size of the connection gallery
builds = 0
failures = 0


def check(name, ok, detail=""):
    global failures
    failures += 0 if ok else 1
    print(("  ok    " if ok else "  FAIL  ") + name + ("" if ok else f"  ->  {detail}"))


def states_in(box_from, box_to):
    """{(x, y, z): state} of a region, from scan_region."""
    scan = client.call("scan_region", {"from": box_from, "to": box_to, "include_tags": False, "include_entities": False})
    palette = {int(entry.get("index", i)): entry.get("state") for i, entry in enumerate(scan["palette"])}
    ox, oy, oz = scan["origin"]
    out = {}
    for y, layer in enumerate(scan["layers"]):
        for z, row in enumerate(layer):
            for x, token in enumerate(row.split()):
                out[(ox + x, oy + y, oz + z)] = None if token == "?" else palette[int(token)]
    return out


def is_air(state):
    return state is not None and state.split("[")[0].endswith("air")


def require_empty(origin, size):
    """Scan in slices (the mod limits one scan) and stop at the first block that is not air."""
    ox, oy, oz = origin
    for dx in range(0, size[0], 16):
        part = states_in([ox + dx, oy, oz], [ox + min(dx + 15, size[0] - 1), oy + size[1] - 1, oz + size[2] - 1])
        taken = [(pos, s) for pos, s in part.items() if not is_air(s)]
        if taken:
            pos, state = taken[0]
            sys.exit(f"The test area is not empty: {state or 'unloaded chunk'} at {list(pos)}. "
                     "Choose an empty spot with --at X Y Z. Nothing was built.")


def place(blocks, origin, **options):
    global builds
    result = client.finish(client.call("place_blocks", {"blocks": blocks, "origin": origin, **options}))
    if result and result.get("undo_id") is not None:
        builds += 1
    return result


def gallery():
    """(name, blocks) cases, spaced so they do not touch each other."""
    fence, wall = "minecraft:oak_fence", "minecraft:cobblestone_wall"
    cases = [
        ("fence line, corner and T", [[0, 0, 0, fence], [1, 0, 0, fence], [2, 0, 0, fence], [2, 0, 1, fence], [1, 0, 1, fence]]),
        ("stacked walls", [[6, 0, 0, wall], [7, 0, 0, wall], [6, 1, 0, wall], [7, 1, 0, wall]]),
        ("gate between walls", [[11, 0, 0, wall], [12, 0, 0, "minecraft:oak_fence_gate[facing=north]"], [13, 0, 0, wall]]),
        ("authored fence side stays", [[17, 0, 0, fence + "[east=false]"], [18, 0, 0, fence], [18, 1, 0, "minecraft:stone"]]),
        ("panes and bars", [[22, 0, 0, "minecraft:glass_pane"], [23, 0, 0, "minecraft:iron_bars"], [24, 0, 0, "minecraft:stone"]]),
    ]
    # Inner and outer stair corners in all four directions.
    for n, (a, b) in enumerate((("east", "south"), ("south", "west"), ("west", "north"), ("north", "east"))):
        x = 2 + n * 7
        cases.append((f"stair corner {a}/{b}", [
            [x, 0, 6, f"minecraft:oak_stairs[facing={a}]"], [x + 1, 0, 6, f"minecraft:oak_stairs[facing={b}]"],
            [x, 0, 7, f"minecraft:oak_stairs[facing={b}]"], [x - 1, 0, 6, f"minecraft:oak_stairs[facing={a},half=top]"],
        ]))
    return cases


def planned_matches_world(name, blocks, origin):
    report = client.call("place_blocks", {"blocks": blocks, "origin": origin, "dry_run": True, "max_listed": 2000})
    planned = {tuple(row[:3]): row[3] for row in report.get("changes", [])}
    result = place(blocks, origin)
    time.sleep(1.5)
    if result.get("failed"):
        check(name, False, result.get("errors"))
        return
    xs, ys, zs = zip(*planned)
    world = states_in([min(xs), min(ys), min(zs)], [max(xs), max(ys), max(zs)])
    wrong = [(list(p), "planned " + s, "world " + str(world.get(p))) for p, s in planned.items() if world.get(p) != s]
    check(f"{name}: world equals the dry run (strict={report.get('strict')})", not wrong, wrong[:2])


def stairs_and_walk(origin):
    """A flight under open sky must be walkable; a top slab three above a step must block it."""
    ox, oy, oz = origin
    floor = [[x, -1, 0, "minecraft:stone"] for x in range(-3, 0)] + [[x, 3, 0, "minecraft:stone"] for x in range(4, 8)]
    walls = [[x, y, z, "minecraft:glass"] for x in range(-3, 8) for y in range(-1, 9) for z in (-1, 1)]
    place(floor + walls, origin)
    result = client.finish(client.call("build_stairs", {
        "start": [0, 0, 0], "direction": "east", "steps": 4, "block": "minecraft:stone_brick_stairs",
        "support": "solid", "origin": origin}))
    global builds
    builds += 1
    time.sleep(1.5)
    walk = {"start": [-2, 0, 0], "targets": [{"name": "upper floor", "pos": [6, 4, 0]}], "origin": origin, "margin": 2}
    check("open flight is walkable both ways", client.call("check_walkability", walk)["all_reached"])
    try:
        place([[2, 5, 0, "minecraft:stone_slab[type=top]"]], origin)
        check("a block in the stair headroom is refused", False, f"it was built; zone {result.get('protected_zone')}")
    except client.ModError as exc:
        check("a block in the stair headroom is refused", "protected passage" in str(exc), exc)
    place([[2, 5, 0, "minecraft:stone_slab[type=top]"]], origin, ignore_protected=True)
    time.sleep(1.5)
    report = client.call("check_walkability", walk)
    check("the virtual player reports the top slab three above a step", not report["all_reached"], report)
    print("        NOW WALK IT YOURSELF: with the slab in place you should not get up without jumping.")


def photograph(name, eye, target):
    shot = next(t for t in client._post("tools/list", {}, 15)["tools"] if t["name"] == "take_screenshot")
    if "include_gui" not in shot["inputSchema"]["properties"]:
        check("camera picture skipped: this mod would capture the chat (needs 0.5.0)", False)
        return
    result = client._post("tools/call", {"name": "take_screenshot", "arguments": {
        "camera": {"pos": eye, "look_at": target, "wait_ticks": 60}, "max_width": 1280}}, 60)
    blocks = result.get("content") or []
    for block in blocks:
        if block.get("type") == "image":
            OUT.mkdir(exist_ok=True)
            path = OUT / f"{name}.png"
            path.write_bytes(base64.b64decode(block["data"]))
            check(f"camera picture saved: {path}", True)
            return
    check("camera picture", False, str(result)[:300])


def main(argv):
    client.require_new_mod()
    info = client.call("get_player_info", {})
    if info.get("multiplayer") and "--allow-multiplayer" not in argv:
        sys.exit("This is a multiplayer server. Open a separate creative test world and run again.")
    if "--at" in argv:
        i = argv.index("--at")
        origin = [int(v) for v in argv[i + 1:i + 4]]
    else:
        px, py, pz = info["block_pos"]
        origin = [px + 8, py + 12, pz + 8]
    size = AREA
    require_empty([origin[0] - 4, origin[1] - 2, origin[2] - 3], size)
    print(f"test area from {origin}")

    try:
        print("connections")
        for name, blocks in gallery():
            planned_matches_world(name, blocks, origin)

        print("stairs and passages")
        stairs_and_walk([origin[0] + 1, origin[1] + 2, origin[2] + 18])

        if "--hall" in argv:
            import domed_pavilion

            hall_at = [origin[0], origin[1] + 16, origin[2]]
            require_empty([hall_at[0] - 6, hall_at[1] - 1, hall_at[2] - 6], (35, 28, 35))
            print("example hall")
            ground = [[x, -1, z, "minecraft:smooth_stone"] for x in range(-5, 28) for z in range(-5, 28)]
            place(ground, hall_at)
            model = domed_pavilion.design()
            model.compile()
            results = client.place(model.states(), hall_at, walk=domed_pavilion.walk_request())
            global builds
            builds += sum(1 for r in results[:-1] if r and r.get("undo_id") is not None)
            check("hall is walkable in the game", results[-1]["all_reached"], results[-1])
            time.sleep(3)
            support = client.call("check_support", {"from": hall_at, "to": [hall_at[0] + 22, hall_at[1] + 25, hall_at[2] + 22]})
            check("hall has no support problems", not support["support_issues"], support["support_issues"][:3])
            photograph("hall_ingame_north_east",
                       [hall_at[0] + 44, hall_at[1] + 26, hall_at[2] - 22],
                       [hall_at[0] + 11.5, hall_at[1] + 9, hall_at[2] + 11.5])
    finally:
        client.call("protect_area", {"action": "list"})
        if "--keep" not in argv and builds:
            print(f"undoing {builds} build(s)")
            time.sleep(1)
            client.call("undo", {"steps": builds})

    print(f"{failures} failure(s)")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main(sys.argv[1:])
