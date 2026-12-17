"""Offline tests for fluid_model, hazard_model and the fluid_tools MCP handlers. No game needed."""
import json
import pathlib
import sys
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "mcp-server"))
import fluid_model as fm
import fluid_tools
import hazard_model as hz
import server

AIR = "minecraft:air"
STONE = "minecraft:stone"
WATER = "minecraft:water[level=0]"
LAVA = "minecraft:lava[level=0]"


def space(lo, hi, state=AIR):
    return {(x, y, z): state for x in range(lo[0], hi[0] + 1)
            for y in range(lo[1], hi[1] + 1) for z in range(lo[2], hi[2] + 1)}


def floor(size=10, height=3):
    """Air box centred on x=z=0 with a stone floor at y=0."""
    g = space((-size, 0, -size), (size, height, size))
    g.update(space((-size, 0, -size), (size, 0, size), STONE))
    return g


def corridor(length=12):
    """One-wide stone trough along +x at y=1, closed on every side but the top."""
    g = space((-1, 0, -1), (length, 2, 1), STONE)
    g.update(space((0, 1, 0), (length - 1, 2, 0)))
    return g


def pool():
    g = space((0, 0, 0), (6, 4, 6))
    g.update(space((1, 0, 1), (5, 2, 5), STONE))
    g.update(space((2, 1, 2), (4, 2, 4)))
    return g


FILL = [{"from": [2, 1, 2], "to": [4, 2, 4]}]


def flow(grid, sources=(), ticks=2000, dimension="overworld", protected=(), **rule):
    return fm.Simulation(grid, fm.rules(dimension, **rule), protected).run(ticks, sources)


class Classification(unittest.TestCase):
    def kind(self, state):
        return fm.classify(state).kind

    def test_kinds(self):
        for state, expected in {
            AIR: "air", STONE: "solid", "minecraft:torch": "wash", "minecraft:redstone_wire": "wash",
            "minecraft:oak_fence": "loggable", "minecraft:oak_slab[type=bottom,waterlogged=true]": "wet",
            "minecraft:oak_slab[type=double]": "solid", "minecraft:oak_door": "solid", "minecraft:kelp": "wet",
            "minecraft:white_carpet": "uncertain", "create:shaft": "uncertain", "minecraft:sea_lantern": "solid",
            "minecraft:lantern": "loggable", "minecraft:stone_pressure_plate": "solid",
        }.items():
            self.assertEqual(self.kind(state), expected, state)

    def test_levels(self):
        self.assertEqual(fm.classify(WATER).fluid, fm.WATER)
        self.assertEqual(fm.classify("minecraft:water[level=3]").fluid.amount, 5)
        self.assertTrue(fm.classify("minecraft:lava[level=8]").fluid.falling)
        for level in range(9):
            self.assertEqual(fm.classify(f"minecraft:water[level={level}]").fluid.level, level)


class Flow(unittest.TestCase):
    def test_water_levels_and_reach(self):
        sim = flow(corridor(), [((0, 1, 0), "water")])
        self.assertEqual([sim.fluids[x, 1, 0].level for x in range(8)], list(range(8)))
        self.assertNotIn((8, 1, 0), sim.fluids)
        self.assertEqual(sim.status, "settled")

    def test_water_tick_timing(self):
        sim = flow(corridor(), [((0, 1, 0), "water")])
        self.assertEqual([sim.arrival[x, 1, 0] for x in range(1, 8)], [5 * x for x in range(1, 8)])

    def test_horizon(self):
        sim = flow(corridor(), [((0, 1, 0), "water")], ticks=12)
        self.assertEqual(sim.status, "horizon_reached")
        self.assertIn((2, 1, 0), sim.fluids)
        self.assertNotIn((3, 1, 0), sim.fluids)

    def test_event_limit(self):
        sim = fm.Simulation(floor(), fm.rules("overworld")).run(2000, [((0, 1, 0), "water")], max_events=3)
        self.assertEqual(sim.status, "event_limit")

    def test_time_limit(self):
        g = space((0, 0, 0), (63, 1, 63))
        g.update(space((0, 0, 0), (63, 0, 63), STONE))
        sources = [((x, 1, z), "water") for x in range(8, 64, 16) for z in range(8, 64, 16)]
        out = fm.simulate(g, fm.rules("overworld"), 2000, sources, max_seconds=0)
        self.assertEqual((out["status"], out["confidence"]), ("time_limit", "low"))

    def test_lava_overworld(self):
        sim = flow(corridor(), [((0, 1, 0), "lava")])
        self.assertEqual([sim.fluids[x, 1, 0].amount for x in range(4)], [8, 6, 4, 2])
        self.assertNotIn((4, 1, 0), sim.fluids)
        self.assertEqual(sim.arrival[3, 1, 0], 90)

    def test_lava_nether(self):
        sim = flow(corridor(), [((0, 1, 0), "lava")], dimension="nether")
        self.assertIn((7, 1, 0), sim.fluids)
        self.assertEqual(sim.arrival[7, 1, 0], 70)

    def test_diamond_on_open_floor(self):
        sim = flow(floor(), [((0, 1, 0), "water")])
        wet = {(x, z) for x, y, z in sim.fluids if y == 1}
        self.assertEqual(wet, {(x, z) for x in range(-7, 8) for z in range(-7, 8) if abs(x) + abs(z) <= 7})

    def test_prefers_nearest_drop(self):
        g = floor()
        g.update(space((-10, 0, -10), (10, 0, 10), STONE))
        g[2, 0, 0] = AIR
        sim = flow(g, [((0, 1, 0), "water")], ticks=5)
        self.assertIn((1, 1, 0), sim.fluids)
        for p in ((-1, 1, 0), (0, 1, 1), (0, 1, -1)):
            self.assertNotIn(p, sim.fluids)

    def test_falls_before_spreading(self):
        g = space((-3, 0, -3), (3, 6, 3))
        g.update(space((-3, 0, -3), (3, 0, 3), STONE))
        g[0, 4, 0] = STONE
        sim = flow(g, [((0, 5, 0), "water")], ticks=5)
        self.assertEqual(len([p for p in sim.fluids if p[1] == 5]), 5)
        g[0, 4, 0] = AIR
        sim = flow(g, [((0, 5, 0), "water")], ticks=5)
        self.assertEqual(set(sim.fluids), {(0, 5, 0), (0, 4, 0)})
        self.assertTrue(sim.fluids[0, 4, 0].falling)
        self.assertEqual(sim.came[0, 4, 0], "down")

    def test_unsupported_flow_drains(self):
        g = corridor()
        for x in range(1, 5):
            g[x, 1, 0] = f"minecraft:water[level={x}]"
        sim = flow(g)
        self.assertFalse(sim.fluids)
        self.assertEqual(sim.status, "settled")

    def test_boundary_fed_flow_is_kept(self):
        g = corridor()
        for p in [q for q in g if q[0] < 0]:
            del g[p]
        g[0, 1, 0] = "minecraft:water[level=3]"
        sim = flow(g)
        self.assertEqual(sim.fluids[0, 1, 0].level, 3)
        self.assertIn((0, 1, 0), sim.pinned_used)

    def test_infinite_water(self):
        g = corridor(3)
        sim = flow(g, [((0, 1, 0), "water"), ((2, 1, 0), "water")])
        self.assertTrue(sim.fluids[1, 1, 0].source)
        sim = flow(g, [((0, 1, 0), "water"), ((2, 1, 0), "water")], water_conversion=False)
        self.assertFalse(sim.fluids[1, 1, 0].source)

    def test_lava_conversion_off_by_default(self):
        g = corridor(3)
        sources = [((0, 1, 0), "lava"), ((2, 1, 0), "lava")]
        self.assertFalse(flow(g, sources).fluids[1, 1, 0].source)
        self.assertTrue(flow(g, sources, lava_conversion=True).fluids[1, 1, 0].source)

    def test_obsidian(self):
        g = corridor()
        g[1, 1, 0] = WATER
        g[0, 1, 0] = LAVA
        sim = flow(g)
        self.assertEqual(sim.formed[0, 1, 0][0], "obsidian")

    def test_cobblestone(self):
        g = corridor()
        g[0, 1, 0] = "minecraft:lava[level=2]"
        g[1, 1, 0] = WATER
        sim = flow(g)
        self.assertEqual(sim.formed[0, 1, 0][0], "cobblestone")

    def test_lava_onto_water_makes_stone(self):
        g = space((-1, 0, -1), (1, 4, 1), STONE)
        g[0, 1, 0] = WATER
        g[0, 2, 0] = AIR
        g[0, 3, 0] = AIR
        sim = fm.Simulation(g, fm.rules("overworld"))
        sim.put((0, 2, 0), fm.LAVA, None, None, 0)
        sim.tick((0, 2, 0), 30)
        self.assertEqual(sim.formed[0, 1, 0][0], "stone")


class Waterlogging(unittest.TestCase):
    def test_flowing_water_does_not_enter_dry_fence(self):
        g = corridor()
        g[3, 1, 0] = "minecraft:oak_fence[waterlogged=false]"
        sim = flow(g, [((0, 1, 0), "water")])
        self.assertNotIn((4, 1, 0), sim.fluids)
        self.assertFalse(sim.waterlogged)

    def test_source_placed_into_fence(self):
        g = corridor()
        g[0, 1, 0] = "minecraft:oak_fence[waterlogged=false]"
        sim = flow(g, [((0, 1, 0), "water")])
        self.assertIn((0, 1, 0), sim.waterlogged)
        self.assertEqual(sim.fluids[1, 1, 0].level, 1)

    def test_source_formation_waterlogs(self):
        g = corridor(3)
        g[1, 1, 0] = "minecraft:oak_fence[waterlogged=false]"
        sim = flow(g, [((0, 1, 0), "water"), ((2, 1, 0), "water")])
        self.assertIn((1, 1, 0), sim.waterlogged)

    def test_shape_seals_faces(self):
        g = space((-2, 0, -2), (2, 3, 2))
        g.update(space((-2, 0, -2), (2, 0, 2), STONE))
        g[0, 2, 0] = "minecraft:oak_slab[type=bottom,waterlogged=true]"
        sim = flow(g, ticks=5)
        self.assertNotIn((0, 1, 0), sim.fluids)
        self.assertIn((1, 2, 0), sim.fluids)
        g[0, 2, 0] = "minecraft:oak_slab[type=top,waterlogged=true]"
        sim = flow(g, ticks=5)
        self.assertIn((0, 1, 0), sim.fluids)

    def test_waterlogged_leaves_do_not_flow(self):
        g = floor(2)
        g[0, 1, 0] = "minecraft:oak_leaves[waterlogged=true]"
        self.assertFalse(flow(g).fluids)

    def test_lava_rejects_loggable(self):
        g = corridor()
        g[0, 1, 0] = "minecraft:oak_fence[waterlogged=false]"
        with self.assertRaises(ValueError):
            flow(g, [((0, 1, 0), "lava")])


class Reports(unittest.TestCase):
    def run_model(self, grid, sources, **kw):
        return fm.simulate(grid, fm.rules("overworld"), 2000, sources, **kw)

    def test_contained_is_high_confidence(self):
        out = self.run_model(corridor(), [((0, 1, 0), "water")])
        self.assertEqual(out["confidence"], "high")
        self.assertEqual(out["leaks"]["count"], 0)
        self.assertEqual(out["fluid"]["water"]["sources"], 1)
        self.assertEqual(out["fluid"]["water"]["by_level"], {str(i): 1 for i in range(8)})

    def test_leak_path(self):
        g = corridor(5)
        for p in [q for q in g if q[0] >= 5]:
            del g[p]
        out = self.run_model(g, [((0, 1, 0), "water")])
        leak = next(r for r in out["leaks"]["examples"] if r["direction"] == "east")
        self.assertEqual(leak["outside"], [5, 1, 0])
        self.assertEqual(leak["path"], [[0, 1, 0], [5, 1, 0]])
        self.assertEqual(out["confidence"], "medium")

    def test_protected_path_and_tick(self):
        zone = {"name": "vault", "from": [6, 1, 0], "to": [8, 1, 0]}
        out = self.run_model(corridor(), [((0, 1, 0), "water")], protected=[zone])
        hit = out["protected"][0]
        self.assertEqual((hit["name"], hit["first_tick"], hit["first_pos"], hit["cells"]), ("vault", 30, [6, 1, 0], 2))
        self.assertEqual(hit["path"], [[0, 1, 0], [6, 1, 0]])

    def test_probe(self):
        out = self.run_model(corridor(), [((0, 1, 0), "water")], probe=[(4, 1, 0), (11, 1, 0), (99, 1, 0)])
        wet, dry, outside = out["probe"]
        self.assertEqual((wet["level"], wet["amount"], wet["direction"], wet["tick"]), (4, 4, "east", 20))
        self.assertEqual(dry["state"], "air")
        self.assertEqual(outside["state"], "unknown")

    def test_washed(self):
        g = corridor()
        g[2, 1, 0] = "minecraft:torch"
        out = self.run_model(g, [((0, 1, 0), "water")])
        self.assertEqual(out["destroyed"]["examples"], [{"pos": [2, 1, 0], "block": "torch", "tick": 10}])

    def test_uncertain_runs_both_ways(self):
        g = corridor()
        g[2, 1, 0] = "create:shaft"
        zone = {"name": "far", "from": [4, 1, 0], "to": [5, 1, 0]}
        out = self.run_model(g, [((0, 1, 0), "water")], protected=[zone])
        self.assertEqual(out["confidence"], "low")
        self.assertEqual(out["protected"], [])
        self.assertEqual(out["if_uncertain_blocks_pass"]["additional_protected"][0]["name"], "far")

    def test_dynamic_note(self):
        g = corridor()
        g[11, 1, 0] = "minecraft:sponge"
        out = self.run_model(g, [((0, 1, 0), "water")])
        self.assertIn("dynamic_blocks", {n["kind"] for n in out["uncertainty"]})


class Watertight(unittest.TestCase):
    def test_tight(self):
        out = fm.watertight(pool(), "water", FILL)
        self.assertEqual((out["verdict"], out["body_cells"], out["open_surface_cells"]), ("TIGHT", 18, 9))

    def test_missing_wall_block(self):
        g = pool()
        g[1, 1, 3] = AIR
        out = fm.watertight(g, "water", FILL)
        self.assertEqual(out["verdict"], "LEAKS")
        self.assertEqual(out["leak_faces"]["examples"],
                         [{"from": [2, 1, 3], "to": [1, 1, 3], "direction": "west", "reason": "air"}])
        self.assertEqual(out["holes"]["count"], 1)

    def test_washable_floor(self):
        g = pool()
        g[3, 0, 3] = "minecraft:torch"
        out = fm.watertight(g, "water", FILL)
        self.assertEqual(out["leak_faces"]["examples"][0]["reason"], "washable")

    def test_existing_sources(self):
        g = pool()
        g.update(space((2, 1, 2), (4, 2, 4), WATER))
        self.assertEqual(fm.watertight(g, "water")["verdict"], "TIGHT")

    def test_already_flowing(self):
        g = pool()
        g.update(space((2, 1, 2), (4, 2, 4), WATER))
        g[1, 1, 3] = "minecraft:water[level=1]"
        out = fm.watertight(g, "water")
        self.assertEqual(out["leak_faces"]["examples"][0]["reason"], "already_flowing")

    def test_waterlogged_wall_leaks_outward(self):
        g = pool()
        g[1, 2, 3] = "minecraft:oak_fence[waterlogged=true]"
        out = fm.watertight(g, "water", FILL)
        self.assertEqual(out["verdict"], "LEAKS")
        self.assertEqual(out["waterlogged_in_contact"]["count"], 1)
        self.assertIn([0, 2, 3], [r["to"] for r in out["leak_faces"]["examples"]])

    def test_may_waterlog(self):
        g = space((0, 0, 0), (4, 2, 2), STONE)
        g.update(space((1, 1, 1), (3, 1, 1)))
        g[2, 1, 1] = "minecraft:oak_fence[waterlogged=false]"
        out = fm.watertight(g, "water", [{"from": [1, 1, 1], "to": [1, 1, 1]}, {"from": [3, 1, 1], "to": [3, 1, 1]}])
        self.assertEqual(out["verdict"], "INCONCLUSIVE")
        self.assertIn("may_waterlog", {r["reason"] for r in out["possible_leaks"]["examples"]})

    def test_dry_pocket(self):
        g = pool()
        g[3, 1, 3] = "minecraft:oak_stairs[waterlogged=false]"
        out = fm.watertight(g, "water", FILL)
        self.assertEqual(out["dry_pockets"]["count"], 1)

    def test_lava_contact(self):
        g = pool()
        g[1, 1, 3] = WATER
        out = fm.watertight(g, "lava", FILL)
        self.assertEqual(out["verdict"], "INCONCLUSIVE")
        self.assertIn("water_lava_contact", out["inconclusive_because"])

    def test_unknown_wall(self):
        g = pool()
        del g[1, 1, 3]
        out = fm.watertight(g, "water", FILL)
        self.assertEqual(out["verdict"], "INCONCLUSIVE")
        self.assertEqual(out["unverifiable_faces"]["count"], 1)

    def test_empty_body(self):
        self.assertEqual(fm.watertight(pool(), "water")["inconclusive_because"], ["no_fluid_body"])


class Gravity(unittest.TestCase):
    def column(self):
        g = space((0, 0, 0), (0, 8, 0))
        g[0, 0, 0] = STONE
        g[0, 4, 0] = STONE
        for y in (5, 6, 7):
            g[0, y, 0] = "minecraft:sand"
        return g

    def test_supported(self):
        self.assertEqual(hz.gravity(self.column(), set(), 0)[0], [])

    def test_chain_from_edit(self):
        g = self.column()
        g[0, 4, 0] = AIR
        events, after = hz.gravity(g, {(0, 4, 0)}, 0)
        self.assertEqual([e["cause"] for e in events], ["edit", "chain", "chain"])
        self.assertEqual([e["generation"] for e in events], [1, 2, 3])
        self.assertEqual([e["end"] for e in events], [[0, 1, 0], [0, 2, 0], [0, 3, 0]])
        self.assertEqual(after[0, 3, 0], "minecraft:sand")
        self.assertEqual(after[0, 7, 0], AIR)

    def test_powder_hardens(self):
        g = space((0, 0, 0), (0, 5, 0))
        g[0, 0, 0] = STONE
        g[0, 2, 0] = WATER
        g[0, 5, 0] = "minecraft:red_concrete_powder"
        events, after = hz.gravity(g, set(), 0)
        self.assertEqual(events[0]["outcome"], "hardens")
        self.assertEqual(after[0, 2, 0], "minecraft:red_concrete")

    def test_slab_makes_item(self):
        g = space((0, 0, 0), (0, 4, 0))
        g[0, 0, 0] = "minecraft:stone_slab[type=bottom]"
        g[0, 4, 0] = "minecraft:gravel"
        self.assertEqual(hz.gravity(g, set(), 0)[0][0]["outcome"], "drops_as_item")

    def test_torch_makes_item(self):
        g = space((0, 0, 0), (0, 4, 0))
        g[0, 0, 0] = STONE
        g[0, 1, 0] = "minecraft:torch"
        g[0, 4, 0] = "minecraft:sand"
        event = hz.gravity(g, set(), 0)[0][0]
        self.assertEqual((event["outcome"], event["end"]), ("drops_as_item", [0, 1, 0]))

    def test_below_box(self):
        g = space((0, 5, 0), (0, 8, 0))
        g[0, 8, 0] = "minecraft:sand"
        self.assertEqual(hz.gravity(g, set(), 5)[0][0]["outcome"], "falls_below_box")
        self.assertEqual(hz.gravity({(0, 5, 0): "minecraft:sand"}, set(), 5)[0][0]["outcome"], "unknown_support")

    def test_stalactite(self):
        g = space((0, 0, 0), (0, 5, 0))
        for y in (3, 4):
            g[0, y, 0] = "minecraft:pointed_dripstone[vertical_direction=down]"
        events, _ = hz.gravity(g, {(0, 5, 0)}, 0)
        self.assertEqual([e["cause"] for e in events], ["edit", "chain"])


class Instability(unittest.TestCase):
    def test_chain(self):
        g = space((0, 0, 0), (0, 4, 0))
        for y in (1, 2, 3):
            g[0, y, 0] = "minecraft:sugar_cane"
        pops, _ = hz.instability(g)
        self.assertEqual([(r["pos"][1], r["generation"]) for r in pops], [(1, 1), (2, 2), (3, 3)])

    def test_wall_torch(self):
        g = space((0, 0, 0), (2, 0, 0))
        g[1, 0, 0] = "minecraft:wall_torch[facing=east]"
        self.assertEqual(hz.instability(g)[0][0]["support"], [0, 0, 0])
        g[0, 0, 0] = STONE
        self.assertEqual(hz.instability(g)[0], [])

    def test_lantern(self):
        g = space((0, 0, 0), (0, 2, 0))
        g[0, 1, 0] = "minecraft:lantern[hanging=true]"
        self.assertEqual(hz.instability(g)[0][0]["issue"], "no_ceiling")

    def test_door_halves(self):
        g = space((0, 0, 0), (0, 2, 0))
        g[0, 0, 0] = STONE
        g[0, 2, 0] = "minecraft:oak_door[half=upper]"
        self.assertEqual(hz.instability(g)[0][0]["issue"], "door_half_missing")
        g[0, 1, 0] = "minecraft:oak_door[half=lower]"
        self.assertEqual(hz.instability(g)[0], [])

    def test_bed(self):
        g = space((0, 0, 0), (0, 0, 2))
        g[0, 0, 0] = "minecraft:red_bed[facing=south,part=foot]"
        self.assertEqual(hz.instability(g)[0][0]["issue"], "bed_half_missing")
        g[0, 0, 1] = "minecraft:red_bed[facing=south,part=head]"
        self.assertEqual(hz.instability(g)[0], [])

    def test_unknown_support_is_not_flagged(self):
        self.assertEqual(hz.instability({(0, 1, 0): "minecraft:torch"})[0], [])

    def test_distance(self):
        g = {(0, 0, 0): "minecraft:oak_leaves[distance=7,persistent=false]",
             (1, 0, 0): "minecraft:scaffolding[distance=7]",
             (2, 0, 0): "minecraft:oak_leaves[distance=7,persistent=true]"}
        self.assertEqual({r["issue"] for r in hz.instability(g)[1]}, {"leaves_will_decay", "scaffolding_will_fall"})


class Fire(unittest.TestCase):
    def test_line_of_planks(self):
        g = space((0, 0, 0), (8, 0, 0), "minecraft:oak_planks")
        out = hz.fire(g, ignite=[(0, 0, 0)])
        self.assertEqual(out["flammable_at_risk"]["count"], 9)
        self.assertEqual(out["max_generation"], 8)

    def test_stone_stops_it(self):
        g = space((0, 0, 0), (8, 0, 0), "minecraft:oak_planks")
        g[4, 0, 0] = STONE
        self.assertEqual(hz.fire(g, ignite=[(0, 0, 0)])["flammable_at_risk"]["count"], 4)

    def test_jumps_air_upward(self):
        g = space((0, 0, 0), (0, 4, 0))
        g[0, 0, 0] = "minecraft:fire"
        g[0, 4, 0] = "minecraft:oak_planks"
        self.assertEqual(hz.fire(g)["flammable_at_risk"]["count"], 1)

    def test_protected_path(self):
        g = space((0, 0, 0), (8, 0, 0), "minecraft:oak_planks")
        zone = {"name": "house", "from": [6, 0, 0], "to": [8, 0, 0]}
        hit = hz.fire(g, ignite=[(0, 0, 0)], protected=[zone])["protected"][0]
        self.assertEqual((hit["name"], hit["first_generation"], hit["path"]), ("house", 6, [[0, 0, 0], [6, 0, 0]]))

    def test_truncation(self):
        g = space((0, 0, 0), (20, 0, 0), "minecraft:oak_planks")
        self.assertTrue(hz.fire(g, ignite=[(0, 0, 0)], max_generations=3)["truncated"])

    def test_lava(self):
        g = space((0, 0, 0), (2, 2, 2))
        g[1, 0, 1] = LAVA
        g[1, 1, 1] = "minecraft:tnt"
        out = hz.fire(g)
        self.assertEqual(out["explosive"]["count"], 1)
        self.assertEqual(out["sources"], {"lava_near_fuel": 1})

    def test_soul_fire_and_waterlogged(self):
        g = {(0, 0, 0): "minecraft:soul_fire", (1, 0, 0): "minecraft:oak_planks"}
        self.assertEqual(hz.fire(g)["flammable_at_risk"]["count"], 0)
        self.assertFalse(hz.flammable("minecraft:oak_stairs[waterlogged=true]"))


class Growth(unittest.TestCase):
    def test_column(self):
        g = space((0, 0, 0), (0, 6, 0))
        g[0, 0, 0] = "minecraft:sugar_cane"
        self.assertEqual(hz.growth(g)["kinds"]["column"]["envelope_cells"], 2)
        g[0, 2, 0] = STONE
        self.assertEqual(hz.growth(g)["kinds"]["column"]["envelope_cells"], 1)

    def test_tree_and_protected(self):
        g = space((0, 0, 0), (0, 6, 0))
        g[0, 0, 0] = "minecraft:oak_sapling"
        g[0, 3, 0] = STONE
        zone = {"name": "roof", "from": [3, 8, 3], "to": [9, 12, 9]}
        tree = hz.growth(g, [zone])["kinds"]["tree"]
        self.assertIn("1 of the 5", tree["examples"][0]["note"])
        self.assertEqual(tree["protected"], [{"name": "roof", "from_block": [0, 0, 0]}])

    def test_melon(self):
        g = space((-1, 0, -1), (1, 1, 1))
        g.update(space((-1, 0, -1), (1, 0, 1), "minecraft:dirt"))
        g[0, 1, 0] = "minecraft:melon_stem"
        self.assertEqual(hz.growth(g)["kinds"]["fruit"]["envelope_cells"], 4)

    def test_grass_spread(self):
        g = space((0, 0, 0), (1, 1, 0))
        g[0, 0, 0] = "minecraft:grass_block"
        g[1, 0, 0] = "minecraft:dirt"
        self.assertEqual(hz.growth(g)["kinds"]["surface_spread"]["envelope_cells"], 1)

    def test_farmland(self):
        g = space((-4, 0, -4), (4, 1, 4))
        g[0, 0, 0] = "minecraft:farmland"
        self.assertIn("farmland_drying", hz.growth(g)["kinds"])
        g[4, 0, 4] = WATER
        self.assertNotIn("farmland_drying", hz.growth(g)["kinds"])


class Handlers(unittest.TestCase):
    def setUp(self):
        self.tools = {t["name"]: t for t in fluid_tools.tools(server)}
        self.calls = []
        self.grid = corridor()
        self.dimension = "minecraft:overworld"
        self.zones = []
        for key, value in (("mod_tool", self.fake), ("load_mod_config", lambda force=False: {})):
            p = patch.object(server, key, value)
            p.start()
            self.addCleanup(p.stop)

    def fake(self, name, args, **kwargs):
        self.calls.append((name, dict(args)))
        if name == "protect_area":
            return {"zones": self.zones}
        if name != "scan_region":
            raise AssertionError(name)
        a, b = args["from"], args["to"]
        states, layers = [], []
        for y in range(a[1], b[1] + 1):
            rows = []
            for z in range(a[2], b[2] + 1):
                row = []
                for x in range(a[0], b[0] + 1):
                    state = self.grid.get((x, y, z))
                    if state is None:
                        row.append("?")
                    else:
                        if state not in states:
                            states.append(state)
                        row.append(str(states.index(state)))
                rows.append(" ".join(row))
            layers.append(rows)
        return dict(origin=a, size=[y - x + 1 for x, y in zip(a, b)], layers=layers,
                    palette=[dict(index=i, state=s) for i, s in enumerate(states)],
                    world_id="test", dimension=self.dimension)

    def call(self, name, **args):
        return json.loads(self.tools[name]["handler"](args))

    BOX = {"from": [-1, 0, -1], "to": [12, 2, 1]}
    SOURCE = [{"pos": [0, 1, 0], "fluid": "water"}]

    def test_names_do_not_collide(self):
        others = {t["name"] for t in server.TOOLS if t.get("handler") and t["name"] not in self.tools}
        self.assertFalse(set(self.tools) & others)
        self.assertEqual(set(self.tools), {"check_watertight", "simulate_fluid_spread", "forecast_hazards"})

    def test_live_spread_is_read_only(self):
        out = self.call("simulate_fluid_spread", sources=self.SOURCE, **self.BOX)
        self.assertEqual(out["status"], "settled")
        self.assertEqual(out["fluid"]["water"]["cells"], 8)
        self.assertEqual({name for name, _ in self.calls}, {"scan_region"})

    def test_dimension_from_scan(self):
        self.dimension = "minecraft:the_nether"
        out = self.call("simulate_fluid_spread", sources=[{"pos": [0, 1, 0], "fluid": "lava"}], **self.BOX)
        self.assertEqual((out["dimension"], out["fluid"]["lava"]["cells"]), ("nether", 8))

    def test_air_base_needs_no_game(self):
        out = self.call("check_watertight", base="air", palette={"#": STONE, ".": AIR},
                        layers=[["###", "###", "###"], ["###", "#.#", "###"]], origin=[0, 0, 0],
                        fill=[{"from": [1, 1, 1], "to": [1, 1, 1]}], **{"from": [0, 0, 0], "to": [2, 2, 2]})
        self.assertEqual(out["verdict"], "TIGHT")
        self.assertFalse(self.calls)

    def test_edit_breach_reaches_protected(self):
        self.grid[4, 1, 0] = STONE
        zone = [{"name": "vault", "from": [6, 1, 0], "to": [7, 1, 0]}]
        closed = self.call("simulate_fluid_spread", sources=self.SOURCE, protected=zone, **self.BOX)
        breached = self.call("simulate_fluid_spread", sources=self.SOURCE, protected=zone,
                             edits=[{"pos": [4, 1, 0], "state": AIR}], **self.BOX)
        self.assertEqual(closed["protected"], [])
        self.assertEqual(breached["protected"][0]["name"], "vault")
        self.assertEqual(self.grid[4, 1, 0], STONE)

    def test_leaking_fill_reports_protected(self):
        self.grid = pool()
        self.grid[1, 1, 3] = AIR
        out = self.call("check_watertight", fill=FILL, protected=[{"name": "path", "from": [0, 0, 0], "to": [0, 4, 6]}],
                        **{"from": [0, 0, 0], "to": [6, 4, 6]})
        self.assertEqual(out["verdict"], "LEAKS")
        self.assertEqual(out["if_it_leaks"]["protected"][0]["name"], "path")

    def test_unreadable_blocks_tight(self):
        self.grid = pool()
        del self.grid[6, 4, 6]
        out = self.call("check_watertight", fill=FILL, **{"from": [0, 0, 0], "to": [6, 4, 6]})
        self.assertEqual(out["verdict"], "INCONCLUSIVE")

    def test_mod_zones(self):
        self.zones = [{"name": "door", "from": [6, 1, 0], "to": [6, 2, 0]}, {"name": "stairs", "first_cell": [1, 1, 1]}]
        out = self.call("simulate_fluid_spread", sources=self.SOURCE, mod_protected=True, **self.BOX)
        self.assertEqual(out["protected"][0]["name"], "door")
        self.assertEqual(out["region"]["protected_zones_not_checked"][0]["name"], "stairs")
        self.assertIn(("protect_area", {"action": "list"}), self.calls)

    def test_hazards(self):
        self.grid = space((0, 0, 0), (2, 8, 0))
        self.grid.update(space((0, 0, 0), (2, 0, 0), STONE))
        self.grid[1, 4, 0] = STONE
        self.grid[1, 5, 0] = "minecraft:sand"
        self.grid[1, 6, 0] = "minecraft:torch"
        self.grid[0, 1, 0] = "minecraft:sugar_cane"
        out = self.call("forecast_hazards", edits=[{"pos": [1, 4, 0], "state": AIR}],
                        **{"from": [0, 0, 0], "to": [2, 8, 0]})
        self.assertEqual(out["gravity"]["causes"], {"edit": 1})
        torch = out["instability"]["pops"]["examples"][0]
        self.assertEqual((torch["block"], torch["existing"]), ("torch", False))
        self.assertIn("column", out["growth"]["kinds"])
        self.assertEqual(out["fire"]["flammable_at_risk"]["count"], 0)

    def test_existing_instability(self):
        self.grid = space((0, 0, 0), (0, 3, 0))
        self.grid[0, 2, 0] = "minecraft:torch"
        out = self.call("forecast_hazards", categories=["instability"], **{"from": [0, 0, 0], "to": [0, 3, 0]})
        self.assertTrue(out["instability"]["pops"]["examples"][0]["existing"])
        self.assertEqual(out["instability"]["new"], 0)
        self.assertNotIn("fire", out)

    def test_bad_input(self):
        cases = [
            ("simulate_fluid_spread", dict(ticks=0, **self.BOX)),
            ("simulate_fluid_spread", dict(ticks=True, **self.BOX)),
            ("simulate_fluid_spread", dict(sources=[{"pos": [99, 1, 0], "fluid": "water"}], **self.BOX)),
            ("simulate_fluid_spread", dict(sources=[{"pos": [0, 1, 0], "fluid": "milk"}], **self.BOX)),
            ("simulate_fluid_spread", dict(sources=[{"pos": [-1, 0, 0], "fluid": "water"}], **self.BOX)),
            ("simulate_fluid_spread", {"from": [0, 0, 0]}),
            ("simulate_fluid_spread", {"from": [0, 0, 0], "to": [999, 99, 999]}),
            ("check_watertight", dict(fill=[{"from": [0, 0, 0], "to": [99, 0, 0]}], **self.BOX)),
            ("check_watertight", dict(fluid="milk", **self.BOX)),
            ("forecast_hazards", dict(categories=["weather"], **self.BOX)),
            ("forecast_hazards", dict(ignite=[[-1, 0, -1]], **self.BOX)),
            ("forecast_hazards", dict(edits=[{"pos": [50, 0, 0], "state": AIR}], **self.BOX)),
            ("forecast_hazards", dict(protected=[{"name": "a", **self.BOX}] * 2, **self.BOX)),
        ]
        for name, args in cases:
            with self.subTest(name=name, args=args), self.assertRaises(server.ToolInput):
                self.tools[name]["handler"](args)

    def test_unreadable_lowers_confidence(self):
        del self.grid[11, 2, 0]
        out = self.call("simulate_fluid_spread", sources=self.SOURCE, **self.BOX)
        self.assertEqual(out["confidence"], "low")
        self.assertIn("unreadable_cells", {n["kind"] for n in out["uncertainty"]})

    def test_nothing_readable(self):
        self.grid = {}
        with self.assertRaises(server.ToolInput):
            self.call("simulate_fluid_spread", **self.BOX)

    def test_large_box_runtime(self):
        self.grid = space((0, 0, 0), (47, 11, 47))
        self.grid.update(space((0, 0, 0), (47, 0, 47), STONE))
        start = time.monotonic()
        out = self.call("simulate_fluid_spread", sources=[{"pos": [24, 10, 24], "fluid": "water"}],
                        **{"from": [0, 0, 0], "to": [47, 11, 47]})
        self.assertEqual(out["status"], "settled")
        self.assertLess(time.monotonic() - start, 30)


if __name__ == "__main__":
    unittest.main()
