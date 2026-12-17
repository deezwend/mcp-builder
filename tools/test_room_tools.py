"""Offline tests for mcp-server/room_tools.py. No game, no network: grids are built in memory and the
registered handlers run against a fake scan_region that refuses every other mod call."""
import json
import pathlib
import sys
import unittest
from itertools import product
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "mcp-server"))
import server
import room_tools as rt

AIR = "minecraft:air"
STONE = "minecraft:stone"


def mc(state):
    return "minecraft:" + state


def house(divider=False):
    """Stone box, outer walls x=2..12 and z=2..8, floor y=0, roof y=4, two cells of open margin, grass outside.
    Front door at (2,1,5) facing west. With divider, a wall at x=7 with an inner door at (7,1,5)."""
    g = {}
    for x, y, z in product(range(15), range(7), range(11)):
        inside = 2 <= x <= 12 and 2 <= z <= 8 and y <= 4
        solid = y == 0 or (inside and (x in (2, 12) or z in (2, 8) or y == 4 or (divider and x == 7)))
        g[x, y, z] = STONE if solid else AIR
    door(g, (2, 1, 5), "west")
    if divider:
        door(g, (7, 1, 5), "west")
    return g


def door(g, p, facing, kind="oak_door"):
    x, y, z = p
    g[x, y, z] = mc(f"{kind}[half=lower,facing={facing},open=false]")
    g[x, y + 1, z] = mc(f"{kind}[half=upper,facing={facing},open=false]")


def bed(g, foot, facing="east"):
    d = rt.DIR[facing]
    g[foot] = mc(f"red_bed[part=foot,facing={facing}]")
    g[rt.add(foot, d)] = mc(f"red_bed[part=head,facing={facing}]")


def chair(g, p=(5, 1, 4), faces="west", back_facing="east"):
    x, y, z = p
    g[p] = mc("oak_slab[type=bottom]")
    door(g, (x + 1, y, z), back_facing)
    g[x, y, z - 1] = mc("oak_shelf[facing=north]")
    g[x, y, z + 1] = mc("oak_shelf[facing=south]")


def codes(result, kind="hard_failures"):
    return set(result[kind]["by_code"])


def function(g, dimension=None, **args):
    return rt.functionality(g, [], args, dimension)


class Containers(unittest.TestCase):
    def test_chest_open(self):
        g = house()
        g[10, 1, 3] = mc("chest[facing=west,type=single]")
        r = function(g)
        self.assertEqual(r["status"], "PASS", r)
        self.assertEqual(r["objects"], {"chest": 1, "door": 2})

    def test_chest_lid_blocked(self):
        g = house()
        g[10, 1, 3] = mc("chest[facing=west,type=single]")
        g[10, 2, 3] = STONE
        self.assertIn("chest_lid_blocked", codes(function(g)))

    def test_chest_under_non_conductors(self):
        for block in ("glass", "oak_slab[type=top]", "oak_stairs[half=bottom]", "glowstone", "oak_leaves"):
            g = house()
            g[10, 1, 3] = mc("chest[facing=west,type=single]")
            g[10, 2, 3] = mc(block)
            self.assertNotIn("chest_lid_blocked", codes(function(g)), block)

    def test_double_chest_second_half_blocks(self):
        g = house()
        g[10, 1, 3] = mc("chest[facing=south,type=left]")
        g[9, 1, 3] = mc("chest[facing=south,type=right]")
        g[9, 2, 3] = STONE
        r = function(g, targets=[[10, 1, 3]])
        self.assertIn("chest_lid_blocked", codes(r), r)

    def test_double_chest_unpaired_is_advisory(self):
        g = house()
        g[10, 1, 3] = mc("chest[facing=south,type=left]")
        r = function(g)
        self.assertIn("chest_half_unpaired", codes(r, "advisories"))
        self.assertEqual(r["status"], "WARN")

    def test_ender_chest(self):
        g = house()
        g[10, 1, 3] = mc("ender_chest[facing=west]")
        g[10, 2, 3] = STONE
        self.assertIn("chest_lid_blocked", codes(function(g)))

    def test_barrel_ignores_block_above(self):
        g = house()
        g[10, 1, 3] = mc("barrel[facing=west]")
        g[10, 2, 3] = STONE
        self.assertEqual(function(g)["status"], "PASS")

    def test_chest_at_scan_edge(self):
        g = {p: s for p, s in house().items() if p[1] <= 1}
        g[10, 1, 3] = mc("chest[facing=west,type=single]")
        r = function(g, kinds=["chest"])
        self.assertIn("chest_lid_unscanned", codes(r, "unverified"))
        self.assertFalse(r["hard_failures"]["count"])


class Shulkers(unittest.TestCase):
    def run_lid(self, facing, block):
        g = house()
        p = (9, 2, 5)
        g[p] = mc(f"blue_shulker_box[facing={facing}]")
        if block:
            g[rt.add(p, rt.DIR[facing])] = mc(block)
        return function(g, kinds=["shulker"])

    def test_free(self):
        for facing in ("up", "down", "east", "north"):
            self.assertNotIn("shulker_lid_blocked", codes(self.run_lid(facing, None)))

    def test_full_block(self):
        for facing in ("up", "down", "east", "north"):
            self.assertIn("shulker_lid_blocked", codes(self.run_lid(facing, "stone")))

    def test_slab_half_matters(self):
        self.assertNotIn("shulker_lid_blocked", codes(self.run_lid("up", "oak_slab[type=top]")))
        self.assertIn("shulker_lid_blocked", codes(self.run_lid("up", "oak_slab[type=bottom]")))
        self.assertNotIn("shulker_lid_blocked", codes(self.run_lid("down", "oak_slab[type=bottom]")))
        self.assertIn("shulker_lid_blocked", codes(self.run_lid("down", "oak_slab[type=top]")))
        self.assertIn("shulker_lid_blocked", codes(self.run_lid("east", "oak_slab[type=top]")))

    def test_odd_shape_is_advisory(self):
        r = self.run_lid("up", "lantern[hanging=true]")
        self.assertIn("shulker_lid_uncertain", codes(r, "advisories"))
        self.assertNotIn("shulker_lid_blocked", codes(r))


class Beds(unittest.TestCase):
    def test_good(self):
        g = house()
        bed(g, (9, 1, 4))
        self.assertEqual(function(g, kinds=["bed"])["status"], "PASS")

    def test_missing_half(self):
        g = house()
        bed(g, (9, 1, 4))
        g[10, 1, 4] = AIR
        self.assertIn("bed_incomplete", codes(function(g)))

    def test_mismatched_facing(self):
        g = house()
        bed(g, (9, 1, 4))
        g[10, 1, 4] = mc("red_bed[part=head,facing=north]")
        self.assertIn("bed_incomplete", codes(function(g)))

    def test_obstructed_over_either_half(self):
        for x in (9, 10):
            g = house()
            bed(g, (9, 1, 4))
            g[x, 2, 4] = STONE
            self.assertIn("bed_obstructed", codes(function(g)))

    def test_glass_above_is_fine(self):
        g = house()
        bed(g, (9, 1, 4))
        g[10, 2, 4] = mc("glass")
        self.assertNotIn("bed_obstructed", codes(function(g)))

    def test_dimension(self):
        g = house()
        bed(g, (9, 1, 4))
        self.assertIn("bed_explodes", codes(function(g, "minecraft:the_nether")))
        self.assertNotIn("bed_explodes", codes(function(g, "minecraft:overworld")))

    def test_no_wakeup_space(self):
        g = house()
        bed(g, (9, 1, 4))
        for p in [(8, 1, 4), (11, 1, 4), (9, 1, 3), (10, 1, 3), (9, 1, 5), (10, 1, 5)]:
            g[p] = STONE
            g[rt.add(p, rt.UP)] = STONE
        self.assertIn("bed_no_wakeup_space", codes(function(g, kinds=["bed"]), "advisories"))


class Doors(unittest.TestCase):
    def test_good(self):
        self.assertEqual(function(house(), kinds=["door"])["status"], "PASS")

    def test_missing_upper(self):
        g = house()
        g[2, 2, 5] = AIR
        self.assertIn("door_incomplete", codes(function(g)))

    def test_unsupported(self):
        g = house()
        g[2, 0, 5] = AIR
        self.assertIn("door_unsupported", codes(function(g)))

    def test_blocked_side(self):
        g = house()
        g[3, 1, 5] = STONE
        g[3, 2, 5] = STONE
        self.assertIn("passage_blocked", codes(function(g, kinds=["door"])))

    def test_step_up_outside_without_lintel_is_advisory(self):
        g = house()
        g[1, 1, 5] = STONE
        g[2, 3, 5] = AIR
        r = function(g, kinds=["door"])
        self.assertIn("passage_step_up", codes(r, "advisories"))
        self.assertNotIn("passage_blocked", codes(r))

    def test_slab_in_front_is_advisory(self):
        g = house()
        g[3, 1, 5] = mc("oak_slab[type=bottom]")
        r = function(g, kinds=["door"])
        self.assertIn("passage_partial", codes(r, "advisories"))
        self.assertFalse(r["hard_failures"]["count"])

    def test_iron_door_without_activator(self):
        g = house()
        door(g, (2, 1, 5), "west", "iron_door")
        self.assertIn("iron_door_no_activator", codes(function(g, kinds=["door"]), "advisories"))
        g[1, 2, 6] = mc("stone_button[face=wall,facing=west]")
        self.assertNotIn("iron_door_no_activator", codes(function(g, kinds=["door"]), "advisories"))

    def test_chair_back_is_not_a_door(self):
        g = house()
        chair(g)
        self.assertEqual(function(g)["objects"], {"door": 2})

    def test_fence_gate(self):
        g = house()
        g[9, 1, 5] = mc("oak_fence_gate[facing=east]")
        self.assertEqual(function(g, kinds=["fence_gate"])["status"], "PASS")
        g[10, 1, 5] = STONE
        self.assertIn("passage_blocked", codes(function(g, kinds=["fence_gate"])))


class Stations(unittest.TestCase):
    def test_plain_stations(self):
        g = house()
        for z, n in enumerate(["crafting_table", "furnace[facing=west]", "smithing_table", "loom[facing=west]"]):
            g[11, 1, 3 + z] = mc(n)
        r = function(g, kinds=["station"])
        self.assertEqual(r["status"], "PASS", r)
        self.assertEqual(r["objects"], {"station": 4})

    def test_note_block(self):
        g = house()
        g[10, 1, 5] = mc("note_block")
        self.assertNotIn("note_block_muted", codes(function(g)))
        g[10, 2, 5] = STONE
        self.assertIn("note_block_muted", codes(function(g)))

    def test_anvil(self):
        g = house()
        g[10, 2, 5] = mc("anvil[facing=north]")
        self.assertIn("anvil_will_fall", codes(function(g)))

    def test_unlit_campfire(self):
        g = house()
        g[10, 1, 5] = mc("campfire[lit=false]")
        self.assertIn("campfire_unlit", codes(function(g, kinds=["station"]), "advisories"))


class Enchanting(unittest.TestCase):
    def setup_table(self, shelves):
        g = {(x, y, z): STONE if y == 0 else AIR for x, y, z in product(range(13), range(5), range(13))}
        t = (6, 1, 6)
        g[t] = mc("enchanting_table")
        ring = [(6 + x, 1 + y, 6 + z) for y in (0, 1) for x in range(-2, 3) for z in range(-2, 3)
                if (abs(x) == 2 or abs(z) == 2) and (x, z) != (0, 2)]
        for p in ring[:shelves]:
            g[p] = mc("bookshelf")
        return g

    def test_full_power(self):
        r = function(self.setup_table(15), kinds=["enchanting"])
        self.assertEqual(r["enchanting"][0]["power"], 15)
        self.assertNotIn("enchanting_power_low", codes(r, "advisories"))

    def test_low_is_advisory_unless_required(self):
        g = self.setup_table(6)
        self.assertIn("enchanting_power_low", codes(function(g, kinds=["enchanting"]), "advisories"))
        r = function(g, kinds=["enchanting"], min_enchant_power=10)
        self.assertIn("enchanting_power_below_required", codes(r))
        self.assertEqual(function(g, kinds=["enchanting"], min_enchant_power=6)["status"], "PASS")

    def test_blocker_between(self):
        g = {(x, y, z): STONE if y == 0 else AIR for x, y, z in product(range(13), range(5), range(13))}
        g[6, 1, 6] = mc("enchanting_table")
        g[8, 1, 7] = mc("bookshelf")
        counted, blocked, _ = rt.enchanting_power(g, (6, 1, 6))
        self.assertEqual((len(counted), len(blocked)), (1, 0))
        g[7, 1, 6] = mc("torch")
        counted, blocked, _ = rt.enchanting_power(g, (6, 1, 6))
        self.assertEqual(blocked, [((8, 1, 7), (7, 1, 6))])

    def test_chiseled_does_not_count(self):
        g = self.setup_table(0)
        g[8, 1, 6] = mc("chiseled_bookshelf[facing=west]")
        self.assertEqual(rt.enchanting_power(g, (6, 1, 6))[0], [])

    def test_clipped_ring_is_unverified(self):
        g = {p: s for p, s in self.setup_table(6).items() if p[0] <= 7}
        r = function(g, kinds=["enchanting"], min_enchant_power=15)
        self.assertIn("enchanting_unscanned", codes(r, "unverified"))
        self.assertNotIn("enchanting_power_below_required", codes(r))


class Accessibility(unittest.TestCase):
    def test_buried_chest(self):
        g = {(x, y, z): STONE for x, y, z in product(range(15), range(15), range(15))}
        g[7, 7, 7] = mc("barrel[facing=up]")
        self.assertIn("no_use_position", codes(function(g)))

    def test_clipped_is_not_hard(self):
        g = {(0, 0, 0): STONE, (0, 1, 0): mc("barrel[facing=up]"), (0, 2, 0): AIR}
        r = function(g)
        self.assertIn("access_unscanned", codes(r, "unverified"))
        self.assertFalse(r["hard_failures"]["count"])

    def test_reachable_through_wooden_door(self):
        g = house(divider=True)
        g[11, 1, 3] = mc("barrel[facing=west]")
        r = function(g, kinds=["barrel"], start=[1, 1, 5])
        self.assertEqual(r["status"], "PASS", r)
        self.assertEqual(r["route"], "checked from start")

    def test_sealed_off_from_start(self):
        g = house(divider=True)
        for y in (1, 2):
            g[7, y, 5] = STONE
        g[11, 1, 3] = mc("barrel[facing=west]")
        r = function(g, kinds=["barrel"], start=[4, 1, 5])
        self.assertIn("unreachable", codes(r))

    def test_sealed_off_with_outside_start(self):
        g = house(divider=True)
        for y in (1, 2):
            g[7, y, 5] = STONE
        g[11, 1, 3] = mc("barrel[facing=west]")
        r = function(g, kinds=["barrel"], start=[1, 1, 5])
        self.assertIn("unreachable", codes(r))

    def test_iron_door_route_is_unverified(self):
        g = house(divider=True)
        door(g, (7, 1, 5), "west", "iron_door")
        g[11, 1, 3] = mc("barrel[facing=west]")
        r = function(g, kinds=["barrel"], start=[4, 1, 5])
        self.assertIn("route_needs_redstone", codes(r, "unverified"))
        self.assertFalse(r["hard_failures"]["count"])

    def test_slab_floor_is_standable(self):
        g = house()
        for x, z in product(range(3, 12), range(3, 8)):
            g[x, 0, z] = mc("oak_slab[type=bottom]")
        g[11, 1, 3] = mc("barrel[facing=west]")
        self.assertNotIn("no_use_position", codes(function(g, kinds=["barrel"])))

    def test_walk_up_stairs_and_ladder(self):
        g = {(x, y, z): STONE if y == 0 else AIR for x, y, z in product(range(8), range(9), range(3))}
        g[2, 1, 1] = mc("oak_stairs[facing=east,half=bottom]")
        for z in range(3):
            g[3, 1, z] = g[3, 2, z] = STONE
        reached, _ = rt.walk_from(g, [(1, 1, 1)])
        self.assertIn((3, 3, 1), reached)
        g = {(x, y, z): STONE if y == 0 or x == 4 else AIR for x, y, z in product(range(8), range(10), range(3))}
        for y in range(1, 6):
            g[3, y, 1] = mc("ladder[facing=west]")
        reached, _ = rt.walk_from(g, [(2, 1, 1)])
        self.assertIn((3, 5, 1), reached)

    def test_required_target_missing(self):
        r = function(house(), targets=[[10, 1, 3]])
        self.assertIn("target_not_usable", codes(r))

    def test_bad_arguments(self):
        for args in (dict(kinds=["sofa"]), dict(kinds=[]), dict(reach=99), dict(min_enchant_power="15"),
                     dict(start=[500, 0, 0]), dict(start=[0, 0, 0])):
            with self.assertRaises(ValueError, msg=args):
                function(house(), **args)


class Geometry(unittest.TestCase):
    def test_ray_cells(self):
        self.assertEqual(list(rt.ray_cells((0.5, 0.5, 0.5), (3.5, 0.5, 0.5))),
                         [(0, 0, 0), (1, 0, 0), (2, 0, 0), (3, 0, 0)])
        self.assertEqual(list(rt.ray_cells((0.5, 0.5, 0.5), (-1.5, 0.5, 0.5))), [(0, 0, 0), (-1, 0, 0), (-2, 0, 0)])
        self.assertEqual(list(rt.ray_cells((0.5, 0.5, 0.5), (2.5, 2.5, 2.5))), [(0, 0, 0), (1, 1, 1), (2, 2, 2)])

    def test_opacity(self):
        for state, expected in [("glass", "clear"), ("tinted_glass", "opaque"), ("iron_bars", "clear"),
                                ("glass_pane", "clear"), ("stone", "opaque"), ("oak_leaves", "partial"),
                                ("jack_o_lantern", "opaque"), ("lantern", "partial"), ("oak_wall_sign", "clear"),
                                ("cobblestone_wall", "partial"), ("oak_slab[type=double]", "opaque")]:
            self.assertEqual(rt.opacity(mc(state)), expected, state)
        self.assertEqual(rt.opacity(None), "unknown")

    def test_articulation(self):
        corridor = {(x, 1, 0) for x in range(5)}
        self.assertEqual(rt.articulation_points(corridor), {(1, 1, 0), (2, 1, 0), (3, 1, 0)})
        self.assertEqual(rt.articulation_points({(x, 1, z) for x in range(3) for z in range(3)}), set())
        dumbbell = {(x, 1, z) for x in (0, 1, 3, 4) for z in (0, 1)} | {(2, 1, 0)}
        self.assertIn((2, 1, 0), rt.articulation_points(dumbbell))


class Layout(unittest.TestCase):
    def test_single_room(self):
        r = rt.layout(house(), [], {})
        self.assertEqual(r["rooms"]["count"], 1)
        self.assertFalse(r["hard_failures"]["count"], r)

    def test_two_rooms(self):
        r = rt.layout(house(divider=True), [], {})
        self.assertEqual(r["rooms"]["count"], 2)
        self.assertEqual([x["adjacent"] for x in r["rooms"]["examples"]], [[2], [1]])

    def test_sealed_room(self):
        g = house(divider=True)
        for y in (1, 2):
            g[7, y, 5] = STONE
        r = rt.layout(g, [], {})
        self.assertEqual(r["hard_failures"]["by_code"], {"sealed_area": 1}, r)

    def test_sealed_room_with_furniture_stays_sealed(self):
        g = house(divider=True)
        for y in (1, 2):
            g[7, y, 5] = STONE
        g[10, 1, 4] = mc("barrel[facing=up]")
        r = rt.layout(g, [], {})
        self.assertIn("sealed_area", codes(r))
        self.assertEqual(r["rooms"]["count"], 2)

    def test_dead_pocket_is_advisory(self):
        g = house()
        for p in [(10, 1, 3), (10, 1, 4), (11, 1, 4)]:
            for y in (1, 2, 3):
                g[p[0], y, p[2]] = STONE
        r = rt.layout(g, [], {})
        self.assertIn("dead_pocket", codes(r, "advisories"))
        self.assertNotIn("sealed_area", codes(r))

    def test_blocked_door(self):
        g = house()
        g[3, 1, 5] = g[3, 2, 5] = STONE
        self.assertIn("passage_blocked", codes(rt.layout(g, [], {})))

    def test_chokepoint(self):
        g = house()
        for z in range(3, 8):
            if z != 4:
                for y in (1, 2, 3):
                    g[7, y, z] = STONE
        self.assertIn("circulation_chokepoint", codes(rt.layout(g, [], {}), "advisories"))

    def test_crowded(self):
        g = house()
        for x, z in product(range(3, 12), (3, 7)):
            g[x, 1, z] = mc("barrel[facing=up]")
        for x, z in product(range(5, 12), (4, 6)):
            g[x, 1, z] = mc("barrel[facing=up]")
        self.assertIn("room_crowded", codes(rt.layout(g, [], {}), "advisories"))

    def test_bedroom_exterior_door(self):
        g = house()
        bed(g, (9, 1, 4))
        r = rt.layout(g, [], {})
        self.assertIn("privacy_exterior_door", codes(r, "advisories"))
        self.assertFalse(r["hard_failures"]["count"])

    def test_bedroom_as_through_room(self):
        g = house(divider=True)
        for z in range(3, 8):
            for y in (1, 2, 3):
                g[10, y, z] = STONE
        door(g, (10, 1, 5), "west")
        bed(g, (8, 1, 3))
        r = rt.layout(g, [], {})
        self.assertEqual(r["rooms"]["count"], 3)
        self.assertIn("privacy_through_room", codes(r, "advisories"))

    def test_nothing_detected(self):
        g = {(x, y, z): STONE if y == 0 else AIR for x, y, z in product(range(5), range(4), range(5))}
        r = rt.layout(g, [], {})
        self.assertEqual(r["status"], "INCOMPLETE")
        self.assertIn("no_rooms_detected", codes(r, "unverified"))


class Sightlines(unittest.TestCase):
    def check(self, g, expect="visible", required=True, target=(10, 2, 5)):
        return rt.sightlines(g, [], dict(windows=False, privacy=False, checks=[
            dict(eye=[4, 1, 5], target=list(target), expect=expect, required=required)]))

    def test_visible(self):
        r = self.check(house())
        self.assertEqual((r["status"], r["checks"][0]["result"]), ("PASS", "visible"))

    def test_blocked_required(self):
        g = house()
        g[7, 2, 5] = STONE
        r = self.check(g)
        self.assertIn("sightline_expectation", codes(r))
        self.assertEqual(r["checks"][0]["blocker"], [7, 2, 5])

    def test_blocked_optional(self):
        g = house()
        g[7, 2, 5] = STONE
        r = self.check(g, required=False)
        self.assertIn("sightline_expectation", codes(r, "advisories"))
        self.assertEqual(r["status"], "WARN")

    def test_hidden_expected(self):
        self.assertIn("sightline_expectation", codes(self.check(house(), "hidden")))
        g = house()
        g[7, 2, 5] = STONE
        self.assertEqual(self.check(g, "hidden")["status"], "PASS")

    def test_partial_never_hard(self):
        g = house()
        g[7, 2, 5] = mc("oak_leaves")
        for expect in ("visible", "hidden"):
            r = self.check(g, expect)
            self.assertIn("sightline_partial", codes(r, "advisories"))
            self.assertFalse(r["hard_failures"]["count"])

    def test_unscanned(self):
        g = house()
        del g[7, 2, 5]
        r = self.check(g)
        self.assertEqual(r["status"], "INCOMPLETE")

    def test_target_outside_scan(self):
        r = self.check(house(), target=(99, 2, 5))
        self.assertIn("sightline_unscanned", codes(r, "unverified"))

    def test_window_clear(self):
        g = house()
        g[7, 2, 2] = mc("glass_pane")
        r = rt.sightlines(g, [], dict(view_depth=2))
        self.assertEqual(r["windows"]["examples"], [dict(pos=[7, 2, 2], faces="north", clear_depth=2, ends="clear")])
        self.assertEqual(r["status"], "PASS")

    def test_window_blocked(self):
        g = house()
        g[7, 2, 2] = mc("glass")
        g[7, 2, 1] = STONE
        r = rt.sightlines(g, [], {})
        self.assertIn("window_view_blocked", codes(r, "advisories"))

    def test_window_clipped(self):
        g = house()
        g[7, 2, 2] = mc("glass")
        r = rt.sightlines(g, [], dict(view_depth=20))
        self.assertIn("window_view_clipped", codes(r, "unverified"))

    def test_glass_outside_any_room(self):
        g = house()
        g[1, 3, 9] = mc("glass")
        self.assertEqual(rt.sightlines(g, [], {})["windows"]["count"], 0)

    def test_bed_exposed(self):
        g = house()
        bed(g, (8, 1, 3))
        g[9, 2, 2] = mc("glass")
        r = rt.sightlines(g, [], dict(view_depth=2))
        self.assertIn("privacy_bed_visible", codes(r, "advisories"))

    def test_bed_hidden(self):
        g = house()
        bed(g, (8, 1, 3))
        r = rt.sightlines(g, [], {})
        self.assertEqual(r["bed_exposure"], [dict(bed=[9, 1, 3], visible_from=0)])


class Furniture(unittest.TestCase):
    def run_on(self, g, **args):
        return rt.furniture(g, [], args)

    def test_good_chair(self):
        g = house()
        chair(g)
        g[4, 1, 4] = mc("scaffolding")
        r = self.run_on(g)
        self.assertEqual(r["seats"]["examples"], [dict(pos=[5, 1, 4], kind="slab_chair", faces="west")])
        self.assertEqual(r["status"], "PASS", r)

    def test_back_orientation(self):
        g = house()
        chair(g, back_facing="west")
        self.assertIn("chair_back_orientation", codes(self.run_on(g), "advisories"))

    def test_faces_away_from_table(self):
        g = house()
        chair(g)
        g[5, 1, 6] = mc("scaffolding")
        self.assertIn("chair_faces_away_from_table", codes(self.run_on(g), "advisories"))

    def test_faces_wall(self):
        g = house()
        chair(g, p=(3, 1, 4))
        self.assertIn("chair_faces_wall", codes(self.run_on(g), "advisories"))

    def test_cushion_on_stair(self):
        g = house()
        g[5, 1, 4] = mc("oak_stairs[facing=east,half=bottom]")
        entity = dict(type="minecraft:cushion", block_pos=[5, 1, 4])
        r = rt.furniture(g, [entity], {})
        self.assertEqual(r["seats"]["examples"], [dict(pos=[5, 1, 4], kind="stair", faces="west")])

    def test_stairs_alone_are_not_seats(self):
        g = house()
        g[5, 1, 4] = mc("oak_stairs[facing=east,half=bottom]")
        self.assertEqual(self.run_on(g)["seats"]["count"], 0)

    def test_front_blocked(self):
        g = house()
        g[11, 1, 4] = mc("furnace[facing=east]")
        r = self.run_on(g)
        self.assertIn("front_blocked", codes(r, "advisories"))
        self.assertFalse(r["hard_failures"]["count"])

    def test_floating_bed_head(self):
        g = house()
        bed(g, (6, 1, 4))
        self.assertIn("bed_head_floating", codes(self.run_on(g), "advisories"))
        g = house()
        bed(g, (10, 1, 4))
        self.assertNotIn("bed_head_floating", codes(self.run_on(g), "advisories"))

    def test_door_blocked_is_hard(self):
        g = house()
        g[3, 1, 5] = mc("barrel[facing=up]")
        r = self.run_on(g)
        self.assertEqual(codes(r), {"furniture_blocks_door"})
        self.assertEqual(r["status"], "FAIL")

    def test_repetition_threshold(self):
        g = house()
        for x in range(4, 9):
            g[x, 1, 3] = mc("barrel[facing=up]")
        self.assertIn("repetitive_run", codes(self.run_on(g), "advisories"))
        self.assertNotIn("repetitive_run", codes(self.run_on(g, max_run=5), "advisories"))

    def test_bookshelves_may_repeat(self):
        g = house()
        for x in range(3, 12):
            g[x, 1, 3] = mc("bookshelf")
        self.assertNotIn("repetitive_run", codes(self.run_on(g), "advisories"))

    def test_repetitive_room(self):
        g = house()
        for x in (3, 5, 7, 9, 11):
            g[x, 1, 3] = g[x, 1, 7] = mc("barrel[facing=up]")
        self.assertIn("repetitive_room", codes(self.run_on(g), "advisories"))

    def test_squeeze(self):
        g = house()
        g[6, 1, 3] = mc("crafting_table")
        g[8, 1, 3] = mc("smithing_table")
        self.assertIn("circulation_squeeze", codes(self.run_on(g), "advisories"))

    def test_window_blocked(self):
        g = house()
        g[7, 1, 2] = mc("glass")
        g[7, 1, 3] = mc("barrel[facing=up]")
        self.assertIn("furniture_blocks_window", codes(self.run_on(g), "advisories"))

    def test_focus(self):
        g = house()
        chair(g, p=(9, 1, 5))
        target = [3, 2, 5]
        g[tuple(target)] = mc("glowstone")
        r = self.run_on(g, focus=target)
        self.assertEqual(r["focus"], [dict(seat=[9, 1, 5], view="visible", facing_focus=True)])
        for y in (1, 2, 3):
            for z in range(3, 8):
                g[6, y, z] = STONE
        self.assertIn("focus_blocked", codes(self.run_on(g, focus=target), "advisories"))

    def test_focus_behind(self):
        g = house()
        chair(g, p=(5, 1, 4))
        g[10, 2, 4] = mc("glowstone")
        r = self.run_on(g, focus=[10, 2, 4])
        self.assertFalse(r["focus"][0]["facing_focus"])


class Handlers(unittest.TestCase):
    """The registered tools, end to end, against a fake scan_region."""

    def setUp(self):
        self.grid = house()
        self.grid[10, 1, 3] = mc("chest[facing=west,type=single]")
        self.grid[10, 2, 3] = STONE
        self.calls = []
        self.holes = set()
        for key, value in (("mod_tool", self.fake), ("load_mod_config", lambda: {"maxScanVolume": 500}),
                           ("settle", lambda: None)):
            p = patch.object(server, key, value)
            p.start()
            self.addCleanup(p.stop)
        self.scenes = {"abc": dict(grid=house(), entities=[], world=("w", "minecraft:overworld"))}
        self.tools = {t["name"]: t for t in rt.tools(server, scenes=self.scenes)}

    def fake(self, name, args, **kwargs):
        self.calls.append(name)
        if name != "scan_region":
            raise AssertionError("read-only tools must only scan, got " + name)
        a, b = args["from"], args["to"]
        palette, index, layers = [], {}, []
        for y in range(a[1], b[1] + 1):
            rows = []
            for z in range(a[2], b[2] + 1):
                row = []
                for x in range(a[0], b[0] + 1):
                    if (x, y, z) in self.holes:
                        row.append("?")
                        continue
                    s = self.grid[x, y, z]
                    if s not in index:
                        index[s] = len(palette)
                        palette.append(dict(index=len(palette), state=s))
                    row.append(str(index[s]))
                rows.append(" ".join(row))
            layers.append(rows)
        return dict(origin=a, size=[b[i] - a[i] + 1 for i in range(3)], palette=palette, layers=layers,
                    world_id="w", dimension="minecraft:overworld", entities=[])

    def call(self, name, **args):
        return json.loads(self.tools[name]["handler"](args))

    box = {"from": [0, 0, 0], "to": [14, 6, 10]}

    def test_names_and_schemas(self):
        self.assertEqual(set(self.tools), {"check_functionality", "analyze_room_layout", "check_sightlines",
                                           "analyze_furniture"})
        for tool in self.tools.values():
            self.assertEqual(tool["inputSchema"]["type"], "object")
            self.assertIn("scene_id", tool["inputSchema"]["properties"])
            json.dumps(tool["inputSchema"])

    def test_no_name_collision(self):
        existing = {t["name"] for t in server.TOOLS if "room_tools" not in getattr(t["handler"], "__module__", "")}
        self.assertFalse(existing & set(self.tools))

    def test_live_scan(self):
        r = self.call("check_functionality", **self.box)
        self.assertEqual(r["status"], "FAIL")
        self.assertIn("chest_lid_blocked", codes(r))
        self.assertGreater(len(self.calls), 1)
        self.assertEqual(set(self.calls), {"scan_region"})

    def test_every_tool_is_read_only(self):
        for name in self.tools:
            self.call(name, **self.box)
        self.assertEqual(set(self.calls), {"scan_region"})

    def test_scene_id(self):
        for name in self.tools:
            self.call(name, scene_id="abc")
        self.assertFalse(self.calls)

    def test_scene_lookup_on_server(self):
        tools = {t["name"]: t for t in rt.tools(server)}
        handler = tools["analyze_room_layout"]["handler"]
        with self.assertRaises(server.ToolInput):
            handler(dict(scene_id="abc"))
        with patch.object(server, "PLAN_SCENES", self.scenes, create=True):
            self.assertEqual(json.loads(handler(dict(scene_id="abc")))["rooms"]["count"], 1)

    def test_incomplete_scan(self):
        self.holes = {(5, 2, 5)}
        with self.assertRaisesRegex(server.ToolInput, "INCOMPLETE"):
            self.call("analyze_furniture", **self.box)

    def test_input_errors(self):
        for args in ({}, {"from": [0, 0, 0]}, {**self.box, "scene_id": "abc"}, {"scene_id": "missing"},
                     {"from": [0, 0, 0], "to": [200, 200, 200]}):
            with self.assertRaises(server.ToolInput, msg=args):
                self.call("check_functionality", **args)
        with self.assertRaises(server.ToolInput):
            self.call("check_sightlines", checks=[{"eye": [1, 1, 1]}], **self.box)
        with self.assertRaises(server.ToolInput):
            self.call("analyze_furniture", max_run=1, **self.box)


if __name__ == "__main__":
    unittest.main()
