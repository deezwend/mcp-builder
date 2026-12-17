"""Offline tests for the 1.9.0 tools: views, placement reports, display and move."""
import base64
import io
import pathlib
import sys
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "mcp-server"))
import server
import views


class ViewsTests(unittest.TestCase):
    box = ([10, 64, 20], [29, 75, 33])

    def test_outside_cameras_stand_outside_and_look_in(self):
        cams = views.cameras(*self.box, "outside")
        self.assertEqual(len(cams), 6)
        for label, pos, _ in cams:
            inside = 10 <= pos[0] <= 30 and 64 <= pos[1] <= 76 and 20 <= pos[2] <= 34
            self.assertFalse(inside, label)
        by = {label: pos for label, pos, _ in cams}
        self.assertLess(by["north side"][2], 20)
        self.assertGreater(by["east side"][0], 30)
        self.assertGreater(by["from above, north is up"][1], 76)

    def test_inside_cameras_stay_in_the_room(self):
        cams = views.cameras([0, 100, 0], [6, 103, 8], "inside")
        self.assertEqual(len(cams), 4)
        for label, pos, look in cams:
            for i, (lo, hi) in enumerate(((0, 7), (100, 104), (0, 9))):
                self.assertTrue(lo < pos[i] < hi, label)
                self.assertTrue(lo < look[i] < hi, label)

    def test_corner_order_does_not_matter(self):
        self.assertEqual(views.cameras(*self.box, "outside"), views.cameras(self.box[1], self.box[0], "outside"))

    def png(self):
        from PIL import Image
        buffer = io.BytesIO()
        Image.new("RGB", (64, 36), (200, 10, 10)).save(buffer, "PNG")
        return base64.b64encode(buffer.getvalue()).decode()

    def test_one_picture_comes_back(self):
        shot = {"content": [{"type": "image", "data": self.png()}]}
        with patch.object(server, "mod_tool_raw", return_value=shot) as mod, \
                patch.object(server, "require_clean_screenshots"):
            out = server.t_views({"from": self.box[0], "to": self.box[1]})
        self.assertEqual(mod.call_count, 6)
        self.assertEqual([c["type"] for c in out["content"]], ["text", "image"])

    def test_a_failed_angle_is_named(self):
        good = {"content": [{"type": "image", "data": self.png()}]}
        bad = {"isError": True, "content": [{"type": "text", "text": "Timed out"}]}
        with patch.object(server, "mod_tool_raw", side_effect=[good, bad, good, good]), \
                patch.object(server, "require_clean_screenshots"):
            out = server.t_views({"from": [0, 0, 0], "to": [5, 4, 5], "mode": "inside"})
        self.assertIn("north-east corner: Timed out", out["content"][0]["text"])


class PlacementReportTests(unittest.TestCase):
    def test_landed_with_state_or_liquid_differences(self):
        for kind in ("state", "liquid"):
            text = server.summarize_job({"state": "done", "placed_check": {
                "checked": 3, "wrong": 0, kind + "_differences": 1, kind + "_examples": ["1 2 3"]}})
            self.assertNotIn("all 3 blocks are as planned", text)
            self.assertIn(f"1 {kind} differences", text)
            self.assertIn("1 2 3", text)

    def test_all_landed(self):
        text = server.summarize_job({"state": "done", "placed_check": {"checked": 40, "wrong": 0, "unloaded": 0}})
        self.assertIn("all 40 blocks are as planned", text)

    def test_missing_blocks_are_loud(self):
        text = server.summarize_job({"state": "done", "placed_check": {
            "checked": 4812, "wrong": 22, "unloaded": 3, "examples": ["1 2 3: planned stone, found air"]}})
        self.assertIn("NOT FINISHED: 22 of 4812", text)
        self.assertIn("1 2 3: planned stone, found air", text)
        self.assertIn("3 block(s) could not be checked", text)

    def test_an_older_mod_says_nothing(self):
        self.assertNotIn("checked", server.summarize_job({"state": "done"}))


class ForwardingTests(unittest.TestCase):
    def test_move_needs_one_target(self):
        with patch.object(server, "_mod_has", return_value=True), patch.object(server, "mod_tool") as mod:
            for args in ({}, {"dest": [1, 2, 3], "offset": [1, 0, 0]}):
                with self.assertRaises(server.ToolInput):
                    server.t_move({"from": [0, 0, 0], "to": [1, 1, 1], **args})
        mod.assert_not_called()

    def test_old_mod_is_refused(self):
        with patch.object(server, "_mod_has", return_value=False), patch.object(server, "mod_tool") as mod:
            for call in (lambda: server.t_display({"displays": []}), lambda: server.t_move({}),
                         lambda: server.t_undo({"id": 4})):
                with self.assertRaises(server.ToolInput):
                    call()
        mod.assert_not_called()

    def test_undo_by_id_sends_only_the_id(self):
        with patch.object(server, "_mod_has", return_value=True), \
                patch.object(server, "mod_tool", return_value={"undone": []}) as mod:
            server.t_undo({"id": 7, "changed": "keep"})
        self.assertEqual(mod.call_args.args[1], {"id": 7, "changed": "keep"})

    def test_display_reports_what_did_not_appear(self):
        reply = {"state": "done", "displays": [], "not_seen": ["text at [1, 2, 3]"]}
        with patch.object(server, "_mod_has", return_value=True), patch.object(server, "mod_tool", return_value=reply):
            self.assertIn("NOT FINISHED: 1 display(s)", server.t_display({"displays": [{"kind": "text"}]}))


if __name__ == "__main__":
    unittest.main()
