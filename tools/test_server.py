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

names = {t["name"] for t in server.TOOLS}
check("walk and protect are offered", {"walk", "protect"} <= names, names)

print(f"{failures} failure(s)")
sys.exit(1 if failures else 0)
