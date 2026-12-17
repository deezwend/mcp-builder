"""In-game checks for the safety features of MCP Builder 0.9.0, against the separate development client.

    cd mod; ./gradlew runTestClient      # opens the flat world "mcptest" with its MCP port at 25591
    python tools/ingame_safety_test.py

It talks to port 25591 only and refuses to run on a multiplayer server. It builds in the air of the test world,
changes dimension on purpose and leaves test blocks behind: never point it at a world you care about.
"""
import json
import os
import pathlib
import sys
import tempfile
import threading
import time
import urllib.request

sys.dont_write_bytecode = True
URL = "http://127.0.0.1:25591/mcp"
os.environ["MCPBUILDER_URL"] = URL
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "mcp-server"))
import server  # noqa: E402

failures = 0


class ToolError(Exception):
    pass


def call(name, **args):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": name, "arguments": args}}).encode()
    request = urllib.request.Request(URL, body, {"Content-Type": "application/json",
                                                 "Accept": "application/json, text/event-stream"})
    with urllib.request.urlopen(request, timeout=150) as response:
        reply = json.loads(response.read())
    result = reply.get("result") or {}
    text = "".join(c.get("text", "") for c in result.get("content") or [])
    if reply.get("error") or result.get("isError"):
        raise ToolError(text or str(reply.get("error")))
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def refused(name, **args):
    """The error text of a call that must fail, or '' when it went through."""
    try:
        call(name, **args)
    except ToolError as exc:
        return str(exc)
    return ""


def check(name, ok, detail=""):
    global failures
    failures += 0 if ok else 1
    print(("  ok    " if ok else "  FAIL  ") + name + ("" if ok else f"  ->  {detail}"), flush=True)


def command(text):
    result = call("run_command", command=text)
    time.sleep(0.3)
    return result


def place(blocks, **options):
    result = call("place_blocks", blocks=blocks, **options)
    time.sleep(1.2)
    return result


def state(pos):
    return call("inspect_block", pos=pos)["state"]


def nbt(pos):
    return call("inspect_nbt", pos=pos)["nbt"]


def undo(**options):
    result = call("undo", **options)
    time.sleep(1.5)
    return result


def history():
    return [e["undo_id"] for e in call("undo", list=True)["history"]]


def containers():
    print("containers with items")
    at = [2, 100, 2]
    place([[*at, "minecraft:chest"]])
    command('data merge block 2 100 2 {Items:[{Slot:0b,id:"minecraft:diamond",count:7}]}')
    error = refused("place_blocks", blocks=[[*at, "minecraft:stone"]])
    check("place over a full chest is refused", "with items in them" in error, error)
    error = refused("fill", **{"from": [1, 100, 1], "to": [3, 101, 3], "state": "minecraft:air"})
    check("fill over a full chest is refused", "with items in them" in error, error)
    error = refused("run_command", command="setblock 2 100 2 minecraft:stone")
    check("a raw setblock over it is refused", "with items in them" in error, error)
    time.sleep(1)
    check("the chest still has its diamonds", nbt(at).get("Items"), nbt(at))
    place([[*at, "minecraft:stone"]], allow_container_loss=True)
    check("allow_container_loss replaces it", state(at) == "minecraft:stone", state(at))
    undo()
    time.sleep(1)
    items = nbt(at).get("Items") or []
    check("undo brings the chest back with its diamonds", items and items[0]["id"] == "minecraft:diamond"
          and items[0]["count"] == 7, items)
    command("data remove block 2 100 2 Items")
    check("an empty chest is replaced without asking", not refused("place_blocks", blocks=[[*at, "minecraft:stone"]]))
    time.sleep(1.2)


def refilled_chest():
    """Use an empty cell on the development server and remove only the test items."""
    at = [12, 148, 40]
    assert not call("get_player_info").get("multiplayer") and state(at) == "minecraft:air"
    command("setblock 12 148 40 minecraft:chest[facing=north]")
    original = state(at)
    command('data merge block 12 148 40 {Items:[{Slot:0b,id:"minecraft:diamond",count:7}]}')
    assert nbt(at)["Items"][0]["count"] == 7
    place([[*at, "minecraft:stone"]], allow_container_loss=True)
    assert state(at) == "minecraft:stone"
    op = history()[0]
    command("setblock 12 148 40 minecraft:chest[facing=north]")
    command('data merge block 12 148 40 {Items:[{Slot:0b,id:"minecraft:emerald",count:3}]}')
    assert state(at) == original and history()[0] == op
    report = call("undo_conflict_report", id=op)
    check("preview detects refilled chest", "container_with_items" in json.dumps(report), report)
    error = refused("undo", id=op)
    check("undo refuses an identical but refilled chest", "with items in them" in error, error)
    time.sleep(1)
    item = nbt(at)["Items"][0]
    check("new inventory and history preserved", item["id"] == "minecraft:emerald" and item["count"] == 3
          and history()[0] == op, item)
    if failures:
        return
    command("data remove block 12 148 40 Items")
    undo(id=op)
    item = nbt(at)["Items"][0]
    check("emptying it allows original contents to return", item["id"] == "minecraft:diamond"
          and item["count"] == 7, item)
    if not failures:
        command("data remove block 12 148 40 Items")
        command("setblock 12 148 40 minecraft:air")
        assert state(at) == "minecraft:air"


def changed_blocks():
    print("undo after the player built on top")
    row = [[x, 100, 8, "minecraft:stone"] for x in range(2, 5)]
    command("fill 2 100 8 4 100 8 minecraft:air")  # an earlier run leaves its gold block here
    time.sleep(1)
    place(row)
    before = history()
    command("setblock 3 100 8 minecraft:gold_block")
    time.sleep(1)
    error = refused("undo")
    check("undo is refused and names the block", "gold_block" in error, error)
    check("the history is unchanged", history() == before, history())
    check("nothing was touched", state([2, 100, 8]) == "minecraft:stone", state([2, 100, 8]))
    undo(changed="keep")
    check("changed=keep removes ours", state([2, 100, 8]) == "minecraft:air" and state([4, 100, 8]) == "minecraft:air")
    check("changed=keep leaves theirs", state([3, 100, 8]) == "minecraft:gold_block", state([3, 100, 8]))


def summons():
    print("summon undo")
    result = command("summon minecraft:armor_stand 6.5 101 14.5 {NoGravity:1b}")
    check("a summon gets an undo id", result.get("undo_id") is not None, result)

    def stands():
        scan = call("scan_region", **{"from": [4, 99, 12], "to": [9, 104, 17]})
        return [e for e in scan["entities"] if e["type"] == "minecraft:armor_stand"]

    check("the armor stand is there", len(stands()) == 1, stands())
    undo()
    time.sleep(1.5)
    check("undo removes the armor stand", not stands(), stands())


def block_data():
    print("sign text, banner patterns, chest items")
    place([[2, 100, 20, "minecraft:oak_sign"], [4, 100, 20, "minecraft:white_banner"], [6, 100, 20, "minecraft:barrel"]])
    command('data merge block 2 100 20 {front_text:{messages:["Kuruyemis","Bereket","acik",""]}}')
    command('data merge block 4 100 20 {patterns:[{color:"red",pattern:"minecraft:cross"}]}')
    command('data merge block 6 100 20 {Items:[{Slot:3b,id:"minecraft:apple",count:5}]}')
    time.sleep(1.5)
    with tempfile.TemporaryDirectory() as folder:
        path = str(pathlib.Path(folder) / "shop.json")
        text = server.t_scan({"from": [2, 100, 20], "to": [6, 100, 20], "save_blueprint": path})
        check("scan saves block data for all three", "block data saved for 3" in text, text)
        text = server.t_build({"blueprint_file": path, "origin": [2, 100, 26], "auto_fix": False})
        check("build writes the block data", "block data for 3" in text, text)
    time.sleep(4)
    check("the copied sign has its text", "Bereket" in json.dumps(nbt([2, 100, 26])), nbt([2, 100, 26]))
    check("the copied banner has its pattern", "cross" in json.dumps(nbt([4, 100, 26])), nbt([4, 100, 26]))
    check("the copied barrel has its apples", "apple" in json.dumps(nbt([6, 100, 26])), nbt([6, 100, 26]))
    place([[2, 100, 20, "minecraft:stone"]])
    undo()
    time.sleep(2)
    check("undo gives an overwritten sign its text back", "Bereket" in json.dumps(nbt([2, 100, 20])), nbt([2, 100, 20]))


def corridor(z, facing):
    blocks = []
    for x in range(0, 13):
        for y in range(99, 103):
            for dz in (-1, 0, 1):
                inside = dz == 0 and y in (100, 101)
                blocks.append([x, y, z + dz, "minecraft:air" if inside else "minecraft:stone"])
    place(blocks)
    if facing:
        place([[6, 100, z, f"minecraft:oak_door[facing={facing},half=lower]"]])
    time.sleep(1)
    return call("check_walkability", start=[1, 100, z], targets=[[11, 100, z]], both_ways=False,
                **{"from": [0, 99, z - 1], "to": [12, 102, z + 1]})


def walking():
    print("doors and entities on the way")
    check("a door that faces along the corridor is passable", corridor(34, "east")["all_reached"])
    report = corridor(40, "north")
    check("a sideways door is reported as blocking", not report["all_reached"] and "oak_door (opened" in json.dumps(report), report)
    support = call("check_support", **{"from": [5, 99, 39], "to": [7, 102, 41]})
    check("check_support calls it sideways", "sideways" in json.dumps(support), support)
    check("the bare corridor is passable", corridor(46, None)["all_reached"])
    command("summon minecraft:shulker 6.5 100 46.5 {NoAI:1b}")
    command("difficulty peaceful")
    time.sleep(1.5)
    scan = call("scan_region", **{"from": [5, 99, 45], "to": [7, 102, 47]})
    if any(e["type"] == "minecraft:shulker" for e in scan["entities"]):
        report = call("check_walkability", start=[1, 100, 46], targets=[[11, 100, 46]], both_ways=False,
                      **{"from": [0, 99, 45], "to": [12, 102, 47]})
        check("an entity with collision blocks the corridor", not report["all_reached"] and "(entity)" in json.dumps(report), report)
        undo()
    else:
        print("  skip  no shulker in this difficulty")


def aging():
    print("blocks that change over time")
    place([[2, 108, 52, "minecraft:oak_leaves"], [4, 108, 52, "minecraft:oak_leaves[persistent=true]"],
           [6, 108, 52, "minecraft:copper_block"]])
    time.sleep(2)
    text = server.t_check({"from": [1, 107, 51], "to": [7, 109, 53]})
    check("check warns about the loose leaves only", "1 leaves will decay" in text, text)
    check("check warns about unwaxed copper", "not waxed" in text, text)


def redstone():
    print("circuit model against the game")
    cases = [
        ("dust climbing one block", 58,
         {(3, 100): "minecraft:redstone_wire", (4, 100): "minecraft:stone", (4, 101): "minecraft:redstone_wire",
          (5, 100): "minecraft:stone", (5, 101): "minecraft:redstone_lamp"}, (5, 101)),
        ("repeater into a block with a lamp behind it", 64,
         {(3, 100): "minecraft:repeater[facing=west]", (4, 100): "minecraft:stone", (5, 100): "minecraft:redstone_lamp"}, (5, 100)),
        ("block above the dust cuts the climb", 70,
         {(3, 100): "minecraft:redstone_wire", (3, 101): "minecraft:stone", (4, 100): "minecraft:stone",
          (4, 101): "minecraft:redstone_wire", (5, 100): "minecraft:stone", (5, 101): "minecraft:redstone_lamp"}, (5, 101)),
    ]
    for name, z, cells, lamp in cases:
        place([[x, 99, z, "minecraft:smooth_stone"] for x in range(1, 7)])
        place([[x, y, z, s] for (x, y), s in cells.items()])
        place([[2, 100, z, "minecraft:redstone_block"]])
        time.sleep(2)
        game = "lit=true" in state([lamp[0], lamp[1], z])
        sim = json.loads(server.TOOL_MAP["simulate_redstone"]["handler"](
            {"from": [1, 98, z - 1], "to": [7, 103, z + 1], "ticks": 60}))
        final = {tuple(row[0]): row[2] for row in sim["state_pos_initial_final"]["examples"]}
        model = final.get((lamp[0], lamp[1], z), 0) > 0
        check(f"{name}: game {'lit' if game else 'dark'}, model {'lit' if model else 'dark'}", game == model, sim)


def dimensions():
    print("changing dimension in the middle of things")
    place([[2, 100, 80, "minecraft:stone"]])
    before = history()
    command("execute in minecraft:the_nether run tp @s 0 120 0")
    time.sleep(6)
    error = refused("undo")
    check("undo from the nether is refused", "belongs to" in error, error)
    check("and the history still has the entry", history() == before, history())
    command("execute in minecraft:overworld run tp @s 8 112 40")
    time.sleep(6)
    undo()
    check("back in the overworld the same undo works", state([2, 100, 80]) == "minecraft:air", state([2, 100, 80]))

    wool = ("minecraft:lime_wool", "minecraft:magenta_wool")
    blocks = [[x, 104, z, wool[(x + z) % 2]] for x in range(0, 30) for z in range(0, 30)]
    result = {}

    def build():
        try:
            result["value"] = call("place_blocks", blocks=blocks)
        except ToolError as exc:
            result["error"] = str(exc)

    thread = threading.Thread(target=build)
    thread.start()
    time.sleep(6)
    command("execute in minecraft:the_nether run tp @s 8 120 8")
    thread.join(120)
    value = result.get("value") or {}
    check("a running build is cancelled when the player leaves", "changed dimension" in str(value.get("state")), result)
    check("only part of it was sent", 0 < value.get("commands_sent", 0) < value.get("commands_total", 0), value)
    time.sleep(6)
    scan = call("scan_region", **{"from": [0, 104, 0], "to": [29, 104, 29], "include_tags": False, "include_entities": False})
    check("none of it was built in the nether", "wool" not in json.dumps(scan["palette"]), scan["palette"])
    command("execute in minecraft:overworld run tp @s 8 112 40")
    time.sleep(6)


def main():
    info = call("get_player_info")
    if info.get("multiplayer"):
        sys.exit("This is a multiplayer server. Run it against the development test client.")
    command("gamemode creative")
    command("execute in minecraft:overworld run tp @s 8 112 40")
    time.sleep(5)
    command("forceload add 0 0 31 95")
    time.sleep(3)
    call("protect_area", action="clear")
    only = sys.argv[1:]
    for part in (containers, refilled_chest, changed_blocks, summons, block_data, walking, aging, redstone, dimensions):
        if not only or part.__name__ in only:
            part()
    print(f"{failures} failure(s)")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
