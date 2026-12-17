"""Offline tests for the camera tools: camera placement, arguments and handling of the mod's answers."""
import base64
import io
import json
import math
import pathlib
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "mcp-server"))
import camera_tools
import server
import views


def png(colour=(10, 20, 30)):
    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (8, 6), colour).save(out, "PNG")
    return out.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        self.tools = {t["name"]: t for t in camera_tools.tools(server)}
        self.sessions = []
        self.has_mod = True
        self.answer = self.all_ok
        for key, value in (("mod_tool_raw", self.fake), ("_mod_has", lambda _: self.has_mod), ("settle", lambda: None)):
            p = patch.object(server, key, value)
            p.start()
            self.addCleanup(p.stop)

    @staticmethod
    def response(meta, count):
        content = [{"type": "text", "text": json.dumps(meta)}]
        content += [{"type": "image", "mimeType": "image/png", "data": base64.b64encode(png()).decode()} for _ in range(count)]
        return {"content": content, "isError": False}

    def all_ok(self, shots):
        rows = [{"label": s["label"], "status": "ok", "image": i} for i, s in enumerate(shots)]
        return self.response({"restored": True, "player_moved": 0, "shots": rows}, len(shots))

    def fake(self, name, args, timeout=0):
        self.assertEqual(name, "camera_session")
        self.sessions.append((args, timeout))
        return self.answer(args["shots"])

    def call(self, name, **args):
        return self.tools[name]["handler"](args)

    def shots(self):
        return [s for args, _ in self.sessions for s in args["shots"]]

    @staticmethod
    def summary(out):
        return json.loads(out["content"][0]["text"])


class Registration(Base):
    def test_exposes_the_four_tools(self):
        self.assertEqual(set(self.tools), {"camera_capture", "capture_orbit", "capture_rooms", "capture_detail"})
        for tool in self.tools.values():
            self.assertEqual(tool["inputSchema"]["type"], "object")
            json.dumps(tool["inputSchema"])

    def test_old_mod_is_refused_before_anything_is_sent(self):
        self.has_mod = False
        with self.assertRaisesRegex(server.ToolInput, "camera_session"):
            self.call("camera_capture", pos=[0, 70, 0], yaw=0)
        self.assertFalse(self.sessions)


class Capture(Base):
    def test_look_at(self):
        out = self.call("camera_capture", pos=[1.5, 70, 2.5], look_at=[5, 65, 5])
        shot, = self.shots()
        self.assertEqual(shot["pos"], [1.5, 70, 2.5])
        self.assertEqual(shot["look_at"], [5, 65, 5])
        self.assertNotIn("time", shot)
        self.assertNotIn("fov", shot)
        self.assertEqual(self.sessions[0][0]["max_width"], 1024)
        self.assertEqual(len([c for c in out["content"] if c["type"] == "image"]), 1)
        self.assertEqual(self.summary(out)["player_moved"], 0)

    def test_angles_and_eye_level(self):
        self.call("camera_capture", pos=[0, 90, 0], yaw=90, pitch=10, eye_level=True, fov=40)
        shot, = self.shots()
        self.assertEqual((shot["yaw"], shot["pitch"], shot["eye_level"], shot["fov"]), (90, 10, True, 40))

    def test_day_night_is_one_session_and_one_sheet(self):
        out = self.call("camera_capture", pos=[0, 70, 0], yaw=0, times=["day", "night"])
        self.assertEqual(len(self.sessions), 1)
        self.assertEqual([s["time"] for s in self.shots()], ["day", "night"])
        self.assertEqual(len([c for c in out["content"] if c["type"] == "image"]), 1)

    def test_bad_arguments_send_nothing(self):
        cases = [
            dict(pos=[0, 70, 0]),
            dict(pos=[0, 70, 0], yaw=0, look_at=[1, 1, 1]),
            dict(pos=[0, 70], yaw=0),
            dict(pos=[0, math.nan, 0], yaw=0),
            dict(pos=[0, 70, 0], yaw=0, pitch=120),
            dict(pos=[0, 70, 0], yaw=0, fov=5),
            dict(pos=[0, 70, 0], yaw=0, time="teatime"),
            dict(pos=[0, 70, 0], yaw=0, time=24000),
            dict(pos=[0, 70, 0], yaw=0, time="day", times=["night"]),
            dict(pos=[0, 70, 0], yaw=0, times=[]),
            dict(pos=[0, 70, 0], yaw=0, times=[None]),
            dict(pos=[0, 70, 0], yaw=0, eye_level="yes"),
            dict(pos=[0, 70, 0], yaw=0, wait_ticks=5),
        ]
        for case in cases:
            with self.subTest(case=case), self.assertRaises(server.ToolInput):
                self.call("camera_capture", **case)
        self.assertFalse(self.sessions)


class Orbit(Base):
    box = {"from": [0, 64, 0], "to": [19, 83, 19]}

    def test_cameras_surround_the_box_in_compass_order(self):
        self.call("capture_orbit", views=4, elevation_deg=0, **self.box)
        shots = self.shots()
        self.assertEqual([s["label"] for s in shots], ["north 0", "east 90", "south 180", "west 270"])
        north, east, south, west = (s["candidates"][0] for s in shots)
        self.assertLess(north[2], 0)
        self.assertGreater(east[0], 20)
        self.assertGreater(south[2], 20)
        self.assertLess(west[0], 0)
        for s in shots:
            self.assertEqual(s["look_at"], [10, 74, 10])
            self.assertEqual(s["target"], [[-0.5, 63.5, -0.5], [20.5, 84.5, 20.5]])
            self.assertEqual(s["fov"], 60)

    def test_fitted_distance_holds_the_bounding_sphere(self):
        self.call("capture_orbit", views=2, elevation_deg=0, **self.box)
        first = self.shots()[0]["candidates"][0]
        distance = math.dist(first, [10, 74, 10])
        self.assertGreater(distance * math.sin(math.radians(30)), math.dist([0, 64, 0], [20, 84, 20]) / 2)

    def test_blocked_views_have_higher_fallbacks(self):
        self.call("capture_orbit", views=2, elevation_deg=10, **self.box)
        heights = [c[1] for c in self.shots()[0]["candidates"]]
        self.assertGreater(len(heights), 3)
        self.assertGreater(heights[-1], heights[0])

    def test_eye_level_stands_outside_the_footprint(self):
        self.call("capture_orbit", views=8, eye_level=True, distance=3, **self.box)
        for s in self.shots():
            self.assertTrue(s["eye_level"])
            x, y, z = s["candidates"][0]
            self.assertFalse(0 <= x <= 20 and 0 <= z <= 20)
            self.assertGreater(y, 64)

    def test_top_view(self):
        self.call("capture_orbit", views=2, top=True, **self.box)
        top = self.shots()[-1]
        self.assertEqual(top["label"], "from above, north up")
        self.assertGreater(top["pos"][1], 84)

    def test_more_than_twelve_pictures_split_into_sessions(self):
        out = self.call("capture_orbit", views=8, times=["day", "night"], **self.box)
        self.assertEqual([len(a["shots"]) for a, _ in self.sessions], [12, 4])
        self.assertEqual(self.summary(out)["captured"], 16)

    def test_too_many_pictures(self):
        with self.assertRaisesRegex(server.ToolInput, "at most 24"):
            self.call("capture_orbit", views=12, times=["day", "night", "sunset"], **self.box)
        self.assertFalse(self.sessions)

    def test_client_timeout_outlasts_the_mod_deadline(self):
        self.call("capture_orbit", views=12, wait_ticks=200, **self.box)
        self.assertEqual(self.sessions[0][1], 200)


class Rooms(Base):
    room = {"name": "salon", "from": [10, 65, 20], "to": [17, 68, 27]}

    def test_opposite_corners_at_eye_height(self):
        self.call("capture_rooms", rooms=[self.room])
        a, b = self.shots()
        self.assertEqual(a["label"], "salon, from north-west")
        self.assertEqual(b["label"], "salon, from south-east")
        self.assertEqual(a["candidates"][0], [10.5, 66.62, 20.5])
        self.assertEqual(b["candidates"][0], [17.5, 66.62, 27.5])
        self.assertEqual(a["fov"], 80)

    def test_fallbacks_move_towards_the_middle_and_stay_inside(self):
        self.call("capture_rooms", rooms=[self.room], views_per_room=1)
        points = self.shots()[0]["candidates"]
        gaps = [math.dist(p[::2], [14, 24]) for p in points]
        self.assertEqual(gaps, sorted(gaps, reverse=True))

    def test_low_ceiling_keeps_the_camera_under_it(self):
        self.call("capture_rooms", rooms=[{"from": [0, 65, 0], "to": [4, 65, 4]}], views_per_room=1)
        self.assertAlmostEqual(self.shots()[0]["candidates"][0][1], 65.7)

    def test_detected_rooms_largest_first(self):
        report = {"rooms": {"count": 2, "examples": [
            dict(id=1, feet_y=65, bounds=[[1, 65, 1], [3, 65, 3]], free_cells=9, ceiling_heights={3: 9}),
            dict(id=2, feet_y=65, bounds=[[6, 65, 1], [12, 65, 7]], free_cells=49, ceiling_heights={4: 40, 2: 9}),
        ]}}
        with patch.object(camera_tools.diagnostics.Diagnostics, "region", return_value={"grid": {}, "entities": []}), \
                patch.object(camera_tools.arch, "interior", return_value=report):
            self.call("capture_rooms", views_per_room=1, **{"from": [0, 64, 0], "to": [14, 70, 9]})
        self.assertEqual([s["label"] for s in self.shots()], ["room 2, from north-west", "room 1, from north-west"])
        self.assertEqual(self.shots()[0]["target"], [[5.9, 64.9, 0.9], [13.1, 69.1, 8.1]])

    def test_detection_on_a_real_grid(self):
        grid = {}
        for x in range(0, 9):
            for y in range(64, 70):
                for z in range(0, 9):
                    shell = x in (1, 7) or z in (1, 7) or y in (64, 68)
                    inside = 1 <= x <= 7 and 1 <= z <= 7 and y <= 68
                    grid[x, y, z] = "minecraft:stone" if (inside and shell) or y == 64 else "minecraft:air"
        with patch.object(camera_tools.diagnostics.Diagnostics, "region", return_value={"grid": grid, "entities": []}):
            rooms = camera_tools.detect_rooms(server, {"from": [0, 64, 0], "to": [8, 69, 8]})
        self.assertEqual(rooms, [("room 1", [2.0, 65.0, 2.0], [7.0, 68.0, 7.0])])

    def test_no_room_found(self):
        with patch.object(camera_tools.diagnostics.Diagnostics, "region", return_value={"grid": {}, "entities": []}), \
                patch.object(camera_tools.arch, "interior", return_value={"rooms": {"count": 0, "examples": []}}), \
                self.assertRaisesRegex(server.ToolInput, "No enclosed room"):
            self.call("capture_rooms", **{"from": [0, 64, 0], "to": [3, 66, 3]})
        self.assertFalse(self.sessions)

    def test_needs_exactly_one_source(self):
        for args in ({}, {"rooms": [self.room], "from": [0, 0, 0], "to": [1, 1, 1]}):
            with self.subTest(args=args), self.assertRaises(server.ToolInput):
                self.call("capture_rooms", **args)


class Detail(Base):
    def test_four_diagonals_that_require_a_clear_view(self):
        self.call("capture_detail", pos=[5, 70, 5])
        shots = self.shots()
        self.assertEqual([s["label"] for s in shots], ["north-east", "south-east", "south-west", "north-west"])
        for s in shots:
            self.assertTrue(s["require_clear"])
            self.assertEqual(s["look_at"], [5.5, 70.5, 5.5])
            self.assertEqual(s["fov"], 50)

    def test_faces_put_the_camera_on_that_side(self):
        self.call("capture_detail", pos=[5, 70, 5], faces=["north", "west", "up"], allow_occluded=True)
        north, west, up = self.shots()
        self.assertLess(north["candidates"][0][2], 5)
        self.assertLess(west["candidates"][0][0], 5)
        self.assertGreater(up["candidates"][0][1], 71)
        self.assertNotIn("require_clear", north)

    def test_box_limits(self):
        for args in ({"from": [0, 0, 0], "to": [40, 2, 2]}, {}, {"pos": [1, 2, 3], "from": [0, 0, 0], "to": [1, 1, 1]},
                     {"pos": [1, 2, 3], "faces": ["down"]}, {"pos": [1, 2, 3], "faces": ["north", "north"]}):
            with self.subTest(args=args), self.assertRaises(server.ToolInput):
                self.call("capture_detail", **args)
        self.assertFalse(self.sessions)


class Answers(Base):
    def test_skipped_shot_keeps_pictures_matched_to_labels(self):
        def answer(shots):
            rows = [{"label": "a", "status": "skipped", "reason": "no candidate position has a clear view of the target"},
                    {"label": "b", "status": "ok", "image": 0, "warnings": ["weather_active"]},
                    {"label": "c", "status": "ok", "image": 1},
                    {"label": "d", "status": "ok", "image": 7}]
            return self.response({"restored": True, "shots": rows}, 2)

        self.answer = answer
        with patch.object(views, "sheet", return_value=b"sheet") as sheet:
            out = self.call("capture_detail", pos=[5, 70, 5])
        self.assertEqual([label for label, _ in sheet.call_args[0][0]], ["b", "c"])
        rows = self.summary(out)["shots"]
        self.assertEqual([r["status"] for r in rows], ["skipped", "ok", "ok", "failed"])
        self.assertTrue(all("image" not in r for r in rows))
        self.assertEqual(rows[1]["warnings"], ["weather_active"])

    def test_abort_keeps_what_was_taken_and_stops(self):
        def answer(shots):
            rows = [{"label": "a", "status": "ok", "image": 0}, {"label": "b", "status": "aborted"}]
            return self.response({"restored": True, "aborted": "the player took damage", "shots": rows}, 1)

        self.answer = answer
        out = self.call("capture_orbit", views=8, times=["day", "night"], **{"from": [0, 64, 0], "to": [9, 70, 9]})
        self.assertEqual(len(self.sessions), 1)
        self.assertEqual(self.summary(out)["aborted"], "the player took damage")
        self.assertEqual(self.summary(out)["captured"], 1)

    def test_second_session_failing_keeps_the_first(self):
        def answer(shots):
            if len(self.sessions) == 2:
                raise server.ModError("Another camera capture is running.")
            return self.all_ok(shots)

        self.answer = answer
        out = self.call("capture_orbit", views=8, times=["day", "night"], **{"from": [0, 64, 0], "to": [9, 70, 9]})
        self.assertEqual(self.summary(out)["captured"], 12)
        self.assertIn("Another camera capture", self.summary(out)["aborted"])

    def test_nothing_captured_is_an_error(self):
        self.answer = lambda shots: self.response(
            {"restored": True, "shots": [{"label": "camera", "status": "skipped", "reason": "camera position is in an unloaded chunk"}]}, 0)
        with self.assertRaisesRegex(server.ToolInput, "unloaded chunk"):
            self.call("camera_capture", pos=[0, 70, 0], yaw=0)

    def test_failed_restore_is_loud(self):
        self.answer = lambda shots: self.response({"restored": False, "shots": [{"label": "camera", "status": "ok", "image": 0}]}, 1)
        out = self.call("camera_capture", pos=[0, 70, 0], yaw=0)
        self.assertFalse(self.summary(out)["restored"])
        self.assertIn("could not fully restore", self.summary(out)["warning"])

    def test_answer_without_report(self):
        self.answer = lambda shots: {"content": [{"type": "text", "text": "not json"}]}
        with self.assertRaisesRegex(server.ModError, "without its report"):
            self.call("camera_capture", pos=[0, 70, 0], yaw=0)

    def test_without_pillow_pictures_come_separately(self):
        with patch.object(views, "sheet", side_effect=ImportError):
            out = self.call("camera_capture", pos=[0, 70, 0], yaw=0, times=["day", "night"])
        self.assertEqual(len([c for c in out["content"] if c["type"] == "image"]), 2)
        self.assertIn("Pillow", self.summary(out)["note"])


if __name__ == "__main__":
    unittest.main()
