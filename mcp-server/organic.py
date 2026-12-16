"""Organic landscape, custom trees, and terrain-following paths (`terrain`, `tree`, `path`)."""
from __future__ import annotations

import math

import design
import surface as surf


def _ns(ident: str) -> str:
    s = ident.strip()
    return s if ":" in s else f"minecraft:{s}"


def _pick_mix(mix_str: str, x: int, y: int, z: int, seed: int) -> str:
    parts = [p.strip() for p in mix_str.split(",") if p.strip()]
    entries = []
    for p in parts:
        clean = p.removeprefix("minecraft:")
        if ":" in clean and "[" not in clean.split(":", 1)[1]:
            b, _, w = clean.partition(":")
            entries.append((_ns(b), float(w or 1.0)))
        else:
            entries.append((_ns(clean), 1.0))
    if not entries:
        return "minecraft:stone"
    if len(entries) == 1:
        return entries[0][0]
    tot = sum(w for _, w in entries)
    pt = surf._noise3(x / 2.4, y / 2.4, z / 2.4, seed) * tot
    for b, w in entries:
        pt -= w
        if pt <= 0:
            return b
    return entries[-1][0]


def _send_states(server, states: dict[tuple[int, int, int], str], args: dict, header: str) -> str:
    if not states:
        raise server.ToolInput(f"{header}: generated 0 blocks.")
    if server.bool_arg(args, "preview_only", False):
        lo = [min(k[i] for k in states) for i in range(3)]
        shifted = {(k[0] - lo[0], k[1] - lo[1], k[2] - lo[2]): v for k, v in states.items() if not design.is_air(v)}
        return f"{header} ({len(shifted)} solid blocks, preview_only)\n" + design.render_cross_section(shifted, axis="z", max_chars=8000)

    blocks = [{"pos": [x, y, z], "state": st} for (x, y, z), st in sorted(states.items(), key=lambda kv: (kv[0][1], kv[0][2], kv[0][0]))]
    max_cells = int(server.load_mod_config().get("maxBlocksPerCall") or 100000)
    place_common = {k: v for k, v in args.items() if k in (
        "origin", "rotation", "replace_filter", "auto_connect", "auto_waterlog",
        "dry_run", "walk", "ignore_protected", "strict", "wait_seconds",
    )}
    place_common.setdefault("stair_fix", "off")
    place_common.setdefault("gap_fix", "off")

    if len(blocks) > max_cells and not args.get("dry_run"):
        chunk = min(max_cells, 8000)
        last = ""
        for i in range(0, len(blocks), chunk):
            last = server.t_place({**place_common, "blocks": blocks[i:i + chunk]})
        return f"{header} ({len(blocks)} blocks in {math.ceil(len(blocks)/chunk)} chunks)\n{last}"
    return f"{header} ({len(blocks)} blocks)\n{server.t_place({**place_common, 'blocks': blocks})}"


# --------------------------------------------------------------------------- #
# terrain: mound, floating_island, basin, terrace, smooth
# --------------------------------------------------------------------------- #
def plan_terrain_synthetic(args: dict) -> dict[tuple[int, int, int], str]:
    """Pure offline generator for mound, floating_island, and basin."""
    kind = str(args.get("kind") or "mound").lower()
    if args.get("center") is None:
        raise ValueError(f"terrain kind='{kind}' needs 'center' [x, y, z].")
    cx, cy, cz = (int(v) for v in args["center"])
    r_raw = args.get("radius", 8)
    if isinstance(r_raw, list) and len(r_raw) == 2:
        rx, rz = float(r_raw[0]), float(r_raw[1])
    else:
        rx = rz = float(r_raw)
    if rx < 2 or rz < 2 or rx > 64 or rz > 64:
        raise ValueError("'radius' must be between 2 and 64.")

    seed = int(args.get("seed") or 77)
    top_b = _ns(str(args.get("top_block") or "minecraft:grass_block"))
    soil_b = _ns(str(args.get("soil_block") or "minecraft:dirt"))
    rock_mix = str(args.get("rock_mix") or "stone:6,andesite:3,tuff:1")
    rough = max(0.0, min(0.65, float(args.get("roughness") if args.get("roughness") is not None else 0.25)))
    states: dict[tuple[int, int, int], str] = {}

    x_lo, x_hi = int(math.floor(cx - rx - 2)), int(math.ceil(cx + rx + 2))
    z_lo, z_hi = int(math.floor(cz - rz - 2)), int(math.ceil(cz + rz + 2))

    if kind == "mound":
        height = max(2.0, min(48.0, float(args.get("height") or max(4.0, (rx + rz) * 0.35))))
        for x in range(x_lo, x_hi + 1):
            for z in range(z_lo, z_hi + 1):
                d = math.hypot((x - cx) / rx, (z - cz) / rz)
                warp = (surf._noise3(x / 4.5, 0.5, z / 4.5, seed) - 0.5) * rough * 0.85
                deff = d + warp
                if deff >= 1.0:
                    continue
                # Smooth cosine bell curve
                profile = 0.5 * (1.0 + math.cos(math.pi * max(0.0, deff)))
                bump = (surf._noise3(x / 3.0, 1.7, z / 3.0, seed + 5) - 0.5) * rough * height * 0.4
                col_h = int(round(height * profile + bump))
                if col_h <= 0:
                    continue
                y_top = cy + col_h - 1
                for y in range(cy, y_top + 1):
                    depth_from_top = y_top - y
                    if depth_from_top == 0:
                        states[(x, y, z)] = top_b
                    elif depth_from_top <= 2:
                        states[(x, y, z)] = soil_b
                    else:
                        states[(x, y, z)] = _pick_mix(rock_mix, x, y, z, seed)
        return states

    if kind == "floating_island":
        depth = max(3.0, min(64.0, float(args.get("depth") or max(6.0, (rx + rz) * 0.65))))
        rim_relief = float(args.get("top_relief") if args.get("top_relief") is not None else 1.5)
        for x in range(x_lo, x_hi + 1):
            for z in range(z_lo, z_hi + 1):
                d = math.hypot((x - cx) / rx, (z - cz) / rz)
                edge_warp = (surf._noise3(x / 4.0, 0.0, z / 4.0, seed) - 0.5) * 0.28
                deff = d + edge_warp
                if deff > 1.0:
                    continue
                # Gentle rolling top deck
                top_off = int(round((1.0 - deff) * rim_relief * (surf._noise3(x / 5.0, 2.0, z / 5.0, seed + 3) - 0.25)))
                y_top = cy + max(0, top_off)
                # Taperedcone + jagged noise stalactites underneath
                cone_taper = (1.0 - max(0.0, deff)) ** 1.35
                spike = surf._noise3(x / 2.1, 4.2, z / 2.1, seed + 11) ** 1.6
                col_depth = max(1, int(round(depth * cone_taper * (0.55 + 0.75 * spike))))
                y_bot = y_top - col_depth + 1
                for y in range(y_bot, y_top + 1):
                    dt = y_top - y
                    if dt == 0:
                        states[(x, y, z)] = top_b
                    elif dt <= min(2, max(1, col_depth - 2)):
                        states[(x, y, z)] = soil_b
                    else:
                        states[(x, y, z)] = _pick_mix(rock_mix, x, y, z, seed)
        return states

    if kind == "basin":
        depth = max(2.0, min(24.0, float(args.get("depth") or 4.0)))
        fluid = str(args.get("fluid") or "minecraft:water").lower()
        fluid_state = None if fluid in ("none", "air", "empty") else _ns(fluid)
        bed_mix = str(args.get("bed_mix") or "sand:4,gravel:3,clay:2")
        clear_above = max(0, min(8, int(args.get("clear_above") or 3)))
        for x in range(x_lo, x_hi + 1):
            for z in range(z_lo, z_hi + 1):
                d = math.hypot((x - cx) / rx, (z - cz) / rz)
                deff = d + (surf._noise3(x / 3.8, 0.5, z / 3.8, seed) - 0.5) * 0.24
                if deff > 1.08:
                    continue
                if deff >= 0.92:
                    # Natural shoreline bank ring at rim elevation cy
                    states[(x, cy, z)] = _pick_mix(bed_mix, x, cy, z, seed)
                    states[(x, cy - 1, z)] = soil_b
                else:
                    bowl = 0.5 * (1.0 + math.cos(math.pi * max(0.0, deff / 0.92)))
                    d_blocks = max(1, int(round(depth * bowl)))
                    y_floor = cy - d_blocks
                    states[(x, y_floor, z)] = _pick_mix(bed_mix, x, y_floor, z, seed)
                    states[(x, y_floor - 1, z)] = _pick_mix(rock_mix, x, y_floor - 1, z, seed)
                    for y in range(y_floor + 1, cy + 1):
                        states[(x, y, z)] = fluid_state if fluid_state else "minecraft:air"
                for ay in range(cy + 1, cy + 1 + clear_above):
                    states[(x, ay, z)] = "minecraft:air"
        return states

    raise ValueError(f"Unknown synthetic terrain kind '{kind}'.")


def run_terrain(server, args: dict) -> str:
    kind = str(args.get("kind") or "mound").lower()
    if kind in ("mound", "floating_island", "basin"):
        try:
            states = plan_terrain_synthetic(args)
        except ValueError as exc:
            raise server.ToolInput(str(exc)) from exc
        return _send_states(server, states, args, f"terrain kind={kind}")

    if kind not in ("smooth", "terrace"):
        raise server.ToolInput(f"Unknown terrain kind '{kind}'. Use mound, floating_island, basin, smooth or terrace.")

    if args.get("from") is None or args.get("to") is None:
        raise server.ToolInput(f"terrain kind='{kind}' needs 'from' and 'to' [x, y, z].")
    server.settle()
    a, b = server.pos_arg(args, "from"), server.pos_arg(args, "to")
    lo = [min(a[i], b[i]) for i in range(3)]
    hi = [max(a[i], b[i]) for i in range(3)]
    limit = int(server.load_mod_config().get("maxScanVolume") or 32768)
    grid: dict[tuple[int, int, int], str] = {}
    for s_lo, s_hi in server.scan_slices(lo, hi, limit):
        scan = server.mod_tool("scan_region", {"from": s_lo, "to": s_hi, "include_tags": False, "include_entities": False}, timeout=90)
        for x, y, z, st in server.scan_cells(scan):
            if st is not None:
                grid[(x, y, z)] = st

    # Extract surface heightmap (ignoring leaves/logs/plants)
    top_y: dict[tuple[int, int], int] = {}
    top_state: dict[tuple[int, int], str] = {}
    for (x, y, z), st in grid.items():
        if design.is_air(st):
            continue
        bname = st.split("[", 1)[0].split(":")[-1]
        if bname.endswith(("_leaves", "_log", "_wood", "grass", "fern", "bush", "flower", "vine", "snow")):
            continue
        if y > top_y.get((x, z), -10**9):
            top_y[(x, z)] = y
            top_state[(x, z)] = st

    if not top_y:
        return f"terrain kind={kind}: no ground surface found in {lo}..{hi}."

    target_y = dict(top_y)
    if kind == "smooth":
        passes = max(1, min(5, int(args.get("passes") or 2)))
        cur = {k: float(v) for k, v in top_y.items()}
        for _ in range(passes):
            nxt = {}
            for (x, z), val in cur.items():
                nbrs = [cur[(x + dx, z + dz)] for dx in (-1, 0, 1) for dz in (-1, 0, 1) if (x + dx, z + dz) in cur]
                nxt[(x, z)] = sum(nbrs) / len(nbrs)
            cur = nxt
        target_y = {k: int(round(v)) for k, v in cur.items()}
    else:
        step_h = max(1, min(4, int(args.get("step_height") or 2)))
        min_h = min(top_y.values())
        target_y = {k: min_h + int(round((v - min_h) / step_h)) * step_h for k, v in top_y.items()}

    retaining = _ns(str(args["retaining_block"])) if args.get("retaining_block") else None
    soil_b = _ns(str(args.get("soil_block") or "minecraft:dirt"))
    changes: dict[tuple[int, int, int], str] = {}
    for (x, z), old_h in top_y.items():
        new_h = max(lo[1], min(hi[1], target_y[(x, z)]))
        cap_st = top_state[(x, z)]
        is_drop_edge = retaining and any(target_y.get((x + dx, z + dz), new_h) < new_h for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)))
        if new_h > old_h:
            for yy in range(old_h, new_h):
                changes[(x, yy, z)] = retaining if is_drop_edge else soil_b
            changes[(x, new_h, z)] = retaining if is_drop_edge else cap_st
        elif new_h < old_h:
            changes[(x, new_h, z)] = retaining if is_drop_edge else cap_st
            for yy in range(new_h + 1, old_h + 1):
                changes[(x, yy, z)] = "minecraft:air"
        elif is_drop_edge and grid.get((x, new_h, z)) != retaining:
            changes[(x, new_h, z)] = retaining

    if not changes:
        return f"terrain kind={kind}: surface is already smooth/level in {lo}..{hi}."
    return _send_states(server, changes, args, f"terrain kind={kind}")


# --------------------------------------------------------------------------- #
# tree: parametric custom trees, giant mushrooms, hedges/bushes (persistent=true!)
# --------------------------------------------------------------------------- #
def _draw_segment(states: dict[tuple[int, int, int], str], p0: tuple[float, float, float],
                  p1: tuple[float, float, float], block: str, radius: float = 0.45):
    dist = math.dist(p0, p1)
    steps = max(2, int(math.ceil(dist * 3)))
    r_ceil = int(math.ceil(radius))
    for i in range(steps + 1):
        t = i / steps
        px = p0[0] + (p1[0] - p0[0]) * t
        py = p0[1] + (p1[1] - p0[1]) * t
        pz = p0[2] + (p1[2] - p0[2]) * t
        cx, cy, cz = int(math.floor(px)), int(math.floor(py)), int(math.floor(pz))
        if radius <= 0.55:
            states[(cx, cy, cz)] = block
        else:
            for dx in range(-r_ceil, r_ceil + 1):
                for dy in range(-r_ceil, r_ceil + 1):
                    for dz in range(-r_ceil, r_ceil + 1):
                        if (cx + dx + 0.5 - px) ** 2 + (cy + dy + 0.5 - py) ** 2 + (cz + dz + 0.5 - pz) ** 2 <= radius ** 2:
                            states[(cx + dx, cy + dy, cz + dz)] = block


def _leaf_cloud(states: dict[tuple[int, int, int], str], center: tuple[float, float, float],
                radii: tuple[float, float, float], leaf_state: str, seed: int):
    cx, cy, cz = center
    rx, ry, rz = radii
    for x in range(int(math.floor(cx - rx - 1)), int(math.ceil(cx + rx + 1)) + 1):
        for y in range(int(math.floor(cy - ry - 1)), int(math.ceil(cy + ry + 1)) + 1):
            for z in range(int(math.floor(cz - rz - 1)), int(math.ceil(cz + rz + 1)) + 1):
                d2 = ((x + 0.5 - cx) / rx) ** 2 + ((y + 0.5 - cy) / ry) ** 2 + ((z + 0.5 - cz) / rz) ** 2
                n = (surf._hash3(x, y, z, seed) - 0.5) * 0.34
                if d2 + n <= 1.0:
                    # Never overwrite solid wood branches!
                    states.setdefault((x, y, z), leaf_state)


def plan_tree(args: dict) -> dict[tuple[int, int, int], str]:
    species = str(args.get("species") or "oak").lower()
    if args.get("at") is None:
        raise ValueError("tree needs 'at' [x, y, z] (base of trunk on top of ground).")
    bx, by, bz = (int(v) for v in args["at"])
    seed = int(args.get("seed") or (bx * 73 + bz * 137 + 19))
    states: dict[tuple[int, int, int], str] = {}

    SPECIES_DEFAULTS = {
        "oak": ("minecraft:oak_wood", "minecraft:oak_leaves[persistent=true]", 9, 4.2),
        "sakura": ("minecraft:cherry_wood", "minecraft:cherry_leaves[persistent=true]", 8, 4.6),
        "cherry": ("minecraft:cherry_wood", "minecraft:cherry_leaves[persistent=true]", 8, 4.6),
        "willow": ("minecraft:oak_wood", "minecraft:mangrove_leaves[persistent=true]", 9, 4.8),
        "spruce": ("minecraft:spruce_log[axis=y]", "minecraft:spruce_leaves[persistent=true]", 12, 3.6),
        "pine": ("minecraft:spruce_log[axis=y]", "minecraft:spruce_leaves[persistent=true]", 13, 3.4),
        "palm": ("minecraft:jungle_wood", "minecraft:jungle_leaves[persistent=true]", 10, 4.2),
        "birch": ("minecraft:birch_wood", "minecraft:birch_leaves[persistent=true]", 9, 3.3),
        "giant_mushroom": ("minecraft:mushroom_stem", "minecraft:red_mushroom_block", 8, 3.8),
        "bush": ("minecraft:oak_wood", "minecraft:azalea_leaves[persistent=true]", 2, 1.8),
    }
    if species not in SPECIES_DEFAULTS:
        raise ValueError(
            f"Unknown tree species '{species}'. Use oak, sakura, willow, spruce, pine, palm, birch, giant_mushroom or bush."
        )
    def_wood, def_leaf, def_h, def_r = SPECIES_DEFAULTS[species]
    wood = _ns(str(args.get("trunk_block") or def_wood))
    leaf = _ns(str(args.get("leaf_block") or def_leaf))
    if leaf.split("[", 1)[0].endswith("_leaves") and "persistent=" not in leaf:
        leaf = leaf.split("[", 1)[0] + "[persistent=true]"

    height = max(2, min(36, int(args.get("height") or def_h)))
    canopy_r = max(1.2, min(14.0, float(args.get("canopy_radius") or def_r)))

    if species == "bush":
        states[(bx, by, bz)] = wood
        _leaf_cloud(states, (bx + 0.5, by + 1.0, bz + 0.5), (canopy_r, max(1.1, canopy_r * 0.7), canopy_r), leaf, seed)
        return states

    if species in ("spruce", "pine"):
        for yy in range(height):
            states[(bx, by + yy, bz)] = wood
        # Conical tiered whorls from 30% up to the tip + spire leaf on top
        start_y = max(2, int(height * 0.28))
        for yy in range(start_y, height + 1):
            t = (yy - start_y) / max(1.0, height - start_y)
            ring_r = canopy_r * (1.0 - t * 0.85) * (0.72 if (yy % 2 == 1) else 1.0)
            if ring_r >= 0.8:
                _leaf_cloud(states, (bx + 0.5, by + yy + 0.3, bz + 0.5), (ring_r, 0.85, ring_r), leaf, seed + yy)
        states[(bx, by + height, bz)] = leaf
        states[(bx, by + height + 1, bz)] = leaf
        return states

    if species == "palm":
        angle = (seed % 360) * math.pi / 180.0
        lean = float(args.get("lean") if args.get("lean") is not None else 2.6)
        # Gracefully curved trunk
        pts = []
        for i in range(height + 1):
            t = i / height
            shift = lean * (t ** 1.6)
            pts.append((bx + 0.5 + math.cos(angle) * shift, by + i + 0.2, bz + 0.5 + math.sin(angle) * shift))
        for p0, p1 in zip(pts, pts[1:]):
            _draw_segment(states, p0, p1, wood, 0.45)
        crown = pts[-1]
        n_fronds = 7
        for f_idx in range(n_fronds):
            fa = angle + f_idx * (2.0 * math.pi / n_fronds)
            steps_f = max(4, int(round(canopy_r * 2)))
            for s in range(1, steps_f + 1):
                u = s / steps_f
                dist = canopy_r * u
                arch_y = math.sin(u * math.pi * 0.75) * 1.1 - (u ** 2.2) * 1.8
                fx = int(math.floor(crown[0] + math.cos(fa) * dist))
                fy = int(math.floor(crown[1] + arch_y))
                fz = int(math.floor(crown[2] + math.sin(fa) * dist))
                states.setdefault((fx, fy, fz), leaf)
        states.setdefault((int(math.floor(crown[0])), int(math.floor(crown[1])) + 1, int(math.floor(crown[2]))), leaf)
        return states

    if species == "giant_mushroom":
        lean_x = ((seed % 5) - 2) * 0.35
        lean_z = (((seed // 7) % 5) - 2) * 0.35
        p_base = (bx + 0.5, float(by), bz + 0.5)
        p_mid = (bx + 0.5 + lean_x * 0.6, by + height * 0.5, bz + 0.5 + lean_z * 0.6)
        p_top = (bx + 0.5 + lean_x, float(by + height), bz + 0.5 + lean_z)
        _draw_segment(states, p_base, p_mid, wood, 0.55)
        _draw_segment(states, p_mid, p_top, wood, 0.45)
        is_brown = "brown" in leaf
        if is_brown:
            _leaf_cloud(states, p_top, (canopy_r * 1.15, 1.1, canopy_r * 1.15), leaf, seed)
        else:
            # Classic domed red mushroom cap hollow underneath
            cx_m, cy_m, cz_m = p_top
            for x in range(int(cx_m - canopy_r - 1), int(cx_m + canopy_r + 2)):
                for y in range(int(cy_m - 1), int(cy_m + canopy_r * 0.85 + 2)):
                    for z in range(int(cz_m - canopy_r - 1), int(cz_m + canopy_r + 2)):
                        if y < cy_m - 0.6:
                            continue
                        d = math.sqrt(((x + 0.5 - cx_m) / canopy_r) ** 2
                                      + (max(0.0, (y + 0.5 - cy_m)) / (canopy_r * 0.8)) ** 2
                                      + ((z + 0.5 - cz_m) / canopy_r) ** 2)
                        if 0.68 <= d <= 1.04:
                            states.setdefault((x, y, z), leaf)
        return states

    # Broadleaf organic trees: oak, sakura/cherry, willow, birch
    lean_scale = 2.0 if species in ("sakura", "cherry") else (1.1 if species == "willow" else 0.7)
    lean_ang = ((seed * 29) % 360) * math.pi / 180.0
    trunk_top = (
        bx + 0.5 + math.cos(lean_ang) * lean_scale,
        by + height * 0.62,
        bz + 0.5 + math.sin(lean_ang) * lean_scale,
    )
    trunk_mid = (
        bx + 0.5 + math.cos(lean_ang) * lean_scale * 0.35,
        by + height * 0.32,
        bz + 0.5 + math.sin(lean_ang) * lean_scale * 0.35,
    )
    trunk_r = 0.85 if (height >= 10 and species in ("oak", "willow")) else 0.5
    _draw_segment(states, (bx + 0.5, float(by), bz + 0.5), trunk_mid, wood, trunk_r)
    _draw_segment(states, trunk_mid, trunk_top, wood, max(0.45, trunk_r - 0.2))

    # Root flares on mature trees
    if height >= 7 and species in ("oak", "sakura", "cherry", "willow"):
        for r_i in range(4):
            ra = lean_ang + r_i * (math.pi / 2.0) + 0.4
            rx_cell = bx + int(round(math.cos(ra)))
            rz_cell = bz + int(round(math.sin(ra)))
            states[(rx_cell, by, rz_cell)] = wood

    n_branches = 5 if species in ("oak", "sakura", "cherry", "willow") else 4
    branch_tips: list[tuple[float, float, float]] = [
        (trunk_top[0], by + height * 0.88, trunk_top[2])
    ]
    _draw_segment(states, trunk_top, branch_tips[0], wood, 0.45)

    for b_i in range(n_branches):
        ba = lean_ang + b_i * (2.0 * math.pi / n_branches) + ((seed + b_i * 17) % 11 - 5) * 0.05
        reach = canopy_r * (0.68 + 0.16 * ((b_i + seed) % 2))
        tip = (
            trunk_top[0] + math.cos(ba) * reach,
            trunk_top[1] + height * (0.18 if species in ("sakura", "cherry") else 0.25),
            trunk_top[2] + math.sin(ba) * reach,
        )
        _draw_segment(states, trunk_top, tip, wood, 0.45)
        branch_tips.append(tip)

    flatness = 0.48 if species in ("sakura", "cherry") else 0.68
    for idx_t, tip in enumerate(branch_tips):
        cr = canopy_r * (0.62 if idx_t > 0 else 0.72)
        _leaf_cloud(states, tip, (cr, max(1.3, cr * flatness), cr), leaf, seed + idx_t * 31)

    if species == "willow":
        # Hanging weeping leaf strands around the outer perimeter of the canopy!
        leaf_cells = [p for p, st in states.items() if st == leaf]
        seen_cols: set[tuple[int, int]] = set()
        for lx, ly, lz in sorted(leaf_cells, key=lambda c: c[1]):
            if (lx, lz) in seen_cols:
                continue
            dist_from_center = math.hypot(lx - trunk_top[0], lz - trunk_top[2])
            if dist_from_center >= canopy_r * 0.55 and surf._hash3(lx, 0, lz, seed + 99) < 0.42:
                seen_cols.add((lx, lz))
                drop_len = 2 + int(surf._hash3(lx, 1, lz, seed + 101) * min(5, max(2, ly - by - 1)))
                for dy in range(1, drop_len + 1):
                    if ly - dy > by:
                        states.setdefault((lx, ly - dy, lz), leaf)

    return states


def run_tree(server, args: dict) -> str:
    try:
        states = plan_tree(args)
    except ValueError as exc:
        raise server.ToolInput(str(exc)) from exc
    return _send_states(server, states, args, f"tree species={args.get('species', 'oak')}")


# --------------------------------------------------------------------------- #
# path: curved terrain-following path, paved road, boardwalk or railway
# --------------------------------------------------------------------------- #
def _interp_2d_or_3d(pts: list[tuple[float, float, float]]) -> list[tuple[float, float, float]]:
    if len(pts) == 2:
        a, b = pts
        steps = max(12, int(math.dist(a, b) * 3))
        return [
            (a[0] + (b[0] - a[0]) * i / steps,
             a[1] + (b[1] - a[1]) * i / steps,
             a[2] + (b[2] - a[2]) * i / steps)
            for i in range(steps + 1)
        ]
    padded = [pts[0]] + list(pts) + [pts[-1]]
    out = []
    for seg in range(len(pts) - 1):
        p0, p1, p2, p3 = padded[seg], padded[seg + 1], padded[seg + 2], padded[seg + 3]
        steps = max(12, int(math.dist(p1, p2) * 3))
        for i in range(steps + (1 if seg == len(pts) - 2 else 0)):
            t = i / steps
            t2, t3 = t * t, t * t * t
            out.append(tuple(
                0.5 * ((2 * p1[k]) + (-p0[k] + p2[k]) * t
                       + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t2
                       + (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * t3)
                for k in range(3)
            ))
    return out


def run_path(server, args: dict) -> str:
    raw_pts = args.get("points")
    if not isinstance(raw_pts, list) or len(raw_pts) < 2 or len(raw_pts) > 32:
        raise server.ToolInput("path needs 'points': 2..32 waypoints ([x,y,z] or [x,z] with follow_terrain=true).")

    style = str(args.get("style") or "garden_path").lower()
    width = max(1.0, min(15.0, float(args.get("width") or (1.0 if style == "railway" else 3.0))))
    follow = server.bool_arg(args, "follow_terrain", any(len(p) == 2 for p in raw_pts))
    seed = int(args.get("seed") or 55)

    ground_y: dict[tuple[int, int], int] = {}
    if follow and not server.bool_arg(args, "preview_only", False):
        server.settle()
        xs = [int(p[0]) for p in raw_pts]
        zs = [int(p[-1]) for p in raw_pts]
        ys = [int(p[1]) for p in raw_pts if len(p) >= 3]
        ref_y = ys[0] if ys else int((server.mod_tool("get_status", {}, timeout=15).get("player") or {}).get("block_pos", [0, 64, 0])[1])
        pad = int(math.ceil(width)) + 3
        s_lo = [min(xs) - pad, max(-64, (min(ys) if ys else ref_y) - 16), min(zs) - pad]
        s_hi = [max(xs) + pad, min(319, (max(ys) if ys else ref_y) + 16), max(zs) + pad]
        limit = int(server.load_mod_config().get("maxScanVolume") or 32768)
        for c_lo, c_hi in server.scan_slices(s_lo, s_hi, limit):
            scan = server.mod_tool("scan_region", {"from": c_lo, "to": c_hi, "include_tags": False, "include_entities": False}, timeout=90)
            for x, y, z, st in server.scan_cells(scan):
                if st and not design.is_air(st):
                    bn = st.split("[", 1)[0].split(":")[-1]
                    if not bn.endswith(("_leaves", "_log", "_wood", "grass", "fern", "flower", "bush", "snow", "vine")):
                        if y > ground_y.get((x, z), -10**9):
                            ground_y[(x, z)] = y

    pts3: list[tuple[float, float, float]] = []
    for p in raw_pts:
        if len(p) == 2:
            gx, gz = int(p[0]), int(p[1])
            gy = ground_y.get((gx, gz), 64)
            pts3.append((gx + 0.5, float(gy), gz + 0.5))
        elif len(p) == 3:
            gx, gy, gz = int(p[0]), int(p[1]), int(p[2])
            if follow and (gx, gz) in ground_y:
                gy = ground_y[(gx, gz)]
            pts3.append((gx + 0.5, float(gy), gz + 0.5))
        else:
            raise server.ToolInput("Each waypoint in 'points' must be [x, y, z] or [x, z].")

    sampled = _interp_2d_or_3d(pts3)
    states: dict[tuple[int, int, int], str] = {}
    clear_h = max(0, min(5, int(args.get("clear_headroom") if args.get("clear_headroom") is not None else 3)))

    if style == "railway":
        ballast = _ns(str(args.get("material") or "minecraft:andesite"))
        powered_interval = max(4, min(24, int(args.get("powered_interval") or 8)))
        # Build 4-connected integer spine so rails connect cleanly at every step
        spine: list[tuple[int, int, int]] = []
        for px, py, pz in sampled:
            cx, cz = int(math.floor(px)), int(math.floor(pz))
            cy = ground_y.get((cx, cz), int(math.floor(py)))
            if not spine:
                spine.append((cx, cy, cz))
            else:
                lx, ly, lz = spine[-1]
                while (lx, lz) != (cx, cz):
                    if abs(cx - lx) >= abs(cz - lz) and cx != lx:
                        lx += 1 if cx > lx else -1
                    elif cz != lz:
                        lz += 1 if cz > lz else -1
                    target_y = ground_y.get((lx, lz), int(round(py)))
                    # Clamp slope to at most 1 vertical block per horizontal step so rails never break!
                    ly = ly + max(-1, min(1, target_y - ly))
                    spine.append((lx, ly, lz))

        for idx, (rx, ry, rz) in enumerate(spine):
            prv = spine[max(0, idx - 1)]
            nxt = spine[min(len(spine) - 1, idx + 1)]
            is_turn = (prv[0] != nxt[0]) and (prv[2] != nxt[2])
            # Vanilla powered_rail cannot curve! Only put powered_rail on straight segments.
            use_powered = (not is_turn) and (idx % powered_interval == 2 or idx in (1, max(0, len(spine) - 2)))
            states[(rx, ry, rz)] = "minecraft:redstone_block" if use_powered else ballast
            states[(rx, ry + 1, rz)] = "minecraft:powered_rail" if use_powered else "minecraft:rail"
            for hy in range(2, 2 + clear_h):
                states[(rx, ry + hy, rz)] = "minecraft:air"
        return _send_states(server, states, args, f"path style=railway ({len(spine)} rail cells)")

    DEFAULT_PALETTES = {
        "garden_path": "dirt_path:5,coarse_dirt:3,gravel:2",
        "paved_road": "stone_bricks:5,andesite:3,cobblestone:2",
        "wooden_boardwalk": "spruce_planks:1",
    }
    if style not in DEFAULT_PALETTES:
        raise server.ToolInput(f"Unknown path style '{style}'. Use garden_path, paved_road, wooden_boardwalk or railway.")

    mix = str(args.get("material") or DEFAULT_PALETTES[style])
    curb = _ns(str(args["curb_block"])) if args.get("curb_block") else (
        "minecraft:stone_brick_slab[type=bottom]" if style == "paved_road" and width >= 4 else None
    )
    railing = _ns(str(args["railing_block"])) if args.get("railing_block") else None
    slab_override = _ns(str(args["slab_block"])) if args.get("slab_block") else (
        "minecraft:spruce_slab" if style == "wooden_boardwalk" else (
            "minecraft:stone_brick_slab" if style == "paved_road" else None
        )
    )

    half_w = width / 2.0
    col_heights: dict[tuple[int, int], float] = {}
    edge_cols: set[tuple[int, int]] = set()
    for idx, (px, py, pz) in enumerate(sampled):
        prv = sampled[max(0, idx - 1)]
        nxt = sampled[min(len(sampled) - 1, idx + 1)]
        tx, tz = nxt[0] - prv[0], nxt[2] - prv[2]
        tlen = math.hypot(tx, tz) or 1.0
        nx, nz = -tz / tlen, tx / tlen
        n_lat = max(2, int(math.ceil(width * 3)))
        for s in range(n_lat + 1):
            off = -half_w + width * s / n_lat
            wx = int(math.floor(px + nx * off))
            wz = int(math.floor(pz + nz * off))
            base_h = float(ground_y[(wx, wz)]) if (follow and (wx, wz) in ground_y) else py
            col_heights[(wx, wz)] = max(col_heights.get((wx, wz), -1e9), base_h)
            if s in (0, n_lat):
                edge_cols.add((wx, wz))

    for (wx, wz), fy in col_heights.items():
        iy = int(math.floor(fy))
        frac = fy - iy
        is_edge = (wx, wz) in edge_cols
        chosen = _pick_mix(mix, wx, iy, wz, seed)
        if is_edge and curb:
            states[(wx, iy, wz)] = chosen
            if not curb.endswith("_slab[type=bottom]"):
                states[(wx, iy, wz)] = curb
            else:
                states[(wx, iy + 1, wz)] = curb
        elif slab_override and 0.25 <= frac < 0.75 and not follow:
            states[(wx, iy, wz)] = chosen
            states[(wx, iy + 1, wz)] = f"{slab_override.split('[', 1)[0]}[type=bottom]"
            iy += 1
        else:
            states[(wx, iy, wz)] = chosen

        if is_edge and railing:
            states[(wx, iy + 1, wz)] = railing
            start_clear = 2
        else:
            start_clear = 1
        for hy in range(start_clear, start_clear + clear_h):
            # dirt_path breaks if covered by a solid block, and walking needs clear air!
            states.setdefault((wx, iy + hy, wz), "minecraft:air")

    return _send_states(server, states, args, f"path style={style} width={width}")
