"""Shape-preserving surface texturing, gradients and weathering (`surface`).

Paints existing walls, towers, roofs and floors without breaking stair/slab/wall geometry:
a `stone_brick_stairs[facing=north,half=top]` swapped to `mossy_stone_bricks` becomes
`mossy_stone_brick_stairs[facing=north,half=top]`, while full-only accents like
`cracked_stone_bricks` only paint full blocks so arch and roof silhouettes stay razor-sharp.
"""
from __future__ import annotations

import math
import pathlib
import sys

_HERE = pathlib.Path(__file__).resolve().parent
for _cand in (_HERE, _HERE.parent):
    if (_cand / "mcshape").is_dir() and str(_cand) not in sys.path:
        sys.path.insert(0, str(_cand))

import design  # noqa: E402
from mcshape import materials  # noqa: E402

# Map every block id in FAMILIES to (family_name, role) where role in ("full", "stairs", "slab", "wall", "fence", ...)
_ID_TO_ROLE: dict[str, tuple[str, str]] = {}
for _fname, _fmap in materials.FAMILIES.items():
    for _role, _bid in _fmap.items():
        _ID_TO_ROLE[_bid] = (_fname, _role)

# Blocks we never accidentally repaint unless explicitly named in `only`
_PROTECTED_SUFFIXES = (
    "_door", "_trapdoor", "_bed", "_banner", "_sign", "_button", "_pressure_plate",
    "glass", "glass_pane", "lantern", "torch", "candle", "_shelf", "chest", "barrel",
    "furnace", "smoker", "blast_furnace", "lectern", "loom", "scaffolding", "ladder",
    "iron_bars", "chain", "iron_chain", "end_rod", "light", "water", "lava", "leaves",
)

_MOSS_COUNTERPARTS = {
    "stone_bricks": "mossy_stone_bricks",
    "stone_brick": "mossy_stone_brick",
    "cobblestone": "mossy_cobblestone",
}
_CRACK_COUNTERPARTS = {
    "stone_bricks": "cracked_stone_bricks",
    "deepslate_bricks": "cracked_deepslate_bricks",
    "deepslate_tiles": "cracked_deepslate_tiles",
    "nether_bricks": "cracked_nether_bricks",
    "polished_blackstone_bricks": "cracked_polished_blackstone_bricks",
}
_COPPER_STAGES = [
    "waxed_cut_copper",
    "waxed_exposed_cut_copper",
    "waxed_weathered_cut_copper",
    "waxed_oxidized_cut_copper",
]


def _hash3(ix: int, iy: int, iz: int, seed: int) -> float:
    """Deterministic pseudo-random float in [0, 1) at integer lattice point."""
    h = (ix * 374761393 + iy * 668265263 + iz * 2147483647 + seed * 1597334677) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((h ^ (h >> 16)) & 0xFFFFFFFF) / 4294967296.0


def _noise3(x: float, y: float, z: float, seed: int = 42) -> float:
    """Smooth trilinear value noise in [0, 1]."""
    ix, iy, iz = math.floor(x), math.floor(y), math.floor(z)
    fx, fy, fz = x - ix, y - iy, z - iz
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    uz = fz * fz * (3.0 - 2.0 * fz)
    c000 = _hash3(ix, iy, iz, seed)
    c100 = _hash3(ix + 1, iy, iz, seed)
    c010 = _hash3(ix, iy + 1, iz, seed)
    c110 = _hash3(ix + 1, iy + 1, iz, seed)
    c001 = _hash3(ix, iy, iz + 1, seed)
    c101 = _hash3(ix + 1, iy, iz + 1, seed)
    c011 = _hash3(ix, iy + 1, iz + 1, seed)
    c111 = _hash3(ix + 1, iy + 1, iz + 1, seed)
    x00 = c000 + (c100 - c000) * ux
    x10 = c010 + (c110 - c010) * ux
    x01 = c001 + (c101 - c001) * ux
    x11 = c011 + (c111 - c011) * ux
    y0 = x00 + (x10 - x00) * uy
    y1 = x01 + (x11 - x01) * uy
    return y0 + (y1 - y0) * uz


def _resolve_entry(token: str) -> dict[str, str]:
    """Resolves a block ID or family name into a role->block_id mapping."""
    clean = token.split("[", 1)[0].removeprefix("minecraft:").strip()
    if clean in materials.FAMILIES:
        return dict(materials.FAMILIES[clean])
    if clean in _ID_TO_ROLE:
        fname, _ = _ID_TO_ROLE[clean]
        return dict(materials.FAMILIES[fname])
    return {"full": clean}


def _parse_palette(raw) -> list[tuple[dict[str, str], float]]:
    if isinstance(raw, str):
        items = [p.strip() for p in raw.split(",") if p.strip()]
    elif isinstance(raw, list) and raw:
        items = [str(p).strip() for p in raw if str(p).strip()]
    else:
        return []
    out = []
    for item in items:
        clean = item.removeprefix("minecraft:")
        if ":" in clean:
            name, _, w_str = clean.partition(":")
            weight = float(w_str or 1.0)
        else:
            name, weight = clean, 1.0
        if weight <= 0:
            continue
        out.append((_resolve_entry(name), weight))
    return out


def _detect_role(block_id: str) -> tuple[str | None, str]:
    """Returns (family_name_or_None, role) for a bare block name (without minecraft:)."""
    if block_id in _ID_TO_ROLE:
        return _ID_TO_ROLE[block_id]
    for suffix, role in (("_stairs", "stairs"), ("_slab", "slab"), ("_wall", "wall"), ("_fence", "fence")):
        if block_id.endswith(suffix):
            return (block_id[: -len(suffix)], role)
    return (None, "full")


def swap_state(existing_state: str, target_family: dict[str, str], fallback_families: list[dict[str, str]] = ()) -> str | None:
    """Swaps material while keeping exact block shape and state properties. Returns None if no shape match exists."""
    ident, props = design.parse_state(existing_state)
    bname = ident.removeprefix("minecraft:")
    _, role = _detect_role(bname)
    chosen = target_family.get(role)
    if not chosen:
        for alt in fallback_families:
            if alt.get(role):
                chosen = alt[role]
                break
    if not chosen:
        return None
    if chosen == bname:
        return existing_state
    return design.format_state(f"minecraft:{chosen}", props)


def _matches_filter(existing_state: str, only_set: set[str] | None) -> bool:
    ident, _ = design.parse_state(existing_state)
    bname = ident.removeprefix("minecraft:")
    if design.is_air(existing_state):
        return False
    fam, _ = _detect_role(bname)
    if only_set:
        return bname in only_set or (fam is not None and fam in only_set)
    return not any(bname == s or bname.endswith(s) for s in _PROTECTED_SUFFIXES)


def apply_surface_grid(
    grid: dict[tuple[int, int, int], str],
    lo: tuple[int, int, int],
    hi: tuple[int, int, int],
    args: dict,
) -> dict[tuple[int, int, int], str]:
    """Pure grid->changes function (testable offline without game)."""
    mode = str(args.get("mode") or "mix").lower()
    seed = int(args.get("seed") or 101)
    scale = max(0.5, float(args.get("scale") or 2.6))

    only_raw = args.get("only")
    only_set: set[str] | None = None
    if only_raw:
        items = [only_raw] if isinstance(only_raw, str) else list(only_raw)
        only_set = set()
        for it in items:
            c = str(it).split("[", 1)[0].removeprefix("minecraft:").strip()
            only_set.add(c)
            if c in _ID_TO_ROLE:
                only_set.add(_ID_TO_ROLE[c][0])

    changes: dict[tuple[int, int, int], str] = {}

    if mode == "mix":
        palette = _parse_palette(args.get("palette"))
        if len(palette) < 2:
            raise ValueError("surface mode='mix' needs 'palette' with at least 2 weighted blocks/families.")
        total_w = sum(w for _, w in palette)
        all_fams = [f for f, _ in palette]
        for pos, state in grid.items():
            if not _matches_filter(state, only_set):
                continue
            nval = 0.72 * _noise3(pos[0] / scale, pos[1] / scale, pos[2] / scale, seed) + 0.28 * _hash3(*pos, seed + 7)
            pick_pt = max(0.0, min(0.9999, nval)) * total_w
            chosen = palette[0][0]
            for fam, w in palette:
                pick_pt -= w
                if pick_pt <= 0:
                    chosen = fam
                    break
            swapped = swap_state(state, chosen, all_fams)
            if swapped and swapped != state:
                changes[pos] = swapped

    elif mode == "gradient":
        palette = _parse_palette(args.get("palette"))
        if len(palette) < 2:
            raise ValueError("surface mode='gradient' needs 'palette' with at least 2 ordered stops.")
        stops = [f for f, _ in palette]
        axis = str(args.get("axis") or "y").lower()
        dither = max(0.0, min(1.0, float(args.get("dither") if args.get("dither") is not None else 0.35)))
        cx, cy, cz = (lo[0] + hi[0]) / 2.0, (lo[1] + hi[1]) / 2.0, (lo[2] + hi[2]) / 2.0
        max_r = max(1.0, math.hypot(hi[0] - cx, hi[2] - cz))
        span_map = {"x": max(1, hi[0] - lo[0]), "y": max(1, hi[1] - lo[1]), "z": max(1, hi[2] - lo[2])}

        for pos, state in grid.items():
            if not _matches_filter(state, only_set):
                continue
            if axis in ("x", "y", "z"):
                idx_ax = "xyz".index(axis)
                t = (pos[idx_ax] - lo[idx_ax]) / span_map[axis]
            elif axis == "radial":
                t = math.hypot(pos[0] - cx, pos[2] - cz) / max_r
            else:
                raise ValueError("gradient 'axis' must be y, x, z or radial.")
            jitter = (_noise3(pos[0] / scale, pos[1] / scale, pos[2] / scale, seed) - 0.5) * dither
            pos_f = max(0.0, min(1.0, t + jitter / max(1, len(stops) - 1))) * (len(stops) - 1)
            stop_idx = int(round(pos_f))
            chosen = stops[max(0, min(len(stops) - 1, stop_idx))]
            swapped = swap_state(state, chosen, stops)
            if swapped and swapped != state:
                changes[pos] = swapped

    elif mode == "weather":
        preset = str(args.get("preset") or "moss").lower()
        intensity = max(0.05, min(1.0, float(args.get("intensity") if args.get("intensity") is not None else 0.35)))
        add_overlays = args.get("overlays") is not False
        height_span = max(1, hi[1] - lo[1])

        for pos, state in grid.items():
            if design.is_air(state):
                continue
            ident, props = design.parse_state(state)
            bname = ident.removeprefix("minecraft:")
            fam, role = _detect_role(bname)
            nval = _noise3(pos[0] / scale, pos[1] / scale, pos[2] / scale, seed)
            fine = _hash3(*pos, seed + 19)
            rel_y = (pos[1] - lo[1]) / height_span
            above = (pos[0], pos[1] + 1, pos[2])
            below = (pos[0], pos[1] - 1, pos[2])
            top_free = above in grid and design.is_air(grid[above])
            bot_free = below in grid and design.is_air(grid[below])

            if preset in ("moss", "ruin"):
                # Higher chance near ground (rel_y small) or near water
                near_water = any(
                    grid.get((pos[0] + dx, pos[1] + dy, pos[2] + dz), "").startswith("minecraft:water")
                    for dx, dy, dz in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))
                )
                damp_boost = (0.35 * (1.0 - rel_y)) + (0.35 if near_water else 0.0)
                score = 0.65 * nval + 0.35 * fine + damp_boost
                if _matches_filter(state, only_set):
                    moss_target = _MOSS_COUNTERPARTS.get(fam or bname)
                    crack_target = _CRACK_COUNTERPARTS.get(bname)
                    if preset == "ruin" and role == "full" and crack_target and fine < intensity * 0.55:
                        changes[pos] = f"minecraft:{crack_target}"
                    elif moss_target and score > (1.15 - intensity):
                        swapped = swap_state(state, _resolve_entry(moss_target))
                        if swapped and swapped != state:
                            changes[pos] = swapped
                if add_overlays and preset == "moss" and top_free and role == "full" and _matches_filter(state, only_set):
                    if score > (1.32 - intensity * 0.6) and fine < intensity * 0.4:
                        changes[above] = "minecraft:moss_carpet"
                if add_overlays and bot_free and role in ("full", "stairs") and score > (1.35 - intensity * 0.5) and fine < intensity * 0.25:
                    changes[below] = "minecraft:glow_lichen[up=true]"

            elif preset == "snow":
                # Sky-exposed cells inside the box (no non-air block above in the scan)
                sky_open = all(
                    design.is_air(grid.get((pos[0], yy, pos[2]), "minecraft:air"))
                    for yy in range(pos[1] + 1, hi[1] + 1)
                )
                if sky_open and top_free and role == "full" and _matches_filter(state, only_set):
                    if nval + fine * 0.3 > (1.0 - intensity):
                        layers = min(4, max(1, int(round(1 + nval * 3 * intensity))))
                        if above in grid:
                            changes[above] = f"minecraft:snow[layers={layers}]"

            elif preset == "oxidize":
                is_copper = "copper" in bname and not bname.startswith("raw_") and not bname.endswith("_ore")
                if is_copper:
                    age_t = max(0.0, min(1.0, (1.0 - rel_y * 0.55) * intensity + (nval - 0.35) * 0.6))
                    stage_idx = min(len(_COPPER_STAGES) - 1, int(round(age_t * (len(_COPPER_STAGES) - 1))))
                    swapped = swap_state(state, _resolve_entry(_COPPER_STAGES[stage_idx]))
                    if swapped and swapped != state:
                        changes[pos] = swapped
            else:
                raise ValueError(f"Unknown weather preset '{preset}'. Use moss, ruin, snow or oxidize.")
    else:
        raise ValueError(f"Unknown surface mode '{mode}'. Use mix, gradient or weather.")

    return changes


def run_surface(server, args: dict) -> str:
    if args.get("from") is None or args.get("to") is None:
        raise server.ToolInput("surface needs 'from' [x0,y0,z0] and 'to' [x1,y1,z1].")
    server.settle()
    a = server.pos_arg(args, "from")
    b = server.pos_arg(args, "to")
    # Support optional local frame (origin + rotation)
    if args.get("origin") is not None:
        origin = server.pos_arg(args, "origin")
        rot = str(args.get("rotation") or "none")
        a = [origin[i] + server._rotate_offset(*a, rot)[i] for i in range(3)]
        b = [origin[i] + server._rotate_offset(*b, rot)[i] for i in range(3)]
    lo = (min(a[0], b[0]), min(a[1], b[1]), min(a[2], b[2]))
    hi = (max(a[0], b[0]), max(a[1], b[1]), max(a[2], b[2]))

    limit = int(server.load_mod_config().get("maxScanVolume") or 32768)
    grid: dict[tuple[int, int, int], str] = {}
    for s_lo, s_hi in server.scan_slices(list(lo), list(hi), limit):
        scan = server.mod_tool("scan_region", {"from": s_lo, "to": s_hi, "include_tags": False, "include_entities": False}, timeout=90)
        for x, y, z, st in server.scan_cells(scan):
            if st is not None:
                grid[(x, y, z)] = st

    try:
        changes = apply_surface_grid(grid, lo, hi, args)
    except ValueError as exc:
        raise server.ToolInput(str(exc)) from exc

    if not changes:
        return f"surface mode={args.get('mode', 'mix')}: 0 blocks matched or needed changing in {list(lo)}..{list(hi)}."

    blocks = [{"pos": [x, y, z], "state": st} for (x, y, z), st in sorted(changes.items(), key=lambda kv: (kv[0][1], kv[0][2], kv[0][0]))]
    place_args = {
        "blocks": blocks,
        "dry_run": server.bool_arg(args, "dry_run", False),
        "auto_connect": server.bool_arg(args, "auto_connect", True),
        "strict": server.bool_arg(args, "strict", True),
        "gap_fix": "off",
        "stair_fix": "off",
        "wait_seconds": int(args.get("wait_seconds") or 45),
    }
    if args.get("replace_filter") is not None:
        place_args["replace_filter"] = args["replace_filter"]
    out = server.t_place(place_args)
    return f"surface mode={args.get('mode', 'mix')} ({len(blocks)} blocks updated in {list(lo)}..{list(hi)})\n{out}"
