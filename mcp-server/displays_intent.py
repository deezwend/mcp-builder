"""Intent-level hybrid display tools (`signage` and `prop`).

Turns high-level architectural and interior intent (shop fascia signs, hanging street signs,
menu boards, scoreboards, door plaques, angled timber beams, awnings, window mullions, wheels,
shelf merchandise, table settings, wall racks, desk setups) into coordinated `build_display`
entries so the agent enriches builds naturally without hand-writing summon/transformation math.
"""
from __future__ import annotations

import hashlib
import math

FACE_STEP = {
    "north": (0, 0, -1),
    "south": (0, 0, 1),
    "west": (-1, 0, 0),
    "east": (1, 0, 0),
}
# Reader looks AT `face`, so reader's right-hand direction is counter-clockwise from `face`.
READER_RIGHT = {
    "south": (-1, 0, 0),
    "north": (1, 0, 0),
    "east": (0, 0, -1),
    "west": (0, 0, 1),
}
ROT_ORDER = ("none", "clockwise_90", "clockwise_180", "counterclockwise_90")
FACE_CW = {"north": "east", "east": "south", "south": "west", "west": "north"}

SHELF_THEMES = {
    "bakery": ["minecraft:bread", "minecraft:cookie", "minecraft:cake", "minecraft:pumpkin_pie"],
    "cafe": ["minecraft:cookie", "minecraft:cake", "minecraft:sweet_berries", "minecraft:honey_bottle"],
    "market": ["minecraft:apple", "minecraft:golden_apple", "minecraft:bread", "minecraft:carrot", "minecraft:melon_slice"],
    "blacksmith": ["minecraft:iron_sword", "minecraft:iron_pickaxe", "minecraft:iron_axe", "minecraft:iron_ingot"],
    "alchemy": ["minecraft:potion", "minecraft:glass_bottle", "minecraft:amethyst_shard", "minecraft:blaze_powder"],
    "library": ["minecraft:book", "minecraft:writable_book", "minecraft:enchanted_book", "minecraft:spyglass"],
    "hardware": ["minecraft:iron_pickaxe", "minecraft:shears", "minecraft:lantern", "minecraft:iron_ingot"],
    "butcher": ["minecraft:cooked_beef", "minecraft:cooked_porkchop", "minecraft:cooked_chicken", "minecraft:beef"],
    "florist": ["minecraft:poppy", "minecraft:cornflower", "minecraft:allium", "minecraft:oxeye_daisy"],
    "electronics": ["minecraft:compass", "minecraft:clock", "minecraft:redstone", "minecraft:repeater"],
}

RACK_THEMES = {
    "tools": ["minecraft:iron_pickaxe", "minecraft:iron_axe", "minecraft:iron_shovel"],
    "weapons": ["minecraft:iron_sword", "minecraft:shield", "minecraft:bow"],
    "kitchen": ["minecraft:iron_sword", "minecraft:bowl", "minecraft:Golden_Carrot".lower()],
    "fishing": ["minecraft:fishing_rod", "minecraft:cod", "minecraft:tropical_fish"],
}


def _ns(ident: str) -> str:
    s = ident.strip()
    return s if ":" in s else f"minecraft:{s}"


def _rot_vec(dx: float, dy: float, dz: float, rotation: str) -> tuple[float, float, float]:
    if rotation == "clockwise_90":
        return (-dz, dy, dx)
    if rotation == "clockwise_180":
        return (-dx, dy, -dz)
    if rotation == "counterclockwise_90":
        return (dz, dy, -dx)
    return (dx, dy, dz)


def _rot_cell(x: int, y: int, z: int, origin: list[int] | None, rotation: str) -> list[int]:
    if not origin:
        return [int(x), int(y), int(z)]
    rx, ry, rz = _rot_vec(x, y, z, rotation)
    return [int(origin[0] + rx), int(origin[1] + ry), int(origin[2] + rz)]


def _rot_point(pt: list[float], origin: list[int] | None, rotation: str) -> list[float]:
    if not origin:
        return [round(float(pt[0]), 4), round(float(pt[1]), 4), round(float(pt[2]), 4)]
    # Local continuous coordinates rotate around local block (0,0,0) center (0.5, 0, 0.5).
    rx, ry, rz = _rot_vec(float(pt[0]) - 0.5, float(pt[1]), float(pt[2]) - 0.5, rotation)
    return [round(origin[0] + 0.5 + rx, 4), round(origin[1] + ry, 4), round(origin[2] + 0.5 + rz, 4)]


def _rot_face(face: str, rotation: str) -> str:
    steps = ROT_ORDER.index(rotation) if rotation in ROT_ORDER else 0
    out = face
    for _ in range(steps):
        out = FACE_CW[out]
    return out


def _auto_tag(prefix: str, seed: str) -> str:
    digest = hashlib.sha1(seed.encode("utf-8")).hexdigest()[:8]
    return f"{prefix}_{digest}"


def _wall_span_center(server, args, origin, rotation) -> tuple[list[float], float, float]:
    """Returns (wall_face_center_xyz, span_width, span_height) in world space."""
    face = _rot_face(str(args.get("face") or "").lower(), rotation)
    if face not in FACE_STEP:
        raise server.ToolInput("'face' is required and must be north, south, east or west.")
    fx, _, fz = FACE_STEP[face]
    if args.get("from") is not None and args.get("to") is not None:
        a = _rot_cell(*server.pos_arg(args, "from"), origin, rotation)
        b = _rot_cell(*server.pos_arg(args, "to"), origin, rotation)
        lo = [min(a[i], b[i]) for i in range(3)]
        hi = [max(a[i], b[i]) for i in range(3)]
        cx = (lo[0] + hi[0] + 1) / 2.0
        cy = (lo[1] + hi[1] + 1) / 2.0
        cz = (lo[2] + hi[2] + 1) / 2.0
        span_w = (hi[0] - lo[0] + 1) if fx == 0 else (hi[2] - lo[2] + 1)
        span_h = hi[1] - lo[1] + 1
        face_x = (hi[0] + 1.0 if fx > 0 else float(lo[0])) if fx != 0 else cx
        face_z = (hi[2] + 1.0 if fz > 0 else float(lo[2])) if fz != 0 else cz
        return [face_x, cy, face_z], float(span_w), float(span_h)
    if args.get("wall") is not None:
        w = _rot_cell(*server.pos_arg(args, "wall"), origin, rotation)
        face_x = w[0] + 0.5 + fx * 0.5
        face_z = w[2] + 0.5 + fz * 0.5
        return [face_x, w[1] + 0.5, face_z], float(args.get("width") or 3.0), float(args.get("height") or 1.0)
    if args.get("at") is not None:
        pt = [float(v) for v in args["at"]]
        if len(pt) != 3:
            raise server.ToolInput("'at' must be [x, y, z].")
        return _rot_point(pt, origin, rotation), float(args.get("width") or 3.0), float(args.get("height") or 1.0)
    raise server.ToolInput("Provide 'wall' [x,y,z] (or 'from'+'to' wall span, or 'at') together with 'face'.")


def _shift(anchor: list[float], face: str, right: float = 0.0, up: float = 0.0, out: float = 0.0) -> list[float]:
    fx, _, fz = FACE_STEP[face]
    rx, _, rz = READER_RIGHT[face]
    return [
        round(anchor[0] + rx * right + fx * out, 4),
        round(anchor[1] + up, 4),
        round(anchor[2] + rz * right + fz * out, 4),
    ]


def _framed_board(anchor: list[float], face: str, width: float, height: float,
                  board_block: str, frame_block: str | None, depth: float = 0.12,
                  frame_thickness: float = 0.09, glow: bool = False) -> list[dict]:
    """Builds a 3D signboard backing + optional 4-piece relief border using block_displays."""
    out = [{
        "kind": "block",
        "block": _ns(board_block),
        "at": _shift(anchor, face, 0.0, -height / 2.0, depth / 2.0 + 0.01),
        "face": face,
        "size": [round(width, 3), round(height, 3), round(depth, 3)],
        "brightness": [15, 15] if glow else [11, 15],
    }]
    if frame_block and frame_block.lower() != "none":
        fb = _ns(frame_block)
        fd = round(depth + 0.04, 3)
        ft = frame_thickness
        # Top & bottom bars
        for sign_y in (-1, 1):
            cy = sign_y * (height / 2.0 - ft / 2.0)
            out.append({
                "kind": "block", "block": fb, "face": face,
                "at": _shift(anchor, face, 0.0, cy - ft / 2.0, fd / 2.0 + 0.01),
                "size": [round(width + ft * 0.4, 3), round(ft, 3), fd],
                "brightness": [12, 15],
            })
        # Left & right bars
        inner_h = max(0.05, height - 2 * ft)
        for sign_x in (-1, 1):
            cx = sign_x * (width / 2.0 - ft / 2.0)
            out.append({
                "kind": "block", "block": fb, "face": face,
                "at": _shift(anchor, face, cx, -inner_h / 2.0, fd / 2.0 + 0.01),
                "size": [round(ft, 3), round(inner_h, 3), fd],
                "brightness": [12, 15],
            })
    return out


def plan_signage(server, args: dict) -> tuple[list[dict], str]:
    kind = str(args.get("kind") or "shop_sign").lower()
    origin = server.pos_arg(args, "origin") if args.get("origin") is not None else None
    rotation = str(args.get("rotation") or "none")
    if rotation not in ROT_ORDER:
        raise server.ToolInput(f"Invalid rotation '{rotation}'.")

    raw_face = str(args.get("face") or "").lower()
    face = _rot_face(raw_face, rotation) if raw_face in FACE_STEP else ""
    anchor, span_w, span_h = _wall_span_center(server, args, origin, rotation)
    width = float(args.get("width") or max(1.6, span_w if args.get("from") else 3.2))
    height = float(args.get("height") or max(0.85, span_h if args.get("from") else 1.1))
    text = str(args.get("text") or "").strip()
    subtitle = str(args.get("subtitle") or "").strip()
    color = str(args.get("color") or "gold")
    sub_color = str(args.get("subtitle_color") or "white")
    board_block = str(args.get("board_block") or "minecraft:dark_oak_planks")
    frame_block = args.get("frame_block", "minecraft:stripped_spruce_log")
    icon = str(args.get("icon") or "").strip()
    glow = server.bool_arg(args, "glow", True)

    if not text and kind != "scoreboard":
        raise server.ToolInput("'text' is required for signage.")

    displays: list[dict] = []

    if kind == "shop_sign":
        depth = 0.12
        displays.extend(_framed_board(anchor, face, width, height, board_block, frame_block, depth=depth, glow=False))
        front_out = depth + 0.045
        icon_pad = 0.0
        if icon:
            icon_size = round(min(height * 0.56, width * 0.22, 0.75), 3)
            sides = str(args.get("icon_sides") or "left").lower()
            xs = [-width / 2.0 + icon_size * 0.75 + 0.12]
            if sides == "both" and width >= 2.4:
                xs.append(width / 2.0 - icon_size * 0.75 - 0.12)
                icon_pad = icon_size * 2.2
            else:
                icon_pad = icon_size * 1.25
            for ix in xs:
                displays.append({
                    "kind": "item", "item": _ns(icon), "face": face,
                    "at": _shift(anchor, face, ix, 0.0, front_out + 0.02),
                    "size": icon_size, "item_display": "fixed", "glow": glow,
                })
        text_shift_x = (icon_pad * 0.35) if (icon and str(args.get("icon_sides") or "left").lower() == "left") else 0.0
        usable_w = max(0.6, width - 0.34 - icon_pad)
        if subtitle:
            letter_h = round(min(height * 0.36, 0.65), 3)
            sub_h = round(min(height * 0.17, 0.28), 3)
            displays.append({
                "kind": "text", "text": text, "face": face, "bold": True, "color": color,
                "at": _shift(anchor, face, text_shift_x, height * 0.14, front_out),
                "height": letter_h, "max_width": round(usable_w, 3),
                "background": "none", "shadow": True, "glow": glow,
            })
            displays.append({
                "kind": "text", "text": subtitle, "face": face, "bold": False, "color": sub_color,
                "at": _shift(anchor, face, text_shift_x, -height * 0.23, front_out),
                "height": sub_h, "max_width": round(usable_w, 3),
                "background": "none", "shadow": True, "glow": glow,
            })
        else:
            letter_h = round(min(height * 0.48, 0.85), 3)
            displays.append({
                "kind": "text", "text": text, "face": face, "bold": True, "color": color,
                "at": _shift(anchor, face, text_shift_x, 0.0, front_out),
                "height": letter_h, "max_width": round(usable_w, 3),
                "background": "none", "shadow": True, "glow": glow,
            })

    elif kind == "hanging_sign":
        # Projects perpendicular to wall along `face`, readable from both street directions!
        arm_len = round(min(max(width + 0.35, 1.15), 2.4), 3)
        board_w = round(min(max(width, 0.95), 1.9), 3)
        board_h = round(min(max(height, 0.65), 1.3), 3)
        bracket_block = _ns(str(args.get("frame_block") or "minecraft:iron_block"))
        top_y = board_h / 2.0 + 0.14
        p_wall = _shift(anchor, face, 0.0, top_y, 0.02)
        p_tip = _shift(anchor, face, 0.0, top_y, arm_len)
        p_brace_wall = _shift(anchor, face, 0.0, top_y + 0.42, 0.02)
        p_brace_mid = _shift(anchor, face, 0.0, top_y, arm_len * 0.65)
        displays.append({
            "kind": "block", "block": bracket_block,
            "from": p_wall, "to": p_tip, "thickness": 0.09, "brightness": [12, 15],
        })
        displays.append({
            "kind": "block", "block": bracket_block,
            "from": p_brace_wall, "to": p_brace_mid, "thickness": 0.07, "brightness": [12, 15],
        })
        center_out = 0.22 + board_w / 2.0
        # Board aligned along `face`: thickness across the street is 0.09, length outward is board_w.
        displays.append({
            "kind": "block", "block": _ns(board_block), "face": face,
            "at": _shift(anchor, face, 0.0, -board_h / 2.0, center_out),
            "size": [0.09, board_h, board_w], "brightness": [11, 15],
        })
        side_faces = ("east", "west") if face in ("north", "south") else ("north", "south")
        for sface in side_faces:
            # 0.055 outside the 0.09-thick board on each side
            side_sign = 1.0 if FACE_STEP[sface] == READER_RIGHT[face] else -1.0
            pos = _shift(anchor, face, side_sign * 0.055, (0.14 if icon else 0.0), center_out)
            displays.append({
                "kind": "text", "text": text, "face": sface, "bold": True, "color": color,
                "at": pos, "height": round(board_h * (0.28 if icon else 0.38), 3),
                "max_width": round(board_w - 0.16, 3), "background": "none", "shadow": True, "glow": glow,
            })
            if icon:
                ipos = _shift(anchor, face, side_sign * 0.065, -board_h * 0.2, center_out)
                displays.append({
                    "kind": "item", "item": _ns(icon), "face": sface,
                    "at": ipos, "size": round(min(board_h * 0.36, 0.42), 3),
                    "item_display": "fixed", "glow": glow,
                })

    elif kind == "menu_board":
        board_b = str(args.get("board_block") or "minecraft:black_concrete")
        frame_b = args.get("frame_block", "minecraft:spruce_planks")
        w = float(args.get("width") or max(1.8, span_w if args.get("from") else 2.2))
        h = float(args.get("height") or max(1.4, span_h if args.get("from") else 1.6))
        displays.extend(_framed_board(anchor, face, w, h, board_b, frame_b, depth=0.08))
        header = str(args.get("title") or "MENÜ").strip()
        body = text
        displays.append({
            "kind": "text", "text": header, "face": face, "bold": True, "color": color,
            "at": _shift(anchor, face, 0.0, h / 2.0 - 0.24, 0.115),
            "height": 0.22, "max_width": round(w - 0.28, 3), "background": "none", "glow": glow,
        })
        line_count = max(1, len(body.splitlines()))
        body_letter = round(min(0.15, (h - 0.55) / (line_count * 1.48)), 3)
        displays.append({
            "kind": "text", "text": body, "face": face, "bold": False, "color": sub_color,
            "at": _shift(anchor, face, 0.0, -0.12, 0.115),
            "height": max(0.07, body_letter), "max_width": round(w - 0.28, 3),
            "alignment": "left", "background": "none", "glow": glow,
        })

    elif kind == "scoreboard":
        w = float(args.get("width") or max(5.0, span_w if args.get("from") else 7.0))
        h = float(args.get("height") or max(2.8, span_h if args.get("from") else 3.6))
        board_b = str(args.get("board_block") or "minecraft:black_concrete")
        frame_b = args.get("frame_block", "minecraft:iron_block")
        displays.extend(_framed_board(anchor, face, w, h, board_b, frame_b, depth=0.22, frame_thickness=0.16))
        home = str(args.get("home") or "").strip()
        away = str(args.get("away") or "").strip()
        score = str(args.get("score") or "").strip()
        main_line = f"{home}  {score}  {away}".strip() if (home or away or score) else (text or "EV 0 - 0 KONUK")
        displays.append({
            "kind": "text", "text": main_line, "face": face, "bold": True, "color": color,
            "at": _shift(anchor, face, 0.0, (h * 0.1 if subtitle else 0.0), 0.26),
            "height": round(min(h * 0.42, 1.8), 3), "max_width": round(w - 0.6, 3),
            "background": "none", "shadow": True, "glow": True,
        })
        if subtitle:
            displays.append({
                "kind": "text", "text": subtitle, "face": face, "bold": False, "color": sub_color,
                "at": _shift(anchor, face, 0.0, -h * 0.28, 0.26),
                "height": round(min(h * 0.16, 0.6), 3), "max_width": round(w - 0.6, 3),
                "background": "none", "glow": True,
            })

    elif kind == "plaque":
        w = float(args.get("width") or 0.78)
        h = float(args.get("height") or 0.36)
        displays.extend(_framed_board(anchor, face, w, h, board_block, None, depth=0.05))
        displays.append({
            "kind": "text", "text": text, "face": face, "bold": True, "color": color,
            "at": _shift(anchor, face, 0.0, 0.0, 0.075),
            "height": round(min(h * 0.42, 0.18), 3), "max_width": round(w - 0.12, 3),
            "background": "none", "glow": glow,
        })

    elif kind == "neon_title":
        letter_h = float(args.get("height") or 0.9)
        max_w = float(args.get("width") or max(3.5, span_w if args.get("from") else 6.0))
        # Subtle dark backing layer 0.02 behind for 3D depth on bright walls
        displays.append({
            "kind": "text", "text": text, "face": face, "bold": True, "color": "#181818",
            "at": _shift(anchor, face, 0.03, -0.03, 0.08),
            "height": letter_h, "max_width": max_w, "background": "none", "glow": False,
        })
        displays.append({
            "kind": "text", "text": text, "face": face, "bold": True, "color": color,
            "at": _shift(anchor, face, 0.0, 0.0, 0.11),
            "height": letter_h, "max_width": max_w, "background": "none", "glow": True,
        })
    else:
        raise server.ToolInput(
            f"Unknown signage kind '{kind}'. Use shop_sign, hanging_sign, menu_board, scoreboard, plaque or neon_title."
        )

    tag = str(args.get("tag") or _auto_tag("sign", f"{kind}:{anchor}:{text}"))
    return displays, tag


def _surface_top_y(server, cell: list[int], explicit_surface: float | None) -> float:
    """Finds exact resting height on top of a shelf, slab, trapdoor or full block."""
    if explicit_surface is not None:
        return cell[1] + float(explicit_surface)
    try:
        info = server.mod_tool("inspect_block", {"pos": cell}, timeout=10)
        st = str(info.get("state") or "")
        props = info.get("properties") or {}
        bname = st.split("[", 1)[0].split(":")[-1]
        if bname in ("air", "cave_air", "void_air"):
            return float(cell[1])
        if bname.endswith("_slab") and props.get("type") == "bottom":
            return cell[1] + 0.5
        if bname.endswith("_trapdoor") and props.get("open") != "true":
            return cell[1] + (1.0 if props.get("half") == "top" else 0.1875)
        if bname.endswith(("_carpet", "_pressure_plate")):
            return cell[1] + 0.0625
    except Exception:  # noqa: BLE001 - offline dry_run falls back cleanly to top of block
        pass
    return cell[1] + 1.0


def plan_prop(server, args: dict) -> tuple[list[dict], str]:
    kind = str(args.get("kind") or "").lower()
    origin = server.pos_arg(args, "origin") if args.get("origin") is not None else None
    rotation = str(args.get("rotation") or "none")
    if rotation not in ROT_ORDER:
        raise server.ToolInput(f"Invalid rotation '{rotation}'.")

    raw_face = str(args.get("face") or "south").lower()
    face = _rot_face(raw_face, rotation) if raw_face in FACE_STEP else "south"
    displays: list[dict] = []

    if kind == "angled_beam":
        block = _ns(str(args.get("block") or "minecraft:stripped_spruce_log"))
        thickness = float(args.get("thickness") or 0.26)
        collar = server.bool_arg(args, "collar", False)
        collar_block = _ns(str(args.get("collar_block") or "minecraft:iron_block"))
        pairs = args.get("pairs")
        if not pairs:
            if args.get("from") is None or args.get("to") is None:
                raise server.ToolInput("angled_beam needs 'from' and 'to' [x,y,z] (decimals allowed), or 'pairs'.")
            pairs = [[args["from"], args["to"]]]
        for p1_raw, p2_raw in pairs:
            p1 = _rot_point([float(v) for v in p1_raw], origin, rotation)
            p2 = _rot_point([float(v) for v in p2_raw], origin, rotation)
            displays.append({
                "kind": "block", "block": block,
                "from": p1, "to": p2, "thickness": thickness,
                "brightness": [12, 15],
            })
            if collar:
                dx, dy, dz = p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2]
                dist = math.sqrt(dx * dx + dy * dy + dz * dz)
                if dist > 0.5:
                    ux, uy, uz = dx / dist, dy / dist, dz / dist
                    for start, sign in ((p1, 1.0), (p2, -1.0)):
                        end = [round(start[0] + ux * 0.16 * sign, 4),
                               round(start[1] + uy * 0.16 * sign, 4),
                               round(start[2] + uz * 0.16 * sign, 4)]
                        displays.append({
                            "kind": "block", "block": collar_block,
                            "from": start, "to": end, "thickness": round(thickness + 0.05, 3),
                            "brightness": [12, 15],
                        })

    elif kind == "awning":
        anchor, span_w, _ = _wall_span_center(server, args, origin, rotation)
        proj = float(args.get("projection") or 1.45)
        drop = float(args.get("drop") or 0.6)
        stripes = args.get("stripe_blocks") or ["minecraft:red_wool", "minecraft:white_wool"]
        stripes = [_ns(str(b)) for b in stripes]
        slope_len = math.hypot(proj, drop)
        pitch_deg = round(math.degrees(math.atan2(drop, proj)), 2)
        stripe_w = 0.5
        count = max(2, min(24, int(round(span_w / stripe_w))))
        actual_w = span_w / count
        for i in range(count):
            rx = -span_w / 2.0 + (i + 0.5) * actual_w
            center = _shift(anchor, face, rx, -drop / 2.0, proj / 2.0)
            displays.append({
                "kind": "block", "block": stripes[i % len(stripes)],
                "at": center, "face": face,
                "size": [round(actual_w + 0.005, 3), 0.1, round(slope_len, 3)],
                "rotation": [pitch_deg, 0.0, 0.0], "pivot": "center",
                "brightness": [13, 15],
            })
        # Two slender support struts under the outer corners
        arm_block = _ns(str(args.get("frame_block") or "minecraft:iron_block"))
        for side in (-1, 1):
            rx = side * (span_w / 2.0 - 0.12)
            p_wall = _shift(anchor, face, rx, -drop - 0.45, 0.02)
            p_front = _shift(anchor, face, rx, -drop - 0.04, proj - 0.12)
            displays.append({
                "kind": "block", "block": arm_block,
                "from": p_wall, "to": p_front, "thickness": 0.07, "brightness": [12, 15],
            })

    elif kind == "molding":
        block = _ns(str(args.get("block") or "minecraft:quartz_block"))
        thickness = float(args.get("thickness") or 0.18)
        style = str(args.get("style") or "strip").lower()
        if style == "window_cross":
            anchor, span_w, span_h = _wall_span_center(server, args, origin, rotation)
            # Horizontal & vertical mullion bars across a window opening
            displays.append({
                "kind": "block", "block": block, "face": face,
                "at": _shift(anchor, face, 0.0, -thickness / 2.0, -0.45),
                "size": [round(span_w, 3), round(thickness, 3), round(thickness, 3)],
                "brightness": [12, 15],
            })
            displays.append({
                "kind": "block", "block": block, "face": face,
                "at": _shift(anchor, face, 0.0, -span_h / 2.0, -0.45),
                "size": [round(thickness, 3), round(span_h, 3), round(thickness, 3)],
                "brightness": [12, 15],
            })
        else:
            if args.get("from") is None or args.get("to") is None:
                raise server.ToolInput("molding needs 'from' and 'to' [x,y,z].")
            p1 = _rot_point([float(v) for v in args["from"]], origin, rotation)
            p2 = _rot_point([float(v) for v in args["to"]], origin, rotation)
            displays.append({
                "kind": "block", "block": block,
                "from": p1, "to": p2, "thickness": thickness, "brightness": [12, 15],
            })

    elif kind == "wheel":
        if args.get("at") is None:
            raise server.ToolInput("wheel needs 'at' [x, y, z] (center of wheel).")
        center = _rot_point([float(v) for v in args["at"]], origin, rotation)
        radius = float(args.get("radius") or 0.55)
        width = float(args.get("thickness") or 0.28)
        tire = _ns(str(args.get("block") or "minecraft:black_concrete"))
        rim = _ns(str(args.get("rim_block") or "minecraft:iron_block"))
        wheel_face = "east" if str(args.get("axis") or "x").lower() == "x" else "south"
        wheel_face = _rot_face(wheel_face, rotation) if origin else wheel_face
        # 4 rotated blocks overlapping by 45 degrees create an 8-sided round tire + 1 center hubcap (5 entities total!)
        seg = round(radius * 1.38, 3)
        for angle in (0.0, 45.0, 90.0, 135.0):
            displays.append({
                "kind": "block", "block": tire, "at": center, "face": wheel_face,
                "size": [seg, round(radius * 0.58, 3), width],
                "rotation": [0.0, 0.0, angle], "pivot": "center", "brightness": [12, 15],
            })
        displays.append({
            "kind": "block", "block": rim, "at": center, "face": wheel_face,
            "size": [round(radius * 0.72, 3), round(radius * 0.72, 3), round(width + 0.04, 3)],
            "rotation": [0.0, 0.0, 22.5], "pivot": "center", "brightness": [13, 15],
        })

    elif kind == "shelf_goods":
        if args.get("from") is None and args.get("at") is None:
            raise server.ToolInput("shelf_goods needs 'from'+'to' (shelf blocks) or 'at' [x,y,z].")
        a_raw = server.pos_arg(args, "from") if args.get("from") is not None else server.pos_arg(args, "at")
        b_raw = server.pos_arg(args, "to") if args.get("to") is not None else a_raw
        a = _rot_cell(*a_raw, origin, rotation)
        b = _rot_cell(*b_raw, origin, rotation)
        lo = [min(a[i], b[i]) for i in range(3)]
        hi = [max(a[i], b[i]) for i in range(3)]
        theme = str(args.get("theme") or "market").lower()
        items = [_ns(str(i)) for i in (args.get("items") or SHELF_THEMES.get(theme) or SHELF_THEMES["market"])]
        per_block = int(args.get("items_per_block") or 2)
        per_block = max(1, min(3, per_block))
        flat = server.bool_arg(args, "flat", theme in ("bakery", "butcher", "library"))
        idx = 0
        cells = [
            [x, y, z]
            for y in range(lo[1], hi[1] + 1)
            for z in range(lo[2], hi[2] + 1)
            for x in range(lo[0], hi[0] + 1)
        ][:24]
        for cell in cells:
            top_y = _surface_top_y(server, cell, args.get("surface_offset"))
            rx_vec, _, rz_vec = READER_RIGHT[face]
            fx_vec, _, fz_vec = FACE_STEP[face]
            for slot in range(per_block):
                spread = 0.0 if per_block == 1 else (-0.24 + 0.48 * slot / (per_block - 1))
                jitter = ((idx * 37) % 19 - 9) * 1.2
                px = cell[0] + 0.5 + rx_vec * spread + fx_vec * 0.06
                pz = cell[2] + 0.5 + rz_vec * spread + fz_vec * 0.06
                item_id = items[idx % len(items)]
                idx += 1
                displays.append({
                    "kind": "item", "item": item_id, "face": face,
                    "at": [round(px, 4), round(top_y + (0.03 if flat else 0.19), 4), round(pz, 4)],
                    "size": 0.38 if per_block >= 2 else 0.46,
                    "item_display": "fixed",
                    "rotation": [90.0, round(jitter, 1), 0.0] if flat else [-12.0, round(jitter, 1), 0.0],
                    "brightness": [13, 15],
                })

    elif kind == "table_setting":
        if args.get("at") is None:
            raise server.ToolInput("table_setting needs 'at' [x, y, z] (the table/scaffolding block).")
        cell = _rot_cell(*server.pos_arg(args, "at"), origin, rotation)
        top_y = _surface_top_y(server, cell, args.get("surface_offset"))
        theme = str(args.get("theme") or "meal").lower()
        cx, cz = cell[0] + 0.5, cell[2] + 0.5
        rx_vec, _, rz_vec = READER_RIGHT[face]
        fx_vec, _, fz_vec = FACE_STEP[face]
        if theme == "study":
            item_id = _ns(str(args.get("item") or "minecraft:writable_book"))
            displays.append({
                "kind": "block", "block": "minecraft:white_carpet",
                "at": [round(cx - rx_vec * 0.06, 4), round(top_y, 4), round(cz - rz_vec * 0.06, 4)],
                "face": face, "size": [0.42, 0.03, 0.32], "rotation": [0.0, 8.0, 0.0],
                "pivot": "bottom", "brightness": [13, 15],
            })
            displays.append({
                "kind": "item", "item": item_id, "face": face,
                "at": [round(cx + rx_vec * 0.05, 4), round(top_y + 0.04, 4), round(cz + rz_vec * 0.05, 4)],
                "size": 0.38, "item_display": "fixed", "rotation": [90.0, -14.0, 0.0], "brightness": [13, 15],
            })
        elif theme == "tea":
            # Tray + teapot/cup pair
            displays.append({
                "kind": "block", "block": "minecraft:stripped_dark_oak_log",
                "at": [cx, round(top_y, 4), cz], "face": face,
                "size": [0.48, 0.03, 0.34], "brightness": [13, 15],
            })
            for sgn in (-1, 1):
                displays.append({
                    "kind": "block", "block": "minecraft:quartz_block",
                    "at": [round(cx + rx_vec * 0.13 * sgn, 4), round(top_y + 0.03, 4), round(cz + rz_vec * 0.13 * sgn, 4)],
                    "face": face, "size": [0.11, 0.13, 0.11], "brightness": [13, 15],
                })
        else:
            # Plate + food + cup
            plate_block = _ns(str(args.get("plate_block") or "minecraft:smooth_quartz"))
            food_item = _ns(str(args.get("item") or "minecraft:cooked_beef"))
            displays.append({
                "kind": "block", "block": plate_block,
                "at": [round(cx - rx_vec * 0.06, 4), round(top_y, 4), round(cz - rz_vec * 0.06, 4)],
                "face": face, "size": [0.42, 0.028, 0.42], "brightness": [14, 15],
            })
            displays.append({
                "kind": "item", "item": food_item, "face": face,
                "at": [round(cx - rx_vec * 0.06, 4), round(top_y + 0.045, 4), round(cz - rz_vec * 0.06, 4)],
                "size": 0.34, "item_display": "fixed", "rotation": [90.0, 20.0, 0.0], "brightness": [14, 15],
            })
            displays.append({
                "kind": "block", "block": "minecraft:glass",
                "at": [round(cx + rx_vec * 0.22 + fx_vec * 0.12, 4), round(top_y, 4),
                       round(cz + rz_vec * 0.22 + fz_vec * 0.12, 4)],
                "face": face, "size": [0.11, 0.16, 0.11], "brightness": [14, 15],
            })

    elif kind == "wall_rack":
        anchor, span_w, _ = _wall_span_center(server, args, origin, rotation)
        theme = str(args.get("theme") or "tools").lower()
        items = [_ns(str(i)) for i in (args.get("items") or RACK_THEMES.get(theme) or RACK_THEMES["tools"])]
        rack_w = min(max(span_w * 0.86, 0.86), 2.8)
        rail_block = _ns(str(args.get("block") or "minecraft:stripped_spruce_log"))
        displays.append({
            "kind": "block", "block": rail_block, "face": face,
            "at": _shift(anchor, face, 0.0, 0.06, 0.03),
            "size": [round(rack_w, 3), 0.09, 0.06], "brightness": [12, 15],
        })
        count = min(len(items), max(2, int(round(rack_w * 2.2))))
        for i in range(count):
            rx = 0.0 if count == 1 else (-rack_w * 0.36 + (rack_w * 0.72) * i / (count - 1))
            displays.append({
                "kind": "item", "item": items[i % len(items)], "face": face,
                "at": _shift(anchor, face, rx, -0.05, 0.085),
                "size": 0.44, "item_display": "fixed",
                "rotation": [0.0, 0.0, -45.0 if "sword" in items[i % len(items)] or "pickaxe" in items[i % len(items)] else 0.0],
                "brightness": [13, 15],
            })

    elif kind == "desk_setup":
        if args.get("at") is None:
            raise server.ToolInput("desk_setup needs 'at' [x, y, z] (the desk block) and 'face' (direction toward chair).")
        cell = _rot_cell(*server.pos_arg(args, "at"), origin, rotation)
        top_y = _surface_top_y(server, cell, args.get("surface_offset"))
        base = [cell[0] + 0.5, top_y, cell[2] + 0.5]
        # Monitor stand + tilted screen + keyboard + mouse (4 crisp block_displays)
        displays.append({
            "kind": "block", "block": "minecraft:iron_block", "face": face,
            "at": _shift(base, face, 0.0, 0.0, -0.18),
            "size": [0.14, 0.16, 0.1], "brightness": [12, 15],
        })
        displays.append({
            "kind": "block", "block": "minecraft:black_concrete", "face": face,
            "at": _shift(base, face, 0.0, 0.34, -0.15),
            "size": [0.68, 0.42, 0.045], "rotation": [-7.0, 0.0, 0.0], "pivot": "center",
            "brightness": [13, 15],
        })
        displays.append({
            "kind": "block", "block": "minecraft:heavy_weighted_pressure_plate", "face": face,
            "at": _shift(base, face, -0.05, 0.0, 0.12),
            "size": [0.42, 0.025, 0.16], "brightness": [13, 15],
        })
        displays.append({
            "kind": "block", "block": "minecraft:black_concrete", "face": face,
            "at": _shift(base, face, 0.24, 0.0, 0.12),
            "size": [0.07, 0.025, 0.11], "brightness": [13, 15],
        })
    else:
        raise server.ToolInput(
            f"Unknown prop kind '{kind}'. Use angled_beam, awning, molding, wheel, shelf_goods, table_setting, wall_rack or desk_setup."
        )

    tag = str(args.get("tag") or _auto_tag("prop", f"{kind}:{displays[0] if displays else ''}"))
    return displays, tag


def run_signage(server, args: dict) -> str:
    if args.get("remove_tag"):
        return server.t_display({"remove_tag": str(args["remove_tag"])})
    displays, tag = plan_signage(server, args)
    if server.bool_arg(args, "dry_run", False):
        lines = [f"DRY RUN signage ({len(displays)} display entities, tag={tag}):"]
        for d in displays[:12]:
            lines.append(f"  {d['kind']}: {d.get('text') or d.get('block') or d.get('item')} at {d.get('at') or d.get('from')}")
        return "\n".join(lines)
    out = server.t_display({"displays": displays, "tag": tag})
    return f"signage tag={tag} ({len(displays)} entities)\n{out}"


def run_prop(server, args: dict) -> str:
    if args.get("remove_tag"):
        return server.t_display({"remove_tag": str(args["remove_tag"])})
    displays, tag = plan_prop(server, args)
    if server.bool_arg(args, "dry_run", False):
        lines = [f"DRY RUN prop ({len(displays)} display entities, tag={tag}):"]
        for d in displays[:12]:
            lines.append(f"  {d['kind']}: {d.get('block') or d.get('item')} at {d.get('at') or d.get('from')}")
        return "\n".join(lines)
    out = server.t_display({"displays": displays, "tag": tag})
    return f"prop tag={tag} ({len(displays)} entities)\n{out}"
