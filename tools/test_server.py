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

names = {t["name"] for t in server.TOOLS}
check("walk and protect are offered", {"walk", "protect"} <= names, names)

print(f"{failures} failure(s)")
sys.exit(1 if failures else 0)
