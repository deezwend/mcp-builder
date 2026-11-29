"""Turns solid shapes into blocks, using stairs and slabs where a shape only fills part of a block.

Every block is judged as eight half-size cubes. The block whose filled cubes match best is chosen:
full (8), inner corner stair (7), straight stair (6), outer corner stair (5), top or bottom slab (4)
or nothing. The stair patterns come from the game (blockdata.json), and stair corner shapes are derived
from the neighbouring stairs by the same rule the game uses, so what is chosen is what stays.

Upright surfaces (round towers, drums) stay in full blocks: Minecraft has no vertical slab.

Things thinner than half a block (railings, columns, window bars) cannot be sampled this way; add them
with post(), rail() and pane().
"""
from __future__ import annotations

import json
from pathlib import Path

from . import materials

DATA = json.loads((Path(__file__).with_name("blockdata.json")).read_text(encoding="utf-8"))
STAIR = {tuple(key.split(",")): mask for key, mask in DATA["stairs"].items()}

BOTTOM = 0x0F
TOP = 0xF0
FACINGS = ("north", "south", "west", "east")
STEP = {"north": (0, 0, -1), "south": (0, 0, 1), "west": (-1, 0, 0), "east": (1, 0, 0)}
OPPOSITE = {"north": "south", "south": "north", "west": "east", "east": "west"}
COUNTER_CLOCKWISE = {"north": "west", "west": "south", "south": "east", "east": "north"}
SAMPLES = (0.125, 0.375, 0.625, 0.875)


def bits(mask: int) -> int:
    return bin(mask).count("1")


def stair_shape(cell, facing, half, stairs: dict) -> str:
    """The game's StairBlock.getStairsShape over a {pos: (facing, half)} map."""
    def at(direction):
        dx, _, dz = STEP[direction]
        return stairs.get((cell[0] + dx, cell[1], cell[2] + dz))

    def free(direction):
        other = at(direction)
        return other is None or other != (facing, half)

    def axis(direction):
        return "z" if direction in ("north", "south") else "x"

    behind = at(facing)
    if behind and behind[1] == half and axis(behind[0]) != axis(facing) and free(OPPOSITE[behind[0]]):
        return "outer_left" if behind[0] == COUNTER_CLOCKWISE[facing] else "outer_right"
    front = at(OPPOSITE[facing])
    if front and front[1] == half and axis(front[0]) != axis(facing) and free(front[0]):
        return "inner_left" if front[0] == COUNTER_CLOCKWISE[facing] else "inner_right"
    return "straight"


class Block:
    """One compiled cell. kind: full, slab or stairs; wanted is the sampled octant pattern."""

    def __init__(self, kind, material, wanted, facing=None, half=None, shape=None):
        self.kind, self.material, self.wanted = kind, material, wanted
        self.facing, self.half, self.shape = facing, half, shape

    def mask(self) -> int:
        if self.kind == "full":
            return 0xFF
        if self.kind == "slab":
            return BOTTOM if self.half == "bottom" else TOP
        return STAIR[(self.facing, self.half, self.shape or "straight")]


class Model:
    """Layers of shapes plus thin elements. Later layers paint over earlier ones; carve() removes."""

    def __init__(self):
        self.layers = []          # (shape or None for carving, material, label)
        self.thin = {}            # cell -> block state string
        self.blocks = {}          # filled by compile(): cell -> Block
        self.dropped = {}         # sampled cells that ended up empty: cell -> octant pattern

    def add(self, shape, material, label="solid"):
        materials.parse(material)  # fail early on a typo
        self.layers.append((shape, material, label, False))
        return self

    def carve(self, shape):
        self.layers.append((shape, None, "air", True))
        return self

    # ---- thin elements: given block by block, never sampled ----
    def put(self, x, y, z, state):
        self.thin[(x, y, z)] = state if ":" in state else "minecraft:" + state
        return self

    def post(self, x, z, y0, y1, state):
        """A column of walls, fences or chains: slender pillars and mullions."""
        for y in range(y0, y1 + 1):
            self.put(x, y, z, state)
        return self

    def rail(self, points, state):
        """A fence, wall or bar line through cell positions, joined along x then z."""
        for (ax, ay, az), (bx, by, bz) in zip(points, points[1:]):
            x, z = ax, az
            self.put(x, ay, z, state)
            while x != bx:
                x += 1 if bx > x else -1
                self.put(x, ay, z, state)
            while z != bz:
                z += 1 if bz > z else -1
                self.put(x, ay, z, state)
        return self

    def pane(self, x0, y0, z0, x1, y1, z1, state="minecraft:glass_pane"):
        """Cells (inclusive) filled with panes or bars: window glazing."""
        for x in range(min(x0, x1), max(x0, x1) + 1):
            for y in range(min(y0, y1), max(y0, y1) + 1):
                for z in range(min(z0, z1), max(z0, z1) + 1):
                    self.put(x, y, z, state)
        return self

    # ---- compiling ----
    def sample(self):
        """cell -> (octant pattern, material). Cells with no filled octant are left out."""
        cells = {}
        for shape, material, _label, carving in self.layers:
            lo = [int(v // 1) for v in shape.lo]
            hi = [int(-(-v // 1)) for v in shape.hi]
            if carving:
                targets = [c for c in cells
                           if all(lo[i] <= c[i] < max(hi[i], lo[i] + 1) for i in range(3))]
            else:
                targets = [(x, y, z) for x in range(lo[0], hi[0]) for y in range(lo[1], hi[1])
                           for z in range(lo[2], hi[2])]
            for cell in targets:
                mask = self._coverage(shape, cell)
                if not mask:
                    continue
                if carving:
                    old, mat = cells[cell]
                    if old & ~mask:
                        cells[cell] = (old & ~mask, mat)
                    else:
                        del cells[cell]
                else:
                    old, mat = cells.get(cell, (0, material))
                    # The newer layer names the material unless it only grazes the block.
                    cells[cell] = (old | mask, material if bits(mask) >= 2 or not old else mat)
        return cells

    @staticmethod
    def _coverage(shape, cell) -> int:
        """Octants at least half inside the shape, judged by 8 points each."""
        x, y, z = cell
        mask = 0
        for i in range(8):
            ox, oy, oz = i & 1, i >> 2 & 1, i >> 1 & 1
            hits = 0
            for sx in SAMPLES[2 * ox:2 * ox + 2]:
                for sy in SAMPLES[2 * oy:2 * oy + 2]:
                    for sz in SAMPLES[2 * oz:2 * oz + 2]:
                        hits += shape.contains(x + sx, y + sy, z + sz)
            if hits >= 4:
                mask |= 1 << i
        return mask

    def compile(self, passes: int = 4):
        cells = self.sample()
        blocks = {}
        self.dropped = {}
        for cell, (wanted, material) in cells.items():
            block = self._first_choice(wanted, materials.parse(material), material)
            if block:
                blocks[cell] = block
            else:
                self.dropped[cell] = wanted
        self._settle_stairs(blocks, passes)
        self.blocks = blocks
        return blocks

    @staticmethod
    def _options(family):
        """(kind, facing, half, mask, preference). A lower preference wins a tie."""
        options = [("none", None, None, 0x00, 3.5), ("full", None, None, 0xFF, 1)]
        if family.get("slab"):
            options += [("slab", None, "bottom", BOTTOM, 2), ("slab", None, "top", TOP, 3)]
        if family.get("stairs"):
            for facing in FACINGS:
                for half in ("bottom", "top"):
                    options.append(("stairs", facing, half, STAIR[(facing, half, "straight")], 4))
        return options

    def _first_choice(self, wanted, family, material):
        # The same outline below and above is an upright surface. There is no vertical slab, and faking
        # one with flat slabs or stairs stripes the wall, so such a cell is whole or empty.
        if wanted & BOTTOM == wanted >> 4:
            return Block("full", material, wanted) if bits(wanted) >= 4 else None
        best = None
        candidates = self._options(family)
        if family.get("stairs"):
            # Corner patterns get their shape from the neighbours later.
            for (facing, half, shape), mask in STAIR.items():
                if shape != "straight":
                    candidates.append(("stairs", facing, half, mask, 5, shape))
        for option in candidates:
            kind, facing, half, mask, preference = option[:5]
            score = (bits(mask ^ wanted), preference)
            if best is None or score < best[0]:
                best = (score, kind, facing, half, option[5] if len(option) > 5 else None)
        _, kind, facing, half, shape = best
        if kind == "none":
            return None
        if kind == "stairs" and shape is None:
            shape = "straight"
        return Block(kind, material, wanted, facing, half, shape)

    def _settle_stairs(self, blocks, passes):
        """Pick every stair's facing and half again until the shapes the game will derive from the
        neighbours match the wanted patterns as well as they can."""
        stairs = {c: (b.facing, b.half) for c, b in blocks.items() if b.kind == "stairs"}
        order = sorted(stairs)
        for _ in range(passes):
            changed = False
            for cell in order:
                block = blocks.get(cell)
                if block is None or cell not in stairs:
                    continue
                best = None
                for facing in FACINGS:
                    for half in ("bottom", "top"):
                        trial = dict(stairs)
                        trial[cell] = (facing, half)
                        error = self._local_error(cell, blocks, trial)
                        score = (error, (facing, half) != stairs[cell], facing, half)
                        if best is None or score < best:
                            best = score
                _, differs, facing, half = best
                if differs:
                    stairs[cell] = (facing, half)
                    changed = True
            if not changed:
                break
        for cell, (facing, half) in stairs.items():
            block = blocks[cell]
            block.facing, block.half = facing, half
            block.shape = stair_shape(cell, facing, half, stairs)

    @staticmethod
    def _local_error(cell, blocks, stairs) -> int:
        """Mismatch of this stair and the stairs beside it, whose shapes depend on it."""
        total = 0
        for dx, dz in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)):
            other = (cell[0] + dx, cell[1], cell[2] + dz)
            if other in stairs:
                facing, half = stairs[other]
                total += bits(STAIR[(facing, half, stair_shape(other, facing, half, stairs))] ^ blocks[other].wanted)
        return total

    def states(self) -> dict:
        """cell -> block state string. Stair shape and fence connections are left for the mod."""
        if not self.blocks and self.layers:
            self.compile()
        out = {}
        for cell, block in self.blocks.items():
            family = materials.parse(block.material)
            name = materials.pick(family, block.material, cell)
            if block.kind == "full":
                out[cell] = "minecraft:" + name["full"]
            elif block.kind == "slab":
                out[cell] = f"minecraft:{name['slab']}[type={block.half}]"
            else:
                out[cell] = f"minecraft:{name['stairs']}[facing={block.facing},half={block.half}]"
        out.update(self.thin)
        return out

    def report(self) -> dict:
        """How faithful the result is: mismatched octants per kind of block."""
        kinds, wrong, total = {}, 0, 0
        for block in self.blocks.values():
            kinds[block.kind] = kinds.get(block.kind, 0) + 1
            wrong += bits(block.mask() ^ block.wanted)
            total += max(bits(block.wanted), 1)
        lost = sum(bits(wanted) for wanted in self.dropped.values())
        wrong += lost
        total += lost
        return {"blocks": len(self.blocks) + len(self.thin), "kinds": kinds, "thin": len(self.thin),
                "mismatched_octants": wrong, "fit": round(1 - wrong / total, 4) if total else 1.0}
