"""Symmetry/array transforms (`transform`), spiral/turning stairs (`spiral_stairs`),
multi-block architectural fixtures (`fixture`), and room-aware invisible lighting (`illuminate`).
"""
from __future__ import annotations

import math

import architecture as arch
import design

H_DIRS = {
    "north": (0, 0, -1),
    "south": (0, 0, 1),
    "west": (-1, 0, 0),
    "east": (1, 0, 0),
}
CW_DIR = {"north": "east", "east": "south", "south": "west", "west": "north"}
CCW_DIR = {"north": "west", "west": "south", "south": "east", "east": "north"}
OPP_DIR = {"north": "south", "south": "north", "east": "west", "west": "east"}


def _ns(ident: str) -> str:
    s = ident.strip()
    return s if ":" in s else f"minecraft:{s}"


# --------------------------------------------------------------------------- #
# transform: mirror, rotate, linear_array, radial_array
# --------------------------------------------------------------------------- #
def _rotated_dest_around_pivot(lo: list[int], hi: list[int], pivot: list[float], angle: str) -> list[int]:
    """Computes the new lowest north-west corner when box [lo..hi] rotates around [px, py, pz]."""
    px, pz = float(pivot[0]), float(pivot[2])
    # Transform all 4 horizontal cell corners relative to pivot center (px, pz)
    corners = [(lo[0], lo[2]), (hi[0], lo[2]), (lo[0], hi[2]), (hi[0], hi[2])]
    mapped = []
    for cx, cz in corners:
        dx, dz = cx - px, cz - pz
        if angle in ("cw_90", "clockwise_90", "90"):
            nx, nz = px - dz, pz + dx
        elif angle in ("180", "cw_180", "clockwise_180"):
            nx, nz = px - dx, pz - dz
        elif angle in ("ccw_90", "counterclockwise_90", "270", "-90"):
            nx, nz = px + dz, pz - dx
        else:
            nx, nz = cx, cz
        mapped.append((int(round(nx)), int(round(nz))))
    min_x = min(m[0] for m in mapped)
    min_z = min(m[1] for m in mapped)
    return [min_x, lo[1], min_z]


def run_transform(server, args: dict) -> str:
    if not server._mod_has("move_region"):
        raise server.ToolInput("transform needs MCP Builder mod 0.11.0 or newer.")
    a = server.pos_arg(args, "from")
    b = server.pos_arg(args, "to")
    lo = [min(a[i], b[i]) for i in range(3)]
    hi = [max(a[i], b[i]) for i in range(3)]

    action = str(args.get("action") or "mirror").lower()
    dry_run = server.bool_arg(args, "dry_run", False)
    entities = server.bool_arg(args, "entities", True)
    allow_loss = server.bool_arg(args, "allow_container_loss", False)
    wait_s = server.int_arg(args, "wait_seconds", 60, 0, 75)

    def _call_mod(payload: dict) -> dict:
        base = {
            "from": lo, "to": hi,
            "mode": str(args.get("mode") or "copy"),
            "entities": entities,
            "dry_run": dry_run,
            "allow_container_loss": allow_loss,
            **payload,
        }
        res = server.mod_tool("move_region", base, timeout=170)
        if not dry_run:
            server.mark_mutation()
            res = server.finished_job(res, wait_s)
        return res

    if action == "mirror":
        axis = str(args.get("axis") or "x").lower()
        if axis not in ("x", "z", "xz"):
            raise server.ToolInput("mirror 'axis' must be 'x', 'z' or 'xz'.")
        payload: dict = {"mirror": axis}
        if args.get("plane") is not None and args.get("dest") is None and args.get("offset") is None:
            plane = float(args["plane"])
            dest = list(lo)
            if "x" in axis:
                dest[0] = int(round(2 * plane - hi[0]))
            if "z" in axis:
                dest[2] = int(round(2 * plane - hi[2]))
            payload["dest"] = dest
        elif args.get("dest") is not None:
            payload["dest"] = server.pos_arg(args, "dest")
        elif args.get("offset") is not None:
            payload["offset"] = server.pos_arg(args, "offset")
        else:
            raise server.ToolInput("mirror needs 'plane' (mirror coordinate), 'dest', or 'offset'.")
        res = _call_mod(payload)
        return _format_transform_res(server, f"transform mirror axis={axis}", res, dry_run)

    if action == "rotate":
        angle = str(args.get("angle") or args.get("rotate") or "cw_90").lower()
        norm_angle = {"90": "cw_90", "clockwise_90": "cw_90", "270": "ccw_90", "-90": "ccw_90",
                      "counterclockwise_90": "ccw_90", "clockwise_180": "180"}.get(angle, angle)
        if norm_angle not in ("cw_90", "180", "ccw_90"):
            raise server.ToolInput("rotate 'angle' must be cw_90, 180 or ccw_90.")
        payload = {"rotate": norm_angle}
        if args.get("pivot") is not None and args.get("dest") is None and args.get("offset") is None:
            piv = [float(v) for v in args["pivot"]]
            if len(piv) != 3:
                raise server.ToolInput("'pivot' must be [x, y, z].")
            payload["dest"] = _rotated_dest_around_pivot(lo, hi, piv, norm_angle)
        elif args.get("dest") is not None:
            payload["dest"] = server.pos_arg(args, "dest")
        elif args.get("offset") is not None:
            payload["offset"] = server.pos_arg(args, "offset")
        else:
            # Default: rotate in place around its own lowest NW corner
            payload["dest"] = lo
        res = _call_mod(payload)
        return _format_transform_res(server, f"transform rotate angle={norm_angle}", res, dry_run)

    if action == "linear_array":
        count = server.int_arg(args, "count", 2, 1, 32)
        step = args.get("step") if args.get("step") is not None else args.get("offset")
        if step is None:
            raise server.ToolInput("linear_array needs 'step' (or 'offset') [dx, dy, dz] and 'count'.")
        step_xyz = [int(v) for v in step]
        payload = {"mode": "copy", "repeat": count, "offset": step_xyz}
        if args.get("dest") is not None:
            payload = {"mode": "copy", "repeat": count, "dest": server.pos_arg(args, "dest"), "step": step_xyz}
        res = _call_mod(payload)
        return _format_transform_res(server, f"transform linear_array count={count} step={step_xyz}", res, dry_run)

    if action == "radial_array":
        if args.get("pivot") is None:
            raise server.ToolInput("radial_array needs 'pivot' [x, y, z] (center of 4-way or 2-way symmetry).")
        piv = [float(v) for v in args["pivot"]]
        if len(piv) != 3:
            raise server.ToolInput("'pivot' must be [x, y, z].")
        count = int(args.get("count") or 4)
        if count not in (2, 4):
            raise server.ToolInput("radial_array 'count' must be 4 (every 90°) or 2 (180° opposite).")
        angles = ["180"] if count == 2 else ["cw_90", "180", "ccw_90"]
        parts = []
        for ang in angles:
            dest = _rotated_dest_around_pivot(lo, hi, piv, ang)
            res = _call_mod({"mode": "copy", "rotate": ang, "dest": dest})
            parts.append(_format_transform_res(server, f"  sector {ang} -> dest={dest}", res, dry_run))
        return f"transform radial_array count={count} pivot={piv}\n" + "\n".join(parts)

    raise server.ToolInput(f"Unknown transform action '{action}'. Use mirror, rotate, linear_array or radial_array.")


def _format_transform_res(server, header: str, res: dict, dry_run: bool) -> str:
    if dry_run or res.get("dry_run"):
        lines = [f"{header}: DRY RUN - nothing was changed"]
    else:
        lines = [f"{header}: {server.summarize_job(res)}"]
    for key in ("copies", "blocks_to_change", "block_data", "entities", "destination_blocks_replaced"):
        if res.get(key) is not None:
            lines.append(f"  {key}: {res[key]}")
    lines += [f"  note: {n}" for n in res.get("notes") or []]
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# spiral_stairs: spiral, l_turn, u_turn
# --------------------------------------------------------------------------- #
def _infer_slab_and_full(stair_or_slab_block: str) -> tuple[str, str, str]:
    """Returns (stair_id, slab_id, full_id) from any stair/slab/planks block id."""
    b = _ns(stair_or_slab_block).split("[", 1)[0]
    base = b
    for suf in ("_stairs", "_slab", "_planks", "_bricks"):
        if b.endswith(suf):
            base = b[: -len(suf)]
            break
    if base.endswith(("stone_brick", "deepslate_brick", "deepslate_tile", "mud_brick", "nether_brick", "prismarine_brick", "polished_blackstone_brick")):
        full_id = f"{base}s"
    elif base.split(":")[-1] in ("oak", "spruce", "birch", "jungle", "acacia", "dark_oak", "mangrove", "cherry", "pale_oak", "bamboo", "crimson", "warped"):
        full_id = f"{base}_planks"
    elif base.endswith("brick"):
        full_id = f"{base}s"
    elif base.endswith("quartz"):
        full_id = f"{base}_block"
    else:
        full_id = base
    return f"{base}_stairs", f"{base}_slab", full_id


def plan_spiral_stairs(args: dict) -> tuple[dict[tuple[int, int, int], str], list[tuple[list[int], list[int]]]]:
    """Pure planner returning (cell->state, protected_boxes)."""
    style = str(args.get("style") or "spiral").lower()
    stair_id, slab_id, full_id = _infer_slab_and_full(str(args.get("block") or "minecraft:spruce_stairs"))
    pillar_id = _ns(str(args.get("pillar_block") or full_id))
    rail_id = _ns(str(args["railing_block"])) if args.get("railing_block") else None
    headroom = max(3, min(6, int(args.get("clear_headroom") or 3)))
    clockwise = str(args.get("handedness") or "cw").lower() not in ("ccw", "counterclockwise", "left")

    states: dict[tuple[int, int, int], str] = {}
    protects: list[tuple[list[int], list[int]]] = []

    if style == "spiral":
        if args.get("center") is None:
            raise ValueError("spiral style='spiral' needs 'center' [x, y, z].")
        cx, y0, cz = (int(v) for v in args["center"])
        radius = int(args.get("radius") or 2)
        height = int(args.get("height") or 6)
        if not 1 <= radius <= 8:
            raise ValueError("spiral 'radius' must be 1..8.")
        if not 2 <= height <= 64:
            raise ValueError("spiral 'height' must be 2..64.")

        # Build ordered perimeter ring around (cx, cz) at Chebyshev radius `r_ring`, walked continuously.
        def _ring_order(r: int) -> list[tuple[int, int]]:
            top_edge = [(dx, -r) for dx in range(-r, r)]
            right_edge = [(r, dz) for dz in range(-r, r)]
            bot_edge = [(dx, r) for dx in range(r, -r, -1)]
            left_edge = [(-r, dz) for dz in range(r, -r, -1)]
            pts = top_edge + right_edge + bot_edge + left_edge
            return pts if clockwise else list(reversed(pts))

        outer_ring = _ring_order(radius)
        n_ring = len(outer_ring)
        # Each angular step rises 0.5 blocks; for large radii group 2 perimeter cells per tread so slope stays comfortable
        cells_per_half_step = max(1, n_ring // 16)
        total_half_steps = height * 2

        # Center column
        for yy in range(y0, y0 + height + headroom):
            states[(cx, yy, cz)] = pillar_id

        for h_step in range(total_half_steps + 1):
            cur_y = y0 + (h_step // 2)
            is_top_half = (h_step % 2) == 1
            tread_state = full_id if is_top_half else f"{slab_id}[type=bottom]"
            for sub in range(cells_per_half_step):
                idx = (h_step * cells_per_half_step + sub) % n_ring
                ox, oz = outer_ring[idx]
                # Fill radial spoke from r=1 out to r=radius so wide spirals have solid connected treads!
                steps_r = max(abs(ox), abs(oz))
                for r_step in range(1, steps_r + 1):
                    tx = cx + int(round(ox * r_step / steps_r))
                    tz = cz + int(round(oz * r_step / steps_r))
                    states[(tx, cur_y, tz)] = tread_state
                    # Clear headroom above tread (never overwrite the center pillar!)
                    top_clear = cur_y + headroom + (1 if is_top_half else 0)
                    for air_y in range(cur_y + 1, top_clear + 1):
                        if (tx, air_y, tz) != (cx, air_y, cz):
                            states[(tx, air_y, tz)] = "minecraft:air"

        if args.get("enclosure_block"):
            enc = _ns(str(args["enclosure_block"]))
            r_out = radius + 1
            for dx, dz in _ring_order(r_out):
                for yy in range(y0, y0 + height + headroom):
                    states.setdefault((cx + dx, yy, cz + dz), enc)

        protects.append(([cx - radius, y0 + 1, cz - radius], [cx + radius, y0 + height + headroom, cz + radius]))
        return states, protects

    if style in ("l_turn", "u_turn"):
        if args.get("start") is None or args.get("direction") is None:
            raise ValueError(f"{style} needs 'start' [x,y,z] and 'direction' (north/south/east/west).")
        sx, sy, sz = (int(v) for v in args["start"])
        dir1 = str(args["direction"]).lower()
        if dir1 not in H_DIRS:
            raise ValueError("'direction' must be north, south, east or west.")
        turn = str(args.get("turn") or "right").lower()
        if turn not in ("left", "right"):
            raise ValueError("'turn' must be 'left' or 'right'.")
        width = max(1, min(6, int(args.get("width") or 2)))
        n1 = max(1, min(32, int(args.get("steps_first") or 4)))
        n2 = max(1, min(32, int(args.get("steps_second") or 4)))
        support_id = _ns(str(args.get("support_block") or full_id))

        lat1_name = CW_DIR[dir1] if turn == "right" else CCW_DIR[dir1]
        f1 = H_DIRS[dir1]
        r1 = H_DIRS[lat1_name]

        # Flight 1: step i (0..n1-1) climbs along dir1
        for i in range(n1):
            y = sy + i
            for w in range(width):
                px = sx + f1[0] * i + r1[0] * w
                pz = sz + f1[2] * i + r1[2] * w
                states[(px, y, pz)] = f"{stair_id}[facing={dir1},half=bottom]"
                if i > 0:
                    states[(px, y - 1, pz)] = f"{stair_id}[facing={OPP_DIR[dir1]},half=top]"
                for hy in range(1, headroom + 1):
                    states[(px, y + hy, pz)] = "minecraft:air"

        # Landing at y_land = sy + n1 - 1 (flush with top step? No: flight 1 has steps at sy..sy+n1-1, so landing is at sy + n1!)
        y_land = sy + n1
        land_start_x = sx + f1[0] * n1
        land_start_z = sz + f1[2] * n1

        if style == "l_turn":
            # Landing is width x width
            for d_f in range(width):
                for w in range(width):
                    lx = land_start_x + f1[0] * d_f + r1[0] * w
                    lz = land_start_z + f1[2] * d_f + r1[2] * w
                    states[(lx, y_land - 1, lz)] = support_id
                    for hy in range(0, headroom + 1):
                        states[(lx, y_land + hy, lz)] = "minecraft:air"
            dir2 = lat1_name
            f2 = H_DIRS[dir2]
            # Flight 2 exits the landing from its inner/turn edge along dir2!
            # Across flight 2, width runs along dir1 (`d_f` = 0..width-1).
            for j in range(n2):
                y = y_land + j
                for d_f in range(width):
                    px = land_start_x + f1[0] * d_f + r1[0] * (width + j)
                    pz = land_start_z + f1[2] * d_f + r1[2] * (width + j)
                    states[(px, y, pz)] = f"{stair_id}[facing={dir2},half=bottom]"
                    states[(px, y - 1, pz)] = f"{stair_id}[facing={OPP_DIR[dir2]},half=top]"
                    for hy in range(1, headroom + 1):
                        states[(px, y + hy, pz)] = "minecraft:air"
        else:
            # U-turn: 1-block stairwell gap (`gap = 1`) between flight 1 and flight 2; landing spans 2*width + gap across `r1`!
            gap = int(args.get("well_gap") if args.get("well_gap") is not None else 1)
            total_lat = 2 * width + gap
            for d_f in range(width):
                for w in range(total_lat):
                    lx = land_start_x + f1[0] * d_f + r1[0] * w
                    lz = land_start_z + f1[2] * d_f + r1[2] * w
                    states[(lx, y_land - 1, lz)] = support_id
                    for hy in range(0, headroom + 1):
                        states[(lx, y_land + hy, lz)] = "minecraft:air"
            if rail_id and gap >= 1:
                # Guard rail at the stairwell nose on the landing
                for g_i in range(width, width + gap):
                    rx = land_start_x + r1[0] * g_i
                    rz = land_start_z + r1[2] * g_i
                    states[(rx, y_land, rz)] = rail_id

            dir2 = OPP_DIR[dir1]
            f2 = H_DIRS[dir2]
            for j in range(n2):
                y = y_land + j
                for w in range(width):
                    lat_idx = width + gap + w
                    px = land_start_x + f2[0] * (j + 1) + r1[0] * lat_idx
                    pz = land_start_z + f2[2] * (j + 1) + r1[2] * lat_idx
                    states[(px, y, pz)] = f"{stair_id}[facing={dir2},half=bottom]"
                    states[(px, y - 1, pz)] = f"{stair_id}[facing={OPP_DIR[dir2]},half=top]"
                    for hy in range(1, headroom + 1):
                        states[(px, y + hy, pz)] = "minecraft:air"

        xs = [p[0] for p in states]
        ys = [p[1] for p in states]
        zs = [p[2] for p in states]
        protects.append(([min(xs), sy + 1, min(zs)], [max(xs), max(ys), max(zs)]))
        return states, protects

    raise ValueError(f"Unknown spiral_stairs style '{style}'. Use spiral, l_turn or u_turn.")


def run_spiral_stairs(server, args: dict) -> str:
    try:
        states, protects = plan_spiral_stairs(args)
    except ValueError as exc:
        raise server.ToolInput(str(exc)) from exc

    if server.bool_arg(args, "preview_only", False):
        lo = [min(k[i] for k in states) for i in range(3)]
        shifted = {(k[0] - lo[0], k[1] - lo[1], k[2] - lo[2]): v for k, v in states.items() if not design.is_air(v)}
        return f"spiral_stairs style={args.get('style', 'spiral')} ({len(shifted)} solid blocks, preview_only)\n" + design.render(shifted, max_chars=8000)

    blocks = [{"pos": [x, y, z], "state": st} for (x, y, z), st in sorted(states.items(), key=lambda kv: (kv[0][1], kv[0][2], kv[0][0]))]
    place_args = {k: v for k, v in args.items() if k in (
        "origin", "rotation", "replace_filter", "auto_connect", "auto_waterlog",
        "dry_run", "walk", "ignore_protected", "strict", "wait_seconds",
    )}
    place_args["blocks"] = blocks
    place_args["stair_fix"] = "off"
    place_args["gap_fix"] = "off"
    out = server.t_place(place_args)

    if server.bool_arg(args, "protect", True) and not args.get("dry_run"):
        for idx, (p_lo, p_hi) in enumerate(protects):
            try:
                p_call = {"action": "add", "name": f"stairs_{p_lo[0]}_{p_lo[1]}_{p_lo[2]}_{idx}", "from": p_lo, "to": p_hi}
                for k in ("origin", "rotation"):
                    if args.get(k) is not None:
                        p_call[k] = args[k]
                server.t_protect(p_call)
            except Exception:  # noqa: BLE001
                pass
    return f"spiral_stairs style={args.get('style', 'spiral')} ({len(blocks)} cells)\n{out}"


# --------------------------------------------------------------------------- #
# fixture: multi-part error-free architectural & interior elements
# --------------------------------------------------------------------------- #
def _detect_ceiling_y(server, x: int, y_start: int, z: int, max_scan: int = 32) -> int | None:
    """Scans straight up in the live world to find the lowest non-air ceiling cell above y_start."""
    try:
        scan = server.mod_tool("scan_region", {
            "from": [x, y_start, z],
            "to": [x, y_start + max_scan, z],
            "include_tags": False, "include_entities": False,
        }, timeout=20)
        cells = {cy: st for _, cy, _, st in server.scan_cells(scan) if st is not None}
        for yy in range(y_start + 1, y_start + max_scan + 1):
            st = cells.get(yy)
            if st and not design.is_air(st) and not st.startswith("minecraft:light"):
                return yy
    except Exception:  # noqa: BLE001
        return None
    return None


def plan_fixture(server, args: dict) -> tuple[dict[tuple[int, int, int], str], list[tuple[list[int], list[int]]]]:
    kind = str(args.get("kind") or "").lower()
    if args.get("at") is None:
        raise ValueError("fixture needs 'at' [x, y, z].")
    x, y, z = server.pos_arg(args, "at")
    facing = str(args.get("facing") or "south").lower()
    if facing not in H_DIRS:
        raise ValueError("'facing' must be north, south, east or west.")

    states: dict[tuple[int, int, int], str] = {}
    protects: list[tuple[list[int], list[int]]] = []

    if kind == "double_chest":
        # Chest's OWN left/right looking in `facing` direction:
        # south (+Z): left is +X (east), right is -X (west)
        # north (-Z): left is -X (west), right is +X (east)
        # east  (+X): left is -Z (north), right is +Z (south)
        # west  (-X): left is +Z (south), right is -Z (north)
        chest_id = _ns(str(args.get("block") or "minecraft:chest")).split("[", 1)[0]
        left_step = H_DIRS[CCW_DIR[facing]]
        # `at` is the `type=right` cell (or first cell), and `at + left_step` is `type=left` so both join seamlessly!
        states[(x, y, z)] = f"{chest_id}[facing={facing},type=right]"
        states[(x + left_step[0], y, z + left_step[2])] = f"{chest_id}[facing={facing},type=left]"

    elif kind == "bed":
        color = str(args.get("color") or "red").lower().removeprefix("minecraft:").removesuffix("_bed")
        bed_id = f"minecraft:{color}_bed"
        # `at` is the foot of the bed; `facing` points from foot -> head (head rests against the wall).
        f = H_DIRS[facing]
        states[(x, y, z)] = f"{bed_id}[facing={facing},part=foot]"
        states[(x + f[0], y, z + f[2])] = f"{bed_id}[facing={facing},part=head]"

    elif kind == "end_rod_column":
        # Continuous floor-to-ceiling vertical end_rod column (never stops midway!)
        explicit_h = args.get("height")
        if explicit_h is not None:
            h = max(1, min(64, int(explicit_h)))
        else:
            world_pt = [x, y, z]
            if args.get("origin") is not None:
                orig = server.pos_arg(args, "origin")
                off = server._rotate_offset(x, y, z, str(args.get("rotation") or "none"))
                world_pt = [orig[i] + off[i] for i in range(3)]
            ceil_y = _detect_ceiling_y(server, world_pt[0], world_pt[1], world_pt[2])
            if ceil_y is None:
                raise ValueError("Could not auto-detect ceiling above end_rod_column; specify 'height' explicitly.")
            h = max(1, ceil_y - world_pt[1])
        for i in range(h):
            rod_face = "up" if (i % 2 == 0) else "down"
            states[(x, y + i, z)] = f"minecraft:end_rod[facing={rod_face}]"

    elif kind == "hanging_light":
        # `at` is the lantern cell (or top cell when from_ceiling=true); connects upward to ceiling with unbroken iron_chain!
        lantern_base = _ns(str(args.get("block") or "minecraft:lantern")).split("[", 1)[0]
        chain_id = _ns(str(args.get("chain_block") or "minecraft:iron_chain"))
        if "[axis=" not in chain_id and chain_id.endswith("chain"):
            chain_id = f"{chain_id}[axis=y]"
        drop = args.get("chain_length")
        if drop is not None:
            n_chain = max(0, min(32, int(drop)))
            # `at` is the lantern position, chains extend upward `n_chain` blocks
            states[(x, y, z)] = f"{lantern_base}[hanging=true]"
            for i in range(1, n_chain + 1):
                states[(x, y + i, z)] = chain_id
        else:
            world_pt = [x, y, z]
            if args.get("origin") is not None:
                orig = server.pos_arg(args, "origin")
                off = server._rotate_offset(x, y, z, str(args.get("rotation") or "none"))
                world_pt = [orig[i] + off[i] for i in range(3)]
            ceil_y = _detect_ceiling_y(server, world_pt[0], world_pt[1], world_pt[2])
            if ceil_y is None:
                n_chain = 1
            else:
                n_chain = max(0, ceil_y - world_pt[1] - 1)
            states[(x, y, z)] = f"{lantern_base}[hanging=true]"
            for i in range(1, n_chain + 1):
                states[(x, y + i, z)] = chain_id

    elif kind == "rafli_chair":
        # User's preferred 3x2x2 chair: bottom slab seat, outward-facing *_shelf arms, 2-block closed *_door back
        wood = str(args.get("wood") or "spruce").lower().removeprefix("minecraft:")
        back_dir = OPP_DIR[facing]
        b_vec = H_DIRS[back_dir]
        left_name = CCW_DIR[facing]
        right_name = CW_DIR[facing]
        l_vec, r_vec = H_DIRS[left_name], H_DIRS[right_name]
        states[(x, y, z)] = f"minecraft:{wood}_slab[type=bottom]"
        states[(x + l_vec[0], y, z + l_vec[2])] = f"minecraft:{wood}_shelf[facing={left_name}]"
        states[(x + r_vec[0], y, z + r_vec[2])] = f"minecraft:{wood}_shelf[facing={right_name}]"
        # Door facing points from seat -> backrest so the closed door sits flush against the seat!
        states[(x + b_vec[0], y, z + b_vec[2])] = f"minecraft:{wood}_door[facing={back_dir},half=lower,open=false]"
        states[(x + b_vec[0], y + 1, z + b_vec[2])] = f"minecraft:{wood}_door[facing={back_dir},half=upper,open=false]"

    elif kind == "doorway":
        door_id = _ns(str(args.get("block") or "minecraft:spruce_door")).split("[", 1)[0]
        frame_id = _ns(str(args.get("frame_block") or "minecraft:stone_bricks"))
        width = int(args.get("width") or 1)
        if width not in (1, 2):
            raise ValueError("doorway 'width' must be 1 or 2.")
        lat = H_DIRS[CW_DIR[facing]]
        fwd = H_DIRS[facing]
        # Solid jambs & lintel so panes/bars never touch a door cell
        for side_idx in (-1, width):
            jx, jz = x + lat[0] * side_idx, z + lat[2] * side_idx
            states[(jx, y, jz)] = frame_id
            states[(jx, y + 1, jz)] = frame_id
            states[(jx, y + 2, jz)] = frame_id
        for w in range(width):
            dx, dz = x + lat[0] * w, z + lat[2] * w
            hinge = "left" if w == 0 else "right"
            states[(dx, y, dz)] = f"{door_id}[facing={facing},half=lower,hinge={hinge},open=false]"
            states[(dx, y + 1, dz)] = f"{door_id}[facing={facing},half=upper,hinge={hinge},open=false]"
            states[(dx, y + 2, dz)] = frame_id
            # Guarantee 1 clear cell in front and behind the door at y and y+1
            for sgn in (-1, 1):
                cx_air, cz_air = dx + fwd[0] * sgn, dz + fwd[2] * sgn
                states[(cx_air, y, cz_air)] = "minecraft:air"
                states[(cx_air, y + 1, cz_air)] = "minecraft:air"
        p_pts = [
            (x + lat[0] * w + fwd[0] * s, yy, z + lat[2] * w + fwd[2] * s)
            for w in range(width) for s in (-1, 0, 1) for yy in (y, y + 1)
        ]
        protects.append(([min(p[0] for p in p_pts), y, min(p[2] for p in p_pts)],
                         [max(p[0] for p in p_pts), y + 1, max(p[2] for p in p_pts)]))

    elif kind == "fireplace":
        stone_b = _ns(str(args.get("block") or "minecraft:stone_bricks"))
        stair_b, _, _ = _infer_slab_and_full(stone_b)
        chimney_h = max(3, min(24, int(args.get("chimney_height") or 5)))
        back = H_DIRS[OPP_DIR[facing]]
        lat = H_DIRS[CW_DIR[facing]]
        # 3-wide hearth: campfire in back-center, brick back & sides, stair mantel at y+2, chimney shaft up
        for side in (-1, 1):
            for yy in (0, 1):
                states[(x + lat[0] * side, y + yy, z + lat[2] * side)] = stone_b
                states[(x + lat[0] * side + back[0], y + yy, z + lat[2] * side + back[2])] = stone_b
        states[(x + back[0], y, z + back[2])] = stone_b
        states[(x + back[0], y + 1, z + back[2])] = stone_b
        # Solid firebed under campfire so smoke rises cleanly
        states[(x, y - 1, z)] = stone_b
        states[(x, y, z)] = f"minecraft:campfire[facing={facing},lit=true]"
        states[(x, y + 1, z)] = "minecraft:iron_bars"
        for side in (-1, 0, 1):
            states[(x + lat[0] * side, y + 2, z + lat[2] * side)] = f"{stair_b}[facing={OPP_DIR[facing]},half=top]"
            states[(x + lat[0] * side + back[0], y + 2, z + lat[2] * side + back[2])] = stone_b
        for cy in range(3, chimney_h + 1):
            states[(x + back[0], y + cy, z + back[2])] = stone_b
            states[(x, y + cy, z)] = stone_b
    else:
        raise ValueError(
            f"Unknown fixture kind '{kind}'. Use double_chest, bed, end_rod_column, hanging_light, rafli_chair, doorway or fireplace."
        )

    return states, protects


def run_fixture(server, args: dict) -> str:
    try:
        states, protects = plan_fixture(server, args)
    except ValueError as exc:
        raise server.ToolInput(str(exc)) from exc

    blocks = [{"pos": [px, py, pz], "state": st} for (px, py, pz), st in sorted(states.items(), key=lambda kv: (kv[0][1], kv[0][2], kv[0][0]))]
    place_args = {k: v for k, v in args.items() if k in (
        "origin", "rotation", "replace_filter", "auto_connect", "auto_waterlog",
        "dry_run", "walk", "ignore_protected", "strict", "wait_seconds",
    )}
    place_args["blocks"] = blocks
    place_args["stair_fix"] = "off"
    place_args["gap_fix"] = "off"
    out = server.t_place(place_args)

    if protects and server.bool_arg(args, "protect", True) and not args.get("dry_run"):
        for idx, (p_lo, p_hi) in enumerate(protects):
            try:
                p_call = {"action": "add", "name": f"fixture_{p_lo[0]}_{p_lo[1]}_{p_lo[2]}_{idx}", "from": p_lo, "to": p_hi}
                for k in ("origin", "rotation"):
                    if args.get(k) is not None:
                        p_call[k] = args[k]
                server.t_protect(p_call)
            except Exception:  # noqa: BLE001
                pass
    return f"fixture kind={args.get('kind')} ({len(blocks)} blocks)\n{out}"


# --------------------------------------------------------------------------- #
# illuminate: room-aware invisible minecraft:light[level=15] grid
# --------------------------------------------------------------------------- #
def plan_illuminate(grid: dict[tuple[int, int, int], str], args: dict) -> list[tuple[int, int, int]]:
    spacing = max(2, min(8, int(args.get("spacing") or 3)))
    level = max(1, min(15, int(args.get("level") or 15)))
    target_h = max(1, min(8, int(args.get("height_above_floor") or 3)))
    whole_box = bool(args.get("include_open", False))

    report = arch.interior(grid)
    candidate_feet: set[tuple[int, int, int]] = set()

    # Reconstruct enclosed walkable floor cells by flooding from each room's target at feet_y
    if not whole_box and report["rooms"]["count"] > 0:
        lo_b, hi_b = arch.bounds(grid)
        for room in report["rooms"]["examples"]:
            fy = room["feet_y"]
            r_lo, r_hi = room["bounds"]
            for x in range(r_lo[0], r_hi[0] + 1):
                for z in range(r_lo[2], r_hi[2] + 1):
                    if (x - r_lo[0]) % spacing == 0 and (z - r_lo[2]) % spacing == 0:
                        base = (x, fy - 1, z)
                        feet = (x, fy, z)
                        if feet in grid and arch.surface(grid.get(base)) and design.is_air(grid[feet]):
                            candidate_feet.add(feet)
    else:
        lo_b, hi_b = arch.bounds(grid)
        for (x, y, z), st in grid.items():
            if (x - lo_b[0]) % spacing == 0 and (z - lo_b[2]) % spacing == 0:
                if design.is_air(st) and arch.surface(grid.get((x, y - 1, z))):
                    candidate_feet.add((x, y, z))

    lights: list[tuple[int, int, int]] = []
    for fx, fy, fz in sorted(candidate_feet):
        best_y = fy
        for dy in range(1, target_h + 1):
            cand = (fx, fy + dy, fz)
            if cand in grid and design.is_air(grid[cand]):
                best_y = fy + dy
            else:
                break
        if design.is_air(grid.get((fx, best_y, fz), "")):
            lights.append((fx, best_y, fz))
    return lights


def run_illuminate(server, args: dict) -> str:
    if args.get("from") is None or args.get("to") is None:
        raise server.ToolInput("illuminate needs 'from' [x0,y0,z0] and 'to' [x1,y1,z1] (include floor, walls and roof).")
    server.settle()
    a = server.pos_arg(args, "from")
    b = server.pos_arg(args, "to")
    if args.get("origin") is not None:
        orig = server.pos_arg(args, "origin")
        rot = str(args.get("rotation") or "none")
        a = [orig[i] + server._rotate_offset(*a, rot)[i] for i in range(3)]
        b = [orig[i] + server._rotate_offset(*b, rot)[i] for i in range(3)]
    lo = [min(a[i], b[i]) for i in range(3)]
    hi = [max(a[i], b[i]) for i in range(3)]

    limit = int(server.load_mod_config().get("maxScanVolume") or 32768)
    grid: dict[tuple[int, int, int], str] = {}
    for s_lo, s_hi in server.scan_slices(lo, hi, limit):
        scan = server.mod_tool("scan_region", {"from": s_lo, "to": s_hi, "include_tags": False, "include_entities": False}, timeout=90)
        for x, y, z, st in server.scan_cells(scan):
            if st is not None:
                grid[(x, y, z)] = st

    level = max(1, min(15, int(args.get("level") or 15)))
    pts = plan_illuminate(grid, args)
    if not pts:
        return f"illuminate: 0 air cells above detected room floors in {lo}..{hi} (pass include_open=true for unroofed spaces)."

    state = f"minecraft:light[level={level}]"
    blocks = [{"pos": [x, y, z], "state": state} for (x, y, z) in pts]
    out = server.t_place({
        "blocks": blocks,
        "replace_filter": ["minecraft:air", "minecraft:cave_air", "minecraft:light"],
        "auto_connect": False,
        "gap_fix": "off",
        "stair_fix": "off",
        "dry_run": server.bool_arg(args, "dry_run", False),
        "wait_seconds": int(args.get("wait_seconds") or 45),
    })
    return f"illuminate ({len(blocks)} invisible light[level={level}] cells placed)\n{out}"
