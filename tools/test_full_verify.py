"""Offline tests for verify_block_states and verify_complete. No game, no network."""
import json
import pathlib
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "mcp-server"))
import full_verify
import server


DEFAULTS = {
    "minecraft:oak_stairs": "minecraft:oak_stairs[facing=north,half=bottom,shape=straight,waterlogged=false]",
    "minecraft:stone": "minecraft:stone",
}
STAIRS = "minecraft:oak_stairs[facing=north,half=bottom,shape=straight,waterlogged=false]"
READ_ONLY = {"scan_region", "rotate_palette", "describe_block_type", "build_status", "inspect_nbt", "get_player_info"}


class FakeMod:
    def __init__(self):
        self.blocks = {}
        self.unloaded = set()
        self.entities = []
        self.nbt = {}
        self.nbt_error = None
        self.player = [0, 0, 0]
        self.world = "w1"
        self.worlds = None
        self.job = None
        self.rotated = {}
        self.calls = []

    def __call__(self, name, args, **kwargs):
        self.calls.append((name, args))
        if name == "build_status":
            return {"current": self.job, "queued_jobs": 0}
        if name == "rotate_palette":
            return {k: self.rotated.get(v, v) for k, v in args["palette"].items()}
        if name == "describe_block_type":
            if args["block"] not in DEFAULTS:
                raise server.ModError("Unknown block")
            return {"default_state": DEFAULTS[args["block"]]}
        if name == "get_player_info":
            return {"pos": self.player}
        if name == "inspect_nbt":
            if self.nbt_error:
                raise server.ModError(self.nbt_error)
            key = tuple(args["pos"]) if "pos" in args else args["uuid"]
            if key not in self.nbt:
                raise server.ModError("No server NBT returned")
            return {"nbt": self.nbt[key]}
        if name == "scan_region":
            a, b = args["from"], args["to"]
            lo, hi = list(map(min, a, b)), list(map(max, a, b))
            palette, layers = {}, []
            for y in range(lo[1], hi[1] + 1):
                rows = []
                for z in range(lo[2], hi[2] + 1):
                    row = []
                    for x in range(lo[0], hi[0] + 1):
                        if (x, y, z) in self.unloaded:
                            row.append("?")
                        else:
                            state = self.blocks.get((x, y, z), "minecraft:air")
                            row.append(str(palette.setdefault(state, len(palette))))
                    rows.append(" ".join(row))
                layers.append(rows)
            world = self.worlds.pop(0) if self.worlds else self.world
            out = dict(origin=lo, size=[h - l + 1 for l, h in zip(lo, hi)], layers=layers,
                       palette=[dict(index=i, state=s) for s, i in palette.items()],
                       world_id=world, dimension="minecraft:overworld")
            if args.get("include_entities"):
                out["entities"] = [e for e in self.entities
                                   if all(lo[i] <= e["pos"][i] < hi[i] + 1 for i in range(3))]
            return out
        raise AssertionError(f"unexpected mod call {name}")


class Base(unittest.TestCase):
    def setUp(self):
        self.mod = FakeMod()
        for key, value in (("mod_tool", self.mod), ("settle", lambda: None),
                           ("load_mod_config", lambda: {"maxScanVolume": 32768})):
            p = patch.object(server, key, value)
            p.start()
            self.addCleanup(p.stop)
        self.tools = {t["name"]: t for t in full_verify.tools(server)}

    def call(self, name, **args):
        return json.loads(self.tools[name]["handler"](args))

    def states(self, rows=("A",), palette=None, origin=(0, 0, 0), **args):
        bp = {"palette": palette or {"A": "minecraft:stone"}, "layers": [list(rows)], "origin": list(origin)}
        return self.call("verify_block_states", blueprint=bp, **args)

    def complete(self, **args):
        args.setdefault("from", [0, 0, 0])
        return self.call("verify_complete", **args)


class BlockStateTests(Base):
    def test_exact_match(self):
        self.mod.blocks[0, 0, 0] = "minecraft:stone"
        out = self.states()
        self.assertEqual("PASS", out["status"])
        self.assertEqual(1, out["coverage"]["compared"])

    def test_missing_extra_wrong_block(self):
        self.mod.blocks[1, 0, 0] = "minecraft:dirt"
        self.mod.blocks[2, 0, 0] = "minecraft:stone"
        out = self.states(("AAB",), {"A": "minecraft:stone", "B": "minecraft:air"})
        self.assertEqual("FAIL", out["status"])
        self.assertEqual({"missing": 1, "wrong_block": 1, "extra": 1}, out["mismatches"])

    def test_air_variants_are_equal(self):
        self.mod.blocks[0, 0, 0] = "minecraft:cave_air"
        self.assertEqual("PASS", self.states(palette={"A": "minecraft:air"})["status"])

    def test_namespace_is_optional(self):
        self.mod.blocks[0, 0, 0] = "minecraft:stone"
        self.assertEqual("PASS", self.states(palette={"A": "stone"})["status"])

    def test_every_named_property(self):
        self.mod.blocks[0, 0, 0] = STAIRS
        out = self.states(palette={"A": "minecraft:oak_stairs[facing=east,half=top,shape=straight]"})
        self.assertEqual("FAIL", out["status"])
        self.assertEqual({"facing": ["east", "north"], "half": ["top", "bottom"]}, out["examples"][0]["properties"])

    def test_property_the_block_does_not_have(self):
        self.mod.blocks[0, 0, 0] = "minecraft:stone"
        out = self.states(palette={"A": "minecraft:stone[lit=true]"})
        self.assertEqual({"lit": ["true", None]}, out["examples"][0]["properties"])

    def test_unspecified_at_default(self):
        self.mod.blocks[0, 0, 0] = STAIRS
        out = self.states(palette={"A": "minecraft:oak_stairs[facing=north]"}, unspecified="default")
        self.assertEqual("PASS", out["status"])

    def test_unspecified_modes(self):
        self.mod.blocks[0, 0, 0] = STAIRS.replace("waterlogged=false", "waterlogged=true")
        palette = {"A": "minecraft:oak_stairs[facing=north]"}
        report = self.states(palette=palette)
        self.assertEqual("PASS", report["status"])
        self.assertEqual({"waterlogged": ["false", "true"]},
                         report["unspecified_nondefault"]["examples"][0]["properties"])
        strict = self.states(palette=palette, unspecified="default")
        self.assertEqual("FAIL", strict["status"])
        self.mod.calls.clear()
        ignored = self.states(palette=palette, unspecified="ignore")
        self.assertEqual("PASS", ignored["status"])
        self.assertNotIn("describe_block_type", [name for name, _ in self.mod.calls])

    def test_explicit_non_default_is_not_reported_as_unspecified(self):
        self.mod.blocks[0, 0, 0] = STAIRS.replace("half=bottom", "half=top")
        out = self.states(palette={"A": "minecraft:oak_stairs[half=top]"}, unspecified="default")
        self.assertEqual("PASS", out["status"])

    def test_defaults_unavailable(self):
        self.mod.blocks[0, 0, 0] = "minecraft:lever[powered=true]"
        palette = {"A": "minecraft:lever"}
        self.assertEqual("INCOMPLETE", self.states(palette=palette, unspecified="default")["status"])
        out = self.states(palette=palette)
        self.assertEqual("PASS", out["status"])
        self.assertEqual(["minecraft:lever"], out["unspecified_nondefault"]["defaults_unavailable"])

    def test_blank_and_strict_empty(self):
        self.mod.blocks[0, 0, 0] = "minecraft:stone"
        self.mod.blocks[1, 0, 0] = "minecraft:dirt"
        self.assertEqual("PASS", self.states(("A ",))["status"])
        out = self.states(("A ",), strict_empty=True)
        self.assertEqual("FAIL", out["status"])
        self.assertEqual({"extra": 1}, out["mismatches"])

    def test_strict_empty_covers_short_rows(self):
        for x, z in ((0, 0), (1, 0), (0, 1), (1, 1)):
            self.mod.blocks[x, 0, z] = "minecraft:stone"
        self.assertEqual("PASS", self.states(("AA", "A"))["status"])
        out = self.states(("AA", "A"), strict_empty=True)
        self.assertEqual([1, 0, 1], out["examples"][0]["pos"])

    def test_only_blanks_is_incomplete(self):
        out = self.states((" ",))
        self.assertEqual("INCOMPLETE", out["status"])

    def test_unloaded_is_never_pass(self):
        self.mod.blocks[0, 0, 0] = "minecraft:stone"
        self.mod.unloaded.add((1, 0, 0))
        out = self.states(("AA",))
        self.assertEqual("INCOMPLETE", out["status"])
        self.assertEqual(1, out["coverage"]["unreadable"])

    def test_known_failure_survives_partial_coverage(self):
        self.mod.unloaded.add((1, 0, 0))
        out = self.states(("AA",))
        self.assertEqual("FAIL", out["status"])
        self.assertTrue(out["incomplete"])

    def test_void_air_is_unreadable(self):
        self.mod.blocks[0, 0, 0] = "minecraft:void_air"
        self.assertEqual("INCOMPLETE", self.states(palette={"A": "minecraft:air"})["status"])

    def test_unknown_cell_in_saved_blueprint(self):
        self.mod.blocks[0, 0, 0] = "minecraft:stone"
        out = self.states(("A?",))
        self.assertEqual("INCOMPLETE", out["status"])
        self.assertEqual(1, out["coverage"]["unknown_in_blueprint"])

    def test_world_change_overrides_failures(self):
        self.mod.worlds = ["a", "b"]
        with patch.object(server, "load_mod_config", lambda: {"maxScanVolume": 1}):
            out = self.states(("AA",))
        self.assertEqual("INCOMPLETE", out["status"])
        self.assertIn("changed", out["incomplete"][0])

    def test_no_world_identity(self):
        self.mod.world = None
        self.mod.blocks[0, 0, 0] = "minecraft:stone"
        self.assertEqual("INCOMPLETE", self.states()["status"])

    def test_running_build(self):
        self.mod.job = {"job_id": 3}
        self.mod.blocks[0, 0, 0] = "minecraft:stone"
        self.assertEqual("INCOMPLETE", self.states()["status"])

    def test_tiling_and_examples_cap(self):
        with patch.object(server, "load_mod_config", lambda: {"maxScanVolume": 3}):
            out = self.states(("A" * 10,), max_examples=2)
        self.assertEqual(10, out["mismatches"]["missing"])
        self.assertEqual(2, len(out["examples"]))

    def test_origin_override(self):
        self.mod.blocks[-5, 70, 9] = "minecraft:stone"
        self.assertEqual("PASS", self.states(**{"from": [-5, 70, 9]})["status"])

    def test_blueprint_file(self):
        bp = {"palette": {"A": "minecraft:stone"}, "layers": [["A"]], "origin": [0, 0, 0]}
        self.mod.blocks[0, 0, 0] = "minecraft:stone"
        with patch.object(server, "load_blueprint", lambda _: bp):
            self.assertEqual("PASS", self.call("verify_block_states", blueprint_file="x")["status"])

    def test_bad_input(self):
        for args in (dict(palette={"B": "minecraft:stone"}), dict(palette={"A": "minecraft:chest{Items:[]}"}),
                     dict(rotation="sideways"), dict(unspecified="maybe"), dict(strict_empty="false"),
                     dict(max_examples=0), dict(fix=True)):
            with self.subTest(args), self.assertRaises(server.ToolInput):
                self.states(**args)


class RotationTests(Base):
    def test_positions(self):
        cases = {"none": (2, 0, 0), "clockwise_90": (0, 0, 2), "clockwise_180": (-2, 0, 0),
                 "counterclockwise_90": (0, 0, -2)}
        for rotation, far in cases.items():
            with self.subTest(rotation):
                self.mod.blocks = {far: "minecraft:stone"}
                self.assertEqual("PASS", self.states(("  A",), rotation=rotation)["status"])

    def test_states_are_rotated_by_the_mod(self):
        self.mod.rotated = {"minecraft:oak_stairs[facing=north]": "minecraft:oak_stairs[facing=east]"}
        self.mod.blocks[0, 0, 0] = STAIRS.replace("facing=north", "facing=east")
        palette = {"A": "minecraft:oak_stairs[facing=north]"}
        self.assertEqual("PASS", self.states(palette=palette, rotation="clockwise_90")["status"])
        self.assertEqual("FAIL", self.states(palette=palette)["status"])

    def test_continuous_points_agree_with_cells(self):
        for rotation in full_verify.YAW_TURN:
            for dx, dz in ((0, 0), (3, 1), (-2, 5)):
                x, z = full_verify.rotate_point(dx + 0.5, dz + 0.5, rotation)
                cx, _, cz = server._rotate_offset(dx, 0, dz, rotation)
                self.assertEqual((cx + 0.5, cz + 0.5), (x, z))


class SnbtTests(unittest.TestCase):
    def test_parse(self):
        text = r'''{Items:[{Slot:0b,id:"minecraft:apple",count:3}], a:1.5f, b:-2L, on:true, "q k":'it\'s',
                    arr:[I; 1, -2], word:hello, d:2.0d, e:1e3, u:"\u00e7"}'''
        self.assertEqual({"Items": [{"Slot": 0, "id": "minecraft:apple", "count": 3}], "a": 1.5, "b": -2, "on": 1,
                          "q k": "it's", "arr": [1, -2], "word": "hello", "d": 2.0, "e": 1000.0, "u": "ç"},
                         full_verify.parse_snbt(text))

    def test_malformed(self):
        for text in ("{", "{a:}", "{a:1} x", "[1 2]", "{a 1}", '{a:"x}'):
            with self.subTest(text), self.assertRaises(ValueError):
                full_verify.parse_snbt(text)

    def test_subset_and_exact(self):
        diff = full_verify.nbt_differences
        self.assertEqual([], diff({"a": 1}, {"a": 1, "b": 2}))
        self.assertEqual(1, len(diff({"a": 1}, {"a": 1, "b": 2}, exact=True)))
        self.assertEqual([], diff({"f": 1.1}, {"f": 1.100000023841858}))
        self.assertEqual(1, len(diff({"a": [1]}, {"a": [1, 2]})))
        self.assertEqual(1, len(diff({"a": "1"}, {"a": 1})))
        self.assertEqual([], diff({"t": {"text": "Hi"}}, {"t": "Hi"}))

    def test_inventory(self):
        diff = full_verify.inventory_differences
        apple = {"Slot": 1, "id": "minecraft:apple"}
        self.assertEqual([], diff([apple], [{**apple, "count": 1}]))
        self.assertEqual(1, len(diff([apple], [{**apple, "Slot": 2}, apple])))
        self.assertEqual(1, len(diff([apple], [{**apple, "components": {"minecraft:damage": 4}}])))


class BlockDataTests(Base):
    def setUp(self):
        super().setUp()
        self.mod.blocks[0, 0, 0] = "minecraft:chest[facing=north]"
        self.mod.nbt[0, 0, 0] = {"id": "minecraft:chest", "x": 0, "y": 0, "z": 0,
                                 "Items": [{"Slot": 4, "id": "minecraft:diamond", "count": 2}]}
        self.snbt = '{Items:[{Slot:4b,id:"minecraft:diamond",count:2}]}'

    def data(self, **entry):
        return self.complete(block_entities=[{"pos": [0, 0, 0], **entry}])

    def test_inventory_pass(self):
        out = self.data(snbt=self.snbt)
        self.assertEqual("PASS", out["status"])
        self.assertEqual(["blocks", "entities"], out["not_requested"])

    def test_exact_mode_ignores_position_and_implicit_id(self):
        self.assertEqual("PASS", self.data(snbt=self.snbt, match="exact")["status"])

    def test_wrong_count(self):
        out = self.data(snbt=self.snbt.replace("count:2", "count:3"))
        self.assertEqual("FAIL", out["status"])

    def test_extra_item(self):
        self.mod.nbt[0, 0, 0]["Items"].append({"Slot": 5, "id": "minecraft:tnt", "count": 1})
        self.assertEqual("FAIL", self.data(snbt=self.snbt)["status"])

    def test_must_be_empty(self):
        self.assertEqual("FAIL", self.data(nbt={"Items": []})["status"])
        del self.mod.nbt[0, 0, 0]["Items"]
        self.assertEqual("PASS", self.data(nbt={"Items": []})["status"])

    def test_loot_table_is_not_empty(self):
        self.mod.nbt[0, 0, 0] = {"LootTable": "minecraft:chests/simple_dungeon"}
        self.assertEqual("FAIL", self.data(nbt={"Items": []})["status"])

    def test_block_gone(self):
        self.mod.blocks.clear()
        out = self.data(snbt=self.snbt)
        self.assertEqual({"missing_block_entity": 1}, out["sections"]["block_data"]["mismatches"])

    def test_unloaded(self):
        self.mod.unloaded.add((0, 0, 0))
        self.assertEqual("INCOMPLETE", self.data(snbt=self.snbt)["status"])

    def test_no_permission_stops_after_one_query(self):
        self.mod.nbt_error = "No NBT reply. Check server debug query permission."
        entries = []
        for x in range(5):
            self.mod.blocks[x, 0, 0] = "minecraft:chest"
            entries.append({"pos": [x, 0, 0], "nbt": {"Items": []}})
        out = self.complete(block_entities=entries)
        self.assertEqual("INCOMPLETE", out["status"])
        self.assertEqual(1, sum(name == "inspect_nbt" for name, _ in self.mod.calls))

    def test_blueprint_data_is_rotated(self):
        self.mod.blocks = {(0, 0, 1): "minecraft:oak_sign"}
        self.mod.nbt = {(0, 0, 1): {"front_text": {"messages": ["Fırın", "", "", ""]}, "is_waxed": 0}}
        bp = {"palette": {"S": "minecraft:oak_sign"}, "layers": [[" S"]],
              "block_entities": [{"pos": [1, 0, 0], "snbt": '{front_text:{messages:["Fırın","","",""]}}'}]}
        out = self.complete(blueprint=bp, rotation="clockwise_90")
        self.assertEqual("PASS", out["status"], out)

    def test_invalid_snbt_is_rejected_before_any_read(self):
        with self.assertRaises(server.ToolInput):
            self.data(snbt="{broken")
        self.assertEqual([], self.mod.calls)

    def test_blocks_fail_and_data_pass_are_separate(self):
        bp = {"palette": {"A": "minecraft:barrel"}, "layers": [["A"]]}
        out = self.complete(blueprint=bp, block_entities=[{"pos": [0, 0, 0], "snbt": self.snbt}])
        self.assertEqual("FAIL", out["status"])
        self.assertEqual("FAIL", out["sections"]["blocks"]["status"])
        self.assertEqual("PASS", out["sections"]["block_data"]["status"])


class EntityTests(Base):
    def add(self, uuid, pos, kind="minecraft:block_display", **extra):
        self.mod.entities.append(dict(uuid=uuid, type=kind, pos=list(pos), yaw=0, **extra))

    def expect(self, **entry):
        return {"type": "block_display", "at": [0.5, 1, 0.5], **entry}

    def test_found(self):
        self.add("a", (0.5, 1, 0.5), display={"block_state": {"Name": "minecraft:gold_block"}})
        out = self.complete(entities=[self.expect(display={"block_state": {"Name": "minecraft:gold_block"}})])
        self.assertEqual("PASS", out["status"])

    def test_missing_nearby_is_fail(self):
        out = self.complete(entities=[self.expect()])
        self.assertEqual({"missing_entity": 1}, out["sections"]["entities"]["mismatches"])

    def test_missing_far_away_is_incomplete(self):
        self.mod.player = [500, 0, 0]
        self.assertEqual("INCOMPLETE", self.complete(entities=[self.expect()])["status"])

    def test_wrong_display_data(self):
        self.add("a", (0.5, 1, 0.5), display={"block_state": "minecraft:air"})
        out = self.complete(entities=[self.expect(display={"block_state": "minecraft:gold_block"})])
        self.assertEqual("FAIL", out["status"])

    def test_display_data_not_supplied(self):
        self.add("a", (0.5, 1, 0.5))
        out = self.complete(entities=[self.expect(display={"block_state": "minecraft:gold_block"})])
        self.assertEqual("INCOMPLETE", out["status"])

    def test_count_needs_distinct_entities(self):
        self.add("a", (0.5, 1, 0.5))
        self.assertEqual("FAIL", self.complete(entities=[self.expect(count=2)])["status"])
        self.add("b", (0.5, 1, 0.5))
        self.assertEqual("PASS", self.complete(entities=[self.expect(count=2)])["status"])

    def test_assignment_is_not_greedy(self):
        self.add("a", (0.5, 1, 0.5))
        self.add("b", (1.5, 1, 0.5))
        out = self.complete(entities=[self.expect(tolerance=1.1), self.expect(tolerance=0.1)])
        self.assertEqual("PASS", out["status"])

    def test_tags_come_from_server_nbt(self):
        self.add("a", (0.5, 1, 0.5))
        self.mod.nbt["a"] = {"Tags": ["kafe", "masa"]}
        self.assertEqual("PASS", self.complete(entities=[self.expect(tags=["kafe"])])["status"])
        self.assertEqual("FAIL", self.complete(entities=[self.expect(tags=["baska"])])["status"])
        self.mod.nbt_error = "No NBT reply. Check server debug query permission."
        self.assertEqual("INCOMPLETE", self.complete(entities=[self.expect(tags=["kafe"])])["status"])

    def test_snbt_entity_expectation(self):
        self.add("a", (0.5, 1, 0.5))
        self.mod.nbt["a"] = {"view_range": 2.0}
        self.assertEqual("PASS", self.complete(entities=[self.expect(nbt="{view_range:2.0f}")])["status"])

    def test_rotated_position_and_yaw(self):
        self.add("a", (0.75, 1, 2.25), kind="minecraft:armor_stand")
        self.mod.entities[0]["yaw"] = 90
        entry = {"type": "armor_stand", "at": [2.25, 1, 0.25], "yaw": 0}
        self.assertEqual("PASS", self.complete(entities=[entry], rotation="clockwise_90")["status"])
        self.assertEqual("FAIL", self.complete(entities=[entry])["status"])

    def test_yaw_wraps(self):
        self.add("a", (0.5, 1, 0.5))
        self.mod.entities[0]["yaw"] = -180
        self.assertEqual("PASS", self.complete(entities=[self.expect(yaw=180)])["status"])

    def test_exclusive(self):
        self.mod.blocks[0, 0, 0] = "minecraft:stone"
        bp = {"palette": {"A": "minecraft:stone"}, "layers": [["A"], [" "]]}
        self.add("a", (0.5, 1, 0.5))
        args = dict(blueprint=bp, exclusive_entities=["*_display"])
        self.assertEqual("FAIL", self.complete(**args)["status"])
        self.assertEqual("PASS", self.complete(**args, entities=[self.expect()])["status"])
        self.add("b", (0.5, 1, 0.5))
        out = self.complete(**args, entities=[self.expect()])
        self.assertEqual({"unexpected_entity": 1}, out["sections"]["entities"]["mismatches"])

    def test_exclusive_far_from_player_is_incomplete(self):
        self.mod.blocks[0, 0, 0] = "minecraft:stone"
        self.mod.player = [500, 0, 0]
        bp = {"palette": {"A": "minecraft:stone"}, "layers": [["A"]]}
        out = self.complete(blueprint=bp, exclusive_entities=["*_display"])
        self.assertEqual("INCOMPLETE", out["status"])
        self.assertEqual("PASS", out["sections"]["blocks"]["status"])

    def test_bad_input(self):
        for args in (dict(entities=[{"type": "pig"}]), dict(entities=[self.expect(count=0)]),
                     dict(entities=[self.expect(colour="red")]), dict(exclusive_entities=["*"]), {},
                     dict(rotation="clockwise_90", entities=[self.expect(display={"Rotation": [0, 0]})])):
            with self.subTest(args), self.assertRaises(server.ToolInput):
                self.complete(**args)


class ContractTests(Base):
    def test_definitions(self):
        self.assertEqual({"verify_block_states", "verify_complete"}, set(self.tools))
        for tool in self.tools.values():
            self.assertEqual({"name", "description", "handler", "inputSchema"}, set(tool))
            json.dumps(tool["inputSchema"])
            self.assertNotIn("fix", tool["inputSchema"]["properties"])

    def test_only_read_only_mod_calls(self):
        self.mod.entities.append(dict(uuid="a", type="minecraft:pig", pos=[0.5, 1, 0.5], yaw=0))
        self.mod.nbt["a"] = {"Tags": ["x"]}
        bp = {"palette": {"A": "minecraft:oak_stairs"}, "layers": [["A"]],
              "block_entities": [{"pos": [0, 0, 0], "nbt": {}}]}
        self.mod.blocks[0, 0, 0] = STAIRS
        self.mod.nbt[0, 0, 0] = {}
        self.complete(blueprint=bp, rotation="clockwise_180", entities=[{"type": "pig", "at": [0.5, 1, 0.5], "tags": ["x"]}])
        self.assertLessEqual({name for name, _ in self.mod.calls}, READ_ONLY)


if __name__ == "__main__":
    unittest.main()
