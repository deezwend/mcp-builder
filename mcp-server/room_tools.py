"""Read-only usability checks for rooms: block mechanics, layout, sightlines and furniture.

Everything works on one complete block scan (or a stored simulate_build scene). Findings come in three kinds:
  hard       game mechanics shown broken by the scanned block states, or a caller's required check that failed
  advisory   design heuristics and shapes the block names cannot settle
  unverified the answer needs cells outside the scan or information a scan does not carry
"""
from __future__ import annotations

import json
import math
from collections import Counter, deque

import architecture as arch
import design
import diagnostics

H = arch.H
UP = arch.UP
DOWN = arch.DOWN
DIR = arch.DIR
HNAMES = ("north", "south", "west", "east")
CLOCKWISE = {"north": "east", "east": "south", "south": "west", "west": "north"}
EYE = 1.62
EPS = 1e-9


# --------------------------------------------------------------------------- #
# block classification
# --------------------------------------------------------------------------- #
def ident(state):
    return arch.name(state) if state else ""


def props(state):
    return design.parse_state(state)[1] if state else {}


NO_COLLISION_SUFFIXES = ("_sign", "_banner", "torch", "_button", "_pressure_plate", "rail", "_sapling", "_tulip")
NO_COLLISION = {
    "air", "cave_air", "light", "structure_void", "lever", "redstone_wire", "tripwire", "tripwire_hook",
    "short_grass", "tall_grass", "fern", "large_fern", "dead_bush", "dandelion", "poppy", "blue_orchid", "allium",
    "azure_bluet", "oxeye_daisy", "cornflower", "lily_of_the_valley", "sunflower", "lilac", "rose_bush", "peony",
    "vine", "glow_lichen", "brown_mushroom", "red_mushroom", "fire", "soul_fire",
}


def passage(state):
    """How the cell treats a walking player: free, door, partial, solid or unknown (not scanned)."""
    if state is None:
        return "unknown"
    n = ident(state)
    if n in NO_COLLISION or n.endswith(NO_COLLISION_SUFFIXES):
        return "free"
    if n.endswith("_carpet") or (n == "snow" and props(state).get("layers", "1") == "1"):
        return "free"
    if n.endswith("_door") and not n.endswith("_trapdoor"):
        return "door"
    if n.endswith("_fence_gate"):
        return "door"
    if n == "water":
        return "partial"
    if n == "lava":
        return "solid"
    if n.endswith("_slab"):
        return "solid" if props(state).get("type") == "double" else "partial"
    if n.endswith(("_stairs", "_trapdoor", "_bed", "_candle", "_head", "_skull")) or n in (
            "scaffolding", "ladder", "snow", "candle", "flower_pot", "end_rod", "chain", "iron_chain"):
        return "partial"
    if n.startswith("potted_") or (n.endswith(("_lantern", "_coral", "_coral_fan")) and n not in design.FULL_LANTERNS):
        return "partial"
    return "solid"


NOT_CONDUCTOR_SUFFIXES = ("glass", "_leaves", "_shulker_box", "piston", "copper_grate")
NOT_CONDUCTOR = {
    "glowstone", "sea_lantern", "redstone_block", "observer", "tnt", "beacon", "ice", "frosted_ice",
    "shulker_box", "moving_piston", "piston_head", "barrier", "spawner", "trial_spawner", "vault",
    "chest", "trapped_chest", "ender_chest", "copper_chest", "farmland", "dirt_path",
}


def conductor(state):
    """True if the block is a full opaque cube of the kind that keeps a chest lid shut."""
    if not design.is_full_solid(state):
        return False
    n = ident(state)
    if n.endswith("_slab"):
        return True
    return not (n in NOT_CONDUCTOR or n.endswith(NOT_CONDUCTOR_SUFFIXES) or n.endswith("_copper_chest"))


def suffocating(state):
    if not design.is_full_solid(state):
        return False
    n = ident(state)
    return not (n.endswith(("glass", "_leaves", "copper_grate")) or n in ("barrier", "moving_piston"))


SIGHT_CLEAR_SUFFIXES = NO_COLLISION_SUFFIXES + ("glass", "glass_pane", "_carpet")
SIGHT_CLEAR = NO_COLLISION | {"iron_bars", "water", "barrier", "end_rod", "chain", "iron_chain"}
SIGHT_PARTIAL_SUFFIXES = ("_slab", "_stairs", "_door", "_trapdoor", "_fence", "_fence_gate", "_wall", "_leaves",
                          "_bed", "_lantern", "_bars", "_head", "_skull", "_candle", "copper_grate", "_shelf",
                          "chest", "_coral", "_coral_fan", "anvil", "cauldron")
SIGHT_PARTIAL = {"scaffolding", "ladder", "cobweb", "lectern", "enchanting_table", "brewing_stand", "bell",
                 "grindstone", "stonecutter", "campfire", "soul_campfire", "decorated_pot", "flower_pot", "hopper",
                 "composter", "lantern", "candle", "snow", "bamboo", "cactus", "azalea", "flowering_azalea", "cake"}


def opacity(state):
    """How the cell treats a line of sight: clear, partial, opaque or unknown."""
    if state is None:
        return "unknown"
    n = ident(state)
    if n == "tinted_glass" or n in design.FULL_LANTERNS:
        return "opaque"
    if n in SIGHT_CLEAR:
        return "clear"
    if n.endswith("_slab") and props(state).get("type") == "double":
        return "opaque"
    if n in SIGHT_PARTIAL or n.startswith("potted_") or n.endswith(SIGHT_PARTIAL_SUFFIXES):
        return "partial"
    if n.endswith(SIGHT_CLEAR_SUFFIXES):
        return "clear"
    return "opaque"


def is_window(state):
    n = ident(state)
    return n != "tinted_glass" and n.endswith(("glass", "glass_pane"))


def is_door(state):
    n = ident(state)
    return n.endswith("_door") and not n.endswith("_trapdoor")


def is_bed(state):
    return ident(state).endswith("_bed")


def is_chest(state):
    n = ident(state)
    return n in ("chest", "trapped_chest", "copper_chest") or n.endswith("_copper_chest")


def is_shulker(state):
    n = ident(state)
    return n == "shulker_box" or n.endswith("_shulker_box")


STATIONS = {
    "crafting_table", "furnace", "smoker", "blast_furnace", "brewing_stand", "anvil", "chipped_anvil",
    "damaged_anvil", "grindstone", "stonecutter", "loom", "cartography_table", "smithing_table", "lectern",
    "cauldron", "water_cauldron", "lava_cauldron", "powder_snow_cauldron", "composter", "bell", "jukebox",
    "note_block", "campfire", "soul_campfire", "hopper", "dispenser", "dropper", "crafter", "beacon",
}


def usable_kind(state):
    n = ident(state)
    if is_chest(state):
        return "chest"
    if n == "ender_chest":
        return "ender_chest"
    if n == "barrel":
        return "barrel"
    if is_shulker(state):
        return "shulker"
    if is_bed(state):
        return "bed"
    if is_door(state):
        return "door"
    if n.endswith("_fence_gate"):
        return "fence_gate"
    if n == "enchanting_table":
        return "enchanting"
    if n in STATIONS:
        return "station"
    return None


KINDS = ("chest", "ender_chest", "barrel", "shulker", "bed", "door", "fence_gate", "enchanting", "station")


def add(p, d, k=1):
    return arch.add(p, d, k)


def vec_name(v):
    return next(k for k, d in DIR.items() if d == v)


# --------------------------------------------------------------------------- #
# findings
# --------------------------------------------------------------------------- #
class Report:
    def __init__(self, limit=40):
        self.rows = {"hard": [], "advisory": [], "unverified": []}
        self.seen = set()
        self.limit = limit

    def add(self, severity, code, pos, message, **extra):
        row = dict(code=code, pos=list(pos) if pos is not None else None, message=message, **extra)
        key = severity, json.dumps(row, sort_keys=True)
        if key not in self.seen:
            self.seen.add(key)
            self.rows[severity].append(row)

    def hard(self, *a, **k):
        self.add("hard", *a, **k)

    def advise(self, *a, **k):
        self.add("advisory", *a, **k)

    def unknown(self, *a, **k):
        self.add("unverified", *a, **k)

    def result(self, scope, **extra):
        rows = self.rows
        status = ("FAIL" if rows["hard"] else "INCOMPLETE" if rows["unverified"]
                  else "WARN" if rows["advisory"] else "PASS")

        def block(items):
            return {"count": len(items), "by_code": dict(Counter(r["code"] for r in items)),
                    "examples": items[:self.limit]}

        return dict(status=status, hard_failures=block(rows["hard"]), advisories=block(rows["advisory"]),
                    unverified=block(rows["unverified"]), **extra, scope=scope)


# --------------------------------------------------------------------------- #
# geometry
# --------------------------------------------------------------------------- #
def ray_cells(a, b):
    """Grid cells a segment passes through, in order. Where it runs exactly through an edge or a corner it
    steps on every tied axis at once, so two blocks touching only diagonally do not count as a wall."""
    cell = [math.floor(v) for v in a]
    end = [math.floor(v) for v in b]
    step, t_next, t_delta = [], [], []
    for i in range(3):
        d = b[i] - a[i]
        if abs(d) < EPS:
            step.append(0)
            t_next.append(math.inf)
            t_delta.append(math.inf)
        else:
            s = 1 if d > 0 else -1
            step.append(s)
            t_next.append((cell[i] + (s > 0) - a[i]) / d)
            t_delta.append(abs(1 / d))
    yield tuple(cell)
    while cell != end:
        t = min(t_next)
        if t > 1 + EPS:
            return
        for i in range(3):
            if t_next[i] - t < EPS:
                cell[i] += step[i]
                t_next[i] += t_delta[i]
        yield tuple(cell)


def sight(grid, eye, target, ignore=(), aim=None):
    """Trace from a point to a target cell (its centre unless aim is given).
    Returns (verdict, blocking cell, partial cells)."""
    goal = tuple(target)
    partial = []
    unknown = None
    origin = tuple(math.floor(v) for v in eye)
    if origin != goal and origin not in ignore and opacity(grid.get(origin)) == "opaque":
        return "blocked", origin, partial
    for p in ray_cells(eye, aim or tuple(v + 0.5 for v in goal)):
        if p == goal:
            break
        if p == origin or p in ignore:
            continue
        kind = opacity(grid.get(p))
        if kind == "opaque":
            return "blocked", p, partial
        if kind == "unknown":
            unknown = unknown or p
        elif kind == "partial":
            partial.append(p)
    if unknown:
        return "unknown", unknown, partial
    return ("partial", partial[0], partial) if partial else ("visible", None, partial)


def standable(grid, p):
    """True, False, or None when the answer needs an unscanned cell. p is the feet cell."""
    below, feet, head = grid.get(add(p, DOWN)), grid.get(p), grid.get(add(p, UP))
    states = (passage(feet), passage(head))
    if any(s in ("solid",) for s in states):
        return False
    if ident(feet) == "iron_door" and props(feet).get("open") != "true":
        return False
    if "unknown" in states or below is None:
        return None
    if states[0] not in ("free", "door") or states[1] not in ("free", "door"):
        return False
    return bool(arch.surface(below)) or ident(below).endswith(("_slab", "_stairs"))


def walk_from(grid, starts, limit=200000):
    """Feet cells reachable from the start cells with level steps, one-block jumps and drops of up to three,
    and whether the walk ever needed a cell outside the scan."""
    seen = {tuple(p) for p in starts}
    queue = deque(sorted(seen))
    clipped = False

    def open_cell(p):
        nonlocal clipped
        kind = passage(grid.get(p))
        if kind == "unknown":
            clipped = True
            return False
        if kind == "door":
            return ident(grid[p]) != "iron_door" or props(grid[p]).get("open") == "true"
        return kind == "free" or ident(grid[p]) in ("ladder", "scaffolding")

    def can_stand(p):
        if not open_cell(p) or not open_cell(add(p, UP)):
            return False
        below = grid.get(add(p, DOWN))
        here = ident(grid.get(p))
        if here in ("ladder", "scaffolding") or ident(below) in ("ladder", "scaffolding"):
            return True
        return below is not None and (arch.surface(below) or ident(below).endswith(("_slab", "_stairs")))

    while queue and len(seen) < limit:
        p = queue.popleft()
        steps = []
        for v in H:
            q = add(p, v)
            if can_stand(q):
                steps.append(q)
            if can_stand(add(q, UP)) and open_cell(add(p, UP, 2)):
                steps.append(add(q, UP))
            if open_cell(q) and open_cell(add(q, UP)):
                for drop in (1, 2, 3):
                    r = add(q, DOWN, drop)
                    if not open_cell(r):
                        break
                    if can_stand(r):
                        steps.append(r)
                        break
        for v in (UP, DOWN):
            q = add(p, v)
            if (ident(grid.get(p)) in ("ladder", "scaffolding") or ident(grid.get(q)) in ("ladder", "scaffolding")) \
                    and can_stand(q):
                steps.append(q)
        for q in steps:
            if q not in seen:
                seen.add(q)
                queue.append(q)
    return seen, clipped


def use_positions(grid, target, reach, doubts):
    """Feet cells from which a standing player's eyes reach and see the target cell. A position that would
    need unscanned cells to decide is appended to doubts instead."""
    r = int(math.ceil(reach)) + 1
    centre = tuple(v + 0.5 for v in target)
    aims = [centre] + [tuple(c + 0.49 * d for c, d in zip(centre, v)) for v in arch.ALL
                       if opacity(grid.get(add(target, v))) != "opaque"]
    x, y, z = target
    for dx in range(-r, r + 1):
        for dz in range(-r, r + 1):
            for dy in range(-r - 1, r):
                p = (x + dx, y + dy, z + dz)
                eye = (p[0] + 0.5, p[1] + EYE, p[2] + 0.5)
                gap = math.sqrt(sum(max(t - e, 0, e - t - 1) ** 2 for t, e in zip(target, eye)))
                stands = standable(grid, p) if gap <= reach else False
                if stands is False:
                    continue
                verdicts = {sight(grid, eye, target, aim=a)[0] for a in aims}
                if stands and verdicts & {"visible", "partial"}:
                    yield p
                elif verdicts - {"blocked"}:
                    doubts.append(p)


# --------------------------------------------------------------------------- #
# rooms and seats
# --------------------------------------------------------------------------- #
def find_seats(grid, entities=()):
    """Bottom slabs with a door back (with shelf arms or a cushion), bottom slabs or stairs holding a cushion,
    and lone bottom stairs next to a table. Returns seats and the door cells that are chair backs."""
    cushions = {tuple(e["block_pos"]) for e in entities
                if e.get("type") == "minecraft:cushion" and "block_pos" in e}
    seats, backs = {}, set()
    for p, s in grid.items():
        n, pr = ident(s), props(s)
        if n.endswith("_slab") and pr.get("type", "bottom") == "bottom":
            for facing in HNAMES:
                v = DIR[facing]
                back = add(p, v)
                if not is_door(grid.get(back)):
                    continue
                sides = [d for d in H if not (d[0] * v[0] + d[2] * v[2])]
                if p not in cushions and not all(ident(grid.get(add(p, d))).endswith("_shelf") for d in sides):
                    continue
                backs.add(back)
                if is_door(grid.get(add(back, UP))):
                    backs.add(add(back, UP))
                seats[p] = dict(seat=p, faces=design.OPPOSITE[facing], kind="slab_chair",
                                back_facing=props(grid[back]).get("facing"), back=back)
                break
            if p in cushions and p not in seats:
                seats[p] = dict(seat=p, faces=None, kind="cushion")
        elif n.endswith("_stairs") and pr.get("half", "bottom") == "bottom" and pr.get("facing") in HNAMES:
            near_table = any(is_table(grid, add(p, d, k)) for d in H for k in (1, 2))
            if (p in cushions or near_table) and passage(grid.get(add(p, UP))) == "free":
                seats[p] = dict(seat=p, faces=design.OPPOSITE[pr["facing"]], kind="stair")
    return [seats[p] for p in sorted(seats)], backs


def is_table(grid, p):
    n = ident(grid.get(p))
    if n == "scaffolding":
        return True
    if n.endswith(("_fence", "_wall")):
        return ident(grid.get(add(p, UP))).endswith(("_carpet", "_pressure_plate", "_slab"))
    return False


def segment(grid, backs=()):
    """Enclosed floor regions, split at doors. Each room is dict(id, cells, doors, edge)."""
    lo, hi = arch.bounds(grid)
    floor = set()
    for base, s in grid.items():
        if arch.surface(s) and usable_kind(s) is None and ident(s) not in (
                "bookshelf", "chiseled_bookshelf", "decorated_pot"):
            p = add(base, UP)
            if passage(grid.get(p)) == "free" and passage(grid.get(add(p, UP))) == "free":
                floor.add(p)
    doors = {p for p, s in grid.items() if is_door(s) and props(s).get("half", "lower") == "lower"} - set(backs)
    roofed = set()
    columns = {}
    for (x, y, z), s in grid.items():
        if passage(s) != "free":
            columns.setdefault((x, z), []).append(y)
    for p in floor:
        if any(y > p[1] + 1 for y in columns.get((p[0], p[2]), ())):
            roofed.add(p)
    rooms = []
    for area in sorted(arch.components(floor, H), key=min):
        border = any(p[0] in (lo[0], hi[0]) or p[2] in (lo[2], hi[2]) for p in area)
        if border or len(area & roofed) * 2 < len(area):
            continue
        edge = {add(p, v) for p in area for v in H} - area
        rooms.append(dict(id=len(rooms) + 1, cells=area, edge=edge, doors=sorted(edge & doors)))
    return rooms, floor, doors


def articulation_points(cells):
    """Cells whose removal disconnects a horizontally connected area (iterative Tarjan)."""
    index, low, out = {}, {}, set()
    for root in cells:
        if root in index:
            continue
        index[root] = low[root] = len(index)
        children = 0
        stack = [(root, None, iter([add(root, v) for v in H]))]
        while stack:
            node, parent, it = stack[-1]
            for nxt in it:
                if nxt not in cells or nxt == parent:
                    continue
                if nxt in index:
                    low[node] = min(low[node], index[nxt])
                else:
                    index[nxt] = low[nxt] = len(index)
                    stack.append((nxt, node, iter([add(nxt, v) for v in H])))
                    break
            else:
                stack.pop()
                if parent is None:
                    continue
                low[parent] = min(low[parent], low[node])
                if parent == root:
                    children += 1
                elif low[node] >= index[parent]:
                    out.add(parent)
        if children > 1:
            out.add(root)
    return out


# --------------------------------------------------------------------------- #
# check_functionality
# --------------------------------------------------------------------------- #
def enchanting_power(grid, p):
    """Vanilla rule: plain bookshelves on the ring two cells out, at table height or one up, with a replaceable
    block in the cell between. Returns (counted, [(shelf, blocker)], [unknown cells])."""
    replaceable = {"air", "cave_air", "light", "structure_void", "water", "lava", "short_grass", "tall_grass",
                   "fern", "large_fern", "dead_bush", "vine", "glow_lichen", "fire", "soul_fire", "snow"}
    counted, blocked, unknown = [], [], []
    for dx in range(-2, 3):
        for dz in range(-2, 3):
            if abs(dx) != 2 and abs(dz) != 2:
                continue
            for dy in (0, 1):
                shelf = p[0] + dx, p[1] + dy, p[2] + dz
                between = p[0] + int(dx / 2), p[1] + dy, p[2] + int(dz / 2)
                s = grid.get(shelf)
                if s is None:
                    unknown.append(shelf)
                elif ident(s) == "bookshelf":
                    b = grid.get(between)
                    if b is None:
                        unknown.append(between)
                    elif ident(b) in replaceable and (ident(b) != "snow" or props(b).get("layers", "1") == "1"):
                        counted.append(shelf)
                    else:
                        blocked.append((shelf, between))
    return counted, blocked, unknown


def check_shulker_lid(grid, p, s, out):
    facing = props(s).get("facing", "up")
    q = add(p, DIR[facing])
    front = grid.get(q)
    if front is None:
        out.unknown("shulker_lid_unscanned", p, "Cell the lid opens into is outside the scan", cell=list(q))
        return
    kind = passage(front)
    n = ident(front)
    if kind == "free" and not n.endswith("_carpet") and n != "snow":
        return
    if n.endswith("_slab") and props(front).get("type", "bottom") != "double":
        away = {"up": "top", "down": "bottom"}.get(facing)
        if props(front).get("type", "bottom") == away:
            return
    elif not design.is_full_solid(front) and not n.endswith(("_stairs", "_slab")):
        out.advise("shulker_lid_uncertain", p, f"{n} may intersect the lid; open it in game", blocker=list(q))
        return
    out.hard("shulker_lid_blocked", p, f"Lid opens {facing} into {n}", blocker=list(q))


def check_bed(grid, p, s, out, dimension):
    pr = props(s)
    facing, part = pr.get("facing"), pr.get("part")
    if facing not in HNAMES or part not in ("head", "foot"):
        out.unknown("bed_state_incomplete", p, "Bed state lacks facing or part")
        return
    other = add(p, DIR[facing], 1 if part == "foot" else -1)
    mate = grid.get(other)
    if mate is None:
        out.unknown("bed_half_unscanned", p, "The other half is outside the scan", cell=list(other))
        return
    mp = props(mate)
    if ident(mate) != ident(s) or mp.get("facing") != facing or mp.get("part") == part:
        out.hard("bed_incomplete", p, f"No matching {'head' if part == 'foot' else 'foot'} half", expected=list(other))
        return
    if part == "foot":
        return
    for half in (p, other):
        above = grid.get(add(half, UP))
        if above is None:
            out.unknown("bed_headroom_unscanned", p, "Cell above the bed is outside the scan")
        elif suffocating(above):
            out.hard("bed_obstructed", p, f"{ident(above)} above the bed stops sleeping", blocker=list(add(half, UP)))
    around = {add(c, v) for c in (p, other) for v in H} - {p, other}
    spots = [standable(grid, q) for q in around]
    if not any(spots):
        if None in spots:
            out.unknown("bed_wakeup_unscanned", p, "Cells around the bed are partly unscanned")
        else:
            out.advise("bed_no_wakeup_space", p, "No free standing cell beside the bed to get up into")
    if dimension and dimension.split(":")[-1] in ("the_nether", "the_end"):
        out.hard("bed_explodes", p, f"Beds explode in {dimension}")


def check_door(grid, p, s, out, backs):
    if p in backs:
        return
    pr = props(s)
    half = pr.get("half", "lower")
    other = add(p, UP if half == "lower" else DOWN)
    mate = grid.get(other)
    if mate is None:
        out.unknown("door_half_unscanned", p, "The other door half is outside the scan", cell=list(other))
        return
    if ident(mate) != ident(s) or props(mate).get("half") == half:
        out.hard("door_incomplete", p, "Door half without its matching other half", expected=list(other))
        return
    if half != "lower":
        return
    below = grid.get(add(p, DOWN))
    if below is None:
        out.unknown("door_support_unscanned", p, "Block under the door is outside the scan")
    elif design.is_air(below):
        out.hard("door_unsupported", p, "Nothing under the door; it drops on the next block update")
    facing = pr.get("facing")
    if facing not in HNAMES:
        out.unknown("door_state_incomplete", p, "Door state lacks facing")
        return
    check_passage_sides(grid, p, DIR[facing], out, height=2)
    if ident(s) == "iron_door" and pr.get("open") != "true":
        near = [q for q in grid if max(abs(a - b) for a, b in zip(p, q)) <= 3
                and ident(grid[q]).endswith(("_button", "lever", "_pressure_plate"))]
        if not near:
            out.advise("iron_door_no_activator", p, "No button, lever or plate within 3 blocks; confirm the wiring")


def check_passage_sides(grid, p, v, out, height):
    for sign in (-1, 1):
        q = add(p, v, sign)
        cells = [add(q, UP, k) for k in range(height)]
        kinds = [passage(grid.get(c)) for c in cells]
        side = vec_name((v[0] * sign, 0, v[2] * sign))
        solid = [c for c, k in zip(cells, kinds) if k == "solid"]
        step_up = (solid == cells[:1] and height == 2 and passage(grid.get(add(q, UP, 2))) == "free"
                   and passage(grid.get(add(p, UP, 2))) == "free")
        if step_up:
            out.advise("passage_step_up", p, f"The {side} side is one block higher; a jump is needed", blocker=list(solid[0]))
        elif solid:
            out.hard("passage_blocked", p, f"{ident(grid[solid[0]])} blocks the {side} side", blocker=list(solid[0]))
        elif "unknown" in kinds:
            out.unknown("passage_unscanned", p, f"The {side} side is outside the scan")
        elif "partial" in kinds:
            c = cells[kinds.index("partial")]
            out.advise("passage_partial", p, f"{ident(grid[c])} on the {side} side may hinder walking", blocker=list(c))


def check_station(grid, p, s, out):
    n = ident(s)
    if n == "note_block":
        above = grid.get(add(p, UP))
        if above is None:
            out.unknown("note_block_unscanned", p, "Cell above the note block is outside the scan")
        elif not design.is_air(above) and not ident(above).endswith(("_head", "_skull")):
            out.hard("note_block_muted", p, f"{ident(above)} above the note block; it makes no sound")
    elif n.endswith("anvil"):
        below = grid.get(add(p, DOWN))
        if below is None:
            out.unknown("anvil_support_unscanned", p, "Cell under the anvil is outside the scan")
        elif design.is_air(below):
            out.hard("anvil_will_fall", p, "Air under the anvil")
    elif n in ("campfire", "soul_campfire") and props(s).get("lit") == "false":
        out.advise("campfire_unlit", p, "Campfire is unlit and will not cook")
    elif n == "hopper" and props(s).get("enabled") == "false":
        out.advise("hopper_disabled", p, "Hopper is locked by a redstone signal")


def check_chest(grid, p, s, out):
    kind = props(s).get("type", "single")
    facing = props(s).get("facing")
    halves = [p]
    if kind in ("left", "right") and facing in HNAMES:
        turn = CLOCKWISE[facing] if kind == "left" else design.OPPOSITE[CLOCKWISE[facing]]
        other = add(p, DIR[turn])
        mate = grid.get(other)
        if mate is None:
            out.unknown("chest_half_unscanned", p, "The other half of the double chest is outside the scan",
                        cell=list(other))
        elif (ident(mate) != ident(s) or props(mate).get("facing") != facing
              or props(mate).get("type") != {"left": "right", "right": "left"}[kind]):
            out.advise("chest_half_unpaired", p, f"type={kind} but the block {turn} is not its other half",
                       expected=list(other))
        else:
            halves.append(other)
    for half in halves:
        above = grid.get(add(half, UP))
        if above is None:
            out.unknown("chest_lid_unscanned", p, "Cell above the chest is outside the scan")
        elif conductor(above):
            out.hard("chest_lid_blocked", p, f"{ident(above)} above the chest keeps it shut", blocker=list(add(half, UP)))


def functionality(grid, entities, args, dimension=None):
    out = Report()
    reach = number(args, "reach", 4.5, 1, 8)
    wanted = args.get("kinds")
    if wanted is not None and (not wanted or set(wanted) - set(KINDS)):
        raise ValueError("kinds must be a non-empty subset of " + ", ".join(KINDS))
    minimum = args.get("min_enchant_power")
    if minimum is not None and (type(minimum) is not int or not 0 <= minimum <= 15):
        raise ValueError("min_enchant_power must be an integer 0..15")
    targets = {tuple(p) for p in args.get("targets", ())}
    _, backs = find_seats(grid, entities)
    reachable = clipped = None
    if "start" in args:
        start = tuple(args["start"])
        if start not in grid or add(start, UP) not in grid:
            raise ValueError("start must be a feet position inside the scan")
        if passage(grid[start]) == "solid" or passage(grid[add(start, UP)]) == "solid":
            raise ValueError("start is inside a solid block; pass the cell the player's feet occupy")
        reachable, clipped = walk_from(grid, [start])
    iron = any(ident(s) == "iron_door" for s in grid.values())
    counts, enchanting = Counter(), []
    probed = 0
    for p in sorted(targets):
        if usable_kind(grid.get(p)) is None:
            out.hard("target_not_usable", p, "Required target is " + (ident(grid[p]) if p in grid else "not in the scan"))
    for p, s in sorted(grid.items()):
        kind = usable_kind(s)
        if kind is None or p in backs or (wanted and kind not in wanted) or (targets and p not in targets):
            continue
        counts[kind] += 1
        if kind in ("chest", "ender_chest"):
            check_chest(grid, p, s, out)
        elif kind == "shulker":
            check_shulker_lid(grid, p, s, out)
        elif kind == "bed":
            check_bed(grid, p, s, out, dimension)
        elif kind == "door":
            check_door(grid, p, s, out, backs)
        elif kind == "fence_gate":
            facing = props(s).get("facing")
            if facing in HNAMES:
                check_passage_sides(grid, p, DIR[facing], out, height=1)
        elif kind == "station":
            check_station(grid, p, s, out)
        elif kind == "enchanting":
            counted, blocked, unknown = enchanting_power(grid, p)
            power = min(15, len(counted))
            enchanting.append(dict(pos=list(p), power=power, bookshelves=len(counted), blocked=len(blocked)))
            for shelf, between in blocked[:8]:
                out.advise("bookshelf_blocked", shelf, f"{ident(grid[between])} between shelf and table", blocker=list(between))
            need = minimum if minimum is not None else 15
            if power < need:
                if unknown:
                    out.unknown("enchanting_unscanned", p, f"Power {power} so far; part of the 5x2x5 shelf ring is unscanned")
                elif minimum is not None:
                    out.hard("enchanting_power_below_required", p, f"Power {power}, required {minimum}")
                else:
                    out.advise("enchanting_power_low", p, f"Power {power} of 15")
        # Only one half of a two-cell object is asked about access.
        if (kind == "door" and props(s).get("half") == "upper") or (kind == "bed" and props(s).get("part") == "foot"):
            continue
        probed += 1
        if probed > 512:
            out.unknown("access_limit", None, "Access was tested for the first 512 objects; narrow the box or pass targets")
            continue
        doubts = []
        found = use_positions(grid, p, reach, doubts)
        if reachable is None:
            spots = [q for q in [next(found, None)] if q]
        else:
            spots = list(found)
        if not spots:
            if doubts:
                out.unknown("access_unscanned", p, "No use position found, but part of the reach area is not scanned")
            else:
                out.hard("no_use_position", p, f"No standing cell sees {ident(s)} within {reach:g} blocks")
        elif reachable is not None and not any(q in reachable for q in spots):
            # A way in from outside the scan needs both the start side and the object side to leave the scan.
            if clipped and walk_from(grid, spots)[1]:
                out.unknown("route_clipped", p, "No route from start inside the scan; both sides reach unscanned cells")
            elif iron:
                out.unknown("route_needs_redstone", p, "No hand-openable route from start; an iron door may be the way")
            else:
                out.hard("unreachable", p, f"{ident(s)} has use positions, but none is walkable from start")
    if wanted:
        for kind in wanted:
            if not counts[kind] and not targets:
                out.advise("kind_not_found", None, f"No {kind} in the scan")
    return out.result(
        "Block-state rules plus a voxel walk and ray model. No entities on lids (cats), plugins, protection, "
        "locks, container contents or partial-block hitboxes. Confirm with walk or test_interaction.",
        objects=dict(counts), enchanting=enchanting[:16],
        route="checked from start" if reachable is not None else "not checked; pass start")


# --------------------------------------------------------------------------- #
# analyze_room_layout
# --------------------------------------------------------------------------- #
def layout(grid, entities, args):
    out = Report()
    _, backs = find_seats(grid, entities)
    rooms, floor, doors = segment(grid, backs)
    lo, hi = arch.bounds(grid)
    door_rooms = {}
    for room in rooms:
        for d in room["doors"]:
            door_rooms.setdefault(d, set()).add(room["id"])
    summaries = []
    for room in rooms:
        cells, edge = room["cells"], room["edge"]
        anchor = min(cells)
        sealed = False
        if not room["doors"]:
            reached, clipped = walk_from(grid, cells)
            exits = any(q[0] in (lo[0], hi[0]) or q[2] in (lo[2], hi[2]) or passage(grid.get(q)) == "door"
                        for q in reached)
            sealed = not exits and not clipped
            if clipped and not exits:
                out.unknown("room_exit_unscanned", anchor, "No exit found inside the scan", room=room["id"])
        if sealed:
            if len(cells) >= 4:
                out.hard("sealed_area", anchor, f"{len(cells)} roofed floor cells with no door, stair or opening",
                         room=room["id"])
            else:
                out.advise("dead_pocket", anchor, f"{len(cells)} floor cell(s) cut off by walls or furniture",
                           room=room["id"])
        approaches = {add(d, v) for d in room["doors"] for v in H} & cells
        points = articulation_points(cells) if len(cells) <= 6000 else set()
        chokes = sorted(points - approaches)
        if chokes:
            out.advise("circulation_chokepoint", chokes[0],
                       f"{len(chokes)} one-cell chokepoint(s): blocking one cuts the room in two",
                       room=room["id"], cells=[list(p) for p in chokes[:8]])
        furniture = sorted(q for q in edge if q not in floor and q not in doors
                           and add(q, UP) in grid and passage(grid.get(q)) != "free"
                           and passage(grid.get(add(q, UP))) == "free" and arch.surface(grid.get(add(q, DOWN))))
        share = len(furniture) / (len(cells) + len(furniture))
        if share > 0.45:
            out.advise("room_crowded", anchor, f"Furniture takes {share:.0%} of the floor", room=room["id"])
        elif len(cells) >= 20 and not furniture:
            out.advise("room_unfurnished", anchor, f"{len(cells)} free cells and no floor furniture", room=room["id"])
        beds = sorted(q for q in edge | cells if is_bed(grid.get(q)) and props(grid[q]).get("part") != "foot")
        neighbours = sorted({r for d in room["doors"] for r in door_rooms[d]} - {room["id"]})
        outside = [d for d in room["doors"] if len(door_rooms[d]) == 1
                   and any(add(d, v) in floor and add(d, v) not in cells for v in H)]
        if beds:
            if len(neighbours) >= 2:
                out.advise("privacy_through_room", beds[0],
                           f"Bedroom links rooms {neighbours}; traffic between them passes the bed", room=room["id"])
            for d in outside:
                out.advise("privacy_exterior_door", d, "Door leads from a bedroom straight outside", room=room["id"])
        summaries.append(dict(id=room["id"], bounds=arch.bounds(cells), free_cells=len(cells),
                              doors=[list(d) for d in room["doors"]], adjacent=neighbours, exterior_doors=len(outside),
                              beds=len(beds), furniture_share=round(share, 3), chokepoints=len(chokes)))
    for d in sorted(doors):
        facing = props(grid[d]).get("facing")
        if facing in HNAMES:
            check_passage_sides(grid, d, DIR[facing], out, height=2)
    if not rooms:
        out.unknown("no_rooms_detected", None,
                    "No enclosed roofed floor region. Include floor, roof and at least one cell of exterior on every side")
    return out.result(
        "Rooms are roofed floor regions split at doors and furniture, within the scan. A gap behind furniture is "
        "its own region. Privacy and crowding are heuristics.",
        rooms=dict(count=len(summaries), examples=summaries[:40]))


# --------------------------------------------------------------------------- #
# check_sightlines
# --------------------------------------------------------------------------- #
def outward(grid, p, room_cells):
    """Directions in which a glazed cell looks out of the room next to it."""
    for name_ in HNAMES:
        v = DIR[name_]
        for depth in (1, 2):
            inside = add(p, v, -depth)
            column = [add(inside, DOWN, k) for k in range(4)]
            if any(c in room_cells for c in column) and add(p, v) not in room_cells:
                yield name_
                break
            if opacity(grid.get(inside)) == "opaque":
                break


def sightlines(grid, entities, args):
    out = Report()
    depth_wanted = integer(args, "view_depth", 6, 1, 64)
    checks = args.get("checks", [])
    if len(checks) > 128:
        raise ValueError("Max 128 checks")
    results = []
    for i, c in enumerate(checks):
        src, dst = tuple(c["eye"]), tuple(c["target"])
        if len(src) != 3 or len(dst) != 3:
            raise ValueError(f"checks[{i}]: eye and target are [x,y,z]")
        expect = c.get("expect", "visible")
        if expect not in ("visible", "hidden"):
            raise ValueError(f"checks[{i}]: expect is visible or hidden")
        required = c.get("required", True)
        if type(required) is not bool:
            raise ValueError(f"checks[{i}]: required must be boolean")
        label = str(c.get("name") or f"check {i + 1}")
        eye = (src[0] + 0.5, src[1] + EYE, src[2] + 0.5)
        if src not in grid or dst not in grid:
            verdict, blocker = "unknown", src if src not in grid else dst
        else:
            verdict, blocker, _ = sight(grid, eye, dst)
        results.append(dict(name=label, expect=expect, result=verdict, blocker=list(blocker) if blocker else None))
        if verdict == "unknown":
            out.unknown("sightline_unscanned", blocker, f"{label}: the ray crosses unscanned cells")
        elif verdict == "partial":
            out.advise("sightline_partial", blocker, f"{label}: passes {ident(grid[blocker])}, whose shape may or may not block it")
        elif (verdict == "visible") != (expect == "visible"):
            report = out.hard if required else out.advise
            report("sightline_expectation", blocker or dst, f"{label}: expected {expect}, measured {verdict}")

    _, backs = find_seats(grid, entities)
    rooms, _, _ = segment(grid, backs)
    room_cells = set().union(*(r["cells"] for r in rooms)) if rooms else set()
    windows, blocked_views = [], 0
    if args.get("windows", True):
        for p, s in sorted(grid.items()):
            if not is_window(s):
                continue
            for facing in outward(grid, p, room_cells):
                v = DIR[facing]
                clear, end = 0, "clear"
                for k in range(1, depth_wanted + 1):
                    q = add(p, v, k)
                    kind = opacity(grid.get(q))
                    if kind in ("opaque", "unknown"):
                        end = kind
                        break
                    clear += 1
                windows.append(dict(pos=list(p), faces=facing, clear_depth=clear, ends=end))
                if end == "opaque":
                    blocked_views += 1
                    q = add(p, v, clear + 1)
                    out.advise("window_view_blocked", p, f"View {facing} ends at {ident(grid[q])} after {clear} block(s)",
                               blocker=list(q))
                elif end == "unknown":
                    out.unknown("window_view_clipped", p, f"Only {clear} of {depth_wanted} blocks of the {facing} view are scanned")

    exposure = []
    if args.get("privacy", True):
        beds = sorted(p for p, s in grid.items() if is_bed(s) and props(s).get("part") == "head")
        lo, hi = arch.bounds(grid)
        for bed in beds[:64]:
            home = next((r for r in rooms if any(add(bed, v) in r["cells"] for v in (*H, UP))), None)
            own = home["cells"] if home else set()
            seen_from = []
            for w, s in grid.items():
                if not is_window(s) or max(abs(a - b) for a, b in zip(w, bed)) > 16:
                    continue
                for facing in outward(grid, w, own):
                    for k in (1, 2, 3, 4):
                        out_cell = add(w, DIR[facing], k)
                        if out_cell not in grid or out_cell in room_cells:
                            continue
                        eye = tuple(x + 0.5 for x in out_cell)
                        facing_ = props(grid[bed]).get("facing")
                        foot = {add(bed, DIR[facing_], -1)} if facing_ in HNAMES else set()
                        top = bed[0] + 0.5, bed[1] + 0.9, bed[2] + 0.5
                        if any(sight(grid, eye, bed, ignore=foot, aim=a)[0] == "visible" for a in (None, top)):
                            seen_from.append(list(out_cell))
                            break
            if seen_from:
                out.advise("privacy_bed_visible", bed, f"Bed is visible through glazing from {len(seen_from)} outside point(s)",
                           viewpoints=seen_from[:6])
            exposure.append(dict(bed=list(bed), visible_from=len(seen_from)))
    return out.result(
        "Voxel rays from eye height (feet + 1.62) to target cell centres; glass, panes and bars are transparent, "
        "slabs, stairs, doors, leaves and furniture are partial. No entities, displays, light level or render distance.",
        checks=results, windows=dict(count=len(windows), blocked=blocked_views, examples=windows[:40]),
        bed_exposure=exposure[:32])


# --------------------------------------------------------------------------- #
# analyze_furniture
# --------------------------------------------------------------------------- #
FRONTED = {"furnace", "smoker", "blast_furnace", "lectern", "loom", "chiseled_bookshelf", "chest", "trapped_chest",
           "ender_chest", "copper_chest", "barrel"}


def furniture_kind(grid, p, backs):
    s = grid[p]
    n = ident(s)
    if p in backs:
        return None
    if usable_kind(s) not in (None, "door", "fence_gate"):
        if is_bed(s) and props(s).get("part") == "foot":
            return None
        return n
    if n in ("bookshelf", "chiseled_bookshelf", "decorated_pot") or n == "scaffolding" or n.endswith("_shelf"):
        return n
    return None


def furniture(grid, entities, args):
    out = Report()
    max_run = integer(args, "max_run", 4, 2, 64)
    seats, backs = find_seats(grid, entities)
    rooms, floor, doors = segment(grid, backs)
    tables = {p for p in grid if is_table(grid, p)}
    arms = {add(c["seat"], d) for c in seats if c["kind"] == "slab_chair" for d in H}
    items = {p: k for p in grid if (k := furniture_kind(grid, p, backs))
             and not (p in arms and k.endswith("_shelf"))}

    seat_rows = []
    for seat in seats:
        p, faces = seat["seat"], seat["faces"]
        row = dict(pos=list(p), kind=seat["kind"], faces=faces)
        if seat["kind"] == "slab_chair":
            expected = design.OPPOSITE[faces]
            if seat["back_facing"] != expected:
                out.advise("chair_back_orientation", seat["back"],
                           f"Door back faces {seat['back_facing']}; {expected} puts it against the seat")
        if faces:
            front = add(p, DIR[faces])
            if design.is_full_solid(grid.get(front)):
                out.advise("chair_faces_wall", p, f"Seat faces {faces} into {ident(grid[front])}", blocker=list(front))
            options = sorted({vec_name(d) for d in H for k in (1, 2) if add(p, d, k) in tables})
            if options and faces not in options:
                out.advise("chair_faces_away_from_table", p, f"Seat faces {faces}; the nearby table is {', '.join(options)}")
        spots = [standable(grid, add(p, d, k)) for d in H for k in (1, 2)]
        if not any(spots):
            if None in spots:
                out.unknown("chair_access_unscanned", p, "Cells around the seat are partly unscanned")
            else:
                out.advise("chair_no_standing_space", p, "No free standing cell within two steps of the seat")
        seat_rows.append(row)

    for p, kind in sorted(items.items()):
        facing = props(grid[p]).get("facing")
        if kind in FRONTED and facing in DIR:
            front = grid.get(add(p, DIR[facing]))
            if front is None:
                out.unknown("front_unscanned", p, f"Cell in front of {kind} is outside the scan")
            elif design.is_full_solid(front) and ident(front) != kind:
                out.advise("front_blocked", p, f"{kind} faces {facing} into {ident(front)}", blocker=list(add(p, DIR[facing])))
        if is_bed(grid[p]) and facing in HNAMES:
            headboard = grid.get(add(p, DIR[facing]))
            if headboard is not None and passage(headboard) == "free":
                out.advise("bed_head_floating", p, f"Nothing behind the head of the bed ({facing})")

    for d in sorted(doors):
        facing = props(grid[d]).get("facing")
        if facing not in HNAMES:
            continue
        for sign in (-1, 1):
            q = add(d, DIR[facing], sign)
            hit = next((c for c in (q, add(q, UP)) if c in items and passage(grid[c]) == "solid"), None)
            if hit:
                out.hard("furniture_blocks_door", d, f"{items[hit]} stands in the doorway approach", blocker=list(hit))

    for p in sorted(floor):
        for a, b in ((H[0], H[1]), (H[2], H[3])):
            pair = add(p, a), add(p, b)
            if all(q in items or q in tables for q in pair):
                out.advise("circulation_squeeze", p, "One-wide gap between two pieces of furniture",
                           between=[list(q) for q in pair])

    for p, s in sorted(grid.items()):
        if not is_window(s):
            continue
        for v in H:
            q = add(p, v)
            if q in items and passage(grid[q]) == "solid" and any(add(q, v) in r["cells"] or add(add(q, v), DOWN) in r["cells"]
                                                                 for r in rooms):
                out.advise("furniture_blocks_window", q, f"{items[q]} stands against the inside of a window", window=list(p))

    seen = set()
    for p, kind in sorted(items.items()):
        if kind == "bookshelf":
            continue
        for v in (DIR["east"], DIR["south"], UP):
            if items.get(add(p, v, -1)) == kind:
                continue
            length = 1
            while items.get(add(p, v, length)) == kind:
                length += 1
            key = (p, v)
            if length > max_run and key not in seen:
                seen.add(key)
                out.advise("repetitive_run", p, f"{length} x {kind} in one line ({vec_name(v)})", length=length)
    per_room = []
    for room in rooms:
        near = room["edge"] | room["cells"] | {add(q, UP) for q in room["edge"] | room["cells"]}
        counts = Counter(items[q] for q in near if q in items)
        total = sum(counts.values())
        if total >= 6:
            kind, n = counts.most_common(1)[0]
            if kind != "bookshelf" and n / total > 0.6:
                out.advise("repetitive_room", min(room["cells"]), f"{n} of {total} pieces are {kind}", room=room["id"])
        per_room.append(dict(id=room["id"], bounds=arch.bounds(room["cells"]), pieces=dict(counts)))

    focus_rows = []
    if "focus" in args:
        target = tuple(args["focus"])
        if len(target) != 3:
            raise ValueError("focus is [x,y,z]")
        if not seats:
            out.advise("focus_no_seats", target, "No seats detected to test against the focal point")
        for seat in seats[:128]:
            p = seat["seat"]
            eye = (p[0] + 0.5, p[1] + 1.2, p[2] + 0.5)
            verdict, blocker, _ = sight(grid, eye, target, ignore={p, add(p, UP)}) if target in grid else ("unknown", target, [])
            facing_ok = None
            if seat["faces"]:
                f = DIR[seat["faces"]]
                facing_ok = (target[0] - p[0]) * f[0] + (target[2] - p[2]) * f[2] > 0
            focus_rows.append(dict(seat=list(p), view=verdict, facing_focus=facing_ok))
            if verdict == "unknown":
                out.unknown("focus_unscanned", p, "View from this seat to the focal point crosses unscanned cells")
            elif verdict == "blocked":
                out.advise("focus_blocked", p, f"{ident(grid[blocker])} hides the focal point from this seat", blocker=list(blocker))
            elif facing_ok is False:
                out.advise("focus_behind_seat", p, "The focal point is beside or behind this seat")
    return out.result(
        "Furniture is recognised from block ids and known seat patterns; custom or display-entity furniture is not seen. "
        "Only a solid piece in a doorway approach is a hard failure; everything else is design advice.",
        pieces=dict(Counter(items.values())), seats=dict(count=len(seats), examples=seat_rows[:40]),
        rooms=dict(count=len(per_room), examples=per_room[:40]), focus=focus_rows[:40])


# --------------------------------------------------------------------------- #
# tool registration
# --------------------------------------------------------------------------- #
def integer(args, key, default, lo, hi):
    value = args.get(key, default)
    if type(value) is not int or not lo <= value <= hi:
        raise ValueError(f"{key} must be an integer {lo}..{hi}")
    return value


def number(args, key, default, lo, hi):
    value = args.get(key, default)
    if type(value) not in (int, float) or not lo <= value <= hi:
        raise ValueError(f"{key} must be a number {lo}..{hi}")
    return float(value)


def tools(server, scenes=None):
    """Tool definitions. scene_id support reads simulate_build scenes from `scenes`, or lazily from
    `server.PLAN_SCENES` when no mapping is passed."""
    reader = diagnostics.Diagnostics(server)

    def source(args):
        shared = scenes if scenes is not None else getattr(server, "PLAN_SCENES", None)
        if "scene_id" in args:
            if shared is None:
                raise ValueError("scene_id is not connected in this server; pass from/to")
            reader.scenes = shared
        elif "from" not in args or "to" not in args:
            raise ValueError("Supply from and to, or scene_id")
        else:
            server.settle()
        data = reader.region(args)
        world = data.get("world") or (None, None)
        return data["grid"], data.get("entities", []), world[1]

    def check_functionality(args):
        grid, entities, dimension = source(args)
        return functionality(grid, entities, args, dimension)

    def analyze_room_layout(args):
        grid, entities, _ = source(args)
        return layout(grid, entities, args)

    def check_sightlines(args):
        grid, entities, _ = source(args)
        return sightlines(grid, entities, args)

    def analyze_furniture(args):
        grid, entities, _ = source(args)
        return furniture(grid, entities, args)

    xyz = server.XYZ
    region = {"from": xyz, "to": xyz, "scene_id": {"type": "string"}}
    where = " Read-only. Give world from/to including floor, roof and a margin, or a simulate_build scene_id."
    specs = [
        (check_functionality,
         "Can the usable blocks be used: chest and shulker lids, bed halves and headroom, door halves and approaches, "
         "stations, enchanting power, and whether a player can stand within reach (and walk there from start). "
         "Hard failures are separate from advisories." + where,
         {**region, "start": {**xyz, "description": "Feet cell to test walking access from."},
          "targets": {"type": "array", "items": xyz, "maxItems": 256, "description": "Only check these; a non-usable target fails."},
          "kinds": {"type": "array", "items": {"type": "string", "enum": list(KINDS)}},
          "min_enchant_power": {"type": "integer", "minimum": 0, "maximum": 15,
                                "description": "Makes lower bookshelf power a hard failure."},
          "reach": {"type": "number", "minimum": 1, "maximum": 8, "default": 4.5}}),
        (analyze_room_layout,
         "Room-by-room circulation and privacy: sealed areas, blocked door approaches, one-cell chokepoints, crowding, "
         "bedrooms used as through rooms or opening outside." + where,
         dict(region)),
        (check_sightlines,
         "Line-of-sight checks with expectations (visible or hidden, required or advisory), window view depth, "
         "and whether beds can be seen through glazing from outside." + where,
         {**region,
          "checks": {"type": "array", "maxItems": 128, "items": server._schema({
              "eye": {**xyz, "description": "Feet cell of the viewer; eyes are 1.62 above."}, "target": xyz,
              "expect": {"type": "string", "enum": ["visible", "hidden"], "default": "visible"},
              "required": {"type": "boolean", "default": True, "description": "false makes a mismatch advisory."},
              "name": {"type": "string"}}, ["eye", "target"])},
          "windows": {"type": "boolean", "default": True},
          "privacy": {"type": "boolean", "default": True},
          "view_depth": {"type": "integer", "minimum": 1, "maximum": 64, "default": 6}}),
        (analyze_furniture,
         "Furniture review: seat and front-face orientation, chairs vs tables, repeated runs, squeezes, pieces against "
         "windows or in doorways, and optional view from every seat to a focus cell." + where,
         {**region, "focus": {**xyz, "description": "Cell the seats should look at, e.g. a screen or fireplace."},
          "max_run": {"type": "integer", "minimum": 2, "maximum": 64, "default": 4}}),
    ]

    def make(fn):
        def handle(args):
            try:
                result = fn(args)
            except (server.ModError, server.ToolInput):
                raise
            except (ValueError, TypeError, KeyError) as exc:
                raise server.ToolInput(str(exc)) from exc
            return json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        return handle

    return [dict(name=fn.__name__, description=text, handler=make(fn), inputSchema=server._schema(props_))
            for fn, text, props_ in specs]
