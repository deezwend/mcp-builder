"""Parametric 3D curved architecture tools (`dome`, `arch`, `curve`) powered by `mcshape`."""
from __future__ import annotations

import math
import pathlib
import sys

_HERE = pathlib.Path(__file__).resolve().parent
for _cand in (_HERE, _HERE.parent):
    if (_cand / "mcshape").is_dir() and str(_cand) not in sys.path:
        sys.path.insert(0, str(_cand))

from mcshape import compiler, geometry, materials  # noqa: E402

# Reverse lookup so LLMs can pass either "stone_brick" or "minecraft:stone_bricks" / "minecraft:stone_brick_stairs".
_BLOCK_TO_FAMILY: dict[str, str] = {}
for _fam_name, _parts in materials.FAMILIES.items():
    for _role, _bid in _parts.items():
        _BLOCK_TO_FAMILY[_bid] = _fam_name
    _BLOCK_TO_FAMILY[_fam_name] = _fam_name


def normalize_material(raw: str) -> str:
    """Accepts mcshape family names, minecraft block IDs, or weighted mixes ('stone_bricks:7,mossy_stone_bricks:2')."""
    if not raw or not str(raw).strip():
        return "stone_brick"
    pieces = []
    for part in str(raw).split(","):
        token, sep, weight = part.strip().partition(":")
        # Handle "minecraft:stone_bricks" vs "minecraft:stone_bricks:4"
        if token == "minecraft" and weight:
            sub_id, sep2, real_weight = weight.partition(":")
            clean = sub_id.split("[", 1)[0].strip()
            mapped = _BLOCK_TO_FAMILY.get(clean, clean)
            pieces.append(f"{mapped}:{real_weight}" if sep2 else mapped)
        else:
            clean = token.split("[", 1)[0].removeprefix("minecraft:").strip()
            mapped = _BLOCK_TO_FAMILY.get(clean, clean)
            pieces.append(f"{mapped}:{weight}" if sep else mapped)
    joined = ",".join(pieces)
    # Verify mcshape understands it; if it's an arbitrary valid vanilla block without stairs, wrap as full-only family.
    try:
        materials.parse(joined)
        return joined
    except ValueError:
        first = pieces[0].split(":")[0]
        materials.FAMILIES[first] = {"full": first}
        return joined


def _send_compiled(server, states: dict[tuple[int, int, int], str], args: dict, summary_header: str) -> str:
    if not states:
        raise server.ToolInput("Shape compiled to 0 blocks; check dimensions/thickness.")
    if server.bool_arg(args, "preview_only", False):
        lo = [min(k[i] for k in states) for i in range(3)]
        shifted = {(k[0] - lo[0], k[1] - lo[1], k[2] - lo[2]): v for k, v in states.items()}
        rendered = server.design.render_cross_section(shifted, axis="z", max_chars=8000)
        return f"{summary_header} ({len(states)} blocks, preview_only)\n{rendered}"

    blocks = [{"pos": [int(x), int(y), int(z)], "state": st} for (x, y, z), st in sorted(states.items(), key=lambda kv: (kv[0][1], kv[0][2], kv[0][0]))]
    max_cells = int(server.load_mod_config().get("maxBlocksPerCall") or 100000)
    if len(blocks) > max_cells and not args.get("dry_run"):
        # Chunk bottom-up so supports settle cleanly
        chunk = min(max_cells, 8000)
        sent = 0
        last_text = ""
        for i in range(0, len(blocks), chunk):
            batch_args = {**args, "blocks": blocks[i:i + chunk]}
            last_text = server.t_place(batch_args)
            sent += len(blocks[i:i + chunk])
        return f"{summary_header} ({sent} blocks in {math.ceil(len(blocks)/chunk)} chunks)\n{last_text}"

    place_args = {k: v for k, v in args.items() if k in (
        "origin", "rotation", "replace_filter", "auto_connect", "auto_waterlog",
        "dry_run", "walk", "ignore_protected", "strict", "stair_fix", "gap_fix",
        "glazing_fix", "max_listed", "allow_container_loss", "wait_seconds",
    )}
    place_args["blocks"] = blocks
    return f"{summary_header} ({len(blocks)} blocks)\n{server.t_place(place_args)}"


def _onion_radius(t: float) -> float:
    """Normalized radius profile r(t) for t in [0, 1] (base to apex) of an onion dome."""
    if t < 0.35:
        # Bulge outward from 0.86 to 1.08
        u = t / 0.35
        return 0.86 + 0.22 * math.sin(u * math.pi * 0.65)
    # Taper smoothly with an S-curve toward a pointed spire at t=1
    u = (t - 0.35) / 0.65
    return 1.05 * ((1.0 - u) ** 1.35)


def run_dome(server, args: dict) -> str:
    style = str(args.get("style") or "hemisphere").lower()
    mat = normalize_material(str(args.get("material") or "stone_brick"))
    rib_mat = normalize_material(str(args["rib_material"])) if args.get("rib_material") else None
    thickness = float(args["thickness"]) if args.get("thickness") is not None else 1.35
    hollow = thickness > 0 and not server.bool_arg(args, "solid", False)

    if args.get("from") is not None and args.get("to") is not None:
        a = server.pos_arg(args, "from")
        b = server.pos_arg(args, "to")
        x0, y0, z0 = min(a[0], b[0]), min(a[1], b[1]), min(a[2], b[2])
        x1, y1, z1 = max(a[0], b[0]) + 1, max(a[1], b[1]) + 1, max(a[2], b[2]) + 1
        cx, cz = (x0 + x1) / 2.0, (z0 + z1) / 2.0
        rx, rz = (x1 - x0) / 2.0, (z1 - z0) / 2.0
        radius = (rx + rz) / 2.0
        default_h = (y1 - y0) if y1 - y0 > 1 else radius
    elif args.get("center") is not None and args.get("radius") is not None:
        c = server.pos_arg(args, "center")
        radius = float(args["radius"])
        if radius < 1.5 or radius > 96:
            raise server.ToolInput("'radius' must be between 1.5 and 96.")
        cx, y0, cz = c[0] + 0.5, float(c[1]), c[2] + 0.5
        rx = rz = radius
        x0, x1 = cx - rx, cx + rx
        z0, z1 = cz - rz, cz + rz
        default_h = (
            radius * 1.35 if style == "onion"
            else radius * 1.25 if style == "pointed"
            else radius * 1.6 if style == "cone"
            else radius
        )
    else:
        raise server.ToolInput("Provide either 'center' [x,y,z] + 'radius' or 'from' + 'to' footprint corners.")

    drum_h = int(args.get("drum_height") or 0)
    if drum_h < 0 or drum_h > 48:
        raise server.ToolInput("'drum_height' must be 0..48.")
    height = float(args.get("height") or default_h)
    if height < 1.5 or height > 128:
        raise server.ToolInput("'height' must be 1.5..128.")

    dome_y = y0 + drum_h
    model = compiler.Model()

    if drum_h > 0:
        outer_drum = geometry.Shape(
            lambda x, y, z: ((x - cx) / rx) ** 2 + ((z - cz) / rz) ** 2 <= 1.0,
            (x0, y0, z0), (x1, dome_y, z1),
        )
        if hollow and rx > thickness and rz > thickness:
            inner_drum = geometry.Shape(
                lambda x, y, z: ((x - cx) / (rx - thickness)) ** 2 + ((z - cz) / (rz - thickness)) ** 2 <= 1.0,
                (x0, y0, z0), (x1, dome_y + 0.2, z1),
            )
            outer_drum = outer_drum - inner_drum
        drum_mat = normalize_material(str(args.get("drum_material") or mat))
        model.add(outer_drum, drum_mat, "drum")

    if style in ("hemisphere", "apsis"):
        clip_box = geometry.box(x0 - 1, dome_y, z0 - 1, x1 + 1, dome_y + height + 1, z1 + 1)
        if style == "apsis":
            facing = str(args.get("facing") or "south").lower()
            if facing == "south":
                clip_box = geometry.box(x0 - 1, dome_y, cz, x1 + 1, dome_y + height + 1, z1 + 1)
            elif facing == "north":
                clip_box = geometry.box(x0 - 1, dome_y, z0 - 1, x1 + 1, dome_y + height + 1, cz)
            elif facing == "east":
                clip_box = geometry.box(cx, dome_y, z0 - 1, x1 + 1, dome_y + height + 1, z1 + 1)
            elif facing == "west":
                clip_box = geometry.box(x0 - 1, dome_y, z0 - 1, cx, dome_y + height + 1, z1 + 1)
            else:
                raise server.ToolInput("apsis 'facing' must be north, south, east or west.")
        outer = geometry.ellipsoid((cx, dome_y, cz), (rx, height, rz)) & clip_box
        if hollow and rx > thickness and rz > thickness and height > thickness:
            inner = geometry.ellipsoid((cx, dome_y, cz), (rx - thickness, height - thickness, rz - thickness)) & clip_box
            outer = outer - inner
        model.add(outer, mat, "dome")

    elif style == "pointed":
        def _in_pointed(x, y, z, r_x, r_z, h):
            if y < dome_y or y > dome_y + h or h <= 0 or r_x <= 0 or r_z <= 0:
                return False
            t = (y - dome_y) / h
            lim = 0.35 * math.sqrt(max(0.0, 1.0 - t * t)) + 0.65 * (1.0 - t ** 1.45)
            return math.hypot((x - cx) / r_x, (z - cz) / r_z) <= lim

        outer = geometry.Shape(lambda x, y, z: _in_pointed(x, y, z, rx, rz, height),
                               (x0 - 1, dome_y, z0 - 1), (x1 + 1, dome_y + height + 1, z1 + 1))
        if hollow and rx > thickness and rz > thickness and height > thickness:
            inner = geometry.Shape(lambda x, y, z: _in_pointed(x, y, z, rx - thickness, rz - thickness, height - thickness),
                                   (x0 - 1, dome_y, z0 - 1), (x1 + 1, dome_y + height + 1, z1 + 1))
            outer = outer - inner
        model.add(outer, mat, "dome")

    elif style == "onion":
        pad_x, pad_z = rx * 1.15, rz * 1.15

        def _in_onion(x, y, z, r_x, r_z, h):
            if y < dome_y or y > dome_y + h or h <= 0 or r_x <= 0 or r_z <= 0:
                return False
            t = (y - dome_y) / h
            return math.hypot((x - cx) / r_x, (z - cz) / r_z) <= _onion_radius(t)

        outer = geometry.Shape(lambda x, y, z: _in_onion(x, y, z, rx, rz, height),
                               (cx - pad_x - 1, dome_y, cz - pad_z - 1), (cx + pad_x + 1, dome_y + height + 1, cz + pad_z + 1))
        if hollow and rx > thickness and rz > thickness and height > thickness:
            inner = geometry.Shape(lambda x, y, z: _in_onion(x, y, z, rx - thickness, rz - thickness, height - thickness),
                                   (cx - pad_x - 1, dome_y, cz - pad_z - 1), (cx + pad_x + 1, dome_y + height + 1, cz + pad_z + 1))
            outer = outer - inner
        model.add(outer, mat, "onion_dome")

    elif style == "cone":
        outer = geometry.Shape(
            lambda x, y, z: dome_y <= y <= dome_y + height and math.hypot((x - cx) / rx, (z - cz) / rz) <= (dome_y + height - y) / height,
            (x0 - 1, dome_y, z0 - 1), (x1 + 1, dome_y + height + 1, z1 + 1),
        )
        if hollow and rx > thickness and rz > thickness and height > thickness * 1.4:
            inner_h = height - thickness * 1.4
            inner = geometry.Shape(
                lambda x, y, z: dome_y <= y <= dome_y + inner_h and math.hypot((x - cx) / (rx - thickness), (z - cz) / (rz - thickness)) <= (dome_y + inner_h - y) / inner_h,
                (x0 - 1, dome_y, z0 - 1), (x1 + 1, dome_y + height, z1 + 1),
            )
            outer = outer - inner
        model.add(outer, mat, "cone")

    elif style in ("barrel_vault", "groin_vault"):
        axis = str(args.get("axis") or ("z" if (z1 - z0) >= (x1 - x0) else "x")).lower()

        def _vault_shell(ax: str):
            span_half = rx if ax == "z" else rz
            mid = cx if ax == "z" else cz

            def _in_v(x, y, z, r_span, h):
                if y < dome_y or y > dome_y + h or r_span <= 0 or h <= 0:
                    return False
                across = x if ax == "z" else z
                return ((across - mid) / r_span) ** 2 + ((y - dome_y) / h) ** 2 <= 1.0

            o = geometry.Shape(lambda x, y, z: _in_v(x, y, z, span_half, height),
                               (x0, dome_y, z0), (x1, dome_y + height + 1, z1))
            i = geometry.Shape(lambda x, y, z: _in_v(x, y, z, max(0.2, span_half - thickness), max(0.2, height - thickness)),
                               (x0, dome_y, z0), (x1, dome_y + height + 1, z1))
            return o, i

        if style == "barrel_vault":
            o, i = _vault_shell(axis)
            model.add(o - i if hollow else o, mat, "barrel_vault")
        else:
            ox, ix = _vault_shell("x")
            oz, iz = _vault_shell("z")
            model.add(((ox | oz) - (ix | iz)) if hollow else (ox | oz), mat, "groin_vault")
    else:
        raise server.ToolInput(
            f"Unknown dome style '{style}'. Use hemisphere, onion, pointed, cone, barrel_vault, groin_vault or apsis."
        )

    if rib_mat and style in ("hemisphere", "pointed", "onion", "cone"):
        # 4 cardinal ribs (N/S/E/W) intersecting the shell cleanly
        rib_w = 0.6
        rib_cross = (
            geometry.box(cx - rib_w, dome_y, z0 - 2, cx + rib_w, dome_y + height + 1, z1 + 2)
            | geometry.box(x0 - 2, dome_y, cz - rib_w, x1 + 2, dome_y + height + 1, cz + rib_w)
        )
        # Re-paint only cells already occupied by the dome shell along the rib planes
        shell_only = model.layers[-1][0] & rib_cross
        model.add(shell_only, rib_mat, "ribs")

    oculus = float(args.get("oculus_radius") or 0)
    if oculus > 0:
        model.carve(geometry.cylinder((cx, cz), oculus, dome_y + height - thickness - 2, dome_y + height + 2))

    states = model.states()
    if server.bool_arg(args, "finial", False) and oculus <= 0:
        top_y = max(y for (_, y, _) in states) + 1
        fx, fz = int(math.floor(cx)), int(math.floor(cz))
        finial_block = str(args.get("finial_block") or "minecraft:lightning_rod")
        if ":" not in finial_block:
            finial_block = "minecraft:" + finial_block
        states[(fx, top_y, fz)] = finial_block
        if style in ("onion", "pointed", "cone"):
            states[(fx, top_y + 1, fz)] = "minecraft:end_rod[facing=up]"

    return _send_compiled(server, states, args, f"dome style={style} material={mat}")


def run_arch(server, args: dict) -> str:
    if args.get("from") is None or args.get("to") is None:
        raise server.ToolInput("arch needs 'from' [x0,y0,z0] and 'to' [x1,y1,z1].")
    a = server.pos_arg(args, "from")
    b = server.pos_arg(args, "to")
    lo = [min(a[i], b[i]) for i in range(3)]
    hi = [max(a[i], b[i]) for i in range(3)]
    span_x = hi[0] - lo[0] + 1
    total_h = hi[1] - lo[1] + 1
    span_z = hi[2] - lo[2] + 1
    if total_h < 3:
        raise server.ToolInput("arch height (to.y - from.y + 1) must be at least 3 blocks.")

    axis = str(args.get("axis") or ("x" if span_x >= span_z else "z")).lower()
    if axis not in ("x", "z"):
        raise server.ToolInput("'axis' must be 'x' (arch spans east-west) or 'z' (arch spans north-south).")
    along_len = span_x if axis == "x" else span_z
    depth_len = span_z if axis == "x" else span_x
    bays = int(args.get("bays") or 1)
    if bays < 1 or bays > 32:
        raise server.ToolInput("'bays' must be 1..32.")
    pillar_w = int(args.get("pillar_width") or 1)
    if along_len < bays * 2 + (bays + 1) * pillar_w:
        raise server.ToolInput(
            f"Span along {axis} ({along_len} blocks) is too narrow for {bays} bay(s) with pillar_width={pillar_w}."
        )

    style = str(args.get("style") or "round").lower()
    mode = str(args.get("mode") or "standing").lower()
    if mode not in ("standing", "carve"):
        raise server.ToolInput("'mode' must be 'standing' (builds pier+spandrel+arch) or 'carve' (carves opening into wall).")

    mat = normalize_material(str(args.get("material") or "stone_brick"))
    pillar_block = str(args.get("pillar_block") or "").strip()
    keystone_block = str(args.get("keystone_block") or "").strip()

    pointed = 0.85 if style == "pointed" else 0.0
    model = compiler.Model()

    # Full enclosing wall/arcade volume
    full_box = geometry.box(lo[0], lo[1], lo[2], hi[0] + 1, hi[1] + 1, hi[2] + 1)
    model.add(full_box, mat, "spandrel")

    clear_width_total = along_len - (bays + 1) * pillar_w
    base_bay_w = clear_width_total // bays
    extra = clear_width_total % bays

    along_start = lo[0] if axis == "x" else lo[2]
    depth_0 = lo[2] if axis == "x" else lo[0]
    depth_1 = (hi[2] + 1) if axis == "x" else (hi[0] + 1)

    cursor = along_start + pillar_w
    openings: list[tuple[float, float, float, float]] = []
    for i in range(bays):
        bw = base_bay_w + (1 if i < extra else 0)
        u0, u1 = float(cursor), float(cursor + bw)
        cursor += bw + pillar_w
        half_w = bw / 2.0
        if style == "segmental":
            rise = min(max(1.2, half_w * 0.55), total_h - 1.5)
        elif style == "pointed":
            rise = min(max(1.8, half_w * 1.25), total_h - 1.5)
        else:
            rise = min(half_w, total_h - 1.5)
        spring = args.get("spring_height")
        spring_y = lo[1] + float(spring) if spring is not None else max(lo[1] + 1.0, hi[1] - rise)
        rise = min(rise, hi[1] - spring_y)

        # mcshape.geometry.arch uses axis="z" when opening spans X and goes through Z; axis="x" when opening spans Z and goes through X!
        geom_axis = "z" if axis == "x" else "x"
        if style == "horseshoe":
            # Horseshoe pinches slightly inward below spring_y and swells slightly above spring_y
            mid = (u0 + u1) / 2.0

            def _hs(x, y, z, _u0=u0, _u1=u1, _mid=mid, _hw=half_w, _sy=spring_y, _r=rise):
                across = x if axis == "x" else z
                if y < lo[1] or y > _sy + _r:
                    return False
                if y < _sy - _hw * 0.35:
                    return abs(across - _mid) <= _hw * 0.84
                dy = (y - _sy) / max(_r, 0.5)
                rad = 1.04 if dy >= -0.35 else 0.84
                return ((across - _mid) / (_hw * rad)) ** 2 + (max(0.0, dy)) ** 2 <= 1.0

            if axis == "x":
                arch_void = geometry.Shape(_hs, (u0 - 1, lo[1], depth_0), (u1 + 1, spring_y + rise + 1, depth_1))
            else:
                arch_void = geometry.Shape(_hs, (depth_0, lo[1], u0 - 1), (depth_1, spring_y + rise + 1, u1 + 1))
        else:
            arch_void = geometry.arch(u0, u1, lo[1], spring_y, depth_0, depth_1, pointed=pointed, rise=rise, axis=geom_axis)
        model.carve(arch_void)
        openings.append((u0, u1, spring_y, rise))

    states = model.states()

    # Optional custom pillar blocks and keystone accents
    if pillar_block:
        pb = pillar_block if ":" in pillar_block else f"minecraft:{pillar_block}"
        p_cursor = along_start
        for i in range(bays + 1):
            for u in range(p_cursor, p_cursor + pillar_w):
                for d in range(int(depth_0), int(depth_1)):
                    for y in range(lo[1], int(openings[min(i, bays - 1)][2]) + 1):
                        cell = (u, y, d) if axis == "x" else (d, y, u)
                        if cell in states:
                            states[cell] = pb
            if i < bays:
                bw = base_bay_w + (1 if i < extra else 0)
                p_cursor += pillar_w + bw

    if keystone_block:
        kb = keystone_block if ":" in keystone_block else f"minecraft:{keystone_block}"
        for u0, u1, spring_y, rise in openings:
            mid_u = int(math.floor((u0 + u1) / 2.0))
            ky = min(hi[1], int(math.floor(spring_y + rise)))
            for d in range(int(depth_0), int(depth_1)):
                cell = (mid_u, ky, d) if axis == "x" else (d, ky, mid_u)
                states[cell] = kb

    if mode == "carve":
        # Explicitly emit air in the carved opening cells so placing into an existing solid wall opens the archway!
        for x in range(lo[0], hi[0] + 1):
            for y in range(lo[1], hi[1] + 1):
                for z in range(lo[2], hi[2] + 1):
                    states.setdefault((x, y, z), "minecraft:air")

    out = _send_compiled(server, states, args, f"arch style={style} bays={bays} axis={axis}")

    if server.bool_arg(args, "protect_passage", False) and not args.get("dry_run") and not args.get("preview_only"):
        for idx, (u0, u1, spring_y, _) in enumerate(openings):
            iu0, iu1 = int(math.ceil(u0)), int(math.floor(u1) - 1)
            if iu1 >= iu0:
                p_from = [iu0, lo[1], int(depth_0)] if axis == "x" else [int(depth_0), lo[1], iu0]
                p_to = [iu1, max(lo[1] + 1, int(spring_y) - 1), int(depth_1) - 1] if axis == "x" else [int(depth_1) - 1, max(lo[1] + 1, int(spring_y) - 1), iu1]
                try:
                    p_args = {"action": "add", "name": f"arch_{lo[0]}_{lo[1]}_{lo[2]}_{idx}", "from": p_from, "to": p_to}
                    for k in ("origin", "rotation"):
                        if args.get(k) is not None:
                            p_args[k] = args[k]
                    server.t_protect(p_args)
                except Exception:  # noqa: BLE001
                    pass
    return out


def _catmull_rom(pts: list[tuple[float, float, float]], samples_per_seg: int = 32) -> list[tuple[float, float, float]]:
    if len(pts) == 2:
        a, b = pts
        return [
            (a[0] + (b[0] - a[0]) * i / samples_per_seg,
             a[1] + (b[1] - a[1]) * i / samples_per_seg,
             a[2] + (b[2] - a[2]) * i / samples_per_seg)
            for i in range(samples_per_seg + 1)
        ]
    padded = [pts[0]] + list(pts) + [pts[-1]]
    curve = []
    for seg in range(len(pts) - 1):
        p0, p1, p2, p3 = padded[seg], padded[seg + 1], padded[seg + 2], padded[seg + 3]
        steps = max(16, int(math.dist(p1, p2) * 4))
        for i in range(steps + (1 if seg == len(pts) - 2 else 0)):
            t = i / steps
            t2, t3 = t * t, t * t * t
            pos = tuple(
                0.5 * ((2 * p1[k]) + (-p0[k] + p2[k]) * t
                       + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t2
                       + (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * t3)
                for k in range(3)
            )
            curve.append(pos)
    return curve


def run_curve(server, args: dict) -> str:
    raw_pts = args.get("points")
    if not isinstance(raw_pts, list) or len(raw_pts) < 2 or len(raw_pts) > 24:
        raise server.ToolInput("'points' must be a list of 2..24 [x, y, z] control points.")
    pts = [(float(p[0]) + 0.5, float(p[1]) + 0.5, float(p[2]) + 0.5) for p in raw_pts]

    sag = float(args.get("sag") or 0.0)
    if len(pts) == 2 and abs(sag) > 0.01:
        # Parabolic catenary between two endpoints (sag > 0 hangs down like a cable, sag < 0 arches up like a bridge rib)
        a, b = pts
        steps = max(24, int(math.dist(a, b) * 4))
        sampled = []
        for i in range(steps + 1):
            t = i / steps
            parabola = 4.0 * t * (1.0 - t) * sag
            sampled.append((
                a[0] + (b[0] - a[0]) * t,
                a[1] + (b[1] - a[1]) * t - parabola,
                a[2] + (b[2] - a[2]) * t,
            ))
    else:
        sampled = _catmull_rom(pts)

    profile = str(args.get("profile") or "ribbon").lower()
    mat = normalize_material(str(args.get("material") or "stone_brick"))
    states: dict[tuple[int, int, int], str] = {}

    if profile == "line":
        # 6-connected voxel chain (never leaves diagonal gaps along thin cables/chains/fences!)
        raw_block = str(args.get("material") or "minecraft:iron_chain")
        fam = materials.FAMILIES.get(raw_block.removeprefix("minecraft:"))
        block_state = f"minecraft:{fam['full']}" if fam else (raw_block if ":" in raw_block else f"minecraft:{raw_block}")
        prev = None
        for px, py, pz in sampled:
            cur = (int(math.floor(px)), int(math.floor(py)), int(math.floor(pz)))
            if prev is not None and cur != prev:
                cx, cy, cz = prev
                while (cx, cy, cz) != cur:
                    dx, dy, dz = cur[0] - cx, cur[1] - cy, cur[2] - cz
                    if abs(dx) >= abs(dy) and abs(dx) >= abs(dz) and dx != 0:
                        cx += 1 if dx > 0 else -1
                    elif abs(dz) >= abs(dy) and dz != 0:
                        cz += 1 if dz > 0 else -1
                    elif dy != 0:
                        cy += 1 if dy > 0 else -1
                    states[(cx, cy, cz)] = block_state
            else:
                states[cur] = block_state
            prev = cur

    elif profile == "tube":
        radius = float(args.get("radius") or 1.5)
        if radius < 0.6 or radius > 16:
            raise server.ToolInput("tube 'radius' must be 0.6..16.")
        hollow = server.bool_arg(args, "hollow", False)
        thickness = float(args.get("thickness") or 1.2)
        xs, ys, zs = [p[0] for p in sampled], [p[1] for p in sampled], [p[2] for p in sampled]
        lo = (min(xs) - radius - 1, min(ys) - radius - 1, min(zs) - radius - 1)
        hi = (max(xs) + radius + 1, max(ys) + radius + 1, max(zs) + radius + 1)
        r2 = radius * radius
        # Subsample points about every 0.45 blocks for fast nearest-point distance check
        dense = sampled[::max(1, len(sampled) // 240)]

        def _near_curve(x, y, z, lim2):
            for qx, qy, qz in dense:
                dx, dy, dz = x - qx, y - qy, z - qz
                if dx * dx + dy * dy + dz * dz <= lim2:
                    return True
            return False

        model = compiler.Model()
        outer = geometry.Shape(lambda x, y, z: _near_curve(x, y, z, r2), lo, hi)
        if hollow and radius > thickness:
            ir2 = (radius - thickness) ** 2
            inner = geometry.Shape(lambda x, y, z: _near_curve(x, y, z, ir2), lo, hi)
            outer = outer - inner
        model.add(outer, mat, "tube")
        states = model.states()

    elif profile == "ribbon":
        width = float(args.get("width") or 3.0)
        thickness = float(args.get("thickness") or 1.0)
        half_w = width / 2.0
        fam = materials.parse(mat)
        slab_id = fam.get("slab")
        full_id = fam["full"]
        railing = str(args.get("railing_block") or "").strip()
        if railing and ":" not in railing:
            railing = f"minecraft:{railing}"

        edge_columns: set[tuple[int, int]] = set()
        deck_top: dict[tuple[int, int], float] = {}
        for idx, (px, py, pz) in enumerate(sampled):
            nxt = sampled[min(idx + 1, len(sampled) - 1)]
            prv = sampled[max(idx - 1, 0)]
            tx, tz = nxt[0] - prv[0], nxt[2] - prv[2]
            tlen = math.hypot(tx, tz) or 1.0
            nx, nz = -tz / tlen, tx / tlen
            steps_w = max(2, int(math.ceil(width * 3)))
            for s in range(steps_w + 1):
                off = -half_w + width * s / steps_w
                wx = int(math.floor(px + nx * off))
                wz = int(math.floor(pz + nz * off))
                key = (wx, wz)
                if py > deck_top.get(key, -1e9):
                    deck_top[key] = py
                if s in (0, steps_w):
                    edge_columns.add(key)

        for (wx, wz), top_y in deck_top.items():
            base_y = int(math.floor(top_y))
            frac = top_y - base_y
            if slab_id and frac < 0.5:
                states[(wx, base_y, wz)] = f"minecraft:{slab_id}[type=bottom]"
                under_top = base_y - 1
            else:
                states[(wx, base_y, wz)] = f"minecraft:{full_id}"
                under_top = base_y - 1
            for extra_d in range(int(max(0, round(thickness) - 1))):
                states[(wx, under_top - extra_d, wz)] = f"minecraft:{full_id}"
            if railing and (wx, wz) in edge_columns:
                # Ensure no gap under fence/railing if deck cell was a bottom slab!
                if states[(wx, base_y, wz)].endswith("[type=bottom]"):
                    states[(wx, base_y, wz)] = f"minecraft:{full_id}"
                states[(wx, base_y + 1, wz)] = railing
    else:
        raise server.ToolInput(f"Unknown curve profile '{profile}'. Use ribbon, tube or line.")

    return _send_compiled(server, states, args, f"curve profile={profile} points={len(raw_pts)}")
