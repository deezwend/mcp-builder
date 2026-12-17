"""Offline forecast of gravity chains, fire reach, growth envelopes and support loss. No I/O.

Grids map world positions to block state strings. A missing position is unknown and is never treated as air.
"""
from __future__ import annotations

from collections import Counter, deque
from itertools import product

import aging
from design import DIRS, OPPOSITE, parse_state
from fluid_model import H, add, classify, inside_box, sample, short, waypoints

AIR_STATE = "minecraft:air"


def _kind(state):
    return None if state is None else classify(state).kind


# --------------------------------------------------------------------------- #
# gravity
# --------------------------------------------------------------------------- #
FALLING = {"sand", "red_sand", "gravel", "suspicious_sand", "suspicious_gravel", "dragon_egg",
           "anvil", "chipped_anvil", "damaged_anvil"}
REPLACED_BY_FALLING = {"short_grass", "grass", "fern", "large_fern", "tall_grass", "dead_bush", "fire", "soul_fire",
                       "vine", "light", "short_dry_grass", "tall_dry_grass", "bush", "leaf_litter"}


def falls(name: str) -> bool:
    return name in FALLING or name.endswith("_concrete_powder")


def _passage(state) -> str:
    """How a falling block treats a cell: free (lands into it), through (passes, cannot land in it), stop."""
    cell = classify(state)
    if cell.kind in ("air", "fluid") or cell.name in REPLACED_BY_FALLING:
        return "free"
    if cell.name == "snow" and parse_state(state)[1].get("layers", "1") == "1":
        return "free"
    if cell.kind == "wash":
        return "through"
    if cell.name.endswith(("rail", "_carpet")):
        return "through"
    return "stop"


def gravity(grid: dict, edited: set, floor_y: int) -> tuple[list, dict]:
    """Settle every unsupported falling block. Returns (events, grid afterwards)."""
    g = dict(grid)
    events = []
    vacated = {}
    loose = sorted((p for p, s in g.items() if falls(short(s))), key=lambda p: (p[0], p[2], p[1]))
    for p in loose:
        state = g[p]
        name = short(state)
        below = add(p, "down")
        if below not in g:
            events.append(dict(id=len(events), block=name, start=list(p), outcome="unknown_support",
                               cause="unknown", generation=1, drop=0))
            continue
        powder = name.endswith("_concrete_powder")
        if _passage(g[below]) == "stop":
            continue
        here, outcome = p, None
        while True:
            q = add(here, "down")
            if q not in g:
                outcome = "falls_below_box" if q[1] < floor_y else "falls_into_unknown"
                break
            how = _passage(g[q])
            if how == "stop":
                support = classify(g[q])
                props = parse_state(g[q])[1]
                half = support.name.endswith("_slab") and props.get("type", "bottom") == "bottom"
                if half or _passage(g[here]) == "through" and here != p:
                    outcome = "drops_as_item"
                else:
                    outcome = "lands"
                break
            here = q
            if powder and short(g[q]) == "water":
                outcome = "hardens"
                break
        if below in vacated:
            parent = vacated[below]
            cause, generation = "chain", events[parent]["generation"] + 1
        elif below in edited:
            cause, generation, parent = "edit", 1, None
        elif p in edited:
            cause, generation, parent = "placed_unsupported", 1, None
        else:
            cause, generation, parent = "already_unsupported", 1, None
        event = dict(id=len(events), block=name, start=list(p), outcome=outcome, cause=cause,
                     generation=generation, drop=p[1] - here[1])
        if parent is not None:
            event["after"] = parent
        g[p] = AIR_STATE
        vacated[p] = event["id"]
        if outcome in ("lands", "hardens"):
            g[here] = "minecraft:" + name.replace("_powder", "") if outcome == "hardens" else state
            event["end"] = list(here)
        elif outcome == "drops_as_item":
            event["end"] = list(here)
        events.append(event)

    # Stalactites fall as a column once nothing holds their top.
    for p in sorted(g, key=lambda p: -p[1]):
        state = g[p]
        if short(state) != "pointed_dripstone" or parse_state(state)[1].get("vertical_direction") != "down":
            continue
        above = add(p, "up")
        if above not in g or _kind(g[above]) not in ("air", "fluid"):
            continue
        parent = vacated.get(above)
        cause = "chain" if parent is not None else "edit" if above in edited else "already_unsupported"
        event = dict(id=len(events), block="pointed_dripstone", start=list(p), outcome="stalactite_falls",
                     cause=cause, generation=events[parent]["generation"] + 1 if parent is not None else 1, drop=None)
        if parent is not None:
            event["after"] = parent
        g[p] = AIR_STATE
        vacated[p] = event["id"]
        events.append(event)
    return events, g


# --------------------------------------------------------------------------- #
# support loss
# --------------------------------------------------------------------------- #
NEEDS_FLOOR = {"redstone_wire", "repeater", "comparator", "snow", "cactus", "sugar_cane", "bamboo", "wheat", "carrots",
               "potatoes", "beetroots", "short_grass", "fern", "dead_bush", "dandelion", "poppy", "blue_orchid",
               "allium", "azure_bluet", "oxeye_daisy", "cornflower", "lily_of_the_valley", "torchflower",
               "brown_mushroom", "red_mushroom", "nether_wart", "torch", "soul_torch", "redstone_torch", "copper_torch",
               "rail", "powered_rail", "detector_rail", "activator_rail"}
NEEDS_FLOOR_SUFFIXES = ("_pressure_plate", "_carpet", "_sapling", "_tulip")
TALL_PLANTS = {"tall_grass", "large_fern", "sunflower", "lilac", "rose_bush", "peony", "tall_seagrass", "pitcher_plant"}


def _support_of(p, state):
    """(issue, support position, partner id or None) the block at p depends on, or None."""
    ident, props = parse_state(state)
    name = ident.split(":", 1)[-1]
    facing = props.get("facing")
    half = props.get("half")
    if name.endswith("_door") and not name.endswith("_trapdoor"):
        if half == "upper":
            return "door_half_missing", add(p, "down"), name
        return "no_floor", add(p, "down"), None
    if name in TALL_PLANTS and half in ("upper", "lower"):
        if half == "upper":
            return "plant_half_missing", add(p, "down"), name
        return "no_floor", add(p, "down"), None
    if name.endswith("_bed") and facing in H and props.get("part") in ("head", "foot"):
        other = add(p, facing if props["part"] == "foot" else OPPOSITE[facing])
        return "bed_half_missing", other, name
    wall = name.endswith(("wall_torch", "wall_sign", "_wall_banner", "wall_fan")) or name in ("ladder", "tripwire_hook")
    if wall:
        return ("no_wall", add(p, OPPOSITE[facing]), None) if facing in H else None
    if name.endswith("_button") or name == "lever":
        face = props.get("face")
        if face == "floor":
            return "no_floor", add(p, "down"), None
        if face == "ceiling":
            return "no_ceiling", add(p, "up"), None
        if face == "wall" and facing in H:
            return "no_wall", add(p, OPPOSITE[facing]), None
        return None
    if name == "lantern" or name.endswith("_lantern") and name not in ("sea_lantern", "jack_o_lantern"):
        if "hanging" not in props:
            return None
        return ("no_ceiling", add(p, "up"), None) if props["hanging"] == "true" else ("no_floor", add(p, "down"), None)
    if name.endswith("_hanging_sign") and "wall" not in name:
        return "no_ceiling", add(p, "up"), None
    if name.endswith("_wall_hanging_sign"):
        return None
    if name.endswith(("_sign", "_banner")):
        return "no_floor", add(p, "down"), None
    if name in NEEDS_FLOOR or name.endswith(NEEDS_FLOOR_SUFFIXES):
        return "no_floor", add(p, "down"), None
    return None


def instability(grid: dict, max_rounds: int = 256) -> tuple[list, list]:
    """Blocks that pop on their next update, followed through the blocks that depended on them.

    Returns (pops, distance warnings). A support only counts as missing when its cell is known to be air or fluid,
    or when a required partner half is known to be something else.
    """
    g = dict(grid)
    pops = []
    pending = set(g)
    for generation in range(1, max_rounds + 1):
        found = []
        for p in sorted(pending):
            need = _support_of(p, g[p])
            if need is None:
                continue
            issue, support, partner = need
            if support not in g:
                continue
            if partner is not None:
                if short(g[support]) == partner:
                    continue
            elif _kind(g[support]) not in ("air", "fluid"):
                continue
            found.append(dict(pos=list(p), block=short(g[p]), issue=issue, support=list(support),
                              support_state=short(g[support]), generation=generation))
        if not found:
            break
        pops.extend(found)
        pending = set()
        for row in found:
            p = tuple(row["pos"])
            g[p] = AIR_STATE
            pending.update(q for q in (add(p, d) for d in DIRS) if q in g)

    distance = []
    for p, state in grid.items():
        name, props = short(state), parse_state(state)[1]
        if name.endswith("_leaves") and props.get("persistent") == "false" and props.get("distance") == "7":
            distance.append(dict(pos=list(p), block=name, issue="leaves_will_decay"))
        elif name == "scaffolding" and props.get("distance") == "7":
            distance.append(dict(pos=list(p), block=name, issue="scaffolding_will_fall"))
    return pops, distance


# --------------------------------------------------------------------------- #
# fire
# --------------------------------------------------------------------------- #
EXTRA_FLAMMABLE = {"tnt", "lectern", "short_grass", "tall_grass", "fern", "large_fern", "dead_bush", "dandelion",
                   "poppy", "dried_kelp_block", "coal_block", "azalea", "flowering_azalea", "azalea_leaves",
                   "chiseled_bookshelf", "bee_nest", "glow_lichen", "hanging_roots"}


def flammable(state) -> bool:
    if state is None or parse_state(state)[1].get("waterlogged") == "true":
        return False
    name = short(state)
    return name in EXTRA_FLAMMABLE or aging._flammable(name)


def fire(grid: dict, ignite=(), protected=(), max_generations: int = 32, max_cells: int = 200_000) -> dict:
    """Upper bound on what fire could reach: flame cells spread 1 down, 1 sideways and 4 up and burn what they touch."""
    air = {p for p, s in grid.items() if _kind(s) == "air"}
    fuel = {p for p, s in grid.items() if flammable(s)}
    flame, risk, parent = {}, {}, {}
    queue = deque()
    origins = Counter()
    edge = False

    def fed(p):
        return any(add(p, d) in fuel for d in DIRS)

    def light_cell(p, generation, before):
        if p not in flame:
            flame[p] = generation
            parent.setdefault(p, before)
            queue.append(p)

    for p, s in grid.items():
        name = short(s)
        if name == "fire":
            origins["fire"] += 1
            light_cell(p, 0, None)
        elif name == "lava":
            found = False
            for dy, reach in ((0, 1), (1, 1), (2, 2)):
                for dx, dz in product(range(-reach, reach + 1), repeat=2):
                    q = p[0] + dx, p[1] + dy, p[2] + dz
                    if q in air and fed(q):
                        found = True
                        light_cell(q, 1, p)
                    elif q in fuel and abs(dx) <= 1 and abs(dz) <= 1:
                        found = True
                        risk.setdefault(q, 1)
                        light_cell(q, 1, p)
            origins["lava_near_fuel" if found else "lava_without_fuel"] += 1
        elif name in ("soul_fire", "campfire", "soul_campfire"):
            origins["non_spreading"] += 1
    for p in ignite:
        if p not in grid:
            raise ValueError(f"ignite {list(p)} is outside the box or unreadable")
        if p not in air and p not in fuel:
            raise ValueError(f"ignite {list(p)} is {short(grid[p])}; pick air or a flammable block")
        origins["ignite"] += 1
        if p in fuel:
            risk[p] = 0
        light_cell(p, 0, None)

    truncated = False
    offsets = [(x, y, z) for x, y, z in product((-1, 0, 1), range(-1, 5), (-1, 0, 1)) if (x, y, z) != (0, 0, 0)]
    while queue:
        p = queue.popleft()
        generation = flame[p]
        if generation >= max_generations or len(flame) > max_cells:
            truncated = True
            continue
        for d in DIRS:
            q = add(p, d)
            if q not in grid:
                edge = True
            elif q in fuel:
                risk.setdefault(q, generation + 1)
                light_cell(q, generation + 1, p)
        for dx, dy, dz in offsets:
            q = p[0] + dx, p[1] + dy, p[2] + dz
            if q in air and q not in flame and fed(q):
                light_cell(q, generation + 1, p)

    hits = []
    for box in protected:
        inside = sorted((g, q) for q, g in flame.items() if inside_box(q, box))
        if inside:
            generation, q = inside[0]
            path = [q]
            while parent.get(path[-1]) is not None:
                path.append(parent[path[-1]])
            hits.append(dict(name=box["name"], cells=len(inside), first_generation=generation, first_pos=list(q),
                             path=waypoints(path[::-1])))
    at_risk = sorted(risk.items(), key=lambda kv: (kv[1], kv[0]))
    return dict(
        sources=dict(origins),
        flammable_at_risk=sample([dict(pos=list(p), block=short(grid[p]), generation=g) for p, g in at_risk]),
        by_block=dict(Counter(short(grid[p]) for p in risk).most_common(12)),
        explosive=sample([list(p) for p, _ in at_risk if short(grid[p]) == "tnt"]),
        max_generation=max(risk.values(), default=0),
        protected=hits, touches_unknown=edge, truncated=truncated,
    )


# --------------------------------------------------------------------------- #
# growth
# --------------------------------------------------------------------------- #
TREES = {  # sapling -> (horizontal radius, height) of a normal-to-large tree
    "oak_sapling": (5, 14), "spruce_sapling": (3, 14), "birch_sapling": (2, 10), "jungle_sapling": (4, 14),
    "acacia_sapling": (5, 10), "dark_oak_sapling": (5, 11), "cherry_sapling": (6, 11), "pale_oak_sapling": (5, 11),
    "mangrove_propagule": (6, 15), "azalea": (3, 8), "flowering_azalea": (3, 8),
}
COLUMNS = {  # name -> (direction, maximum total height, medium it grows into)
    "sugar_cane": ("up", 3, "air"), "cactus": ("up", 3, "air"), "bamboo": ("up", 16, "air"),
    "bamboo_sapling": ("up", 16, "air"), "kelp": ("up", 26, "water"), "twisting_vines": ("up", 26, "air"),
    "weeping_vines": ("down", 26, "air"), "cave_vines": ("down", 26, "air"),
}


def growth(grid: dict, protected=()) -> dict:
    found = {}
    edge = False

    def record(kind, p, state, cells=(), box=None, note=None):
        row = found.setdefault(kind, {"count": 0, "cells": set(), "examples": [], "protected": {}})
        row["count"] += 1
        row["cells"].update(cells)
        example = {"pos": list(p), "block": short(state)}
        if box:
            example["envelope"] = box
        if note:
            example["note"] = note
        if len(row["examples"]) < 12:
            row["examples"].append(example)
        for zone in protected:
            if box:
                overlap = all(box["from"][i] <= zone["to"][i] and box["to"][i] >= zone["from"][i] for i in range(3))
            else:
                overlap = any(inside_box(q, zone) for q in cells)
            if overlap:
                row["protected"].setdefault(zone["name"], list(p))

    for p, state in grid.items():
        name = short(state)
        if name in TREES:
            radius, height = TREES[name]
            box = {"from": [p[0] - radius, p[1], p[2] - radius], "to": [p[0] + radius, p[1] + height, p[2] + radius]}
            blocked = 0
            for dy in range(1, 6):
                q = p[0], p[1] + dy, p[2]
                if q not in grid:
                    edge = True
                elif _kind(grid[q]) not in ("air", "wash") and not short(grid[q]).endswith("_leaves"):
                    blocked += 1
            record("tree", p, state, box=box,
                   note=f"{blocked} of the 5 trunk cells above are occupied" if blocked else None)
        elif name in COLUMNS:
            direction, most, medium = COLUMNS[name]
            back = OPPOSITE[direction]
            behind = add(p, back)
            if behind in grid and short(grid[behind]) in (name, name + "_plant"):
                continue
            cells, here = [], p
            for _ in range(most - 1):
                here = add(here, direction)
                if here not in grid:
                    edge = True
                    break
                c = classify(grid[here])
                ok = c.kind == "air" if medium == "air" else c.kind == "fluid" and c.fluid.kind == "water" and c.fluid.source
                if not ok:
                    break
                cells.append(here)
            if cells:
                record("column", p, state, cells)
        elif name in ("melon_stem", "pumpkin_stem"):
            cells = []
            for d in H:
                q = add(p, d)
                ground = add(q, "down")
                if q not in grid or ground not in grid:
                    edge = True
                elif _kind(grid[q]) == "air" and short(grid[ground]) in (
                        "dirt", "grass_block", "farmland", "coarse_dirt", "podzol", "rooted_dirt", "moss_block", "mud"):
                    cells.append(q)
            if cells:
                record("fruit", p, state, cells)
        elif name in ("grass_block", "mycelium"):
            cells = []
            for dx, dy, dz in product((-1, 0, 1), range(-3, 2), (-1, 0, 1)):
                q = p[0] + dx, p[1] + dy, p[2] + dz
                if q in grid and short(grid[q]) == "dirt":
                    above = add(q, "up")
                    if above in grid and _kind(grid[above]) in ("air", "wash"):
                        cells.append(q)
            if cells:
                record("surface_spread", p, state, cells)
        elif name == "vine":
            box = {"from": [p[0] - 4, p[1] - 4, p[2] - 4], "to": [p[0] + 4, p[1] + 1, p[2] + 4]}
            record("vine_spread", p, state, box=box)
        elif name == "budding_amethyst":
            cells = []
            for d in DIRS:
                q = add(p, d)
                if q not in grid:
                    edge = True
                elif _kind(grid[q]) == "air" or short(grid[q]) == "water":
                    cells.append(q)
            if cells:
                record("amethyst", p, state, cells)
        elif name == "chorus_flower":
            record("chorus", p, state, box={"from": [p[0] - 5, p[1], p[2] - 5], "to": [p[0] + 5, p[1] + 22, p[2] + 5]})
        elif name == "farmland":
            wet, unknown = False, False
            for dx, dy, dz in product(range(-4, 5), (0, 1), range(-4, 5)):
                q = p[0] + dx, p[1] + dy, p[2] + dz
                if q not in grid:
                    unknown = True
                elif classify(grid[q]).kind == "wet" or short(grid[q]) == "water":
                    wet = True
                    break
            if not wet:
                edge = edge or unknown
                record("farmland_drying", p, state, [p],
                       note="no water seen in range, part of the range is unknown" if unknown else "no water within 4 blocks")

    out = {kind: {"count": row["count"], "envelope_cells": len(row["cells"]) or None, "examples": row["examples"],
                  "protected": [{"name": n, "from_block": at} for n, at in sorted(row["protected"].items())]}
           for kind, row in sorted(found.items())}
    return dict(kinds=out, touches_unknown=edge)
