"""Offline tests for farm_tools against a fake mod. No Minecraft, no network."""
import json
import pathlib
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "mcp-server"))
import farm_flow as flow  # noqa: E402
import farm_measure  # noqa: E402
import farm_tools  # noqa: E402
import server  # noqa: E402


def hopper(facing="down", enabled=True):
    return f"minecraft:hopper[enabled={str(enabled).lower()},facing={facing}]"


def grid_of(blocks, lo=(0, 0, 0), hi=(3, 4, 3)):
    grid = {(x, y, z): "minecraft:air" for x in range(lo[0], hi[0] + 1)
            for y in range(lo[1], hi[1] + 1) for z in range(lo[2], hi[2] + 1)}
    grid.update(blocks)
    return grid


class FakeMod(unittest.TestCase):
    def setUp(self):
        self.blocks = {}
        self.unloaded = set()
        self.entities = []
        self.inventories = {}
        self.entity_nbt = {}
        self.nbt_error = None
        self.world = "w1"
        self.dimension = "minecraft:overworld"
        self.tick = 1000
        self.now = 50000.0
        self.player = [100.5, 64.0, 0.5]
        self.survey_row = lambda p: dict(floor=False, space=False, light=0, sky=0)
        self.calls = []
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for target, key, value in ((server, "mod_tool", self.fake), (server, "settle", lambda: None),
                                   (server, "load_mod_config", lambda *a: {}),
                                   (server, "STATE_DIR", pathlib.Path(tmp.name))):
            p = patch.object(target, key, value)
            p.start()
            self.addCleanup(p.stop)
        self.handlers = {t["name"]: t for t in farm_tools.tools(server)}

    def fake(self, name, args, **kwargs):
        self.calls.append(name)
        if name == "scan_region":
            a, b = args["from"], args["to"]
            lo = [min(x, y) for x, y in zip(a, b)]
            size = [abs(x - y) + 1 for x, y in zip(a, b)]
            palette, index, layers = [], {}, []
            for y in range(lo[1], lo[1] + size[1]):
                rows = []
                for z in range(lo[2], lo[2] + size[2]):
                    row = []
                    for x in range(lo[0], lo[0] + size[0]):
                        if (x, y, z) in self.unloaded:
                            row.append("?")
                            continue
                        state = self.blocks.get((x, y, z), "minecraft:air")
                        if state not in index:
                            index[state] = len(palette)
                            palette.append(dict(index=len(palette), state=state))
                        row.append(str(index[state]))
                    rows.append(" ".join(row))
                layers.append(rows)
            out = dict(origin=lo, size=size, palette=palette, layers=layers,
                       world_id=self.world, dimension=self.dimension)
            if args.get("include_entities", True):
                out["entities"] = [e for e in self.entities
                                   if all(lo[i] <= e["pos"][i] < lo[i] + size[i] for i in range(3))]
            return out
        if name == "inspect_nbt":
            if self.nbt_error:
                raise server.ModError(self.nbt_error)
            if "uuid" in args:
                return {"nbt": self.entity_nbt[args["uuid"]]}
            return {"nbt": self.inventories[tuple(args["pos"])]}
        if name == "client_metrics":
            return {"game_time": self.tick}
        if name == "get_player_info":
            return {"pos": self.player, "dimension": self.dimension}
        if name == "survey_cells":
            self.assertLessEqual(len(args["positions"]), 1024)
            return [dict(pos=p, state="minecraft:air", **self.survey_row(tuple(p))) for p in args["positions"]]
        raise AssertionError(name)

    def run_tool(self, tool, **args):
        return json.loads(self.handlers[tool]["handler"](args))

    def chest(self, pos, items, state="minecraft:chest[facing=north,type=single]"):
        self.blocks[pos] = state
        self.inventories[pos] = {"Items": [{"Slot": i, "id": k, "count": v} for i, (k, v) in enumerate(items)]}


class GraphTests(unittest.TestCase):
    def test_push_and_pull(self):
        g = flow.Graph(grid_of({(1, 3, 1): "minecraft:barrel", (1, 2, 1): hopper(), (1, 1, 1): "minecraft:chest"}))
        self.assertEqual({(e["via"], e["src"], e["dst"]) for e in g.edges},
                         {("hopper_pull", (1, 3, 1), (1, 2, 1)), ("hopper_push", (1, 2, 1), (1, 1, 1))})

    def test_locked_hopper_still_accepts_pushes(self):
        g = flow.Graph(grid_of({(1, 2, 1): hopper("east"), (2, 2, 1): hopper(enabled=False), (2, 1, 1): "minecraft:chest"}))
        quality = {(e["src"], e["dst"]): e["quality"] for e in g.edges}
        self.assertEqual(quality[(1, 2, 1), (2, 2, 1)], "open")
        self.assertEqual(quality[(2, 2, 1), (2, 1, 1)], "locked")

    def test_locked_hopper_does_not_pull(self):
        g = flow.Graph(grid_of({(1, 3, 1): "minecraft:chest", (1, 2, 1): hopper(enabled=False)}))
        self.assertEqual([e["quality"] for e in g.edges], ["locked"])

    def test_dead_end_and_box_edge(self):
        g = flow.Graph(grid_of({(1, 2, 1): hopper("east"), (3, 2, 2): hopper("east")}))
        self.assertIn("no_container_at_output", [x["kind"] for x in g.ends[1, 2, 1]])
        self.assertIn("leaves_box", [x["kind"] for x in g.ends[3, 2, 2]])

    def test_dropper_into_container_is_conditional(self):
        g = flow.Graph(grid_of({(1, 2, 1): "minecraft:dropper[facing=east,triggered=false]", (2, 2, 1): "minecraft:barrel"}))
        self.assertEqual(g.edges[0]["quality"], "conditional")

    def test_dropper_drop_onto_hopper(self):
        g = flow.Graph(grid_of({(1, 3, 1): "minecraft:dropper[facing=east,triggered=false]", (2, 1, 1): hopper()}))
        drop = [e for e in g.edges if e["via"] == "drop"]
        self.assertEqual((drop[0]["dst"], drop[0]["quality"]), ((2, 1, 1), "estimate"))

    def test_drop_into_lava(self):
        g = flow.Graph(grid_of({(1, 3, 1): "minecraft:dropper[facing=east,triggered=false]", (2, 1, 1): "minecraft:lava[level=0]"}))
        self.assertIn("drop_destroyed", [x["kind"] for x in g.ends[1, 3, 1]])

    def test_dispenser_never_transfers(self):
        g = flow.Graph(grid_of({(1, 2, 1): "minecraft:dispenser[facing=east,triggered=false]", (2, 2, 1): "minecraft:chest"}))
        self.assertFalse(g.edges)

    def test_crafter_orientation(self):
        g = flow.Graph(grid_of({(1, 2, 1): "minecraft:crafter[orientation=east_up,triggered=false]", (2, 2, 1): "minecraft:barrel"}))
        self.assertEqual(g.edges[0]["via"], "crafter_transfer")

    def test_composter_side_push(self):
        g = flow.Graph(grid_of({(1, 2, 1): hopper("east"), (2, 2, 1): "minecraft:composter[level=0]"}))
        self.assertIn("composter_needs_top_input", [x["kind"] for x in g.ends[1, 2, 1]])

    def test_partner_directions(self):
        for facing, kind, expected in (("north", "left", (6, 0, 5)), ("north", "right", (4, 0, 5)),
                                       ("east", "left", (5, 0, 6)), ("west", "left", (5, 0, 4)),
                                       ("south", "right", (6, 0, 5))):
            self.assertEqual(flow.chest_partner((5, 0, 5), f"minecraft:chest[facing={facing},type={kind}]"), expected)
        self.assertIsNone(flow.chest_partner((5, 0, 5), "minecraft:chest[facing=north,type=single]"))

    def test_double_chest_is_not_a_loop(self):
        g = flow.Graph(grid_of({(1, 1, 1): "minecraft:chest[facing=north,type=left]",
                                (2, 1, 1): "minecraft:chest[facing=north,type=right]"}))
        self.assertEqual(len(g.edges), 2)
        self.assertEqual(g.cycles(), [])

    def test_cycle(self):
        g = flow.Graph(grid_of({(1, 2, 1): hopper("east"), (2, 2, 1): hopper("west"), (0, 2, 1): hopper("east")}))
        self.assertEqual(g.cycles(), [[(1, 2, 1), (2, 2, 1)]])

    def test_reach_prefers_open_over_shorter_conditional(self):
        g = flow.Graph(grid_of({(0, 2, 0): hopper("east"), (1, 2, 0): hopper("east"), (2, 2, 0): "minecraft:barrel"}))
        g._edge((0, 2, 0), (2, 2, 0), "shortcut", "conditional")
        quality, path = g.reach((0, 2, 0))[2, 2, 0]
        self.assertEqual((quality, len(path)), ("open", 2))

    def test_power_candidates(self):
        grid = grid_of({(1, 2, 1): hopper(enabled=False), (2, 2, 1): "minecraft:redstone_block",
                        (0, 2, 1): "minecraft:lever[face=wall,facing=west,powered=false]"})
        self.assertEqual([c["side"] for c in flow.power_candidates(grid, (1, 2, 1))], ["east"])


class TraceTests(FakeMod):
    box = {"from": [0, 0, 0], "to": [3, 4, 3]}

    def setUp(self):
        super().setUp()
        self.blocks = {(1, 3, 1): "minecraft:barrel[facing=up,open=false]", (1, 2, 1): hopper(),
                       (1, 1, 1): "minecraft:chest[facing=north,type=single]"}

    def test_downstream(self):
        r = self.run_tool("trace_item_flow", start=[1, 3, 1], **self.box)
        self.assertEqual(r["status"], "TRACED")
        end = r["destinations"]["examples"][0]
        self.assertEqual((end["pos"], end["quality"], end["steps"]), ([1, 1, 1], "open", 2))
        self.assertEqual([x["block"] for x in end["path"]], ["barrel", "hopper", "chest"])

    def test_upstream(self):
        r = self.run_tool("trace_item_flow", start=[1, 1, 1], direction="upstream", **self.box)
        self.assertEqual(r["sources"]["examples"][0]["pos"], [1, 3, 1])

    def test_locked(self):
        self.blocks[1, 2, 1] = hopper(enabled=False)
        r = self.run_tool("trace_item_flow", start=[1, 3, 1], **self.box)
        self.assertEqual(r["locked_links"]["count"], 2)
        self.assertEqual(r["destinations"]["examples"][0]["quality"], "locked")

    def test_leaves_box(self):
        r = self.run_tool("trace_item_flow", start=[1, 2, 1], **{"from": [0, 2, 0], "to": [3, 4, 3]})
        self.assertEqual(r["status"], "INCOMPLETE")
        self.assertEqual(r["leaves_box"]["examples"][0]["at"], [1, 1, 1])

    def test_bad_start(self):
        with self.assertRaisesRegex(server.ToolInput, "not a container"):
            self.run_tool("trace_item_flow", start=[0, 0, 0], **self.box)

    def test_unloaded(self):
        self.unloaded.add((2, 2, 2))
        with self.assertRaisesRegex(server.ToolInput, "INCOMPLETE"):
            self.run_tool("trace_item_flow", start=[1, 3, 1], **self.box)

    def test_box_cap(self):
        with self.assertRaisesRegex(server.ToolInput, "split"):
            self.run_tool("trace_item_flow", start=[1, 3, 1], **{"from": [0, 0, 0], "to": [99, 99, 99]})
        self.assertFalse(self.calls)


class HopperNetworkTests(FakeMod):
    box = {"from": [0, 0, 0], "to": [3, 4, 3]}

    def test_clean(self):
        self.blocks = {(1, 2, 1): hopper(), (1, 1, 1): "minecraft:barrel[facing=up,open=false]"}
        r = self.run_tool("check_hopper_network", **self.box)
        self.assertEqual(r["status"], "PASS")
        self.assertEqual(r["counts"]["hopper"], 1)
        self.assertEqual(r["storage_sinks"]["count"], 1)
        self.assertEqual(r["collecting_hoppers"]["count"], 1)

    def test_locked_with_cause(self):
        self.blocks = {(1, 2, 1): hopper(enabled=False), (1, 1, 1): "minecraft:barrel",
                       (2, 2, 1): "minecraft:redstone_block"}
        r = self.run_tool("check_hopper_network", **self.box)
        self.assertEqual(r["status"], "WARN")
        self.assertEqual(r["locked"]["examples"][0]["possible_power"][0]["state"], "minecraft:redstone_block")

    def test_dead_end_and_loop(self):
        self.blocks = {(1, 2, 1): hopper("east"), (2, 2, 1): hopper("west"), (1, 2, 2): hopper("south")}
        r = self.run_tool("check_hopper_network", **self.box)
        self.assertEqual(r["loops"]["count"], 1)
        self.assertEqual(r["dead_ends"]["examples"][0]["kind"], "no_container_at_output")

    def test_inventories(self):
        self.blocks = {(1, 2, 1): hopper(), (1, 1, 1): "minecraft:barrel"}
        self.inventories[1, 2, 1] = {"Items": [{"id": "minecraft:dirt", "count": 1}] * 5, "TransferCooldown": 4}
        r = self.run_tool("check_hopper_network", inventories=True, **self.box)
        self.assertEqual(r["inventories"]["full"]["examples"], [[1, 2, 1]])

    def test_inventories_without_permission(self):
        self.blocks = {(1, 2, 1): hopper(), (1, 1, 1): "minecraft:barrel"}
        self.nbt_error = "No NBT reply. Check server debug query permission."
        r = self.run_tool("check_hopper_network", inventories=True, **self.box)
        self.assertEqual(r["status"], "INCOMPLETE")

    def test_toggle(self):
        self.blocks = {(1, 2, 1): hopper(), (1, 1, 1): "minecraft:barrel"}
        clock = [0.0]

        def sleep(seconds):
            clock[0] += seconds
            self.blocks[1, 2, 1] = hopper(enabled=self.blocks[1, 2, 1] != hopper())

        with patch.object(farm_tools.time, "sleep", sleep), \
                patch.object(farm_tools.time, "monotonic", lambda: clock[0]):
            r = self.run_tool("check_hopper_network", seconds=2, **self.box)
        self.assertEqual(r["toggling"]["hoppers"]["examples"], [dict(pos=[1, 2, 1], observed_flips=4)])


class ObserveTests(FakeMod):
    def test_double_chest(self):
        self.chest((1, 1, 1), [("minecraft:iron_ingot", 64)], "minecraft:chest[facing=north,type=left]")
        self.chest((2, 1, 1), [("minecraft:iron_ingot", 10)], "minecraft:chest[facing=north,type=right]")
        r = self.run_tool("observe_inventory", positions=[[1, 1, 1], [1, 1, 1]])
        self.assertEqual(r["status"], "PASS")
        self.assertEqual(r["totals"], {"minecraft:iron_ingot": 74})
        self.assertEqual(len(r["rows"]), 2)

    def test_empty_is_zero_but_missing_is_error(self):
        self.chest((1, 1, 1), [])
        self.blocks[3, 1, 1] = "minecraft:chest[facing=north,type=single]"
        self.inventories[3, 1, 1] = {"LootTable": "minecraft:chests/simple_dungeon"}
        r = self.run_tool("observe_inventory", positions=[[1, 1, 1], [3, 1, 1], [5, 1, 1]])
        self.assertEqual(r["status"], "INCOMPLETE")
        self.assertEqual(r["rows"][0]["items"], {})
        self.assertIn("loot table", r["rows"][1]["error"])
        self.assertIn("not a block entity", r["rows"][2]["error"])

    def test_permission_queried_once(self):
        self.chest((1, 1, 1), [])
        self.chest((3, 1, 1), [])
        self.nbt_error = "No NBT reply. Check server debug query permission."
        self.run_tool("observe_inventory", positions=[[1, 1, 1], [3, 1, 1]])
        self.assertEqual(self.calls.count("inspect_nbt"), 1)

    def test_count_items_legacy(self):
        counts, used = farm_measure.count_items({"Items": [{"id": "minecraft:stone", "Count": 3}]})
        self.assertEqual((dict(counts), used), ({"minecraft:stone": 3}, 1))


class MeasurementTests(FakeMod):
    pos = (1, 1, 1)

    def setUp(self):
        super().setUp()
        p = patch.object(farm_measure.time, "time", lambda: self.now)
        p.start()
        self.addCleanup(p.stop)
        self.fill(10)
        self.reload()
        self.id = self.act("start", positions=[list(self.pos)], label="iron")["id"]

    def reload(self):
        """A new tool set, as after an MCP server restart."""
        self.handlers = {t["name"]: t for t in farm_tools.tools(server)}

    def fill(self, count, stacks=1):
        self.chest(self.pos, [("minecraft:iron_ingot", count)] * stacks)

    def act(self, action, **args):
        return self.run_tool("measure_production", action=action, **args)

    def later(self, minutes, count, stacks=1, action="sample"):
        self.tick += minutes * 1200
        self.now += minutes * 60
        self.fill(count, stacks)
        return self.act(action, id=self.id)

    def test_rate(self):
        r = self.later(30, 60)
        self.assertEqual(r["gained"], {"minecraft:iron_ingot": 50})
        self.assertEqual(r["gained_per_game_hour"], {"minecraft:iron_ingot": 100.0})
        self.assertEqual(r["approx_ticks_per_second"], 20)
        self.assertEqual(r["warnings"], [])

    def test_survives_restart(self):
        self.later(30, 60)
        self.reload()
        r = self.later(30, 110)
        self.assertEqual((r["samples"], r["intervals"], r["game_hours"]), (3, 2, 1.0))
        self.assertEqual(r["net"], {"minecraft:iron_ingot": 100})

    def test_resume_excludes_gap(self):
        self.later(30, 60)
        self.act("pause", id=self.id)
        with self.assertRaisesRegex(server.ToolInput, "paused"):
            self.act("sample", id=self.id)
        r = self.later(600, 0, action="resume")
        self.assertEqual((r["segments"], r["intervals"], r["game_hours"]), (2, 1, 0.5))
        r = self.later(30, 40)
        self.assertEqual(r["gained"], {"minecraft:iron_ingot": 90})
        self.assertEqual(r["game_hours"], 1.0)

    def test_removal_flagged(self):
        r = self.later(30, 2)
        self.assertEqual(r["lost"], {"minecraft:iron_ingot": 8})
        self.assertTrue(any("lower bound" in w for w in r["warnings"]))

    def test_saturation(self):
        r = self.later(30, 64, stacks=27)
        self.assertTrue(any("every slot occupied" in w for w in r["warnings"]))
        self.assertEqual(r["currently_full"], [list(self.pos)])

    def test_game_time_rewind(self):
        self.tick = 5
        r = self.act("sample", id=self.id)
        self.assertEqual(r["intervals"], 0)
        self.assertTrue(any("backwards" in w for w in r["warnings"]))

    def test_slow_ticks(self):
        self.tick += 1200
        self.now += 600
        r = self.act("sample", id=self.id)
        self.assertTrue(any("slower than 17" in w for w in r["warnings"]))

    def test_world_change_records_nothing(self):
        self.world = "other"
        with self.assertRaisesRegex(server.ToolInput, "another world"):
            self.later(30, 999)
        self.assertEqual(self.act("status", id=self.id)["samples"], 1)

    def test_unreadable_records_nothing(self):
        self.nbt_error = "No NBT reply. Check server debug query permission."
        with self.assertRaisesRegex(server.ToolInput, "nothing recorded"):
            self.later(30, 999)
        self.assertEqual(self.act("status", id=self.id)["samples"], 1)

    def test_container_replaced(self):
        self.blocks[self.pos] = "minecraft:barrel[facing=up,open=false]"
        with self.assertRaisesRegex(server.ToolInput, "replaced"):
            self.act("sample", id=self.id)

    def test_item_filter(self):
        self.chest(self.pos, [("minecraft:poppy", 1)])
        other = self.act("start", positions=[list(self.pos)], item="minecraft:iron_ingot")["id"]
        self.tick += 36000
        self.chest(self.pos, [("minecraft:poppy", 30), ("minecraft:iron_ingot", 7)])
        r = self.act("sample", id=other)
        self.assertEqual(r["gained"], {"minecraft:iron_ingot": 7})

    def test_list_and_delete(self):
        self.assertEqual(self.act("list")["measurements"][0]["label"], "iron")
        self.act("delete", id=self.id)
        self.assertEqual(self.act("list")["measurements"], [])

    def test_id_is_not_a_path(self):
        for bad in ("../secret", "..\\x", "", None):
            with self.assertRaises(server.ToolInput):
                self.act("delete", id=bad)


class FarmConditionTests(FakeMod):
    box = {"from": [0, 0, 0], "to": [6, 5, 6]}

    def setUp(self):
        super().setUp()
        self.blocks = {(x, 0, z): "minecraft:stone" for x in range(7) for z in range(7)}
        self.blocks[5, 2, 5] = hopper()
        self.chest((5, 1, 5), [])
        self.player = [3.5, 1.0, 40.5]

    def check(self, kind, **args):
        r = self.run_tool("check_farm_conditions", kind=kind, **self.box, **args)
        return r, {c["check"]: c for c in r["checks"]}

    def iron_setup(self, villagers=3):
        for i in range(villagers):
            uid = f"v{i}"
            self.entities.append(dict(uuid=uid, type="minecraft:villager", pos=[1.5 + i, 1.0, 1.5]))
            self.entity_nbt[uid] = {"Brain": {"memories": {"minecraft:last_slept": {"value": 900}}}}
            self.blocks[i, 1, 0] = "minecraft:red_bed[facing=north,occupied=false,part=head]"
        self.entities.append(dict(uuid="z", type="minecraft:zombie", pos=[2.5, 1.0, 4.5], custom_name="bait"))
        self.survey_row = lambda p: dict(floor=p[1] == 1, space=p[1] == 1, light=0, sky=15)

    def test_iron_pass(self):
        self.iron_setup()
        r, c = self.check("iron", output=[5, 1, 5], platform={"from": [-20, 1, -20], "to": [30, 1, 30]})
        self.assertEqual(r["status"], "PASS", r)
        self.assertIn("slept in the last 20 minutes: 3", c["villagers_slept"]["detail"])

    def test_iron_stray_cells(self):
        self.iron_setup()
        _, c = self.check("iron", output=[5, 1, 5], platform={"from": [0, 1, 0], "to": [2, 1, 2]})
        self.assertEqual(c["golem_spawn_cells"]["status"], "warn")
        self.assertTrue(c["golem_spawn_cells"]["stray"])

    def test_iron_missing_parts(self):
        r, c = self.check("iron", output=[5, 1, 5])
        self.assertEqual(r["status"], "FAIL")
        self.assertEqual(c["villagers"]["status"], "fail")

    def test_iron_scare_out_of_range(self):
        self.iron_setup()
        self.box = {"from": [0, 0, 0], "to": [6, 5, 14]}
        self.entities[-1]["pos"] = [2.5, 1.0, 13.5]
        _, c = self.check("iron", output=[5, 1, 5])
        self.assertEqual(c["scare"]["status"], "fail")

    def test_iron_stale_sleep(self):
        self.iron_setup()
        self.tick = 100000
        _, c = self.check("iron", output=[5, 1, 5])
        self.assertEqual(c["villagers_slept"]["status"], "fail")

    def test_iron_sleep_without_permission(self):
        self.iron_setup()
        self.nbt_error = "No NBT reply. Check server debug query permission."
        r, c = self.check("iron", output=[5, 1, 5], platform={"from": [-20, 1, -20], "to": [30, 1, 30]})
        self.assertEqual(c["villagers_slept"]["status"], "unknown")
        self.assertEqual(r["status"], "INCOMPLETE")
        self.assertEqual(self.calls.count("inspect_nbt"), 1)

    def test_iron_existing_golem(self):
        self.iron_setup()
        self.entities.append(dict(uuid="g", type="minecraft:iron_golem", pos=[4.5, 1.0, 4.5]))
        _, c = self.check("iron", output=[5, 1, 5])
        self.assertEqual(c["nearby_golems"]["status"], "warn")

    def test_iron_unreadable_spawn_volume(self):
        self.iron_setup()
        self.unloaded.add((-5, 1, -5))
        _, c = self.check("iron", output=[5, 1, 5])
        self.assertEqual(c["golem_spawn_cells"]["status"], "unknown")

    def test_hostile_distance(self):
        self.survey_row = lambda p: dict(floor=p[1] == 1, space=p[1] == 1, light=0, sky=0)
        _, c = self.check("hostile", output=[5, 1, 5])
        self.assertEqual(c["afk_distance"]["status"], "pass")
        _, c = self.check("hostile", output=[5, 1, 5], afk=[3, 1, 3])
        self.assertEqual(c["afk_distance"]["status"], "fail")
        _, c = self.check("hostile", output=[5, 1, 5], afk=[3, 1, 400])
        self.assertGreater(c["afk_distance"]["bands"]["too_far"], 0)

    def test_hostile_lit(self):
        self.survey_row = lambda p: dict(floor=p[1] == 1, space=p[1] == 1, light=12, sky=0)
        _, c = self.check("hostile", output=[5, 1, 5])
        self.assertEqual(c["darkness"]["status"], "fail")

    def test_hostile_sky(self):
        self.survey_row = lambda p: dict(floor=p[1] == 1, space=p[1] == 1, light=0, sky=15)
        _, c = self.check("hostile", output=[5, 1, 5])
        self.assertEqual(c["sky_light"]["status"], "warn")

    def test_hostile_other_dimension(self):
        self.dimension = "minecraft:the_nether"
        self.survey_row = lambda p: dict(floor=p[1] == 1, space=p[1] == 1, light=5, sky=0)
        _, c = self.check("hostile", output=[5, 1, 5])
        self.assertEqual(c["darkness"]["status"], "unknown")

    def test_collection_open(self):
        r, c = self.check("collection", output=[5, 1, 5])
        self.assertEqual((r["status"], c["output_path"]["status"]), ("PASS", "pass"))
        self.assertNotIn("get_player_info", self.calls)

    def test_collection_unconnected(self):
        self.blocks[1, 3, 1] = hopper("east")
        _, c = self.check("collection", output=[5, 1, 5])
        self.assertEqual(c["output_path"]["unconnected"], [[1, 3, 1]])

    def test_collection_locked(self):
        self.blocks[5, 2, 5] = hopper(enabled=False)
        r, c = self.check("collection", output=[5, 1, 5])
        self.assertEqual(r["status"], "WARN")
        self.assertEqual(c["output_path"]["by_quality"], {"locked": 1})

    def test_collection_no_path(self):
        del self.blocks[5, 2, 5]
        r, c = self.check("collection", output=[5, 1, 5])
        self.assertEqual(c["output_path"]["status"], "fail")

    def test_output_outside(self):
        r, c = self.check("collection", output=[50, 1, 5])
        self.assertEqual(r["status"], "INCOMPLETE")


class RegistrationTests(FakeMod):
    def test_shape(self):
        self.assertEqual(set(self.handlers), {"trace_item_flow", "check_hopper_network", "check_farm_conditions",
                                              "observe_inventory", "measure_production"})
        for t in self.handlers.values():
            self.assertEqual(t["inputSchema"]["type"], "object")
            json.dumps(t["inputSchema"])

    def test_no_name_collision(self):
        others = {t["name"] for t in server.TOOLS if t["handler"].__module__ != "farm_tools"}
        self.assertFalse(others & set(self.handlers))

    def test_missing_argument(self):
        with self.assertRaisesRegex(server.ToolInput, "Missing"):
            self.run_tool("trace_item_flow")


if __name__ == "__main__":
    unittest.main()
