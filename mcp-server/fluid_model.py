"""Offline model of Java Edition fluid flow on a bounded grid of block states. No I/O.

A grid maps world positions to block state strings. None, or a position missing from the grid, is unknown space
and is never treated as air.
"""
from __future__ import annotations

import heapq
import time
from collections import Counter
from typing import NamedTuple

from design import AIR_IDS, DIRS, OPPOSITE, parse_state

H = ("north", "south", "west", "east")
ALL = tuple(DIRS)
FLUID_FACES = (*H, "down")


def add(p, d):
    v = DIRS[d]
    return p[0] + v[0], p[1] + v[1], p[2] + v[2]


def short(state) -> str:
    return parse_state(state or "")[0].split(":", 1)[-1]


def sample(values, limit=20):
    return {"count": len(values), "examples": list(values[:limit])}


class Fluid(NamedTuple):
    kind: str
    amount: int
    falling: bool
    source: bool

    @property
    def level(self) -> int:
        """The `level` block state property: 0 source, 1..7 flowing, 8 falling."""
        return 0 if self.source else 8 if self.falling else 8 - self.amount


WATER = Fluid("water", 8, False, True)
LAVA = Fluid("lava", 8, False, True)
SOURCES = {"water": WATER, "lava": LAVA}


class Cell(NamedTuple):
    kind: str                    # air, wash, solid, loggable, wet, fluid, uncertain
    name: str
    closed: frozenset = frozenset()   # faces a waterlogged block seals with its own shape
    fluid: Fluid | None = None


AIR = Cell("air", "air")
NONE = frozenset()
EVERY = frozenset(ALL)

ALWAYS_WET = {"kelp", "kelp_plant", "seagrass", "tall_seagrass", "bubble_column"}

WASH_NAMES = {
    "short_grass", "grass", "fern", "large_fern", "tall_grass", "dead_bush", "bush", "firefly_bush",
    "short_dry_grass", "tall_dry_grass", "leaf_litter", "dandelion", "poppy", "blue_orchid", "allium",
    "azure_bluet", "oxeye_daisy", "cornflower", "lily_of_the_valley", "wither_rose", "torchflower",
    "sunflower", "lilac", "rose_bush", "peony", "pink_petals", "wildflowers", "open_eyeblossom",
    "closed_eyeblossom", "cactus_flower", "brown_mushroom", "red_mushroom", "wheat", "carrots", "potatoes",
    "beetroots", "melon_stem", "pumpkin_stem", "attached_melon_stem", "attached_pumpkin_stem", "nether_wart",
    "torchflower_crop", "pitcher_crop", "sweet_berry_bush", "redstone_wire", "repeater", "comparator", "lever",
    "tripwire", "tripwire_hook", "fire", "soul_fire", "snow", "vine", "crimson_roots", "warped_roots",
    "nether_sprouts", "crimson_fungus", "warped_fungus", "weeping_vines", "weeping_vines_plant",
    "twisting_vines", "twisting_vines_plant", "cave_vines", "cave_vines_plant", "spore_blossom",
}
WASH_SUFFIXES = ("torch", "_button", "_sapling", "_tulip")

# Java's rule here is "blocksMotion", which is not visible in a block state. These are not guessed.
UNCERTAIN_NAMES = {"end_rod", "cobweb", "flower_pot", "cake", "frogspawn", "lily_pad", "resin_clump"}
UNCERTAIN_SUFFIXES = ("_carpet", "_head", "_skull")

NEVER_PASS_SUFFIXES = ("_door", "_fence_gate", "_pressure_plate")
NEVER_PASS_NAMES = {"sugar_cane", "nether_portal", "end_portal", "end_gateway", "structure_void"}

LOGGABLE_NAMES = {
    "ladder", "iron_bars", "chain", "iron_chain", "lantern", "soul_lantern", "chest", "trapped_chest",
    "ender_chest", "campfire", "soul_campfire", "scaffolding", "conduit", "sea_pickle", "pointed_dripstone",
    "lightning_rod", "light", "barrier", "glow_lichen", "sculk_vein", "sculk_sensor",
    "calibrated_sculk_sensor", "sculk_shrieker", "big_dripleaf", "big_dripleaf_stem", "small_dripleaf",
    "hanging_roots", "mangrove_roots", "mangrove_propagule", "amethyst_cluster", "heavy_core", "decorated_pot",
    "rail", "powered_rail", "detector_rail", "activator_rail", "candle",
}
LOGGABLE_SUFFIXES = ("_slab", "_stairs", "_fence", "_wall", "_pane", "_trapdoor", "_sign", "_leaves", "_lantern",
                     "_chain", "_bars", "_candle", "_amethyst_bud", "_coral", "_coral_fan", "_coral_wall_fan",
                     "_grate", "_shelf", "lightning_rod", "copper_chest", "_golem_statue")
FULL_CUBE_LANTERNS = {"sea_lantern", "jack_o_lantern"}

DYNAMIC_NAMES = {"piston", "sticky_piston", "dispenser", "dropper", "sponge", "wet_sponge", "ice", "frosted_ice",
                 "observer", "tnt", "moving_piston"}


def _closed_faces(name: str, props: dict) -> frozenset:
    if name.endswith("_slab"):
        return frozenset({"up" if props.get("type") == "top" else "down"})
    if name.endswith("_stairs"):
        faces = {"up" if props.get("half") == "top" else "down"}
        if props.get("shape", "straight") == "straight" and props.get("facing") in H:
            faces.add(props["facing"])
        return frozenset(faces)
    if name.endswith("_trapdoor"):
        if props.get("open") == "true":
            facing = props.get("facing", "north")
            return frozenset({OPPOSITE[facing]}) if facing in H else NONE
        return frozenset({"up" if props.get("half") == "top" else "down"})
    if name.endswith(("_leaves", "_grate")) or name in ("barrier", "mangrove_roots"):
        return EVERY
    return NONE


def classify(state: str) -> Cell:
    ident, props = parse_state(state)
    if ":" not in ident:
        ident = "minecraft:" + ident
    namespace, name = ident.split(":", 1)
    if ident in AIR_IDS:
        return AIR
    if namespace != "minecraft":
        return Cell("uncertain", ident)
    if name in ("water", "lava"):
        try:
            level = int(props.get("level", 0))
        except ValueError:
            level = 0
        if level <= 0:
            fluid = SOURCES[name]
        elif level >= 8:
            fluid = Fluid(name, 8, True, False)
        else:
            fluid = Fluid(name, 8 - level, False, False)
        return Cell("fluid", name, fluid=fluid)
    if name in ALWAYS_WET:
        return Cell("wet", name)
    if props.get("waterlogged") == "true":
        return Cell("wet", name, _closed_faces(name, props))
    if name.endswith("_slab") and props.get("type") == "double":
        return Cell("solid", name)
    if props.get("waterlogged") == "false":
        return Cell("loggable", name)
    if name in NEVER_PASS_NAMES or name.endswith(NEVER_PASS_SUFFIXES):
        return Cell("solid", name)
    if name in LOGGABLE_NAMES or (name.endswith(LOGGABLE_SUFFIXES) and name not in FULL_CUBE_LANTERNS):
        return Cell("loggable", name)
    if name in UNCERTAIN_NAMES or name.startswith("potted_") or name.endswith(UNCERTAIN_SUFFIXES):
        return Cell("uncertain", name)
    if name.endswith("_banner"):
        return Cell("solid", name)
    if name in WASH_NAMES or name.endswith(WASH_SUFFIXES):
        return Cell("wash", name)
    return Cell("solid", name)


def cells_of(grid: dict) -> dict:
    cache, out = {}, {}
    for p, state in grid.items():
        if state is None:
            continue
        cell = cache.get(state)
        if cell is None:
            cell = cache[state] = classify(state)
        out[p] = cell
    return out


def waypoints(path: list) -> list:
    """Drop points in the middle of straight runs."""
    if len(path) < 3:
        return [list(p) for p in path]
    def heading(a, b):
        return tuple((y > x) - (y < x) for x, y in zip(a, b))

    out = [path[0]]
    for before, here, after in zip(path, path[1:], path[2:]):
        step = heading(before, here)
        if step != heading(here, after) or sum(map(abs, step)) != 1:
            out.append(here)
    out.append(path[-1])
    return [list(p) for p in out]


def inside_box(p, box) -> bool:
    return all(box["from"][i] <= p[i] <= box["to"][i] for i in range(3))


class Rules(NamedTuple):
    delay: dict
    drop: dict
    slope: dict
    convert: dict


def rules(dimension: str, water_conversion=True, lava_conversion=False) -> Rules:
    nether = dimension == "nether"
    return Rules(delay={"water": 5, "lava": 10 if nether else 30},
                 drop={"water": 1, "lava": 1 if nether else 2},
                 slope={"water": 4, "lava": 4 if nether else 2},
                 convert={"water": water_conversion, "lava": lava_conversion})


class Simulation:
    """One run of scheduled fluid ticks. `permissive` decides whether uncertain blocks let fluid in."""

    def __init__(self, grid: dict, rule: Rules, protected=(), permissive=False):
        self.cell = cells_of(grid)
        self.fluids = {p: c.fluid for p, c in self.cell.items() if c.kind == "fluid"}
        self.initial = dict(self.fluids)
        self.rule = rule
        self.protected = list(protected)
        self.permissive = permissive
        self.pending = {}
        self.heap = []
        self.seq = 0
        self.parent = {}
        self.came = {}
        self.arrival = {}
        self.leaks = {}
        self.hits = {}
        self.washed = {}
        self.waterlogged = {}
        self.formed = {}
        self.uncertain_seen = {}
        self.pinned_used = set()
        self.last_change = 0
        self.events = 0
        self.status = "settled"
        # A flowing cell at the edge of the box may be fed from outside it, so it must not be decayed away.
        self.pinned = {p for p, f in self.fluids.items() if not f.source
                       and any(add(p, d) not in self.cell for d in (*H, "up"))}

    # -- queries ---------------------------------------------------------------
    def fluid_at(self, p):
        f = self.fluids.get(p)
        if f is not None:
            return f
        c = self.cell.get(p)
        return WATER if c is not None and c.kind == "wet" else None

    def closed(self, p):
        c = self.cell.get(p)
        return c.closed if c is not None and c.kind == "wet" else NONE

    def passable(self, p, q, d):
        return d not in self.closed(p) and OPPOSITE[d] not in self.closed(q)

    def can_hold(self, q, kind, source=False):
        c = self.cell[q]
        if c.kind in ("air", "wash", "fluid"):
            return True
        if c.kind == "uncertain":
            self.uncertain_seen[q] = c.name
            return self.permissive
        if c.kind == "loggable":
            return kind == "water" and source
        return False

    def accepts(self, q, kind, source, d):
        f = self.fluids.get(q)
        if f is not None:
            if f.kind == kind:
                return False
            return d == "down" if f.kind == "water" else f.amount >= 4
        return self.can_hold(q, kind, source)

    def is_hole(self, p, kind):
        q = add(p, "down")
        if q not in self.cell or not self.passable(p, q, "down"):
            return False
        f = self.fluid_at(q)
        if f is not None and f.kind == kind:
            return True
        return self.can_hold(q, kind)

    def new_liquid(self, p, kind):
        most = sources = 0
        for d in H:
            q = add(p, d)
            f = self.fluid_at(q)
            if f is not None and f.kind == kind and self.passable(p, q, d):
                sources += f.source
                most = max(most, f.amount)
        if sources >= 2 and self.rule.convert[kind]:
            below = add(p, "down")
            c = self.cell.get(below)
            f = self.fluid_at(below)
            if (c is not None and c.kind in ("solid", "loggable")) or (f is not None and f.kind == kind and f.source):
                return SOURCES[kind]
        above = add(p, "up")
        f = self.fluid_at(above)
        if f is not None and f.kind == kind and self.passable(p, above, "up"):
            return Fluid(kind, 8, True, False)
        amount = most - self.rule.drop[kind]
        return Fluid(kind, amount, False, False) if amount > 0 else None

    # -- mutation --------------------------------------------------------------
    def schedule(self, p, now):
        f = self.fluid_at(p)
        if f is None or p in self.pending:
            return
        due = now + self.rule.delay[f.kind]
        self.pending[p] = due
        self.seq += 1
        heapq.heappush(self.heap, (due, self.seq, p))

    def solidify(self, p, name, now):
        self.fluids.pop(p, None)
        self.cell[p] = Cell("solid", name)
        self.formed[p] = (name, now)
        self.last_change = now

    def react(self, p, now):
        """Lava touching water on a side or from above hardens at once."""
        f = self.fluids.get(p)
        if f is None or f.kind != "lava":
            return False
        for d in (*H, "up"):
            other = self.fluid_at(add(p, d))
            if other is not None and other.kind == "water":
                self.solidify(p, "obsidian" if f.source else "cobblestone", now)
                return True
        return False

    def notify(self, p, now):
        todo = [p]
        while todo:
            c = todo.pop()
            for q in (c, *(add(c, d) for d in ALL)):
                if q in self.cell and self.react(q, now):
                    todo.append(q)
            self.schedule(c, now)
            for d in ALL:
                self.schedule(add(c, d), now)

    def path_to(self, p):
        out = [p]
        while self.parent.get(out[-1]) is not None:
            out.append(self.parent[out[-1]])
        return waypoints(out[::-1])

    def put(self, q, f, origin, d, now):
        old = self.fluids.get(q)
        c = self.cell[q]
        if f.kind == "lava" and old is not None and old.kind == "water" and d == "down":
            self.solidify(q, "stone", now)
            self.notify(q, now)
            return
        if c.kind == "loggable":
            self.cell[q] = Cell("wet", c.name)
            self.waterlogged[q] = (c.name, now)
        else:
            if c.kind in ("wash", "uncertain"):
                self.washed.setdefault(q, (c.name, now))
            self.cell[q] = AIR
            self.fluids[q] = f
        if q not in self.arrival:
            self.arrival[q] = now
            if q not in self.initial:
                self.parent[q] = origin
                self.came[q] = d
        self.last_change = now
        for box in self.protected:
            if inside_box(q, box):
                hit = self.hits.setdefault(box["name"], {"cells": set(), "tick": now, "pos": q,
                                                         "fluid": f.kind, "path": self.path_to(q)})
                hit["cells"].add(q)
        self.notify(q, now)

    def leak(self, p, q, d, f, now):
        if (p, q) not in self.leaks:
            self.leaks[p, q] = {"fluid": f.kind, "direction": d, "from": list(p), "outside": list(q),
                                "tick": now, "path": waypoints(self.path_to(p) + [q]),
                                "protected": [b["name"] for b in self.protected if inside_box(q, b)]}

    # -- flow ------------------------------------------------------------------
    def slope(self, p, kind, depth, came_from):
        best = 1000
        for d in H:
            if d == came_from:
                continue
            q = add(p, d)
            if q not in self.cell or not self.passable(p, q, d):
                continue
            f = self.fluids.get(q)
            if (f is not None and f.kind == kind and f.source) or not self.can_hold(q, kind):
                continue
            if self.is_hole(q, kind):
                return depth
            if depth < self.rule.slope[kind]:
                best = min(best, self.slope(q, kind, depth + 1, OPPOSITE[d]))
        return best

    def sideways(self, p, f, now):
        if (7 if f.falling else f.amount - self.rule.drop[f.kind]) <= 0:
            return
        best, chosen = 1000, []
        for d in H:
            q = add(p, d)
            if not self.passable(p, q, d):
                continue
            if q not in self.cell:
                distance, ok = 1000, True
            else:
                other = self.fluids.get(q)
                if other is not None and other.kind == f.kind and other.source:
                    continue
                new = self.new_liquid(q, f.kind)
                source = new is not None and new.source
                if not self.can_hold(q, f.kind, source):
                    continue
                distance = 0 if self.is_hole(q, f.kind) else self.slope(q, f.kind, 1, OPPOSITE[d])
                ok = new is not None and self.accepts(q, f.kind, source, d)
            if distance < best:
                chosen = []
            if distance <= best:
                if ok:
                    chosen.append(d)
                best = distance
        for d in chosen:
            q = add(p, d)
            if q not in self.cell:
                self.leak(p, q, d, f, now)
                continue
            new = self.new_liquid(q, f.kind)
            if new is not None and self.accepts(q, f.kind, new.source, d):
                self.put(q, new, p, d, now)

    def spread(self, p, f, now):
        below = add(p, "down")
        open_down = "down" not in self.closed(p)
        if below not in self.cell:
            if open_down:
                self.leak(p, below, "down", f, now)
            if f.source or not open_down:
                self.sideways(p, f, now)
            return
        new = self.new_liquid(below, f.kind)
        source = new is not None and new.source
        if self.passable(p, below, "down") and self.accepts(below, f.kind, source, "down"):
            self.put(below, new or Fluid(f.kind, 8, True, False), p, "down", now)
            neighbours = (self.fluid_at(add(p, d)) for d in H)
            if sum(1 for n in neighbours if n is not None and n.kind == f.kind and n.source) >= 3:
                self.sideways(p, f, now)
        elif f.source or not self.is_hole(p, f.kind):
            self.sideways(p, f, now)

    def tick(self, p, now):
        f = self.fluids.get(p)
        if f is None:
            if self.fluid_at(p) is not None:
                self.spread(p, WATER, now)
            return
        if not f.source:
            new = self.new_liquid(p, f.kind)
            if p in self.pinned and (new is None or new.amount < f.amount):
                self.pinned_used.add(p)
            elif new is None:
                del self.fluids[p]
                self.last_change = now
                self.notify(p, now)
                return
            elif new != f:
                self.fluids[p] = f = new
                self.last_change = now
                self.notify(p, now)
                if p not in self.fluids:
                    return
        self.spread(p, f, now)

    def place_source(self, p, kind):
        c = self.cell.get(p)
        if c is None:
            raise ValueError(f"Source {list(p)} is outside the box or unreadable")
        if c.kind == "solid" or (c.kind == "loggable" and kind != "water") or (c.kind == "wet" and kind != "water"):
            raise ValueError(f"Source {list(p)} is inside {c.name}, which cannot hold {kind}; clear it with edits")
        if c.kind == "wet":
            return
        self.put(p, SOURCES[kind], None, None, 0)

    def run(self, horizon: int, sources=(), max_events=400_000, max_seconds=15.0):
        deadline = time.monotonic() + max_seconds
        for p, kind in sources:
            self.place_source(p, kind)
        for p in list(self.fluids):
            self.react(p, 0)
        for p, c in self.cell.items():
            if c.kind in ("fluid", "wet"):
                self.schedule(p, 0)
        while self.heap:
            due, _, p = self.heap[0]
            if due > horizon:
                self.status = "horizon_reached"
                break
            if self.events >= max_events:
                self.status = "event_limit"
                break
            if self.events % 512 == 511 and time.monotonic() > deadline:
                self.status = "time_limit"
                break
            heapq.heappop(self.heap)
            self.pending.pop(p, None)
            self.events += 1
            self.tick(p, due)
        return self


def _summary(sim: Simulation, probe=()) -> dict:
    fluids = {}
    for kind in ("water", "lava"):
        here = [f for f in sim.fluids.values() if f.kind == kind]
        before = {p for p, f in sim.initial.items() if f.kind == kind}
        after = {p for p, f in sim.fluids.items() if f.kind == kind}
        if here or before:
            levels = Counter(f.level for f in here)
            fluids[kind] = {"cells": len(here), "sources": levels.get(0, 0),
                            "by_level": {str(k): levels[k] for k in sorted(levels)},
                            "added": len(after - before), "drained": len(before - after)}
    reached = sorted((t, p) for p, t in sim.arrival.items() if p in sim.came)
    front = [{"pos": list(p), "tick": t, "direction": sim.came[p]} for t, p in reached[:20]]
    out = {
        "status": sim.status, "last_change_tick": sim.last_change, "fluid": fluids,
        "first_new_cells": {"count": len(reached), "examples": front},
        "leaks": sample(sorted(sim.leaks.values(), key=lambda r: (r["tick"], r["from"], r["outside"]))),
        "protected": [{"name": name, "cells": len(h["cells"]), "first_tick": h["tick"], "first_pos": list(h["pos"]),
                       "fluid": h["fluid"], "path": h["path"]}
                      for name, h in sorted(sim.hits.items(), key=lambda kv: (kv[1]["tick"], kv[0]))],
        "destroyed": sample([{"pos": list(p), "block": n, "tick": t} for p, (n, t) in sim.washed.items()]),
        "waterlogged": sample([{"pos": list(p), "block": n, "tick": t} for p, (n, t) in sim.waterlogged.items()]),
        "hardened": sample([{"pos": list(p), "into": n, "tick": t} for p, (n, t) in sim.formed.items()]),
    }
    if probe:
        rows = []
        for p in probe:
            f = sim.fluid_at(p)
            row = {"pos": list(p)}
            if p not in sim.cell:
                row["state"] = "unknown"
            elif f is None:
                row["state"] = sim.cell[p].name
            else:
                c = sim.cell[p]
                row.update(state=f"waterlogged {c.name}" if c.kind == "wet" else f.kind, fluid=f.kind,
                           level=f.level, amount=f.amount, falling=f.falling, source=f.source)
                if p in sim.came:
                    row.update(direction=sim.came[p], tick=sim.arrival[p], path=sim.path_to(p))
            rows.append(row)
        out["probe"] = rows
    return out


def simulate(grid: dict, rule: Rules, horizon: int, sources=(), protected=(), probe=(),
             max_events=400_000, max_seconds=15.0) -> dict:
    """Run the model; when uncertain blocks were met, run it again with them open and report the difference."""
    base = Simulation(grid, rule, protected).run(horizon, sources, max_events, max_seconds)
    out = _summary(base, probe)
    notes = []
    seen = dict(base.uncertain_seen)
    if seen:
        wide = Simulation(grid, rule, protected, permissive=True).run(horizon, sources, max_events, max_seconds)
        seen.update(wide.uncertain_seen)
        known = {row["name"] for row in out["protected"]}
        extra = _summary(wide)
        out["if_uncertain_blocks_pass"] = {
            "status": wide.status,
            "additional_leaks": sample(sorted((r for k, r in wide.leaks.items() if k not in base.leaks),
                                              key=lambda r: (r["tick"], r["from"]))),
            "additional_protected": [r for r in extra["protected"] if r["name"] not in known],
            "fluid": extra["fluid"],
        }
        notes.append({"kind": "uncertain_blocks", "count": len(seen), "blocks": dict(Counter(seen.values())),
                      "examples": [list(p) for p in list(seen)[:12]],
                      "effect": "Treated as blocking in the main result and as open in if_uncertain_blocks_pass."})
    if base.leaks:
        notes.append({"kind": "box_edge", "count": len(base.leaks),
                      "effect": "Fluid reached unknown space. Nothing beyond it was simulated; enlarge the box."})
    if base.pinned_used:
        notes.append({"kind": "boundary_fed", "count": len(base.pinned_used),
                      "examples": [list(p) for p in sorted(base.pinned_used)[:12]],
                      "effect": "Flowing cells at the box edge were kept, assuming a source outside feeds them."})
    dynamic = Counter(c.name for c in base.cell.values() if c.name in DYNAMIC_NAMES)
    if dynamic:
        notes.append({"kind": "dynamic_blocks", "blocks": dict(dynamic),
                      "effect": "Pistons, dispensers, sponges, ice and similar blocks are static in this model."})
    if base.status != "settled":
        notes.append({"kind": base.status, "pending_ticks": len(base.pending),
                      "effect": "Flow was still active; later leaks and protected hits are not excluded."})
    kinds = {n["kind"] for n in notes}
    out["uncertainty"] = notes
    out["confidence"] = ("low" if kinds & {"uncertain_blocks", "event_limit", "time_limit"} else
                         "medium" if kinds else "high")
    return out


def watertight(grid: dict, kind: str, fill=()) -> dict:
    """Static check of every face through which `kind` could leave its body (down and the four sides).

    fill is a list of {from, to} boxes to treat as filled with source blocks. Without it the body is the source
    blocks (and, for water, the waterlogged blocks) already in the grid.
    """
    cell = cells_of(grid)
    body, dry, inside_wash, unknown_inside, foreign = set(), [], [], [], []
    if fill:
        for box in fill:
            for x in range(box["from"][0], box["to"][0] + 1):
                for y in range(box["from"][1], box["to"][1] + 1):
                    for z in range(box["from"][2], box["to"][2] + 1):
                        p = (x, y, z)
                        c = cell.get(p)
                        if c is None:
                            unknown_inside.append(list(p))
                        elif c.kind in ("air", "wash", "uncertain"):
                            body.add(p)
                            if c.kind != "air":
                                inside_wash.append({"pos": list(p), "block": c.name})
                        elif c.kind == "fluid":
                            if c.fluid.kind == kind:
                                body.add(p)
                            else:
                                foreign.append({"pos": list(p), "fluid": c.fluid.kind})
                        elif c.kind == "wet":
                            if kind == "water":
                                body.add(p)
                            else:
                                foreign.append({"pos": list(p), "fluid": "water"})
                        elif c.kind == "loggable":
                            dry.append({"pos": list(p), "block": c.name})
    else:
        for p, c in cell.items():
            if (c.kind == "fluid" and c.fluid.kind == kind and c.fluid.source) or (c.kind == "wet" and kind == "water"):
                body.add(p)

    leaks, possible, unverifiable, reactions = [], [], [], []
    queue = list(body)
    wet_walls = []
    index = 0
    while index < len(queue):
        p = queue[index]
        index += 1
        here = cell[p]
        sealed = here.closed if here.kind == "wet" else NONE
        for d in FLUID_FACES:
            if d in sealed:
                continue
            q = add(p, d)
            if q in body:
                continue
            row = {"from": list(p), "to": list(q), "direction": d}
            c = cell.get(q)
            if c is None:
                unverifiable.append(row)
            elif c.kind == "wet":
                if OPPOSITE[d] in c.closed:
                    continue
                if kind == "water":
                    body.add(q)
                    queue.append(q)
                    wet_walls.append({"pos": list(q), "block": c.name})
                else:
                    reactions.append({**row, "with": "water"})
            elif c.kind == "fluid":
                if c.fluid.kind == kind:
                    leaks.append({**row, "reason": "already_flowing"})
                else:
                    reactions.append({**row, "with": c.fluid.kind})
            elif c.kind == "air":
                leaks.append({**row, "reason": "air"})
            elif c.kind == "wash":
                leaks.append({**row, "reason": "washable", "block": c.name})
            elif c.kind == "uncertain":
                possible.append({**row, "reason": "uncertain_block", "block": c.name})
            elif c.kind == "loggable" and kind == "water" and d != "down":
                feeding = sum(1 for side in H if add(q, side) in body)
                below = cell.get(add(q, "down"))
                if feeding >= 2 and below is not None and below.kind in ("solid", "loggable", "wet"):
                    possible.append({**row, "reason": "may_waterlog", "block": c.name})

    holes = []
    left = {tuple(r["to"]) for r in leaks}
    while left:
        group = [left.pop()]
        for p in group:
            for d in ALL:
                q = add(p, d)
                if q in left:
                    left.remove(q)
                    group.append(q)
        holes.append({"cells": len(group), "from": [min(v) for v in zip(*group)], "to": [max(v) for v in zip(*group)]})
    holes.sort(key=lambda h: (-h["cells"], h["from"]))

    surface = sum(1 for p in body if add(p, "up") not in body and
                  (cell.get(add(p, "up")) is None or cell[add(p, "up")].kind in ("air", "wash")))
    reasons = []
    if not body:
        reasons.append("no_fluid_body")
    if unknown_inside:
        reasons.append("unreadable_fill_cells")
    if unverifiable:
        reasons.append("faces_touch_unknown_space")
    if possible:
        reasons.append("possible_leaks")
    if foreign or reactions:
        reasons.append("water_lava_contact")
    verdict = "LEAKS" if leaks else "INCONCLUSIVE" if reasons else "TIGHT"
    return {
        "verdict": verdict, "fluid": kind, "body_cells": len(body), "open_surface_cells": surface,
        "leak_faces": sample(leaks), "holes": sample(holes, 12), "possible_leaks": sample(possible),
        "unverifiable_faces": sample(unverifiable), "reactions": sample(reactions + foreign),
        "dry_pockets": sample(dry), "destroyed_by_filling": sample(inside_wash),
        "waterlogged_in_contact": sample(wet_walls), "unreadable_fill_cells": sample(unknown_inside),
        "inconclusive_because": reasons,
        "scope": "Static face check, downward and sideways. The open top is not a leak. "
                 "Use simulate_fluid_spread to see where escaping fluid goes.",
    }
