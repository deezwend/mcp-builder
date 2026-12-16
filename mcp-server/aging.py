"""Blocks that are right when they are placed and wrong a while later: decay, oxidation, melting, fire."""
from collections import deque

import design

STEPS = tuple(design.DIRS.values())
MAX_EXAMPLES = 4


def _name(state: str) -> str:
    return design.parse_state(state)[0].split(":")[-1]


def _near(p):
    for d in STEPS:
        yield (p[0] + d[0], p[1] + d[1], p[2] + d[2])


def _is_log(n: str) -> bool:
    if n in ("mushroom_stem", "melon_stem", "pumpkin_stem", "attached_melon_stem", "attached_pumpkin_stem"):
        return False
    return n.endswith(("_log", "_wood", "_stem", "_hyphae"))


def _oxidizes(n: str) -> bool:
    if n.startswith(("waxed_", "oxidized_", "raw_")) or n.endswith(("_ore", "torch", "_wall_torch")):
        return False
    return "copper" in n or n.endswith("lightning_rod")


def _flammable(n: str) -> bool:
    if n.startswith(("crimson_", "warped_", "stripped_crimson_", "stripped_warped_")):
        return False
    if n in ("bookshelf", "hay_block", "scaffolding", "bamboo", "vine", "target", "beehive", "bee_nest", "composter"):
        return True
    if n.endswith(("_leaves", "_wool", "_carpet")) and n != "moss_carpet":
        return True
    if _is_log(n):
        return True
    woods = ("oak_", "spruce_", "birch_", "jungle_", "acacia_", "dark_oak_", "mangrove_", "cherry_", "pale_oak_", "bamboo_")
    return n.startswith(woods) and n.endswith(("_planks", "_stairs", "_slab", "_fence", "_fence_gate"))


def _is_live_coral(n: str) -> bool:
    return "coral" in n and not n.startswith("dead_")


def _wet(state: str) -> bool:
    n = _name(state)
    return n in ("water", "bubble_column", "kelp", "kelp_plant", "seagrass", "tall_seagrass") \
        or design.parse_state(state)[1].get("waterlogged") == "true"


def _decaying_leaves(grid: dict, planned: bool) -> list:
    leaves = {p for p, s in grid.items() if _name(s).endswith("_leaves")}
    loose = {p for p in leaves if design.parse_state(grid[p])[1].get("persistent") != "true"}
    if not planned:
        # The game has already counted the distance to the nearest log, including logs outside the scan.
        return [p for p in loose if design.parse_state(grid[p])[1].get("distance") == "7"]
    reached = {p: 0 for p, s in grid.items() if _is_log(_name(s))}
    queue = deque(reached)
    while queue:
        p = queue.popleft()
        if reached[p] >= 6:
            continue
        for q in _near(p):
            if q in leaves and q not in reached:
                reached[q] = reached[p] + 1
                queue.append(q)
    return [p for p in loose if p not in reached]


def _light_near(grid: dict, targets: set) -> set:
    """Targets a light source in the grid reaches with block light 12 or more. Walls are ignored."""
    sources = []
    for p, s in grid.items():
        n = _name(s)
        level = int(design.parse_state(s)[1].get("level", 15)) if n == "light" else design.light_level(s)
        if level >= 13:
            sources.append((p, level))
    found = set()
    for p in targets:
        if any(level - (abs(p[0] - q[0]) + abs(p[1] - q[1]) + abs(p[2] - q[2])) >= 12 for q, level in sources):
            found.add(p)
    return found


def findings(grid: dict, origin=(0, 0, 0), planned: bool = False, biomes=()) -> list[str]:
    """One line per kind of problem, with a few positions.

    grid maps positions to block states. planned=True is a blueprint that is not in the world yet; otherwise the
    states were read from the game. biomes are surface biome ids, when the caller knows them.
    """
    if not grid:
        return []
    out = []

    def add(points, text):
        points = sorted(points)
        if points:
            where = ", ".join(str([p[i] + origin[i] for i in range(3)]) for p in points[:MAX_EXAMPLES])
            more = f" and {len(points) - MAX_EXAMPLES} more" if len(points) > MAX_EXAMPLES else ""
            out.append(f"{len(points)} {text} At {where}{more}.")

    names = {p: _name(s) for p, s in grid.items()}
    add(_decaying_leaves(grid, planned),
        "leaves will decay: no log within 6 blocks"
        + (" in this blueprint" if planned else "") + ". Place them with persistent=true.")
    add([p for p, n in names.items() if _oxidizes(n)],
        "copper blocks are not waxed and will change colour. Use the waxed_ variant unless ageing is wanted.")
    cold = {p for p, n in names.items() if n in ("ice", "snow")}
    add(_light_near(grid, cold),
        "ice or snow layers will melt: a light source gives them block light 12+. Use packed_ice, blue_ice or "
        "snow_block, or move the light away.")
    dead = []
    for p, s in grid.items():
        n = names[p]
        if not _is_live_coral(n):
            continue
        if n.endswith("_block"):
            around = [grid.get(q) for q in _near(p)]
            if None not in around and not any(_wet(a) for a in around):
                dead.append(p)
        elif not _wet(s):
            dead.append(p)
    add(dead, "live coral has no water and will die. Waterlog it, put water beside it or use the dead_ variant.")
    burning = set()
    for p, n in names.items():
        if n == "lava":
            reach = [(p[0] + x, p[1] + y, p[2] + z) for x in (-1, 0, 1) for y in (0, 1, 2) for z in (-1, 0, 1)]
        elif n == "fire":
            reach = list(_near(p))
        else:
            continue
        burning.update(q for q in reach if q in names and _flammable(names[q]))
    add(burning, "flammable blocks are next to lava or fire and can burn down.")
    if any(any(word in b for word in ("snowy", "frozen", "grove", "ice_spikes", "jagged_peaks")) for b in biomes):
        add([p for p, n in names.items() if n == "water" and design.parse_state(grid[p])[1].get("level", "0") == "0"
             and grid.get((p[0], p[1] + 1, p[2])) is not None and design.is_air(grid[p[0], p[1] + 1, p[2]])],
            "open water blocks are in a freezing biome and can turn to ice. Cover them, keep light 12+ on them or "
            "change the biome.")
    return out


def text(grid: dict, origin=(0, 0, 0), planned: bool = False, biomes=()) -> str:
    lines = findings(grid, origin, planned, biomes)
    if not lines:
        return ""
    return "will change over time (fine today, not later):\n" + "\n".join(f"  - {line}" for line in lines)
