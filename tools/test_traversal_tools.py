"""Offline tests for test_traversal, preview_undo and undo_conflict_report. No game is contacted.

The Python layer is tested with a fake mod. The Java logic (path probe, stop rules, undo classifier) is covered by
mod/src/harness/java/TraversalChecks.java.
"""
import json
import pathlib
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "mcp-server"))
import server
import traversal_tools


class Base(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.mutations = 0
        self.reply = {"status": "dry_run", "executed": False}
        self.error = None
        for key, value in (("mod_tool", self.fake), ("mark_mutation", self.mutated), ("settle", lambda: None)):
            p = patch.object(server, key, value)
            p.start()
            self.addCleanup(p.stop)
        self.tools = {t["name"]: t for t in traversal_tools.tools(server)}

    def fake(self, name, args, timeout=None):
        self.calls.append((name, args, timeout))
        if self.error:
            raise server.ModError(self.error)
        return self.reply

    def mutated(self):
        self.mutations += 1

    def call(self, name, **args):
        return json.loads(self.tools[name]["handler"](args))

    def refused(self, name, **args):
        with self.assertRaises(server.ToolInput):
            self.call(name, **args)
        self.assertEqual(self.calls, [], "invalid arguments must not reach the game")


class Registration(Base):
    def test_names_and_schemas(self):
        self.assertEqual(set(self.tools), {"test_traversal", "preview_undo", "undo_conflict_report"})
        schema = self.tools["test_traversal"]["inputSchema"]
        self.assertEqual(schema["required"], ["waypoints"])
        self.assertIs(schema["properties"]["execute"]["default"], False)
        self.assertEqual(schema["properties"]["waypoints"]["maxItems"], 32)

    def test_names_do_not_shadow_other_tools(self):
        others = {t["name"] for t in server.TOOLS if t["handler"].__module__ != "traversal_tools"}
        self.assertFalse(set(self.tools) & others)

    def test_undo_tools_offer_no_way_to_undo(self):
        for name in ("preview_undo", "undo_conflict_report"):
            props = self.tools[name]["inputSchema"]["properties"]
            self.assertFalse({"execute", "allow_container_loss", "list"} & set(props))


class Traverse(Base):
    def test_dry_is_the_default(self):
        self.call("test_traversal", waypoints=[[1, 64, 2]])
        self.assertEqual(len(self.calls), 1)
        name, args, _ = self.calls[0]
        self.assertEqual(name, "test_traversal")
        self.assertIs(args["execute"], False)
        self.assertIs(args["allow_jump"], False)
        self.assertEqual(self.mutations, 0)

    def test_execute_only_with_a_real_true(self):
        for value in ("true", "false", "yes", 1, 0, None, [], {}):
            with self.subTest(value=value):
                self.refused("test_traversal", waypoints=[[1, 64, 2]], execute=value)

    def test_execute_is_forwarded_and_marks_a_mutation(self):
        self.reply = {"status": "completed", "executed": True, "controls_restored": True}
        result = self.call("test_traversal", waypoints=[[1, 64, 2]], execute=True, timeout_seconds=20)
        self.assertTrue(result["controls_restored"])
        self.assertIs(self.calls[0][1]["execute"], True)
        self.assertGreater(self.calls[0][2], 20 + 12, "the HTTP call must outlive the run")
        self.assertEqual(self.mutations, 1)

    def test_failed_execute_still_marks_a_mutation(self):
        self.error = "connection reset"
        with self.assertRaises(server.ModError):
            self.call("test_traversal", waypoints=[[1, 64, 2]], execute=True)
        self.assertEqual(self.mutations, 1)

    def test_execute_is_not_retried(self):
        self.error = "timed out"
        with self.assertRaises(server.ModError):
            self.call("test_traversal", waypoints=[[1, 64, 2]], execute=True)
        self.assertEqual(len(self.calls), 1)

    def test_stuck_report_passes_through(self):
        self.reply = {"status": "stopped", "executed": True, "reason": "stuck", "stuck_at": [4.69, 64.0, 2.5],
                      "blocker": {"reason": "blocked", "block": "minecraft:stone", "pos": [5, 64, 2]}}
        self.assertEqual(self.call("test_traversal", waypoints=[[9, 64, 2]], execute=True), self.reply)

    def test_bad_waypoints(self):
        for value in (None, [], "1,64,2", [[1, 64]], [[1, 64, 2, 3]], [[1.5, 64, 2]], [["1", 64, 2]], [[True, 64, 2]],
                      [[0, 64, 0]] * 33):
            with self.subTest(value=value):
                self.refused("test_traversal", waypoints=value)

    def test_bad_limits(self):
        for key, value in (("max_drop", -1), ("max_drop", 3.1), ("max_drop", float("nan")), ("max_drop", "1"),
                           ("timeout_seconds", 0), ("timeout_seconds", 61), ("timeout_seconds", 2.5),
                           ("stuck_seconds", 0), ("stuck_seconds", 11), ("hostile_radius", 33),
                           ("hostile_radius", float("inf")), ("allow_jump", "false")):
            with self.subTest(key=key, value=value):
                self.refused("test_traversal", waypoints=[[1, 64, 2]], **{key: value})

    def test_unknown_arguments_are_not_forwarded(self):
        self.call("test_traversal", waypoints=[[1, 64, 2]], force=True, teleport=True)
        self.assertFalse({"force", "teleport"} & set(self.calls[0][1]))

    def test_old_mod_gets_a_clear_message(self):
        self.error = "Unknown tool: test_traversal"
        with self.assertRaisesRegex(server.ModError, "registers TraversalTools"):
            self.call("test_traversal", waypoints=[[1, 64, 2]])


class UndoInspection(Base):
    def test_defaults(self):
        self.call("preview_undo")
        self.assertEqual(self.calls, [("preview_undo", {"changed": "refuse"}, 60)])

    def test_report_asks_the_server_by_default(self):
        self.call("undo_conflict_report")
        self.assertIs(self.calls[0][1]["server_nbt"], True)

    def test_server_nbt_can_be_off(self):
        self.call("undo_conflict_report", server_nbt=False)
        self.assertIs(self.calls[0][1]["server_nbt"], False)

    def test_selection_is_forwarded(self):
        self.call("undo_conflict_report", id=7, changed="keep", max_listed=5)
        self.assertEqual(self.calls[0][1], {"id": 7, "changed": "keep", "max_listed": 5, "server_nbt": True})

    def test_id_and_steps_exclude_each_other(self):
        self.refused("preview_undo", id=7, steps=2)

    def test_bad_arguments(self):
        for name in ("preview_undo", "undo_conflict_report"):
            for args in ({"steps": 0}, {"steps": 1.5}, {"steps": True}, {"id": "7"}, {"id": 0},
                         {"changed": "delete"}, {"max_listed": -1}, {"max_listed": 201}):
                with self.subTest(name=name, args=args):
                    self.refused(name, **args)
        self.refused("undo_conflict_report", server_nbt="false")

    def test_only_the_read_only_mod_tools_are_called(self):
        for changed in ("refuse", "keep", "overwrite"):
            self.call("preview_undo", changed=changed, steps=3)
            self.call("undo_conflict_report", changed=changed, steps=3)
        self.assertEqual({c[0] for c in self.calls}, {"preview_undo", "undo_conflict_report"})
        self.assertEqual(self.mutations, 0)


class JavaSource(unittest.TestCase):
    """Cheap guards on properties of the Java side that must not regress silently."""

    mod = pathlib.Path(__file__).resolve().parents[1] / "mod/src/main/java/com/mcpbuilder"

    def test_undo_inspection_has_no_write_paths(self):
        text = (self.mod / "tools/TraversalTools.java").read_text(encoding="utf-8")
        text += (self.mod / "world/UndoInspector.java").read_text(encoding="utf-8")
        for call in ("sendCommand", "BuildQueue.enqueue", "undo.remove", "undo.push", "undo.restore", "setBlock(", "useItemOn"):
            self.assertNotIn(call, text, call)

    def test_driver_never_presses_keys_or_sends_commands(self):
        text = (self.mod / "client/TraversalDriver.java").read_text(encoding="utf-8")
        for call in ("setDown(", "KeyMapping.set", "sendCommand", "teleportTo", "setPos(", "setDeltaMovement"):
            self.assertNotIn(call, text, call)


if __name__ == "__main__":
    unittest.main()
