"""Read-only planning and audit tools. All code paths force dry_run for the native planner."""
from collections import OrderedDict, deque
from uuid import uuid4

import aging
import audit_checks
import design
import architecture as arch
import circuit
import scene_view


def register(register_tool, api, xyz, box):
    xz = api.s.XZ
    string = {"type": "string"}
    source = {**box, "scene_id": string}
    indoor = {**source, "headroom": {"type": "integer", "minimum": 2, "maximum": 6}}
    timing = {"ticks": {"type": "integer", "minimum": 1, "maximum": 400},
              "inputs": {"type": "array", "maxItems": 512, "items": api.s._schema({
                  "pos": xyz, "power": {"type": "integer", "minimum": 0, "maximum": 15},
                  "tick": {"type": "integer", "minimum": 0}}, ["pos", "power", "tick"])}}
    region = "Use world from/to including walls, exterior, floor and roof, or a virtual scene_id."
    register_tool("analyze_structure", "Floors, envelope, walls, roof, partitions, entries, windows, beams and stairs. "+region, indoor, [])
    register_tool("analyze_rooms", "Estimate room boundaries, free area, height, door links and walk targets. "+region, indoor, [])
    register_tool("preview_scene", "Isometric PNG cutaway. Select base_y and cut_y in world coordinates to see one floor. "+region,
                  {**source, "base_y": {"type": "integer"}, "cut_y": {"type": "integer"},
                   "view": {"type": "string", "enum": ["south_east", "south_west", "north_east", "north_west"]}}, [])
    register_tool("check_interior", "Room-by-room check of clearance, seating, columns, clutter, doorways, windows and decor. "+region, indoor, [])
    register_tool("analyze_terrain", "Surface, caves, biome samples, ranked building sites, earthwork, foundation and optional road endpoints [x,z]. "+region,
                  {**source, "footprint": xz, "target_y": {"type": "integer"},
                   "road": {"type": "array", "items": xz, "minItems": 2, "maxItems": 2}}, [])
    register_tool("simulate_redstone", "Bounded circuit model. inputs change power at world coordinates, ticks are game ticks. "+region,
                  {**source, **timing}, [])
    build = next(t for t in api.s.TOOLS if t["name"] == "build")["inputSchema"]["properties"]
    plan = {k: build[k] for k in ("origin", "rotation", "auto_fix", "auto_connect", "auto_waterlog", "gap_fix",
            "stair_fix", "glazing_fix", "strict", "replace_filter", "palette", "layers", "blueprint_file", "walk") if k in build}
    plan["auto_walk"] = {"type": "boolean", "default": True}
    register_tool("simulate_build", "Dry run in a copy of the scanned world. Blueprint plus origin, optional larger from/to. "
                  "walk uses local coordinates. Returns scene_id, overwrites, gravity, fluids, light and room report.",
                  {**plan, **box, "render": {"type": "boolean"}, "headroom": indoor["headroom"]}, [])
    register_tool("audit_build", "Read-only consolidated audit. Optional start in world coordinates tests routes to detected rooms "
                  "in live mode. In virtual mode supply walk to simulate_build first. checks adds read-only deep checks, "
                  "each reported as pass, warn, fail or unknown. "+region,
                  {**indoor, **timing, "start": xyz, "blueprint_file": string, "origin": xyz, "rotation": api.s.ROT,
                   "strict_empty": {"type": "boolean"}, "seconds": {"type": "number", "minimum": 0.1, "maximum": 60},
                   **audit_checks.schema_properties()}, [])


def physical(grid):
    """One-step risks and bounded static light diffusion. Unknown space never counts as air."""
    sources, gravity, spills, frontier = [], [], [], deque()
    brightness = {}
    for p, s in grid.items():
        n = arch.name(s)
        if n in ("gravel", "sand", "red_sand", "suspicious_sand", "suspicious_gravel", "dragon_egg") or n.endswith(("_concrete_powder", "anvil")):
            q = arch.add(p, arch.DOWN)
            if q in grid and (arch.empty(grid[q]) or arch.name(grid[q]) in ("water", "lava")):
                gravity.append(p)
        if n in ("water", "lava"):
            for v in (*arch.H, arch.DOWN):
                q = arch.add(p, v)
                if q in grid and arch.empty(grid[q]):
                    spills.append([p, q])
        level = int(design.parse_state(s)[1].get("level", 15)) if n == "light" else design.light_level(s)
        if level > 0:
            sources.append(p)
            brightness[p] = level
            frontier.append(p)
    while frontier:
        p = frontier.popleft()
        value = brightness[p]-1
        if value <= 0:
            continue
        for d in arch.ALL:
            q = arch.add(p, d)
            if q in grid and value > brightness.get(q, 0) and not design.blocks_light(grid[q]):
                brightness[q] = value
                frontier.append(q)
    dark = [p for p, s in grid.items() if arch.empty(s) and arch.surface(grid.get(arch.add(p, arch.DOWN)))
            and arch.clear(grid.get(arch.add(p, arch.UP))) and not brightness.get(p)]
    return dict(gravity_risk=arch.summary(gravity), fluid_open_faces=arch.summary(spills),
                estimated_zero_block_light=arch.summary(dark), light_sources=len(sources),
                scope="Static risks and estimated block light within box. No sky, external light or fluid ticks.")


class Planning:
    def init_plans(self):
        self.scenes = OrderedDict()
        self.auditing = False

    def region(self, args, terrain=False):
        if "scene_id" in args:
            if "from" in args or "to" in args:
                raise ValueError("Choose scene_id or from/to")
            if args["scene_id"] not in self.scenes:
                raise ValueError("Unknown or expired scene_id")
            return self.scenes[args["scene_id"]]
        lo, hi, total = self.bounds(args, 131072)
        grid, entities, samples, worlds = {}, {}, {}, set()
        limit = min(32768, int(self.s.load_mod_config().get("maxScanVolume") or 32768))
        for a, b in self.s.scan_slices(lo, hi, limit):
            scan = self.call("scan_region", {"from": a, "to": b, "include_tags": False,
                                            "include_entities": not terrain, "surface_biomes": terrain})
            worlds.add((scan.get("world_id"), scan.get("dimension")))
            for x, y, z, state in self.s.scan_cells(scan):
                if state:
                    grid[x, y, z] = state
            entities.update({e["uuid"]: e for e in scan.get("entities", [])})
            for row in scan.get("surface_biomes", []):
                key = row[0], row[2]
                if key not in samples or row[1] > samples[key][1]:
                    samples[key] = row
        if len(worlds) != 1 or len(grid) != total:
            raise ValueError(f"INCOMPLETE: {len(grid)}/{total} readable cells or world changed")
        return dict(grid=grid, entities=list(entities.values()), biomes=list(samples.values()), world=worlds.pop())

    def check_interior(self, args):
        source = self.region(args)
        return arch.interior(source["grid"], source["entities"], args)

    def preview_scene(self, args):
        return scene_view.preview(self.region(args)["grid"], args)

    def analyze_rooms(self, args):
        r = self.check_interior(args)
        return {k: r[k] for k in ("rooms", "levels", "free_area_by_y", "open_or_clipped", "entrances", "scope")}

    def analyze_structure(self, args):
        source = self.region(args)
        grid = source["grid"]
        report = arch.interior(grid, source["entities"], args)
        report["structure"] = arch.structure(grid, report)
        return report

    def analyze_terrain(self, args):
        source = self.region(args, True)
        return arch.terrain(source["grid"], args, source["biomes"])

    def simulate_redstone(self, args):
        return circuit.simulate(self.region(args)["grid"], args)

    def simulate_build(self, args):
        s = self.s
        if "scene_id" in args:
            raise ValueError("Build simulation starts from a fresh world scan")
        bp = s.blueprint_from_args(args)
        origin = s.pos_arg(args, "origin", bp.get("origin"))
        rotation = args.get("rotation", "none")
        if rotation not in s.ROT["enum"]:
            raise ValueError("Invalid rotation")
        if not bp["layers"] or not all(isinstance(layer, list) and layer and
                all(isinstance(row, str) and row for row in layer) for layer in bp["layers"]):
            raise ValueError("Empty or invalid blueprint")
        grid = design.blueprint_grid(bp["palette"], bp["layers"])
        if len(grid) != s.blueprint_stats(bp)[0]:
            raise ValueError("Undefined palette character")
        if not grid or len(grid) > 20000:
            raise ValueError("Plan 1..20000 explicit cells per simulation")
        fixes = []
        if s.bool_arg(args, "auto_fix", True):
            fixed, fixes = design.auto_fix(grid, gaps=args.get("gap_fix") != "off", stairs=args.get("stair_fix") != "off")
            if fixes:
                bp = design.grid_to_blueprint(fixed, bp)
        a, b = s._blueprint_world_bounds(bp, origin, rotation)
        if ("from" in args) != ("to" in args):
            raise ValueError("Supply both from/to or neither")
        box = {"from": args.get("from", [v-1 for v in a]), "to": args.get("to", [v+1 for v in b])}
        low, high, _ = self.bounds(box, 131072)
        if any(low[i] > a[i] or high[i] < b[i] for i in range(3)):
            raise ValueError("from/to must contain the entire plan")
        s.require_new_mod("simulate_build")
        source = self.region(box, True)
        original = source["grid"]
        payload = {k: args[k] for k in ("auto_connect", "auto_waterlog", "gap_fix", "stair_fix", "glazing_fix",
                                       "replace_filter", "walk", "strict") if k in args}
        payload.update(origin=origin, rotation=rotation, palette=bp["palette"], layers=bp["layers"],
                       dry_run=True, max_listed=20000)
        plan = s.mod_tool("place_blueprint", payload, timeout=130)
        changes = plan.get("changes", [])
        if (plan.get("dry_run") is not True or plan.get("changes_truncated") or
                plan.get("skipped_unloaded_or_out_of_world") or len(changes) != plan.get("blocks_to_change", len(changes))):
            raise ValueError("INCOMPLETE: missing planned states or unloaded chunk")
        projected, overwritten, neighbors = dict(original), [], []
        for row in changes:
            p, state = tuple(row[:3]), row[3]
            if p not in original:
                raise ValueError(f"INCOMPLETE: expand from/to to include {p}")
            if len(row) > 4:
                neighbors.append(p)
            elif not arch.empty(original[p]) and original[p] != state:
                overwritten.append([p, original[p], state])
            projected[p] = state
        route_note = "explicit" if plan.get("walk") else "not requested"
        if not payload.get("walk") and args.get("auto_walk", True):
            rooms = arch.interior(projected, source["entities"], args)["rooms"]
            targets = rooms["examples"]
            if len(targets) > 1:
                inverse = {"clockwise_90": "counterclockwise_90", "counterclockwise_90": "clockwise_90"}.get(rotation, rotation)

                def local(p):
                    return list(s._rotate_offset(*(p[i]-origin[i] for i in range(3)), inverse))

                walk = {"start": local(targets[0]["target"]), "both_ways": True,
                        "targets": [dict(name="room "+str(r["id"]), pos=local(r["target"])) for r in targets[1:]],
                        "from": local(low), "to": local(high)}
                try:
                    routed = s.mod_tool("place_blueprint", dict(payload, walk=walk), timeout=130)
                except s.ModError as exc:
                    route_note = "INCOMPLETE: " + str(exc)[:250]
                else:
                    if (routed.get("dry_run") is not True or routed.get("changes_truncated") or
                            sorted(routed.get("changes", [])) != sorted(changes)):
                        raise ValueError("INCOMPLETE: dry-run plans differ during route test")
                    plan["walk"] = routed.get("walk")
                    route_note = f'Room 1 to rooms 2..{len(targets)} of {rooms["count"]}, both ways'
        meta = dict(route_scope=route_note, overwrites=arch.summary(overwritten), neighbor_updates=arch.summary(neighbors),
                    changes=len(changes), fixes=arch.summary(fixes), protected=plan.get("protected_violations", []),
                    supports=plan.get("support_issues", []), skipped_filter=plan.get("skipped_by_replace_filter", 0),
                    walk=compact_walk(plan.get("walk")))
        key = uuid4().hex
        self.scenes[key] = dict(source, grid=projected, plan=meta)
        while len(self.scenes) > 3:
            self.scenes.popitem(last=False)
        report = self.audit_build({"scene_id": key, "headroom": args.get("headroom", 2)})
        if args.get("render"):
            local = {tuple(p[i]-low[i] for i in range(3)): v for p, v in projected.items()}
            report["layers"] = design.render(local, origin=low, max_chars=12000)
        return dict(scene_id=key, world_edited=False, plan=meta, audit=report)

    def audit_build(self, args):
        if self.auditing:
            raise ValueError("audit_build cannot run from inside one of its own deep checks")
        deep = audit_checks.prepare(self.s, args)
        scene = self.region(args)
        virtual = "plan" in scene
        if virtual and any(k in args for k in ("start", "seconds", "blueprint_file")):
            raise ValueError("Live-only fields: start, seconds, blueprint_file. Supply walk during simulate_build.")
        grid = scene["grid"]
        report = arch.interior(grid, scene["entities"], args)
        plan = scene.get("plan", {})
        blocked, missing, warnings = [], [], []
        if report["critical"]:
            blocked.append("interior")
        if report["issue_counts"]:
            warnings.append("interior_findings")
        output = dict(mode="virtual" if virtual else "live", read_cells=len(grid), interior=report,
                      physics=physical(grid), lint=design.lint(grid, lighting=False, max_items=25),
                      changes_over_time=aging.findings(grid, planned=virtual))
        if output["physics"]["estimated_zero_block_light"]["count"] and virtual:
            warnings.append("estimated_dark_cells")
        if output["lint"]:
            warnings.append("structural_lint")
        if output["changes_over_time"]:
            warnings.append("changes_over_time")
        if output["physics"]["gravity_risk"]["count"] or output["physics"]["fluid_open_faces"]["count"]:
            warnings.append("physics")
        route = plan.get("walk")
        if report["rooms"]["count"] > 40:
            missing.append("remaining_room_routes")
        if not virtual and report["rooms"]["count"] and ("start" in args or report["rooms"]["count"] > 1):
            targets = [{"name": str(r["id"]), "pos": r["target"]} for r in report["rooms"]["examples"]]
            start = args["start"] if "start" in args else targets.pop(0)["pos"]
            try:
                route = compact_walk(self.call("check_walkability", {"start": start, "targets": targets,
                                      "both_ways": True, "from": args["from"], "to": args["to"]}))
            except self.s.ModError as exc:
                missing.append(str(exc)[:200])
        if route:
            output["walk"] = route
            if not route["all_reached"]:
                blocked.append("walk")
            if route["open_drops"]:
                warnings.append("drops")
        else:
            missing.append("walk")
        if virtual:
            output["plan"] = plan
            if plan["protected"]:
                blocked.append("protected")
            if plan["supports"]:
                warnings.append("supports")
            if plan["overwrites"]["count"] or plan["skipped_filter"]:
                warnings.append("existing_blocks_or_filter")
            missing.extend(["post_build_verification", "live_light", "stability"])
        else:
            a, b = arch.bounds(grid)
            if len(grid) <= 32768:
                native = self.call("check_support", {"from": a, "to": b})
                output["supports"] = native.get("support_issues", [])
                if native.get("unloaded_skipped"):
                    missing.append("support_coverage")
                if output["supports"]:
                    warnings.append("supports")
                light = self.call("check_light", {"from": a, "to": b})
                output["light"] = self.s.format_light(light)
                if light.get("dark_roofed_count"):
                    warnings.append("dark_roofed_cells")
                if not light.get("floor_cells"):
                    missing.append("no_measurable_floor")
            else:
                missing.extend(["native_support_over_limit", "live_light_over_limit"])
            if args.get("blueprint_file"):
                bp = self.s.load_blueprint(args["blueprint_file"])
                origin = self.s.pos_arg(args, "origin", bp.get("origin", a))
                start, end = self.s._blueprint_world_bounds(bp, origin, args.get("rotation", "none"))
                if any(start[i] < a[i] or end[i] > b[i] for i in range(3)):
                    raise ValueError("Blueprint must be within the audited box. Check origin and rotation.")
                verify = self.s.t_verify({"blueprint_file": args["blueprint_file"],
                    "from": origin, "rotation": args.get("rotation", "none"),
                    "strict_empty": args.get("strict_empty", False), "fix": False})
                output["verify"] = verify
                if "INCOMPLETE:" in verify:
                    missing.append("verify")
                elif "FAIL:" in verify:
                    blocked.append("verify")
            else:
                missing.append("blueprint_comparison")
            if "seconds" in args and len(grid) <= 32768:
                output["stability"] = self.check_stability(args)
                if output["stability"]["changed_samples"]:
                    warnings.append("stability")
            else:
                missing.append("stability")
        if any(circuit.kind(arch.name(s)) for s in grid.values()):
            try:
                output["redstone"] = circuit.simulate(grid, args)
                if output["redstone"]["warnings"] or output["redstone"]["possible_period_ticks"]:
                    warnings.append("redstone")
            except ValueError as exc:
                missing.append(str(exc))
        output.update(failed=blocked, warnings=warnings, unverified=missing,
                      status="FAIL" if blocked else "INCOMPLETE" if missing else "WARN" if warnings else "PASS",
                      scope="Sampled client observations. Appearance, plugin behavior and server physics require separate tests.")
        if deep:
            self.auditing = True
            try:
                results = audit_checks.run(self.s, deep, args)
            finally:
                self.auditing = False
            audit_checks.merge(output, results, audit_checks.consistency(self, args, scene), scene)
        return output


def compact_walk(walk):
    if not walk:
        return None
    return dict(all_reached=walk.get("all_reached", False), open_drops=walk.get("open_drops", [])[:12],
                routes=[{k: v for k, v in r.items() if k in ("target", "direction", "reached", "problem", "closest_reached")}
                        for r in walk.get("results", [])][:32])

