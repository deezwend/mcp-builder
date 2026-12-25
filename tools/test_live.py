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
        self.assertIn("NOT undone yet: 2 operation(s)", text)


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
