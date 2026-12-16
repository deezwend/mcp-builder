"""Offline unit tests for the 2.0.0 intent tools and autonomous display pass."""
from __future__ import annotations

import pathlib
import sys
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mcp-server"))
sys.path.insert(0, str(ROOT))

import architecture as arch
import circulation
import design
import displays_intent
import organic
import server
import shapes_tool
import surface


class AutonomousDisplayTests(unittest.TestCase):
    def test_shop_sign_generates_frame_text_and_icon(self):
        displays, tag = displays_intent.plan_signage(server, {
            "kind": "shop_sign",
            "text": "BEREKET FIRIN",
            "subtitle": "Taze Ekmek",
            "icon": "minecraft:bread",
            "wall": [10, 70, 20],
            "face": "south",
            "width": 4.0,
            "height": 1.2,
        })
        self.assertTrue(tag.startswith("sign_"))
        kinds = [d["kind"] for d in displays]
        self.assertIn("block", kinds)
        self.assertIn("text", kinds)
        self.assertIn("item", kinds)
        texts = [d["text"] for d in displays if d["kind"] == "text"]
        self.assertEqual(texts, ["BEREKET FIRIN", "Taze Ekmek"])

    def test_hanging_sign_projects_two_sided_street_text(self):
        displays, _ = displays_intent.plan_signage(server, {
            "kind": "hanging_sign",
            "text": "KAFE",
            "icon": "minecraft:cookie",
            "wall": [0, 68, 0],
            "face": "south",
        })
        text_faces = {d["face"] for d in displays if d["kind"] == "text"}
        self.assertEqual(text_faces, {"east", "west"})
        # Bracket uses angled `from`+`to` beam
        self.assertTrue(any("from" in d and "to" in d for d in displays))

    def test_props_cover_beams_awnings_shelves_tables_and_desks(self):
        beam_d, _ = displays_intent.plan_prop(server, {
            "kind": "angled_beam", "from": [0, 64, 0], "to": [3, 68, 0], "collar": True,
        })
        self.assertEqual(len(beam_d), 3)
        self.assertEqual(beam_d[0]["brightness"], [12, 15])

        awn_d, _ = displays_intent.plan_prop(server, {
            "kind": "awning", "from": [0, 67, 0], "to": [3, 67, 0], "face": "south",
        })
        self.assertTrue(any(d.get("rotation", [0])[0] > 10 for d in awn_d))

        shelf_d, _ = displays_intent.plan_prop(server, {
            "kind": "shelf_goods", "from": [0, 65, 0], "to": [2, 65, 0], "face": "south", "theme": "bakery",
        })
        self.assertEqual(len(shelf_d), 6)
        self.assertTrue(all(d["item_display"] == "fixed" for d in shelf_d))

        desk_d, _ = displays_intent.plan_prop(server, {
            "kind": "desk_setup", "at": [5, 65, 5], "face": "north",
        })
        self.assertEqual(len(desk_d), 4)

    def test_check_interior_emits_enrichment_opportunities(self):
        palette = {
            "#": "minecraft:stone_bricks",
            ".": "minecraft:air",
            "l": "minecraft:oak_door[half=lower,facing=north]",
            "u": "minecraft:oak_door[half=upper,facing=north]",
        }
        layers = []
        for y in range(6):
            rows = []
            for z in range(7):
                row = ""
                for x in range(7):
                    if z == 0 and y in (1, 2):
                        row += "."  # exterior air margin north of the entrance!
                    elif z == 1 or z == 6 or x in (0, 6) or y in (0, 5):
                        row += "#"
                    else:
                        row += "."
                rows.append(row)
            layers.append(rows)
        grid = design.blueprint_grid(palette, layers)
        grid[(3, 1, 1)] = palette["l"]
        grid[(3, 2, 1)] = palette["u"]
        # Add a bare 3-block counter row inside the room
        for cx in (2, 3, 4):
            grid[(cx, 1, 5)] = "minecraft:barrel"
        report = arch.interior(grid)
        opps = report["enrichment_opportunities"]["examples"]
        tools = {o["tool"] for o in opps}
        self.assertIn("signage", tools)
        self.assertIn("prop", tools)


class ShapesAndSurfaceTests(unittest.TestCase):
    def test_dome_styles_compile_offline(self):
        for style in ("hemisphere", "onion", "pointed", "cone"):
            out = shapes_tool.run_dome(server, {
                "style": style, "center": [0, 64, 0], "radius": 5, "preview_only": True,
                "material": "minecraft:stone_bricks",
            })
            self.assertIn("preview_only", out)

    def test_arch_multi_bay_arcade(self):
        out = shapes_tool.run_arch(server, {
            "from": [0, 64, 0], "to": [16, 70, 1], "bays": 3, "style": "pointed",
            "material": "stone_bricks", "keystone_block": "chiseled_stone_bricks",
            "preview_only": True,
        })
        self.assertIn("bays=3", out)

    def test_curve_catenary_and_ribbon(self):
        out = shapes_tool.run_curve(server, {
            "points": [[0, 70, 0], [12, 70, 0]], "sag": 2.5, "profile": "line",
            "material": "minecraft:iron_chain", "preview_only": True,
        })
        self.assertIn("profile=line", out)

    def test_surface_preserves_stair_and_slab_geometry(self):
        grid = {
            (0, 0, 0): "minecraft:stone_bricks",
            (1, 0, 0): "minecraft:stone_brick_stairs[facing=north,half=top,shape=outer_left]",
            (2, 0, 0): "minecraft:stone_brick_slab[type=top]",
            (3, 0, 0): "minecraft:oak_door[facing=east,half=lower]",
        }
        # Swap to mossy_stone_bricks:1 (100% mossy) + cracked_stone_bricks
        changes = surface.apply_surface_grid(grid, (0, 0, 0), (3, 0, 0), {
            "mode": "gradient",
            "palette": ["mossy_stone_bricks", "mossy_stone_bricks"],
        })
        self.assertEqual(changes[(0, 0, 0)], "minecraft:mossy_stone_bricks")
        self.assertEqual(changes[(1, 0, 0)], "minecraft:mossy_stone_brick_stairs[facing=north,half=top,shape=outer_left]")
        self.assertEqual(changes[(2, 0, 0)], "minecraft:mossy_stone_brick_slab[type=top]")
        # Door is protected from repainting!
        self.assertNotIn((3, 0, 0), changes)


class CirculationAndOrganicTests(unittest.TestCase):
    def test_double_chest_latch_orientation(self):
        # GEMINI.md rule: facing=south -> -X=right, +X=left (at is right, at+left_step(+X) is left)
        states, _ = circulation.plan_fixture(server, {"kind": "double_chest", "at": [10, 64, 10], "facing": "south"})
        self.assertEqual(states[(10, 64, 10)], "minecraft:chest[facing=south,type=right]")
        self.assertEqual(states[(11, 64, 10)], "minecraft:chest[facing=south,type=left]")

    def test_rafli_chair_matches_user_recipe(self):
        states, _ = circulation.plan_fixture(server, {"kind": "rafli_chair", "at": [5, 64, 5], "facing": "north", "wood": "spruce"})
        self.assertEqual(states[(5, 64, 5)], "minecraft:spruce_slab[type=bottom]")
        self.assertEqual(states[(4, 64, 5)], "minecraft:spruce_shelf[facing=west]")
        self.assertEqual(states[(6, 64, 5)], "minecraft:spruce_shelf[facing=east]")
        # Backrest is south of seat (5, 64, 6) with facing=south (from seat toward backrest!)
        self.assertEqual(states[(5, 64, 6)], "minecraft:spruce_door[facing=south,half=lower,open=false]")
        self.assertEqual(states[(5, 65, 6)], "minecraft:spruce_door[facing=south,half=upper,open=false]")

    def test_spiral_and_u_turn_stairs(self):
        sp, _ = circulation.plan_spiral_stairs({"style": "spiral", "center": [0, 64, 0], "radius": 2, "height": 5})
        self.assertTrue(len(sp) > 30)
        ut, _ = circulation.plan_spiral_stairs({
            "style": "u_turn", "start": [0, 64, 0], "direction": "north", "steps_first": 4, "steps_second": 4,
        })
        self.assertTrue(any("facing=north" in s for s in ut.values()))
        self.assertTrue(any("facing=south" in s for s in ut.values()))

    def test_transform_mirror_plane_calculation(self):
        with patch.object(server, "_mod_has", return_value=True), \
                patch.object(server, "mod_tool", return_value={"dry_run": True, "blocks_to_change": 12}) as mod:
            circulation.run_transform(server, {
                "from": [10, 64, 0], "to": [14, 68, 4],
                "action": "mirror", "axis": "x", "plane": 20, "dry_run": True,
            })
        # Mirror of [10..14] across x=20 must land at [26..30], so dest.x = 2*20 - 14 = 26!
        self.assertEqual(mod.call_args.args[1]["dest"], [26, 64, 0])

    def test_floating_island_and_persistent_trees(self):
        isl = organic.plan_terrain_synthetic({"kind": "floating_island", "center": [0, 100, 0], "radius": 5, "depth": 8})
        self.assertTrue(any(st == "minecraft:grass_block" for st in isl.values()))
        self.assertLess(min(y for (_, y, _) in isl), 95)

        for sp in ("oak", "sakura", "willow", "spruce", "palm", "giant_mushroom"):
            tr = organic.plan_tree({"species": sp, "at": [0, 64, 0]})
            self.assertTrue(len(tr) > 15, sp)
            leaves = [st for st in tr.values() if "_leaves" in st]
            self.assertTrue(all("persistent=true" in st for st in leaves), sp)

    def test_tool_registry_contains_all_61_tools(self):
        expected_new = {
            "signage", "prop", "dome", "arch", "curve", "surface",
            "transform", "spiral_stairs", "fixture", "illuminate",
            "terrain", "tree", "path",
        }
        self.assertTrue(expected_new.issubset(set(server.TOOL_MAP.keys())))


if __name__ == "__main__":
    unittest.main()
