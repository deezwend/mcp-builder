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
check("the change is reported", "gaps closed before sending (2" in text, text)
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

names = {t["name"] for t in server.TOOLS}
check("walk and protect are offered", {"walk", "protect"} <= names, names)

print(f"{failures} failure(s)")
sys.exit(1 if failures else 0)
