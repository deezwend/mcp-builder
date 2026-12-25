"""Offline regression tests: chunked resume, block data, time-dependent blocks and the circuit model."""
import pathlib
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "mcp-server"))
import aging
import circuit
import server


class ResumeTests(unittest.TestCase):
    """30 000 blocks in 5 tiles of 6000."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state_file = pathlib.Path(folder.name) / "last_build.json"
        self.sent = []
        self.fail_at = None
        self.cancel_at = None
        self.data = []
        for key, value in (("STATE_DIR", pathlib.Path(folder.name)), ("mod_tool", self.fake),
                           ("load_mod_config", lambda force=False: {"maxBlocksPerCall": 100000}),
                           ("real_support", lambda a, b: []), ("mark_mutation", lambda: None),
                           ("_mod_has", lambda tool: True)):
            p = patch.object(server, key, value)
            p.start()
            self.addCleanup(p.stop)
        self.bp = {"palette": {"#": "minecraft:stone"}, "layers": [["#" * 60] * 50 for _ in range(10)]}

    def fake(self, name, args=None, timeout=0):
        if name == "build_status":
            return {"current": None, "queued_jobs": 0}
        if name == "write_block_data":
            self.data.append(args)
            return {"state": "done"}
        assert name == "place_blueprint", name
        if self.fail_at == len(self.sent):
            self.fail_at = None
            raise server.ModError("game closed")
        state = "done"
        if self.cancel_at == len(self.sent):
            self.cancel_at = None
            state = "cancelled: the player changed dimension"
        self.sent.append(args)
        n = sum(row.count("#") for layer in args["layers"] for row in layer)
        return {"state": state, "blocks_to_change": n, "world": "srv|minecraft:overworld"}

    def blocks_sent(self):
        return sum(row.count("#") for a in self.sent for layer in a["layers"] for row in layer)

    def interrupt_after_first_tile(self):
        clock = iter([0, 0] + [999] * 100)
        with patch.object(server.time, "time", lambda: next(clock)):
            text, done = server.build_tiles(self.bp, [0, 64, 0], "none", 6000, 1)
        self.assertFalse(done)
        self.assertEqual(self.blocks_sent(), 6000)

    def test_resume_sends_the_rest(self):
        self.interrupt_after_first_tile()
        text = server.t_build({"resume": True, "wait_seconds": 30})
        self.assertIn("tiles 2..5 of 5", text)
        self.assertEqual(self.blocks_sent(), 30000)
        self.assertEqual([a["origin"][1] for a in self.sent], [64, 66, 68, 70, 72])
        self.assertFalse(self.state_file.exists())

    def test_custom_chunk_size_survives_resume(self):
        clock = iter([0, 0] + [999] * 100)
        with patch.object(server.time, "time", lambda: next(clock)):
            server.build_tiles(self.bp, [0, 64, 0], "none", 9000, 1)
        server.t_build({"resume": True, "wait_seconds": 30})
        self.assertEqual(self.blocks_sent(), 30000)

    def test_later_tiles_are_bound_to_the_first_world(self):
        server.build_tiles(self.bp, [0, 64, 0], "none", 6000, 30)
        self.assertNotIn("expect_world", self.sent[0])
        self.assertTrue(all(a["expect_world"] == "srv|minecraft:overworld" for a in self.sent[1:]))

    def test_cancelled_tile_stops_the_build(self):
        self.cancel_at = 1
        text, done = server.build_tiles(self.bp, [0, 64, 0], "none", 6000, 30)
        self.assertFalse(done)
        self.assertIn("STOPPED at tile 2/5", text)
        self.assertEqual(len(self.sent), 2)
        server.t_build({"resume": True, "wait_seconds": 30})
        self.assertEqual(len(self.sent), 6)  # the cancelled tile is sent again

    def test_error_keeps_the_place(self):
        self.fail_at = 2
        with self.assertRaises(server.ModError):
            server.build_tiles(self.bp, [0, 64, 0], "none", 6000, 30)
        self.assertTrue(self.state_file.exists())
        text = server.t_build({"resume": True, "wait_seconds": 30})
        self.assertIn("tiles 3..5 of 5", text)
        self.assertEqual(self.blocks_sent(), 30000)

    def test_resume_waits_for_a_running_tile(self):
        self.interrupt_after_first_tile()
        with patch.object(server, "wait_job", return_value={"current": {"state": "running"}}):
            self.assertIn("still being sent", server.t_build({"resume": True}))
        self.assertEqual(self.blocks_sent(), 6000)

    def test_block_data_is_written_once_at_the_end(self):
        self.bp["block_entities"] = [{"pos": [1, 2, 3], "snbt": "{is_waxed:1b}"}]
        self.interrupt_after_first_tile()
        self.assertFalse(self.data)
        server.t_build({"resume": True, "wait_seconds": 30})
        self.assertEqual(len(self.data), 1)
        self.assertEqual(self.data[0]["origin"], [0, 64, 0])


class BlockDataTests(unittest.TestCase):
    def test_scan_positions_become_local(self):
        reply = {"entries": [{"pos": [-98, 66, 205], "snbt": "{a:1b}"}], "unreadable_containers": [[-99, 65, 201]]}
        bp = {}
        with patch.object(server, "_mod_has", return_value=True), patch.object(server, "mod_tool", return_value=reply):
            text = server.add_block_data(bp, [-90, 70, 210], [-100, 64, 200])
        self.assertEqual(bp["block_entities"], [{"pos": [2, 2, 5], "snbt": "{a:1b}"}])
        self.assertIn("could NOT be read", text)

    def test_replace_filter_writes_nothing(self):
        bp = {"block_entities": [{"pos": [0, 0, 0], "snbt": "{}"}]}
        with patch.object(server, "mod_tool") as mod:
            text, _ = server.write_blueprint_data(bp, [0, 0, 0], "none", args={"replace_filter": ["minecraft:air"]})
        mod.assert_not_called()
        self.assertIn("not written", text)

    def test_old_mod_is_reported(self):
        bp = {"block_entities": [{"pos": [0, 0, 0], "snbt": "{}"}]}
        with patch.object(server, "_mod_has", return_value=False):
            self.assertIn("needs MCP Builder mod 0.9.0", server.write_blueprint_data(bp, [0, 0, 0], "none")[0])


class AgingTests(unittest.TestCase):
    def find(self, grid, planned=False, biomes=()):
        return "\n".join(aging.findings({p: "minecraft:" + s for p, s in grid.items()}, planned=planned, biomes=biomes))

    def test_leaves_in_the_world(self):
        self.assertIn("decay", self.find({(0, 0, 0): "oak_leaves[distance=7,persistent=false]"}))
        self.assertEqual("", self.find({(0, 0, 0): "oak_leaves[distance=7,persistent=true]"}))
        self.assertEqual("", self.find({(0, 0, 0): "oak_leaves[distance=3,persistent=false]"}))

    def test_leaves_in_a_blueprint(self):
        grid = {(i, 0, 0): "oak_leaves" for i in range(1, 9)}
        grid[0, 0, 0] = "oak_log"
        self.assertIn("2 leaves will decay", self.find(grid, planned=True))

    def test_copper(self):
        self.assertIn("not waxed", self.find({(0, 0, 0): "cut_copper_stairs"}))
        for ok in ("waxed_copper_block", "oxidized_copper", "copper_ore", "raw_copper_block", "copper_torch"):
            self.assertEqual("", self.find({(0, 0, 0): ok}), ok)

    def test_melting(self):
        self.assertIn("melt", self.find({(0, 0, 0): "ice", (2, 0, 0): "light[level=15]"}))
        self.assertEqual("", self.find({(0, 0, 0): "ice", (9, 0, 0): "light[level=15]"}))
        self.assertEqual("", self.find({(0, 0, 0): "packed_ice", (1, 0, 0): "light[level=15]"}))

    def test_coral(self):
        self.assertIn("coral", self.find({(0, 0, 0): "tube_coral[waterlogged=false]"}))
        self.assertEqual("", self.find({(0, 0, 0): "tube_coral[waterlogged=true]"}))
        self.assertEqual("", self.find({(0, 0, 0): "dead_tube_coral"}))

    def test_fire(self):
        self.assertIn("burn", self.find({(0, 0, 0): "lava", (1, 1, 0): "oak_planks"}))
        self.assertEqual("", self.find({(0, 0, 0): "lava", (1, 1, 0): "crimson_planks"}))
        self.assertEqual("", self.find({(0, 0, 0): "lava", (1, 1, 0): "stone"}))

    def test_freezing(self):
        pond = {(0, 0, 0): "water[level=0]", (0, 1, 0): "air"}
        self.assertIn("freezing", self.find(pond, biomes={"minecraft:snowy_plains"}))
        self.assertEqual("", self.find(pond, biomes={"minecraft:plains"}))


S, W, L, A = "stone", "redstone_wire", "redstone_lamp[lit=false]", "air"
LEVER = "lever[face=floor]"


class CircuitTests(unittest.TestCase):
    def run_grid(self, cells, lever=(0, 0, 0), on=True):
        grid = {(x, y, z): "minecraft:air" for x in range(-2, 9) for y in range(-2, 5) for z in range(-2, 4)}
        grid.update({p: "minecraft:" + s for p, s in cells.items()})
        inputs = [{"pos": lever, "tick": 0, "power": 15}] if on else []
        result = circuit.simulate(grid, {"ticks": 100, "inputs": inputs})
        final = {tuple(row[0]): row[2] for row in result["state_pos_initial_final"]["examples"]}
        return result, final

    def lit(self, cells, at):
        return self.run_grid(cells)[1][at] > 0

    def test_flat(self):
        self.assertTrue(self.lit({(0, 0, 0): LEVER, (1, 0, 0): W, (2, 0, 0): W, (3, 0, 0): L}, (3, 0, 0)))

    def test_dust_climbs(self):
        self.assertTrue(self.lit({(0, 0, 0): LEVER, (1, 0, 0): W, (2, 0, 0): S, (2, 1, 0): W,
                                  (3, 0, 0): S, (3, 1, 0): L}, (3, 1, 0)))

    def test_dust_descends(self):
        cells = {(0, 1, 0): LEVER, (0, 0, 0): S, (1, 1, 0): W, (1, 0, 0): S, (2, 0, 0): W, (3, 0, 0): L}
        self.assertGreater(self.run_grid(cells, lever=(0, 1, 0))[1][3, 0, 0], 0)

    def test_block_above_cuts_the_climb(self):
        self.assertFalse(self.lit({(0, 0, 0): LEVER, (1, 0, 0): W, (1, 1, 0): S, (2, 0, 0): S, (2, 1, 0): W,
                                   (3, 0, 0): S, (3, 1, 0): L}, (3, 1, 0)))

    def test_lever_through_its_block(self):
        self.assertTrue(self.lit({(0, 0, 0): "lever[face=wall,facing=west]", (1, 0, 0): S, (2, 0, 0): L}, (2, 0, 0)))

    def test_glass_does_not_conduct(self):
        self.assertFalse(self.lit({(0, 0, 0): "lever[face=wall,facing=west]", (1, 0, 0): "glass", (2, 0, 0): L}, (2, 0, 0)))

    def test_dust_running_past_a_lamp(self):
        line = {(0, 0, 0): LEVER, (1, 0, 0): W, (2, 0, 0): W, (3, 0, 0): W, (2, 0, 1): L}
        self.assertFalse(self.lit(line, (2, 0, 1)))

    def test_dust_on_top_of_a_lamp(self):
        cells = {(0, 1, 0): LEVER, (1, 1, 0): W, (1, 0, 0): L}
        self.assertGreater(self.run_grid(cells, lever=(0, 1, 0))[1][1, 0, 0], 0)

    def test_weak_block_does_not_feed_dust(self):
        cells = {(0, 0, 0): LEVER, (1, 0, 0): W, (2, 0, 0): S, (3, 0, 0): W}
        self.assertEqual(self.run_grid(cells)[1][3, 0, 0], 0)

    def test_strong_block_feeds_dust(self):
        cells = {(0, 0, 0): "lever[face=wall,facing=west]", (1, 0, 0): S, (2, 0, 0): W}
        self.assertEqual(self.run_grid(cells)[1][2, 0, 0], 15)

    def test_repeater_into_a_block(self):
        self.assertTrue(self.lit({(0, 0, 0): LEVER, (1, 0, 0): W, (2, 0, 0): "repeater[facing=west,delay=1]",
                                  (3, 0, 0): S, (4, 0, 0): L}, (4, 0, 0)))

    def test_torch_inverter(self):
        cells = {(0, 0, 0): LEVER, (1, 0, 0): W, (2, 0, 0): S, (3, 0, 0): "redstone_wall_torch[facing=east,lit=true]"}
        self.assertEqual(self.run_grid(cells)[1][3, 0, 0], 0)
        self.assertEqual(self.run_grid(cells, on=False)[1][3, 0, 0], 15)

    def test_plain_circuit_is_modelled(self):
        result, _ = self.run_grid({(0, 0, 0): LEVER, (1, 0, 0): W, (2, 0, 0): L})
        self.assertEqual(result["status"], "MODELLED")

    def test_hopper_is_incomplete(self):
        result, _ = self.run_grid({(0, 0, 0): LEVER, (1, 0, 0): W, (2, 0, 0): "hopper"})
        self.assertEqual(result["status"], "INCOMPLETE")
        self.assertTrue(any("hopper is not modelled" in w for w in result["warnings"]))

    def test_quasi_connectivity_is_flagged(self):
        cells = {(1, 0, 0): "piston[facing=east]", (0, 2, 0): LEVER, (0, 1, 0): S, (1, 2, 0): W}
        result, _ = self.run_grid(cells, lever=(0, 2, 0))
        self.assertEqual(result["status"], "INCOMPLETE")


if __name__ == "__main__":
    unittest.main()
