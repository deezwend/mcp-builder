"""Offline tests: the player's pause, cancel and undo as the agent sees them, and the announce tool."""
import pathlib
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "mcp-server"))
import server

RUNNING = {"state": "running", "job_id": 7, "commands_sent": 40, "commands_total": 100}
PAUSED = {**RUNNING, "paused": True, "hint": "call build_status"}
STOPPED = {"state": "cancelled: stopped by the player in the game", "job_id": 7, "commands_sent": 40, "commands_total": 100}


class LiveTestCase(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.answers = {}
        for key, value in (("mod_tool", self.fake), ("mark_mutation", lambda: None), ("real_support", lambda a, b: []),
                           ("load_mod_config", lambda force=False: {"maxBlocksPerCall": 100000}),
                           ("_mod_has", lambda tool: True)):
            p = patch.object(server, key, value)
            p.start()
            self.addCleanup(p.stop)

    def fake(self, name, args=None, timeout=0):
        self.calls.append((name, args))
        return dict(self.answers[name])


class PauseTests(LiveTestCase):
    def assert_paused(self, text):
        self.assertIn("PAUSED BY THE PLAYER", text)
        self.assertIn("Do not cancel it", text)
        self.assertNotIn("call job to wait more", text)

    def test_a_build_the_player_pauses_is_not_reported_as_a_hang(self):
        self.answers["build_status"] = {"current": PAUSED, "queued_jobs": 0, "paused": True}
        text = server.finish_build(RUNNING, 30)
        self.assert_paused(text)
        self.assertNotIn("hint:", text)

    def test_an_ordinary_running_build_says_nothing_of_a_pause(self):
        self.answers["build_status"] = {"current": RUNNING, "queued_jobs": 0, "paused": False}
        text = server.finish_build(RUNNING, 30)
        self.assertNotIn("PAUSED", text)
        self.assertIn("still running", text)

    def test_job_tells_of_the_pause(self):
        self.answers["build_status"] = {"current": PAUSED, "queued_jobs": 2, "paused": True}
        text = server.t_job({})
        self.assert_paused(text)
        self.assertTrue(text.startswith("paused:"))

    def test_an_older_mod_without_the_field_works(self):
        self.answers["build_status"] = {"current": RUNNING, "queued_jobs": 0}
        self.assertTrue(server.t_job({}).startswith("running:"))
        self.assertFalse(server.is_paused(None))

    def test_a_tiled_build_stops_and_keeps_its_place(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(server, "STATE_DIR", pathlib.Path(folder)):
            self.answers["place_blueprint"] = {**RUNNING, "blocks_to_change": 6000}
            self.answers["build_status"] = {"current": PAUSED, "queued_jobs": 0, "paused": True}
            bp = {"palette": {"#": "minecraft:stone"}, "layers": [["#" * 60] * 50 for _ in range(10)]}
            text, done = server.build_tiles(bp, [0, 64, 0], "none", 6000, 30)
            self.assertFalse(done)
            self.assert_paused(text)
            self.assertIn("build(resume=true)", text)
            self.assertEqual(sum(name == "place_blueprint" for name, _ in self.calls), 1)
            # Trying to go on while it is still paused sends nothing.
            self.assert_paused(server.t_build({"resume": True, "wait_seconds": 5}))
            self.assertEqual(sum(name == "place_blueprint" for name, _ in self.calls), 1)


class StoppedTests(LiveTestCase):
    def test_a_build_the_player_stopped_is_not_sent_again(self):
        self.answers["build_status"] = {"current": None, "queued_jobs": 0, "last_finished": STOPPED}
        text = server.finish_build(RUNNING, 30)
        self.assertIn("stopped this build on purpose", text)
        self.assertIn("Do not send it again", text)

    def test_a_tiled_build_stops_with_it(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(server, "STATE_DIR", pathlib.Path(folder)):
            self.answers["place_blueprint"] = STOPPED
            bp = {"palette": {"#": "minecraft:stone"}, "layers": [["#" * 60] * 50 for _ in range(10)]}
            text, done = server.build_tiles(bp, [0, 64, 0], "none", 6000, 30)
            self.assertFalse(done)
            self.assertIn("ask the user before you go on", text)
            self.assertEqual(len(self.calls), 1)

    def test_an_unfinished_undo_is_not_called_undone(self):
        self.answers["undo"] = {"undone": [{"state": "done", "job_id": 1}, PAUSED, STOPPED], "remaining_history": []}
        text = server.t_undo({"count": 3})
        self.assertIn("undone: 1 operation(s)", text)
        self.assertIn("NOT completely undone: 2 operation(s)", text)


    def test_an_undo_with_missing_blocks_is_not_called_undone(self):
        good = {"state": "done", "job_id": 1, "placed_check": {"checked": 5, "wrong": 0, "unloaded": 0}}
        for bad, why in (({"placed_check": {"checked": 5, "wrong": 3}}, "3 block(s) are not back"),
                         ({"placed_check": {"checked": 5, "wrong": 0, "unloaded": 4}}, "4 block(s) could not be checked"),
                         ({"failed": 2}, "2 command(s) failed")):
            self.answers["undo"] = {"undone": [good, {"state": "done", "job_id": 2, **bad}]}
            text = server.t_undo({"steps": 2})
            self.assertIn("undone: 1 operation(s)", text)
            self.assertIn("NOT completely undone: 1", text)
            self.assertIn(why, text)
        self.answers["undo"] = {"undone": [good]}
        self.assertNotIn("NOT", server.t_undo({}))


class BuildTestCase(LiveTestCase):
    UNDO = {"state": "done", "job_id": 8, "label": "undo place_blueprint", "commands_sent": 40, "commands_total": 40}
    BP = {"palette": {"#": "minecraft:stone"}, "layers": [["#" * 60] * 50 for _ in range(10)]}

    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        p = patch.object(server, "STATE_DIR", pathlib.Path(folder.name))
        p.start()
        self.addCleanup(p.stop)
        self.answers["place_blueprint"] = {**RUNNING, "blocks_to_change": 6000}

    def tiles_sent(self):
        return sum(name == "place_blueprint" for name, _ in self.calls)


class OtherJobTests(BuildTestCase):
    """The newest finished job is the player's undo, not the build the bridge waits for."""

    def test_f10_stops_a_tiled_build(self):
        self.answers["build_status"] = {"current": None, "last_finished": self.UNDO, "job": STOPPED}
        text, done = server.build_tiles(self.BP, [0, 64, 0], "none", 6000, 30)
        self.assertFalse(done)
        self.assertIn("STOPPED at tile 1/5", text)
        self.assertEqual(self.tiles_sent(), 1)
        self.assertEqual(self.calls[-1][1]["job_id"], 7)

    def test_an_older_mod_cannot_tell_and_the_build_stops_as_well(self):
        self.answers["build_status"] = {"current": None, "last_finished": self.UNDO}
        text, done = server.build_tiles(self.BP, [0, 64, 0], "none", 6000, 30)
        self.assertFalse(done)
        self.assertIn("unknown", text)
        self.assertEqual(self.tiles_sent(), 1)

    def test_a_single_build_does_not_report_the_undo_as_its_success(self):
        self.answers["build_status"] = {"current": None, "last_finished": self.UNDO, "job": STOPPED}
        self.assertIn("stopped this build on purpose", server.finish_build(RUNNING, 5))
        self.assertIn("cancelled", server.finished_job(RUNNING, 5)["state"])

    def test_block_data_is_not_written_onto_a_stopped_build(self):
        self.answers["build_status"] = {"current": None, "last_finished": self.UNDO, "job": STOPPED}
        bp = {"palette": {"#": "minecraft:chest"}, "layers": [["#"]], "block_entities": [{"pos": [0, 0, 0], "snbt": "{}"}]}
        with patch.object(server, "blueprint_from_args", lambda args: dict(bp)):
            server.t_build({"origin": [0, 64, 0]})
            self.assertIn("place_blueprint", [name for name, _ in self.calls])
        self.assertNotIn("write_block_data", [name for name, _ in self.calls])

    def test_a_job_waiting_behind_another_is_still_running(self):
        st = {"current": {"state": "running", "job_id": 5}, "last_finished": None}
        self.assertEqual(server.job_outcome(st, 7)["state"], "running")

    def test_a_stop_between_two_tiles_stops_the_build(self):
        def mod(name, args=None, timeout=0):
            self.calls.append((name, args))
            if args.get("expect_player_stops", 4) != 4 or self.tiles_sent() == 2:
                raise server.ModError("Nothing was sent: the build was stopped by the player in the game (cancel or undo).")
            return {"state": "done", "job_id": 7, "player_stops": 4, "blocks_to_change": 6000}
        with patch.object(server, "mod_tool", mod):
            text, done = server.build_tiles(self.BP, [0, 64, 0], "none", 6000, 30)
        self.assertFalse(done)
        self.assertIn("STOPPED at tile 2/5", text)
        self.assertNotIn("expect_player_stops", self.calls[0][1])
        self.assertEqual(self.calls[1][1]["expect_player_stops"], 4)
        self.assertEqual(self.tiles_sent(), 2)


class BlockDataTests(BuildTestCase):
    """Sign texts and chest contents go only onto the build they belong to."""
    DONE = {"state": "done", "job_id": 7, "player_stops": 4, "world": "a/overworld", "blocks_to_change": 1}
    DATA = [{"pos": [0, 0, 0], "snbt": "{}"}]
    SMALL = {"palette": {"#": "minecraft:chest"}, "layers": [["#"]], "block_entities": DATA}
    REFUSED = "Nothing was sent: the build was stopped by the player in the game (cancel or undo)."

    def setUp(self):
        super().setUp()
        self.answers["place_blueprint"] = self.DONE
        self.answers["write_block_data"] = {"state": "done", "job_id": 8}
        self.state = server.STATE_DIR / "last_build.json"

    def build(self, bp=None, **args):
        with patch.object(server, "blueprint_from_args", lambda _: dict(bp or self.SMALL)), \
                patch.object(server, "require_new_mod", lambda what: None):
            return server.t_build({"origin": [0, 64, 0], "auto_fix": False, **args})

    def sent(self):
        return [args for name, args in self.calls if name == "write_block_data"]

    def assert_guarded(self):
        self.assertEqual([(a.get("expect_world"), a.get("expect_player_stops")) for a in self.sent()], [("a/overworld", 4)])

    def test_a_single_build_hands_on_its_world_and_stops(self):
        self.build()
        self.assert_guarded()

    def test_they_also_come_from_a_job_that_had_to_be_waited_for(self):
        self.answers["place_blueprint"] = RUNNING  # this answer names neither
        self.answers["build_status"] = {"current": None, "last_finished": None, "job": self.DONE}
        self.build()
        self.assert_guarded()

    def test_a_tiled_build_hands_them_on_as_well(self):
        text = self.build({**self.BP, "block_entities": self.DATA})
        self.assertEqual(self.tiles_sent(), 5)
        self.assert_guarded()
        self.assertIn("block data for 1 block(s)", text)
        self.assertFalse(self.state.exists())

    def test_a_paused_build_gets_its_data_with_resume(self):
        self.answers["place_blueprint"] = RUNNING
        self.answers["build_status"] = {"current": PAUSED, "paused": True, "queued_jobs": 0,
                                        "job": {**self.DONE, "state": "running", "paused": True}}
        text = self.build(walk={"to": [1, 64, 1]})
        self.assertEqual(self.sent(), [])
        self.assertIn("not written yet: the build is paused", text)
        self.assertIn("walk not checked yet", text)
        self.answers["place_blueprint"] = self.DONE
        self.answers["build_status"] = {"current": None, "last_finished": self.DONE, "queued_jobs": 0}
        server.t_build({"resume": True})
        self.assert_guarded()
        self.assertFalse(self.state.exists())

    def test_refused_data_does_not_hide_the_build_and_can_be_written_later(self):
        for bp in (self.SMALL, {**self.BP, "block_entities": self.DATA}):
            def mod(name, args=None, timeout=0):
                if name == "write_block_data":
                    raise server.ModError(self.REFUSED)
                return dict(self.DONE)
            with patch.object(server, "mod_tool", mod):
                text = self.build(bp)
            self.assertIn("NOT written: " + self.REFUSED, text)
            self.assertIn("ask the user first", text)
            self.assertIn("blueprint ", text)
            self.assertTrue(self.state.exists())
            self.answers["build_status"] = {"current": None, "last_finished": None, "queued_jobs": 0}
            self.calls.clear()
            server.t_build({"resume": True})
            self.assertEqual((self.tiles_sent(), len(self.sent())), (1, 1))

    def test_data_the_player_stopped_is_reported_as_incomplete(self):
        self.answers["write_block_data"] = STOPPED
        self.assertIn("block data NOT complete", self.build())
        self.assertTrue(self.state.exists())

    def test_resume_notices_a_stop_that_came_after_the_build_was_left_running(self):
        self.answers["place_blueprint"] = RUNNING
        self.answers["build_status"] = {"current": None, "job": {**self.DONE, "state": "running"}}
        self.build({**self.BP, "block_entities": self.DATA})
        self.answers["build_status"] = {"current": None, "last_finished": STOPPED, "queued_jobs": 0}
        self.answers["place_blueprint"] = {**self.DONE, "player_stops": 5}

        def mod(name, args=None, timeout=0):
            if name == "place_blueprint" and args.get("expect_player_stops", 5) != 5:
                raise server.ModError(self.REFUSED)
            return self.fake(name, args, timeout)
        with patch.object(server, "mod_tool", mod):
            self.calls.clear()
            self.assertIn("STOPPED at tile 1/5", server.t_build({"resume": True}))
            self.assertEqual(self.tiles_sent(), 0)
            # The agent asked, the user agreed: a second resume is their decision.
            self.assertIn("built 5 tile(s)", server.t_build({"resume": True}))


class AnnounceTests(LiveTestCase):
    def setUp(self):
        super().setUp()
        self.answers["broadcast_status"] = {"seen_by": "everybody"}

    def test_it_is_listed_with_a_handler(self):
        tool = next(t for t in server.TOOLS if t["name"] == "announce")
        self.assertIs(tool["handler"], server.t_announce)
        self.assertEqual(set(tool["inputSchema"]["properties"]),
                         {"message", "progress", "stage", "tone", "speaker", "clear", "bossbar", "sound"})

    def test_arguments_reach_the_mod(self):
        text = server.t_announce({"message": "Çatı bitti", "progress": 60, "stage": "Çatı", "tone": "success",
                                  "speaker": "Usta", "bossbar": True, "sound": True})
        self.assertIn("seen by everybody", text)
        self.assertEqual(self.calls, [("broadcast_status", {
            "message": "Çatı bitti", "progress": 60, "stage": "Çatı", "tone": "success", "speaker": "Usta",
            "bossbar": True, "sound": True})])

    def test_progress_zero_counts(self):
        server.t_announce({"progress": 0})
        self.assertEqual(self.calls[0][1], {"progress": 0})

    def test_nothing_to_say_is_refused(self):
        for args in ({}, {"tone": "error"}, {"clear": False}):
            with self.assertRaises(server.ToolInput):
                server.t_announce(args)
        self.assertFalse(self.calls)

    def test_an_older_mod_is_named_as_the_reason(self):
        with patch.object(server, "_mod_has", lambda tool: False), self.assertRaises(server.ToolInput) as caught:
            server.t_announce({"message": "x"})
        self.assertIn("0.14.0", str(caught.exception))
        self.assertFalse(self.calls)


class VersionTests(unittest.TestCase):
    def test_the_readme_names_the_bridge(self):
        readme = (pathlib.Path(server.__file__).parent / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"Köprü {len(server.TOOLS)} araç", readme)
        self.assertIn(f"## Köprü {server.SERVER_VERSION} ve mod 0.14.0", readme)

    def test_the_mod_names_one_version(self):
        mod = pathlib.Path(__file__).resolve().parents[1] / "mod"
        self.assertIn('version="0.14.0"', (mod / "src/main/resources/META-INF/neoforge.mods.toml").read_text(encoding="utf-8").replace("'", '"'))
        self.assertIn("0.14.0", (mod / "build.gradle").read_text(encoding="utf-8"))
        self.assertIn('"0.14.0"', (mod / "src/main/java/com/mcpbuilder/mcp/McpHttpServer.java").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
