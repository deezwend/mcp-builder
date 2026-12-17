"""Static item-transport graph over scanned block states. Pure: no I/O, no game calls.

Edges describe what the block layout permits at the instant of the scan. Item filters, redstone timing,
water streams and plugin behaviour are not modelled; callers must report that.
"""
from __future__ import annotations

from collections import defaultdict, deque

DIR = {"down": (0, -1, 0), "up": (0, 1, 0), "north": (0, 0, -1),
       "south": (0, 0, 1), "west": (-1, 0, 0), "east": (1, 0, 0)}
AIR = {"air", "cave_air"}
CONTAINERS = {"chest", "trapped_chest", "barrel", "hopper", "dropper", "dispenser", "furnace", "blast_furnace",
              "smoker", "brewing_stand", "crafter", "chiseled_bookshelf", "composter", "jukebox", "decorated_pot"}
FURNACES = {"furnace", "blast_furnace", "smoker"}
DESTROYS = {"lava", "fire", "soul_fire", "cactus"}
TRANSPORT = {"hopper", "dropper", "dispenser", "crafter"}
MAX_FALL = 64

# How much an edge can be trusted, best first. A path is as good as its worst edge.
RANK = {"open": 0, "conditional": 1, "estimate": 2, "locked": 3}


def parse(state):
    ident, _, rest = state.partition("[")
    props = {}
    for part in rest.rstrip("]").split(","):
        if "=" in part:
            k, _, v = part.partition("=")
            props[k] = v
    return ident.removeprefix("minecraft:"), props


def add(p, d):
    return (p[0] + d[0], p[1] + d[1], p[2] + d[2])


def is_container(n):
    return n in CONTAINERS or n.endswith(("shulker_box", "copper_chest"))


def is_chest(n):
    return n in ("chest", "trapped_chest") or (n.endswith("copper_chest") and n != "ender_chest")


def chest_partner(p, state):
    """Position of the other half of a double chest, or None."""
    n, props = parse(state)
    kind, facing = props.get("type"), props.get("facing")
    if not is_chest(n) or kind not in ("left", "right") or facing not in ("north", "east", "south", "west"):
        return None
    ring = ["north", "east", "south", "west"]
    return add(p, DIR[ring[(ring.index(facing) + (1 if kind == "left" else -1)) % 4]])


def output_direction(n, props):
    if n == "crafter":
        return DIR.get(props.get("orientation", "").split("_")[0])
    return DIR.get(props.get("facing", "down" if n == "hopper" else ""))


def locked(n, props):
    return n == "hopper" and props.get("enabled") == "false"


class Graph:
    def __init__(self, grid):
        self.grid = grid
        self.edges = []          # dict(src, dst, via, quality, note)
        self.ends = defaultdict(list)  # pos -> reasons items stop or escape there
        self.out = defaultdict(list)
        self.into = defaultdict(list)
        self.nodes = {}
        for p, s in grid.items():
            n, props = parse(s)
            if is_container(n):
                self.nodes[p] = (n, props)
        seen = set()
        for p, (n, props) in self.nodes.items():
            partner = chest_partner(p, grid[p])
            if partner in self.nodes and self.nodes[partner][0] == n and frozenset((p, partner)) not in seen:
                seen.add(frozenset((p, partner)))
                self._edge(p, partner, "double_chest", "open")
                self._edge(partner, p, "double_chest", "open")
            if n in TRANSPORT:
                self._outgoing(p, n, props)
            if n == "hopper":
                above = add(p, DIR["up"])
                if above not in grid:
                    self.ends[p].append(dict(kind="leaves_box", at=list(above), side="input"))
                elif above in self.nodes:
                    self._edge(above, p, "hopper_pull", "locked" if locked(n, props) else "open",
                               "output slots only" if self.nodes[above][0] in FURNACES else None)

    def _edge(self, src, dst, via, quality, note=None):
        e = dict(src=src, dst=dst, via=via, quality=quality)
        if note:
            e["note"] = note
        self.edges.append(e)
        self.out[src].append(e)
        self.into[dst].append(e)

    def _outgoing(self, p, n, props):
        d = output_direction(n, props)
        if d is None:
            self.ends[p].append(dict(kind="unknown_facing"))
            return
        q = add(p, d)
        if q not in self.grid:
            self.ends[p].append(dict(kind="leaves_box", at=list(q), side="output"))
            return
        target = self.nodes.get(q)
        if n == "hopper":
            if target is None:
                self.ends[p].append(dict(kind="no_container_at_output", at=list(q), block=self.grid[q]))
                return
            tn = target[0]
            note = None
            if tn in FURNACES:
                note = "top push fills the input slot" if d == DIR["down"] else "side push fills the fuel slot"
            elif tn == "composter":
                if d != DIR["down"]:
                    self.ends[p].append(dict(kind="composter_needs_top_input", at=list(q)))
                    return
                note = "compostable items only"
            elif tn == "jukebox":
                note = "music discs only"
            self._edge(p, q, "hopper_push", "locked" if locked(n, props) else "open", note)
        elif n == "dispenser":
            self.ends[p].append(dict(kind="dispenses", at=list(q), note="uses or ejects items on a redstone pulse"))
            self._fall(p, q)
        elif target is not None and target[0] not in ("composter", "jukebox"):
            self._edge(p, q, n + "_transfer", "conditional", "needs a redstone pulse")
        else:
            self.ends[p].append(dict(kind="ejects", at=list(q), note="drops an item entity on a redstone pulse"))
            self._fall(p, q)

    def _fall(self, src, q):
        """Straight-down estimate for an ejected item entity. Ignores velocity, water and partial shapes."""
        for _ in range(MAX_FALL):
            if q not in self.grid:
                self.ends[src].append(dict(kind="leaves_box", at=list(q), side="drop"))
                return
            n, _props = parse(self.grid[q])
            if n == "hopper":
                if q != src:
                    self._edge(src, q, "drop", "locked" if locked(n, _props) else "estimate",
                               "assumes the item falls straight down")
                return
            if n in DESTROYS:
                self.ends[src].append(dict(kind="drop_destroyed", at=list(q), block=n))
                return
            if n in ("water", "bubble_column"):
                self.ends[src].append(dict(kind="drop_into_water", at=list(q), note="water transport is not modelled"))
                return
            if n not in AIR:
                self.ends[src].append(dict(kind="drop_lands", at=list(q), block=self.grid[q]))
                return
            q = add(q, DIR["down"])
        self.ends[src].append(dict(kind="drop_untracked", note=f"no landing within {MAX_FALL} blocks"))

    def reach(self, start, reverse=False):
        """Best-quality path from start to every reachable node: {pos: (quality, [edges])}."""
        best = {start: ("open", [])}
        # One BFS per quality ceiling gives the shortest path among the most trustworthy ones.
        for ceiling in sorted(RANK, key=RANK.get):
            seen = {start: []}
            queue = deque([start])
            while queue:
                p = queue.popleft()
                for e in (self.into if reverse else self.out).get(p, ()):
                    q = e["src"] if reverse else e["dst"]
                    if q in seen or RANK[e["quality"]] > RANK[ceiling]:
                        continue
                    seen[q] = seen[p] + [e]
                    queue.append(q)
            for q, path in seen.items():
                best.setdefault(q, (ceiling, path))
        return best

    def cycles(self):
        """Strongly connected groups of two or more cells that are not just one double chest."""
        edges = defaultdict(list)
        canon = {}
        for p in self.nodes:
            partner = chest_partner(p, self.grid[p])
            canon[p] = min(p, partner) if partner in self.nodes else p
        for e in self.edges:
            a, b = canon[e["src"]], canon[e["dst"]]
            if a != b and e["via"] != "drop":
                edges[a].append(b)
        order, seen = [], set()
        for root in set(canon.values()):
            if root in seen:
                continue
            seen.add(root)
            stack = [(root, iter(edges.get(root, ())))]
            while stack:
                p, it = stack[-1]
                for q in it:
                    if q not in seen:
                        seen.add(q)
                        stack.append((q, iter(edges.get(q, ()))))
                        break
                else:
                    stack.pop()
                    order.append(p)
        back = defaultdict(list)
        for a, targets in edges.items():
            for b in targets:
                back[b].append(a)
        groups, assigned = [], set()
        for root in reversed(order):
            if root in assigned:
                continue
            group, todo = [], [root]
            assigned.add(root)
            while todo:
                p = todo.pop()
                group.append(p)
                for q in back.get(p, ()):
                    if q not in assigned:
                        assigned.add(q)
                        todo.append(q)
            if len(group) > 1:
                groups.append(sorted(group))
        return sorted(groups)


def power_candidates(grid, p):
    """Adjacent blocks that look able to lock a hopper. Candidates only, not a redstone solve."""
    found = []
    for face, d in DIR.items():
        q = add(p, d)
        s = grid.get(q)
        if s is None:
            continue
        n, props = parse(s)
        on = props.get("powered") == "true"
        if (n == "redstone_block"
                or n in ("redstone_torch", "redstone_wall_torch") and props.get("lit") == "true"
                or n == "redstone_wire" and props.get("power", "0") != "0"
                or n in ("repeater", "comparator", "observer", "lever") and on
                or n.endswith(("_button", "_pressure_plate")) and (on or props.get("power", "0") != "0")):
            found.append(dict(side=face, pos=list(q), state=s))
    return found
