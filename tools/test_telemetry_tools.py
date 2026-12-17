"""Offline tests for server_telemetry and record_redstone. No game or network needed."""
import json
import pathlib
import re
import sys
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mcp-server"))
import server
import telemetry_tools


def state(t, seq, phase, i, block, signal=0, moving=None):
    row = dict(t=t, seq=seq, phase=phase, i=i, state=f"minecraft:{block}", signal=signal)
    if moving:
        row["moving"] = moving
    return row


# Trimmed from a real recording on a NeoForge 26.3 server: a piston pushing stone east, then retracting.
PISTON = {
    "status": "done", "source": "integrated", "recording_id": "integrated:a47c98ad", "dimension": "minecraft:overworld",
    "ticks_requested": 30, "ticks_observed": 30, "start_game_time": 67030, "end_game_time": 67060,
    "positions": [[10, 8, 20], [11, 8, 20], [12, 8, 20]],
    "initial": [{"state": "minecraft:piston[extended=false,facing=east]", "signal": 0},
                {"state": "minecraft:stone", "signal": 0}, {"state": "minecraft:air", "signal": 0}],
    "events": [
        state(6, 0, "update", 0, "piston[extended=true,facing=east]", 15),
        {"t": 6, "seq": 1, "phase": "piston", "pos": [10, 8, 20], "direction": "east", "move": "extend"},
        state(6, 2, "piston", 2, "moving_piston[facing=east,type=normal]", moving="minecraft:stone progress=0.0"),
        state(6, 3, "end", 2, "moving_piston[facing=east,type=normal]", moving="minecraft:stone progress=0.5"),
        state(8, 4, "update", 2, "stone"),
        {"t": 18, "seq": 5, "phase": "piston", "pos": [10, 8, 20], "direction": "east", "move": "retract"},
        state(20, 6, "update", 0, "piston[extended=false,facing=east]", 0),
    ],
    "dropped_events": 0,
}


class TelemetryToolTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.answer = {}
        p = patch.object(server, "mod_tool", self.fake)
        p.start()
        self.addCleanup(p.stop)
        self.tools = {t["name"]: t for t in telemetry_tools.tools(server)}

    def fake(self, name, args, timeout=None):
        self.calls.append((name, args, timeout))
        if isinstance(self.answer, Exception):
            raise self.answer
        return json.loads(json.dumps(self.answer))

    def call(self, name, **args):
        return json.loads(self.tools[name]["handler"](args))

    def record(self, **args):
        return self.call("record_redstone", **args)

    # ---- registration

    def test_definitions(self):
        self.assertEqual(set(self.tools), {"server_telemetry", "record_redstone"})
        for tool in self.tools.values():
            self.assertEqual(set(tool), {"name", "description", "handler", "inputSchema"})
            json.dumps(tool["inputSchema"])
        props = self.tools["record_redstone"]["inputSchema"]["properties"]
        self.assertEqual(set(props), {"positions", "ticks", "source", "wait_seconds", "recording_id", "cancel"})

    def test_names_do_not_replace_existing_tools(self):
        others = [t["name"] for t in server.TOOLS if t["name"] not in self.tools]
        self.assertIn("trace_redstone", others)
        self.assertIn("check_performance", others)

    def test_limits_match_the_mod(self):
        java = (ROOT / "mod/src/main/java/com/mcpbuilder/telemetry/Recordings.java").read_text(encoding="utf-8")
        for name in ("MAX_POSITIONS", "MAX_TICKS"):
            value = int(re.search(rf"int {name} = (\d+);", java).group(1))
            self.assertEqual(getattr(telemetry_tools, name), value)

    def test_remote_is_off_by_default_and_has_no_listener(self):
        folder = ROOT / "mod/src/main/java/com/mcpbuilder/telemetry"
        self.assertIn('.define("allowRemote", false)', (folder / "TelemetryConfig.java").read_text(encoding="utf-8"))
        for path in [*folder.glob("*.java"), ROOT / "mod/src/main/java/com/mcpbuilder/tools/TelemetryTools.java"]:
            text = path.read_text(encoding="utf-8")
            for forbidden in ("HttpServer", "ServerSocket", "InetSocketAddress", "AUTH_TOKEN"):
                self.assertNotIn(forbidden, text, f"{forbidden} in {path.name}")

    def test_common_classes_do_not_import_client_code(self):
        for path in (ROOT / "mod/src/main/java/com/mcpbuilder/telemetry").glob("*.java"):
            imports = [l for l in path.read_text(encoding="utf-8").splitlines() if l.startswith("import ")]
            bad = [l for l in imports if ".client." in l or "com.mojang.blaze3d" in l or "com.mcpbuilder.tools" in l]
            self.assertFalse(bad, path.name)

    # ---- argument validation: nothing reaches the mod

    def rejected(self, **args):
        with self.assertRaises(server.ToolInput):
            self.record(**args)
        self.assertFalse(self.calls)

    def test_needs_positions(self):
        self.rejected()
        self.rejected(positions=[])

    def test_bad_positions(self):
        for bad in ([[0, 0]], [[0, 0, 0.5]], [[0, 0, "0"]], [[0, 0, True]], [0, 0, 0], "0,0,0"):
            with self.subTest(bad=bad):
                self.rejected(positions=bad)

    def test_too_many_positions(self):
        self.rejected(positions=[[i, 0, 0] for i in range(65)])

    def test_bad_ticks(self):
        for bad in (0, 1201, 2.5, "20", True):
            with self.subTest(bad=bad):
                self.rejected(positions=[[0, 0, 0]], ticks=bad)

    def test_bad_wait(self):
        for bad in (-1, 46, "5", float("nan"), None):
            with self.subTest(bad=bad):
                self.rejected(positions=[[0, 0, 0]], wait_seconds=bad)

    def test_bad_source(self):
        self.rejected(positions=[[0, 0, 0]], source="paper")

    def test_unknown_argument(self):
        self.rejected(positions=[[0, 0, 0]], radius=5)

    def test_cancel_needs_id(self):
        self.rejected(positions=[[0, 0, 0]], cancel=True)
        self.rejected(recording_id="client:x", cancel="false")

    def test_id_excludes_start_arguments(self):
        for extra in ({"positions": [[0, 0, 0]]}, {"ticks": 5}, {"source": "client"}):
            with self.subTest(extra=extra):
                self.rejected(recording_id="client:x", **extra)
        self.rejected(recording_id="")

    # ---- forwarding

    def test_start_defaults(self):
        self.answer = dict(status="running", recording_id="client:1", source="client")
        self.record(positions=[[1, 2, 3]])
        self.assertEqual(self.calls, [("record_redstone",
                                       dict(wait_seconds=15, positions=[[1, 2, 3]], ticks=100, source="auto"), 60)])

    def test_continue_and_cancel(self):
        self.answer = dict(status="incomplete", reason="cancelled", source="remote")
        out = self.record(recording_id="remote:abc", cancel=True, wait_seconds=0)
        self.assertEqual(self.calls, [("record_redstone", dict(wait_seconds=0, recording_id="remote:abc", cancel=True), 45)])
        self.assertEqual(out["reason"], "cancelled")

    def test_running_returns_the_handle(self):
        self.answer = dict(status="running", recording_id="integrated:1", source="integrated",
                           ticks_requested=100, ticks_observed=0)
        out = self.record(positions=[[0, 0, 0]], wait_seconds=0)
        self.assertEqual(out["recording_id"], "integrated:1")
        self.assertIn("recording_id", out["next"])
        self.assertNotIn("positions", out)

    def test_mod_refusal_passes_through(self):
        self.answer = server.ModError("permission_denied: needs operator")
        with self.assertRaisesRegex(server.ModError, "permission_denied"):
            self.record(positions=[[0, 0, 0]], source="server")

    def test_old_mod(self):
        self.answer = server.ModError("Unknown tool: record_redstone")
        with self.assertRaisesRegex(server.ModError, "Update mcpbuilder"):
            self.record(positions=[[0, 0, 0]])

    def test_non_json_answer(self):
        with patch.object(server, "mod_tool", return_value="garbage"):
            with self.assertRaises(server.ToolInput):
                self.record(positions=[[0, 0, 0]])

    # ---- report

    def test_events_are_grouped_by_position(self):
        out = telemetry_tools.report(PISTON)
        self.assertEqual([len(c["changes"]) for c in out["positions"]], [2, 0, 3])
        self.assertEqual(out["positions"][2]["pos"], [12, 8, 20])
        self.assertEqual(out["positions"][2]["changes"][-1],
                         dict(t=8, phase="update", state="minecraft:stone", signal=0))
        self.assertEqual(out["piston_events"], [dict(t=6, pos=[10, 8, 20], direction="east", move="extend"),
                                                dict(t=18, pos=[10, 8, 20], direction="east", move="retract")])
        self.assertNotIn("warning", out)

    def test_scope_names_the_evidence(self):
        self.assertIn("integrated server", telemetry_tools.report(PISTON)["scope"])
        client = telemetry_tools.report({**PISTON, "source": "client", "fallback_reason": "disabled: off"})
        self.assertIn("Not evidence of server timing", client["scope"])
        self.assertEqual(client["fallback_reason"], "disabled: off")

    def test_dropped_events_warn(self):
        out = telemetry_tools.report({**PISTON, "dropped_events": 7})
        self.assertEqual(out["dropped_events"], 7)
        self.assertIn("cap", out["warning"])

    def test_output_is_bounded(self):
        events = [state(i + 1, i, "end", 0, "stone") for i in range(250)]
        out = telemetry_tools.report({**PISTON, "events": events})
        self.assertEqual(len(out["positions"][0]["changes"]), 200)
        self.assertEqual(out["positions"][0]["changes_omitted"], 50)

    def test_pistons_are_bounded(self):
        events = [dict(t=1, seq=i, phase="piston", pos=[0, 0, 0], direction="up", move="extend") for i in range(310)]
        out = telemetry_tools.report({**PISTON, "events": events})
        self.assertEqual(out["piston_events_omitted"], 10)

    # ---- signal summary

    def summary(self, initial, *samples):
        return telemetry_tools.signal_summary({"signal": initial}, [dict(t=t, signal=s) for t, s in samples])

    def test_clock_period(self):
        self.assertEqual(self.summary(0, (2, 15), (4, 0), (10, 15), (12, 0), (18, 15), (20, 0)),
                         dict(signal_on_at=[2, 10, 18], period_ticks=8))

    def test_irregular_clock_has_no_period(self):
        self.assertEqual(self.summary(0, (2, 15), (4, 0), (10, 15), (12, 0), (19, 15)), dict(signal_on_at=[2, 10, 19]))

    def test_strength_change_is_not_a_new_pulse(self):
        self.assertEqual(self.summary(0, (2, 15), (3, 7), (4, 0)), dict(signal_on_at=[2]))

    def test_last_value_in_a_tick_wins(self):
        self.assertEqual(self.summary(0, (2, 15), (2, 0)), {})

    def test_unknown_signal(self):
        self.assertEqual(self.summary(-1, (2, 15)), {})
        self.assertEqual(self.summary(0, (2, -1)), {})

    # ---- server_telemetry

    def metrics(self, tick=None, dimensions=()):
        self.answer = dict(source="integrated", tick=dict(target_tps=20, tps_measured=20, tps_window_ticks=100,
                           mspt=dict(avg=10, p50=9, p95=20, max=40, samples=100), **{}) | (tick or {}),
                           dimensions=list(dimensions))
        return self.call("server_telemetry")

    def test_healthy(self):
        out = self.metrics()
        self.assertNotIn("warnings", out)
        self.assertEqual(self.calls, [("server_telemetry", {}, 30)])

    def test_low_tps(self):
        out = self.metrics(dict(tps_measured=12.5, mspt=dict(p95=80)))
        self.assertEqual(len(out["warnings"]), 2)
        self.assertIn("12.5 TPS", out["warnings"][0])
        self.assertIn("80 ms", out["warnings"][1])

    def test_short_window_does_not_claim_low_tps(self):
        self.assertNotIn("warnings", self.metrics(dict(tps_measured=5, tps_window_ticks=3)))

    def test_paused_suppresses_performance_claims(self):
        out = self.metrics(dict(paused=True, tps_measured=1, mspt=dict(p95=500)))
        self.assertEqual(out["warnings"], ["The game is paused: tick figures are from before the pause."])

    def test_frozen_and_sprinting(self):
        self.assertIn("frozen", self.metrics(dict(frozen=True))["warnings"][0])
        self.assertIn("sprint", self.metrics(dict(sprinting=True, tps_measured=900))["warnings"][0])

    def test_spawn_cap(self):
        def dimension(count, cap, rule=True):
            return dict(id="minecraft:overworld", mob_spawning=dict(spawn_mobs_gamerule=rule, supported=True,
                        categories={"monster": dict(count=count, global_cap=cap)}))
        self.assertIn("70/70", self.metrics(dimensions=[dimension(70, 70)])["warnings"][0])
        self.assertNotIn("warnings", self.metrics(dimensions=[dimension(69, 70)]))
        self.assertNotIn("warnings", self.metrics(dimensions=[dimension(0, 0)]))
        self.assertNotIn("warnings", self.metrics(dimensions=[dimension(70, 70, rule=False)]))

    def test_unsupported_spawning(self):
        self.assertNotIn("warnings", self.metrics(dimensions=[dict(id="x", mob_spawning=dict(supported=False))]))

    def test_server_telemetry_takes_no_arguments(self):
        with self.assertRaises(server.ToolInput):
            self.call("server_telemetry", dimension="overworld")
        self.assertFalse(self.calls)


if __name__ == "__main__":
    unittest.main()
