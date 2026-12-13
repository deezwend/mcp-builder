"""Offline regression tests for coverage, rotation, snapshots and observation tools."""
import json
import pathlib
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "mcp-server"))
import server


class DiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.bp = dict(name="two", origin=[0, 0, 0], layers=[["AA"]], palette={"A": "minecraft:air"})
        self.box = {"from": [0, 0, 0], "to": [1, 0, 0]}
        self.state = "minecraft:air"
        self.world = "a"
        self.calls = []
        for key, value in (("load_blueprint", lambda _: self.bp), ("mod_tool", self.fake)):
            p = patch.object(server, key, value)
            p.start()
            self.addCleanup(p.stop)

    def fake(self, name, args, **kwargs):
        self.calls.append(name)
        if name == "rotate_palette":
            return {"A": "minecraft:oak_stairs[facing=east]"}
        if name == "scan_region":
            a, b = args["from"], args["to"]
            size = [abs(x-y)+1 for x, y in zip(a, b)]
            return dict(origin=a, size=size, palette=[dict(index=0, state=self.state)],
                        layers=[[" ".join(["0"]*size[0])]*size[2]]*size[1], world_id=self.world,
                        dimension="overworld", entities=[])
        if name == "trace_redstone":
            return [dict(tick=i, signal=v, state="lever") for i, v in enumerate((0, 0, 15))]
        if name == "inspect_nbt":
            return {"nbt": {"Items": [], "Name": "test"}}
        raise AssertionError(name)

    def verify(self, **args):
        return server.t_verify(dict(blueprint_file="probe", **args))

    def call(self, name, **args):
        return json.loads(server.TOOL_MAP[name]["handler"](args))

    def test_coverage(self):
        self.assertIn("coverage=2/2", self.verify())
        self.state = "minecraft:stone"
        result = self.verify(to=[0, 0, 0], fix=True)
        self.assertIn("INCOMPLETE", result)
        self.assertNotIn("OK:", result)
        self.assertNotIn("place_blocks", self.calls)

    def test_unknown_and_blank(self):
        self.bp["layers"] = [["?"]]
        with self.assertRaises(server.ToolInput):
            self.verify()
        self.bp["layers"] = [[" "]]
        self.assertIn("INCOMPLETE", self.verify())
        self.assertIn("PASS", self.verify(strict_empty=True))

    def test_void(self):
        self.state = "minecraft:void_air"
        self.assertIn("INCOMPLETE", self.verify())
        self.assertIn("INCOMPLETE", server.t_check(self.box))
        self.assertEqual(0, self.call("check_chunks", **self.box)["readable"])

    def test_negative_rotation(self):
        self.state = "minecraft:oak_stairs[facing=east,half=bottom]"
        self.bp["palette"]["A"] = "minecraft:oak_stairs[facing=north]"
        self.bp["layers"] = [["A", "A"]]
        self.assertIn("PASS", self.verify(rotation="clockwise_90"))
        self.assertIn("rotate_palette", self.calls)

    def test_diff(self):
        key = self.call("snapshot", **self.box)["snapshot_id"]
        self.state = "minecraft:stone"
        self.assertEqual(self.call("diff", snapshot_id=key)["blocks"]["count"], 2)
        self.world = "b"
        with self.assertRaises(server.ToolInput):
            self.call("diff", snapshot_id=key)

    def test_interaction_guard(self):
        with self.assertRaises(server.ToolInput):
            self.call("test_interaction", pos=[0, 0, 0], execute="false")
        self.assertFalse(self.calls)

    def test_signal(self):
        x = self.call("trace_redstone", pos=[0, 0, 0])
        self.assertEqual([r["tick"] for r in x["transitions"]], [0, 2])

    def test_display(self):
        def mod(name, args, **kwargs):
            if name == "get_player_info":
                return {"pos": [0, 0, 0]}
            scan = self.fake(name, args)
            scan["entities"] = [dict(uuid="test", type="minecraft:block_display", pos=[1, 0, 0],
                                     display={"block_state": "minecraft:air"})]
            return scan
        with patch.object(server, "mod_tool", mod):
            result = self.call("check_display", expected_count=1, **self.box)
            self.assertEqual(result["tracked"]["examples"][0]["player_distance"], 1)
            self.assertEqual(result["risks"]["count"], 1)

    def test_interior(self):
        scan = dict(origin=[-1, 0, -1], size=[3, 1, 3], layers=[["0 0 0", "0 1 0", "0 0 0"]],
                    palette=[dict(index=0, state="minecraft:stone"), dict(index=1, state="minecraft:chest")])
        with patch.object(server, "mod_tool", return_value=scan):
            result = self.call("check_interior", **{"from": [-1, 0, -1], "to": [1, 0, 1]})
            self.assertEqual(result["enclosed_fixtures"]["count"], 1)

    def test_fields(self):
        self.assertEqual(self.call("inspect_nbt", pos=[0, 0, 0], fields=["Items"])["nbt"], {"Items": []})


if __name__ == "__main__":
    unittest.main()
