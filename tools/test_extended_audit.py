"""Offline tests for audit_build deep checks. The mod connection is faked at http_rpc; no game is contacted."""
import json
import pathlib
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "mcp-server"))
import audit_checks as ac
import planning
import server

AIR, STONE = "minecraft:air", "minecraft:stone"
BOX = {"from": [0, 0, 0], "to": [2, 2, 2]}


def schema(props=None, required=()):
    return {"type": "object", "properties": props if props is not None else {"from": server.XYZ, "to": server.XYZ},
            "required": list(required)}


class Base(unittest.TestCase):
    def setUp(self):
        self.state, self.world, self.entities = AIR, "a", []
        self.rpc, self.scans, self.calls = [], 0, []
        self.patch(server, "http_rpc", self.fake_rpc)
        self.patch(server, "settle", lambda: None)
        # Only the fakes a test adds (plus check_geometry where asked for) may implement a deep check,
        # so the tests do not change meaning once the parallel modules are registered.
        names = {n for group in ac.CHECKS.values() for n in group}
        self.real = {t["name"]: t for t in server.TOOLS if t["name"] in names}
        self.patch(server, "TOOLS", [t for t in server.TOOLS if t["name"] not in names])

    def patch(self, target, key, value):
        p = patch.object(target, key, value)
        p.start()
        self.addCleanup(p.stop)

    def fake_rpc(self, method, params=None, timeout=0):
        name, args = params["name"], params["arguments"]
        self.rpc.append(name)
        if name == "scan_region":
            self.scans += 1
            a, b = args["from"], args["to"]
            size = [abs(x-y)+1 for x, y in zip(a, b)]
            out = dict(origin=list(a), size=size, palette=[dict(index=0, state=self.state)],
                       layers=[[" ".join(["0"]*size[0])]*size[2]]*size[1], world_id=self.world,
                       dimension="overworld", entities=self.entities)
        elif name == "check_support":
            out = {"support_issues": []}
        elif name == "check_light":
            out = {"floor_cells": 9}
        else:
            out = {"ok": True}
        return {"content": [{"type": "text", "text": json.dumps(out)}]}

    def add(self, name, result=None, run=None, props=None, required=()):
        def handler(args):
            self.calls.append((name, args))
            value = run(args) if run else result
            return value if isinstance(value, str) else json.dumps(value)
        server.TOOLS.append(dict(name=name, description="", inputSchema=schema(props, required), handler=handler))

    def audit(self, **args):
        tool = server.TOOL_MAP["audit_build"]
        return json.loads(tool["handler"]({**BOX, **args}))

    def deep(self, *checks, **args):
        return self.audit(checks=list(checks), **args)


class Compatibility(Base):
    def test_no_checks_is_the_old_audit(self):
        r = self.audit()
        self.assertNotIn("deep", r)
        self.assertEqual(self.scans, 1)
        self.assertFalse(any(x.startswith("check:") for x in r["unverified"]))

    def test_empty_list_runs_nothing(self):
        r = self.deep()
        self.assertEqual(r["deep"]["checks"], {})
        self.assertEqual(r["deep"]["not_requested"], list(ac.CHECKS))

    def test_schema(self):
        props = server.TOOL_MAP["audit_build"]["inputSchema"]["properties"]
        self.assertLessEqual({"checks", "check_options", "check_budget_seconds"}, props.keys())
        self.assertEqual(server.TOOL_MAP["audit_build"]["inputSchema"]["required"], [])


class Validation(Base):
    def setUp(self):
        super().setUp()
        self.add("check_functionality", {"status": "PASS"}, props={
            "from": server.XYZ, "to": server.XYZ, "execute": {"type": "boolean"}, "fix": {"type": "boolean"},
            "dry_run": {"type": "boolean"}, "action": {"type": "string"}, "extra": {"type": "object"},
            "limit": {"type": "integer", "minimum": 1, "maximum": 5},
            "mode": {"type": "string", "enum": ["a", "b"]},
            "targets": {"type": "array", "maxItems": 2, "items": server.XYZ}})

    def rejected(self, text, **args):
        with self.assertRaises(server.ToolInput) as caught:
            self.audit(**args)
        self.assertIn(text, str(caught.exception))
        self.assertEqual(self.rpc, [], "invalid arguments must be rejected before the world is read")
        self.assertEqual(self.calls, [])

    def option(self, text, **options):
        self.rejected(text, checks=["check_functionality"], check_options={"check_functionality": options})

    def test_unknown_check(self):
        self.rejected("Unknown checks", checks=["run_command"])

    def test_cannot_name_audit_itself(self):
        self.rejected("Unknown checks", checks=["audit_build"])

    def test_checks_type(self):
        self.rejected("array of check names", checks="all")

    def test_duplicates(self):
        self.rejected("duplicates", checks=["check_geometry", "check_geometry"])

    def test_options_without_checks(self):
        self.rejected("requires checks", check_options={})

    def test_options_for_unrequested(self):
        self.rejected("not requested", checks=[], check_options={"check_geometry": {}})

    def test_unknown_field(self):
        self.option("unknown fields", nope=1)

    def test_type(self):
        self.option("must be integer", limit="3")
        self.option("must be integer", limit=True)

    def test_range_and_enum(self):
        self.option("at most", limit=6)
        self.option("one of", mode="c")

    def test_nested_array(self):
        self.option("targets[0]", targets=[[1, 2]])

    def test_action_switches(self):
        self.option("read-only", execute=True)
        self.option("read-only", fix=True)
        self.option("read-only", dry_run=False)
        self.option("read-only", action="start")
        self.option("read-only", extra={"deeper": [{"execute": 1}]})

    def test_scene_in_options(self):
        self.option("set scene_id on audit_build", scene_id="x")

    def test_box_outside_audit(self):
        self.option("inside the audited box", **{"from": [0, 0, 0], "to": [9, 0, 0]})

    def test_half_box(self):
        self.option("both from and to", **{"from": [0, 0, 0]})

    def test_budget(self):
        self.rejected("at most 600", checks=[], check_budget_seconds=601)


class Arguments(Base):
    def test_inherits_declared_arguments_only(self):
        self.add("check_watertight", {"status": "PASS"}, props={"from": server.XYZ, "to": server.XYZ,
                                                                "headroom": {"type": "integer"}})
        self.deep("check_watertight", headroom=3, start=[1, 1, 1], **{"from": [2, 2, 2], "to": [0, 0, 0]})
        self.assertEqual(self.calls, [("check_watertight", {"from": [0, 0, 0], "to": [2, 2, 2], "headroom": 3})])

    def test_sub_box(self):
        self.add("check_watertight", {"status": "PASS"})
        self.deep("check_watertight", check_options={"check_watertight": {"from": [1, 1, 1], "to": [2, 2, 2]}})
        self.assertEqual(self.calls[0][1], {"from": [1, 1, 1], "to": [2, 2, 2]})

    def test_action_switches_are_pinned(self):
        flags = {k: {"type": "boolean"} for k in ("execute", "fix", "dry_run")}
        self.add("check_hopper_network", {"status": "PASS"}, props=flags)
        self.deep("check_hopper_network")
        self.assertEqual(self.calls[0][1], {"execute": False, "fix": False, "dry_run": True})

    def test_verify_complete_from_is_the_origin(self):
        props = {"blueprint_file": {"type": "string"}, "from": server.XYZ, "rotation": server.ROT}
        self.add("verify_complete", {"status": "PASS"}, props=props)
        self.patch(server, "load_blueprint", lambda _: dict(origin=[1, 1, 1], layers=[["A"]], palette={"A": AIR}))
        self.patch(server, "t_verify", lambda _: "PASS")
        self.deep("verify_complete", blueprint_file="x", origin=[1, 1, 1])
        self.assertEqual(self.calls[0][1], {"from": [1, 1, 1], "blueprint_file": "x"})
        self.calls.clear()
        self.deep("verify_complete", blueprint_file="x")
        self.assertEqual(self.calls[0][1], {"blueprint_file": "x"})
        self.calls.clear()
        self.deep("verify_complete", blueprint_file="x", check_options={"verify_complete": {"from": [90, 0, 90]}})
        self.assertEqual(self.calls[0][1], {"from": [90, 0, 90], "blueprint_file": "x"})

    def test_verify_complete_without_expectations_is_not_called(self):
        self.add("verify_complete", {"status": "PASS"}, props={"from": server.XYZ})
        r = self.deep("verify_complete")
        self.assertEqual(self.calls, [])
        self.assertIn("missing_options: one of", r["deep"]["checks"]["verify_complete"]["unknowns"][0])

    def test_missing_required_is_unknown_and_not_called(self):
        self.add("check_farm_conditions", {"status": "PASS"}, props={"pos": server.XYZ}, required=["pos"])
        r = self.deep("check_farm_conditions")
        self.assertEqual(self.calls, [])
        self.assertIn("missing_options: ['pos']", r["deep"]["checks"]["check_farm_conditions"]["unknowns"][0])
        r = self.deep("check_farm_conditions", check_options={"check_farm_conditions": {"pos": [1, 1, 1]}})
        self.assertEqual(r["deep"]["outcomes"]["pass"], ["check_farm_conditions"])

    def test_tools_are_resolved_at_call_time(self):
        r = self.deep("check_sightlines")
        self.assertIn("tool_unavailable", r["deep"]["checks"]["check_sightlines"]["unknowns"][0])
        self.assertEqual(r["status"], "INCOMPLETE")
        self.add("check_sightlines", {"status": "PASS"})
        self.assertEqual(self.deep("check_sightlines")["deep"]["outcomes"]["pass"], ["check_sightlines"])

    def test_telemetry_alias(self):
        self.add("server_metrics", {"status": "PASS"}, props={})
        entry = self.deep("server_telemetry")["deep"]["checks"]["server_telemetry"]
        self.assertEqual(entry["tool"], "server_metrics")
        self.assertEqual(self.calls, [("server_metrics", {})])

    def test_all(self):
        r = self.deep("all")
        self.assertEqual(list(r["deep"]["checks"]), list(ac.CHECKS))
        self.assertEqual(r["deep"]["not_requested"], [])


class Classification(unittest.TestCase):
    def outcome(self, data, check="x"):
        return ac.classify(check, data)[0]

    def test_statuses(self):
        for word, expected in [("PASS", "pass"), ("WARN", "warn"), ("FAIL", "fail"),
                               ("INCOMPLETE", "unknown"), ("unsupported", "unknown")]:
            self.assertEqual(self.outcome({"status": word}), expected, word)

    def test_ok_flag(self):
        self.assertEqual(self.outcome({"ok": True}), "pass")
        self.assertEqual(self.outcome({"ok": False}), "fail")

    def test_findings_override_a_pass(self):
        self.assertEqual(self.outcome({"status": "PASS", "hard_failures": ["blocked chest"]}), "fail")
        self.assertEqual(self.outcome({"status": "PASS", "unverified": ["plugins"]}), "unknown")
        self.assertEqual(self.outcome({"status": "PASS", "advisories": ["repetition"]}), "warn")

    def test_empty_findings(self):
        data = {"status": "PASS", "failures": [], "warnings": {"count": 0, "examples": []}, "unknowns": {}}
        self.assertEqual(self.outcome(data), "pass")

    def test_all_three_kinds_are_kept(self):
        outcome, found = ac.classify("x", {"failures": ["a"], "warnings": ["b"], "unknowns": ["c"]})
        self.assertEqual(outcome, "fail")
        self.assertEqual(found, {"fail": ["failures: a"], "warn": ["warnings: b"], "unknown": ["unknowns: c"]})

    def test_coverage(self):
        self.assertEqual(self.outcome({"status": "PASS", "complete": False}), "unknown")
        self.assertEqual(self.outcome({"status": "PASS", "truncated": True}), "unknown")

    def test_no_verdict_is_not_a_pass(self):
        for data in ({}, {"samples": 4}, [], None, 3, "looks fine to me", ""):
            self.assertEqual(self.outcome(data), "unknown", repr(data))

    def test_text(self):
        self.assertEqual(self.outcome("PASS: all cells"), "pass")
        self.assertEqual(self.outcome("FAIL: 3 cells"), "fail")
        self.assertEqual(self.outcome("PASS in part. INCOMPLETE: 4 cells unread"), "unknown")

    def test_geometry_counts(self):
        empty = {"count": 0, "examples": []}
        data = dict(mirror_differences=empty, isolated_in_box=empty, possible_single_gaps=empty)
        self.assertEqual(self.outcome(data, "check_geometry"), "pass")
        data["mirror_differences"] = {"count": 2, "examples": [[[0, 0, 0], [2, 0, 0]]]}
        self.assertEqual(self.outcome(data, "check_geometry"), "warn")
        self.assertEqual(self.outcome({"mirror_differences": empty}, "check_geometry"), "unknown")


class ParallelToolShapes(unittest.TestCase):
    """Result shapes the parallel modules return."""
    empty = {"count": 0, "examples": []}
    some = {"count": 2, "examples": [{"pos": [1, 1, 1]}]}

    def classify(self, check, **data):
        return ac.classify(check, data)

    def test_room_tools(self):
        def report(status, **blocks):
            rows = {k: self.empty for k in ("hard_failures", "advisories", "unverified")}
            return self.classify("check_functionality", status=status, **{**rows, **blocks})[0]
        self.assertEqual(report("PASS"), "pass")
        self.assertEqual(report("FAIL", hard_failures=self.some), "fail")
        self.assertEqual(report("WARN", advisories=self.some), "warn")
        self.assertEqual(report("INCOMPLETE", unverified=self.some), "unknown")

    def test_watertight(self):
        check = "check_watertight"
        self.assertEqual(self.classify(check, verdict="TIGHT", leak_faces=self.empty, inconclusive_because=[])[0], "pass")
        self.assertEqual(self.classify(check, verdict="LEAKS", leak_faces=self.some)[0], "fail")
        outcome, found = self.classify(check, verdict="INCONCLUSIVE", inconclusive_because=["no_fluid_body"])
        self.assertEqual((outcome, found["unknown"]), ("unknown", ["inconclusive_because: no_fluid_body"]))

    def test_farm_sub_checks(self):
        outcome, found = self.classify("check_farm_conditions", status="FAIL", checks=[
            dict(check="beds", status="fail", detail="1 of 3 beds"), dict(check="golems", status="pass", detail=""),
            dict(check="sleep", status="unknown", detail="no permission")])
        self.assertEqual(outcome, "fail")
        self.assertEqual(found["fail"], ["beds: 1 of 3 beds"])
        self.assertEqual(found["unknown"], ["sleep: no permission"])

    def test_verify_sections(self):
        outcome, found = self.classify("verify_complete", status="FAIL", incomplete=[], sections={
            "blocks": {"status": "FAIL"}, "block_data": {"status": "NOT_REQUESTED"}, "entities": {"status": "INCOMPLETE"}})
        self.assertEqual(outcome, "fail")
        self.assertEqual(found["fail"], ["blocks: FAIL"])
        self.assertEqual(found["unknown"], ["entities: INCOMPLETE"])

    def test_display_geometry(self):
        check = "check_display_geometry"
        data = dict(displays=3, penetrations=self.empty, z_fighting=self.empty, visibility_risks=self.empty, gaps=self.some)
        self.assertEqual(self.classify(check, **data)[0], "pass")
        self.assertEqual(self.classify(check, **{**data, "z_fighting": self.some})[0], "warn")
        self.assertEqual(self.classify(check, **data, incomplete="only 500/900 displays analysed")[0], "unknown")

    def test_visual_contact(self):
        check = "check_visual_contact"
        data = lambda **statuses: dict(statuses=statuses, display_z_fighting=self.empty)
        self.assertEqual(self.classify(check, **data(touching=4, touching_display=1))[0], "pass")
        self.assertEqual(self.classify(check, **data(touching=4, floating=1))[0], "warn")
        self.assertEqual(self.classify(check, **data(unknown=1))[0], "unknown")

    def test_state_aware_geometry(self):
        data = dict(mirror_differences=self.empty, isolated_in_box=self.empty, possible_single_gaps=self.empty,
                    state_mirror_differences=self.some, center_plane_asymmetries=self.empty,
                    display_mirror=dict(unmatched=self.empty, unknown=self.empty))
        self.assertEqual(self.classify("check_geometry", **data)[0], "warn")
        data["display_mirror"]["unknown"] = self.some
        self.assertEqual(self.classify("check_geometry", **data)[0], "unknown")


class Merging(Base):
    def test_fail_warn_unknown_are_separate(self):
        self.add("check_watertight", {"status": "FAIL", "failures": ["leak at 1 1 1"]})
        self.add("analyze_furniture", {"status": "WARN", "warnings": ["repeated chairs"]})
        self.add("check_sightlines", {"status": "INCOMPLETE"})
        self.add("check_functionality", {"status": "PASS"})
        r = self.deep("check_watertight", "analyze_furniture", "check_sightlines", "check_functionality")
        self.assertEqual(r["deep"]["outcomes"], {"pass": ["check_functionality"], "warn": ["analyze_furniture"],
                         "fail": ["check_watertight"], "unknown": ["check_sightlines"]})
        self.assertIn("check:check_watertight", r["failed"])
        self.assertIn("check:analyze_furniture", r["warnings"])
        self.assertIn("check:check_sightlines: status: INCOMPLETE", r["unverified"])
        self.assertEqual(r["status"], "FAIL")

    def test_precedence(self):
        def status(*outcomes):
            results = {str(i): dict(outcome=o, fails=[], warnings=["w"] if o == "warn" else [],
                                    unknowns=["u"] if o == "unknown" else []) for i, o in enumerate(outcomes)}
            out = dict(failed=[], warnings=[], unverified=[])
            return ac.merge(out, results, {"status": "stable"}, {})["status"]
        self.assertEqual(status("pass"), "PASS")
        self.assertEqual(status("pass", "warn"), "WARN")
        self.assertEqual(status("warn", "unknown"), "INCOMPLETE")
        self.assertEqual(status("unknown", "fail"), "FAIL")

    def test_one_broken_check_does_not_stop_the_rest(self):
        def boom(_):
            raise RuntimeError("kaboom")
        self.add("check_watertight", run=boom)
        self.add("check_functionality", {"status": "PASS"})
        r = self.deep("check_watertight", "check_functionality")
        self.assertIn("kaboom", r["deep"]["checks"]["check_watertight"]["unknowns"][0])
        self.assertEqual(r["deep"]["outcomes"]["pass"], ["check_functionality"])

    def test_mcp_error_content(self):
        def handler(args):
            return {"content": [{"type": "text", "text": "no permission"}], "isError": True}
        server.TOOLS.append(dict(name="check_watertight", inputSchema=schema(), handler=handler))
        tool = server.TOOL_MAP["audit_build"]
        r = json.loads(tool["handler"]({**BOX, "checks": ["check_watertight"]}))
        self.assertIn("no permission", r["deep"]["checks"]["check_watertight"]["unknowns"][0])

    def test_budget(self):
        self.add("check_watertight", {"status": "PASS"})
        self.add("check_functionality", {"status": "PASS"})
        ticks = iter([0, 0, 0, 5, 20])
        plan = (["check_watertight", "check_functionality"], {}, 10)
        results = ac.run(server, plan, dict(BOX), clock=lambda: next(ticks))
        self.assertEqual(results["check_watertight"]["outcome"], "pass")
        self.assertIn("budget_exceeded", results["check_functionality"]["unknowns"][0])
        self.assertEqual([c[0] for c in self.calls], ["check_watertight"])


class ReadOnly(Base):
    def attempt(self, name, args, swallow=False):
        def run(_):
            try:
                server.mod_tool(name, args)
            except server.ModError:
                if not swallow:
                    raise
            return {"status": "PASS"}
        self.add("check_functionality", run=run)
        return self.deep("check_functionality")["deep"]["checks"]["check_functionality"]

    def test_mutating_calls_never_reach_the_mod(self):
        for name, args in [("fill", {}), ("place_blocks", {}), ("run_command", {}), ("undo", {}),
                           ("write_block_data", {}), ("move_region", {}), ("build_display", {}),
                           ("place_blueprint", {}), ("place_blueprint", {"dry_run": False}),
                           ("test_interaction", {"execute": True}), ("protect_area", {"action": "clear"}),
                           ("test_traversal", {}), ("some_future_tool", {})]:
            with self.subTest(name=name, args=args):
                server.TOOLS[:] = [t for t in server.TOOLS if t["name"] != "check_functionality"]
                self.rpc.clear()
                entry = self.attempt(name, args)
                self.assertNotIn(name, self.rpc)
                self.assertEqual(entry["outcome"], "unknown")
                self.assertIn(f"refused_non_read_only_calls: ['{name}']", entry["unknowns"][-1])

    def test_tool_cannot_hide_a_refused_call(self):
        entry = self.attempt("fill", {}, swallow=True)
        self.assertEqual(entry["outcome"], "unknown")
        self.assertNotIn("fill", self.rpc)

    def test_dry_run_is_allowed(self):
        entry = self.attempt("place_blueprint", {"dry_run": True})
        self.assertIn("place_blueprint", self.rpc)
        self.assertEqual(entry["outcome"], "pass")

    def test_connection_is_restored(self):
        before = server.http_rpc
        self.attempt("fill", {})
        self.assertIs(server.http_rpc, before)

    def test_no_recursion(self):
        def run(_):
            return server.TOOL_MAP["audit_build"]["handler"]({**BOX, "checks": ["check_functionality"]})
        self.add("check_functionality", run=run)
        r = self.deep("check_functionality")
        self.assertEqual(len(self.calls), 1)
        self.assertIn("cannot run from inside", r["deep"]["checks"]["check_functionality"]["unknowns"][0])
        self.assertNotIn("deep", self.audit())


class Consistency(Base):
    def change(self, **values):
        def run(_):
            for key, value in values.items():
                setattr(self, key, value)
            return {"status": "PASS"}
        self.add("check_functionality", run=run)
        return self.deep("check_functionality")

    def test_stable(self):
        r = self.change()
        self.assertEqual(r["deep"]["world_consistency"]["status"], "stable")
        self.assertFalse(any(x.startswith("world_consistency") for x in r["unverified"]))

    def test_blocks_changed(self):
        r = self.change(state=STONE)
        state = r["deep"]["world_consistency"]
        self.assertEqual(state["status"], "changed")
        self.assertEqual(state["blocks"]["count"], 27)
        self.assertIn("world_consistency: changed", r["unverified"])

    def test_entities_changed(self):
        r = self.change(entities=[{"uuid": "new", "type": "minecraft:pig"}])
        self.assertEqual(r["deep"]["world_consistency"]["entities_appeared"], 1)

    def test_world_changed(self):
        r = self.change(world="b")
        self.assertEqual(r["deep"]["world_consistency"]["status"], "world_changed")

    def test_unreadable(self):
        calls = []
        original = planning.Planning.region

        def region(inner, args, terrain=False):
            calls.append(1)
            if len(calls) > 1:
                raise ValueError("INCOMPLETE: chunk unloaded")
            return original(inner, args, terrain)
        self.patch(planning.Planning, "region", region)
        self.add("check_functionality", {"status": "PASS"})
        r = self.deep("check_functionality")
        self.assertEqual(r["deep"]["world_consistency"]["status"], "unreadable")
        self.assertIn("world_consistency: unreadable", r["unverified"])

    def test_check_read_another_world(self):
        self.add("check_functionality", {"status": "PASS", "world": ["elsewhere", "overworld"]})
        r = self.deep("check_functionality")
        self.assertEqual(r["deep"]["outcomes"]["unknown"], ["check_functionality"])
        self.assertIn("different_world", r["deep"]["checks"]["check_functionality"]["unknowns"][0])


class Virtual(Base):
    def scene(self, *checks, **args):
        owner = planning.Planning()
        owner.s = server
        owner.init_plans()
        grid = {(x, y, z): AIR for x in range(3) for y in range(3) for z in range(3)}
        owner.scenes["sim"] = dict(grid=grid, entities=[], plan=dict(protected=[], supports=[], skipped_filter=0,
                                   overwrites={"count": 0}, walk=None))
        return owner.audit_build({"scene_id": "sim", "checks": list(checks), **args})

    def test_live_only_tool_is_not_called(self):
        self.add("check_watertight", {"status": "PASS"})
        r = self.scene("check_watertight")
        self.assertEqual(self.calls, [])
        self.assertIn("live_only", r["deep"]["checks"]["check_watertight"]["unknowns"][0])
        self.assertEqual(r["deep"]["world_consistency"]["status"], "virtual")
        self.assertEqual(self.rpc, [])

    def test_scene_aware_tool_gets_the_scene(self):
        self.add("analyze_room_layout", {"status": "PASS"}, props={"scene_id": {"type": "string"}, "from": server.XYZ})
        r = self.scene("analyze_room_layout")
        self.assertEqual(self.calls, [("analyze_room_layout", {"scene_id": "sim"})])
        self.assertEqual(r["deep"]["outcomes"]["pass"], ["analyze_room_layout"])

    def test_no_sub_box(self):
        with self.assertRaises(ValueError):
            self.scene("check_watertight", check_options={"check_watertight": dict(BOX)})


class Bounds(Base):
    def test_one_large_result(self):
        self.add("check_functionality", {"status": "WARN", "warnings": ["w" * 5000] * 500,
                                         "rows": [{"text": "x" * 5000} for _ in range(500)]})
        r = self.deep("check_functionality")
        entry = r["deep"]["checks"]["check_functionality"]
        self.assertLess(len(json.dumps(entry)), 8000)
        self.assertLessEqual(len(entry["warnings"]), ac.MAX_FINDINGS + 1)

    def test_total_budget_across_checks(self):
        big = {"status": "PASS", "data": {str(i): "y" * 290 for i in range(12)}}
        for name in ac.CHECKS:
            if name not in ("server_telemetry", "verify_complete"):
                self.add(name, big)
        self.add("server_telemetry", big, props={})
        self.add("verify_complete", big, props={"blueprint": {"type": "object"}})
        r = self.deep("all", check_options={"verify_complete": {"blueprint": {"palette": {}}}})
        used = sum(len(ac.compact_json(e["result"])) for e in r["deep"]["checks"].values())
        self.assertLess(used, ac.MAX_TOTAL_RESULT_CHARS + 2000)
        self.assertEqual(len(r["deep"]["outcomes"]["pass"]), len(ac.CHECKS))

    def test_non_finite_numbers(self):
        self.add("check_functionality", {"status": "PASS", "distance": float("inf")})
        r = self.deep("check_functionality")
        self.assertEqual(r["deep"]["checks"]["check_functionality"]["result"]["distance"], "inf")


class RealGeometry(Base):
    def test_registered_handler_end_to_end(self):
        server.TOOLS.append(self.real["check_geometry"])
        r = self.deep("check_geometry", check_options={"check_geometry": {"axis": "z"}})
        entry = r["deep"]["checks"]["check_geometry"]
        self.assertEqual(entry["tool"], "check_geometry")
        self.assertNotIn("error", " ".join(entry["unknowns"]))
        self.assertIn("mirror_differences", entry["result"])
        self.assertFalse(set(self.rpc) - ac.READ_ONLY_MOD_TOOLS)


if __name__ == "__main__":
    unittest.main()
