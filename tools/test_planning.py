"""Offline fixtures. The optional --game probe uses only scans and dry_run in the test client."""
import sys
import pathlib
import json
import unittest
from itertools import product
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "mcp-server"))
import server
import architecture as a
import circuit
import planning

stone = "minecraft:stone"


def house():
    palette = {"#": stone, ".": a.AIR, "l": "minecraft:oak_door[half=lower,facing=east]",
               "u": "minecraft:oak_door[half=upper,facing=east]"}
    layers = []
    for y in range(5):
        rows = []
        for z in range(7):
            row = ""
            for x in range(11):
                c = "#" if x in (0, 5, 10) or z in (0, 6) or y in (0, 4) else "."
                if x in (0, 5) and z == 3 and y in (1, 2):
                    c = "lu"[y-1]
                row += c
            rows.append(row)
        layers.append(rows)
    return dict(palette=palette, layers=layers)


def grid():
    return server.design.blueprint_grid(**house())


def call(tool, **kwargs):
    return json.loads(server.TOOL_MAP[tool]["handler"](kwargs))


class PlanningTests(unittest.TestCase):
    def test_rooms(self):
        r = a.interior(grid())
        self.assertEqual(r["rooms"]["count"], 2)
        self.assertEqual(r["rooms"]["examples"][0]["adjacent"], [2])
        self.assertEqual(r["free_area_by_y"][1], 40)
        self.assertEqual(r["levels"], [1])

    def test_door_and_columns(self):
        g = grid()
        g[6, 1, 3] = "minecraft:copper_golem_statue"
        g[2, 1, 1] = "minecraft:end_rod[facing=up]"
        r = a.interior(g)
        self.assertEqual(r["blocked_doors"]["count"], 1)
        self.assertIn("unfinished_end_rod", r["issue_counts"])

    def test_chair(self):
        g = grid()
        g[2, 1, 2] = "minecraft:oak_slab[type=bottom]"
        for y, half in [(1, "lower"), (2, "upper")]:
            g[3, y, 2] = f"minecraft:oak_door[half={half},facing=east]"
        for z, facing in [(1, "north"), (3, "south")]:
            g[2, 1, z] = f"minecraft:oak_shelf[facing={facing}]"
        r = a.interior(g)
        self.assertEqual(r["chairs"]["examples"][0]["faces"], "west")
        self.assertEqual(r["doors"]["count"], 2)
        self.assertNotIn("chair_arm", r["issue_counts"])

    def test_warnings(self):
        g = grid()
        g[3, 1, 3] = "minecraft:candle"
        g[4, 1, 2] = "minecraft:candle"
        g[7, 1, 3] = "minecraft:scaffolding"
        g[7, 2, 3] = "minecraft:decorated_pot"
        r = a.interior(g)
        self.assertIn("multiple_candle_locations", r["issue_counts"])
        self.assertIn("pot_on_central_table", r["issue_counts"])

    def test_earthwork(self):
        g = {(x, y, z): stone if y == 0 else a.AIR for x, y, z in product(range(5), range(3), range(4))}
        g[1, 1, 1] = "minecraft:water"
        r = a.terrain(g, dict(footprint=[2, 2], target_y=1, road=[[0, 1], [4, 1]]), [])
        self.assertEqual(r["sites"][0]["fill"], 4)
        self.assertTrue(r["road"]["found"])
        self.assertNotIn([1, 2, 1], r["road"]["waypoints"]["examples"])

    def test_electric(self):
        g = {(i, 0, 0): "minecraft:"+n for i, n in enumerate([
            "lever", "redstone_wire", "redstone_wire", "repeater[facing=west,delay=2]", "redstone_lamp"])}
        r = circuit.simulate(g, dict(inputs=[dict(pos=[0, 0, 0], tick=0, power=15)]))
        changes = r["transitions"]["examples"]
        self.assertIn([0, (2, 0, 0), 14], changes)
        self.assertIn([4, (3, 0, 0), 15], changes)
        self.assertIn([5, (4, 0, 0), 15], changes)

    def test_piston(self):
        g = {(i, 0, 0): stone for i in range(1, 14)}
        g[14, 0, 0] = a.AIR
        self.assertEqual(circuit.move(g, (0, 0, 0), a.DIR["east"], False)[0], "push_limit")
        self.assertEqual(g[14, 0, 0], a.AIR)
        g[13, 0, 0] = a.AIR
        self.assertEqual(circuit.move(g, (0, 0, 0), a.DIR["east"], False)[0], "ok")
        self.assertEqual(g[13, 0, 0], stone)

    def test_comparator_and_observer(self):
        g = {(0, 0, 0): "minecraft:comparator[facing=west,mode=subtract]", (-1, 0, 0): a.AIR,
             (0, 0, 1): a.AIR, (1, 0, 0): "minecraft:observer[facing=west]"}
        r = circuit.simulate(g, dict(inputs=[dict(pos=p, tick=0, power=n) for p, n in [((-1, 0, 0), 9), ((0, 0, 1), 3)]]))
        self.assertIn([2, (0, 0, 0), 6], r["transitions"]["examples"])
        self.assertIn([4, (1, 0, 0), 15], r["transitions"]["examples"])

    def test_read_only(self):
        g = grid()
        region = planning.Planning.region
        def fake_region(self, args, terrain=False):
            if "scene_id" in args:
                return region(self, args)
            return dict(grid=g, entities=[], biomes=[])
        with patch.object(planning.Planning, "region", fake_region), \
                patch.object(server, "require_new_mod"), patch.object(server, "mod_tool") as native:
            native.return_value = dict(dry_run=True, changes=[[2, 1, 2, stone]])
            r = call("simulate_build", palette={"A": stone}, layers=[["A"]], origin=[2, 1, 2], dry_run=False, auto_walk=False)
            self.assertTrue(native.call_args.args[1]["dry_run"])
            self.assertEqual(native.call_count, 1)
            self.assertFalse(r["world_edited"])
            self.assertEqual(g[2, 1, 2], a.AIR)
            native.return_value = dict(dry_run=True, changes_truncated=1)
            with self.assertRaises(server.ToolInput):
                call("simulate_build", palette={"A": stone}, layers=[["A"]], origin=[2, 1, 2])


def probe():
    if not server.load_mod_config()["url"].endswith(":25591/mcp") or "multiplayer=False" not in server.t_status({}):
        raise RuntimeError("Requires dedicated single player test client")
    p = server.mod_tool("get_player_info")["block_pos"]
    x, y, z = p[0]+3, p[1]+4, p[2]+2
    box = {"from": [x-1, y-1, z-1], "to": [x+11, y+5, z+7]}
    before = call("snapshot", **box)
    sim = call("simulate_build", **house(), origin=[x, y, z], render=True)
    scene = {"scene_id": sim["scene_id"]}
    for tool in ("analyze_rooms", "analyze_structure", "check_interior", "simulate_redstone", "audit_build"):
        print(tool, str(call(tool, **scene))[:135])
    print("plan", sim["plan"])
    print("terrain", call("analyze_terrain", **{"from": [x, p[1]-2, z], "to": [x+6, p[1]+2, z+6]},
                          footprint=[3, 3], road=[[x, z], [x+5, z+5]])["biomes"])
    print("live", call("audit_build", **box)["status"])
    assert call("diff", snapshot_id=before["snapshot_id"])["blocks"]["count"] == 0
    assert sim["plan"]["walk"]["all_reached"]
    assert sim["audit"]["interior"]["rooms"]["count"] == 2
    print("No block changes, two rooms, both directions reachable")


if __name__ == "__main__":
    probe() if "--game" in sys.argv else unittest.main()
