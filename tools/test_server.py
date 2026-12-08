"""Server checks against a fake mod; nothing is ever sent to a game.

    python tools/test_server.py
"""
import pathlib
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "mcp-server"))
import server  # noqa: E402

sent = []
failures = 0
mod_tools = []


def fake_rpc(method, params=None, timeout=0):
    assert method == "tools/list", "the fake only answers tools/list"
    return {"tools": [{"name": n} for n in mod_tools]}


def fake_tool(name, args=None, timeout=0):
    sent.append((name, args))
    if name == "check_walkability":
        return {"all_reached": False, "results": [{
            "target": "bedroom", "direction": "there", "from": [0, 0, 0], "to": [5, 3, 0], "reached": False,
            "problem": "no walkable route", "closest_reached": [2, 1, 0],
            "blockers": [{"pos": [3, 4, 0], "block": "minecraft:oak_slab", "reason": "no headroom to step up here"}]}]}
    if args and args.get("dry_run"):
        return {"dry_run": True, "blocks_to_change": 1, "commands": 1, "strict": True,
                "changes": [[0, 0, 0, "minecraft:oak_fence"]]}
    return {"state": "done", "job_id": 1, "commands_sent": 1, "commands_total": 1, "succeeded": 1, "failed": 0}


server.http_rpc = fake_rpc
server.mod_tool = fake_tool
server.load_mod_config = lambda force=False: {"maxBlocksPerCall": 100000}


def check(name, ok, detail=""):
    global failures
    failures += 0 if ok else 1
    print(("  ok    " if ok else "  FAIL  ") + name + ("" if ok else f"  ->  {detail}"))


fill = {"from": [0, 0, 0], "to": [0, 0, 0], "state": "minecraft:oak_fence"}
blueprint = {"palette": {"#": "minecraft:stone"}, "layers": [["##"]], "origin": [0, 0, 0]}
walk = {"start": [0, 0, 0], "targets": [{"name": "bedroom", "pos": [5, 3, 0]}]}

# An old mod would ignore dry_run and build for real, so nothing may reach it.
mod_tools[:] = ["place_blocks", "fill", "place_blueprint"]
for label, handler, arguments in (
    ("fill dry_run", server.t_fill, {**fill, "dry_run": True}),
    ("build dry_run", server.t_build, {**blueprint, "dry_run": True}),
    ("build with walk", server.t_build, {**blueprint, "walk": walk}),
    ("walk", server.t_walk, walk),
):
    sent.clear()
    try:
        handler(arguments)
        check(f"old mod: {label} is refused", False, "no error")
    except server.ToolInput as exc:
        check(f"old mod: {label} is refused and nothing is sent", not sent, sent)

sent.clear()
server.t_fill(fill)
check("old mod: an ordinary build still works", [n for n, _ in sent] == ["fill"], sent)

mod_tools.append("check_walkability")
sent.clear()
text = server.t_fill({**fill, "dry_run": True})
check("dry run is forwarded", sent and sent[0][1].get("dry_run") is True, sent)
check("dry run report says nothing changed", "nothing was changed" in text and "minecraft:oak_fence" in text, text)

sent.clear()
text = server.t_build({**blueprint, "dry_run": True, "walk": walk})
check("blueprint dry run is one call carrying the walk",
      [n for n, _ in sent] == ["place_blueprint"] and sent[0][1].get("walk") == walk, sent)

sent.clear()
text = server.t_build({**blueprint, "walk": walk})
check("a real build is walked afterwards, not during",
      [n for n, _ in sent] == ["place_blueprint", "check_walkability"] and "walk" not in sent[0][1], sent)
check("an unreachable room marks the build unfinished",
      "not finished" in text and "[3, 4, 0] minecraft:oak_slab" in text, text)

sent.clear()
stored = {"format": "mcpbuilder-blueprint/1", "origin": [100, 64, 200], **{k: blueprint[k] for k in ("palette", "layers")}}
server.load_blueprint = lambda path: stored
server.t_build({"blueprint_file": "stored", "walk": walk})
check("the walk uses the origin stored in the blueprint file",
      sent[-1][0] == "check_walkability" and sent[-1][1].get("origin") == [100, 64, 200], sent[-1])

# half block gaps, repaired by the server itself so that an older mod benefits too
mod_tools[:] = ["place_blocks"]
canopy = [[0, 0, 0, "minecraft:cobblestone_wall"], [0, 1, 0, "minecraft:cobblestone_wall"],
          [0, 2, 0, "minecraft:stone_slab[type=top]"], [1, 2, 0, "minecraft:stone_slab[type=top]"],
          [5, 0, 0, "minecraft:stone_slab[type=bottom]"], {"pos": [5, 1, 0], "state": "minecraft:chest"}]
sent.clear()
text = server.t_place({"blocks": canopy})
states = [e["state"] if isinstance(e, dict) else e[3] for e in sent[0][1]["blocks"]]
check("place closes the gap over the post and under the chest",
      states[2] == "minecraft:stone_slab[type=double]" and states[4] == "minecraft:stone_slab[type=double]", states)
check("the canopy slab beside it stays a top slab", states[3] == "minecraft:stone_slab[type=top]", states)
check("the change is reported", "repaired before sending (2)" in text, text)
sent.clear()
server.t_place({"blocks": canopy, "gap_fix": "off"})
check("gap_fix=off sends the blocks as written", sent[0][1]["blocks"] == canopy, sent[0][1]["blocks"])


def gaps(cells):
    return server.design.close_gaps(cells)[1]


wall, top, bottom = "minecraft:cobblestone_wall", "minecraft:stone_slab[type=top]", "minecraft:stone_slab[type=bottom]"
check("offline: hanging lantern under a top slab", len(gaps({(0, 0, 0): "minecraft:soul_lantern[hanging=true]", (0, 1, 0): top})) == 1)
check("offline: rail and skull on a bottom slab",
      len(gaps({(0, 0, 0): bottom, (0, 1, 0): "minecraft:rail", (2, 0, 0): bottom, (2, 1, 0): "minecraft:skeleton_skull"})) == 2)
check("offline: a desk (top slab over a floor block) is left alone",
      not gaps({(0, 0, 0): "minecraft:stone", (0, 1, 0): "minecraft:stone", (0, 2, 0): top}))
check("offline: shelves, ladders, wall torches and stairs are left alone",
      not gaps({(0, 0, 0): bottom, (0, 1, 0): bottom, (2, 0, 0): bottom, (2, 1, 0): "minecraft:ladder[facing=east]",
                (4, 0, 0): bottom, (4, 1, 0): "minecraft:wall_torch[facing=east]", (6, 0, 0): bottom,
                (6, 1, 0): "minecraft:oak_stairs", (8, 0, 0): "minecraft:chest", (8, 1, 0): top}))
check("offline: a one block railing is only reported",
      not gaps({(0, 0, 0): wall, (0, 1, 0): top})
      and any("ends short" in w for w in server.design.lint({(0, 0, 0): wall, (0, 1, 0): top})))

# screenshots: an older mod would put other players' chat into the picture
raw_calls = []
server.mod_tool_raw = lambda name, args=None, timeout=0: raw_calls.append((name, args)) or {"content": []}
screenshot_props = {"camera": {}, "hide_gui": {}}
server.http_rpc = lambda method, params=None, timeout=0: {"tools": [
    {"name": "take_screenshot", "inputSchema": {"properties": screenshot_props}},
    *[{"name": n} for n in mod_tools]]}
mod_tools[:] = ["check_walkability"]
for label, arguments in (("plain", {}), ("hide_gui", {"hide_gui": True}),
                         ("camera", {"camera": {"pos": [0, 0, 0], "look_at": [1, 0, 0]}})):
    raw_calls.clear()
    try:
        server.t_screenshot(arguments)
        check(f"old mod: {label} screenshot is refused", False, "no error")
    except server.ToolInput:
        check(f"old mod: {label} screenshot is refused and none is taken", not raw_calls, raw_calls)
screenshot_props["include_gui"] = {}
raw_calls.clear()
server.t_screenshot({})
check("new mod: a clean screenshot is taken without the interface", raw_calls and "include_gui" not in raw_calls[0][1], raw_calls)

# light: real values, hidden spots, lamp budget
report = {"roofed_floor_cells": 600, "dark_roofed_count": 40, "dark_open_count": 2, "visible_lamps": 31,
          "dark_roofed": [[x, 1, z] for x in range(0, 20, 2) for z in range(0, 8, 2)]}
text = server.format_light(report)
check("the light report suggests few hidden spots", 0 < len(server.suggest_hidden_lights(report["dark_roofed"])) <= 4, text)
check("the light report flags too many lamps", "too many visible lamps: 31, decoration budget about 14" in text, text)
check("no dark cell and few lamps: nothing is asked for",
      "hide a light" not in server.format_light({"roofed_floor_cells": 600, "visible_lamps": 8})
      and "too many" not in server.format_light({"roofed_floor_cells": 600, "visible_lamps": 8}))
hall = {(x, y, z): ("minecraft:stone" if y in (0, 4) else "minecraft:air") for x in range(12) for y in range(5) for z in range(12)}
hall[(6, 3, 6)] = "minecraft:lantern[hanging=true]"
check("offline: one lamp in a small hall is enough, no complaint",
      not any("lamp" in w or "no light" in w for w in server.design.lint(hall)), server.design.lint(hall))
for x in range(1, 12, 2):
    for z in range(1, 12, 2):
        hall[(x, 3, z)] = "minecraft:lantern[hanging=true]"
check("offline: a grid of lamps is called out", any("too many visible lamps" in w for w in server.design.lint(hall)))

# saved blueprints keep one character per block, however many states there are
many = {"origin": [0, 0, 0], "size": [100, 1, 1],
        "palette": [{"index": i, "state": f"minecraft:block_{i}"} for i in range(100)],
        "layers": [[" ".join(str(i) for i in range(100))]]}
saved = server.blueprint_from_scan(many)
check("100 states are saved with single characters",
      len(saved["layers"][0][0]) == 100 and all(saved["palette"][c] == f"minecraft:block_{i}"
                                                for i, c in enumerate(saved["layers"][0][0])), saved["layers"][0][0][:20])

slices = list(server.scan_slices([0, 0, 0], [47, 19, 51], 32768))
cells = {(x, y, z) for a, b in slices for x in range(a[0], b[0] + 1) for y in range(a[1], b[1] + 1) for z in range(a[2], b[2] + 1)}
check("a large region is scanned in slices that cover it exactly once",
      len(cells) == 48 * 20 * 52 == sum((b[0] - a[0] + 1) * (b[1] - a[1] + 1) * (b[2] - a[2] + 1) for a, b in slices)
      and all((b[0] - a[0] + 1) * (b[1] - a[1] + 1) * (b[2] - a[2] + 1) <= 32768 for a, b in slices), len(slices))


def fake_scan(name, args=None, timeout=0):
    a, b = args["from"], args["to"]
    row = " ".join("0" for _ in range(b[0] - a[0] + 1))
    return {"origin": a, "size": [b[i] - a[i] + 1 for i in range(3)], "palette": [{"index": 0, "state": "minecraft:stone"}],
            "layers": [[row for _ in range(b[2] - a[2] + 1)] for _ in range(b[1] - a[1] + 1)]}


server.mod_tool = fake_scan
server.load_blueprint = lambda path: {"name": "t", "palette": {"#": "minecraft:stone"}, "layers": [["# "]]}
plain = server.t_verify({"blueprint_file": "t", "from": [0, 0, 0]})
strict = server.t_verify({"blueprint_file": "t", "from": [0, 0, 0], "strict_empty": True})
check("verify works without a stored size", "OK: region matches" in plain, plain)
check("strict_empty reports a block in a blank cell", "extra=1" in strict, strict)
server.mod_tool = fake_tool

# double doors: seen walking in (facing), the left leaf hinges left and the right leaf right
def door(facing, hinge, half="lower"):
    return f"minecraft:spruce_door[facing={facing},half={half},hinge={hinge}]"


wrong = {(0, 0, 0): door("west", "left"), (0, 0, 1): door("west", "right")}  # the library's upper door
fixed, notes = server.design.pair_doors(wrong)
check("offline: the library's swapped pair is corrected",
      "hinge=right" in fixed[(0, 0, 0)] and "hinge=left" in fixed[(0, 0, 1)] and len(notes) == 2, fixed)
right = {(0, 0, 0): door("west", "right"), (0, 0, 1): door("west", "left")}
check("offline: a correct pair is left alone", not server.design.door_hinge_findings(right))
check("offline: a single door, a triple and doors facing apart are left alone",
      not server.design.door_hinge_findings({(0, 0, 0): door("south", "right")})
      and not server.design.door_hinge_findings({(x, 0, 0): door("south", "right") for x in range(3)})
      and not server.design.door_hinge_findings({(0, 0, 0): door("south", "left"), (1, 0, 0): door("north", "left")}))
sent.clear()
server.t_place({"blocks": [[0, 0, 0, door("west", "left")], [0, 0, 1, door("west", "right")]], "gap_fix": "off"})
check("place pairs the hinges even with gap_fix=off", "hinge=right" in sent[0][1]["blocks"][0][3], sent[0][1])
sent.clear()
server.t_place({"blocks": [[0, 0, 0, door("west", "left")], [0, 0, 1, door("west", "right")]], "auto_connect": False})
check("auto_connect=false keeps the hinges as written", "hinge=left" in sent[0][1]["blocks"][0][3], sent[0][1])

# stairs: the same scenes as the mod's harness, facing all four ways. u runs sideways, d away from the viewer.
AROUND = ["north", "east", "south", "west"]


def scene(ahead, cells):
    """cells: {(u, y, d): state}; {ahead}/{back}/{left}/{right} in a state are turned with the scene. The
    floor and the air above it are part of the scene, so every cell the rules ask about is known."""
    turn = AROUND.index(ahead)
    words = {name: AROUND[(turn + k) % 4] for k, name in enumerate(["ahead", "right", "back", "left"])}
    step = server.design.DIRS

    def at(u, y, d):
        a, r = step[ahead], step[words["right"]]
        return (a[0] * d + r[0] * u, y, a[2] * d + r[2] * u)

    grid = {at(u, y, d): "minecraft:stone" if y == -1 else "minecraft:air"
            for u in range(-6, 9) for y in range(-1, 10) for d in range(-8, 11)}
    grid.update({at(*pos): "minecraft:" + state.format(**words) for pos, state in cells.items()})
    return grid, at, words


def stair(way):
    return "spruce_stairs[facing={%s},half=bottom]" % way


def raised(width, depth, facing="back", top="stone_bricks"):
    cells = {(u, 0, 0): stair(facing) for u in range(width)}
    cells.update({(u, 0, d): top for u in range(width) for d in range(1, depth + 1)})
    return cells


def every_way(name, cells, verdict):
    failed = []
    for ahead in AROUND:
        grid, at, words = scene(ahead, cells)
        problem = verdict(grid, at, words)
        if problem is not None:
            failed.append(f"{ahead}: {problem}")
    check(f"offline stairs: {name} (four directions)", not failed, failed[:2])


def expect(certain=0, warn=0):
    def verdict(grid, at, words):
        found = server.design.stair_findings(grid)
        got = (sum(len(r[0]) for r in found if r[2]), sum(len(r[0]) for r in found if not r[2]))
        return None if got == (certain, warn) else f"certain/warn {got}: {found}"
    return verdict


def turned_to(positions, way):
    def verdict(grid, at, words):
        fixed, notes = server.design.auto_fix(grid)
        wrong = [fixed[at(*p)] for p in positions if f"facing={words[way]}" not in fixed[at(*p)]]
        return None if not wrong else f"{wrong} {notes}"
    return verdict


for width in (1, 2, 3):
    every_way(f"a backwards step, {width} wide, is certain", raised(width, 4), expect(certain=width))
    every_way(f"and is turned, {width} wide", raised(width, 4), turned_to([(u, 0, 0) for u in range(width)], "ahead"))
    every_way(f"a correct step is silent, {width} wide", raised(width, 4, "ahead"), expect())
every_way("a short landing only warns", raised(2, 2), expect(warn=2))
for length in (2, 3, 6):
    flight = {(0, k, k): stair("back") for k in range(length)}
    flight.update({(0, y, k): "stone_bricks" for k in range(length) for y in range(k)})
    every_way(f"every step of a backwards flight is turned, length {length}", flight,
              turned_to([(0, k, k) for k in range(length)], "ahead"))
    good = {pos: state.replace("{back}", "{ahead}") for pos, state in flight.items()}
    every_way(f"a correct flight is left alone, length {length}", good,
              lambda grid, at, words: None if not [n for n in server.design.auto_fix(grid)[1] if n.startswith("stairs")]
              else server.design.auto_fix(grid)[1])
table = {(0, 0, 0): "oak_fence", (0, 1, 0): "spruce_pressure_plate", (0, 0, -1): stair("ahead"), (0, 0, 1): stair("back")}
every_way("chairs with their backs to a table are certain", table, expect(certain=2))
every_way("chairs facing a table are silent", {**table, (0, 0, -1): stair("back"), (0, 0, 1): stair("ahead")}, expect())
every_way("two chairs backing onto a slab table warn",
          {(0, 0, 0): "spruce_slab[type=top]", (0, 0, -1): stair("ahead"), (0, 0, 1): stair("back")}, expect(warn=2))
every_way("a bench against a railing is silent",
          {**{(u, 0, 1): "oak_fence" for u in range(4)}, **{(u, 0, 0): stair("ahead") for u in range(4)}}, expect())
quiet = {
    "a one deep counter": raised(3, 1, top="dark_oak_planks"),
    "a desk against a wall": {**raised(1, 1), **{(0, y, 2): "stone_bricks" for y in range(4)}},
    "a long slab table": raised(2, 4, top="spruce_slab[type=top]"),
    "a long row of crafting tables": raised(1, 4, top="crafting_table"),
    "a table with chairs on both sides": {**raised(2, 2), (0, 0, 3): stair("ahead"), (1, 0, 3): stair("ahead")},
    "a big table with chairs on both sides": {**raised(2, 3), (0, 0, 4): stair("ahead"), (1, 0, 4): stair("ahead")},
    "a bench with armrests before a stage": {**raised(3, 4), (-1, 0, 0): "spruce_trapdoor[facing={left},open=true]",
                                             (3, 0, 0): "spruce_trapdoor[facing={right},open=true]"},
    "rows of seats before a stage": {**raised(3, 4), **{(u, 0, -2): stair("back") for u in range(3)}},
    "a free standing bench": {(0, 0, 0): stair("ahead"), (1, 0, 0): stair("ahead")},
    "a flower bed edged with stairs": {**raised(3, 4, top="dirt"),
                                       **{(u, 1, d): "poppy" for u in range(3) for d in range(1, 5)}},
    "eaves round a flat roof": {**{(u, 4, 0): stair("back") for u in range(4)},
                                **{(u, 4, d): "spruce_planks" for u in range(4) for d in range(1, 5)}},
    "a plinth along a wall": {**{(u, 0, 0): stair("ahead") for u in range(4)},
                              **{(u, y, 1): "stone_bricks" for u in range(4) for y in range(4)}},
}
for label, cells in quiet.items():
    every_way(f"{label} is silent", cells, expect())
grid, at, words = scene("north", raised(2, 4))
check("auto_fix with stairs off keeps every stair", server.design.auto_fix(grid, stairs=False)[0] == grid)
check("preview and check name a backwards step",
      any("faces away from it" in w for w in server.design.lint(grid, lighting=False)),
      server.design.lint(grid, lighting=False))

# the air a blueprint writes above a door
bp = {(0, 0, 0): door("north", "left"), (0, 1, 0): "minecraft:air"}
fixed, notes = server.design.auto_fix(bp)
check("auto_fix writes the upper half into the air above a door",
      "half=upper" in fixed[(0, 1, 0)] and "facing=north" in fixed[(0, 1, 0)] and len(notes) == 1, (fixed, notes))
check("an unknown cell above a door is left to the mod", (0, 1, 0) not in server.design.auto_fix({(0, 0, 0): door("north", "left")})[0])
report = server.format_checks({"incomplete_parts": ["[0, 0, 0] x"], "stair_fixes": ["[1, 2, 3] y"], "stair_fix_count": 1,
                               "seats": ["3 seat(s) at z"]})
check("the new report fields are shown", any("INCOMPLETE" in line for line in report)
      and any("stair_fix=off" in line for line in report) and any("BACK REST" in line for line in report), report)

names = {t["name"] for t in server.TOOLS}
check("walk, protect and window are offered", {"walk", "protect", "window"} <= names, names)

# format_issues loud banner for critical window/wall/support issues
banner = server.format_issues([{"kind": "see-through", "pos": [1, 2, 3], "block": "minecraft:glass", "message": "hole"}])
check("format_issues marks see-through as BUILD NOT FINISHED", "BUILD NOT FINISHED" in banner, banner)

# offline design.lint() window/wall-hole rules
arch_wall = {(x, y, 0): "minecraft:bricks" for x in range(5) for y in range(4)}
arch_wall[(1, 1, 0)] = "minecraft:glass_pane"
arch_wall[(2, 1, 0)] = "minecraft:glass_pane"
arch_wall[(3, 1, 0)] = "minecraft:glass_pane"
arch_wall[(1, 2, 0)] = "minecraft:sandstone_stairs[facing=west,half=top]"
arch_wall[(2, 2, 0)] = "minecraft:glass"
arch_wall[(3, 2, 0)] = "minecraft:sandstone_stairs[facing=east,half=top]"
arch_notes = server.design.lint(arch_wall, assume_air=True, lighting=False)
check("offline lint catches mixed glass_pane + full glass",
      any("mixes" in n for n in arch_notes), arch_notes)
check("offline lint catches arch cutout beside glass in 1-block wall",
      any("window/arch cutout" in n for n in arch_notes), arch_notes)

rosette = {(x, y, 0): "minecraft:bricks" for x in range(5) for y in range(5)}
rosette[(1, 2, 0)] = "minecraft:sandstone_slab[type=bottom]"
rosette[(2, 2, 0)] = "minecraft:ochre_froglight"
rosette[(3, 2, 0)] = "minecraft:sandstone_slab[type=bottom]"
rosette_notes = server.design.lint(rosette, assume_air=True, lighting=False)
check("offline lint catches embedded slab/stair slit in 1-block wall",
      any("through-wall hole" in n for n in rosette_notes), rosette_notes)

# backed rosette should be clean
rosette_backed = dict(rosette)
for x in range(1, 4):
    rosette_backed[(x, 2, 1)] = "minecraft:bricks"
check("offline lint is silent when backing layer is present",
      not any("through-wall hole" in n for n in server.design.lint(rosette_backed, assume_air=True, lighting=False)))

door_pane = {(x, y, 0): "minecraft:bricks" for x in range(4) for y in range(3)}
door_pane[(1, 0, 0)] = "minecraft:glass_pane"
door_pane[(1, 1, 0)] = "minecraft:glass_pane"
door_pane[(2, 0, 0)] = "minecraft:dark_oak_door[facing=north,half=lower]"
check("offline lint catches glass_pane beside a door",
      any("beside a door" in n for n in server.design.lint(door_pane, assume_air=True, lighting=False)),
      server.design.lint(door_pane, assume_air=True, lighting=False))

# build_tiles preserves support_issues & runs post-build check_support
orig_mod_tool = server.mod_tool
def fake_tile_tool(name, args=None, timeout=0):
    sent.append((name, args))
    if name == "check_support":
        return {"support_issues": [{"kind": "see-through", "pos": [2, 3, 0], "block": "minecraft:glass", "message": "post-build hole"}]}
    if name == "scan_region":
        return {"origin": [0, 0, 0], "size": [1, 1, 1], "palette": [{"index": 0, "state": "minecraft:stone"}], "layers": [["0"]]}
    if name == "check_light":
        return {"roofed_floor_cells": 0, "dark_roofed_count": 0, "dark_open_count": 0, "visible_lamps": 0, "floor_cells": 0}
    return {"state": "done", "job_id": 1, "commands_sent": 1, "commands_total": 1, "succeeded": 1, "failed": 0,
            "glazing_fixes": ["[1, 2, 0] sealed"], "glazing_fix_count": 1}

server.mod_tool = fake_tile_tool
mod_tools[:] = ["place_blueprint", "check_support", "check_light", "scan_region", "build_window"]
sent.clear()
tile_bp = {"palette": {"#": "minecraft:stone"}, "layers": [["#"], ["#"]], "origin": [0, 0, 0]}
tile_text, tile_done = server.build_tiles(tile_bp, [0, 0, 0], "none", 1, 30)
check("build_tiles surfaces glazing_fixes and post-build support_issues",
      tile_done and "arched windows sealed" in tile_text and "BUILD NOT FINISHED" in tile_text, tile_text)

sent.clear()
chk_text = server.t_check({"from": [0, 0, 0], "to": [0, 0, 0]})
check("t_check invokes check_support and reports BUILD NOT FINISHED",
      any(n == "check_support" for n, _ in sent) and "BUILD NOT FINISHED" in chk_text, chk_text)

sent.clear()
server.t_window({"from": [1, 1, 0], "to": [3, 3, 0], "facing": "north", "style": "arched"})
check("t_window forwards to build_window", sent and sent[0][0] == "build_window", sent)

mod_tools.remove("build_window")
sent.clear()
try:
    server.t_window({"from": [1, 1, 0], "to": [3, 3, 0], "facing": "north"})
    check("old mod: window is refused", False, "no error")
except server.ToolInput:
    check("old mod: window is refused without sending", not sent, sent)
server.mod_tool = orig_mod_tool

# Thin blocks (mod 0.6.0): options reach the mod, fixes and the new issue kinds are shown.
server.mod_tool = fake_tool
mod_tools.append("check_walkability")
sent.clear()
replies = []
real_send = server.send_result
server.send_result = lambda rid, result: replies.append(result)
server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
    "name": "fill", "arguments": {**fill, "corner_fix": "off", "doorway_fix": "off", "gap_fix": "off"}}})
server.send_result = real_send
check("a model cannot switch off corner or doorway fixes, other options still pass",
      sent and "corner_fix" not in sent[-1][1] and "doorway_fix" not in sent[-1][1] and sent[-1][1].get("gap_fix") == "off",
      (sent, replies))
check("no tool offers corner_fix or doorway_fix",
      not any(k in t["inputSchema"]["properties"] for t in server.TOOLS for k in ("corner_fix", "doorway_fix")))

quoted = server.blueprint_from_args({"palette": {'"."': "minecraft:air", "'#'": "minecraft:stone", "o": "minecraft:glass"},
                                     "layers": [[".#o"]]})
check("quoted palette keys are read as the character", sorted(quoted["palette"]) == ["#", ".", "o"], quoted["palette"])
try:
    server.blueprint_from_args({"palette": {"#": "minecraft:stone", '"#"': "minecraft:dirt"}, "layers": [["#"]]})
    check("a character defined twice differently is refused", False, "no error")
except server.ToolInput:
    check("a character defined twice differently is refused", True)

shown = "\n".join(server.format_thin_fixes({"corner_fixes": ["[1, 0, 1] added x"], "doorway_fixes": ["[0, 2, 0] y"]}))
check("corner and doorway fixes are listed", "[1, 0, 1] added x" in shown and "[0, 2, 0] y" in shown, shown)
for kind in ("doorway", "disconnected"):
    text = server.format_issues([{"kind": kind, "pos": [0, 0, 0], "block": "minecraft:iron_bars", "message": "m"}])
    check(f"a '{kind}' issue means the build is not finished", "BUILD NOT FINISHED" in text, text)

circle = {"center": [0, 0, 0], "radius": 6, "block": "minecraft:oak_fence"}
sent.clear()
try:
    server.t_fence(circle)
    check("old mod: a circle is refused", False, "no error")
except server.ToolInput:
    check("old mod: a circle is refused without sending", not sent, sent)

server.http_rpc = lambda method, params=None, timeout=0: {"tools": [
    {"name": "check_walkability"},
    {"name": "build_fence", "inputSchema": {"properties": {"center": {}, "radius": {}}}}]}
sent.clear()
server.t_fence({**circle, "start_angle": 270, "end_angle": 90})
check("a circle is forwarded to build_fence with its angles",
      sent and sent[0][0] == "build_fence" and sent[0][1]["radius"] == 6 and sent[0][1]["end_angle"] == 90, sent)
server.mod_tool = orig_mod_tool
server.http_rpc = fake_rpc

print(f"{failures} failure(s)")
sys.exit(1 if failures else 0)
