"""Read-only fluid and environmental hazard forecasts: check_watertight, simulate_fluid_spread, forecast_hazards.

Wire in like diagnostics: TOOLS.extend(fluid_tools.tools(sys.modules[__name__])) before TOOL_MAP is built.
The only mod calls made from here are scan_region and, on request, protect_area with action=list.
"""
from __future__ import annotations

import json
import math

import design
import fluid_model as fluid
import hazard_model as hazard

MAX_CELLS = 131072
MAX_HORIZON = 72000
CATEGORIES = ("gravity", "fire", "growth", "instability")


def tools(server):
    api = FluidTools(server)
    xyz = server.XYZ
    box = server._schema({"from": xyz, "to": xyz}, ["from", "to"])
    common = {
        "from": xyz, "to": xyz,
        "base": {"type": "string", "enum": ["world", "air"], "default": "world",
                 "description": "world scans from/to in the game. air starts from an empty box and needs no game."},
        "palette": {"type": "object"},
        "layers": {"type": "array", "items": {"type": "array", "items": {"type": "string"}}},
        "blueprint_file": {"type": "string"},
        "origin": xyz,
        "edits": {"type": "array", "maxItems": 4096, "description": "Hypothetical block changes, applied after the blueprint.",
                  "items": server._schema({"pos": xyz, "state": {"type": "string"}}, ["pos", "state"])},
        "protected": {"type": "array", "maxItems": 64, "description": "Boxes to report on if a forecast reaches them.",
                      "items": server._schema({"name": {"type": "string"}, "from": xyz, "to": xyz}, ["from", "to"])},
        "mod_protected": {"type": "boolean", "default": False,
                          "description": "Also use the box-shaped zones from the protect tool."},
    }
    ticks = {"type": "integer", "minimum": 1, "maximum": MAX_HORIZON, "default": 1200,
             "description": "Horizon in game ticks, 20 per second."}
    definitions = []

    def register(name, help_text, props):
        def handle(args):
            try:
                result = getattr(api, name)(args)
            except (server.ModError, server.ToolInput):
                raise
            except (ValueError, TypeError, KeyError) as exc:
                raise server.ToolInput(str(exc)) from exc
            return json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False)

        definitions.append(dict(name=name, description=help_text, handler=handle,
                                inputSchema=server._schema(props, ["from", "to"])))

    region = ("Read-only. from/to is a world box (include floor, walls and some space outside); optional blueprint "
              "(palette+layers or blueprint_file, with origin) and edits are applied on top, unrotated. ")
    register("check_watertight",
             "Will this pool, tank, moat or lava feature hold its fluid? Lists leaking faces, holes, waterlogged walls, "
             "dry pockets and water/lava contact. " + region +
             "fill lists boxes to treat as filled with sources; without fill the existing sources are checked.",
             {**common, "fluid": {"type": "string", "enum": ["water", "lava"], "default": "water"},
              "fill": {"type": "array", "minItems": 1, "maxItems": 32, "items": box}, "ticks": ticks})
    register("simulate_fluid_spread",
             "Model Java water/lava flow over scheduled ticks: levels, direction, source formation, waterlogging, "
             "obsidian/cobblestone/stone, washed blocks, paths to leaks and to protected boxes, with uncertainty. " + region +
             "sources adds hypothetical source blocks at tick 0; remove a wall with edits to test a breach.",
             {**common, "ticks": ticks,
              "sources": {"type": "array", "maxItems": 512, "items": server._schema(
                  {"pos": xyz, "fluid": {"type": "string", "enum": ["water", "lava"]}}, ["pos", "fluid"])},
              "probe": {"type": "array", "maxItems": 64, "items": xyz,
                        "description": "Positions whose final level, direction and path are returned."},
              "dimension": {"type": "string", "enum": ["auto", "overworld", "nether", "end"], "default": "auto"},
              "water_source_conversion": {"type": "boolean", "default": True},
              "lava_source_conversion": {"type": "boolean", "default": False}})
    register("forecast_hazards",
             "Environmental forecast for a box: falling-block chains, fire reach, growth envelopes and blocks that pop "
             "for lack of support, including what hypothetical edits would set off. " + region,
             {**common, "categories": {"type": "array", "minItems": 1, "items": {"type": "string", "enum": list(CATEGORIES)}},
              "ignite": {"type": "array", "maxItems": 256, "items": xyz},
              "fire_generations": {"type": "integer", "minimum": 1, "maximum": 128, "default": 32}})
    return definitions


class FluidTools:
    def __init__(self, server):
        self.s = server

    # -- arguments -------------------------------------------------------------
    def box(self, value, label):
        if not isinstance(value, dict):
            raise ValueError(f"{label} must be an object with from and to")
        a, b = self.s.pos_arg(value, "from"), self.s.pos_arg(value, "to")
        return {"from": list(map(min, a, b)), "to": list(map(max, a, b))}

    @staticmethod
    def integer(args, key, default, low, high):
        value = args.get(key, default)
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f"{key} must be an integer in {low}..{high}")
        return value

    @staticmethod
    def flag(args, key, default=False):
        value = args.get(key, default)
        if type(value) is not bool:
            raise ValueError(f"{key} must be boolean")
        return value

    def point(self, value, box, label):
        p = tuple(self.s.pos_arg({"pos": value}, "pos"))
        if not fluid.inside_box(p, box):
            raise ValueError(f"{label} {list(p)} is outside from/to")
        return p

    # -- input grid ------------------------------------------------------------
    def load(self, args):
        box = self.box(args, "region")
        lo, hi = box["from"], box["to"]
        total = math.prod(b - a + 1 for a, b in zip(lo, hi))
        if total > MAX_CELLS:
            raise ValueError(f"{total} cells, split into boxes of at most {MAX_CELLS}")
        base = args.get("base", "world")
        dimension = None
        if base == "air":
            original = {(x, y, z): "minecraft:air" for x in range(lo[0], hi[0] + 1)
                        for y in range(lo[1], hi[1] + 1) for z in range(lo[2], hi[2] + 1)}
        elif base == "world":
            original, dimension = self.scan(lo, hi)
        else:
            raise ValueError("base must be world or air")

        grid = dict(original)
        edited = set()
        if any(k in args for k in ("palette", "layers", "blueprint_file")):
            bp = self.s.blueprint_from_args(args)
            origin = self.s.pos_arg(args, "origin", bp.get("origin"))
            for local, state in design.blueprint_grid(bp["palette"], bp["layers"]).items():
                p = tuple(origin[i] + local[i] for i in range(3))
                if not fluid.inside_box(p, box):
                    raise ValueError(f"Blueprint cell {list(p)} is outside from/to; enlarge the box")
                grid[p] = state
                edited.add(p)
        edits = args.get("edits", [])
        if len(edits) > 4096:
            raise ValueError("At most 4096 edits")
        for row in edits:
            p = self.point(row["pos"], box, "edit")
            if not isinstance(row["state"], str) or not row["state"].strip():
                raise ValueError("edit state must be a block state string")
            grid[p] = row["state"]
            edited.add(p)

        protected, unresolved = [], []
        for i, zone in enumerate(args.get("protected", [])):
            protected.append({**self.box(zone, "protected"), "name": str(zone.get("name") or f"protected {i + 1}")})
        if self.flag(args, "mod_protected"):
            self.mod_zones(protected, unresolved)
        names = [z["name"] for z in protected]
        if len(names) != len(set(names)):
            raise ValueError("Protected box names must be unique")

        unknown = total - len(grid)
        meta = {"box": box, "base": base, "cells": total, "unreadable": unknown,
                "hypothetical_cells": len(edited)}
        if unresolved:
            meta["protected_zones_not_checked"] = unresolved
        return dict(grid=grid, original=original, edited=edited, box=box, protected=protected,
                    meta=meta, dimension=dimension)

    def scan(self, lo, hi):
        self.s.settle()
        limit = min(32768, int(self.s.load_mod_config().get("maxScanVolume") or 32768))
        grid, worlds = {}, set()
        for a, b in self.s.scan_slices(lo, hi, limit):
            scan = self.s.mod_tool("scan_region", {"from": a, "to": b, "include_tags": False,
                                                   "include_entities": False}, timeout=45)
            worlds.add((scan.get("world_id"), scan.get("dimension")))
            for x, y, z, state in self.s.scan_cells(scan):
                if state:
                    grid[x, y, z] = state
        if len(worlds) != 1:
            raise ValueError("INCOMPLETE: world or dimension changed during the scan")
        if not grid:
            raise ValueError("INCOMPLETE: no readable cells in from/to; are the chunks loaded?")
        return grid, worlds.pop()[1]

    def mod_zones(self, protected, unresolved):
        try:
            result = self.s.mod_tool("protect_area", {"action": "list"}, timeout=30)
        except self.s.ModError as exc:
            unresolved.append({"name": "*", "reason": str(exc)[:200]})
            return
        for zone in result.get("zones") or []:
            if "from" in zone and "to" in zone:
                protected.append({**self.box(zone, "zone"), "name": str(zone.get("name"))})
            else:
                unresolved.append({"name": zone.get("name"), "reason": "not box-shaped; the mod lists only its first cell",
                                   "first_cell": zone.get("first_cell")})

    @staticmethod
    def coverage(result, data):
        count = data["meta"]["unreadable"]
        if count:
            result["uncertainty"].append({"kind": "unreadable_cells", "count": count,
                                          "effect": "Unreadable cells are unknown space: flow stops there and is reported as a leak."})
            result["confidence"] = "low"

    @staticmethod
    def dimension_of(args, scanned):
        choice = args.get("dimension", "auto")
        if choice not in ("auto", "overworld", "nether", "end"):
            raise ValueError("dimension must be auto, overworld, nether or end")
        if choice != "auto":
            return choice
        text = str(scanned or "").lower()
        return "nether" if "nether" in text else "end" if "the_end" in text else "overworld"

    # -- tools -----------------------------------------------------------------
    def simulate_fluid_spread(self, args):
        horizon = self.integer(args, "ticks", 1200, 1, MAX_HORIZON)
        conversion = (self.flag(args, "water_source_conversion", True), self.flag(args, "lava_source_conversion"))
        self.dimension_of(args, None)
        data = self.load(args)
        sources = []
        for row in args.get("sources", []):
            if row.get("fluid") not in ("water", "lava"):
                raise ValueError("source fluid must be water or lava")
            sources.append((self.point(row["pos"], data["box"], "source"), row["fluid"]))
        probe = [self.point(p, data["box"], "probe") for p in args.get("probe", [])]
        dimension = self.dimension_of(args, data["dimension"])
        result = fluid.simulate(data["grid"], fluid.rules(dimension, *conversion), horizon,
                                sources, data["protected"], probe)
        self.coverage(result, data)
        return {"region": data["meta"], "dimension": dimension, "horizon_ticks": horizon, **result,
                "scope": "Offline model of Java scheduled fluid ticks inside the box. Same-tick ordering, entities, "
                         "plugins, gamerules not passed in and space outside the box are not reproduced."}

    def check_watertight(self, args):
        kind = args.get("fluid", "water")
        if kind not in ("water", "lava"):
            raise ValueError("fluid must be water or lava")
        horizon = self.integer(args, "ticks", 1200, 1, MAX_HORIZON)
        data = self.load(args)
        fill = []
        for row in args.get("fill", []):
            zone = self.box(row, "fill")
            if not all(fluid.inside_box(zone[k], data["box"]) for k in ("from", "to")):
                raise ValueError("fill boxes must lie inside from/to")
            fill.append(zone)
        result = fluid.watertight(data["grid"], kind, fill)
        if data["meta"]["unreadable"] and result["verdict"] == "TIGHT":
            result["inconclusive_because"].append("unreadable_cells_in_region")
            result["verdict"] = "INCONCLUSIVE"
        leaking = result["leak_faces"]["count"] or result["possible_leaks"]["count"]
        if data["protected"] and leaking:
            sources = []
            cells = fluid.cells_of(data["grid"])
            for zone in fill:
                for x in range(zone["from"][0], zone["to"][0] + 1):
                    for y in range(zone["from"][1], zone["to"][1] + 1):
                        for z in range(zone["from"][2], zone["to"][2] + 1):
                            c = cells.get((x, y, z))
                            if c is not None and c.kind in ("air", "wash"):
                                sources.append(((x, y, z), kind))
            run = fluid.simulate(data["grid"], fluid.rules(self.dimension_of({}, data["dimension"])), horizon,
                                 sources, data["protected"])
            result["if_it_leaks"] = {k: run[k] for k in ("status", "protected", "leaks", "confidence", "uncertainty",
                                                         "if_uncertain_blocks_pass") if k in run}
        return {"region": data["meta"], **result}

    def forecast_hazards(self, args):
        wanted = args.get("categories", list(CATEGORIES))
        if not wanted or any(c not in CATEGORIES for c in wanted):
            raise ValueError("categories must be chosen from " + ", ".join(CATEGORIES))
        generations = self.integer(args, "fire_generations", 32, 1, 128)
        data = self.load(args)
        grid, protected = data["grid"], data["protected"]
        ignite = [self.point(p, data["box"], "ignite") for p in args.get("ignite", [])]
        out = {"region": data["meta"]}
        notes, warnings = [], []
        if data["meta"]["unreadable"]:
            notes.append({"kind": "unreadable_cells", "count": data["meta"]["unreadable"],
                          "effect": "Unknown cells are not treated as air; hazards through them are missed."})

        events, settled = hazard.gravity(grid, data["edited"], data["box"]["from"][1])
        if "gravity" in wanted:
            hits = []
            for zone in protected:
                touching = [e for e in events if fluid.inside_box(e["start"], zone) or
                            ("end" in e and fluid.inside_box(e["end"], zone))]
                if touching:
                    hits.append({"name": zone["name"], "events": len(touching), "first_event": touching[0]["id"]})
            causes, outcomes = {}, {}
            for e in events:
                causes[e["cause"]] = causes.get(e["cause"], 0) + 1
                outcomes[e["outcome"]] = outcomes.get(e["outcome"], 0) + 1
            out["gravity"] = {"events": fluid.sample(events, 40), "causes": causes, "outcomes": outcomes,
                              "longest_chain": max((e["generation"] for e in events), default=0), "protected": hits}
            if events:
                warnings.append("gravity")
            if set(outcomes) & {"unknown_support", "falls_below_box", "falls_into_unknown"}:
                notes.append({"kind": "gravity_leaves_box",
                              "effect": "Some falling blocks have unknown support or landing; extend the box downward."})

        if "instability" in wanted:
            pops, distance = hazard.instability(settled)
            already = {(tuple(r["pos"]), r["block"]) for r in hazard.instability(data["original"])[0]}
            for row in pops:
                row["existing"] = (tuple(row["pos"]), row["block"]) in already
            hits = []
            for zone in protected:
                inside = [r for r in pops if fluid.inside_box(r["pos"], zone)]
                if inside:
                    hits.append({"name": zone["name"], "blocks": len(inside)})
            out["instability"] = {"pops": fluid.sample(pops, 40), "distance_based": fluid.sample(distance),
                                  "new": sum(not r["existing"] for r in pops),
                                  "longest_chain": max((r["generation"] for r in pops), default=0), "protected": hits}
            if pops or distance:
                warnings.append("instability")

        if "fire" in wanted:
            result = hazard.fire(grid, ignite, protected, generations)
            out["fire"] = result
            if result["flammable_at_risk"]["count"]:
                warnings.append("fire")
            if result["touches_unknown"]:
                notes.append({"kind": "fire_reaches_box_edge", "effect": "Fire may continue outside the box."})
            if result["truncated"]:
                notes.append({"kind": "fire_truncated", "effect": "Generation or cell limit reached; reach is incomplete."})
            if result["sources"]:
                notes.append({"kind": "fire_is_random", "effect": "Reach is an upper bound. Rain, doFireTick, burn chances "
                                                                  "and player distance are not modelled; no time estimate."})

        if "growth" in wanted:
            result = hazard.growth(grid, protected)
            out["growth"] = result
            if result["kinds"]:
                warnings.append("growth")
                notes.append({"kind": "growth_is_random", "effect": "Envelopes show where growth could go. Light, soil "
                                                                    "rules, randomTickSpeed and timing are not modelled."})
            if result["touches_unknown"]:
                notes.append({"kind": "growth_reaches_box_edge", "effect": "Some growth checks needed cells outside the box."})

        out.update(warnings=warnings, uncertainty=notes,
                   scope="Forecast from block states in the box plus hypothetical edits. Nothing was changed or ticked in the game.")
        return out
