"""
Building knowledge for mcpbuilder-hermes: orientation notes per block family,
a design guide, blueprint/region rendering with direction arrows and a lint
pass that catches the mistakes LLMs usually make (backwards stairs, blocked
doors, unsupported torches, dark interiors).

Everything here works on plain {(x, y, z): "minecraft:id[props]"} grids, so it
runs without the game (blueprints) and on scans of the real world alike.

Compass convention used everywhere (blueprints, maps, arrows):
  top row = north (-z), bottom = south (+z), left = west (-x), right = east (+x).
"""

from __future__ import annotations

from collections import deque

DIRS = {
    "north": (0, 0, -1),
    "south": (0, 0, 1),
    "west": (-1, 0, 0),
    "east": (1, 0, 0),
    "up": (0, 1, 0),
    "down": (0, -1, 0),
}
OPPOSITE = {"north": "south", "south": "north", "east": "west", "west": "east", "up": "down", "down": "up"}
ARROW = {"north": "^", "south": "v", "east": ">", "west": "<", "up": "+", "down": "-"}
AIR_IDS = {"minecraft:air", "minecraft:cave_air", "minecraft:void_air"}


def parse_state(state: str) -> tuple[str, dict]:
    state = (state or "").strip()
    if "[" not in state:
        return state, {}
    ident, _, rest = state.partition("[")
    props = {}
    for part in rest.rstrip("]").split(","):
        if part.strip():
            k, _, v = part.partition("=")
            props[k.strip()] = v.strip()
    return ident.strip(), props


def format_state(ident: str, props: dict) -> str:
    if not props:
        return ident
    joined = ",".join(f"{k}={v}" for k, v in props.items())
    return f"{ident}[{joined}]"


def _name(ident: str) -> str:
    return ident.split(":", 1)[-1]


# --------------------------------------------------------------------------- #
# orientation notes
# --------------------------------------------------------------------------- #
WALL_ATTACHED = ("wall_torch", "ladder", "wall_sign", "wall_hanging_sign", "wall_banner",
                 "wall_head", "wall_skull", "tripwire_hook", "wall_fan")
FRONT_FACING = ("furnace", "smoker", "blast_furnace", "chest", "barrel", "dispenser", "dropper",
                "observer", "lectern", "loom", "stonecutter", "beehive", "bee_nest", "carved_pumpkin",
                "jack_o_lantern", "crafter", "chiseled_bookshelf", "decorated_pot", "piston",
                "grindstone", "anvil", "smithing_table", "cartography_table", "vault", "trial_spawner")


def family(ident: str) -> str:
    n = _name(ident)
    if n.endswith("_stairs"):
        return "stairs"
    if n.endswith("_trapdoor"):
        return "trapdoor"
    if n.endswith("_door"):
        return "door"
    if n.endswith("_fence_gate"):
        return "fence_gate"
    if n.endswith("_fence"):
        return "fence"
    if n.endswith("_wall"):
        return "wall"
    if n.endswith("_pane") or n == "iron_bars":
        return "pane"
    if n.endswith("_bed"):
        return "bed"
    if n.endswith("_slab"):
        return "slab"
    if any(n.endswith(w) or n == w for w in WALL_ATTACHED):
        return "wall_attached"
    if n.endswith("_button") or n == "lever" or n.endswith("grindstone"):
        return "face_attached"
    if n in ("lantern", "soul_lantern") or n.endswith("_lantern") and n not in FULL_LANTERNS:
        return "lantern"
    if n.endswith("_sign") or n.endswith("_banner") or n.endswith("_head") or n.endswith("_skull"):
        return "rotation16"
    if any(n.endswith(f) for f in FRONT_FACING):
        return "front"
    if n.endswith("_log") or n.endswith("_wood") or n.endswith("_stem") or n.endswith("_hyphae") \
            or n.endswith("pillar") or n in ("hay_block", "bone_block", "basalt", "polished_basalt", "chain",
                                             "bamboo_block", "stripped_bamboo_block", "muddy_mangrove_roots"):
        return "axis"
    return ""


ORIENTATION_NOTES = {
    "stairs": (
        "STAIRS: facing = the direction you walk UP the step; the tall back half sits on the facing side. "
        "A staircase climbing south is a diagonal of stairs[facing=south], each one 1 block south and 1 up. "
        "Roof: the slope on the NORTH side of a ridge uses facing=south (it climbs toward the ridge), "
        "the south slope facing=north, east slope facing=west, west slope facing=east. "
        "half=top = upside-down stair (eaves, ceiling trim, the underside of a staircase). "
        "As a chair the back rest is on the facing side, so a chair whose sitter looks south uses facing=north; "
        "a seat that should look toward X uses facing = the opposite of the direction to X. "
        "Leave shape out; auto_connect computes corners."
    ),
    "door": (
        "DOOR: facing = the direction you walk when going IN through it from where you stand; "
        "a front door in the north wall, entered from outside, uses facing=south. "
        "Place only the lower half (the upper half is added). hinge=left|right picks the side it swings on. "
        "Keep the cells directly in front of and behind the door free (2 high)."
    ),
    "trapdoor": (
        "TRAPDOOR: half=top is a thin panel at the top of the block (table tops, ledges, ceilings), "
        "half=bottom at the bottom (floor hatches). open=true turns it into a thin vertical panel on the side "
        "opposite to facing: open trapdoors with facing=south stand against the NORTH edge of their cell "
        "(shutters, cabinet fronts, sofa armrests)."
    ),
    "fence_gate": (
        "FENCE GATE: facing = the direction you walk through it (perpendicular to the fence line: an east-west "
        "fence uses facing=north or south). in_wall=true is computed automatically beside walls."
    ),
    "fence": "FENCE: north/south/east/west connections are computed automatically by auto_connect; omit them when placing.",
    "wall": "WALL: north/south/east/west (none|low|tall) and up are computed automatically by auto_connect; omit them when placing.",
    "pane": "GLASS PANE / IRON BARS: north/south/east/west connections are computed automatically by auto_connect; omit them when placing.",
    "bed": (
        "BED: facing = direction from the foot to the head. Place only the foot; the head is added on the "
        "facing side, so that cell must be free. Put the head against a wall."
    ),
    "slab": (
        "SLAB: type=bottom (lower half), top (upper half, flush with full blocks for ceilings/floors), double (full block). "
        "Do NOT place floor-standing blocks (fences, torches, doors, beds, furniture) on type=bottom — they float 0.5 blocks "
        "in midair; use type=top or double."
    ),
    "wall_attached": (
        "WALL-MOUNTED (wall_torch, ladder, wall signs/banners/heads, tripwire_hook): facing points AWAY from the "
        "wall it hangs on. A torch on the inside of a north wall uses facing=south. The block behind it "
        "(opposite to facing) must be solid."
    ),
    "face_attached": (
        "BUTTON/LEVER: face=floor|wall|ceiling; for face=wall, facing points away from the wall like a wall torch."
    ),
    "lantern": "LANTERN: hanging=true hangs from the block above (or a chain), hanging=false stands on the block below.",
    "rotation16": (
        "STANDING SIGN/BANNER/HEAD: rotation 0..15 instead of facing; 0 = text/front faces south, 4 = west, "
        "8 = north, 12 = east. Wall versions (wall_sign, wall_banner, wall_head) use facing like wall torches."
    ),
    "front": (
        "FRONT-FACING (furnace, chest, barrel, smoker, lectern, ...): facing = the direction the front/opening "
        "looks toward. A chest against the north wall whose lid faces into the room uses facing=south. "
        "Barrels also accept up/down."
    ),
    "axis": "PILLAR (logs, stems, basalt, chains, hay): axis=y vertical, x runs east-west, z runs north-south.",
}


def orientation_note(ident: str) -> str | None:
    return ORIENTATION_NOTES.get(family(ident))


# --------------------------------------------------------------------------- #
# design guide
# --------------------------------------------------------------------------- #
GUIDE = {
    "overview": """\
DESIGN GUIDE (topics: overview, compass, stairs, roofs, windows, interior, furniture, lighting, materials)
1. Plan on a compass map: top row = north, right = east. Get the build rotation from status;
   it turns the whole design (blocks and facings) toward the player.
2. Build in this order: foundation -> walls/floors -> roof -> openings (doors, windows) ->
   interior -> lighting -> details. Separate calls make mistakes easy to undo.
3. Before building a blueprint, run preview: it draws every layer with arrows for directional
   blocks and lists problems (backwards stairs, blocked doors, dark spots).
4. After building, run check on the region.""",
    "compass": """\
COMPASS / BLUEPRINT FRAME
- A blueprint layer is a top-down map: row 0 is the NORTH edge (-z), the last row is SOUTH (+z);
  character 0 is the WEST edge (-x), the last character is EAST (+x).
- facing=north points up on the map, south down, east right, west left.
- The player stands north of the build looking south (rotation none). The status tool returns the
  rotation that turns this frame toward the player's real view; positions and facings rotate together.
- Because the player looks south, the drawing appears mirrored left/right from their eyes. Don't
  try to compensate: design on the compass map and let rotation do the rest.""",
    "stairs": """\
STAIRCASES
- facing = direction you walk UP. Each next step is 1 block further in the facing direction and 1 up.
- Example (climbs south from y=0): (x, 0, 0) stairs[facing=south], (x, 1, 1) stairs[facing=south],
  (x, 2, 2) stairs[facing=south] ... ; put solid blocks or stairs[half=top,facing=north] under each step.
- Headroom: every step needs 2 free blocks above it (3 feels better). Cut the hole in the upper floor
  over the whole run.
- Land on a 1-block flat platform at the top; don't end a staircase in a wall.
- Spiral/turning staircases: each straight run keeps one facing; use a flat landing block at turns.""",
    "roofs": """\
ROOFS
- Gable roof with the ridge running east-west over a house whose walls span z0..z4:
    north slope rows use stairs[facing=south], south slope rows use stairs[facing=north],
    each row 1 block higher and 1 block further in. Ridge = slabs or full blocks.
    layer y+0: row z-1 "sssssss" (overhang), row z5 "nnnnnnn"
    layer y+1: row z0  "sssssss",           row z4 "nnnnnnn"
    layer y+2: row z1  "sssssss",           row z3 "nnnnnnn"
    layer y+3: row z2  "_______" (slab ridge)
  with s = stairs[facing=south], n = stairs[facing=north].
- Ridge north-south: west slope facing=east, east slope facing=west.
- Overhang 1 block past the walls; finish the overhang underside with stairs[half=top] facing outward.
- Close the triangular gable ends with wall material, add a small window or log trim.
- Corners of hip roofs: just place stairs with the right facing; the server makes the corner shapes.""",
    "interior": """\
INTERIOR RULES
- Inner room size at least 5x5, ceiling 3 blocks above the floor (4-5 for halls).
- Give every room one purpose (bedroom, kitchen, living room, storage, library, workshop).
- Keep a 1-2 block wide walkway from every door to every other door and to the stairs.
  Never put anything in the cell directly in front of or behind a door.
- Put furniture against the walls, keep the center open; fill about 30-40% of the floor, not more.
- Group items by function: bed + nightstand + chest; furnace + smoker + counter + barrels; sofa + table.
- Floor material differs from the walls; add a carpet rug under seating groups.
- Windows at 1-2 blocks above the floor, at least one per room.
- Monsters spawn only where block light is 0. Light rooms with a few hidden sources, not with rows of lamps (see lighting).""",
    "furniture": """\
FURNITURE RECIPES (states written for a room whose wall is on the NORTH side; rotate facings for other walls)
- Chair: oak_stairs[facing=north] (back rest on the north, sitter looks south). facing is NOT where the sitter
  looks: for a seat that looks toward X (table, track, stage, view), facing = the opposite of the direction to X.
  A chair west of its table is facing=west. Build results list "seats" with where each sitter looks; compare. Table: oak_fence with
  oak_pressure_plate on top, or spruce_trapdoor[half=top] on the floor cell for a low table.
- Sofa: a row of stairs[facing=north] against the wall, oak_trapdoor[open=true] at both ends as
  arm rests (west end facing=east, east end facing=west).
- Bed: red_bed[facing=north] placed so the head cell (1 block north of the foot) touches the north wall;
  nightstand = barrel[facing=up] or chiseled_bookshelf beside it, lantern on top.
- Kitchen counter along the wall: smoker[facing=south], furnace[facing=south], barrel[facing=south],
  cauldron (water_cauldron[level=3] as sink); top slabs above-head as shelves; stripped logs as counters.
- Cabinets: spruce_trapdoor[open=true,facing=north]-style panels in front of barrels.
- Bookshelf wall: bookshelf / chiseled_bookshelf[facing=south] with a lectern[facing=south] in front.
- Fireplace: campfire in a brick/stone nook 1 block into the wall, chimney of bricks above; no wood
  next to the fire.
- Plants: potted_* blocks on tables and window sills; flower boxes = trapdoors around grass/dirt.
- Storage room: chests/barrels in rows against walls, item frames are entities (use command).""",
    "lighting": """\
LIGHTING
- Light sources: lantern/glowstone/sea_lantern/shroomlight/froglight/jack_o_lantern/campfire 15,
  torch/end_rod 14, soul lantern/soul torch 10, candles 3 per candle (needs lit=true).
- Light drops by 1 per block walked. Monsters spawn only where BLOCK LIGHT IS 0, so one hidden light-15
  source keeps roughly 10 blocks around it safe. Never place lamps on a grid or chase a level like 8.
- Base light is hidden: a froglight/glowstone flush in the ceiling or floor, glowstone or sea_lantern under
  carpet or behind trapdoors, shroomlight in ceilings.
- Visible lanterns and torches are decoration with a purpose: the entrance, above a few tables, one
  chandelier, a pair beside a fireplace. At most about one per 60 floor blocks; leave calm, empty ceiling.""",
    "materials": """\
MATERIALS
- 1 main material, 1-2 accents, 1 trim: e.g. spruce_planks walls, stripped_spruce_log frame, cobblestone
  foundation, dark_oak roof stairs.
- Frame walls with logs at corners and every 4-6 blocks; recess windows by 1 block for depth.
- Foundation of stone 1 block wider than the walls; roof different color from walls.
- Mix textures in large surfaces (stone_bricks + cracked/mossy variants) instead of one flat block.""",
    "windows": """\
WINDOWS & ARCHES
- NEVER put arch stairs or slabs in the same 1-block-thick wall layer as glass: neither glass_pane nor
  full glass seals the empty 1/4 corner inside a stair cell, leaving see-through holes into the room.
- Use the `window` tool (recessed: arch in wall + full glass 1 block inward; protruding: full glazing in
  wall + arch trim 1 block outward), or build both layers explicitly.
- Never mix glass_pane and full glass in the same window opening (causes a jagged depth step).
- Decorative rosettes/cutouts made of stairs or slabs in a 1-block wall need a solid or glass backing
  layer 1 block behind them (or protruding trim 1 block outward) so they do not leave through-holes.""",
}


def design_guide(topic: str | None) -> str:
    topic = (topic or "overview").strip().lower()
    if topic in ("all", "*"):
        return "\n\n".join(GUIDE.values())
    if topic not in GUIDE:
        return f"Unknown topic '{topic}'. Topics: {', '.join(GUIDE)} or all."
    return GUIDE[topic]


# --------------------------------------------------------------------------- #
# block physics heuristics
# --------------------------------------------------------------------------- #
FULL_LANTERNS = ("sea_lantern", "jack_o_lantern")   # full cubes despite the _lantern suffix
NON_FULL_SUFFIXES = (
    "_stairs", "_slab", "_fence", "_fence_gate", "_wall", "_pane", "_door", "_trapdoor", "_torch", "_lantern",
    "_carpet", "_sign", "_banner", "_button", "_pressure_plate", "_bed", "_head", "_skull", "_candle",
    "_sapling", "_flower", "_tulip", "_rail", "_coral", "_coral_fan", "_bars", "_rod", "_vines", "_roots",
    "_mushroom", "_plate", "_hook", "_pot", "_plant", "_bush", "_petals", "_wire", "_chain",
)
NON_FULL_IDS = {
    "torch", "lantern", "soul_lantern", "ladder", "vine", "chain", "lever", "rail", "flower_pot", "cauldron",
    "water_cauldron", "lava_cauldron", "short_grass", "tall_grass", "fern", "large_fern", "dandelion", "poppy",
    "snow", "scaffolding", "campfire", "soul_campfire", "lectern", "anvil", "enchanting_table", "brewing_stand",
    "bell", "grindstone", "stonecutter", "end_rod", "lightning_rod", "candle", "cobweb", "water", "lava",
    "decorated_pot", "hopper", "composter", "conduit", "dragon_egg", "sea_pickle", "turtle_egg", "cake",
    "repeater", "comparator", "redstone_wire", "daylight_detector", "iron_bars", "lily_pad", "kelp",
    "seagrass", "dead_bush", "sugar_cane", "bamboo", "cactus", "sweet_berry_bush", "azalea", "flowering_azalea",
    "big_dripleaf", "small_dripleaf", "spore_blossom", "glow_lichen", "moss_carpet", "pointed_dripstone",
}
TRANSPARENT_SUFFIXES = ("glass", "_leaves", "ice")
LIGHT = {
    "glowstone": 15, "sea_lantern": 15, "shroomlight": 15, "lantern": 15, "jack_o_lantern": 15,
    "campfire": 15, "beacon": 15, "conduit": 15, "ochre_froglight": 15, "verdant_froglight": 15,
    "pearlescent_froglight": 15, "lava": 15, "fire": 15, "end_gateway": 15, "redstone_lamp": 15,
    "torch": 14, "wall_torch": 14, "end_rod": 14, "copper_torch": 14, "copper_wall_torch": 14,
    "soul_lantern": 10, "soul_torch": 10, "soul_wall_torch": 10, "soul_campfire": 10,
    "crying_obsidian": 10, "enchanting_table": 7, "ender_chest": 7, "glow_lichen": 7, "magma_block": 3,
    "sea_pickle": 6, "copper_lantern": 15,
}


def is_air(state: str | None) -> bool:
    return state is None or parse_state(state)[0] in AIR_IDS


def is_full_solid(state: str | None) -> bool:
    """A full, solid cube (supports wall torches, blocks walking)."""
    if is_air(state):
        return False
    ident, props = parse_state(state)
    n = _name(ident)
    if n in FULL_LANTERNS:
        return True
    if n in NON_FULL_IDS or n.endswith(NON_FULL_SUFFIXES):
        return n.endswith("_slab") and props.get("type") == "double"
    return True


def blocks_light(state: str | None) -> bool:
    if not is_full_solid(state):
        return False
    n = _name(parse_state(state)[0])
    return not n.endswith(TRANSPARENT_SUFFIXES)


def light_level(state: str | None) -> int:
    if is_air(state):
        return 0
    ident, props = parse_state(state)
    n = _name(ident)
    if props.get("lit") == "false":
        return 0
    if n == "redstone_lamp" and props.get("lit") != "true":
        return 0
    if n.endswith("_candle") or n == "candle":
        return 3 * int(props.get("candles", "1")) if props.get("lit") == "true" else 0
    if n in LIGHT:
        return LIGHT[n]
    if n.endswith("_lantern") and "soul" not in n:
        return 15
    return 0


# --------------------------------------------------------------------------- #
# grids
# --------------------------------------------------------------------------- #
def blueprint_grid(palette: dict, layers: list) -> dict:
    """Local blueprint -> {(x, y, z): state}; spaces (leave unchanged) are omitted."""
    grid = {}
    for y, layer in enumerate(layers):
        for z, row in enumerate(layer):
            for x, ch in enumerate(row):
                if ch == " ":
                    continue
                state = palette.get(ch)
                if state is not None:
                    grid[(x, y, z)] = state
    return grid


def _add(p, d, k=1):
    return (p[0] + d[0] * k, p[1] + d[1] * k, p[2] + d[2] * k)


def render(grid: dict, origin=(0, 0, 0), max_chars: int = 16000, palette: dict | None = None) -> str:
    """Per-layer compass maps: block characters plus an arrow map for directional blocks.

    palette (char -> state) reuses the blueprint's own characters; otherwise characters are assigned.
    """
    if not grid:
        return "(empty)"
    xs = [p[0] for p in grid]
    ys = [p[1] for p in grid]
    zs = [p[2] for p in grid]
    x0, x1, y0, y1, z0, z1 = min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)
    states = sorted({s for s in grid.values()}, key=lambda s: (not is_air(s), s))
    tok = {}
    if palette:
        for ch, s in palette.items():
            tok.setdefault(s, ch)
    free = iter(c for c in "#=%@$&*+:;ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuwxyz0123456789"
                if c not in tok.values())
    for s in states:
        if s not in tok:
            tok[s] = "." if is_air(s) and "." not in tok.values() else next(free, "?")
    ox, oy, oz = origin
    lines = [
        "compass: top row = north (-z), right = east (+x). Left grid = blocks, right grid = facing arrows "
        "(^ north, v south, > east, < west, + up, - down; stairs: the direction you walk up; o = block without "
        "facing, . = air, blank = left unchanged)."
    ]
    for y in range(y0, y1 + 1):
        lines.append(f"y={oy + y}")
        for z in range(z0, z1 + 1):
            left, right = [], []
            for x in range(x0, x1 + 1):
                s = grid.get((x, y, z))
                if s is None:
                    left.append(" ")
                    right.append(" ")
                    continue
                left.append(tok[s])
                _, props = parse_state(s)
                f = props.get("facing")
                if is_air(s):
                    right.append(".")
                else:
                    right.append(ARROW.get(f, "o") if f else "o")
            lines.append(f"{oz + z:>7} |{''.join(left)}|   |{''.join(right)}|")
        if sum(len(l) + 1 for l in lines) > max_chars:
            lines.append("... truncated (preview a smaller part)")
            break
    lines.append(f"x range {ox + x0}..{ox + x1} (left -> right)")
    lines.append("legend:")
    for s in states:
        lines.append(f"  {tok[s]}  {s}")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# lint
# --------------------------------------------------------------------------- #
def _is_step(state: str | None) -> bool:
    if state is None or is_air(state):
        return False
    ident, props = parse_state(state)
    return family(ident) == "stairs" and props.get("half", "bottom") == "bottom"


def _hits_head(state: str, k: int) -> bool:
    """Would this block, k cells above a stair step, stop a player? A name-based estimate for offline
    previews; the walk tool checks real collision shapes."""
    if is_air(state):
        return False
    if is_full_solid(state):
        return True
    ident, props = parse_state(state)
    fam = family(ident)
    if fam == "trapdoor":
        # Closed at the top it only fills the cell above 0.8125.
        return not (k == 3 and props.get("half") == "top" and props.get("open", "false") != "true")
    return fam in ("slab", "stairs", "fence", "wall") or _name(ident).endswith(("_pane", "_bars"))


def _is_fence_or_wall(state: str | None) -> bool:
    if state is None or is_air(state):
        return False
    return family(parse_state(state)[0]) in ("fence", "wall")


_FLOOR_SUPPORT_NAMES = {
    "torch", "soul_torch", "copper_torch", "redstone_torch",
    "flower_pot", "cauldron", "water_cauldron", "lava_cauldron", "powder_snow_cauldron",
    "crafting_table", "campfire", "soul_campfire", "enchanting_table", "brewing_stand",
    "candle", "cake", "repeater", "comparator", "redstone_wire", "daylight_detector",
    "bell", "scaffolding", "armor_stand",
}


def _needs_full_top_support(ident: str, props: dict) -> bool:
    fam = family(ident)
    n = _name(ident)
    if fam in ("fence", "wall", "fence_gate", "door", "bed", "front"):
        return True
    if fam == "lantern":
        return props.get("hanging", "false") != "true"
    if fam == "face_attached":
        return props.get("face", "floor") == "floor"
    if n in _FLOOR_SUPPORT_NAMES or n.startswith("potted_"):
        return True
    if n.endswith(("_carpet", "_pressure_plate", "_rail", "_candle", "_sapling")):
        return True
    return False


# --------------------------------------------------------------------------- #
# half block gaps. The mod (0.4.0+) decides this from real block shapes; this is the name based
# version for previews and for games still running an older mod. When unsure it changes nothing.
# --------------------------------------------------------------------------- #
_FURNITURE_NAMES = {
    "chest", "trapped_chest", "ender_chest", "barrel", "furnace", "smoker", "blast_furnace", "crafting_table",
    "cartography_table", "fletching_table", "smithing_table", "loom", "bookshelf", "chiseled_bookshelf",
    "note_block", "jukebox", "composter", "beehive", "bee_nest", "dispenser", "dropper", "crafter", "cake",
    "lectern", "enchanting_table", "brewing_stand", "anvil", "chipped_anvil", "damaged_anvil", "stonecutter",
    "grindstone", "cauldron", "water_cauldron", "lava_cauldron", "decorated_pot", "flower_pot", "bell",
    "campfire", "soul_campfire", "hopper", "rail", "powered_rail", "detector_rail", "activator_rail",
}


def _hangs(ident: str, props: dict) -> bool:
    if props.get("hanging") == "true":
        return True
    n = _name(ident)
    return n.endswith("_hanging_sign") and not n.endswith("_wall_hanging_sign")


def _post_kind(state: str | None) -> bool:
    """Walls, fences, panes, bars, vertical chains and rods: the things a ceiling should sit on."""
    if state is None or is_air(state):
        return False
    ident, props = parse_state(state)
    n = _name(ident)
    if family(ident) in ("fence", "wall", "pane") or n.endswith("_bars"):
        return True
    if n.endswith("chain"):
        return props.get("axis", "y") == "y"
    return n.endswith(("end_rod", "lightning_rod")) and props.get("facing", "up") in ("up", "down")


def _is_building_cube(state: str | None) -> bool:
    return is_full_solid(state) and _name(parse_state(state)[0]) not in _FURNITURE_NAMES


def _is_column(grid: dict, p) -> bool:
    """A full block whose four sides are known to be open. Cells the grid does not know count as filled."""
    if not _is_building_cube(grid.get(p)):
        return False
    for side in ("north", "south", "east", "west"):
        other = grid.get(_add(p, DIRS[side]))
        if other is None or _is_building_cube(other):
            return False
    return True


def _stands_on_floor(state: str) -> bool:
    """A thing (not building material, not wall mounted, not hanging) that rests on the block below."""
    ident, props = parse_state(state)
    n = _name(ident)
    fam = family(ident)
    if fam in ("slab", "stairs", "trapdoor", "wall_attached") or _hangs(ident, props):
        return False
    if props.get("half") == "upper" or n in ("vine", "glow_lichen", "sculk_vein", "resin_clump", "fire", "soul_fire", "water", "lava"):
        return False
    if fam == "face_attached":
        return props.get("face", "wall") == "floor"
    if _needs_full_top_support(ident, props) or fam in ("pane", "rotation16"):
        return True
    if n in _FURNITURE_NAMES or n.endswith(("shulker_box", "_rail", "chain", "_bars", "_rod", "_skull", "_head", "_sign", "_banner")):
        return True
    return n in ("snow", "scaffolding", "turtle_egg", "sea_pickle", "torch", "soul_torch")


def gap_findings(grid: dict) -> list[tuple]:
    """(kind, lower, upper, fix_position or None) for every vertical pair that leaves a slit."""
    out = []
    for p, lower in grid.items():
        q = _add(p, DIRS["up"])
        upper = grid.get(q)
        if upper is None or is_air(lower) or is_air(upper):
            continue
        l_id, l_props = parse_state(lower)
        u_id, u_props = parse_state(upper)
        # something hovering over a bottom slab
        if family(l_id) == "slab" and l_props.get("type", "bottom") == "bottom":
            if _stands_on_floor(upper):
                out.append(("hover", p, q, p))
            elif _is_building_cube(upper):
                pillar = _is_column(grid, q) and _is_column(grid, _add(q, DIRS["up"]))
                out.append(("hover", p, q, p if pillar else None))
            continue
        # something ending short of a top slab above it
        if family(u_id) == "slab" and u_props.get("type", "bottom") == "top":
            under = grid.get(_add(p, DIRS["down"]))
            close = (_hangs(l_id, l_props)
                     or (_name(l_id).endswith("chain") and l_props.get("axis", "y") == "y")
                     or (family(l_id) == "door" and l_props.get("half") == "upper")
                     or (_post_kind(lower) and (_post_kind(under) or (under is not None and _is_column(grid, _add(p, DIRS["down"])))))
                     or (_is_column(grid, p) and _is_column(grid, _add(p, DIRS["down"]))))
            if close:
                out.append(("short", p, q, q))
            elif _post_kind(lower) or family(l_id) == "fence_gate":
                out.append(("short", p, q, None))
    return sorted(out)


def close_gaps(grid: dict, origin=(0, 0, 0)) -> tuple[dict, list[str]]:
    """Make the slab of every certain slit double."""
    ox, oy, oz = origin
    fixed = dict(grid)
    fixes: list[str] = []
    for _ in range(4):
        changed = False
        for kind, lower, upper, slab in gap_findings(fixed):
            if slab is None:
                continue
            ident, props = parse_state(fixed[slab])
            if props.get("type") == "double":
                continue
            old = props.get("type", "bottom")
            props["type"] = "double"
            props.pop("waterlogged", None)
            fixed[slab] = format_state(ident, props)
            other = fixed[upper] if kind == "hover" else fixed[lower]
            why = "stood above a gap on it" if kind == "hover" else "ended short under it"
            fixes.append(f"slab at {[ox + slab[0], oy + slab[1], oz + slab[2]]}: type={old} -> double "
                         f"({_name(parse_state(other)[0])} {why})")
            changed = True
        if not changed:
            break
    return fixed, fixes


_LEFT_OF = {"north": "west", "west": "south", "south": "east", "east": "north"}


def door_hinge_findings(grid: dict) -> list[tuple]:
    """(position, wanted hinge) for double doors whose hinges are swapped.

    Same rule as the game: seen along facing, a door with a door on its left hinges on the right. Single doors,
    runs of three and doors facing different ways are left alone."""
    def door(p):
        s = grid.get(p)
        if s is None or is_air(s):
            return None
        ident, props = parse_state(s)
        if family(ident) != "door" or props.get("facing") not in _LEFT_OF:
            return None
        return props

    out = []
    for p in sorted(grid):
        props = door(p)
        if props is None:
            continue
        facing, half = props["facing"], props.get("half", "lower")

        def partner(q):
            other = door(q)
            return other is not None and other["facing"] == facing and other.get("half", "lower") == half

        left = _LEFT_OF[facing]
        has_left = partner(_add(p, DIRS[left]))
        has_right = partner(_add(p, DIRS[OPPOSITE[left]]))
        if has_left == has_right:
            continue
        toward = left if has_left else OPPOSITE[left]
        if partner(_add(p, DIRS[toward], 2)):
            continue
        wanted = "right" if has_left else "left"
        if props.get("hinge", "left") != wanted:
            out.append((p, wanted))
    return out


def pair_doors(grid: dict, origin=(0, 0, 0)) -> tuple[dict, list[str]]:
    ox, oy, oz = origin
    fixed = dict(grid)
    notes = []
    for p, wanted in door_hinge_findings(grid):
        ident, props = parse_state(grid[p])
        props["hinge"] = wanted
        fixed[p] = format_state(ident, props)
        notes.append(f"double door at {[ox + p[0], oy + p[1], oz + p[2]]}: hinge -> {wanted}")
    return fixed, notes


def _perp_dirs(facing: str) -> tuple[str, str]:
    return ("north", "south") if facing in ("east", "west") else ("east", "west")


def _sandwiched_stair_opp(grid: dict, p: tuple[int, int, int], facing: str) -> str | None:
    opp = OPPOSITE[facing]
    pa, pb = _perp_dirs(facing)
    sa = grid.get(_add(p, DIRS[pa]))
    sb = grid.get(_add(p, DIRS[pb]))
    if not (_is_step(sa) and _is_step(sb)):
        return None
    fa = parse_state(sa)[1].get("facing")
    fb = parse_state(sb)[1].get("facing")
    if fa == opp and fb == opp:
        return opp
    return None


# --------------------------------------------------------------------------- #
# stairs that face the wrong way. The mod (0.5.2+) decides this from real block shapes (StairRules); this
# is the name based version for previews and older mods. A cell the grid does not know satisfies nothing.
# --------------------------------------------------------------------------- #
_CERTAIN_DEPTH = 3
_WARN_DEPTH = 2
_HEAD_FREE_SUFFIXES = ("_sign", "_banner", "_button", "torch", "lever", "_carpet", "_pressure_plate", "rail")


def _opens_by_hand(ident: str) -> bool:
    return family(ident) in ("door", "fence_gate") and _name(ident) != "iron_door"


def _clear(s: str | None) -> bool:
    """A player can walk through this cell at foot height: air, something flat on the floor, or a door."""
    if s is None:
        return False
    if is_air(s):
        return True
    ident, _ = parse_state(s)
    return _opens_by_hand(ident) or _name(ident).endswith(("_carpet", "_pressure_plate", "rail"))


def _open_head(s: str | None) -> bool:
    return _clear(s) or (s is not None and _name(parse_state(s)[0]).endswith(_HEAD_FREE_SUFFIXES))


def _floor_top(s: str | None) -> bool:
    if s is None or is_air(s):
        return False
    ident, props = parse_state(s)
    if family(ident) == "slab":
        return props.get("type", "bottom") in ("top", "double")
    if family(ident) == "stairs":
        return props.get("half") == "top"
    return is_full_solid(s)


def _ground(s: str | None) -> bool:
    """Building material solid from the bottom up: not a thin table top, a hedge or furniture."""
    if s is None or not _is_building_cube(s):
        return False
    ident, props = parse_state(s)
    if family(ident) == "slab":
        return props.get("type") == "double"
    return family(ident) not in ("stairs", "trapdoor") and not _name(ident).endswith(("_leaves", "shulker_box"))


def _floor_at(grid, p) -> bool:
    return _clear(grid.get(p)) and _open_head(grid.get(_add(p, DIRS["up"]))) and _floor_top(grid.get(_add(p, DIRS["down"])))


def _high_at(grid, p) -> bool:
    return (_ground(grid.get(p)) and _clear(grid.get(_add(p, DIRS["up"])))
            and _open_head(grid.get(_add(p, DIRS["up"], 2))))


def _bottom_stair(s: str | None) -> str | None:
    """The facing of a right way up stair, else None."""
    if not _is_step(s):
        return None
    facing = parse_state(s)[1].get("facing", "north")
    return facing if facing in _LEFT_OF else None


def _plain_stair(grid, p) -> str | None:
    """Facing of a stair that is, and stays, straight. Corners belong to roofs and turning flights."""
    s = grid.get(p)
    facing = _bottom_stair(s)
    if facing is None or parse_state(s)[1].get("shape", "straight") != "straight":
        return None
    for way in (facing, OPPOSITE[facing]):
        other = _bottom_stair(grid.get(_add(p, DIRS[way])))
        if other is not None and other not in (facing, OPPOSITE[facing]):
            return None
    return facing


def _post_table(grid, p) -> bool:
    low, top = grid.get(p), grid.get(_add(p, DIRS["up"]))
    if low is None or top is None or family(parse_state(low)[0]) != "fence":
        return False
    return _name(parse_state(top)[0]).endswith(("_carpet", "_pressure_plate"))


def _stair_row(grid, p, facing) -> list:
    side = DIRS[_LEFT_OF[facing]]
    first = p
    while _bottom_stair(grid.get(_add(first, side, -1))) == facing:
        first = _add(first, side, -1)
    row = []
    while _bottom_stair(grid.get(first)) == facing:
        row.append(first)
        first = _add(first, side)
    return row


def _armrest(s: str | None) -> bool:
    if s is None:
        return False
    ident, props = parse_state(s)
    return _name(ident).endswith("_wall_sign") or (family(ident) == "trapdoor" and props.get("open") == "true")


def _in_flight(grid, p, facing) -> bool:
    """Part of a diagonal run, in either direction."""
    return any(_bottom_stair(grid.get(_add(_add(p, DIRS[facing], k), DIRS[v]))) == facing
               for k in (1, -1) for v in ("up", "down"))


def _reversed_depth(grid, p, facing) -> int:
    """Raised floor cells behind a stair that would be a step if it faced the other way."""
    up = DIRS["up"]
    if not (_floor_top(grid.get(_add(p, DIRS["down"]))) and _clear(grid.get(_add(p, up)))
            and _open_head(grid.get(_add(p, up, 2))) and _floor_at(grid, _add(p, DIRS[facing]))):
        return 0
    depth = 0
    while depth < _CERTAIN_DEPTH and _high_at(grid, _add(p, DIRS[facing], -(depth + 1))):
        depth += 1
    return depth


def _furniture_around(grid, p, facing) -> bool:
    """A chair on the other side of the raised surface, or more rows of seats behind this one."""
    for k in range(2, 7):
        far = _add(p, DIRS[facing], -k)
        if _bottom_stair(grid.get(far)) == OPPOSITE[facing]:
            return True
        if not _high_at(grid, far):
            break
    return any(_bottom_stair(grid.get(_add(p, DIRS[facing], k))) == facing for k in (2, 3))


def stair_findings(grid: dict) -> list[tuple]:
    """(positions, wanted facing, certain, why) for chairs with their back to a table and for single steps
    or short rows between two floors that face away from the higher one. Same rules as the mod. Diagonal
    flights are handled by the staircase check. Seats, counters, roofs and trim give nothing."""
    out, done = [], set()
    for p in sorted(grid):
        facing = _plain_stair(grid, p)
        if facing is None or p in done or _in_flight(grid, p, facing):
            continue
        behind = _add(p, DIRS[facing])
        if _floor_top(grid.get(_add(p, DIRS["down"]))):
            if _post_table(grid, behind) and not _post_table(grid, _add(p, DIRS[facing], -1)):
                done.add(p)
                out.append(([p], OPPOSITE[facing], True,
                            "a chair with its back rest against the table: the sitter looks away from it"))
                continue
            slab = grid.get(behind)
            if slab is not None and family(parse_state(slab)[0]) == "slab" and parse_state(slab)[1].get("type") == "top" \
                    and _bottom_stair(grid.get(_add(behind, DIRS[facing]))) == OPPOSITE[facing]:
                done.add(p)
                out.append(([p], OPPOSITE[facing], False, "two chairs have their back rests against the same slab table"))
                continue
        row = _stair_row(grid, p, facing)
        done.update(row)
        side = DIRS[_LEFT_OF[facing]]
        if _armrest(grid.get(_add(row[0], side, -1))) or _armrest(grid.get(_add(row[-1], side))):
            continue
        depths = [0 if _in_flight(grid, q, facing) else _reversed_depth(grid, q, facing) for q in row]
        if any(_in_flight(grid, q, facing) for q in row) \
                or any(n and _furniture_around(grid, q, facing) for q, n in zip(row, depths)):
            continue
        wrong = [q for q, n in zip(row, depths) if n >= _WARN_DEPTH]
        if not wrong:
            continue
        certain = all(n >= _CERTAIN_DEPTH and _floor_at(grid, _add(q, DIRS[facing], 2)) for q, n in zip(row, depths))
        out.append((wrong, OPPOSITE[facing], certain,
                    "a step up to a floor one block higher toward " + OPPOSITE[facing] + " faces away from it"))
    return out


def complete_parts(grid: dict, origin=(0, 0, 0)) -> tuple[dict, list[str]]:
    """Air written above a lower door half is room for the upper half. A mod older than 0.5.2 takes it
    literally and leaves half a door, so the upper half is written out."""
    ox, oy, oz = origin
    fixed, notes = dict(grid), []
    for p, s in grid.items():
        if is_air(s):
            continue
        ident, props = parse_state(s)
        q = _add(p, DIRS["up"])
        if family(ident) != "door" or props.get("half", "lower") != "lower" or q not in grid or not is_air(grid[q]):
            continue
        fixed[q] = format_state(ident, {**props, "half": "upper"})
        notes.append(f"door at {[ox + p[0], oy + p[1], oz + p[2]]}: upper half written into the air above it")
    return fixed, notes


def _fence_gate_issue(grid: dict, p: tuple[int, int, int], facing: str) -> tuple[str, str] | None:
    pa, pb = _perp_dirs(facing)
    on_facing = any(_is_fence_or_wall(grid.get(_add(p, DIRS[d]))) for d in (facing, OPPOSITE[facing]))
    on_perp = any(
        (s := grid.get(_add(p, DIRS[d]))) is not None and (_is_fence_or_wall(s) or is_full_solid(s))
        for d in (pa, pb)
    )
    if on_facing and not on_perp:
        return pa, "fence/wall lies along its facing axis"
    return None


def lint(grid: dict, origin=(0, 0, 0), assume_air: bool = False, max_items: int = 30,
         lighting: bool = True) -> list[str]:
    """Find common build mistakes. Positions are reported in world coords (origin + local).

    Cells missing from the grid are unknown and never blamed. assume_air=True (blueprints) lets the
    light estimate treat those cells inside the bounding box as air, since ' ' usually is.
    """
    ox, oy, oz = origin
    out: list[str] = []

    def w(p):
        return [ox + p[0], oy + p[1], oz + p[2]]

    def note(msg):
        if len(out) < max_items:
            out.append(msg)

    backwards: dict[tuple[str, int], list] = {}
    for p, s in grid.items():
        if is_air(s):
            continue
        ident, props = parse_state(s)
        fam = family(ident)
        facing = props.get("facing")
        n = _name(ident)

        if fam == "stairs" and facing in DIRS and props.get("half", "bottom") == "bottom":
            fwd = DIRS[facing]
            up_fwd = _add(_add(p, fwd), DIRS["up"])
            up_back = _add(_add(p, fwd, -1), DIRS["up"])
            nxt_is_step = _is_step(grid.get(up_fwd))
            prv_is_step = _is_step(grid.get(up_back))
            if (prv_is_step and not nxt_is_step) or _top_of_backwards_flight(grid, p, facing):
                backwards.setdefault((facing, p[1]), []).append(p)
            elif _sandwiched_stair_opp(grid, p, facing) is not None:
                note(f"stairs at {w(p)} faces {facing}, opposite to both neighbours in its row; "
                     f"use facing={OPPOSITE[facing]}.")
            if nxt_is_step or prv_is_step:
                for k in (1, 2, 3):
                    above = grid.get(_add(p, DIRS["up"], k))
                    if above is not None and _hits_head(above, k):
                        note(f"stairs at {w(p)}: {above} is {k} block(s) above the step; stairs need 2 free "
                             "blocks and the lowest 0.8 of a third one, or the player cannot get up. (Roofs and domes "
                             "built of stairs are not staircases; walk checks real routes.)")
                        break

        elif fam == "fence_gate" and facing in DIRS:
            issue = _fence_gate_issue(grid, p, facing)
            if issue is not None:
                suggested, reason = issue
                note(f"fence_gate at {w(p)} faces {facing} ({reason}); rotate to facing={suggested}.")
            if props.get("in_wall") == "false":
                pa, pb = _perp_dirs(facing)
                if any((s2 := grid.get(_add(p, DIRS[d]))) and family(parse_state(s2)[0]) == "wall" for d in (pa, pb)):
                    note(f"fence_gate at {w(p)} sits beside a wall with in_wall=false; omit in_wall so auto_connect sets it.")

        elif fam in ("fence", "wall"):
            below = grid.get(_add(p, DIRS["down"]))
            if below is not None and is_air(below):
                h_support = False
                unknown = False
                for d in ("north", "south", "east", "west"):
                    ns = grid.get(_add(p, DIRS[d]))
                    if ns is None:
                        if not assume_air:
                            unknown = True
                        continue
                    if not is_air(ns) and (is_full_solid(ns) or family(parse_state(ns)[0]) in ("fence", "wall", "fence_gate")):
                        h_support = True
                        break
                if not h_support and not unknown:
                    note(f"{n} at {w(p)} floats above air with no bottom or horizontal support.")

        elif fam == "door" and props.get("half", "lower") == "lower" and facing in DIRS:
            below = grid.get(_add(p, DIRS["down"]))
            if below is not None and family(parse_state(below)[0]) == "door" \
                    and parse_state(below)[1].get("half", "lower") == "lower":
                note(f"door at {w(p)} sits on another door: put a door only in its bottom layer; the upper "
                     "half is added automatically (leave the cell above as ' ' or air).")
                continue
            above = grid.get(_add(p, DIRS["up"]))
            if above is not None and not is_air(above) and family(parse_state(above)[0]) != "door":
                note(f"door at {w(p)}: the cell above is {above}; a door needs 2 free blocks.")
            blocked = []
            for side in (facing, OPPOSITE[facing]):
                q = _add(p, DIRS[side])
                for qq in (q, _add(q, DIRS["up"])):
                    s2 = grid.get(qq)
                    if s2 is not None and not is_air(s2) and family(parse_state(s2)[0]) not in ("door",):
                        if is_full_solid(s2) or family(parse_state(s2)[0]) in ("stairs", "slab", "bed", "front"):
                            blocked.append(f"{side} ({s2})")
                            break
            if len(blocked) == 2:
                note(f"door at {w(p)} (facing {facing}) is blocked on both sides: {', '.join(blocked)}. "
                     "It probably sits in a wall that runs the other way: a door in a north/south wall uses "
                     "facing=north/south, in an east/west wall facing=east/west.")
            elif blocked:
                note(f"door at {w(p)} is blocked on its {blocked[0]} side; keep the cells in front of and "
                     "behind a door free (2 high).")

        elif fam == "bed" and facing in DIRS and props.get("part", "foot") == "foot":
            head = _add(p, DIRS[facing])
            hs = grid.get(head)
            if hs is not None and not is_air(hs) and family(parse_state(hs)[0]) != "bed":
                note(f"bed foot at {w(p)} faces {facing} but its head cell {w(head)} holds {hs}.")

        elif fam == "wall_attached" and facing in DIRS:
            back = grid.get(_add(p, DIRS[facing], -1))
            if back is not None and not is_full_solid(back):
                front = grid.get(_add(p, DIRS[facing]))
                hint = ""
                if front is not None and is_full_solid(front):
                    hint = f" The solid block is on the {facing} side: use facing={OPPOSITE[facing]}."
                note(f"{n} at {w(p)} faces {facing}, so it needs a solid block on its {OPPOSITE[facing]} side "
                     f"but finds {back}.{hint}")

        elif n in ("torch", "soul_torch", "copper_torch", "redstone_torch"):
            below = grid.get(_add(p, DIRS["down"]))
            if below is not None and not is_full_solid(below) \
                    and family(parse_state(below)[0]) not in ("slab", "stairs", "fence", "wall"):
                note(f"{n} at {w(p)} stands on {below}; it needs a solid block below (or use a wall_torch).")

        elif fam == "lantern":
            if props.get("hanging") == "true":
                above = grid.get(_add(p, DIRS["up"]))
                if above is not None and is_air(above):
                    note(f"hanging {n} at {w(p)} has air above it; set hanging=false or add a chain/ceiling.")
            else:
                below = grid.get(_add(p, DIRS["down"]))
                if below is not None and is_air(below):
                    above = grid.get(_add(p, DIRS["up"]))
                    hint = " (there is a block above: use hanging=true)" if above and not is_air(above) else ""
                    note(f"{n} at {w(p)} stands on air{hint}.")

    for cells, wanted, certain, why in stair_findings(grid):
        note(f"{len(cells)} stair(s) at {w(cells[0])}: {why}; use facing={wanted}" + ("." if certain else " if that is not meant."))

    for p, wanted in door_hinge_findings(grid):
        note(f"double door at {w(p)} has swapped hinges, so both leaves open into the middle; use hinge={wanted}.")

    for kind, lower, upper, slab in gap_findings(grid):
        remedy = "make that slab type=double." if slab else "change it unless the slit is intended."
        if kind == "hover":
            note(f"{_name(parse_state(grid[upper])[0])} at {w(upper)} sits on bottom slab ({grid[lower]}) and floats "
                 f"0.5 blocks in midair; {remedy}")
        else:
            note(f"{_name(parse_state(grid[lower])[0])} at {w(lower)} ends short of the top slab above it "
                 f"({grid[upper]}), leaving a 0.5 block gap; {remedy}")

    for msg in _window_and_wall_notes(grid, w, assume_air):
        note(msg)

    for (facing, _y), cells in sorted(backwards.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        cells.sort()
        sample = ", ".join(str(w(c)) for c in cells[:3]) + (" ..." if len(cells) > 3 else "")
        out.insert(0, f"{len(cells)} stair(s) facing {facing} at {sample}: the next step up is to the "
                      f"{OPPOSITE[facing]}, so they face backwards. Every step of a staircase or roof slope faces "
                      f"the direction you climb: use facing={OPPOSITE[facing]} for this whole run.")
    del out[max_items:]
    if lighting:
        out += _lighting_notes(grid, w, max(2, max_items - len(out)), assume_air)
    return out


def _is_glass_pane(s: str | None) -> bool:
    if s is None or is_air(s):
        return False
    n = _name(parse_state(s)[0])
    return n.endswith("glass_pane") or n == "iron_bars"


def _is_full_glass(s: str | None) -> bool:
    if s is None or is_air(s):
        return False
    n = _name(parse_state(s)[0])
    return n == "glass" or n.endswith(("_stained_glass", "_tinted_glass"))


def _cell_open(grid: dict, p, assume_air: bool) -> bool:
    s = grid.get(p)
    return is_air(s) if s is not None else assume_air


def _cell_solid_or_frame(grid: dict, p) -> bool:
    s = grid.get(p)
    return s is not None and not is_air(s)


def _window_and_wall_notes(grid: dict, w, assume_air: bool) -> list[str]:
    """Catch 1-block wall arch/glass holes, mixed glass/pane windows, and embedded stair/slab slits."""
    notes: list[str] = []
    mixed_seen: set = set()
    cutout_seen: set = set()
    planes = ((("east", "west"), DIRS["south"]), (("north", "south"), DIRS["east"]))

    for p in sorted(grid):
        s = grid[p]
        if is_air(s):
            continue
        ident, props = parse_state(s)
        fam = family(ident)

        # Rule D: glass_pane horizontally adjacent to a door (panes never connect to doors)
        if _is_glass_pane(s) and _name(ident) != "iron_bars":
            for d_name in ("north", "south", "east", "west"):
                q = _add(p, DIRS[d_name])
                qs = grid.get(q)
                if qs is not None and not is_air(qs):
                    qi, _ = parse_state(qs)
                    if family(qi) == "door":
                        notes.append(
                            f"glass_pane at {w(p)} sits beside a door ({_name(qi)}) at {w(q)}; panes never "
                            "connect to doors and leave a vertical gap. Use full glass or place a full block jamb between them."
                        )
                        break

        # Rule B: mixed glass_pane + full glass in the same window
        if _is_glass_pane(s) and _name(ident) != "iron_bars" and p not in mixed_seen:
            for d in DIRS.values():
                q = _add(p, d)
                qs = grid.get(q)
                if _is_full_glass(qs):
                    mixed_seen.add(p)
                    mixed_seen.add(q)
                    notes.append(
                        f"window at {w(p)} mixes {_name(ident)} with full glass ({_name(parse_state(qs)[0])}) at "
                        f"{w(q)}; use one glass type consistently to avoid a jagged depth step."
                    )
                    break

        # Rule A: glass/pane beside a stair/slab cutout in the same 1-block wall layer
        if _is_glass_pane(s) or _is_full_glass(s):
            for u_dirs, perp in planes:
                if not (_cell_open(grid, _add(p, perp), assume_air)
                        and _cell_open(grid, _add(p, perp, -1), assume_air)):
                    continue
                for d_name in ("up", "down", u_dirs[0], u_dirs[1]):
                    q = _add(p, DIRS[d_name])
                    if q in cutout_seen:
                        continue
                    qs = grid.get(q)
                    if qs is None or is_air(qs):
                        continue
                    qi, qp = parse_state(qs)
                    qf = family(qi)
                    if qf not in ("stairs", "slab"):
                        continue
                    if qf == "slab" and qp.get("type") == "double":
                        continue
                    if not (_cell_open(grid, _add(q, perp), assume_air)
                            and _cell_open(grid, _add(q, perp, -1), assume_air)):
                        continue
                    if qf == "stairs":
                        half = qp.get("half", "bottom")
                        sf = qp.get("facing", "north")
                        if d_name == "up" and half != "bottom":
                            continue
                        if d_name == "down" and half != "top":
                            continue
                        if d_name in u_dirs and sf == OPPOSITE[d_name]:
                            continue
                    cutout_seen.add(q)
                    notes.append(
                        f"window/arch cutout at {w(q)} ({_name(qi)}) sits in the same 1-block wall layer as "
                        f"{_name(ident)} at {w(p)} with no backing; neither panes nor full glass seal a stair/slab "
                        "corner. Use the window tool, put full glass 1 block behind the arch, or move the stairs 1 block outward."
                    )

        # Rule C: non-glass stair/slab embedded in a 1-block wall (rosette/trim leaving through-holes)
        if p not in cutout_seen and fam in ("stairs", "slab") and not (fam == "slab" and props.get("type") == "double"):
            for u_dirs, perp in planes:
                if not (_cell_open(grid, _add(p, perp), assume_air)
                        and _cell_open(grid, _add(p, perp, -1), assume_air)):
                    continue
                up_ok = _cell_solid_or_frame(grid, _add(p, DIRS["up"]))
                down_ok = _cell_solid_or_frame(grid, _add(p, DIRS["down"]))
                side_ok = (_cell_solid_or_frame(grid, _add(p, DIRS[u_dirs[0]]))
                           or _cell_solid_or_frame(grid, _add(p, DIRS[u_dirs[1]])))
                if up_ok and down_ok and side_ok:
                    cutout_seen.add(p)
                    notes.append(
                        f"{_name(ident)} embedded in 1-block wall at {w(p)} has open air on both sides and leaves a "
                        "through-wall hole; add a solid/glass backing layer 1 block behind or move the trim 1 block outward."
                    )
                    break

    return notes


# --------------------------------------------------------------------------- #
# auto_fix + cross-section rendering + blueprint round-trip
# --------------------------------------------------------------------------- #
def _top_of_backwards_flight(grid: dict, p, facing: str) -> bool:
    """The highest step of a backwards flight has nothing above it, only its neighbour one down ahead."""
    def same(k, v):
        return _bottom_stair(grid.get(_add(_add(p, DIRS[facing], k), DIRS[v]))) == facing
    return same(1, "down") and not (same(1, "up") or same(-1, "down") or same(-1, "up"))


def auto_fix(grid: dict, origin=(0, 0, 0), gaps: bool = True, stairs: bool = True) -> tuple[dict, list[str]]:
    """Apply safe deterministic fixes to common orientation/support mistakes."""
    ox, oy, oz = origin
    fixed = dict(grid)
    fixes: list[str] = []

    def w(p):
        return [ox + p[0], oy + p[1], oz + p[2]]

    for p in sorted(grid):
        s = grid[p]
        if is_air(s):
            continue
        ident, props = parse_state(s)
        fam = family(ident)
        facing = props.get("facing")
        n = _name(ident)

        if stairs and fam == "stairs" and facing in DIRS and props.get("half", "bottom") == "bottom":
            fwd = DIRS[facing]
            nxt = _is_step(grid.get(_add(_add(p, fwd), DIRS["up"])))
            prv = _is_step(grid.get(_add(_add(p, fwd, -1), DIRS["up"])))
            if (prv and not nxt) or _top_of_backwards_flight(grid, p, facing) \
                    or (_sandwiched_stair_opp(grid, p, facing) is not None):
                new_props = dict(props)
                new_props["facing"] = OPPOSITE[facing]
                fixed[p] = format_state(ident, new_props)
                fixes.append(f"stairs at {w(p)}: flipped facing {facing} -> {OPPOSITE[facing]}")

        elif fam == "fence_gate" and facing in DIRS:
            issue = _fence_gate_issue(grid, p, facing)
            if issue is not None:
                suggested, _ = issue
                new_props = dict(props)
                new_props["facing"] = suggested
                fixed[p] = format_state(ident, new_props)
                fixes.append(f"fence_gate at {w(p)}: rotated facing {facing} -> {suggested}")

        elif fam == "wall_attached" and facing in DIRS:
            back = grid.get(_add(p, DIRS[facing], -1))
            front = grid.get(_add(p, DIRS[facing]))
            if back is not None and not is_full_solid(back) and front is not None and is_full_solid(front):
                new_props = dict(props)
                new_props["facing"] = OPPOSITE[facing]
                fixed[p] = format_state(ident, new_props)
                fixes.append(f"{n} at {w(p)}: flipped facing {facing} -> {OPPOSITE[facing]}")

        elif fam == "lantern":
            above = grid.get(_add(p, DIRS["up"]))
            below = grid.get(_add(p, DIRS["down"]))
            if props.get("hanging") == "true" and above is not None and is_air(above) and below is not None and not is_air(below):
                new_props = dict(props)
                new_props["hanging"] = "false"
                fixed[p] = format_state(ident, new_props)
                fixes.append(f"{n} at {w(p)}: changed hanging=true -> hanging=false")
            elif props.get("hanging", "false") != "true" and below is not None and is_air(below) and above is not None and not is_air(above):
                new_props = dict(props)
                new_props["hanging"] = "true"
                fixed[p] = format_state(ident, new_props)
                fixes.append(f"{n} at {w(p)}: changed hanging=false -> hanging=true")

    if stairs:
        for cells, wanted, certain, why in stair_findings(fixed):
            if not certain:
                continue
            for p in cells:
                ident, props = parse_state(fixed[p])
                fixes.append(f"stairs at {w(p)}: flipped facing {props.get('facing', 'north')} -> {wanted} ({why})")
                fixed[p] = format_state(ident, {**props, "facing": wanted})

    fixed, part_notes = complete_parts(fixed, origin)
    fixes += part_notes
    fixed, door_notes = pair_doors(fixed, origin)
    fixes += door_notes

    if gaps:
        # After the other repairs: a lantern switched to hanging must be judged as hanging.
        fixed, gap_notes = close_gaps(fixed, origin)
        fixes += gap_notes

    return fixed, fixes


def _cross_glyph(state: str | None, pos_dir: str, neg_dir: str) -> str:
    if state is None:
        return " "
    if is_air(state):
        return "."
    ident, props = parse_state(state)
    fam = family(ident)
    n = _name(ident)
    if fam == "slab":
        t = props.get("type", "bottom")
        return "▀" if t == "top" else ("█" if t == "double" else "▄")
    if fam == "stairs":
        top_half = props.get("half", "bottom") == "top"
        f = props.get("facing", "")
        if f == pos_dir:
            return "▜" if top_half else "▟"
        if f == neg_dir:
            return "▛" if top_half else "▙"
        return "S" if top_half else "s"
    if fam in ("fence", "wall", "pane"):
        return "|"
    if fam == "fence_gate":
        return "+"
    if fam == "door":
        return "D"
    if fam == "trapdoor":
        return "|" if props.get("open") == "true" else "-"
    if fam in ("wall_attached", "lantern") or n in ("torch", "soul_torch", "copper_torch", "redstone_torch"):
        return "*"
    if is_full_solid(state):
        return "#"
    return "o"


def render_cross_section(
    grid: dict, axis: str = "z", slice_index: int | None = None, origin=(0, 0, 0), max_chars: int = 12000
) -> str:
    """Render vertical elevation slices (y top-to-bottom) along axis='z' (x-y plane) or axis='x' (z-y plane)."""
    if not grid:
        return "(empty)"
    axis = (axis or "z").strip().lower()
    if axis not in ("x", "z"):
        axis = "z"
    xs = [p[0] for p in grid]
    ys = [p[1] for p in grid]
    zs = [p[2] for p in grid]
    x0, x1 = min(xs), max(xs)
    y0, y1 = min(ys), max(ys)
    z0, z1 = min(zs), max(zs)
    ox, oy, oz = origin

    s_min, s_max = (z0, z1) if axis == "z" else (x0, x1)
    h_min, h_max = (x0, x1) if axis == "z" else (z0, z1)
    o_s = oz if axis == "z" else ox
    o_h = ox if axis == "z" else oz
    pos_dir = "east" if axis == "z" else "south"
    neg_dir = "west" if axis == "z" else "north"
    h_label = "x (W -> E)" if axis == "z" else "z (N -> S)"

    if slice_index is not None:
        if o_s != 0 and o_s + s_min <= slice_index <= o_s + s_max:
            chosen = [slice_index - o_s]
        elif s_min <= slice_index <= s_max:
            chosen = [slice_index]
        else:
            return (f"slice_index {slice_index} is outside {axis} range "
                    f"[{o_s + s_min}..{o_s + s_max}].")
    else:
        scores: list[tuple[float, int]] = []
        for sv in range(s_min, s_max + 1):
            sc = 0.0
            for y in range(y0, y1 + 1):
                for hv in range(h_min, h_max + 1):
                    p = (hv, y, sv) if axis == "z" else (sv, y, hv)
                    st = grid.get(p)
                    if st is None or is_air(st):
                        continue
                    fam = family(parse_state(st)[0])
                    if fam in ("stairs", "slab", "fence", "wall", "fence_gate"):
                        sc += 3.0
                    elif fam in ("door", "bed", "wall_attached", "lantern"):
                        sc += 2.0
                    else:
                        sc += 0.1
            scores.append((sc, sv))
        scores.sort(key=lambda t: (-t[0], t[1]))
        picked = {sv for _, sv in scores[:4]}
        mid = (s_min + s_max) // 2
        if len(picked) < 5:
            picked.add(mid)
        chosen = sorted(picked)

    lines = [
        f"cross-section ({axis}-slices, horizontal {h_label} {o_h + h_min}..{o_h + h_max}, vertical y {oy + y1}..{oy + y0}):"
    ]
    used_glyphs: set[str] = set()
    for sv in chosen:
        lines.append(f"  {axis}={o_s + sv} (local {sv})")
        for y in range(y1, y0 - 1, -1):
            row_chars = []
            for hv in range(h_min, h_max + 1):
                p = (hv, y, sv) if axis == "z" else (sv, y, hv)
                g = _cross_glyph(grid.get(p), pos_dir, neg_dir)
                row_chars.append(g)
                if g != " ":
                    used_glyphs.add(g)
            lines.append(f"  {oy + y:>4} |{''.join(row_chars)}|")
        if sum(len(l) + 1 for l in lines) > max_chars:
            lines.append("... truncated (pass slice_index for one specific slice)")
            break

    glyph_desc = [
        ("#", "solid block"),
        ("▄", "bottom slab"),
        ("▀", "top slab"),
        ("█", "double slab"),
        ("▟", f"stairs climbing -> {pos_dir}"),
        ("▙", f"stairs climbing <- {neg_dir}"),
        ("▜", f"upside-down stairs -> {pos_dir}"),
        ("▛", f"upside-down stairs <- {neg_dir}"),
        ("s", "stairs facing perpendicular"),
        ("S", "upside-down stairs perpendicular"),
        ("|", "fence / wall / pane / open trapdoor"),
        ("+", "fence gate"),
        ("D", "door"),
        ("-", "closed trapdoor"),
        ("*", "torch / lantern / wall-mounted"),
        ("o", "other non-solid block"),
        (".", "air"),
    ]
    lines.append("glyphs: " + ", ".join(f"{g}={desc}" for g, desc in glyph_desc if g in used_glyphs))
    return "\n".join(lines)


BP_CHARS = ".:;#*+=%@$&~^ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz0123456789"


def grid_to_blueprint(grid: dict, base_bp: dict | None = None) -> dict:
    """Convert {(x, y, z): state} back to a blueprint dict, preserving palette chars where possible."""
    if not grid:
        return {"format": "mcpbuilder-blueprint/1", "palette": {}, "layers": []}
    xs = [p[0] for p in grid]
    ys = [p[1] for p in grid]
    zs = [p[2] for p in grid]
    x0, x1 = (min(0, min(xs)) if base_bp is not None else min(xs)), max(xs)
    y0, y1 = (min(0, min(ys)) if base_bp is not None else min(ys)), max(ys)
    z0, z1 = (min(0, min(zs)) if base_bp is not None else min(zs)), max(zs)

    state_to_char: dict[str, str] = {}
    used_chars: set[str] = {" "}
    if base_bp and isinstance(base_bp.get("palette"), dict):
        for ch, st in base_bp["palette"].items():
            if isinstance(ch, str) and len(ch) == 1 and ch != " " and st not in state_to_char and ch not in used_chars:
                state_to_char[st] = ch
                used_chars.add(ch)

    free_pool = [c for c in BP_CHARS if c not in used_chars]
    # Also allow remaining printable ASCII characters if needed.
    if len(free_pool) < len(set(grid.values())):
        for code in range(33, 127):
            ch = chr(code)
            if ch not in used_chars and ch not in free_pool:
                free_pool.append(ch)
    free_iter = iter(free_pool)

    for st in sorted(set(grid.values())):
        if st not in state_to_char:
            ch = next(free_iter, None)
            if ch is None:
                raise ValueError("Too many distinct block states for a single-character blueprint palette")
            state_to_char[st] = ch

    layers = []
    used_states: set[str] = set()
    for y in range(y0, y1 + 1):
        rows = []
        for z in range(z0, z1 + 1):
            row = []
            for x in range(x0, x1 + 1):
                st = grid.get((x, y, z))
                if st is None:
                    row.append(" ")
                else:
                    row.append(state_to_char[st])
                    used_states.add(st)
            rows.append("".join(row).rstrip())
        layers.append(rows)

    palette = {state_to_char[st]: st for st in used_states}
    out = dict(base_bp or {})
    out["format"] = "mcpbuilder-blueprint/1"
    out["palette"] = palette
    out["layers"] = layers
    out["size"] = [x1 - x0 + 1, y1 - y0 + 1, z1 - z0 + 1]
    return out


def _is_visible_lamp(state: str | None) -> bool:
    if state is None or is_air(state):
        return False
    ident, _props = parse_state(state)
    n = _name(ident)
    return n.endswith("torch") and "redstone" not in n or family(ident) == "lantern"


def _spread(grid: dict, start, strength: int) -> dict:
    """Cells one light source reaches with at least level 1, through everything that lets light pass."""
    level = {start: strength}
    q = deque([start])
    while q:
        p = q.popleft()
        lv = level[p] - 1
        if lv <= 0:
            continue
        for d in DIRS.values():
            n = _add(p, d)
            s = grid.get(n)
            if s is None or blocks_light(s):
                continue
            if level.get(n, 0) < lv:
                level[n] = lv
                q.append(n)
    return level


def light_report(grid: dict, assume_air: bool = False) -> dict:
    """Estimate from the blocks given: roofed floor cells, those without any block light, visible lamps,
    and how many of the visible lamps could go without making a single cell dark.

    Lights outside the grid are unknown, so a region check can only over-report darkness. The mod's
    check_light reads the real light."""
    if assume_air and grid:
        xs, ys, zs = ([p[i] for p in grid] for i in range(3))
        if (max(xs) - min(xs) + 1) * (max(ys) - min(ys) + 1) * (max(zs) - min(zs) + 1) <= 400_000:
            filled = dict(grid)
            for x in range(min(xs), max(xs) + 1):
                for y in range(min(ys), max(ys) + 1):
                    for z in range(min(zs), max(zs) + 1):
                        filled.setdefault((x, y, z), "minecraft:air")
            grid = filled
    roofed = {}
    for (x, y, z), s in grid.items():
        if blocks_light(s):
            key = (x, z)
            if key not in roofed or y > roofed[key]:
                roofed[key] = y
    floor = []       # under a roof
    outside = []     # under open sky: dark there too at night, so lamps lighting it are not spare
    for p, s in grid.items():
        if not is_air(s):
            continue
        below = grid.get(_add(p, DIRS["down"]))
        if below is None or not is_full_solid(below):
            continue
        above = grid.get(_add(p, DIRS["up"]))
        if above is not None and not is_air(above):
            continue
        roof = roofed.get((p[0], p[2]))
        if roof is not None and roof > p[1]:
            floor.append(p)
        else:
            outside.append(p)
    floor_set = set(floor) | set(outside)
    reach = {p: floor_set & _spread(grid, p, light_level(s)).keys() for p, s in grid.items() if light_level(s) > 0}
    covered: dict = {}
    for cells in reach.values():
        for c in cells:
            covered[c] = covered.get(c, 0) + 1
    lamps = sorted(p for p, s in grid.items() if _is_visible_lamp(s))
    # Drop lamps one by one, the least useful first, while every cell they light keeps another source.
    spare = []
    for p in sorted(lamps, key=lambda q: (len(reach.get(q, ())), q)):
        cells = reach.get(p, set())
        if all(covered[c] >= 2 for c in cells):
            for c in cells:
                covered[c] -= 1
            spare.append(p)
    return {"floor": len(floor), "outside": len(outside), "dark": sorted(c for c in floor if c not in covered),
            "lamps": lamps, "spare": spare}


def lamp_budget(floor_cells: int) -> int:
    """Visible lamps that still read as decoration: a few, plus one per 60 floor blocks."""
    return 4 + floor_cells // 60


def _lighting_notes(grid: dict, w, budget: int, assume_air: bool) -> list[str]:
    if budget <= 0 or not grid:
        return []
    report = light_report(grid, assume_air)
    out = []
    if report["dark"]:
        sample = ", ".join(str(w(p)) for p in report["dark"][:6])
        out.append(f"{len(report['dark'])} roofed floor cell(s) get no light from the checked blocks (monsters spawn "
                   f"only at block light 0), e.g. {sample}. A few HIDDEN sources fix this; do not add rows of lanterns. "
                   "Confirm with the real light (check in game) because lamps outside this region are not counted.")
    area = report["floor"] + report["outside"]
    allowed = lamp_budget(area)
    if len(report["lamps"]) > allowed:
        tip = (f" {len(report['spare'])} of them can be removed without creating a dark cell."
               if report["spare"] else " Replace some with hidden light.")
        out.append(f"too many visible lamps: {len(report['lamps'])} lanterns/torches for about {area} floor blocks "
                   f"(decoration budget about {allowed}).{tip}")
    return out[:budget]
