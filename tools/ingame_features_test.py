"""In-game checks for the features of MCP Builder 0.10.0, against the separate development client.

    cd mod; ./gradlew runTestClient                      # flat world "mcptest", MCP port 25591
    python tools/ingame_features_test.py                 # everything except the restart
    python tools/ingame_features_test.py before_restart  # then close the test client, start it again, and
    python tools/ingame_features_test.py after_restart   # check that the undo history is still there

Like ingame_safety_test.py it talks to port 25591 only and leaves test blocks behind.
"""
import base64
import pathlib
import sys
import tempfile
import time

sys.dont_write_bytecode = True
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import ingame_safety_test as game  # noqa: E402
from ingame_safety_test import call, check, command, nbt, place, refused, state, undo  # noqa: E402

server = game.server
MARKER = pathlib.Path(tempfile.gettempdir()) / "mcpbuilder-restart-test.txt"
PICTURES = pathlib.Path(tempfile.gettempdir()) / "mcpbuilder-feature-test"


def displays_in(a, b):
    scan = call("scan_region", **{"from": a, "to": b})
    return [e for e in scan["entities"] if e["type"].endswith("_display")]


def save_picture(name, content):
    image = next(c for c in content if c.get("type") == "image")
    PICTURES.mkdir(exist_ok=True)
    path = PICTURES / f"{name}.png"
    path.write_bytes(base64.b64decode(image["data"]))
    print(f"        picture: {path}")


def guard():
    print("commands that would disconnect the player")
    error = refused("run_command", command="say " + "a" * 300)
    check("a 304 character command is not sent", "disconnects the player" in error, error)
    error = refused("run_command", command="say §cred")
    check("a section sign is not sent", "section sign" in error, error)
    error = refused("run_command", command="say one\ntwo")
    check("a line break is not sent", "line break" in error, error)
    check("the player is still in the world", call("get_player_info").get("name"))


def placement():
    print("checking builds against the world")
    result = call("place_blocks", blocks=[[x, 100, 100, "minecraft:stone"] for x in range(40, 50)])
    found = result.get("placed_check") or {}
    check("a build that works says so", found.get("checked") == 10 and found.get("wrong") == 0, result)
    text = server.t_place({"blocks": [[44, 112, 104, "minecraft:sand"], [46, 112, 104, "minecraft:stone"]]})
    check("sand that fell away is reported", "NOT FINISHED: 1 of 2" in text and "planned sand" in text, text)
    check("and names the position", "44 112 104" in text, text)


def displays():
    print("display entities")
    place([[x, y, 120, "minecraft:white_concrete"] for x in range(40, 53) for y in range(100, 107)])
    result = call("build_display", tag="skor", displays=[
        {"kind": "text", "text": "GS 5-2", "wall": [46, 104, 120], "face": "south", "height": 1.2, "color": "red",
         "bold": True, "background": "none", "glow": True},
        {"kind": "text", "text": "Bereket Kuruyemis\nher gun taze", "wall": [46, 101, 120], "face": "south",
         "height": 0.45, "max_width": 8, "color": "black", "background": "none"},
        {"kind": "block", "block": "minecraft:gold_block", "at": [41.5, 100.5, 121.6], "size": [0.6, 0.6, 0.6]},
        {"kind": "item", "item": "minecraft:apple", "at": [51.5, 101, 121.4], "size": 0.8},
    ])
    check("four displays are created", len(result.get("displays") or []) == 4 and not result.get("not_seen"), result)
    first = result["displays"][0]
    tag = call("inspect_nbt", uuid=first["uuid"])["nbt"]
    check("the text is what was asked for", "GS 5-2" in str(tag.get("text")), tag)
    scale = tag["transformation"]["scale"][0]
    check("a 1.2 block capital letter is scale 6.857", abs(scale - 6.857) < 0.01, scale)
    check("it stands just in front of the wall", abs(tag["Pos"][2] - 121.03) < 0.01, tag.get("Pos"))
    check("it carries the tag", "skor" in (tag.get("Tags") or []), tag.get("Tags"))
    block = call("inspect_nbt", uuid=result["displays"][2]["uuid"])["nbt"]
    check("the block display shows gold", "gold_block" in str(block.get("block_state")), block)
    second = call("inspect_nbt", uuid=result["displays"][1]["uuid"])["nbt"]
    check("a line break arrives as a line break", "\n" in str(second["text"].get("text", second["text"]) if isinstance(second["text"], dict) else second["text"]), second.get("text"))
    time.sleep(2)
    shot = call_raw("take_screenshot", {"max_width": 900, "camera": {"pos": [46.5, 103.5, 133], "look_at": [46.5, 103, 120], "wait_ticks": 80}})
    save_picture("display_wall", shot)
    undo()
    time.sleep(1.5)
    check("one undo removes all four", not displays_in([38, 98, 119], [54, 108, 124]), displays_in([38, 98, 119], [54, 108, 124]))
    call("build_display", tag="gecici", displays=[{"kind": "text", "text": "sil beni", "at": [46.5, 103, 122.5], "billboard": True}])
    check("a tagged display appears", len(displays_in([38, 98, 119], [54, 108, 124])) == 1)
    call("build_display", remove_tag="gecici")
    time.sleep(2)
    check("remove_tag removes it", not displays_in([38, 98, 119], [54, 108, 124]))
    error = refused("build_display", displays=[{"kind": "text", "text": "ok", "at": [46.5, 103, 122.5]},
                                               {"kind": "item", "item": "minecraft:yok", "at": [46.5, 103, 122.5]}])
    check("a mistake in the second entry creates nothing", "displays[1]" in error, error)
    time.sleep(1.5)
    check("not even the first", not displays_in([38, 98, 119], [54, 108, 124]))


def call_raw(name, args):
    server.load_mod_config(force=True)
    return server.mod_tool_raw(name, args, timeout=60)["content"]


def house():
    """A 7x5x6 hut with a sign, a chest of diamonds, a wall torch and a label."""
    blocks = []
    for x in range(40, 47):
        for z in range(132, 138):
            blocks.append([x, 99, z, "minecraft:oak_planks"])
            for y in range(100, 104):
                edge = x in (40, 46) or z in (132, 137)
                door = z == 137 and x == 43 and y in (100, 101)
                blocks.append([x, y, z, "minecraft:air" if door or not edge and y < 103 else "minecraft:bricks"])
    place(blocks)
    place([[42, 100, 134, "minecraft:chest[facing=south]"], [44, 100, 134, "minecraft:oak_sign"],
           [41, 101, 134, "minecraft:wall_torch[facing=east]"]])
    command('data merge block 42 100 134 {Items:[{Slot:0b,id:"minecraft:diamond",count:7},{Slot:5b,id:"minecraft:apple",count:3}]}')
    command('data merge block 44 100 134 {front_text:{messages:["Hos geldin","",{text:"kafe"},""]}}')
    call("build_display", displays=[{"kind": "text", "text": "KAFE", "at": [43.5, 101.5, 135.5], "height": 0.3}])
    time.sleep(2)


def intact(dz, label):
    items = (nbt([42, 100, 134 + dz]).get("Items") or []) if "chest" in state([42, 100, 134 + dz]) else []
    check(f"{label}: the chest has its diamonds and apples", sorted((i["id"], i["count"]) for i in items) ==
          [("minecraft:apple", 3), ("minecraft:diamond", 7)], items)
    check(f"{label}: the sign has its text", "Hos geldin" in str(nbt([44, 100, 134 + dz])), state([44, 100, 134 + dz]))
    check(f"{label}: the wall torch hangs on its wall", "wall_torch" in state([41, 101, 134 + dz]), state([41, 101, 134 + dz]))
    found = displays_in([40, 99, 132 + dz], [46, 103, 137 + dz])
    check(f"{label}: the label is inside", len(found) == 1, found)


def empty(dz, label):
    scan = call("scan_region", **{"from": [40, 100, 132 + dz], "to": [46, 103, 137 + dz], "include_tags": False})
    solid = [p["state"] for p in scan["palette"] if not p["state"].endswith("air")]
    check(f"{label}: no blocks left", not solid, solid)
    check(f"{label}: no label left", not [e for e in scan["entities"] if e["type"].endswith("_display")], scan["entities"])


def moving():
    print("moving and copying a build")
    command("kill @e[type=minecraft:item]")
    house()
    intact(0, "as built")
    box = {"from": [40, 99, 132], "to": [46, 103, 137]}
    plan = call("move_region", offset=[0, 0, 14], dry_run=True, **box)
    check("dry run reports the plan", plan.get("dry_run") and plan.get("entities") == 1, plan)
    check("dry run changes nothing", "chest" in state([42, 100, 134]))
    result = call("move_region", offset=[0, 0, 14], **box)
    time.sleep(2)
    found = result.get("placed_check") or {}
    check("the move landed", result.get("state") == "done" and found.get("wrong") == 0, result)
    intact(14, "moved")
    empty(0, "old place")
    scan = call("scan_region", **{"from": [36, 98, 128], "to": [50, 106, 156]})
    drops = [e for e in scan["entities"] if e["type"] == "minecraft:item"]
    check("nothing dropped on the floor on the way", not drops, drops)
    undo()
    time.sleep(2)
    intact(0, "after undo")
    empty(14, "destination after undo")

    result = call("move_region", offset=[0, 0, 14], mode="copy", **box)
    time.sleep(2.5)
    check("the copy landed", result.get("state") == "done" and (result.get("placed_check") or {}).get("wrong") == 0, result)
    intact(0, "original")
    intact(14, "copy")
    command('data merge block 42 100 148 {Items:[{Slot:0b,id:"minecraft:emerald",count:1}]}')
    time.sleep(1)
    error = refused("undo")
    check("undo of the copy is refused once its chest holds other items", "with items in them" in error, error)
    command('data merge block 42 100 148 {Items:[{Slot:0b,id:"minecraft:diamond",count:7},{Slot:5b,id:"minecraft:apple",count:3}]}')
    time.sleep(1)
    undo()
    time.sleep(2)
    empty(14, "copy after undo")
    intact(0, "original after undoing the copy")

    place([[42, 100, 148, "minecraft:barrel"]])
    command('data merge block 42 100 148 {Items:[{Slot:0b,id:"minecraft:emerald",count:1}]}')
    error = refused("move_region", offset=[0, 0, 14], **box)
    check("a move onto a full barrel is refused", "with items in them" in error, error)
    check("and the house has not moved", "chest" in state([42, 100, 134]))


def by_id():
    print("undoing one entry by id")
    a = place([[60, 100, 100, "minecraft:stone"]])["undo_id"]
    place([[62, 100, 100, "minecraft:gold_block"]])
    undo(id=a)
    check("the older build is undone", state([60, 100, 100]) == "minecraft:air", state([60, 100, 100]))
    check("the newer one stands", state([62, 100, 100]) == "minecraft:gold_block", state([62, 100, 100]))
    b = place([[64, 100, 100, "minecraft:stone"]])["undo_id"]
    c = place([[64, 100, 100, "minecraft:bricks"]])["undo_id"]
    error = refused("undo", id=b)
    check("an entry under a newer one is refused", "newer entries" in error and str(c) in error, error)


def views():
    print("several angles in one picture")
    out = server.t_views({"from": [40, 99, 132], "to": [46, 103, 137], "tile_width": 400})
    kinds = [c["type"] for c in out["content"]]
    check("outside: one picture comes back", kinds == ["text", "image"], out["content"][0])
    save_picture("views_outside", out["content"])
    out = server.t_views({"from": [41, 100, 133], "to": [45, 102, 136], "mode": "inside", "tile_width": 400})
    check("inside: one picture comes back", [c["type"] for c in out["content"]] == ["text", "image"], out["content"][0])
    save_picture("views_inside", out["content"])


def before_restart():
    print("before the restart")
    entry = place([[66, 100, 100, "minecraft:diamond_block"]])["undo_id"]
    MARKER.write_text(str(entry))
    check("a build is in the history", entry in game.history())
    time.sleep(2)


def after_restart():
    print("after the restart")
    entry = int(MARKER.read_text())
    check("the build from before the restart is in the history", entry in game.history(), game.history())
    check("its block is still in the world", state([66, 100, 100]) == "minecraft:diamond_block")
    undo(id=entry)
    check("and it can be undone", state([66, 100, 100]) == "minecraft:air", state([66, 100, 100]))


def main():
    info = call("get_player_info")
    if info.get("multiplayer"):
        sys.exit("This is a multiplayer server. Run it against the development test client.")
    command("gamemode creative")
    command("execute in minecraft:overworld run tp @s 46 112 126")
    time.sleep(5)
    command("forceload add 32 96 79 175")
    command("time set noon")
    time.sleep(3)
    call("protect_area", action="clear")
    only = sys.argv[1:]
    parts = [guard, placement, displays, moving, by_id, views]
    if only:
        parts = [p for p in parts + [before_restart, after_restart] if p.__name__ in only]
    for part in parts:
        part()
    print(f"{game.failures} failure(s)")
    sys.exit(1 if game.failures else 0)


if __name__ == "__main__":
    main()
