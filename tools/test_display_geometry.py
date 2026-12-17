"""Offline tests for display_geometry and the state-aware part of check_geometry. No game needed."""
import json
import math
import pathlib
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "mcp-server"))
import display_geometry as dg
import server


def quat(axis, degrees):
    s = math.sin(math.radians(degrees) / 2)
    q = [0, 0, 0, math.cos(math.radians(degrees) / 2)]
    q["xyz".index(axis)] = s
    return q


def entity(kind="block", pos=(0, 0, 0), uuid="a", yaw=0, pitch=0, t=(0, 0, 0), s=(1, 1, 1),
           left=(0, 0, 0, 1), right=(0, 0, 0, 1), block="minecraft:stone", tags=(), **data):
    nbt = {"transformation": {"translation": list(t), "scale": list(s),
                              "left_rotation": list(left), "right_rotation": list(right)},
           "Rotation": [yaw, pitch], **data}
    if tags:
        nbt["Tags"] = list(tags)
    if kind == "block":
        nbt.setdefault("block_state", {"Name": block})
    elif kind == "item":
        nbt.setdefault("item", {"id": "minecraft:apple", "count": 1})
    else:
        nbt.setdefault("text", {"text": "HELLO"})
    return dict(uuid=uuid, type=f"minecraft:{kind}_display", pos=list(pos), display=nbt)


def describe(**kwargs):
    return dg.describe_display(entity(**kwargs), server)


class Bounds(unittest.TestCase):
    def assertBounds(self, display, lo, hi):
        for got, want in zip(display["bounds"][0] + display["bounds"][1], tuple(lo) + tuple(hi)):
            self.assertAlmostEqual(got, want, places=4)

    def test_unit_cube(self):
        self.assertBounds(describe(pos=(10, 64, -3)), (10, 64, -3), (11, 65, -2))

    def test_scale_and_translation(self):
        self.assertBounds(describe(t=(-1, 0, -.25), s=(2, 3, .5)), (-1, 0, -.25), (1, 3, .25))

    def test_left_rotation_is_after_scale(self):
        self.assertBounds(describe(s=(2, 1, 1), left=quat("y", 90)), (0, 0, -2), (1, 1, 0))

    def test_right_rotation_is_before_scale(self):
        self.assertBounds(describe(s=(2, 1, 1), right=quat("y", 90)), (0, 0, -1), (2, 1, 0))

    def test_oblique_quaternion(self):
        r = math.sqrt(2) / 2
        self.assertBounds(describe(left=quat("z", 45)), (-r, 0, 0), (r, 2 * r, 1))

    def test_axis_angle_form(self):
        e = entity(s=(2, 1, 1))
        e["display"]["transformation"]["left_rotation"] = {"angle": math.pi / 2, "axis": [0, 1, 0]}
        self.assertBounds(dg.describe_display(e, server), (0, 0, -2), (1, 1, 0))

    def test_matrix_form(self):
        e = entity()
        e["display"]["transformation"] = [2, 0, 0, 5, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
        self.assertBounds(dg.describe_display(e, server), (5, 0, 0), (7, 1, 1))

    def test_entity_yaw(self):
        # yaw 90 turns local +Z (south) to west
        self.assertBounds(describe(yaw=90, s=(1, 1, 3)), (-3, 0, 0), (0, 1, 1))

    def test_entity_pitch(self):
        self.assertBounds(describe(pitch=90), (0, -1, 0), (1, 0, 1))

    def test_mod_beam_lands_on_its_endpoints(self):
        # Encoded as Displays.java does: rotateTo(+Y, direction), pivot at the section/length centre.
        start, end, thick = (10, 64, 5), (13, 68, 5), .2
        length = math.dist(start, end)
        rotation = quat("z", -math.degrees(math.atan2(3, 4)))
        pivot = dg._apply(dg._quat_matrix(rotation), (thick / 2, length / 2, thick / 2))
        middle = tuple((a + b) / 2 for a, b in zip(start, end))
        d = describe(pos=middle, t=[-v for v in pivot], s=(thick, length, thick), left=rotation)
        corners = dg._corners(d["parts"][0])
        for y, want in ((0, start), (1, end)):
            face = [corners[i] for i in range(8) if (i >> 1) & 1 == y]
            for axis in range(3):
                self.assertAlmostEqual(sum(c[axis] for c in face) / 4, want[axis], places=4)

    def test_slab_is_half_height(self):
        d = describe(block_state="minecraft:oak_slab[type=top]")
        self.assertBounds(d, (0, .5, 0), (1, 1, 1))
        self.assertEqual(d["confidence"], "exact")

    def test_stairs_have_two_parts(self):
        d = describe(block_state={"Name": "minecraft:oak_stairs", "Properties": {"facing": "east"}})
        self.assertEqual(len(d["parts"]), 2)

    def test_unknown_model_is_assumed(self):
        self.assertEqual(describe(block="minecraft:oak_fence")["confidence"], "assumed")

    def test_text_is_estimated_flat_and_centred(self):
        d = describe(kind="text", text={"text": "AAAA"})
        self.assertEqual(d["confidence"], "estimated")
        self.assertBounds(d, (-.3, 0, 0), (.325, .275, 0))

    def test_text_wrap(self):
        self.assertEqual(dg.text_pixels("AAAA AAAA", False, 30), (24, 2))

    def test_item_is_estimated(self):
        d = describe(kind="item", item_display="fixed")
        self.assertEqual(d["confidence"], "estimated")
        self.assertBounds(d, (-.5, -.5, -.25), (.5, .5, .25))

    def test_billboard_envelope(self):
        d = describe(kind="text", billboard="center", text={"text": "AAAA"})
        self.assertFalse(d["parts"])
        radius = math.hypot(.325, .275)
        self.assertBounds(d, (-radius,) * 3, (radius,) * 3)


class Risks(unittest.TestCase):
    def risks(self, **kwargs):
        return " | ".join(describe(**kwargs)["risks"])

    def test_clean(self):
        self.assertEqual(self.risks(), "")

    def test_empty(self):
        self.assertIn("empty block", self.risks(block_state="minecraft:air"))
        self.assertIn("empty item", self.risks(kind="item", item={}))
        self.assertIn("empty text", self.risks(kind="text", text={"text": ""}))

    def test_scale(self):
        self.assertIn("zero scale", self.risks(s=(1, 0, 1)))
        self.assertNotIn("zero scale", self.risks(kind="text", s=(1, 1, 0)))
        self.assertIn("below 0.01", self.risks(s=(.001, .001, .001)))

    def test_reflection(self):
        self.assertIn("negative determinant", self.risks(s=(-1, 1, 1)))

    def test_non_unit_quaternion(self):
        self.assertIn("non-unit", self.risks(left=(0, 0, 0, 2)))

    def test_opacity(self):
        self.assertIn("text_opacity 10", self.risks(kind="text", text_opacity=10))
        self.assertNotIn("text_opacity", self.risks(kind="text", text_opacity=-1))

    def test_view_range_and_brightness(self):
        self.assertIn("view_range", self.risks(view_range=0))
        self.assertIn("fully dark", self.risks(brightness={"block": 0, "sky": 0}))

    def test_culling(self):
        self.assertIn("culling", self.risks(s=(4, 4, 4), width=1, height=1))
        self.assertNotIn("culling", self.risks(t=(-.5, 0, -.5), width=1, height=1))

    def test_nonfinite(self):
        d = describe(t=(float("nan"), 0, 0))
        self.assertIsNone(d["confidence"])
        self.assertIn("invalid transformation", d["risks"][0])

    def test_missing_data(self):
        d = dg.describe_display(dict(uuid="x", type="minecraft:block_display", pos=[0, 0, 0]), server)
        self.assertIsNone(d["confidence"])


class Pairs(unittest.TestCase):
    def analyze(self, *specs, **options):
        return dg.analyze_displays([describe(uuid=str(i), **s) for i, s in enumerate(specs)], **options)

    def test_penetration(self):
        out = self.analyze({}, {"pos": (.8, 0, 0)})
        self.assertAlmostEqual(out["penetrations"]["examples"][0]["depth"], .2, places=3)

    def test_contact_is_not_zfighting(self):
        out = self.analyze({"t": (0, 0, 0)}, {"pos": (1, 0, 0)})
        self.assertEqual(out["contacts"]["count"], 1)
        self.assertEqual(out["penetrations"]["count"], 0)
        # Side faces continue each other but do not overlap; touching faces point opposite ways.
        self.assertEqual(out["z_fighting"]["count"], 0)

    def test_gap(self):
        out = self.analyze({}, {"pos": (1.1, 0, 0)})
        self.assertAlmostEqual(out["gaps"]["examples"][0]["distance"], .1, places=3)

    def test_far(self):
        out = self.analyze({}, {"pos": (3, 0, 0)})
        self.assertTrue(all(v["count"] == 0 for v in out.values()))

    def test_coplanar_same_facing(self):
        out = self.analyze({"s": (1, 1, .1)}, {"pos": (.5, .5, 0), "s": (1, 1, .1)})
        self.assertEqual(out["z_fighting"]["count"], 1)

    def test_layer_offset_clears_zfighting(self):
        out = self.analyze({"s": (1, 1, .1)}, {"pos": (.2, .2, .2), "s": (.5, .5, .1)})
        self.assertEqual(out["z_fighting"]["count"], 0)

    def test_text_on_text(self):
        out = self.analyze({"kind": "text"}, {"kind": "text"})
        self.assertEqual(out["z_fighting"]["count"], 1)
        self.assertEqual(out["z_fighting"]["examples"][0]["confidence"], "estimated")

    def test_back_to_back_text(self):
        out = self.analyze({"kind": "text", "text": {"text": "I"}}, {"kind": "text", "yaw": 180, "text": {"text": "I"}})
        self.assertEqual(out["z_fighting"]["count"], 0)

    def test_rotated_aabbs_overlap_but_boxes_do_not(self):
        beam = {"s": (4, .1, .1), "left": quat("y", 45)}
        out = self.analyze(beam, {"pos": (2.4, 0, -.3), "s": (.2, .1, .2)}, gap_max=2)
        self.assertEqual(out["penetrations"]["count"], 0)
        self.assertEqual(out["gaps"]["count"], 1)

    def test_billboard_excluded(self):
        out = self.analyze({}, {"billboard": "center"})
        self.assertTrue(all(v["count"] == 0 for v in out.values()))


class Contact(unittest.TestCase):
    def check(self, blocks, **kwargs):
        grid = {(x, y, z): "minecraft:air" for x in range(-4, 6) for y in range(-4, 6) for z in range(-4, 6)}
        grid.update(blocks)
        region = ((-4,) * 3, (5,) * 3)
        return dg.contact_with_blocks(describe(**kwargs), grid, region, server, .01, .002, .25)

    def test_floating(self):
        self.assertEqual(self.check({}, pos=(0, 2, 0))["status"], "floating")

    def test_touching(self):
        out = self.check({(0, 0, 0): "minecraft:stone"}, pos=(0, 1, 0))
        self.assertEqual(out["status"], "touching")
        self.assertNotIn("z_fighting", out)

    def test_gap(self):
        out = self.check({(0, 0, 0): "minecraft:stone"}, pos=(0, 1.1, 0))
        self.assertEqual(out["status"], "gap")
        self.assertAlmostEqual(out["distance"], .1, places=3)

    def test_slab_top_is_respected(self):
        out = self.check({(0, 0, 0): "minecraft:oak_slab[type=bottom]"}, pos=(0, 1, 0))
        self.assertEqual(out["status"], "floating")
        out = self.check({(0, 0, 0): "minecraft:oak_slab[type=bottom]"}, pos=(0, .5, 0))
        self.assertEqual(out["status"], "touching")

    def test_penetrating(self):
        out = self.check({(0, 0, 0): "minecraft:stone"}, pos=(0, .6, 0))
        self.assertEqual(out["status"], "penetrating")
        self.assertAlmostEqual(out["depth"], .4, places=3)

    def test_buried(self):
        out = self.check({(0, 0, 0): "minecraft:stone"}, pos=(.25, .25, .25), s=(.5, .5, .5))
        self.assertEqual(out["status"], "buried")

    def test_buried_across_two_cubes(self):
        stone = "minecraft:stone"
        out = self.check({(0, 0, 0): stone, (1, 0, 0): stone}, pos=(.5, .25, .25), s=(1, .5, .5))
        self.assertEqual(out["status"], "buried")

    def test_text_inside_cube(self):
        out = self.check({(0, 0, 0): "minecraft:stone"}, kind="text", pos=(.5, .3, .6), s=(.5, .5, .5),
                         text={"text": "AA"})
        self.assertEqual(out["status"], "buried")

    def test_glass_does_not_bury(self):
        out = self.check({(0, 0, 0): "minecraft:glass"}, pos=(.25, .25, .25), s=(.5, .5, .5))
        self.assertEqual(out["status"], "penetrating")
        self.assertEqual(out["buried_fraction"], 0)

    def test_unknown_model_only_possibly_buries(self):
        out = self.check({(0, 0, 0): "minecraft:oak_fence"}, pos=(.25, .25, .25), s=(.5, .5, .5))
        self.assertEqual(out["status"], "possibly_buried")

    def test_zfighting_with_exposed_face(self):
        out = self.check({(0, 0, 0): "minecraft:stone"}, kind="text", pos=(.5, .3, 1.0), text={"text": "AA"},
                         s=(.5, .5, .5))
        self.assertEqual(out["z_fighting"]["block"], [0, 0, 0])

    def test_clearance_avoids_zfighting(self):
        out = self.check({(0, 0, 0): "minecraft:stone"}, kind="text", pos=(.5, .3, 1.03), text={"text": "AA"},
                         s=(.5, .5, .5))
        self.assertNotIn("z_fighting", out)
        self.assertEqual(out["status"], "gap")

    def test_hidden_block_face_is_not_zfighting(self):
        stone = "minecraft:stone"
        out = self.check({(0, 0, 0): stone, (0, 0, 1): stone}, pos=(.25, .25, .5), s=(.5, .5, .5))
        self.assertNotIn("z_fighting", out)

    def test_outside_read_region_is_unknown(self):
        out = self.check({}, pos=(30, 0, 0))
        self.assertEqual(out["status"], "unknown")
        self.assertEqual(out["coverage"], "partial")


def scan_of(args, cells, entities):
    a, b = args["from"], args["to"]
    lo = [min(x, y) for x, y in zip(a, b)]
    size = [abs(x - y) + 1 for x, y in zip(a, b)]
    palette, layers = ["minecraft:air"], []
    for y in range(size[1]):
        rows = []
        for z in range(size[2]):
            row = []
            for x in range(size[0]):
                state = cells.get((lo[0] + x, lo[1] + y, lo[2] + z), "minecraft:air")
                if state not in palette:
                    palette.append(state)
                row.append(str(palette.index(state)))
            rows.append(" ".join(row))
        layers.append(rows)
    out = dict(origin=lo, size=size, layers=layers, world_id="w", dimension="overworld",
               palette=[dict(index=i, state=s) for i, s in enumerate(palette)])
    if args.get("include_entities"):
        out["entities"] = entities
    return out


class Tools(unittest.TestCase):
    def setUp(self):
        self.cells, self.entities, self.calls = {}, [], []
        for key, value in (("mod_tool", self.fake), ("settle", lambda: None)):
            p = patch.object(server, key, value)
            p.start()
            self.addCleanup(p.stop)
        self.map = {t["name"]: t for t in dg.tools(server)}

    def fake(self, name, args, **kwargs):
        self.calls.append(name)
        if name != "scan_region":
            raise AssertionError(f"read-only tools must not call {name}")
        return scan_of(args, self.cells, self.entities)

    def call(self, name, **args):
        return json.loads(self.map[name]["handler"]({"from": [0, 0, 0], "to": [3, 3, 3], **args}))

    def test_interfaces(self):
        self.assertEqual(set(self.map), {"check_display_geometry", "check_visual_contact"})
        for tool in self.map.values():
            self.assertEqual(tool["inputSchema"]["required"], ["from", "to"])
        self.assertIn("pad", self.map["check_visual_contact"]["inputSchema"]["properties"])

    def test_display_geometry(self):
        self.entities = [entity(uuid="a", pos=(1, 1, 1)), entity(uuid="b", pos=(1.5, 1, 1)),
                         dict(uuid="cow", type="minecraft:cow", pos=[1, 1, 1])]
        out = self.call("check_display_geometry")
        self.assertEqual(out["displays"], 2)
        self.assertEqual(out["penetrations"]["count"], 1)
        self.assertTrue(out["model_limits"])

    def test_tag_filter(self):
        self.entities = [entity(uuid="a", tags=("keep",)), entity(uuid="b")]
        self.assertEqual(self.call("check_display_geometry", tag="keep")["displays"], 1)

    def test_visual_contact(self):
        self.cells = {(1, 0, 1): "minecraft:stone"}
        self.entities = [entity(uuid="rest", pos=(1, 1, 1), s=(.5, .5, .5)),
                         entity(uuid="stack", pos=(1, 1.5, 1), s=(.5, .5, .5)),
                         entity(uuid="air", pos=(3, 3, 3), s=(.2, .2, .2))]
        out = self.call("check_visual_contact", gap_max=.1)
        rows = {r["uuid"]: r["status"] for r in out["results"]["examples"]}
        self.assertEqual(rows, {"rest": "touching", "stack": "touching_display", "air": "floating"})

    def test_truncation_is_explicit(self):
        self.entities = [entity(uuid=f"{i:03}", pos=(i * 10, 0, 0)) for i in range(dg.MAX_DISPLAYS + 1)]
        self.assertIn("incomplete", self.call("check_display_geometry"))

    def test_bad_arguments(self):
        for name, bad in (("check_display_geometry", {"tolerance": -1}), ("check_display_geometry", {"gap_max": "x"}),
                          ("check_visual_contact", {"pad": 99}), ("check_visual_contact", {"to": [99, 99, 99]})):
            with self.subTest(bad=bad), self.assertRaises(server.ToolInput):
                self.call(name, **bad)

    def test_missing_box(self):
        with self.assertRaises(server.ToolInput):
            self.map["check_display_geometry"]["handler"]({})


class MirrorProps(unittest.TestCase):
    def check(self, ident, axis, before, after):
        self.assertEqual(dg.mirror_props(ident, before, axis), after)
        self.assertEqual(dg.mirror_props(ident, after, axis), before)

    def test_facing(self):
        self.check("minecraft:chest", "x", {"facing": "east"}, {"facing": "west"})
        self.check("minecraft:chest", "z", {"facing": "east"}, {"facing": "east"})
        self.check("minecraft:observer", "x", {"facing": "up"}, {"facing": "up"})

    def test_stairs(self):
        self.check("minecraft:oak_stairs", "x", {"facing": "east", "shape": "inner_left", "half": "top"},
                   {"facing": "west", "shape": "inner_right", "half": "top"})
        self.check("minecraft:oak_stairs", "z", {"facing": "east", "shape": "outer_right"},
                   {"facing": "east", "shape": "outer_left"})

    def test_rails(self):
        for axis, before, after in (("x", "south_east", "south_west"), ("z", "south_east", "north_east"),
                                    ("x", "north_west", "north_east"), ("x", "ascending_east", "ascending_west"),
                                    ("z", "ascending_north", "ascending_south"), ("x", "east_west", "east_west"),
                                    ("z", "north_south", "north_south")):
            self.check("minecraft:rail", axis, {"shape": before}, {"shape": after})

    def test_hinge(self):
        self.check("minecraft:oak_door", "z", {"facing": "north", "hinge": "left"}, {"facing": "south", "hinge": "right"})

    def test_axis(self):
        for axis in "xz":
            self.check("minecraft:oak_log", axis, {"axis": "x"}, {"axis": "x"})

    def test_connections(self):
        self.check("minecraft:oak_fence", "x", {"east": "true", "west": "false", "north": "true"},
                   {"west": "true", "east": "false", "north": "true"})
        self.check("minecraft:cobblestone_wall", "z", {"north": "tall", "south": "none"}, {"south": "tall", "north": "none"})

    def test_chest_halves_but_not_slabs(self):
        self.check("minecraft:chest", "x", {"type": "left"}, {"type": "right"})
        self.check("minecraft:oak_slab", "x", {"type": "top"}, {"type": "top"})

    def test_rotation(self):
        self.check("minecraft:oak_sign", "x", {"rotation": "4"}, {"rotation": "12"})
        self.check("minecraft:oak_sign", "z", {"rotation": "0"}, {"rotation": "8"})

    def test_orientation_and_shelf_chain(self):
        self.check("minecraft:crafter", "x", {"orientation": "up_east"}, {"orientation": "up_west"})
        self.check("minecraft:oak_shelf", "x", {"side_chain": "left"}, {"side_chain": "right"})


class CheckGeometry(unittest.TestCase):
    def setUp(self):
        self.cells, self.entities = {}, []
        for key, value in (("mod_tool", lambda name, args, **kw: scan_of(args, self.cells, self.entities)),
                           ("settle", lambda: None)):
            p = patch.object(server, key, value)
            p.start()
            self.addCleanup(p.stop)

    def call(self, hi=(4, 0, 0), axis="x"):
        return json.loads(server.TOOL_MAP["check_geometry"]["handler"]({"from": [0, 0, 0], "to": list(hi), "axis": axis}))

    def test_old_outputs_unchanged(self):
        self.cells = {(0, 0, 0): "minecraft:stone", (2, 0, 0): "minecraft:stone"}
        out = self.call()
        self.assertEqual(out["mirror_differences"], {"count": 1, "examples": [[[0, 0, 0], [4, 0, 0]]]})
        self.assertEqual(out["possible_single_gaps"], {"count": 1, "examples": [[1, 0, 0]]})
        self.assertEqual(out["isolated_in_box"], {"count": 2, "examples": [[0, 0, 0], [2, 0, 0]]})
        self.assertEqual(out["scope"], "ID comparison. Openings and asymmetry can be intentional.")

    def test_id_difference_exact(self):
        self.cells = {(0, 0, 0): "minecraft:stone"}
        out = self.call()
        self.assertEqual(out["mirror_differences"], {"count": 1, "examples": [[[0, 0, 0], [4, 0, 0]]]})
        self.assertEqual(out["state_mirror_differences"]["count"], 0)

    def test_correct_stair_pair(self):
        self.cells = {(0, 0, 0): "minecraft:oak_stairs[facing=east,shape=inner_left]",
                      (4, 0, 0): "minecraft:oak_stairs[facing=west,shape=inner_right]"}
        self.assertEqual(self.call()["state_mirror_differences"]["count"], 0)

    def test_copied_stair_is_flagged(self):
        state = "minecraft:oak_stairs[facing=east,shape=straight]"
        self.cells = {(0, 0, 0): state, (4, 0, 0): state}
        out = self.call()
        self.assertEqual(out["mirror_differences"]["count"], 0)
        self.assertEqual(out["state_mirror_differences"]["examples"][0]["properties"], {"facing": ["west", "east"]})

    def test_door_hinge(self):
        self.cells = {(0, 0, 0): "minecraft:oak_door[facing=north,hinge=left]",
                      (4, 0, 0): "minecraft:oak_door[facing=north,hinge=left]"}
        out = self.call()["state_mirror_differences"]
        self.assertEqual(out["examples"][0]["properties"], {"hinge": ["right", "left"]})

    def test_z_axis_rail(self):
        self.cells = {(0, 0, 0): "minecraft:rail[shape=south_east]", (0, 0, 2): "minecraft:rail[shape=north_east]"}
        self.assertEqual(self.call(hi=(0, 0, 2), axis="z")["state_mirror_differences"]["count"], 0)

    def test_volatile_ignored(self):
        self.cells = {(0, 0, 0): "minecraft:redstone_lamp[lit=true]", (4, 0, 0): "minecraft:redstone_lamp[lit=false]"}
        self.assertEqual(self.call()["state_mirror_differences"]["count"], 0)

    def test_center_plane(self):
        self.cells = {(2, 0, 0): "minecraft:oak_stairs[facing=east]"}
        out = self.call()
        self.assertEqual(out["center_plane_asymmetries"]["count"], 1)
        self.assertEqual(out["state_mirror_differences"]["count"], 0)

    def test_display_pair(self):
        self.entities = [entity(uuid="l", pos=(.5, 0, 0), s=(.5, 1, .2)), entity(uuid="r", pos=(4, 0, 0), s=(.5, 1, .2))]
        out = self.call()["display_mirror"]
        self.assertEqual((out["plane"], out["matched"], out["unmatched"]["count"]), (2.5, 2, 0))

    def test_display_unmatched(self):
        self.entities = [entity(uuid="l", pos=(.5, 0, 0)), entity(uuid="r", pos=(3.5, 0, 0), block="minecraft:dirt")]
        self.assertEqual(self.call()["display_mirror"]["unmatched"]["count"], 2)

    def test_display_rotated_pair(self):
        beam = dict(s=(2, .2, .2))
        right = entity(uuid="r", pos=(4, 0, 0), left=quat("z", 135), t=(0, 0, 0), **beam)
        # Reflection of a +45 degree bar is a 135 degree bar whose thickness lies on the other side.
        offset = dg._apply(dg._quat_matrix(quat("z", 135)), (0, -.2, 0))
        right["display"]["transformation"]["translation"] = list(offset)
        self.entities = [entity(uuid="l", pos=(1, 0, 0), left=quat("z", 45), **beam), right]
        self.assertEqual(self.call()["display_mirror"]["matched"], 2)

    def test_text_must_face_the_reflected_way(self):
        text = {"text": "I"}
        east = entity(kind="text", uuid="l", pos=(.5, 0, .5), yaw=-90, text=text)
        west = entity(kind="text", uuid="r", pos=(4.5, 0, .5), yaw=90, text=text)
        self.entities = [east, west]
        self.assertEqual(self.call()["display_mirror"]["matched"], 2)
        wrong = entity(kind="text", uuid="r", pos=(4.5, 0, .5), yaw=-90, text=text)
        self.entities = [east, wrong]
        self.assertEqual(self.call()["display_mirror"]["matched"], 0)

    def test_display_without_data_is_unknown(self):
        self.entities = [dict(uuid="x", type="minecraft:block_display", pos=[1, 0, 0])]
        self.assertEqual(self.call()["display_mirror"]["unknown"]["count"], 1)


if __name__ == "__main__":
    unittest.main()
